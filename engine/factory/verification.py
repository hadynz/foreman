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
    if row["decision"] == "stop":
        return f"{row['reason']} Check the code host, then press Start to try again."
    if row["decision"] == "repair":
        return f"{CONFLICT} Sent back to the agent to resolve."
    return row["reason"]
