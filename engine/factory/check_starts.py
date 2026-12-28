"""Whether a failed run of a change's checks ever started.

A check that was never given a runner did not test the change: the code host would not run it, most
often because the account's spending limit or its minutes ran out. Sending the agent back with it has
the agent look for a fault in code that is not at fault, through a log it cannot read. So a run whose
every failed check did not start is told apart from one that failed (`factory.delivery`): the ticket
waits on the owner instead, with the code host's reason, and the run report says that the checks
could not run.

A failed check did not start when, as the code host reports it (`CodeHost.checks_ran`):

- the host names no runner for it, and what the host said about it names it as not started, or a
  spending limit or billing; or
- the host says it was given no runner, and it ended within `QUICK` seconds of starting.

A check that was given a runner, or that the host can say neither of, is taken to have run, as before.

While a repository's checks cannot run, its tickets that are up next do not start (`held`), so that
no more sessions work toward checks that will not run. The hold ends once a run of its checks
concludes having run (`ran_again`), or when the owner presses Start on a ticket whose checks could
not run (`start_pressed`): that is the owner saying they can run again.
"""

from __future__ import annotations

import re
import sqlite3
from datetime import UTC, datetime

from factory.store import now

QUICK = 30  # seconds: a check that ends this soon with no runner never ran
MOST_SAID = 500  # characters kept of what the code host said about one check
FAILED = {"failure", "timed_out", "cancelled", "action_required", "startup_failure"}

# GitHub's own words for a job it would not start, such as "The job was not started because recent
# account payments have failed or your spending limit needs to be increased."
_NOT_STARTED = re.compile(
    r"\bnot (?:been )?started\b|spending limit|billing|payments? (?:have|has) failed|account is locked", re.IGNORECASE
)


def _seconds(check: dict) -> float | None:
    try:
        start = datetime.strptime(check["started_at"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)
        end = datetime.strptime(check["completed_at"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)
    except (KeyError, TypeError, ValueError):
        return None
    return (end - start).total_seconds()


def did_not_start(check: dict) -> bool:
    """Whether one failed check, as `CodeHost.checks_ran` reports it, never started."""
    if check.get("runner"):  # it was given one: it ran
        return False
    if _NOT_STARTED.search(check.get("said") or ""):
        return True
    if check.get("runner") != "":  # None, or missing: the host cannot say what it ran on
        return False
    took = _seconds(check)
    return took is not None and 0 <= took <= QUICK


def never_started(failed: list[dict], ran: list[dict]) -> str | None:
    """For a run with `failed` checks (`CodeHost.checks`), and each check as `ran` reports it: None
    when any failed check may have run, so the run failed for real. Otherwise the run never started,
    and what is returned is the reason the code host gave, an empty string when it gave none."""
    failing = [check for check in ran if check.get("conclusion") in FAILED]
    if not failed or not failing:
        return None
    if {run["name"] for run in failed} - {check["name"] for check in failing}:
        return None  # a failed check the host said nothing more of: it may have run
    if not all(did_not_start(check) for check in failing):
        return None
    reasons: list[str] = []
    for check in failing:
        said = " ".join((check.get("said") or "").split())[:MOST_SAID]
        if said and said not in reasons:
            reasons.append(said)
    return " ".join(reasons)


# --- a repository whose checks cannot run ------------------------------------------------------------


def stuck(conn: sqlite3.Connection, repo_id: int, ticket_id: int, reason: str) -> None:
    """A run of this repository's checks never started, on this ticket: hold its queue."""
    conn.execute(
        "UPDATE repos SET checks_stuck = ?, checks_stuck_at = coalesce(checks_stuck_at, ?), checks_stuck_ticket = ? "
        "WHERE id = ?",
        (reason, now(), ticket_id, repo_id),
    )


def ran_again(conn: sqlite3.Connection, repo_id: int) -> None:
    """A run of this repository's checks concluded having run: its queue goes on."""
    conn.execute(
        "UPDATE repos SET checks_stuck = NULL, checks_stuck_at = NULL, checks_stuck_ticket = NULL "
        "WHERE id = ? AND checks_stuck IS NOT NULL",
        (repo_id,),
    )


def start_pressed(conn: sqlite3.Connection, ticket_id: int) -> None:
    """The owner pressed Start on a ticket. On one whose newest run of checks never started, that says
    the checks can run again: its repository's queue goes on."""
    row = conn.execute(
        "SELECT b.not_started, t.repo_id FROM tickets t JOIN builds b ON b.ticket_id = t.id "
        "WHERE t.id = ? AND b.kind = 'checks' ORDER BY b.id DESC LIMIT 1",
        (ticket_id,),
    ).fetchone()
    if row is not None and row["not_started"] is not None and row["repo_id"] is not None:
        ran_again(conn, row["repo_id"])


def held(conn: sqlite3.Connection, repo_id: int | None) -> str | None:
    """Why a ticket of this repository that is up next does not start, or None when it may."""
    if repo_id is None:
        return None
    row = conn.execute(
        "SELECT r.checks_stuck, r.checks_stuck_at, t.key FROM repos r "
        "LEFT JOIN tickets t ON t.id = r.checks_stuck_ticket WHERE r.id = ? AND r.checks_stuck IS NOT NULL",
        (repo_id,),
    ).fetchone()
    if row is None:
        return None
    on = row["key"] or "another ticket"
    said = f'The reason given: "{row["checks_stuck"]}". ' if row["checks_stuck"] else ""
    return (
        f"the checks of this repository did not start on {on} ({row['checks_stuck_at']}), so it does not start "
        f"until they can. {said}It starts by itself once a check of this repository runs again, "
        f"or once you press Start on {on}."
    )
