"""After the merge: what ran on a repository's main branch for a merged change, and how it ended.

The factory does not deploy, and it does not know which pipeline of a repository is its deploy.
When a change merges, the merge makes one commit on the main branch, and the Engine watches
everything the code host reports as run for that commit: every pipeline, with nothing to set up.
It keeps one record per merged change: the commit, what ran, and the outcome. It never starts,
stops or repeats a run, and it undoes no merge.

The code host reports these runs through the same interface as a change's checks (`CodeHost.checks`).

A record is `watching`, and then one of:

- `passed`: everything that ran is over, and nothing failed.
- `failed`: everything that ran is over, and something failed. The owner is told once, the first
  time a failed run is seen, which may be while others are still running.
- `nothing`: nothing was reported for the commit.
- `gave_up`: something was still running when the factory stopped watching.

A run cancelled because a newer commit reached the main branch is not a failure by itself. A
repository's pipeline may cancel its older run on the main branch when a newer push arrives (on
GitHub, a workflow's `concurrency` with `cancel-in-progress`), and the newer commit holds the
merged code. So for each cancelled run, the newer commits on the main branch are read, nearest
first, for the run of the same name that was not cancelled in its turn; that run replaced it, and
is kept with it (`replaced_by`). A replaced run counts as its replacement does: running while it
runs, passed when it passed, failed when it failed. A cancelled run with no such replacement,
cancelled by hand, by a time limit or a restart, failed.

The timing. A run can start some time after the merge, so:

- with nothing reported yet, the watch waits `NOTHING_AFTER` seconds after the merge before it
  says that nothing ran;
- once everything seen is over, it waits `SETTLE` seconds more with nothing new before it takes
  the outcome, because one pipeline may start another when it ends;
- it gives up `after_merge_minutes` after the merge (a setting, an hour unless changed).

A record that is being watched is read every `LOOK_SOON` seconds. While its connection's
notifications are arriving, each one about the repository makes the read due at once, and the
timer slows to `LOOK_SOON_NOTIFIED`. Such a notification also has a record that ended without
passing read once more, for a day after its merge, so that a run the owner ran again on the code
host is seen. The owner can ask for the same from the ticket at any time (`look_again`).

A record that failed or was given up on waits in the overview's "needs you" while it is the
newest of its repository: a later merge whose runs passed says the main branch is well again.

In development mode the stand-in code host cannot merge, so a ticket is done when its change is
open. There the watch begins at that moment, for the change's own commit, and reads the runs the
stand-in host was told of (`LocalCodeHost.report_run`), so the whole path can be seen.
"""

from __future__ import annotations

import json
import sqlite3
import time
from typing import TYPE_CHECKING

from factory import gate, hooks, notify, settings
from factory.auth import Refused
from factory.store import hint, now, seconds

if TYPE_CHECKING:
    from factory.engine import Engine

LOOK_SOON = 30.0  # seconds between two reads of a record that is being watched
LOOK_SOON_NOTIFIED = 300.0  # ...while its connection is notifying and its checks pass (`factory.hooks`)
LOOK_AGAIN = 60.0  # ...after a read that failed
NOTHING_AFTER = 300  # seconds after the merge with nothing reported before it is said that nothing ran
SETTLE = 180  # seconds everything seen must have been over, with nothing new, before the outcome is taken
RELOOK_FOR = 24 * 3600  # seconds after a merge in which a notification has an ended record read again
PAGE = 50  # records in one page of the list
WATCHING, PASSED, FAILED_STATE, NOTHING, GAVE_UP = "watching", "passed", "failed", "nothing", "gave_up"
STATES = (WATCHING, PASSED, FAILED_STATE, NOTHING, GAVE_UP)
OPEN = (FAILED_STATE, GAVE_UP)  # states that need the owner, while the record is its repository's newest
FAILED = {"failure", "timed_out", "cancelled", "action_required", "startup_failure"}  # a run that did not pass
LATER = 20  # newer commits on the main branch read, at most, for the run that replaced a cancelled one
NEXT_STEP = (
    "Open what failed on the code host, then fix it or run it again there. The factory runs nothing on the "
    "main branch and undoes no merge."
)


# --- beginning a watch ------------------------------------------------------------------------------


def begin(conn: sqlite3.Connection, change_id: int, repo_id: int, commit: str, at: str | None = None) -> None:
    """A change merged, making `commit` on the main branch: watch what runs for it. Once per change."""
    at = at or now()
    conn.execute(
        "INSERT INTO after_merges (change_id, repo_id, head_commit, state, merged_at, watch_since) "
        "VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT (change_id) DO NOTHING",
        (change_id, repo_id, commit, WATCHING, at, at),
    )


async def merged(engine: Engine, change_id: int, repo_id: int, commit: str) -> None:
    """A change just merged. `commit` is the commit the merge made, as the code host said; when it
    did not say, the main branch is fetched and the commit it stands at now is taken, which holds
    the change."""
    if not commit:
        repo, host = engine.repo_and_host(repo_id)
        gate_path = await gate.ensure(engine.gate_dir, repo.id)
        await gate.fetch_main(gate_path, await host.git_access(repo), repo.main_branch)
        commit = await gate.head(gate_path, repo.main_branch) or ""
    with engine.store.write() as conn:
        begin(conn, change_id, repo_id, commit)
    engine.poke()


# --- watching ---------------------------------------------------------------------------------------


def expect(engine: Engine, repo_id: int) -> None:
    """Something happened in this repository: read its records on the next pass, not when the
    timer says. The read is `watch`'s own, so a notification can cause nothing a timer could not."""
    engine.after_merge_due.add(repo_id)
    engine.poke()


async def watch(engine: Engine, force: bool = False) -> None:
    """Read every record whose time has come. One record's trouble does not stop the others; why
    it could not be read is kept with its repository. One pass at a time."""
    if "after_merge" in engine.busy:
        return
    engine.busy.add("after_merge")
    try:
        hinted, engine.after_merge_due = engine.after_merge_due, set()
        with engine.store.read() as conn:
            watching = conn.execute("SELECT * FROM after_merges WHERE state = ? ORDER BY id", (WATCHING,)).fetchall()
            ended = []
            if hinted:  # a run may have been run again: one more read of what ended without passing
                marks = ",".join("?" * len(hinted))
                ended = conn.execute(
                    "SELECT * FROM after_merges WHERE state IN ('failed', 'nothing', 'gave_up') "
                    f"AND repo_id IN ({marks}) ORDER BY id",
                    tuple(hinted),
                ).fetchall()
                ended = [row for row in ended if seconds(row["merged_at"]) <= RELOOK_FOR]
        for record in watching:
            due = force or record["repo_id"] in hinted or time.monotonic() >= engine.looked.get(record["id"], 0.0)
            if due:
                await _visit(engine, record)
        for record in ended:
            await _visit(engine, record, at_once=True)
    finally:
        engine.busy.discard("after_merge")


async def _visit(engine: Engine, record: sqlite3.Row, at_once: bool = False) -> None:
    problem = ""
    try:
        await _read(engine, record, at_once)
    except Exception as failed:  # noqa: BLE001 - one repository that cannot be read must not stop the others
        problem = (str(failed) or type(failed).__name__)[:300]
    with engine.store.read() as conn:
        link = conn.execute("SELECT connection_id FROM repos WHERE id = ?", (record["repo_id"],)).fetchone()
    notified = link is not None and hooks.slow(engine, link["connection_id"])
    wait = LOOK_AGAIN if problem else LOOK_SOON_NOTIFIED if notified else LOOK_SOON
    engine.looked[record["id"]] = time.monotonic() + wait
    with engine.store.write() as conn:  # written only when it changes: a quiet watch tells no page anything
        conn.execute(
            "UPDATE repos SET after_merge_looked_at = ?, after_merge_problem = ? WHERE id = ? "
            "AND after_merge_problem != ?",
            (now(), problem, record["repo_id"], problem),
        )


def _plain(runs: list[dict]) -> list[dict]:
    """What ran, as it is kept: each run's name, status, conclusion and link, in a steady order."""
    kept = [
        {
            "name": str(run.get("name") or ""),
            "status": str(run.get("status") or ""),
            "conclusion": run.get("conclusion"),
            "url": run.get("url") or "",
        }
        for run in runs
    ]
    return sorted(kept, key=lambda run: (run["name"], run["url"]))


def _cancelled(run: dict) -> bool:
    return run.get("status") == "completed" and run.get("conclusion") == "cancelled"


def fails(run: dict) -> bool:
    """Whether a run counts as failed. One cancelled for a newer commit counts as the run that
    replaced it: failed only once that ended without passing."""
    after = run.get("replaced_by")
    if after and _cancelled(run):
        return after["status"] == "completed" and after["conclusion"] in FAILED
    return run["conclusion"] in FAILED


def going(run: dict) -> bool:
    """Whether a run is not over: itself, or the run that replaced it."""
    after = run.get("replaced_by")
    return run["status"] != "completed" or bool(after and _cancelled(run) and after["status"] != "completed")


async def _replace(engine: Engine, repo, host, commit: str, runs: list[dict]) -> list[dict]:
    """Each cancelled run, with the run that replaced it on a newer commit of the main branch, when
    there is one: the nearest newer commit whose run of the same name was not cancelled too."""
    wanted = {run["name"] for run in runs if _cancelled(run)}
    if not wanted:
        return runs
    gate_path = await gate.ensure(engine.gate_dir, repo.id)
    await gate.fetch_main(gate_path, await host.git_access(repo), repo.main_branch)
    found: dict[str, dict] = {}
    for later in (await gate.after(gate_path, repo.main_branch, commit))[:LATER]:
        if wanted <= found.keys():
            break
        for run in _plain(await host.checks(repo, later)):
            if run["name"] in wanted and run["name"] not in found and not _cancelled(run):
                found[run["name"]] = {"commit": later} | {k: run[k] for k in ("status", "conclusion", "url")}
    return [
        run | {"replaced_by": found[run["name"]]} if _cancelled(run) and run["name"] in found else run for run in runs
    ]


def outcome(runs: list[dict], watched: int, quiet: int | None, minutes: int, at_once: bool = False) -> tuple[str, str]:
    """Where a record stands, and why, from what ran. `watched` is the seconds since its watch
    began, `quiet` the seconds since everything seen was over (None: something is running, or
    nothing was seen), `minutes` the limit on a watch. `at_once` takes what is seen now as the
    whole answer, for a record that is only looked at again."""
    running = [run["name"] for run in runs if going(run)]
    if not runs:
        if at_once or watched >= NOTHING_AFTER:
            return NOTHING, "Nothing ran on the main branch for this commit."
        return WATCHING, ""
    if running:
        if watched > minutes * 60:
            still = f"Still running after {minutes} minutes, when the factory stopped watching"
            return GAVE_UP, f"{still}: {_names(running)}."
        return WATCHING, ""
    if not at_once and (quiet is None or quiet < SETTLE):
        return WATCHING, ""
    return (FAILED_STATE if any(fails(run) for run in runs) else PASSED), ""


async def _read(engine: Engine, record: sqlite3.Row, at_once: bool = False) -> None:
    """Read what ran for one record's commit, and keep it with what follows from it: the state,
    and the word to the owner the first time something failed."""
    if not record["head_commit"]:
        return  # the commit is not known: there is nothing to ask about
    repo, host = engine.repo_and_host(record["repo_id"])
    commit = record["head_commit"]
    runs = await _replace(engine, repo, host, commit, _plain(await host.checks(repo, commit)))
    with engine.store.write() as conn:
        kept = conn.execute("SELECT * FROM after_merges WHERE id = ?", (record["id"],)).fetchone()
        if kept is None:
            return
        limit = settings.read(conn)["after_merge_minutes"]
        same = json.dumps(runs) == kept["runs"]
        over = bool(runs) and not any(going(run) for run in runs)
        quiet_since = (kept["quiet_since"] if same and kept["quiet_since"] else now()) if over else None
        state, reason = outcome(
            runs, seconds(kept["watch_since"]), seconds(quiet_since) if quiet_since else None, limit, at_once
        )
        if same and state == kept["state"] and (quiet_since is None) == (kept["quiet_since"] is None):
            return  # nothing moved since it was last read: nothing is written, and no page is told
        if kept["state"] != WATCHING and state == WATCHING:  # run again on the code host: watched afresh
            conn.execute("UPDATE after_merges SET watch_since = ? WHERE id = ?", (now(), kept["id"]))
        ended = None if state == WATCHING else kept["ended_at"] if state == kept["state"] else now()
        conn.execute(
            "UPDATE after_merges SET runs = ?, state = ?, reason = ?, quiet_since = ?, seen_at = ?, ended_at = ? "
            "WHERE id = ?",
            (json.dumps(runs), state, reason, quiet_since, now(), ended, kept["id"]),
        )
        conn.execute(
            "UPDATE connections SET heard_at = ? WHERE id = (SELECT connection_id FROM repos WHERE id = ?)",
            (now(), kept["repo_id"]),
        )
        ticket = conn.execute("SELECT ticket_id FROM changes WHERE id = ?", (kept["change_id"],)).fetchone()
        if ticket:
            hint(conn, "ticket", ticket["ticket_id"])
        failed = [run for run in runs if fails(run)]
        if failed and not kept["notified"] and ticket:
            conn.execute("UPDATE after_merges SET notified = 1 WHERE id = ?", (kept["id"],))
            notify.about(
                conn, "after_merge", ticket["ticket_id"], f"On the main branch of {repo.host_ref}: {_failed(failed)}."
            )


async def look_again(engine: Engine, ticket_id: int) -> None:
    """The owner asks what ran after this ticket's newest merge, as it stands now. What is read is
    taken as it is: something still running is watched afresh, and anything else is the outcome."""
    with engine.store.read() as conn:
        record = _newest(conn, ticket_id)
    if record is None:
        message = "Nothing of this ticket has merged, or its merge was not watched, so there is nothing to look at."
        raise Refused("not_merged", message, 409)
    try:
        await _read(engine, record, at_once=True)
    except Exception as problem:  # noqa: BLE001 - whatever went wrong is what the owner needs to read
        words = f"What ran after the merge could not be read from the code host: {problem}"
        raise Refused("host_unreachable", words, 503) from problem
    engine.poke()


# --- what the Console shows ---------------------------------------------------------------------


def _names(names: list[str], most: int = 6) -> str:
    more = f" and {len(names) - most} more" if len(names) > most else ""
    return ", ".join(names[:most]) + more


def _and(names: list[str]) -> str:
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}"


def _failed(runs: list[dict]) -> str:
    def said(run: dict) -> str:
        after = run.get("replaced_by")
        if after and _cancelled(run):
            return f"{run['name']} (cancelled, then {after['conclusion']} on a newer commit, {after['commit'][:7]})"
        return f"{run['name']} ({run['conclusion']})"

    return _names([said(run) for run in runs]) + " failed"


def _replaced(runs: list[dict], ended: bool) -> list[tuple[list[str], str]]:
    """The cancelled runs that a run on a newer commit replaced, by that commit: those whose
    replacement passed (`ended`), or those whose replacement is still going."""
    by: dict[str, list[str]] = {}
    for run in runs:
        after = run.get("replaced_by")
        if after and _cancelled(run) and not fails(run) and (after["status"] == "completed") == ended:
            by.setdefault(after["commit"][:7], []).append(run["name"])
    return [(names, commit) for commit, names in by.items()]


def _replaced_words(runs: list[dict]) -> str:
    """A sentence for each newer commit whose runs replaced cancelled ones of this merge."""
    said = [
        f" {_and(names)} {'was' if len(names) == 1 else 'were'} cancelled for a newer commit, {commit}, "
        f"which passed {'it' if len(names) == 1 else 'them'}."
        for names, commit in _replaced(runs, ended=True)
    ]
    said += [
        f" {_and(names)} {'was' if len(names) == 1 else 'were'} cancelled and replaced by the run for a newer commit, "
        f"{commit}, which is still running."
        for names, commit in _replaced(runs, ended=False)
    ]
    return "".join(said)


def in_words(state: str, reason: str, runs: list[dict]) -> str:
    """One record in one sentence, and one more for each newer commit whose runs replaced cancelled ones."""
    running = [run["name"] for run in runs if run["status"] != "completed"]
    failed = [run for run in runs if fails(run)]
    if state == PASSED:
        replaced = {run["name"] for run in runs if run.get("replaced_by") and _cancelled(run)}
        passed = [run["name"] for run in runs if run["name"] not in replaced]
        if not passed:
            return f"After the merge, on the main branch:{_replaced_words(runs)}"
        everything = f"Everything that ran on the main branch after the merge passed: {_names(passed)}."
        return everything + _replaced_words(runs)
    if state == FAILED_STATE:
        return f"After the merge, on the main branch: {_failed(failed)}."
    if state == NOTHING:
        return "Nothing ran on the main branch after the merge."
    if state == GAVE_UP:
        return reason
    so_far = f" So far: {_failed(failed)}." if failed else ""
    if running:
        return f"Running on the main branch after the merge: {_names(running)}.{so_far}{_replaced_words(runs)}"
    if any(going(run) for run in runs):
        return f"Waiting for a newer commit's runs.{so_far}{_replaced_words(runs)}"
    if runs:
        return f"Everything that ran so far is over. Waiting a little in case more starts.{so_far}"
    return "Nothing has run on the main branch for this merge yet."


def _one(row: sqlite3.Row) -> dict:
    runs = json.loads(row["runs"])
    return {
        "id": row["id"],
        "change_id": row["change_id"],
        "repo_id": row["repo_id"],
        "commit": row["head_commit"],
        "state": row["state"],
        "summary": in_words(row["state"], row["reason"], runs),
        "runs": runs,
        "failed": [run for run in runs if fails(run)],
        "running": [run["name"] for run in runs if run["status"] != "completed"],
        "merged_at": row["merged_at"],
        "seen_at": row["seen_at"],  # when the code host last said something new of it; None: nothing yet
        "ended_at": row["ended_at"],  # when the outcome was taken; None while it is watched
    }


def _newest(conn: sqlite3.Connection, ticket_id: int) -> sqlite3.Row | None:
    return conn.execute(
        "SELECT m.* FROM after_merges m JOIN changes c ON c.id = m.change_id WHERE c.ticket_id = ? "
        "ORDER BY m.id DESC LIMIT 1",
        (ticket_id,),
    ).fetchone()


def of_ticket(conn: sqlite3.Connection, ticket_id: int) -> dict | None:
    """What ran after the merge of a ticket's newest merged change. None: nothing of it has merged,
    or its merge was not watched."""
    row = _newest(conn, ticket_id)
    return _one(row) if row else None


JOINED = (
    "SELECT m.*, c.url AS change_url, c.host_number AS change_number, t.id AS ticket_id, t.key AS ticket_key, "
    "t.title AS ticket_title, t.kind AS ticket_kind, r.host_ref AS repo, r.project_id, a.name AS project, "
    "NOT EXISTS (SELECT 1 FROM after_merges n WHERE n.repo_id = m.repo_id AND n.id > m.id) AS newest "
    "FROM after_merges m JOIN changes c ON c.id = m.change_id JOIN tickets t ON t.id = c.ticket_id "
    "JOIN repos r ON r.id = m.repo_id JOIN projects a ON a.id = r.project_id "
)


def _listed(row: sqlite3.Row) -> dict:
    return _one(row) | {
        "ticket_id": row["ticket_id"],
        "ticket_key": row["ticket_key"],
        "ticket_title": row["ticket_title"],
        "ticket_kind": row["ticket_kind"],
        "project": row["project"],
        "project_id": row["project_id"],
        "repo": row["repo"],
        "change_url": row["change_url"],
        "change_number": row["change_number"],
        "needs_you": bool(row["newest"]) and row["state"] in OPEN,
    }


def listing(
    conn: sqlite3.Connection,
    project_id: int | None = None,
    repo_id: int | None = None,
    state: str | None = None,
    before: int | None = None,
    limit: int = PAGE,
) -> dict:
    """Every record, newest first, a page at a time: for the page after, ask again with `before`
    set to `next_before`. `problems` names each repository whose runs could not be read last time."""
    if state is not None and state not in STATES:
        raise Refused("bad_state", f"`state` is one of {', '.join(STATES)}. Got {state!r}.")
    limit = max(1, min(int(limit), 200))
    rows = conn.execute(
        f"{JOINED} WHERE (? IS NULL OR r.project_id = ?) AND (? IS NULL OR m.repo_id = ?) "
        "AND (? IS NULL OR m.state = ?) AND (? IS NULL OR m.id < ?) ORDER BY m.id DESC LIMIT ?",
        (project_id, project_id, repo_id, repo_id, state, state, before, before, limit + 1),
    ).fetchall()
    problems = conn.execute(
        "SELECT r.id AS repo_id, r.host_ref AS repo, r.project_id, a.name AS project, "
        "r.after_merge_problem AS problem, r.after_merge_looked_at AS looked_at "
        "FROM repos r JOIN projects a ON a.id = r.project_id "
        "WHERE r.after_merge_problem != '' AND (? IS NULL OR r.project_id = ?) ORDER BY r.id",
        (project_id, project_id),
    ).fetchall()
    return {
        "records": [_listed(row) for row in rows[:limit]],
        "next_before": rows[limit - 1]["id"] if len(rows) > limit else None,
        "problems": [dict(row) for row in problems],
    }


def needing(conn: sqlite3.Connection) -> list[dict]:
    """Records that wait on the owner: each repository's newest, when it failed or was given up on."""
    marks = ",".join("?" * len(OPEN))
    rows = conn.execute(
        f"{JOINED} WHERE m.state IN ({marks}) AND NOT EXISTS "
        "(SELECT 1 FROM after_merges n WHERE n.repo_id = m.repo_id AND n.id > m.id) ORDER BY m.id",
        OPEN,
    ).fetchall()
    return [
        {
            "ticket_id": row["ticket_id"],
            "key": row["ticket_key"],
            "title": row["ticket_title"],
            "project": row["project"],
            "project_id": row["project_id"],
            "kind": "after_merge",
            "ticket_kind": row["ticket_kind"],
            "next_step": NEXT_STEP,
            "since": row["ended_at"] or row["merged_at"],
            "after_merge": _listed(row),
        }
        for row in rows
    ]


def plain_state(conn: sqlite3.Connection, ticket_id: int) -> str:
    """For the run review's report: what ran after a ticket's newest merge, in a few words."""
    row = _newest(conn, ticket_id)
    if row is None:
        return "what ran after the merge was not watched"
    return state_words(row["state"], json.loads(row["runs"]))


def state_words(state: str, runs: list[dict]) -> str:
    failed = [run for run in runs if fails(run)]
    replaced = "".join(
        f"; {_and(names)} {'was' if len(names) == 1 else 'were'} cancelled, superseded by the run for a newer "
        f"commit, {commit}, which passed"
        for names, commit in _replaced(runs, ended=True)
    )
    return {
        PASSED: f"everything that ran after the merge passed{replaced}",
        FAILED_STATE: f"after the merge, {_failed(failed)}",
        NOTHING: "nothing ran after the merge",
        GAVE_UP: "what ran after the merge was still running when the factory stopped watching",
        WATCHING: "what ran after the merge is still being watched",
    }[state]

