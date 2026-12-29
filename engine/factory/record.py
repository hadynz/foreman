"""The record: what the work cost, what happened on a day, and the health of this install.

All three read facts that were written when they happened. Nothing here is worked out from
words, and nothing here asks an outside system anything.

**Days are the factory's own days.** The store keeps every time in UTC. A day here is a calendar
day in the factory's time zone (`factory.clock`): the one the owner chose in Setup, or the zone the
Engine's process runs in until they choose one, because "what happened today" means the owner's
today. `timezone()` says which zone that is.

**Cost** is tokens and time, per turn, as each agent program reported them when the turn ended
(`factory.agents.base.Usage`). Money is shown only where a program reported it: list-price estimates
are shown separately in the run report. A turn counts toward the day it started on. Working time is the
turn's length less what it spent waiting for a connected machine.
"""

from __future__ import annotations

import json
import shutil
import sqlite3
from datetime import UTC, date, datetime, timedelta, tzinfo
from pathlib import Path
from typing import TYPE_CHECKING

from factory import __version__, accounts, after_merge, clock, modules, work
from factory.auth import Refused
from factory.store import at, now, seconds
from factory.store.db import FORM

if TYPE_CHECKING:
    from factory.engine import Engine

BY = ("ticket", "project", "kind", "agent", "day")
KIND_WORDS = {"ship": "Shipping", "idea": "Exploring ideas", "plan": "Planning", "review": "Run reviews"}
MOST_DAYS = 366
LOOP_ALIVE = 60  # seconds since the loop last ran before the Engine is taken to be stuck
LOW_DISK = 1024**3  # bytes free below which the disk is not ok
LOW_SHARE = 0.05  # ...or this share of the whole, for disk and for memory alike


# --- days ---------------------------------------------------------------------------------------


def timezone(where: tzinfo | None = None) -> str:
    """The zone days are counted in, as a name and its distance from UTC now, such as `NZDT (+13:00)`."""
    return clock.says(where)


def today(where: tzinfo | None = None) -> date:
    return clock.now(where).date()


def local_day(when: str, where: tzinfo | None = None) -> str:
    """The factory's day a stored time falls on."""
    return at(when).astimezone(where).date().isoformat()


def a_day(text: str | None, name: str, otherwise: date) -> date:
    if not text:
        return otherwise
    try:
        return date.fromisoformat(text)
    except ValueError:
        raise Refused("bad_day", f"`{name}` must be a day written as YYYY-MM-DD. Got {text!r}.") from None


def bounds(first: date, last: date | None = None, where: tzinfo | None = None) -> tuple[str, str]:
    """The stored times a run of the factory's days starts at and ends before."""
    start = clock.midnight(first, where)
    end = clock.midnight((last or first) + timedelta(days=1), where)
    return start.astimezone(UTC).strftime(FORM), end.astimezone(UTC).strftime(FORM)


# --- cost ---------------------------------------------------------------------------------------

TURNS = (
    "SELECT u.session_id, u.started_at, u.ended_at, u.waited_seconds, u.input_tokens, u.output_tokens, "
    "u.cached_tokens, u.cost_usd, COALESCE(u.agent, s.agent) AS agent, t.id AS ticket_id, t.key, t.title, t.kind, "
    f"{work.PROJECT_OF}, {work.PROJECT_ID_OF} "
    "FROM turns u JOIN sessions s ON s.id = u.session_id JOIN tickets t ON t.id = s.ticket_id "
    "JOIN projects a ON a.id = t.project_id "
)


def _blank(key: object = None, label: str = "", **more: object) -> dict:
    return {
        "key": key,
        "label": label,
        **more,
        "turns": 0,
        "sessions": 0,
        "tickets": 0,
        "input_tokens": 0,
        "output_tokens": 0,
        "cached_tokens": 0,
        "working_seconds": 0,
        "cost_usd": None,  # money only where a program reported it; None when none of its turns did
        "turns_without_cost": 0,
        "turns_without_usage": 0,  # turns whose program reported no tokens at all, such as one cut off
    }


def working_seconds(turn: sqlite3.Row) -> int:
    return max(0, seconds(turn["started_at"], turn["ended_at"]) - turn["waited_seconds"])


class _Sum:
    """One row of totals, added up a turn at a time."""

    def __init__(self, row: dict) -> None:
        self.row, self.sessions, self.tickets = row, set(), set()

    def add(self, turn: sqlite3.Row) -> None:
        row = self.row
        row["turns"] += 1
        self.sessions.add(turn["session_id"])
        self.tickets.add(turn["ticket_id"])
        row["working_seconds"] += working_seconds(turn)
        if turn["input_tokens"] is None:
            row["turns_without_usage"] += 1
        else:
            for name in ("input_tokens", "output_tokens", "cached_tokens"):
                row[name] += turn[name] or 0
        if turn["cost_usd"] is None:
            row["turns_without_cost"] += 1
        else:
            row["cost_usd"] = round((row["cost_usd"] or 0) + turn["cost_usd"], 6)

    def done(self) -> dict:
        return self.row | {"sessions": len(self.sessions), "tickets": len(self.tickets)}


def ticket_cost(conn: sqlite3.Connection, ticket_id: int) -> dict:
    """What every turn of a ticket's sessions used, added up. The same fields as a row of `cost`."""
    total = _Sum(_blank())
    for turn in conn.execute(TURNS + "WHERE t.id = ? ORDER BY u.id", (ticket_id,)):
        total.add(turn)
    done = total.done()
    return {name: done[name] for name in done if name not in ("key", "label", "tickets")}


def cost(conn: sqlite3.Connection, start: str | None, end: str | None, by: str, labels: dict[str, str]) -> dict:
    """Totals for a run of days, grouped. The last 30 days unless told otherwise. `labels` gives
    each agent's name in words."""
    if by not in BY:
        raise Refused("bad_by", f"`by` must be one of: {', '.join(BY)}. Got {by!r}.")
    where = clock.of(conn)
    last = a_day(end, "to", today(where))
    first = a_day(start, "from", last - timedelta(days=29))
    if first > last or (last - first).days >= MOST_DAYS:
        message = f"`from` must be on or before `to`, and at most {MOST_DAYS} days before it. Got {first} to {last}."
        raise Refused("bad_day", message)
    rows: dict[object, _Sum] = {}
    if by == "day":  # every day of the range, so that a day with no work shows as one
        for n in range((last - first).days + 1):
            day = (first + timedelta(days=n)).isoformat()
            rows[day] = _Sum(_blank(day, day))
    total = _Sum(_blank(None, "Everything"))
    between = bounds(first, last, where)
    turns = conn.execute(TURNS + "WHERE u.started_at >= ? AND u.started_at < ? ORDER BY u.id", between)
    for turn in turns:
        if by == "ticket":
            key = turn["ticket_id"]
            made = _blank(
                key,
                f"{turn['key']} {turn['title']}",
                ticket_id=key,
                ticket_key=turn["key"],
                title=turn["title"],
                kind=turn["kind"],
                project=turn["project"],
                project_id=turn["project_id"],
            )
        elif by == "project":  # an idea and a run review belong to no project: each kind is a row of its own
            key = turn["project_id"] if turn["project_id"] is not None else turn["kind"]
            label = turn["project"] or KIND_WORDS.get(turn["kind"], turn["kind"])
            made = _blank(key, label, project_id=turn["project_id"])
        elif by == "kind":
            key = turn["kind"]
            made = _blank(key, KIND_WORDS.get(key, key))
        elif by == "agent":
            key = turn["agent"]
            made = _blank(key, labels.get(key, key))
        else:
            key = local_day(turn["started_at"], where)
            made = _blank(key, key)
        rows.setdefault(key, _Sum(made)).add(turn)
        total.add(turn)
    listed = [row.done() for row in rows.values()]
    if by != "day":  # the most tokens first; days stay in order
        listed.sort(key=lambda row: -(row["input_tokens"] + row["output_tokens"]))
    return {
        "from": first.isoformat(),
        "to": last.isoformat(),
        "by": by,
        "timezone": timezone(where),
        "rows": listed,
        "total": total.done(),
    }


# --- activity -----------------------------------------------------------------------------------

PHASE_WORDS = {
    "draft": "{key} was taken out of the queue by {by}.",
    "ready": "{key} was queued by {by}.",
    "working": "Work on {key} is under way.",
    "checks": "{key} waits on its checks.",
    "approval": "{key} waits for approval.",
    "needs_owner": "{key} needs the owner.",
    "done": "{key} is done.",
    "closed": "{key} was closed by {by}.",
    "shelved": "{key} was shelved by {by}.",
}
FIRST_PHASE = {"draft": "{key} was written by {by}.", "ready": "{key} was written and queued by {by}."}


def _short(text: str, most: int = 140) -> str:
    line = " ".join((text or "").split())
    return line if len(line) <= most else line[: most - 1] + "…"


def activity(conn: sqlite3.Connection, day: str | None, project_id: int | None, labels: dict[str, str]) -> dict:
    """What happened on one of the server's days, newest first, from facts already recorded.

    Each item says when, the project, the ticket if there is one, one plain sentence, and the Console
    page that shows it. With `project_id`, only what belongs to that project: settings, ideas and run
    reviews belong to none."""
    where = clock.of(conn)
    on = a_day(day, "day", today(where))
    lo, hi = bounds(on, where=where)
    items: list[dict] = []
    ticket = f"t.id AS ticket_id, t.key, t.kind AS ticket_kind, {work.PROJECT_OF}, {work.PROJECT_ID_OF}"
    joined = "JOIN tickets t ON t.id = x.ticket_id JOIN projects a ON a.id = t.project_id"

    def add(when: str, kind: str, text: str, row: sqlite3.Row | None = None, link: str | None = None, **of) -> None:
        about = dict(row) if row is not None else {}
        of = {"project": about.get("project"), "project_id": about.get("project_id")} | of
        if project_id is not None and of["project_id"] != project_id:
            return
        ticket_id = about.get("ticket_id")
        page = "ideas" if about.get("ticket_kind") == "idea" else "tickets"
        moment = at(when)
        items.append(
            {
                "at": when,
                # The time of day on the factory's clock, with the distance from UTC that held at that moment, not
                # today's: a day across a change of the clocks says each time as its clock said it.
                "time": moment.astimezone(where).strftime("%H:%M"),
                "zone": clock.says(where, moment),
                "kind": kind,
                "project": of["project"],
                "project_id": of["project_id"],
                "ticket_id": ticket_id,
                "ticket_key": about.get("key"),
                "ticket_kind": about.get("ticket_kind"),
                "text": text,
                "link": link or (f"/{page}/{ticket_id}" if ticket_id else "/"),
            }
        )

    def rows(sql: str, column: str) -> list[sqlite3.Row]:
        return conn.execute(f"{sql} WHERE {column} >= ? AND {column} < ? ORDER BY x.id", (lo, hi)).fetchall()

    first = "x.id = (SELECT min(p.id) FROM ticket_phases p WHERE p.ticket_id = x.ticket_id) AS first"
    for row in rows(f"SELECT x.at, x.state, x.by, {first}, {ticket} FROM ticket_phases x {joined}", "x.at"):
        words = (FIRST_PHASE if row["first"] else {}).get(row["state"]) or PHASE_WORDS.get(row["state"])
        add(
            row["at"],
            "phase",
            (words or "{key} moved to " + row["state"] + ".").format(key=row["key"], by=row["by"]),
            row,
        )

    sessions = (
        "SELECT x.id, COALESCE((SELECT agent FROM turns WHERE session_id = x.id ORDER BY id LIMIT 1), x.agent) "
        f"AS agent, x.state, x.started_at, x.ended_at, x.end_reason, {ticket} FROM sessions x {joined}"
    )
    for row in rows(sessions, "x.started_at"):
        agent = labels.get(row["agent"], row["agent"])
        add(row["started_at"], "session", f"A session started on {row['key']} with {agent}.", row)
    for row in rows(sessions, "x.ended_at"):
        if row["state"] == "done":
            words = f"The session on {row['key']} finished its work."
        else:
            words = f"The session on {row['key']} stopped: {_short(row['end_reason']) or 'no reason was given'}"
        add(row["ended_at"], "session", words, row)

    changes = f"SELECT x.id, x.created_at, x.merged_at, {ticket} FROM changes x {joined}"
    for row in rows(changes, "x.created_at"):
        add(row["created_at"], "change", f"The change for {row['key']} was opened.", row)
    for row in rows(changes, "x.merged_at"):
        add(row["merged_at"], "change", f"The change for {row['key']} merged.", row)

    ran = (
        f"SELECT x.id, x.state, x.reason, x.runs, x.ended_at, {ticket} FROM after_merges x "
        "JOIN changes c ON c.id = x.change_id JOIN tickets t ON t.id = c.ticket_id "
        "JOIN projects a ON a.id = t.project_id"
    )
    for row in rows(ran, "x.ended_at"):  # what ran on the main branch after a merge, once its outcome is taken
        words = after_merge.in_words(row["state"], row["reason"], json.loads(row["runs"]))
        add(row["ended_at"], "after_merge", f"{row['key']}: {words}", row)

    jobs = (
        f"SELECT x.id, x.state, x.machine_name, x.started_at, x.ended_at, {ticket} FROM builds x {joined} "
        "AND x.kind = 'job'"
    )
    for row in rows(jobs, "x.started_at"):
        words = f"Job J-{row['id']} for {row['key']} started on {row['machine_name']}."
        add(row["started_at"], "job", words, row, f"/builds?id={row['id']}")
    for row in rows(jobs, "x.ended_at"):
        words = f"Job J-{row['id']} for {row['key']} ended: {row['state']}."
        add(row["ended_at"], "job", words, row, f"/builds?id={row['id']}")

    said = (
        f"SELECT x.id, x.at, x.kind, x.body, {ticket} FROM notifications x {joined} AND x.kind IN ('question', 'limit')"
    )
    for row in rows(said, "x.at"):
        if row["kind"] == "question":
            add(row["at"], "question", f"The agent asked on {row['key']}: {_short(row['body'])}", row)
        else:
            add(row["at"], "limit", f"An account reached its usage limit while working on {row['key']}.", row)
    answers = (
        f"SELECT x.id, x.created_at, x.author, x.body, {ticket} FROM ticket_comments x {joined} AND x.who = 'owner'"
    )
    for row in rows(answers, "x.created_at"):
        add(row["created_at"], "answer", f"{row['author']} said on {row['key']}: {_short(row['body'])}", row)
    choices = f"SELECT x.id, x.created_at, x.question, {ticket} FROM choices x {joined}"
    for row in rows(choices, "x.created_at"):
        add(row["created_at"], "question", f"The agent left a choice on {row['key']}: {_short(row['question'])}", row)

    changed = "SELECT x.id, x.at, x.subject, x.details FROM events x"
    for row in conn.execute(
        f"{changed} WHERE x.kind = 'setting_changed' AND x.at >= ? AND x.at < ? ORDER BY x.id", (lo, hi)
    ):
        details = json.loads(row["details"])
        was, became = json.dumps(details.get("from")), json.dumps(details.get("to"))
        words = f"{details.get('by', 'Someone')} changed the setting {row['subject']} from {was} to {became}."
        add(row["at"], "setting", words, None, "/setup/history")

    order = {id(item): n for n, item in enumerate(items)}
    items.sort(key=lambda item: (item["at"], order[id(item)]), reverse=True)
    return {"day": on.isoformat(), "timezone": timezone(where), "project_id": project_id, "items": items}


# --- health -------------------------------------------------------------------------------------


def _item(ok: bool | None, message: str, looked_at: str | None, **more: object) -> dict:
    """One line of health: whether it is well (None: not known), one sentence, and when that was last looked at."""
    return {"ok": ok, "message": message, "looked_at": looked_at, **more}


def _size(count: float) -> str:
    return f"{count / 1024**3:.1f} GB"


def _disk(folder: Path) -> dict:
    try:
        usage = shutil.disk_usage(folder)
    except OSError as problem:
        return _item(None, f"Not known: the data folder could not be measured ({problem.strerror}).", now())
    ok = usage.free >= LOW_DISK and usage.free >= usage.total * LOW_SHARE
    words = f"{_size(usage.free)} of {_size(usage.total)} is free where the factory keeps its data."
    return _item(ok, words, now(), free_bytes=usage.free, total_bytes=usage.total)


def _memory(meminfo: Path = Path("/proc/meminfo")) -> dict:
    try:
        lines = dict(line.split(":", 1) for line in meminfo.read_text().splitlines() if ":" in line)
        total = int(lines["MemTotal"].split()[0]) * 1024
        free = int(lines["MemAvailable"].split()[0]) * 1024
    except (OSError, KeyError, ValueError, IndexError):
        return _item(None, "Not known: this system does not say how much memory it has.", now())
    words = f"{_size(free)} of {_size(total)} of memory is available."
    return _item(free >= total * LOW_SHARE, words, now(), available_bytes=free, total_bytes=total)


def status(engine: Engine) -> dict:
    """The health of what this install has, from what is already recorded. It asks nothing of any
    outside system: each line says when the thing was last looked at."""
    from factory import hooks, intake  # noqa: PLC0415 - they use the Engine

    store = engine.store
    day_ago = (datetime.now(UTC) - timedelta(days=1)).strftime(FORM)
    with store.read() as conn:
        where = clock.of(conn)
        writes = {
            row["state"]: row["n"] for row in conn.execute("SELECT state, count(*) AS n FROM outbox GROUP BY state")
        }
        gave_up_lately = conn.execute(
            "SELECT count(*) FROM outbox WHERE state = 'failed' AND created_at >= ?", (day_ago,)
        ).fetchone()[0]
        links = conn.execute("SELECT * FROM connections WHERE kind != 'internal' ORDER BY id").fetchall()
        troubles = conn.execute(
            "SELECT r.id AS repo_id, r.connection_id, r.host_ref, r.after_merge_problem FROM repos r"
        ).fetchall()
        signed = conn.execute("SELECT * FROM accounts ORDER BY id").fetchall()
        boxes = modules.machines(conn)
        schema = store.schema_version()
    waiting, gave_up, dropped = writes.get("pending", 0), writes.get("failed", 0), writes.get("dropped", 0)
    age = seconds(engine.ticked_at) if engine.ticked_at else None
    alive = age is not None and age <= LOOP_ALIVE
    if age is None:
        words = "Its loop has not run yet."
    else:
        words = f"Its loop last ran {age} second{'' if age == 1 else 's'} ago."
    words += f" Outgoing writes: {waiting} waiting, {gave_up} given up on, {dropped} dropped as no longer needed."
    if gave_up_lately:
        words += f" {gave_up_lately} given up on in the last day."
    engine_item = _item(
        alive and not gave_up_lately,
        words,
        now(),
        version=__version__,
        schema=schema,
        running_since=engine.started_at,
        loop_last_ran=engine.ticked_at,
        outbox={"waiting": waiting, "gave_up": gave_up, "dropped": dropped},
    )

    connections = []
    for link in links:
        kept = json.loads(link["settings"] or "{}")
        problems = [] if kept.get("ok", True) else [kept.get("message") or "It does not answer."]
        for trouble in troubles:
            if trouble["connection_id"] != link["id"]:
                continue
            if trouble["repo_id"] in intake.problems:
                problems.append(f"{trouble['host_ref']}: {intake.problems[trouble['repo_id']]}")
            if trouble["after_merge_problem"]:
                words = f"What ran after a merge could not be read: {trouble['after_merge_problem']}"
                problems.append(f"{trouble['host_ref']}: {words}")
        if link["kind"] == "local":
            fine, looked_at = "Its repositories are kept on this server.", now()
        else:
            fine, looked_at = "It answered when last asked.", link["heard_at"]
            if looked_at is None and not problems:
                fine = "It has not been asked anything yet."
        more = {}
        if link["kind"] in hooks.NOTIFIERS:  # whether it notifies, and so how often the timers ask it
            notifying = hooks.slow(engine, link["id"])
            more = {"notified_at": link["notified_at"], "notifying": notifying, "pace": hooks.pace(notifying)}
            if link["notified_at"]:
                fine += f" Its last notification arrived at {link['notified_at']}."
            fine += f" {more['pace']}"
        connections.append(
            _item(
                not problems if (looked_at or problems) else None,
                " ".join(problems) or fine,
                looked_at,
                id=link["id"],
                kind=link["kind"],
                label=link["label"],
                **more,
            )
        )

    signed_in = []
    for row in signed:
        seen = accounts.view(engine, row)
        if seen["held_until"]:
            words = f"Held until {seen['held_until']}: {seen['held_reason'] or 'it reached its usage limit.'}"
        else:
            words = seen["message"] or ("It answered." if seen["ok"] else "It has not been checked yet.")
        keep = ("id", "agent", "agent_label", "label", "kind", "held_until", "held_reason")
        signed_in.append(
            _item(seen["ok"] and not seen["held_until"], words, seen["checked_at"], **{k: seen[k] for k in keep})
        )

    return {
        "at": now(),
        "timezone": timezone(where),
        "engine": engine_item,
        "connections": connections,
        "accounts": signed_in,
        "machines": [
            _item(
                box["ok"],
                box["message"] or ("It answered." if box["ok"] else "It has not been checked yet."),
                box["checked_at"],
                id=box["id"],
                name=box["name"],
                os=box["os"],
                running=len(box["running"]),
                waiting=box["waiting"],
            )
            for box in boxes
        ],
        "server": {"disk": _disk(engine.data_dir), "memory": _memory()},
    }
