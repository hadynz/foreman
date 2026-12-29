"""Builds: every run of a repository's checks and every job on a connected machine, in one list.

Both are rows of `builds`, with the same states, so the owner reads one list with its ticket, how
long each took and how it ended. A job's log is its command's output, kept by `factory.modules.machines`. A
checks run has no log here: it has the link to the change on its code host, the names of what
failed, and the failing tests its log named, which is what the Engine itself reads.

A checks run is one commit of a change being watched. It starts when the Engine starts watching
that commit and ends when its checks conclude. A new push starts a new run.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import UTC, datetime

from factory import outbox
from factory.auth import Refused
from factory.store import now

ENDED = ("done", "failed", "cancelled")
KINDS = ("job", "checks")
PAGE = 50


def _seconds(start: str | None, end: str | None) -> int | None:
    if not start:
        return None
    form = "%Y-%m-%dT%H:%M:%SZ"
    until = datetime.strptime(end, form).replace(tzinfo=UTC) if end else datetime.now(UTC)
    return max(0, int((until - datetime.strptime(start, form).replace(tzinfo=UTC)).total_seconds()))


def _select(where: str) -> str:
    from factory import work  # noqa: PLC0415 - it uses this module

    return (
        f"SELECT b.*, t.key AS ticket_key, t.title AS ticket_title, {work.PROJECT_OF}, {work.PROJECT_ID_OF} "
        f"FROM builds b JOIN tickets t ON t.id = b.ticket_id JOIN projects a ON a.id = t.project_id {where}"
    )


def view(row: sqlite3.Row) -> dict:
    """One build as the Console shows it. The fields a kind does not have are None."""
    job = row["kind"] == "job"
    return {
        "id": row["id"],
        "kind": row["kind"],
        "key": f"J-{row['id']}" if job else None,
        "ticket_id": row["ticket_id"],
        "ticket_key": row["ticket_key"],
        "ticket_title": row["ticket_title"],
        "project": row["project"],
        "project_id": row["project_id"],
        "session_id": row["session_id"],
        "state": row["state"],
        "reason": row["reason"],
        "queued_at": row["queued_at"],
        "started_at": row["started_at"],
        "ended_at": row["ended_at"],
        "waited_seconds": _seconds(row["queued_at"], row["started_at"]) if row["started_at"] else None,
        "seconds": _seconds(row["started_at"], row["ended_at"]),  # so far, while it is running
        "machine_id": row["machine_id"] if job else None,
        "machine": row["machine_name"] if job else None,
        "command": row["command"] if job else None,
        "desktop": bool(row["desktop"]),  # a job run inside the desktop session of the machine's user
        "gets": json.loads(row["gets"]) if job else None,
        "exit_code": row["exit_code"],
        "diagnostics": row["diagnostics"],
        "diagnostics_exit_code": row["diagnostics_exit_code"],
        "diagnostics_error": row["diagnostics_error"],
        "log_cut": bool(row["log_cut"]),
        "head_commit": None if job else row["head_commit"],
        "url": None if job else row["url"],
        "failed": None if job else json.loads(row["failed"]),
    }


def listing(
    conn: sqlite3.Connection,
    project_id: int | None = None,
    ticket_id: int | None = None,
    kind: str | None = None,
    state: str | None = None,
    before: int | None = None,
    limit: int = PAGE,
) -> dict:
    """Builds, newest first. `next_before` is what to ask with for the page after, or None."""
    if kind is not None and kind not in KINDS:
        raise Refused("bad_kind", f"A build's kind is one of: {', '.join(KINDS)}. Got {kind!r}.")
    limit = max(1, min(limit, 200))
    rows = conn.execute(
        _select(
            "WHERE (? IS NULL OR (t.project_id = ? AND t.kind != 'idea')) AND (? IS NULL OR b.ticket_id = ?) "
            "AND (? IS NULL OR b.kind = ?) AND (? IS NULL OR b.state = ?) AND (? IS NULL OR b.id < ?) "
            "ORDER BY b.id DESC LIMIT ?"
        ),
        (project_id, project_id, ticket_id, ticket_id, kind, kind, state, state, before, before, limit + 1),
    ).fetchall()
    more = len(rows) > limit
    shown = [view(row) for row in rows[:limit]]
    return {"builds": shown, "next_before": shown[-1]["id"] if more else None}


def one(conn: sqlite3.Connection, build_id: int) -> dict:
    row = conn.execute(_select("WHERE b.id = ?"), (build_id,)).fetchone()
    if row is None:
        raise Refused("no_such_build", "There is no such build.", 404)
    return view(row)


def of_ticket(conn: sqlite3.Connection, ticket_id: int) -> list[dict]:
    """A ticket's jobs and checks runs, newest first."""
    return [view(row) for row in conn.execute(_select("WHERE b.ticket_id = ? ORDER BY b.id DESC"), (ticket_id,))]


# --- runs of a repository's checks ------------------------------------------------------------------


def watching(conn: sqlite3.Connection, change: sqlite3.Row) -> None:
    """The Engine is watching this change's checks at the commit it stands at. One run per commit
    watched: a run still open for an earlier commit ends, replaced."""
    running = conn.execute(
        "SELECT id, head_commit FROM builds WHERE kind = 'checks' AND change_id = ? AND ended_at IS NULL",
        (change["id"],),
    ).fetchall()
    if any(run["head_commit"] == change["head_commit"] for run in running):
        return
    concluded(conn, change["id"], "cancelled", "A newer commit was pushed.")
    conn.execute(
        "INSERT INTO builds (kind, ticket_id, state, queued_at, started_at, change_id, head_commit, url) "
        "VALUES ('checks', ?, 'running', ?, ?, ?, ?, ?)",
        (change["ticket_id"], now(), now(), change["id"], change["head_commit"], change["url"]),
    )


def observed(conn: sqlite3.Connection, change: sqlite3.Row, ran: list[dict]) -> None:
    """Keep a running snapshot too. A close or a push can end the watch between polls."""
    if ran:
        encoded = json.dumps(ran)
        conn.execute(
            "UPDATE builds SET ran = ? WHERE kind = 'checks' AND change_id = ? AND head_commit = ? "
            "AND ended_at IS NULL AND ran != ?",
            (encoded, change["id"], change["head_commit"], encoded),
        )


def concluded(
    conn: sqlite3.Connection,
    change_id: int,
    state: str,
    reason: str = "",
    failed: list[dict] | None = None,
    ran: list[dict] | None = None,
    not_started: str | None = None,
) -> None:
    """The checks being watched for a change are over: passed (`done`), `failed`, or `cancelled`.
    `ran` is each check the host reported, with its times and what it ran on (`CodeHost.checks_ran`).
    Each failed check keeps the failing tests its log named (`factory.check_failures`), when it was read.
    `not_started` is given for a run whose checks never started (`factory.check_starts`): the code host's
    reason, or an empty string when it gave none."""
    names = [
        {"name": f["name"], "conclusion": f.get("conclusion"), "url": f.get("url") or ""}
        | ({"tests": f["tests"], "more": f.get("more") or 0} if "tests" in f else {})
        | ({"output": f["output"]} if not f.get("tests") and f.get("output") else {})
        for f in failed or []
    ]
    conn.execute(
        "UPDATE builds SET state = ?, reason = ?, failed = ?, ran = coalesce(?, ran), not_started = ?, ended_at = ? "
        "WHERE kind = 'checks' AND change_id = ? AND ended_at IS NULL",
        (state, reason, json.dumps(names), json.dumps(ran) if ran else None, not_started, now(), change_id),
    )


def ticket_over(conn: sqlite3.Connection, ticket_id: int, state: str) -> None:
    """A ticket is done or closed: cancel its waiting jobs, and have its folder removed from every
    machine it used. A job of it that is still running is stopped the next time the Engine looks."""
    why = "The ticket is done." if state == "done" else "The ticket was closed."
    conn.execute(
        "UPDATE builds SET state = 'cancelled', reason = ?, ended_at = ? "
        "WHERE kind = 'job' AND ticket_id = ? AND state = 'waiting'",
        (why, now(), ticket_id),
    )
    if state == "closed":
        conn.execute(
            "UPDATE builds SET state = 'cancelled', reason = ?, ended_at = ? "
            "WHERE kind = 'checks' AND ticket_id = ? AND ended_at IS NULL",
            (why, now(), ticket_id),
        )
    used = conn.execute(
        "SELECT machine_id, max(id) AS last FROM builds WHERE kind = 'job' AND ticket_id = ? "
        "AND machine_id IS NOT NULL AND started_at IS NOT NULL GROUP BY machine_id",
        (ticket_id,),
    ).fetchall()
    for row in used:
        write = {"machine_id": row["machine_id"], "ticket_id": ticket_id}
        outbox.enqueue(conn, "remove_folder", write, f"remove_folder:{row['machine_id']}:{ticket_id}:{row['last']}")
