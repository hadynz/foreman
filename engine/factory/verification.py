"""Evidence for a check decision. Only fixed explanations, never host errors, go into the record."""

from __future__ import annotations

import sqlite3
from typing import TYPE_CHECKING

from factory import gate
from factory.connectors.base import Repo
from factory.store import now

if TYPE_CHECKING:
    from factory.engine import Engine

LIMIT = 12
SUPERSEDED = "This approval request does not cover the current revision."
ABSENT = "Verified that no checks apply to this revision."
PENDING = "Checks are expected, but no results have arrived for this revision."
UNAVAILABLE = "Check results are unavailable or incomplete."
OLD = "The reported checks belong to a different revision."
MAIN = "Could not verify this revision against the current main branch."
HOST = "The code host could not confirm the current change."
CONFLICT = "This revision conflicts with the main branch."
PASSED = "The checks passed."


async def compare(engine: Engine, change: sqlite3.Row, repo: Repo, host) -> tuple[str, tuple[str, ...] | None]:
    """Fetch main and try the exact pair in Git. None means clean, even when behind."""
    place = gate.path(engine.gate_dir, repo.id)
    await gate.fetch_main(place, await host.git_access(repo), repo.main_branch)
    main = await gate.head(place, repo.main_branch)
    if not main or await gate.head(place, change["branch"]) != change["head_commit"]:
        raise ValueError(MAIN)
    tree, files = await gate.merge_tree(place, change["head_commit"], main)
    return main, None if tree else files


async def empty(engine: Engine, repo: Repo, host, commit: str, main: str) -> str:
    """An empty read alone proves nothing. Look for prior runs, workflows and host requirements."""
    with engine.store.read() as conn:
        seen = conn.execute(
            "SELECT 1 FROM builds b JOIN changes c ON b.change_id = c.id WHERE c.repo_id = ? "
            "AND b.kind = 'checks' AND (b.ran != '[]' OR b.failed != '[]') LIMIT 1", (repo.id,)
        ).fetchone()
    place = gate.path(engine.gate_dir, repo.id)
    if seen or await gate.has_workflows(place, commit) or await gate.has_workflows(place, main):
        return PENDING
    expected = getattr(host, "checks_expected", None)
    if expected is None:
        return UNAVAILABLE
    evidence = await expected(repo, commit, main)
    if evidence is False:
        return ABSENT
    return PENDING if evidence is True else UNAVAILABLE


def record(
    conn: sqlite3.Connection, change: sqlite3.Row, main: str, reason: str, decision: str, attempt: int = 0
) -> None:
    """Associate the observation with the phase it created, or the phase still waiting."""
    conn.execute(
        "INSERT INTO verifications(change_id, phase_id, head_commit, main_commit, at, reason, decision, attempt) "
        "VALUES (?, (SELECT max(id) FROM ticket_phases WHERE ticket_id = ?), ?, ?, ?, ?, ?, ?)",
        (change["id"], change["ticket_id"], change["head_commit"], main, now(), reason, decision, attempt),
    )


def requested(conn: sqlite3.Connection, ticket_id: int, commit: str) -> bool:
    """A pre-upgrade request or a different head must go through the approval gate afresh."""
    return conn.execute(
        "SELECT 1 FROM verifications WHERE phase_id = (SELECT max(id) FROM ticket_phases WHERE ticket_id = ?) "
        "AND head_commit = ? AND decision = 'approval'", (ticket_id, commit)
    ).fetchone() is not None


def latest(conn: sqlite3.Connection, change_id: int, commit: str) -> sqlite3.Row | None:
    return conn.execute(
        "SELECT * FROM verifications WHERE change_id = ? AND head_commit = ? ORDER BY id DESC LIMIT 1",
        (change_id, commit),
    ).fetchone()


def message(row: sqlite3.Row) -> str:
    if row["decision"] == "retry":
        return f"{row['reason']} Retrying ({row['attempt']} of {LIMIT})."
    if row["decision"] == "hold":
        return f"{row['reason']} Verification is on hold after {row['attempt']} attempts."
    if row["decision"] == "stop":
        return f"{row['reason']} Check the code host, then press Start to try again."
    if row["decision"] == "repair":
        return f"{CONFLICT} Sent back to the agent to resolve."
    return row["reason"]


def held(last: sqlite3.Row | None, phase: int) -> bool:
    return bool(last and last["phase_id"] == phase and last["decision"] == "hold")


def recovery(conn: sqlite3.Connection, ticket_id: int, last: sqlite3.Row | None) -> dict | None:
    """Current hold or its outcome, with observations for this revision only."""
    if not last:
        return None
    phase = conn.execute("SELECT max(id) FROM ticket_phases WHERE ticket_id = ?", (ticket_id,)).fetchone()[0]
    if last["phase_id"] != phase or last["decision"] not in ("hold", "resume", "retry", "approval", "reported"):
        return None
    rows = conn.execute(
        "SELECT * FROM verifications WHERE change_id = ? AND head_commit = ? "
        "AND decision IN ('hold', 'resume', 'approval') ORDER BY id DESC LIMIT 8",
        (last["change_id"], last["head_commit"]),
    ).fetchall()
    # An approval in a new phase ends a recovery. Do not show older holds on a later check round.
    check_phase = phase
    if last["decision"] == "approval":
        check_phase = conn.execute(
            "SELECT max(id) FROM ticket_phases WHERE ticket_id = ? AND id < ?", (ticket_id, phase)
        ).fetchone()[0]
    if not any(r["decision"] == "hold" and r["phase_id"] == check_phase for r in rows):
        return None
    previous = conn.execute(
        "SELECT main_commit FROM verifications WHERE change_id = ? AND head_commit = ? AND decision = 'approval' "
        "AND phase_id < ? ORDER BY id DESC LIMIT 1", (last["change_id"], last["head_commit"], check_phase)
    ).fetchone()
    # Requesting another read is not itself an observation. Keep the last known result until it arrives.
    seen = rows[1] if last["decision"] == "resume" else last
    return {
        "hold": last["id"] if held(last, phase) else None,
        "checked_at": seen["at"],
        "main": seen["main_commit"],
        "previous_main": previous["main_commit"] if previous else "",
        "history": [
            {"at": r["at"], "decision": r["decision"], "reason": r["reason"], "main": r["main_commit"]}
            for r in rows
        ],
    }
