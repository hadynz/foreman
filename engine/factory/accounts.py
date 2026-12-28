"""Accounts: one sign-in or API key with a provider. A provider can have many.

An account's credential is kept as a named secret in the store and handed to a turn in its
environment. Each account also has its own folder on the server, which the agent program uses for
that account's sign-in and session history.

An account's label is the owner's, when they give one. When they give none the Engine names the
account (`_named`): by the account's own name where the sign-in that was pasted carries one the
adapter can read, or else by its agent and kind. Nothing is asked of anyone to find a name.
"""

from __future__ import annotations

import secrets
import sqlite3
from typing import TYPE_CHECKING

from factory import picks, settings, work
from factory.auth import Refused
from factory.store import now
from factory.workbench import Unavailable

if TYPE_CHECKING:
    from factory.engine import Engine

KIND_WORDS = {"api_key": "API key", "subscription": "Subscription", "none": "Built in"}
MOST_LABEL = 60  # characters in an account's label


def view(engine: Engine, row: sqlite3.Row) -> dict:
    adapter = engine.adapters.get(row["agent"])
    return {
        "id": row["id"],
        "agent": row["agent"],
        "agent_label": adapter.label if adapter else row["agent"],
        "label": row["label"],
        "kind": row["kind"],
        "ok": bool(row["last_check_ok"]),
        "message": row["last_check_message"],
        "checked_at": row["last_check_at"],
        "allowance": engine.allowance.view(row["id"], now(), adapter) if row["last_check_ok"] else None,
        # Waiting out a usage limit until then; None once that time has passed.
        "held_until": row["held_until"] if (row["held_until"] or "") > now() else None,
        "held_reason": row["held_reason"],
    }


def counts(conn: sqlite3.Connection) -> dict[str, int]:
    """How many accounts each agent has. A removed account keeps its row for earlier sessions."""
    rows = conn.execute(
        "SELECT agent, COUNT(*) AS n FROM accounts WHERE kind = 'none' OR secret_name IS NOT NULL GROUP BY agent"
    )
    return {row["agent"]: row["n"] for row in rows}


def listing(engine: Engine) -> dict:
    with engine.store.read() as conn:
        rows = conn.execute("SELECT * FROM accounts ORDER BY id").fetchall()
    agents = [
        {"name": adapter.name, "label": adapter.label, "kinds": adapter.kinds}
        for adapter in engine.adapters.values()
        if adapter.kinds
    ]
    return {"accounts": [view(engine, row) for row in rows], "agents": agents}


def one(engine: Engine, account_id: int) -> dict:
    with engine.store.read() as conn:
        row = conn.execute("SELECT * FROM accounts WHERE id = ?", (account_id,)).fetchone()
    if row is None:
        raise Refused("no_such_account", "There is no such account.", 404)
    return view(engine, row)


def _named(conn: sqlite3.Connection, adapter: object, kind: str, secret: str) -> str:
    """What an account is called when the owner gave it no label.

    The account's own name, where its adapter can read one from the sign-in as it was pasted
    (`account_name`: no adapter asks anyone for it). Otherwise a plain name by agent and kind,
    which each kind of account carries as its `name`. A name another account already has gets the
    next number after it: "Claude subscription", then "Claude subscription 2"."""
    own = adapter.account_name(kind, secret) if hasattr(adapter, "account_name") else None
    plain = next(k for k in adapter.kinds if k["kind"] == kind).get("name") or f"{adapter.label} {KIND_WORDS[kind]}"
    base = own if own and len(own) <= MOST_LABEL - 4 else plain  # room for a number after it
    taken = {row["label"].lower() for row in conn.execute("SELECT label FROM accounts")}
    name, number = base, 1
    while name.lower() in taken:
        number += 1
        name = f"{base} {number}"
    return name


def add(engine: Engine, agent: str, label: str | None, kind: str, secret: str) -> int:
    """A new account. `label` may be left out, or empty: the Engine then names the account."""
    adapter = engine.adapters.get(agent)
    kinds = [k["kind"] for k in adapter.kinds] if adapter else []
    if not kinds:
        names = ", ".join(a.name for a in engine.adapters.values() if a.kinds)
        raise Refused("no_such_agent", f"An account can be added for: {names}. Got {agent!r}.")
    if kind not in kinds:
        raise Refused("bad_kind", f"{adapter.label} takes these kinds of account: {', '.join(kinds)}. Got {kind!r}.")
    label, secret = (label or "").strip(), secret.strip()
    if len(label) > MOST_LABEL:
        raise Refused(
            "bad_text",
            f"An account's label must be {MOST_LABEL} characters at most, or left out for the factory to name "
            f"the account. Got {len(label)}.",
        )
    if not secret:
        raise Refused("bad_text", "Paste the key or token. It was empty.")
    name = f"account:{secrets.token_hex(8)}"
    with engine.store.write() as conn:
        label = label or _named(conn, adapter, kind, secret)
        conn.execute("INSERT INTO secrets (name, value, updated_at) VALUES (?, ?, ?)", (name, secret, now()))
        # SQLite may reuse a deleted row ID. Never mount a previous sign-in's folder for a
        # new account, including folders left by older installations or a restored store.
        account_id = conn.execute("SELECT COALESCE(MAX(id), 0) + 1 FROM accounts").fetchone()[0]
        while True:
            try:
                (engine.accounts_dir / str(account_id)).lstat()
            except FileNotFoundError:
                break
            account_id += 1
        conn.execute(
            "INSERT INTO accounts (id, agent, label, kind, secret_name, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (account_id, agent, label, kind, name, now()),
        )
        return account_id


async def check(engine: Engine, account_id: int) -> None:
    """Ask the agent program whether this account answers, and keep the result."""
    async with engine.allowance.using(account_id):
        await _check(engine, account_id)


async def _check(engine: Engine, account_id: int) -> None:
    with engine.store.read() as conn:
        row = conn.execute("SELECT secret_name FROM accounts WHERE id = ?", (account_id,)).fetchone()
    if row is None:
        raise Refused("no_such_account", "There is no such account.", 404)
    windows = None
    account = engine.account(account_id)
    adapter = engine.adapters.get(account.agent)
    if adapter is None:
        ok, message = False, f"This factory has no agent program called {account.agent}."
    else:
        place = None
        try:
            # Outside any session: a place that holds this account's folder and nothing else.
            place = engine.account_place(account)
            await place.ready()
            await engine.ensure_account_folder(account, place)
            result = await adapter.check(account, place.env(), place.scratch, place)
            ok, message = result.ok, result.message
            if ok and account.kind == "subscription":
                windows = result.allowance
        except Unavailable as problem:  # nothing can run for this agent now: the sentence says why
            ok, message = False, str(problem)
        except Exception as problem:  # noqa: BLE001 - whatever went wrong is what the owner needs to read
            ok, message = False, f"{type(problem).__name__}: {problem}"
        finally:
            if place is not None:
                await place.remove()
    with engine.store.write() as conn:
        # The owner may have removed this sign-in while the check was running.
        updated = conn.execute(
            "UPDATE accounts SET last_check_at = ?, last_check_ok = ?, last_check_message = ? "
            "WHERE id = ? AND secret_name IS ?",
            (now(), int(ok), message, account_id, row["secret_name"]),
        )
        if not updated.rowcount:
            return
        if ok:
            settings.seed_routing(conn, engine.adapters)
    if ok:
        engine.allowance.record(account_id, windows, now(), adapter=adapter)
    else:
        engine.allowance.forget(account_id)
    engine.refresh_models()
    engine.poke()


async def update_models(engine: Engine, agent: str | None = None) -> list[dict]:
    """Ask each agent program for its newest model list, by checking every account it has.

    A check runs the program with that account's folder, which is where the program keeps the models its
    account may use; the Engine reads that list again after each check. One entry for each agent that
    has accounts: how many accounts answered, how many did not, and which models are new to the picker."""
    if agent is not None and agent not in engine.adapters:
        known = ", ".join(engine.adapters)
        raise Refused("no_such_agent", f"There is no agent called {agent}. Try one of: {known}.", 404)
    result = []
    for name, adapter in engine.adapters.items():
        if agent not in (None, name):
            continue
        with engine.store.read() as conn:
            ids = [
                row["id"]
                for row in conn.execute(
                    "SELECT id FROM accounts WHERE agent = ? AND (kind = 'none' OR secret_name IS NOT NULL) "
                    "ORDER BY id",
                    (name,),
                )
            ]
        if not ids:
            continue
        engine.refresh_models()
        before = {m["id"] for m in picks.offer(adapter)["models"]}
        for account_id in ids:
            await check(engine, account_id)
        with engine.store.read() as conn:
            failed = conn.execute(
                f"SELECT COUNT(*) FROM accounts WHERE last_check_ok = 0 AND id IN ({','.join('?' * len(ids))})", ids
            ).fetchone()[0]
        offered = picks.offer(adapter)
        result.append(
            {
                "agent": name,
                "label": adapter.label,
                "accounts": len(ids),
                "failed": failed,
                "source": offered.get("source"),
                "models": len(offered["models"]),
                "added": [m["label"] for m in offered["models"] if m["id"] not in before],
            }
        )
    return result


def remove(engine: Engine, account_id: int) -> None:
    one(engine, account_id)
    with engine.store.write() as conn:
        live = conn.execute(
            f"SELECT 1 FROM sessions WHERE account_id = ? AND state IN ({','.join('?' * len(work.LIVE))})",
            (account_id, *work.LIVE),
        ).fetchone()
        if live:
            raise Refused("account_in_use", "A session is using this account. Wait for it to end, then remove it.", 409)
        used = conn.execute("SELECT 1 FROM sessions WHERE account_id = ?", (account_id,)).fetchone()
        row = conn.execute("SELECT secret_name FROM accounts WHERE id = ?", (account_id,)).fetchone()
        if used:  # earlier sessions refer to it, so keep the row and take away what makes it usable
            conn.execute(
                "UPDATE accounts SET secret_name = NULL, last_check_ok = 0, label = label || ' (removed)', "
                "last_check_message = 'Removed.' WHERE id = ?",
                (account_id,),
            )
        else:
            conn.execute("DELETE FROM accounts WHERE id = ?", (account_id,))
        if row["secret_name"]:
            conn.execute("DELETE FROM secrets WHERE name = ?", (row["secret_name"],))
    engine.allowance.forget(account_id)
    engine.refresh_models()
