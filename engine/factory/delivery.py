"""From an open change to a merged one: watching its checks, the owner's approval, and merging.

When an agent reports its work done on a code host that can merge, its session is parked (it holds
no slot) and its ticket waits on the change's checks. The Engine looks at them every few seconds:

- still running            -> keep waiting; after an hour, ask the owner
- none reported            -> verify against the repository and host, or retry and hold
- any failed               -> wake the session with what failed, up to three times, then ask the owner.
                              It is told the failing tests by name and their error output, read from
                              the failed check's log (`factory.check_failures`). Only a new commit's
                              failure is sent back: the same failed run is never sent twice
- none started             -> every failed check was never given a runner (`factory.check_starts`): the
                              change is not at fault, so the agent is not sent back and no round is
                              counted. The ticket waits on the owner with the code host's reason, and
                              the repository's tickets that are up next wait until its checks run again
- all passed               -> merge, unless the ticket was marked for approval or the change touches
                              the safety floor; then the ticket waits for the owner's approval.
                              A change that touches its repository's setup script first has that
                              script built once, as a trial (`factory.images.trial`), so that the
                              owner is asked with the outcome in front of them

Whether a change merges by itself is decided per ticket, never per project. The safety floor overrides
everything: a change that touches it waits, whatever the ticket says. A code host's own rules
still apply on top: where it requires a person's approval, the merge is refused there.

When the code host will not merge a change whose checks passed, the factory finds out why (`_refused`):
a change that only fell behind the main branch is brought up to date, checked again and merged, and
one that conflicts with it goes back to its own session, with the files named. Neither ends the session.
The owner approves one exact commit. Even a clean update needs fresh checks and approval. The
host may also merge or close a change independently. Keep reading it while waiting for approval and
check again before each merge.
"""

from __future__ import annotations

import asyncio
import json
import sqlite3
import time
import traceback
from datetime import UTC, datetime
from typing import TYPE_CHECKING

import httpx

from factory import (
    after_merge,
    builds,
    check_failures,
    check_starts,
    floor,
    gate,
    guide,
    hooks,
    images,
    notify,
    outbox,
    verification,
    work,
)
from factory.auth import Refused
from factory.connectors.base import Change, ChangeStatus, CodeHostError, Repo
from factory.store import now

if TYPE_CHECKING:
    from factory.engine import Engine

LOOK_EVERY = 20  # seconds between looks at the checks
# Notifications make a look due immediately. Poll as a fallback even on healthy connections.
LOOK_EVERY_NOTIFIED = 120
GIVE_UP_AFTER = 3600  # seconds of checks still running before the owner is asked
MAX_ROUNDS = 3  # failed rounds of checks before the owner is asked
FAILED = {"failure", "timed_out", "cancelled", "action_required", "startup_failure"}
READ_LOG_FOR = 60  # seconds a failed check's log may take to read before the agent is sent back without it
# How every reason the factory gives for stopping a change it could not merge begins (`_refused`).
# The run report finds each such stop on the ticket's thread by it.
NOT_MERGED = "The change could not be merged"

_last_look = 0.0


def _age(since: str | None) -> float:
    if not since:
        return 0.0
    at = datetime.strptime(since, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)
    return (datetime.now(UTC) - at).total_seconds()


# A follow-up has the same ticket and a new change. Only its newest change can be delivered.
_WAITING = (
    "SELECT c.*, t.state, t.approval, r.connection_id, t.project_id, p.floor AS project_floor, r.setup_script, "
    "(SELECT max(id) FROM ticket_phases WHERE ticket_id = t.id) AS phase FROM tickets t "
    "JOIN changes c ON c.id = (SELECT max(id) FROM changes WHERE ticket_id = t.id) "
    "JOIN projects p ON p.id = t.project_id "
    "JOIN repos r ON r.id = c.repo_id WHERE t.state IN ('checks', 'approval') AND c.merged_at IS NULL"
)


def _current(conn: sqlite3.Connection, change: sqlite3.Row) -> bool:
    """Ignore late replies after a comment, new push, follow-up, approval setting change or close."""
    latest = conn.execute(_WAITING + " AND t.id = ?", (change["ticket_id"],)).fetchone()
    fields = ("id", "phase", "head_commit", "approval", "project_id", "project_floor", "setup_script")
    return latest is not None and all(latest[k] == change[k] for k in fields)


async def watch(engine: Engine, force: bool = False) -> None:
    """Look for host decisions while waiting for checks or for the owner."""
    global _last_look  # noqa: PLW0603 - one Engine per process
    since = time.monotonic() - _last_look
    if not force and since < LOOK_EVERY:
        return
    with engine.store.read() as conn:
        waiting = conn.execute(_WAITING).fetchall()
        stopped = conn.execute(
            "SELECT t.id AS ticket_id, t.state, r.connection_id FROM tickets t JOIN changes c ON c.id = "
            "(SELECT max(id) FROM changes WHERE ticket_id = t.id) JOIN repos r ON r.id = c.repo_id "
            "WHERE t.state = 'needs_owner' AND c.merged_at IS NULL AND c.closed_by IS NULL AND c.host_number != ''"
        ).fetchall()
    notified = bool(waiting or stopped) and all(
        hooks.slow(engine, change["connection_id"]) for change in waiting + stopped
    )
    if not force and notified and since < LOOK_EVERY_NOTIFIED:
        return
    _last_look = time.monotonic()
    for change in waiting + stopped:
        try:
            if change["state"] == "needs_owner":
                await _closed_while_stopped(engine, change["ticket_id"])
            else:
                await _look(engine, change)
        except Exception:  # noqa: BLE001 - one change that cannot be read must not stop the others
            traceback.print_exc()


def due_now() -> None:
    """A notification pointed at a change or its checks: look on the next pass, not when the timer says."""
    global _last_look  # noqa: PLW0603 - one Engine per process
    _last_look = float("-inf")


def link_issue(conn: sqlite3.Connection, ticket_id: int) -> None:
    """The issue and pull request can be created concurrently. Whichever lands last queues the link."""
    change = conn.execute(
        "SELECT c.id FROM changes c JOIN tickets t ON c.ticket_id = t.id "
        "WHERE t.id = ? AND t.issue IS NOT NULL AND c.merged_at IS NULL ORDER BY c.id DESC LIMIT 1",
        (ticket_id,),
    ).fetchone()
    if change:
        outbox.enqueue(conn, "change_text", {"change_id": change["id"]}, f"change_text:{change['id']}:issue")


async def before_issue_close(engine: Engine, ticket_id: int) -> bool:
    """A linked issue can close on merge before the pull request notification arrives.
    Defer intake while our own merge request is in flight so its answer gets recorded first."""
    with engine.store.read() as conn:
        change = conn.execute(_WAITING + " AND t.id = ?", (ticket_id,)).fetchone()
    if change:
        await _still_open(engine, change)
    else:
        # Checks may already have stopped. The issue and the pull request can
        # have different closers, so only the pull request identifies its actor.
        await _closed_while_stopped(engine, ticket_id)
    return f"merge:{ticket_id}" not in engine.busy


def _closure(host, actor: str) -> str:
    service = "GitHub" if host.kind == "github" else "the code host"
    who = actor or "someone the host did not name"
    return f"Your change was closed on {service} without merging, by {who}. The branch is kept."


async def _closed_while_stopped(engine: Engine, ticket_id: int) -> None:
    query = (
        "SELECT c.* FROM changes c JOIN tickets t ON t.id = c.ticket_id "
        "WHERE t.id = ? AND t.state NOT IN ('done', 'closed', 'checks', 'approval') ORDER BY c.id DESC LIMIT 1"
    )
    with engine.store.read() as conn:
        change = conn.execute(query, (ticket_id,)).fetchone()
    if not change or change["merged_at"] or change["closed_by"] is not None:
        return
    repo, host = engine.repo_and_host(change["repo_id"])
    try:
        status = await host.change_status(repo, Change(change["host_number"], change["url"]))
    except (CodeHostError, httpx.HTTPError, ValueError):
        return  # an unavailable attribution must not prevent the issue closing
    if not status or status.state != "closed":
        return
    with engine.store.write() as conn:
        if conn.execute(query, (ticket_id,)).fetchone() == change:
            conn.execute("UPDATE changes SET closed_by = ? WHERE id = ?", (status.actor, change["id"]))
            work.comment(conn, ticket_id, "factory", "Factory", _closure(host, status.actor))


async def _still_open(engine: Engine, change: sqlite3.Row, against: str = "") -> bool | ChangeStatus:
    """Reconcile the host's decision. Only the unchanged open change may proceed."""
    ticket_id = change["ticket_id"]
    busy = f"merge:{ticket_id}"
    if busy in engine.busy:
        return False
    repo, host = engine.repo_and_host(change["repo_id"])
    status = await host.change_status(repo, Change(change["host_number"], change["url"]))
    with engine.store.read() as conn:
        if busy in engine.busy or not _current(conn, change):
            return False
    if status is None:  # local host
        return True
    actor = status.actor or "Someone on the code host"
    if status.state == "closed":
        _stop(engine, change, _closure(host, status.actor), closed_by=status.actor)
    elif status.base != repo.main_branch:
        _stop(engine, change, f"The change targets {status.base} instead of {repo.main_branch}.")
    elif status.state == "merged":
        await _finish(engine, change, status.merge_commit, actor, external=status)
    elif status.head_commit != change["head_commit"]:
        reason = "The change moved on the code host. Its new commit has not been checked by Foreman."
        with engine.store.write() as conn:
            if not _current(conn, change):
                return False
            conn.execute("UPDATE changes SET checks = '[]' WHERE id = ?", (change["id"],))
            verification.record(conn, change, status.base_commit, reason, "replaced")
        _stop(engine, change, reason)
    elif status.state != "open":
        raise ValueError(verification.HOST)
    elif against and status.base_commit and against != status.base_commit:
        _uncertain(engine, change, status.base_commit, verification.MAIN)
    else:
        return status
    return False


async def _merge_warning(engine: Engine, change: sqlite3.Row, repo: Repo, status: ChangeStatus, actor: str) -> str:
    """A merge during checks may have bypassed the safety floor before we evaluated it."""
    words = f"{actor} merged the change outside Foreman."
    required = change["state"] == "approval" or change["approval"]
    if status.head_commit != change["head_commit"]:
        words += f" The merged head was {status.head_commit}, different from the one Foreman checked."
    elif not required:
        try:
            touches = await _floor(engine, change, repo)
        except Exception:  # noqa: BLE001 - an unavailable gate cannot undo the merge
            words += " Foreman could not check the safety floor."
        else:
            if touches:
                words += f" The change touches the safety floor ({'; '.join(touches)})."
                required = True
    if required:
        words += " This bypassed the required approval in Foreman."
    elif change["state"] == "checks":
        words += " Foreman had not finished its checks."
    return words


def _uncertain(engine: Engine, change: sqlite3.Row, main: str, reason: str) -> None:
    """Count incomplete decisions for this head and phase, including across restarts."""
    with engine.store.write() as conn:
        if not _current(conn, change):
            return
        # A reported check is not a completed decision. Main can still move at the final merge read.
        previous = conn.execute(
            "SELECT attempt FROM verifications WHERE change_id = ? AND phase_id = ? AND head_commit = ? "
            "AND decision IN ('retry', 'resume') ORDER BY id DESC LIMIT 1",
            (change["id"], change["phase"], change["head_commit"]),
        ).fetchone()
        attempt = 1 + (previous["attempt"] if previous else 0)
        if change["state"] == "approval":
            work.set_state(conn, change["ticket_id"], "checks", why=reason)
        builds.watching(conn, change)
        conn.execute("UPDATE changes SET checks = '[]' WHERE id = ?", (change["id"],))
        hold = attempt >= verification.LIMIT
        verification.record(conn, change, main, reason, "hold" if hold else "retry", attempt)
        if hold:
            # Keep the session parked for a possible repair. No worker or automatic retry is due.
            ticket_id = change["ticket_id"]
            words = f"{reason} Verification is on hold. Open Checks and choose Retry verification."
            builds.concluded(conn, change["id"], "cancelled", reason)
            work.set_state(conn, ticket_id, "checks")
            work.comment(conn, ticket_id, "factory", "Factory", words)
            notify.about(conn, "verification", ticket_id, words)


async def retry_verification(engine: Engine, ticket_id: int, commit: str, hold: int) -> None:
    """Consume one specific hold under the write lock. A delayed double click cannot spend the next one."""
    with engine.store.write() as conn:
        change = conn.execute(_WAITING + " AND t.id = ?", (ticket_id,)).fetchone()
        if not change or change["state"] != "checks" or change["head_commit"] != commit:
            raise Refused("change_moved", "This change moved. Review its current revision and checks.", 409)
        last = verification.latest(conn, change["id"], commit)
        if not verification.held(last, change["phase"]) or last["id"] != hold:
            raise Refused("not_held", "This retry is no longer available. Check the latest result.", 409)
        if f"verify:{ticket_id}" in engine.busy or f"merge:{ticket_id}" in engine.busy:
            raise Refused("busy", "Foreman is already reading this change. Try again shortly.", 409)
        verification.record(conn, change, "", "Retry requested from Checks.", "resume")
        conn.execute("UPDATE changes SET checks_since = ? WHERE id = ?", (now(), change["id"]))
        work.set_state(conn, ticket_id, "checks")
        builds.watching(conn, change)
        change = conn.execute(_WAITING + " AND t.id = ?", (ticket_id,)).fetchone()
    # This is an ordinary poll, never the owner's approval. Later reads use the usual watcher.
    await _look(engine, change)


async def _look(engine: Engine, change: sqlite3.Row, owner: str | None = None) -> bool:
    """A poll and a press of Approve must not act on overlapping observations."""
    busy = f"verify:{change['ticket_id']}"
    if busy in engine.busy:
        return False
    with engine.store.read() as conn:
        last = verification.latest(conn, change["id"], change["head_commit"])
        held = verification.held(last, change["phase"])
    engine.busy.add(busy)
    try:
        # Even on hold, reconcile an outside merge, close or replaced head. Never resume checks on a timer.
        status = await _still_open(engine, change)
        if not status or held:
            return False
        if change["state"] == "approval":
            with engine.store.read() as conn:
                current = verification.requested(conn, change["ticket_id"], change["head_commit"])
            if not current:
                _uncertain(engine, change, "", verification.SUPERSEDED)
                return False
        observed = status.base_commit if isinstance(status, ChangeStatus) else ""
        return bool(await _checked(engine, change, owner, observed))
    except (CodeHostError, httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError):
        if held:
            return False
        _uncertain(engine, change, "", verification.HOST)
        if owner:
            raise Refused("host_unreachable", verification.HOST, 503) from None
        return False
    finally:
        engine.busy.discard(busy)


async def _checked(engine: Engine, change: sqlite3.Row, owner: str | None, observed: str = "") -> bool | None:
    repo, host = engine.repo_and_host(change["repo_id"])
    commit = change["head_commit"]
    main = ""
    issue = verification.UNAVAILABLE
    try:
        if snapshot := getattr(host, "check_snapshot", None):
            runs, details = await snapshot(repo, commit, json.loads(change["checks"] or "[]"))
        else:
            runs = await host.checks(repo, commit)
            details = await _checks_ran(host, repo, commit, runs) if runs else []
        if not isinstance(runs, list) or not isinstance(details, list):
            raise ValueError
        if any(r.get("commit", commit) != commit or r.get("head_sha", commit) != commit for r in runs + details):
            issue = verification.OLD
            raise ValueError
        known = {"completed", "requested", "queued", "pending", "waiting", "in_progress", "running"}
        if any(not isinstance(r["name"], str) or not r["name"] or r["status"] not in known for r in runs):
            raise ValueError
        running = any(r["status"] != "completed" for r in runs)
        failed = [r for r in runs if r.get("conclusion") in FAILED]
        if not running and not failed and any(r["conclusion"] not in ("success", "neutral", "skipped") for r in runs):
            raise ValueError
        # A visible failure (including a job denied a runner) keeps its own handling.
        if not failed and not running:
            issue = verification.MAIN
            main, conflicts = await verification.compare(engine, change, repo, host)
            if conflicts is not None:
                if not await _still_open(engine, change, main):
                    return
                _conflicts(engine, change, list(conflicts), main)
                engine.poke()
                return
            issue = verification.UNAVAILABLE
            if runs and (missing := getattr(host, "missing_checks", None)):
                if await missing(repo, main, {r["name"] for r in runs}):
                    _uncertain(engine, change, main, "Required checks are missing for this revision.")
                    return
            if not runs:
                issue = (verification.PENDING if json.loads(change["checks"] or "[]")
                         else await verification.empty(engine, repo, host, commit, main))
                if issue != verification.ABSENT:
                    _uncertain(engine, change, main, issue)
                    return
    except (OSError, RuntimeError, httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError):
        _uncertain(engine, change, main or observed, issue)
        return
    if main and change["state"] == "checks" and not await _still_open(engine, change, main):
        return
    encoded = json.dumps(runs)
    with engine.store.write() as conn:
        if not _current(conn, change):
            return
        if change["state"] == "approval" and (running or failed):
            work.set_state(conn, change["ticket_id"], "checks", why="The checks changed during approval.")
            change = conn.execute(_WAITING + " AND t.id = ?", (change["ticket_id"],)).fetchone()
            owner = None
        if change["checks"] != encoded:
            conn.execute("UPDATE changes SET checks = ? WHERE id = ?", (encoded, change["id"]))
        if change["state"] == "checks":
            builds.watching(conn, change)
            builds.observed(conn, change, details)
        last = verification.latest(conn, change["id"], commit)
        if not runs:
            verification.record(conn, change, main, verification.ABSENT, "verified")
        elif last and (last["attempt"] or last["decision"] == "resume" or last["reason"] == verification.ABSENT):
            verification.record(conn, change, main or observed, "Checks reported for this revision.", "reported")
    if change["state"] == "approval":
        if owner:
            return await _merge(engine, change, owner, main)
        return
    age = _age(change["checks_since"])
    ticket_id = change["ticket_id"]
    # A change that touches its repository's setup script has that script built once, as a
    # trial, while its checks run. The change is on the floor, so it never merges by itself; it
    # goes on to the owner only when the trial is over, with the outcome in the words below.
    try:
        tried = await images.trial(engine, change, repo)
    except Exception:  # noqa: BLE001 - a trial that cannot even begin must not hold the change: the floor still does
        traceback.print_exc()
        tried = None
    with engine.store.read() as conn:
        if not _current(conn, change):
            return
    trying = bool(tried) and tried["state"] in ("waiting", "building")

    def concluded(state: str, reason: str = "", failed: list[dict] | None = None) -> None:
        with engine.store.write() as conn:
            if not _current(conn, change):
                return
            builds.concluded(conn, change["id"], state, reason, failed, details)
            if runs and state in ("done", "failed") and not reason:
                check_starts.ran_again(conn, repo.id)  # its checks ran: the repository's queue goes on

    if not runs:
        if trying:
            return
        concluded("done", verification.ABSENT)
    elif running:
        if age > GIVE_UP_AFTER:
            concluded("failed", "The checks were still running after an hour.")
            _stop(engine, change, "The checks were still running after an hour.")
        return
    else:
        if failed:
            said = check_starts.never_started(failed, details)
            if said is not None:
                _could_not_run(engine, change, host.kind, failed, details, said)
                return
            failed = [run | await _what_failed(host, repo, commit, run) for run in failed]
            with engine.store.read() as conn:
                if not _current(conn, change):
                    return
            concluded("failed", failed=failed)
            if change["sent_back_commit"] == commit:
                _same_run_again(engine, change, failed)
                return
            _checks_failed(engine, change, failed)
            return
        if trying:
            return
        concluded("done")
    touches = await _floor(engine, change, repo)
    if needs_approval(bool(change["approval"]), touches):
        basis = verification.PASSED if runs else verification.ABSENT
        words = basis
        if change["main_updates"]:
            words += " The revision changed when main was merged in, so it asks again."
        if touches:
            words += f" The change touches the safety floor ({'; '.join(touches)})."
        if tried:
            words += f" {tried['words']}"
            if tried["state"] == "failed":
                words += " The last lines of its output are on the ticket."
        with engine.store.write() as conn:
            if not _current(conn, change):
                return
            conn.execute("UPDATE tickets SET floor = ? WHERE id = ?", (json.dumps(touches), ticket_id))
            work.set_state(conn, ticket_id, "approval")
            verification.record(conn, change, main, basis, "approval")
            work.comment(conn, ticket_id, "factory", "Factory", f"{words} It waits for your approval.")
            notify.about(conn, "approval", ticket_id, words)
        return
    await _merge(engine, change, work.FACTORY, main)


async def _checks_ran(host, repo: Repo, commit: str, runs: list[dict]) -> list[dict]:
    """Retain the original observations even if a separate details request fails or misses a job."""
    details = []
    if asked := getattr(host, "checks_ran", None):
        try:
            details = list(await asked(repo, commit) or [])
        except Exception:  # noqa: BLE001 - the checks' outcome is already known
            traceback.print_exc()
    kept = []
    for run in runs:
        match = next(
            (r for r in details if r["name"] == run["name"] and r.get("conclusion") == run.get("conclusion")), None
        )
        if match:
            details.remove(match)
        kept.append({"commit": commit} | run | (match or {}))
    return kept


async def _size(engine: Engine, change: sqlite3.Row) -> tuple[int, int, int] | None:
    """The files and lines a change changes since it left the main branch, read from the gate's copy
    as the safety floor reads it. None when it cannot be read: the merge goes on all the same."""
    try:
        repo, _ = engine.repo_and_host(change["repo_id"])
        return await floor.changed_size(gate.path(engine.gate_dir, repo.id), repo.main_branch, change["branch"])
    except Exception:  # noqa: BLE001 - only the report loses this
        traceback.print_exc()
        return None


def needs_approval(marked: bool, touches: list[str]) -> bool:
    """The whole rule for a change whose checks passed: it merges by itself unless its ticket was
    marked for approval or it touches the safety floor. Nothing else about its project comes into it."""
    return marked or bool(touches)


async def _floor(engine: Engine, change: sqlite3.Row, repo) -> list[str]:
    """The safety-floor rules this change touches, read from the gate's own copy of the repository:
    the built-in ones, the patterns the owner added for the ticket's project in the Console, and
    the repository's setup script, wherever the owner chose it."""
    with engine.store.read() as conn:
        project = conn.execute(
            "SELECT a.floor FROM projects a JOIN tickets t ON t.project_id = a.id WHERE t.id = ?",
            (change["ticket_id"],),
        ).fetchone()
        script = conn.execute("SELECT setup_script FROM repos WHERE id = ?", (repo.id,)).fetchone()["setup_script"]
    files = await floor.changed_files(gate.path(engine.gate_dir, repo.id), repo.main_branch, change["branch"])
    return floor.touched(files, project["floor"], script)


def _parked(conn: sqlite3.Connection, ticket_id: int) -> sqlite3.Row | None:
    return conn.execute(
        "SELECT id FROM sessions WHERE ticket_id = ? AND state = 'parked' ORDER BY id DESC LIMIT 1", (ticket_id,)
    ).fetchone()


def _stop(engine: Engine, change: sqlite3.Row, reason: str, *, closed_by: str | None = None) -> None:
    """The change cannot go further by itself: end its session and ask the owner."""
    ticket_id = change["ticket_id"]
    with engine.store.write() as conn:
        if not _current(conn, change):
            return
        builds.concluded(conn, change["id"], "cancelled", reason)
        session = _parked(conn, ticket_id)
        if session:
            conn.execute(
                "UPDATE sessions SET state = 'failed', end_reason = ?, ended_at = ? WHERE id = ?",
                (reason, now(), session["id"]),
            )
        work.set_state(conn, ticket_id, "needs_owner")
        if closed_by is not None:
            conn.execute("UPDATE changes SET closed_by = ? WHERE id = ?", (closed_by, change["id"]))
            work.comment(conn, ticket_id, "factory", "Factory", reason)
        else:
            work.comment(conn, ticket_id, "factory", "Factory", f"{reason} Press Start to have an agent look at it.")
        notify.about(conn, "stopped", ticket_id, reason)


async def _what_failed(host, repo: Repo, commit: str, run: dict) -> dict:
    """The failing tests of one failed check and their output, read from its log
    (`factory.check_failures`). A host that cannot say leaves them empty: the agent is still sent
    back, told only which check failed, and the run report says its failing tests were not recorded."""
    asked = getattr(host, "check_log", None)
    if asked is None:
        return {}
    try:
        log = await asyncio.wait_for(asked(repo, commit, run["name"]), READ_LOG_FOR)
    except Exception:  # noqa: BLE001 - only what the agent and the report are told loses this
        traceback.print_exc()
        return {}
    return check_failures.read(log) if (log or "").strip() else {}


def _named(run: dict) -> str:
    """One failed check on one line, with its failing tests when its log named them."""
    line = f"- {run['name']}: {run['conclusion']} {run.get('url') or ''}".rstrip()
    tests = run.get("tests") or []
    if tests:
        line += f"\n  Failing tests: {', '.join(tests)}"
        line += f", and {run['more']} more" if run.get("more") else ""
    return line


def _failure_message(failed: list[dict]) -> str:
    listed = "\n".join(_named(run) for run in failed)
    words = f"The checks on your change failed:\n{listed}\n"
    for run in failed:
        if run.get("output"):
            words += f"\nWhat {run['name']} printed about its failure, trimmed:\n```\n{run['output']}\n```\n"
    if not any(run.get("output") for run in failed):
        words += "\nThe code host did not say what the failing checks printed.\n"
    return (
        f"{words}\n"
        "Find out why, fix it, push, and report done again with `factory report --done`. "
        "If a failing check has nothing to do with your change, say so with `factory ask` instead, "
        f"naming the failing test.\n\n{guide.SHIP_REVIEW}"
    )


def _checks_failed(engine: Engine, change: sqlite3.Row, failed: list[dict]) -> None:
    rounds = change["check_rounds"] + 1
    listed = "\n".join(_named(run) for run in failed)
    if rounds > MAX_ROUNDS:
        _stop(engine, change, f"The checks failed {MAX_ROUNDS} times in a row:\n{listed}\n")
        return
    message = _failure_message(failed)
    with engine.store.write() as conn:
        conn.execute(
            "UPDATE changes SET check_rounds = ?, sent_back_commit = ? WHERE id = ?",
            (rounds, change["head_commit"], change["id"]),
        )
        session = _parked(conn, change["ticket_id"])
        if session:
            conn.execute(
                "UPDATE sessions SET state = 'queued', reported_done = 0, pending_message = ? WHERE id = ?",
                (message + work.pull_first(change), session["id"]),
            )
            work.set_state(conn, change["ticket_id"], "working")
    engine.poke()


def _same_run_again(engine: Engine, change: sqlite3.Row, failed: list[dict]) -> None:
    """The agent reported done again with no new commit, so the failed run it was sent back with still
    stands. It is not sent that run again, and no round is counted: the owner is asked instead."""
    listed = "\n".join(_named(run) for run in failed)
    _stop(
        engine,
        change,
        f"The checks failed on commit {change['head_commit'][:12]}, and the agent reported its work done again "
        f"without a new commit, so the same failed checks still stand:\n{listed}\n"
        "The factory does not send the same failed run back to the agent twice.",
    )


def _could_not_run(
    engine: Engine, change: sqlite3.Row, host_kind: str, failed: list[dict], ran: list[dict], reason: str
) -> None:
    """None of the failed checks was ever given a runner (`factory.check_starts`): they tested nothing.
    The agent is not sent back and no round is counted. The ticket waits on the owner, told once, and
    the repository's tickets that are up next wait until its checks run again."""
    ticket_id = change["ticket_id"]
    who = "GitHub" if host_kind == "github" else "The code host"
    said = f'{who} gave this reason: "{reason}"' if reason else f"{who} gave no reason"
    words = (
        f"The checks on this change did not start. {said}. Nothing in the change is at fault. "
        "Press Start once the checks can run again."
    )
    names = ", ".join(dict.fromkeys(run["name"] for run in failed))
    with engine.store.write() as conn:
        if not _current(conn, change):
            return
        builds.concluded(
            conn, change["id"], "cancelled", f"The checks could not run ({names}). {said}.", failed, ran, reason
        )
        check_starts.stuck(conn, change["repo_id"], ticket_id, reason)
        session = _parked(conn, ticket_id)
        if session:
            conn.execute(
                "UPDATE sessions SET state = 'failed', end_reason = ?, ended_at = ? WHERE id = ?",
                (words, now(), session["id"]),
            )
        work.set_state(conn, ticket_id, "needs_owner")
        work.comment(conn, ticket_id, "factory", "Factory", words)
        notify.about(conn, "stopped", ticket_id, words)


async def _merge(engine: Engine, change: sqlite3.Row, by: str, main: str = "") -> bool:
    """Re-read before attempting a merge, and after a refusal in case someone else won the race."""
    from factory import intake  # noqa: PLC0415 - intake also reconciles externally merged changes

    if not await _still_open(engine, change, main):
        return False
    if not await intake.may_merge(engine, change["repo_id"], change["ticket_id"]):
        return False
    busy = f"merge:{change['ticket_id']}"
    with engine.store.read() as conn:
        if busy in engine.busy or not _current(conn, change):
            return False
    repo, host = engine.repo_and_host(change["repo_id"])
    engine.busy.add(busy)
    try:
        ref = Change(change["host_number"], change["url"])
        merged = await host.merge_if_at(repo, ref, change["head_commit"])
    finally:
        engine.busy.discard(busy)
    if merged is None:
        if await _still_open(engine, change):
            await _refused(engine, change)
        return False
    return await _finish(engine, change, merged, by)


async def _refused(engine: Engine, change: sqlite3.Row) -> None:
    """The code host would not merge a change that is still open at the commit that was checked.

    Most often the main branch moved on while it waited: other changes merged first. Which of three
    it was is found in the gate's own copy of the repository, and the ticket's thread says which:

    - it only fell behind -> the factory merges the main branch into it, sends that to the code
                             host and checks it again, including any required approval
    - it conflicts        -> its own session is woken with the files in conflict, to settle them
    - neither             -> the code host's own rules held it: the owner is asked, as before

    Each time is counted on the change (`main_updates`, `main_conflicts`) for the run report. After
    `MAX_ROUNDS` of them the owner is asked instead, so that a busy main branch cannot keep it going."""
    busy = f"merge:{change['ticket_id']}"
    rounds = change["main_updates"] + change["main_conflicts"]
    if rounds >= MAX_ROUNDS:
        _stop(
            engine,
            change,
            f"{NOT_MERGED}: the main branch moved on {rounds} times while it waited, "
            "and the factory stopped bringing it up to date.",
        )
        return
    with engine.store.read() as conn:
        if busy in engine.busy or not _current(conn, change):
            return
    repo, host = engine.repo_and_host(change["repo_id"])
    place = gate.path(engine.gate_dir, repo.id)
    engine.busy.add(busy)  # no other look reads the change as moved while it is brought up to date
    try:
        try:
            access = await host.git_access(repo)
            await gate.fetch_main(place, access, repo.main_branch)
            if await gate.head(place, change["branch"]) != change["head_commit"]:
                raise RuntimeError("its branch in the factory's copy is not at the commit that was checked")
            found = await gate.with_main(place, access, change["branch"], change["head_commit"], repo.main_branch)
        except Exception as problem:  # noqa: BLE001 - the owner is asked, with what went wrong
            traceback.print_exc()
            _stop(engine, change, f"{NOT_MERGED}, and the factory could not find out why: {problem}")
            return
        if found.state == "current":
            _stop(
                engine,
                change,
                f"{NOT_MERGED}: the code host refused it, though it is up to date with the main "
                "branch and has no conflict. The code host's own rules may ask for more, such as a person's review.",
            )
        elif found.state == "conflict":
            _conflicts(engine, change, list(found.files), await gate.head(place, repo.main_branch) or "")
        else:
            await _brought_up_to_date(engine, change, repo, found.commit)
    finally:
        engine.busy.discard(busy)
    engine.poke()  # a woken session is queued to carry on


async def _brought_up_to_date(engine: Engine, change: sqlite3.Row, repo: Repo, commit: str) -> None:
    """Send the new revision on. Neither checks nor approval carry over."""
    ticket_id, main = change["ticket_id"], repo.main_branch
    sent = await engine.forward(repo.id, change["branch"])
    if sent != "sent":
        _stop(
            engine,
            change,
            f"{NOT_MERGED}: it fell behind {main}, and the factory merged {main} into it, "
            f"but could not send that to the code host ({sent}).",
        )
        return
    words = (
        f"The main branch moved on while the change waited, and the code host would not merge it as it was. "
        f"There was no conflict: the factory brought the change up to date with {main} (commit {commit[:12]}) "
        "and is running its checks again."
    )
    if change["state"] == "approval":
        words += " You will need to approve the new revision."
    with engine.store.write() as conn:
        if not _current(conn, change):
            return
        conn.execute(
            "UPDATE changes SET head_commit = ?, checks_since = ?, checks = '[]', main_updates = main_updates + 1, "
            "approved_by = NULL, approved_commit = NULL WHERE id = ?",
            (commit, now(), change["id"]),
        )
        if change["state"] != "checks":
            work.set_state(conn, ticket_id, "checks")
        work.comment(conn, ticket_id, "factory", "Factory", words)


def _conflicts(engine: Engine, change: sqlite3.Row, files: list[str], main: str) -> None:
    """The change conflicts with the main branch: its own session settles it, told which files."""
    ticket_id = change["ticket_id"]
    if change["main_updates"] + change["main_conflicts"] >= MAX_ROUNDS:
        _stop(engine, change, f"{NOT_MERGED}: repeated conflicts with the main branch.")
        return
    listed = "\n".join(f"- {name}" for name in files) or "- (git named no file)"
    with engine.store.write() as conn:
        if not _current(conn, change):
            return
        session = _parked(conn, ticket_id)
        previous = conn.execute(
            "SELECT 1 FROM verifications WHERE change_id = ? AND head_commit = ? AND main_commit = ? "
            "AND decision = 'repair'", (change["id"], change["head_commit"], main)
        ).fetchone()
        if session is None or previous:
            verification.record(conn, change, main, verification.CONFLICT, "stop")
            reason = f"{NOT_MERGED}: it conflicts with the main branch, in:\n{listed}\n"
        else:
            conn.execute("UPDATE changes SET main_conflicts = main_conflicts + 1 WHERE id = ?", (change["id"],))
            message = (
                "Your change could not be merged: the main branch moved on while it waited, and your change "
                f"conflicts with it, in:\n{listed}\n\n"
                "Fetch, merge the main branch into your branch, settle the conflicts, run the checks, push, and "
                f"report done again with `factory report --done`. Change nothing else.\n\n{guide.SHIP_REVIEW}"
            )
            conn.execute(
                "UPDATE sessions SET state = 'queued', reported_done = 0, pending_message = ? WHERE id = ?",
                (message + work.pull_first(change), session["id"]),
            )
            builds.concluded(conn, change["id"], "cancelled", verification.CONFLICT)
            work.set_state(conn, ticket_id, "working", why=verification.CONFLICT)
            verification.record(conn, change, main, verification.CONFLICT, "repair")
            work.comment(
                conn,
                ticket_id,
                "factory",
                "Factory",
                f"The main branch moved on while the change waited, and the change conflicts with it, in:\n{listed}\n"
                "The factory sent it back to the agent to settle.",
            )
            return
    _stop(engine, change, reason)



async def _finish(
    engine: Engine, change: sqlite3.Row, merged: str, by: str, *, external: ChangeStatus | None = None
) -> bool:
    """One completion path for both host and Foreman merges. Only an owner approval can adopt a new setup script."""
    ticket_id = change["ticket_id"]
    warning = ""
    size = await _size(engine, change)
    if external:
        repo, _ = engine.repo_and_host(change["repo_id"])
        warning = await _merge_warning(engine, change, repo, external, by)
    with engine.store.write() as conn:
        if not _current(conn, change):
            return False
        at = (external and external.merged_at) or now()
        conn.execute("UPDATE changes SET merged_at = ? WHERE id = ?", (at, change["id"]))
        if size is not None:
            conn.execute(
                "UPDATE changes SET files_changed = ?, lines_added = ?, lines_removed = ? WHERE id = ?",
                (*size, change["id"]),
            )
        if external:
            verification.record(conn, change, external.base_commit, "Merged outside Foreman.", "outside")
            builds.concluded(conn, change["id"], "cancelled", warning)
            work.comment(conn, ticket_id, "factory", work.FACTORY, warning)
        session = _parked(conn, ticket_id)
        if session:
            conn.execute("UPDATE sessions SET state = 'done', ended_at = ? WHERE id = ?", (now(), session["id"]))
        work.set_state(conn, ticket_id, "done", by)
        notify.about(conn, "merged", ticket_id, warning)
    try:  # what runs on the main branch for the commit the merge made is watched from here on
        await after_merge.merged(engine, change["id"], change["repo_id"], merged)
    except Exception:  # noqa: BLE001 - the change is merged all the same; only its watch could not begin
        traceback.print_exc()
    try:  # a merge may have changed the repository's setup script, or brought its first one
        await images.merged(engine, ticket_id, change["repo_id"], work.FACTORY if external else by)
    except Exception:  # noqa: BLE001 - the change is merged all the same; the image is built when next needed
        traceback.print_exc()
    return True


async def approve(engine: Engine, ticket_id: int, commit: str, owner: str) -> None:
    """The owner approves the change as they saw it: merge that exact commit."""
    with engine.store.read() as conn:
        ticket = conn.execute("SELECT state FROM tickets WHERE id = ?", (ticket_id,)).fetchone()
        change = conn.execute(_WAITING + " AND t.id = ?", (ticket_id,)).fetchone()
    if ticket is None:
        raise Refused("no_such_ticket", "There is no such ticket.", 404)
    if ticket["state"] != "approval" or change is None:
        raise Refused("not_waiting", "This ticket has no change waiting for approval.", 409)
    if commit != change["head_commit"]:
        raise Refused(
            "change_moved",
            "The change has moved since you looked at it. Look at it again, then approve what you see.",
            409,
        )
    merged = await _look(engine, change, owner)
    if not merged:
        with engine.store.read() as conn:
            now_in = conn.execute("SELECT state FROM tickets WHERE id = ?", (ticket_id,)).fetchone()["state"]
        if now_in == "checks":
            message = "The change needs fresh checks. Review it and approve the new revision when they finish."
            raise Refused("change_updated", message, 409)
        if now_in == "working":
            message = "The change went back to the agent. Refresh the ticket to see why."
            raise Refused("change_conflicts", message, 409)
        raise Refused("not_waiting", "The change could not be approved. Refresh the ticket to see what happened.", 409)
