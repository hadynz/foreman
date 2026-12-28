"""Incoming notifications: a code host telling the factory that something changed.

The factory stays on a private address. The owner may bring a public https address (a tunnel or a
reverse proxy they set up themselves) and point it at one path of this factory, `/hooks/`. That
path is all that has to be public: the Console stays private. With it, a code host can say that
something changed, and the factory need not ask as often.

**A notification says where to look, never what is true.** A delivery arrives at
`/hooks/{kind}/{connection_id}`. Its signature is checked against the connection's secret, when it
arrived is kept, and it is answered at once. Then the Engine asks the code host for the current
state, with the same code its timers use: a notification only makes one of the timers' looks due
now. A forged or repeated delivery can therefore do nothing but cause a look. Bursts are gathered:
a hundred deliveries about one thing cause one look.

**The timers stay on, slower.** While a connection's notifications are arriving and its checks
pass, the timers that ask it run at a slower pace, so a tunnel that breaks later costs delay and
never work. With no public address, or a check that fails, they run as they always did.

**Three checks**, each one line (`ok` true, false, or None for not known yet; a sentence; when):
a. *The address leads to this factory.* The Engine calls its own public address with a one-time
   value and passes only if that same request came in at its own door, and the answer carries a
   proof only this process can make. An echo of the value proves nothing.
b. *The code host can get through.* The self-test cannot prove that: a login wall in front of the
   address may let this server in and keep the code host out. So the Engine sets the address and
   a secret on the host, and reads its record of recent deliveries.
c. *Notifications are arriving.* When the last one arrived, as the Engine itself recorded it.

Only core writes the checks' results and a connection's `notified_at`. Setting the
address on the host and asking for a delivery again are
outgoing writes and go through the outbox.
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import secrets
import socket
import sqlite3
import ssl
import time
from dataclasses import dataclass, field
from typing import TYPE_CHECKING
from urllib.parse import urlsplit

import httpx

from factory import connections, modules, notify, outbox, settings
from factory.auth import Refused
from factory.connectors.base import Heard, Notifier
from factory.store import now

if TYPE_CHECKING:
    from factory.engine import Engine

PREFIX = "/hooks"  # the one path that must be public; everything under it is defined here
SELF_TEST = f"{PREFIX}/self-test"
MOST_BODY = 5 * 1024 * 1024  # bytes of one delivery; where to look needs far less
SELF_TEST_TIMEOUT = 10.0  # seconds the Engine waits for its own public address
SETTLE = 2.0  # seconds a look waits for more deliveries about the same thing
AT_MOST = 10.0  # ...but never longer than this after the first of them
RECHECK_EVERY = 600.0  # seconds between two runs of checks a and b while a public address is set
RECENT = 20  # deliveries read from the code host's record, and shown
CHECKS = "public_address_checks"  # where the checks' results are kept, in `meta`
SECRET = "{kind}:{id}:webhook_secret"  # the name of a connection's secret, in `secrets`
NOTIFIERS: dict[str, Notifier] = {m.name: m.notifier for m in modules.PACKAGES if m.notifier}

TITLES = {
    "address": "The address leads to this factory",
    "host": "{label} can get through",
    "arriving": "Notifications are arriving",
}
NO_ADDRESS = "No public address is set. The factory asks for changes on a timer."
NOT_CHECKED = "Not checked yet."


@dataclass
class State:
    """What one Engine only remembers about notifications. All of it can be lost."""

    key: bytes = field(default_factory=lambda: secrets.token_bytes(32))  # proves an answer is this process's
    expected: dict[str, bool] = field(default_factory=dict)  # self-test values sent out, and whether each came in
    pending: dict[tuple[str, int], tuple[float, asyncio.TimerHandle]] = field(default_factory=dict)  # looks to come
    rechecked: float = float("-inf")  # when the checks were last run by the timer
    notified: set[int] | None = None  # connections whose timers run slower; None until worked out


def _line(ok: bool | None, message: str, at: str | None) -> dict:
    return {"ok": ok, "message": message, "at": at}


# --- the address, and what is kept about it ---------------------------------------------------------


def address(conn: sqlite3.Connection) -> str | None:
    return settings.read(conn)["public_address"]


def hook_url(where: str, kind: str, connection_id: int) -> str:
    return f"{where}{PREFIX}/{kind}/{connection_id}"


def _kept(conn: sqlite3.Connection) -> dict:
    """The checks' results for the address as it is now. Results for an address that was changed
    or cleared count for nothing."""
    row = conn.execute("SELECT value FROM meta WHERE key = ?", (CHECKS,)).fetchone()
    where = address(conn)
    data = json.loads(row["value"]) if row else None
    if data is None or data.get("address") != where:
        data = {"address": where, "front_door": None, "hosts": {}}
    return data


def _keep(conn: sqlite3.Connection, data: dict) -> None:
    conn.execute(
        "INSERT INTO meta (key, value) VALUES (?, ?) ON CONFLICT (key) DO UPDATE SET value = excluded.value",
        (CHECKS, json.dumps(data)),
    )


def _notifying(data: dict, row: sqlite3.Row) -> bool:
    """Whether a connection's timers may run slower: a public address is set, checks a and b pass,
    and a notification has arrived since the address was set on the code host."""
    host = data["hosts"].get(str(row["id"])) or {}
    passed = (data.get("front_door") or {}).get("ok") is True and (host.get("line") or {}).get("ok") is True
    arrived = row["notified_at"] and row["notified_at"] >= host.get("set_at", "")
    return bool(data.get("address") and passed and arrived)


def slow(engine: Engine, connection_id: int) -> bool:
    """Whether the timers that ask this connection run at their slower pace right now."""
    state = engine.hooks
    if state.notified is None:
        with engine.store.read() as conn:
            data = _kept(conn)
            rows = conn.execute("SELECT id, notified_at FROM connections").fetchall()
        state.notified = {row["id"] for row in rows if _notifying(data, row)}
    return connection_id in state.notified


def reachable(conn: sqlite3.Connection) -> bool:
    """Readiness: a public address is set, it leads here, and a code host gets through."""
    data = _kept(conn)
    hosts = [host.get("line") or {} for host in data["hosts"].values()]
    return bool(data.get("address") and (data.get("front_door") or {}).get("ok") is True) and any(
        line.get("ok") is True for line in hosts
    )


def _span(seconds: float) -> str:
    if seconds < 120:
        return "every minute" if seconds == 60 else f"every {int(seconds)} seconds"
    return f"every {int(seconds // 60)} minutes"


def pace(notified: bool) -> str:
    """How often the timers ask a connection, in one sentence."""
    from factory import after_merge, delivery, intake  # noqa: PLC0415 - they use this module

    if notified:
        return (
            "Notifications are arriving, so the timers ask less often: "
            f"issues {_span(intake.POLL_EVERY_NOTIFIED)}, checks {_span(delivery.LOOK_EVERY_NOTIFIED)}, "
            f"what runs after a merge {_span(after_merge.LOOK_SOON_NOTIFIED)}."
        )
    return (
        f"Asking on a timer: issues {_span(intake.POLL_EVERY)}, checks {_span(delivery.LOOK_EVERY)}, "
        f"what runs after a merge {_span(after_merge.LOOK_SOON)}."
    )


# --- check a: does the address lead to this factory? -------------------------------------------------


def _proof(key: bytes, value: str) -> str:
    return hmac.new(key, value.encode(), hashlib.sha256).hexdigest()


def seen(engine: Engine, value: object) -> str | None:
    """The self-test request came in at the Engine's own door. Returns the proof to answer with,
    or None for a value the Engine never sent out: then there is nothing here."""
    state = engine.hooks
    if not isinstance(value, str) or value not in state.expected:
        return None
    state.expected[value] = True
    return _proof(state.key, value)


def _why_not(problem: BaseException, host: str) -> str:
    """Why the address could not be called, naming the fault."""
    chain, link = [], problem
    while link is not None and link not in chain:
        chain.append(link)
        link = link.__cause__ or link.__context__
    said = " ".join(str(link) for link in chain).lower()
    if isinstance(problem, httpx.TimeoutException):
        return f"It timed out: {host} did not answer within {int(SELF_TEST_TIMEOUT)} seconds."
    unknown = ("name or service not known", "nodename nor servname", "name resolution", "getaddrinfo", "no address")
    if any(isinstance(link, socket.gaierror) for link in chain) or any(words in said for words in unknown):
        return f"The name {host} does not resolve: there is no such address on the internet yet."
    if any(isinstance(link, ssl.SSLError) for link in chain) or "certificate" in said or "ssl" in said:
        return f"The certificate of {host} is not valid, so the connection was refused: {str(problem)[:200]}"
    if isinstance(problem, httpx.ConnectError):
        return f"Nothing accepted the connection at {host}: {str(problem)[:200] or 'it was refused'}."
    return f"The address could not be called: {(str(problem) or type(problem).__name__)[:200]}"


def _read_answer(engine: Engine, value: str, answer: httpx.Response, host: str) -> tuple[bool, str]:
    """What the answer to the self-test says. It passes only if the request came in here and the
    answer is this process's own."""
    came_in = engine.hooks.expected.get(value, False)
    if 300 <= answer.status_code < 400:
        to = urlsplit(answer.headers.get("location", "")).hostname or "another page"
        return False, (
            f"A login page answered instead: {host} sent a redirect to {to}. "
            f"The path {PREFIX}/ must be reachable with no sign-in."
        )
    if answer.status_code >= 400:
        likely = ""
        if answer.status_code in (401, 403):
            likely = " Something in front of the address asks for a sign-in or refuses the call."
        elif answer.status_code == 404 and not came_in:
            likely = f" The path {PREFIX}/ is probably not passed on to this factory."
        return False, f"It answered with an error, status {answer.status_code}.{likely}"
    try:
        proof = answer.json().get("proof")
    except (ValueError, AttributeError):
        proof = None
        page = "html" in answer.headers.get("content-type", "") or answer.text.lstrip()[:15].lower().startswith("<")
        if page:
            return False, (
                f"A login page answered instead: {host} sent a web page where this factory's own answer was "
                f"expected. The path {PREFIX}/ must be reachable with no sign-in."
            )
    genuine = isinstance(proof, str) and hmac.compare_digest(proof, _proof(engine.hooks.key, value))
    if came_in and genuine:
        return True, "The address leads to this factory."
    if not came_in:
        return False, f"It reached a different server: {host} answered, but the request never arrived at this factory."
    return False, "The request arrived at this factory, but its answer was changed on the way back."


async def self_test(engine: Engine) -> dict | None:
    """Check a. Calls the public address and keeps the result. None when no address is set."""
    with engine.store.read() as conn:
        where = address(conn)
    if not where:
        return None
    state, value = engine.hooks, secrets.token_urlsafe(32)
    host = urlsplit(where).hostname or where
    state.expected[value] = False
    try:
        async with httpx.AsyncClient(
            timeout=SELF_TEST_TIMEOUT, follow_redirects=False, transport=engine.transport
        ) as client:
            answer = await client.post(where + SELF_TEST, json={"value": value})
        ok, words = _read_answer(engine, value, answer, host)
    except (httpx.HTTPError, httpx.InvalidURL) as problem:
        ok, words = False, _why_not(problem, host)
    finally:
        state.expected.pop(value, None)
    line = _line(ok, words, now())
    with engine.store.write() as conn:
        data = _kept(conn)
        if data["address"] == where:  # the address was not changed while it was being called
            data["front_door"] = line
            _keep(conn, data)
    state.notified = None
    return line


# --- check b: can the code host get through? ----------------------------------------------------------


def _notifier(engine: Engine, connection_id: int) -> tuple[str, Notifier]:
    kind = connections._row(engine, connection_id)["kind"]
    if kind not in NOTIFIERS:
        raise Refused("not_built", "This connection does not support notifications.", 409)
    return kind, NOTIFIERS[kind]


async def read_host(engine: Engine, connection_id: int) -> None:
    """Read the host's notification settings and recent deliveries, without changing them."""
    kind, notifier = _notifier(engine, connection_id)
    found: dict = {"read_at": now(), "problem": ""}
    try:
        found.update(await notifier.read(engine, connection_id, RECENT))
    except Exception as problem:  # noqa: BLE001 - whatever went wrong is what the owner needs to read
        found = {"read_at": found["read_at"], "problem": f"{notifier.label} could not be asked: {str(problem)[:300]}"}
    with engine.store.write() as conn:
        data = _kept(conn)
        if not data["address"]:
            return
        host = data["hosts"].setdefault(str(connection_id), {})
        raw = found.pop("raw", None)
        host |= found
        if raw is not None:
            host["deliveries"] = [notifier.delivery(one, host.get("set_at", "")) for one in raw]
        host["line"] = notifier.judge(host, hook_url(data["address"], kind, connection_id))
        _keep(conn, data)
    engine.hooks.notified = None


async def set_up(engine: Engine, connection_id: int) -> None:
    """Set the public address and a secret on the code host, then read check b.

    The setting is an outgoing write: it is saved with the secret, sent at once, and tried again
    while the host cannot be reached."""
    kind, notifier = _notifier(engine, connection_id)
    with engine.store.write() as conn:
        where = address(conn)
        if not where:
            raise Refused("no_public_address", "Give the factory a public address first.", 409)
        name = SECRET.format(kind=kind, id=connection_id)
        if not conn.execute("SELECT 1 FROM secrets WHERE name = ?", (name,)).fetchone():
            conn.execute(
                "INSERT INTO secrets (name, value, updated_at) VALUES (?, ?, ?)", (name, secrets.token_hex(32), now())
            )
        url = hook_url(where, kind, connection_id)
        asked = {"connection_id": connection_id, "url": url}
        write_id = outbox.enqueue(conn, "set_hook", asked, f"set_hook:{connection_id}:{url}:{now()}")
    state = await outbox.send(engine.store, engine.handlers, write_id)
    await read_host(engine, connection_id)
    if state != "sent":  # it is tried again; say why it has not gone yet
        with engine.store.write() as conn:
            why = conn.execute("SELECT last_error FROM outbox WHERE id = ?", (write_id,)).fetchone()["last_error"]
            data = _kept(conn)
            host = data["hosts"].setdefault(str(connection_id), {})
            again = " It is being tried again." if state == "pending" else ""
            host["line"] = _line(False, f"The address could not be set on {notifier.target}: {why[:300]}{again}", now())
            _keep(conn, data)
        engine.hooks.notified = None


async def send_hook(engine: Engine, write: dict) -> None:
    """Drop stale writes before sending the connection secret to its provider."""
    connection_id = write["connection_id"]
    with engine.store.read() as conn:
        where = address(conn)
        row = conn.execute("SELECT kind FROM connections WHERE id = ?", (connection_id,)).fetchone()
        kind = row["kind"] if row else ""
        name = SECRET.format(kind=kind, id=connection_id)
        secret = conn.execute("SELECT value FROM secrets WHERE name = ?", (name,)).fetchone()
    if kind not in NOTIFIERS or not secret or not where or hook_url(where, kind, connection_id) != write["url"]:
        raise outbox.Drop("The public address or the connection changed since this was asked for.")
    await NOTIFIERS[kind].set_hook(engine, connection_id, write["url"], secret["value"])
    with engine.store.write() as conn:
        data = _kept(conn)
        host = data["hosts"].setdefault(str(connection_id), {})
        if host.get("url") != write["url"]:  # deliveries count for check b from when the host took the address
            host |= {"url": write["url"], "set_at": now()}
        _keep(conn, data)


async def redeliver(engine: Engine, connection_id: int, delivery_id: int | None = None) -> None:
    """Have the host send the named delivery or its newest one again."""
    kind, notifier = _notifier(engine, connection_id)
    with engine.store.read() as conn:
        data = _kept(conn)
    if not data["address"]:
        raise Refused("no_public_address", "Give the factory a public address first.", 409)
    known = (data["hosts"].get(str(connection_id)) or {}).get("deliveries") or []
    if delivery_id is None:
        if not known:
            raise Refused("nothing_to_redeliver", notifier.nothing_to_redeliver, 409)
        delivery_id = known[0]["id"]
    with engine.store.write() as conn:
        asked = {"connection_id": connection_id, "delivery_id": int(delivery_id)}
        write_id = outbox.enqueue(conn, "redeliver", asked, f"redeliver:{connection_id}:{delivery_id}:{now()}")
    if await outbox.send(engine.store, engine.handlers, write_id) != "sent":
        with engine.store.read() as conn:
            why = conn.execute("SELECT last_error FROM outbox WHERE id = ?", (write_id,)).fetchone()["last_error"]
        raise Refused(f"{kind}_error", f"{notifier.label} did not send the delivery again: {why[:300]}", 502)
    await asyncio.sleep(1.0)  # Give it a moment to show in its record
    await read_host(engine, connection_id)


async def send_redelivery(engine: Engine, write: dict) -> None:
    """The outgoing write behind `redeliver`. One that failed is not tried again later: the owner
    was told, and a delivery turning up an hour on would only confuse."""
    try:
        _, notifier = _notifier(engine, write["connection_id"])
        await notifier.redeliver(engine, write["connection_id"], write["delivery_id"])
    except Exception as problem:  # noqa: BLE001 - dropped with its reason, which the owner is shown
        raise outbox.Drop(getattr(problem, "message", None) or str(problem)[:300]) from problem


# --- the owner's actions, and what the Console shows -------------------------------------------------


async def save(engine: Engine, where: object, by: str) -> None:
    """Set the public address, or clear it with None, then run check a. It is a setting like any
    other, with its history. Clearing it turns notifications off and the timers back to their pace."""
    with engine.store.write() as conn:
        settings.change(conn, {"public_address": where}, by, engine.adapters, set(notify.KINDS))
        _keep(conn, _kept(conn))  # results for another address are dropped here
    engine.hooks.notified = None
    await self_test(engine)


async def check(engine: Engine) -> None:
    """Run check a, and read check b for every connection that can notify."""
    if await self_test(engine) is None:
        raise Refused("no_public_address", "There is no public address to check. Give the factory one first.", 409)
    with engine.store.read() as conn:
        rows = conn.execute("SELECT id, kind FROM connections ORDER BY id").fetchall()
    for row in rows:
        if row["kind"] in NOTIFIERS:
            await read_host(engine, row["id"])


async def due(engine: Engine) -> None:
    """The timer's own run of the checks, so that a tunnel that broke is noticed within minutes and
    the timers go back to their pace. One pass at a time; nothing is asked with no address set."""
    state = engine.hooks
    if "hooks" in engine.busy or time.monotonic() - state.rechecked < RECHECK_EVERY:
        return
    state.rechecked = time.monotonic()
    with engine.store.read() as conn:
        where = address(conn)
    if not where:
        return
    engine.busy.add("hooks")
    try:
        await check(engine)
    finally:
        engine.busy.discard("hooks")


def view(engine: Engine) -> dict:
    """The public address, the one path that must be public, and the three checks per connection."""
    with engine.store.read() as conn:
        data = _kept(conn)
        rows = conn.execute("SELECT * FROM connections ORDER BY id").fetchall()
    where = data["address"]
    front = data.get("front_door") or _line(None, NOT_CHECKED if where else NO_ADDRESS, None)
    listed = []
    for row in rows:
        if row["kind"] not in NOTIFIERS:
            continue
        host = data["hosts"].get(str(row["id"])) or {}
        want = hook_url(where, row["kind"], row["id"]) if where else None
        kept = json.loads(row["settings"] or "{}")
        notifier = NOTIFIERS[row["kind"]]
        notifying = _notifying(data, row)
        if not where:
            reach = _line(None, NO_ADDRESS, None)
        else:
            reach = host.get("line") or notifier.judge(host, want)
        heard = row["notified_at"]
        newest = next((d for d in host.get("deliveries") or [] if d["since_set"]), None)
        if not heard:
            arriving = _line(None, "No notification has arrived yet.", None)
        elif newest and newest["outcome"] != "delivered" and newest["at"][:19] > heard[:19]:
            words = (
                f"The last notification arrived at {heard}, and {notifier.label}'s newest delivery "
                "since did not get through."
            )
            arriving = _line(False, words, heard)
        else:
            arriving = _line(True, f"The last notification arrived at {heard}.", heard)
        lines = (("address", front), ("host", reach), ("arriving", arriving))
        listed.append(
            {
                "id": row["id"],
                "kind": row["kind"],
                "label": row["label"],
                "hook_url": want,  # where this connection's notifications arrive
                "can_set_up": bool(where),
                "checks": [
                    {"key": key, "title": TITLES[key].format(label=notifier.label), **line} for key, line in lines
                ],
                **notifier.details(host, kept),
                "deliveries": host.get("deliveries") or [],
                "deliveries_read_at": host.get("read_at"),
                "can_redeliver": bool(where and host.get("deliveries")),
                "notified_at": heard,
                "notifying": notifying,
                "pace": pace(notifying),
            }
        )
    return {
        "address": where,
        "path": f"{PREFIX}/",  # the only path that has to be public
        "public_url": f"{where}{PREFIX}/" if where else None,
        "check": {"key": "address", "title": TITLES["address"], **front},
        "connections": listed,
    }


# --- a delivery arrives -------------------------------------------------------------------------------


def receive(engine: Engine, kind: str, connection_id: int, headers: dict[str, str], body: bytes) -> Heard | None:
    """Take one delivery in. None when it is refused, whatever the reason: the caller is told none.

    A delivery that passes is recorded as having arrived, and the looks it points at are made due.
    Nothing else in it is acted on, and one about something unknown is accepted and ignored."""
    notifier = NOTIFIERS.get(kind)
    with engine.store.read() as conn:
        row = conn.execute("SELECT kind FROM connections WHERE id = ?", (connection_id,)).fetchone()
        name = SECRET.format(kind=kind, id=connection_id)
        secret = conn.execute("SELECT value FROM secrets WHERE name = ?", (name,)).fetchone()
    known = notifier is not None and row is not None and row["kind"] == kind and secret is not None
    # The signature is worked out either way, so a refusal takes as long whatever its reason.
    checker = notifier or next(iter(NOTIFIERS.values()), None)
    if checker is None:
        return None
    signed = checker.verified(headers, body, secret["value"] if known else engine.hooks.key.hex())
    if not known or not signed:
        return None
    heard = notifier.heard(headers, body)
    with engine.store.write() as conn:
        at = now()
        conn.execute("UPDATE connections SET notified_at = ?, heard_at = ? WHERE id = ?", (at, at, connection_id))
        things = []
        if heard.repo and heard.looks:
            things = conn.execute(
                "SELECT id AS repo_id FROM repos WHERE connection_id = ? AND lower(host_ref) = lower(?)",
                (connection_id, heard.repo),
            ).fetchall()
    for thing in things:
        for look in heard.looks:
            _ask(engine, (look, 0 if look == "changes" else thing["repo_id"]))
    if engine.hooks.notified is not None and connection_id not in engine.hooks.notified:
        engine.hooks.notified = None  # this may be the first to arrive: work the pace out again
    return heard


def _ask(engine: Engine, key: tuple[str, int]) -> None:
    """Ask for a look, a moment from now. More deliveries about the same thing meanwhile move it
    back a little and add nothing, so a burst causes one look."""
    state, loop = engine.hooks, asyncio.get_running_loop()
    at = loop.time()
    first, timer = state.pending.get(key, (at, None))
    if timer is not None:
        timer.cancel()
    wait = max(0.0, min(at + SETTLE, first + AT_MOST) - at)
    state.pending[key] = (first, loop.call_later(wait, _look, engine, key))


def _look(engine: Engine, key: tuple[str, int]) -> None:
    """Make one of the timers' looks due now, and wake the loop. The look itself is the timer's."""
    from factory import after_merge, delivery, intake  # noqa: PLC0415 - they use this module

    engine.hooks.pending.pop(key, None)
    what, thing = key
    if what == "tickets":
        intake.due_now(engine, thing)  # the repository's issues are read on the next pass
    elif what == "changes":
        delivery.due_now()  # the checks of every waiting change are read on the next pass
    elif what == "after_merge":
        after_merge.expect(engine, thing)  # what ran in the repository after its merges
    engine.poke()
