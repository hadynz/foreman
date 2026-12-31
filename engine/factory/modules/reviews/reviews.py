"""The run review: an agent looks back over recent work for waste, and suggests tickets.

It is off unless the owner turns it on, because it spends tokens. When on, it runs once a day at
the hour set on the Run review page, by the server's own clock; the owner can also run one now.

A review is a ticket of kind `review` that belongs to no project, titled with its date. Its
session is a session like any other: it takes a slot, and runs with the review's pick or else the
Hard route. The Engine writes the facts it is to look at into its working folder as a file
(`run-report.md`), from the store alone. The agent reports what it found with `factory report`,
and files each fix it suggests with `factory ticket draft --project <name>`, naming the repository
with `--repo` where the project has several. Those drafts are children of the review, and they
stay drafts: nothing here starts work. The owner starts the ones they want.

One review never runs while another is going, whoever asked for it.

**Where it works.** A session needs a working copy and a push gate, and a review has no project.
So the factory keeps a small repository of its own on the server, holding one commit, and a
hidden row beside the projects that owns it, as the ideas repository has. The review's session
works in a copy of it. Nothing of any project is in it, and nothing a review writes there goes
anywhere else.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import UTC, datetime, timedelta
from itertools import groupby
from pathlib import Path
from typing import TYPE_CHECKING

from factory import after_merge, clock, modules, queue_waits, settings, verification, work
from factory.agents import prices
from factory.auth import Refused
from factory.connectors.local import MAIN
from factory.delivery import NOT_MERGED
from factory.modules.reviews import measures, test_time, timing
from factory.procs import Place
from factory.record import working_seconds
from factory.sessions import NOTHING_REPORTED, last_words
from factory.store import at, now, seconds
from factory.store.db import FORM

if TYPE_CHECKING:
    from factory.engine import Engine

DAYS = 3  # how far back a review looks
EARLIER = 30  # days of earlier reviews' suggestions it is shown, so that it does not repeat them
HOME = "factory-reviews"  # the factory's own repository, on this server, that a review's session works in
REPORT = "run-report.md"
GOING = ("ready", "working", "needs_owner", "checks", "approval")
PHASE_WORDS = {"ready": "up next", "needs_owner": "waiting on the owner", "approval": "waiting for approval"}
OWNERS = ("needs_owner", "approval")  # the states in which a ticket waits on the owner


# --- where a review's session works ---------------------------------------------------------------


async def ensure_home(engine: Engine) -> int:
    """The row beside the projects that run reviews belong to, made with its repository the first time."""

    def home(conn: sqlite3.Connection) -> sqlite3.Row | None:
        return conn.execute("SELECT id FROM projects WHERE ideas = ?", (work.REVIEWS,)).fetchone()

    with engine.store.read() as conn:
        found = home(conn)
    if found:
        return found["id"]
    host = engine.local_host
    host.root.mkdir(parents=True, exist_ok=True)
    host.root.chmod(0o700)
    if not host.path(HOME).exists():
        await host.create_repo(HOME, "Run reviews")
    with engine.store.write() as conn:
        found = home(conn)  # another call may have made it meanwhile
        if found:
            return found["id"]
        link = conn.execute("SELECT id FROM connections WHERE kind = 'internal'").fetchone()
        link_id = (
            link["id"]
            if link
            else conn.execute(
                "INSERT INTO connections (kind, role, label, created_at) VALUES ('internal', 'code_host', ?, ?)",
                ("The factory's own repositories", now()),
            ).lastrowid
        )
        project_id = conn.execute(
            "INSERT INTO projects (name, ideas, created_at) VALUES (?, ?, ?)", (work.REVIEWS_NAME, work.REVIEWS, now())
        ).lastrowid
        work.add_repo(conn, project_id, link_id, HOME, MAIN)
        return int(project_id)


# --- starting one ---------------------------------------------------------------------------------


def _since() -> str:
    return (datetime.now(UTC) - timedelta(days=DAYS)).strftime(FORM)


def going(conn: sqlite3.Connection) -> sqlite3.Row | None:
    """The review that is not over yet, if there is one."""
    marks = ",".join("?" * len(GOING))
    return conn.execute(
        f"SELECT id, key, state FROM tickets WHERE kind = 'review' AND state IN ({marks}) ORDER BY id LIMIT 1", GOING
    ).fetchone()


def _start(conn: sqlite3.Connection, project_id: int, by: str) -> int:
    live = going(conn)
    if live:
        waits = " It stopped and waits for you: close it, or start it again." if live["state"] == "needs_owner" else ""
        raise Refused("review_going", f"{live['key']} is not over yet, and one review runs at a time.{waits}", 409)
    worked = conn.execute(
        "SELECT 1 FROM turns u JOIN sessions s ON s.id = u.session_id JOIN tickets t ON t.id = s.ticket_id "
        "WHERE u.started_at >= ? AND t.kind != 'review' LIMIT 1",
        (_since(),),
    ).fetchone()
    if not worked:
        raise Refused(
            "nothing_to_review", f"No session has worked in the last {DAYS} days, so there is nothing to review.", 409
        )
    from factory import record  # noqa: PLC0415 - it uses this module's neighbours

    return work.add_ticket(
        conn,
        project_id,
        f"Run review, {record.today(clock.of(conn)).isoformat()}",
        f"Look back over the factory's work of the last {DAYS} days for waste, and suggest tickets where a fix "
        "would help.",
        "Findings reported, and a draft ticket for each fix worth making. Nothing is started.",
        by,
        start=True,
        source="factory",
        kind="review",
    )


async def run_now(engine: Engine, by: str) -> int:
    """Start a review now, whether or not the daily one is on. Returns its ticket."""
    project_id = await ensure_home(engine)
    with engine.store.write() as conn:
        modules.require(conn, "reviews")
        ticket_id = _start(conn, project_id, by)
    engine.poke()
    return ticket_id


async def due(engine: Engine) -> None:
    """Start today's review, once its hour has come, if the owner turned the daily review on.

    It is tried once a day. A day on which it could not start (one was still going, or nothing was
    worked on) is passed over, and why is kept for the owner to read."""
    with engine.store.read() as conn:
        if not modules.enabled(conn, "reviews"):
            return
        config = settings.read(conn)
        last = conn.execute("SELECT value FROM meta WHERE key = 'review_day'").fetchone()
    local = clock.now(clock.zone(config["time_zone"]))
    day = local.date().isoformat()
    if not config["review_on"] or local.hour < config["review_hour"] or (last and last["value"] == day):
        return
    if "review" in engine.busy:
        return
    engine.busy.add("review")
    try:
        project_id = await ensure_home(engine)
        with engine.store.write() as conn:
            if not modules.enabled(conn, "reviews"):
                return
            conn.execute(
                "INSERT INTO meta (key, value) VALUES ('review_day', ?) "
                "ON CONFLICT (key) DO UPDATE SET value = excluded.value",
                (day,),
            )
            try:
                _start(conn, project_id, "Factory")
            except Refused as passed:
                conn.execute(
                    "INSERT INTO events (at, kind, subject, details) VALUES (?, 'review_skipped', ?, ?)",
                    (now(), day, json.dumps({"why": passed.message})),
                )
        engine.poke()
    finally:
        engine.busy.discard("review")


# --- the facts a review looks at ------------------------------------------------------------------


def _span(total: float) -> str:
    """A length of time in words short enough for a table."""
    total = int(total)
    if total < 60:
        return f"{total}s"
    if total < 3600:
        return f"{total // 60}m"
    if total < 86400:
        return f"{total // 3600}h {total % 3600 // 60}m"
    return f"{total // 86400}d {total % 86400 // 3600}h"


def _in_phases(phases: list[sqlite3.Row], written: str) -> tuple[dict[str, int], list[tuple[str, str]]]:
    """The whole ticket to one cutoff, retaining each separate visit to Working."""
    spent: dict[str, int] = {}
    working = []
    for n, move in enumerate(phases):
        if n + 1 < len(phases):
            until = phases[n + 1]["at"]
        elif move["state"] in ("done", "closed"):
            continue
        else:
            until = written
        spent[move["state"]] = spent.get(move["state"], 0) + seconds(move["at"], until)
        if move["state"] == "working":
            working.append((move["at"], until))
    return spent, working


def _moved(updates: int, conflicts: int, stops: int) -> str:
    """How often the main branch moved under a waiting change, and how often the factory could not
    merge it and stopped to ask the owner (`factory.delivery`), in words."""

    def times(n: int) -> str:
        return f"{n} time{'' if n == 1 else 's'}"

    return (
        f"{times(updates)} the main branch moved on and the factory brought it up to date; "
        f"{times(conflicts)} it conflicted with the main branch and went back to the agent; "
        f"{times(stops)} it could not be merged and the factory stopped and asked the owner"
    )


def _projects(conn: sqlite3.Connection) -> list[str]:
    projects = []
    for project in conn.execute("SELECT id, name, earlier_names FROM active_projects ORDER BY name"):
        name = project["name"]
        earlier = [p["name"] for p in json.loads(project["earlier_names"]) if p["name"] != name]
        repos = []
        for repo in conn.execute(
            "SELECT host_ref, observed_ref, earlier_names FROM repos WHERE project_id = ? ORDER BY id", (project["id"],)
        ):
            ref = repo["observed_ref"] or repo["host_ref"]
            history = []
            for old in json.loads(repo["earlier_names"]):
                if old["repo"] != ref:
                    history.append(f"formerly {old['repo']}")
                if old["project"] != name and old["project"] not in earlier:
                    names = [p["name"] for p in old["names"]] + [old["project"]]
                    history.append(f"previously in {', '.join(dict.fromkeys(names))}")
            if ref != repo["host_ref"]:
                history.append(f"use {repo['host_ref']} for --repo")
            repos.append(ref + (f" [{', '.join(dict.fromkeys(history))}]" if history else ""))
        listed = name + (f" ({', '.join(repos)})" if repos else "")
        projects.append(listed + (f", formerly {', '.join(dict.fromkeys(earlier))}" if earlier else ""))
    return projects


# The tickets a report covers: every one that moved or was worked on since a time, given twice.
COVERED = (
    "t.kind != 'review' AND (EXISTS (SELECT 1 FROM ticket_phases p WHERE p.ticket_id = t.id AND p.at >= ?) "
    "OR EXISTS (SELECT 1 FROM turns u JOIN sessions s ON s.id = u.session_id WHERE s.ticket_id = t.id "
    "AND u.started_at >= ?))"
)


def up_next(conn: sqlite3.Connection) -> dict:
    """Why tickets waited in Up next, over the tickets the next report covers, with the figures it
    gives (`_up_next`), for the Run review page."""
    since = _since()
    ids = [row["id"] for row in conn.execute(
        f"SELECT t.id FROM tickets t JOIN projects a ON a.id = t.project_id WHERE {COVERED}", (since, since)
    )]
    found, _ = queue_waits.batch(conn, ids, now())
    return queue_waits.summary_for_console(found) | {"days": DAYS}


def report(conn: sqlite3.Connection, review_id: int | None = None) -> str:
    """The last days' work as a file of facts, from the store alone: nothing here is a judgement."""
    written = now()
    since = _since()
    config = settings.read(conn)
    tickets = conn.execute(
        "SELECT t.id, t.key, t.title, t.kind, t.state, t.source, t.prototype_first, t.repo_id, "
        "(SELECT min(p.at) FROM ticket_phases p WHERE p.ticket_id = t.id AND p.state = 'working') AS first_work, "
        f"(SELECT p.key FROM tickets p WHERE p.id = t.parent_id) AS parent, {work.PROJECT_OF} FROM tickets t "
        f"JOIN projects a ON a.id = t.project_id WHERE {COVERED} ORDER BY t.id",
        (since, since),
    ).fetchall()
    projects = _projects(conn)
    held = conn.execute(
        "SELECT label, held_until, held_reason FROM accounts WHERE held_until > ? ORDER BY id", (now(),)
    ).fetchall()
    out = [
        "# Run report",
        "",
        f"Written {written} (UTC) from the factory's own record. It covers every ticket that moved or was worked on "
        f"since {since}, {len(tickets)} in all. All times are UTC. A start is the first move to Working. "
        "Phase and turn times cover each ticket's whole life. Working is elapsed time in that state. "
        "Coverage counts overlapping turns once, including machine waits. Uncovered time has no recorded cause. "
        "Turn work sums timed turns less machine waits. It excludes uncovered time. "
        "Estimates use standard short-context API list prices and short cache writes, separate from reported cost. "
        "Test time counts elapsed seconds of recognized local test commands, counting overlaps once. "
        "A 0 is a count that was kept and "
        "came to nothing; what was not kept is said to be not recorded or not reported.",
        "",
        "## The factory",
        "",
        f"- Slots (agent sessions that may be working at the same time; one that waits holds none): {config['slots']}",
        f"- The queue is {'paused' if config['paused'] else 'not paused'}",
        f"- A turn is stopped after {config['turn_minutes']} minutes; a job on a connected machine after "
        f"{config['job_minutes']} minutes",
        "- Projects, each with its repositories (name the project with `--project` when you file a suggestion, "
        f"and one of its repositories with `--repo` when it has several): {'; '.join(projects) or 'none'}",
    ]
    out += [f"- The account {row['label']} is held until {row['held_until']}: {row['held_reason']}" for row in held]
    totals = {
        "turns": 0,
        "work": 0,
        "untimed": 0,
        "owner": 0,
        "input": 0,
        "output": 0,
        "failed": 0,
        "unreported": 0,
        "updates": 0,
        "conflicts": 0,
        "withdrawn": 0,
        "withdrawn_time": 0,
        "before_approval": 0,
        "unsupported": 0,
        "holds": 0, "resumes": 0, "recovery": 0, "retry_wait": 0, "start_wait": 0, "forced": 0,
        "outside": 0, "bypassed": 0, "still_held": 0, "recovered": 0,
        "rounds": 0,
        "not_started": 0,
        "stops": 0,
        "stopped_tickets": 0,
    }
    totals |= {"cost": 0.0, "priced": 0, "unpriced": 0, "unpriced_input": 0}
    queue, visits = queue_waits.batch(conn, [ticket["id"] for ticket in tickets], written)
    body: list[str] = []
    for ticket in tickets:
        body += ["", *_ticket(conn, ticket, totals, written, visits[ticket["id"]])]
    out += [
        "",
        "## In all",
        "",
        f"- Turns: {totals['turns']}, {timing.turn_time(totals['turns'], totals['work'], totals['untimed'])}",
        f"- Tokens: {totals['input']} in, {totals['output']} out",
        f"- Cost reported: ${totals['cost']:.2f}, by {totals['priced']} sessions. Sessions that reported no cost in "
        f"money: {totals['unpriced']}, using {totals['unpriced_input']} tokens in"
        + (f" ({totals['unpriced_input'] * 100 // totals['input']}% of all)" if totals["input"] else ""),
        f"- Time tickets waited on the owner: {_span(totals['owner'])}",
        f"- Unsupported no-check approvals: {totals['unsupported']} in {totals['rounds']} "
        f"check round{'' if totals['rounds'] == 1 else 's'} "
        "(Foreman baseline: 3 in 47 rounds).",
        f"- Conflict returns: {totals['before_approval']} before approval or on automatic merge. "
        f"Approvals withdrawn for conflict: {totals['withdrawn']} "
        f"({_span(totals['withdrawn_time'])} excluded from owner wait). "
        f"Timing unrecorded: {totals['conflicts'] - totals['withdrawn'] - totals['before_approval']}.",
        f"- Verification recovery: holds {totals['holds']}, retries requested {totals['resumes']}, "
        f"verified {totals['recovered']}, unresolved {totals['still_held']}. "
        f"Time in Checks: {timing.duration(totals['recovery'])} "
        f"(including {timing.duration(totals['retry_wait'])} waiting for retry). "
        f"Waiting for Start: {timing.duration(totals['start_wait'])}. "
        f"Total held: {timing.duration(totals['recovery'] + totals['start_wait'])}. "
        f"Forced starts: {totals['forced']}. Outside merges: {totals['outside']} "
        f"(approval bypasses: {totals['bypassed']}).",
        "- Verification baseline (five stops): 20m 58s in Checks, 1h 36m 49s waiting for Start, "
        "1h 57m 47s total held, 5 forced starts and 2 outside merges (1 approval bypass).",
        f"- Sessions that stopped without finishing: {totals['failed']}",
        f"- Turns that ended without asking a question or reporting the work done: {totals['unreported']} "
        "(the first in a session is followed by a reminder in the same session)",
        "- Changes the code host would not merge as they were: "
        f"{_moved(totals['updates'], totals['conflicts'], totals['stops'])}"
        f" (stopped on {totals['stopped_tickets']} ticket{'' if totals['stopped_tickets'] == 1 else 's'})",
        f"- Runs of checks that could not run (never given a runner; not failures of the change): "
        f"{totals['not_started']}",
        "",
        *_up_next(queue),
        "",
        "## Tickets",
        *body,
    ]
    cutoff = (at(written) - timedelta(days=EARLIER)).strftime(FORM)
    out += ["", "## What earlier reviews suggested", ""]
    out += _earlier(conn, review_id, cutoff, tickets, written) or ["None."]
    return "\n".join(out) + "\n"


def _earlier(
    conn: sqlite3.Connection, review_id: int | None, cutoff: str, tickets: list[sqlite3.Row], written: str
) -> list[str]:
    rows = conn.execute(
        f"SELECT t.key, t.title, t.state, t.wanted, t.done_when, {work.REPO_OF}, {work.PROJECT_OF}, r.key AS review, "
        "m.measures, "
        "(SELECT max(p.at) FROM ticket_phases p WHERE p.ticket_id = t.id AND p.state = 'done') AS completed "
        "FROM tickets t JOIN tickets r ON r.id = t.parent_id JOIN projects a ON a.id = t.project_id "
        "LEFT JOIN review_measures m ON m.ticket_id = t.id "
        "WHERE r.kind = 'review' AND r.id != ? AND (t.created_at >= ? OR completed >= ?) ORDER BY t.id",
        (review_id or 0, cutoff, cutoff),
    )
    lines, gaps = [], []
    new = intact = older = 0
    for row in rows:
        lines.append(f"- {row['key']} ({row['project']}, from {row['review']}, now {row['state']}): {row['title']}")
        if row["state"] != "done":
            continue
        completed = row["completed"]
        lines.append(f"  - Completed {completed or 'at an unknown time'}")
        if row["measures"] is None:
            older += 1
            readings = measures.summary(row["wanted"], row["done_when"])
            readings.append("Older suggestion. Target unknown.")
            complete = False
        else:
            new += 1
            readings, missing = measures.recorded(row["measures"])
            if not row["repo"]:
                missing.append("missing repository")
            gaps.extend(f"- {row['key']} — {gap}." for gap in missing)
            complete = not missing
            if complete:
                intact += 1
        lines.extend(f"  - {item}" for item in readings)
        lines.append(f"  - Repository: {row['repo'] or 'unknown'}")
        if not completed:
            lines.append("  - Elapsed time and later starts unknown.")
            continue
        elapsed = seconds(completed, written)
        if row["repo_id"] is None:
            lines.append(f"  - Elapsed: {_exact(elapsed)}. Later starts unknown.")
            continue
        later = [
            t["key"] for t in tickets
            if t["repo_id"] == row["repo_id"] and t["first_work"] and completed < t["first_work"] <= written
        ]
        listed = ", ".join(later[:12]) or "none"
        if len(later) > 12:
            listed += f" and {len(later) - 12} more"
        lines.append(f"  - Later starts in this report (same repository): {listed}")
        status = f"Elapsed: {_exact(elapsed)}. Later first starts: {len(later)}."
        needs = []
        if elapsed < 86400:
            needs.append(_exact(86400 - elapsed) + " more")
        if len(later) < 3:
            needs.append(f"{3 - len(later)} more start{'s' if len(later) != 2 else ''}")
        if needs:
            status += f" Too early to compare. Needs {' and '.join(needs)}."
        elif complete:
            status += " Ready to compare."
        lines.append(f"  - {status}")
    if not lines:
        return []
    summary = (
        f"{intact} of {new} new completed suggestions have all their measures."
        if new else "No new completed suggestions."
    )
    return [
        summary + f" Older completions excluded: {older}.",
        *gaps,
        "Compare after 24 hours and at least 3 later first starts in the same repository.",
        "",
        *lines,
    ]


SHORT = 300  # characters of a question the report gives


def _short(text: str) -> str:
    """Words on one line, cut to `SHORT` characters."""
    words = " ".join((text or "").split())
    return words if len(words) <= SHORT else words[: SHORT - 1].rstrip() + "…"


def _later(when: str, by: int) -> str:
    return (at(when) + timedelta(seconds=by)).strftime(FORM)


def _exact(total: int) -> str:
    """A length of time to the second, for figures that must add up: `1h 31m 12s`, `40m 00s`, `52s`."""
    hours, rest = divmod(int(total), 3600)
    if hours:
        return f"{hours}h {rest // 60:02d}m {rest % 60:02d}s"
    return f"{rest // 60}m {rest % 60:02d}s" if rest >= 60 else f"{rest}s"


def _lower(words: str) -> str:
    """Words to go inside a line: only the first letter is lowered, so ticket keys and names keep their case."""
    return words[:1].lower() + words[1:]


def _share(part: int, whole: int) -> str:
    return f"{part * 100 / whole:.1f}%" if whole else "none of no time"


def _up_next(found: dict) -> list[str]:
    """Why tickets waited in Up next, over every ticket of the report (`factory.queue_waits`)."""
    by, whole = found["by_reason"], found["seconds"]
    if not whole:
        return ["## Up next", "", "No ticket of this report was in Up next."]
    return [
        "## Up next",
        "",
        "Why tickets in Up next had not started, from the periods the factory keeps for each ticket while it is "
        "there, over each ticket's whole time in Up next. Unknown is time no period covers: while the factory was "
        "not running, or before it kept reasons. Ready time is time a ticket could have started but for a free "
        "slot, or had nothing known holding it: the part that more slots could shorten.",
        "",
        f"- Up next time: {_exact(whole)} over {found['tickets']} ticket{'' if found['tickets'] == 1 else 's'}",
        f"- Explained: {_share(found['explained'], whole)} ({found['explained']} s of {whole} s); unknown "
        f"{_exact(by['unknown'])}. Target: at least {queue_waits.TARGET}% explained "
        f"({'met' if found['explained'] * 100 >= queue_waits.TARGET * whole else 'not met'})",
        f"- Ready time (all slots busy, and ready but not started): {_exact(found['ready_time'])} "
        f"({_share(found['ready_time'], whole)})",
        "- By reason: "
        + "; ".join(
            f"{_lower(queue_waits.KINDS[reason])} {_exact(by[reason])} ({_share(by[reason], whole)})"
            for reason in queue_waits.REASONS
        ),
    ]


def _wait_lines(visit: dict) -> list[str]:
    """The periods of one visit to Up next, each with its reason and length, to the second."""
    lines = []
    for piece in visit["parts"]:
        words = _lower(queue_waits.label(piece["reason"], piece["detail"]))
        if piece["reason"] == "unknown":
            words += " (after a restart of the factory)" if piece.get("after_record") else " (no reason recorded)"
        lines.append(f"    - {piece['start']} {words}, {_exact(piece['seconds'])}")
    total = sum(piece["seconds"] for piece in visit["parts"])
    lines.append(f"    - These add up to {_exact(total)}, its time in Up next this visit")
    return lines


def _timeline(phases: list[sqlite3.Row], written: str, visits: list[dict] | None = None) -> list[str]:
    """Each move of a ticket, in order, with how long it stayed there; under each visit to Up next,
    what held it there (`_wait_lines`)."""
    lines = []
    up_next = iter(visits or [])
    for n, move in enumerate(phases):
        stay = ""
        if n + 1 < len(phases):
            stay = f", {_span(seconds(move['at'], phases[n + 1]['at']))}"
        elif move["state"] not in ("done", "closed"):
            stay = f", {_span(seconds(move['at'], written))} so far"
        words = PHASE_WORDS.get(move["state"], move["state"])
        lines.append(f"  - {move['at']} {words}{stay} (moved by {move['by']}{_why(move)})")
        if move["state"] == "ready" and visits is not None:
            lines += _wait_lines(next(up_next))
    return lines


def _why(move: sqlite3.Row) -> str:
    """What the factory kept of why a move happened, beyond who made it (`work.set_state`): such as who
    closed a ticket's issue on the code host, and how."""
    return f", because {move['why']}" if move["why"] else ""


def _owner_waits(phases: list[sqlite3.Row], comments: list[sqlite3.Row]) -> list[str]:
    """Each wait on the owner: what was said that started it, and how it ended."""
    lines = []
    for n, move in enumerate(phases):
        if move["state"] not in OWNERS:
            continue
        began = move["at"]
        after = phases[n + 1] if n + 1 < len(phases) else None
        until = after["at"] if after else None
        since = phases[n - 1]["at"] if n else ""
        # What started it was written as the wait began: the agent's question, or the factory's words.
        said = [c for c in comments if c["who"] != "owner" and since <= c["created_at"] <= _later(began, 5)]
        if said:
            whose = "The agent asked" if said[-1]["who"] == "agent" else "The factory said"
            asked = f'{whose}: "{_short(said[-1]["body"])}"'
        else:
            asked = "No question was recorded"
        answers = [c for c in comments if c["who"] == "owner" and began <= c["created_at"] <= (until or "9999")]
        if answers:
            ended = f"answered by the owner after {_span(seconds(began, answers[0]['created_at']))}"
        else:
            ended = "no answer"
        if after is None:
            ended += f"; still waiting, {_span(seconds(began))} so far"
        elif after["state"] == "closed":
            ended += f"; closed by {after['by']}{_why(after)} after {_span(seconds(began, until))}"
        else:
            words = PHASE_WORDS.get(after["state"], after["state"])
            ended += f"; then {words} after {_span(seconds(began, until))} (moved by {after['by']})"
        lines.append(f"  - {began}, {PHASE_WORDS[move['state']]}. {asked}; how it ended: {ended}")
    return lines


def _tests_of(counted: dict[str, int] | None) -> str:
    """The failing tests of one check across its failed runs, each with how often it failed when more than once."""
    if not counted:
        return ""
    return " (" + ", ".join(f"{test} ×{n}" if n > 1 else test for test, n in counted.items()) + ")"


def _failing(run: sqlite3.Row) -> str:
    """What failed in one failed run, naming the failing tests each check's log named."""
    each = []
    for f in json.loads(run["failed"] or "[]"):
        if f.get("tests"):
            more = f", and {f['more']} more" if f.get("more") else ""
            each.append(f"{f['name']}: {', '.join(f['tests'])}{more}")
        elif "tests" in f:
            each.append(f"{f['name']}: its log named no test")
        else:
            each.append(f"{f['name']}: failing tests not recorded")
    return f". Failing tests: {'; '.join(each)}" if each else ""


def _reason(run: sqlite3.Row) -> str:
    """The code host's reason a run's checks could not run (`factory.check_starts`), in one sentence."""
    return f'Reason given: "{run["not_started"]}"' if run["not_started"] else "No reason given"


COMMIT_SHOWN = 10  # characters of a commit the report gives
# What started a pipeline, as the code host says it (GitHub Actions' `event`), in the owner's words.
_TRIGGERS = {
    "push": "a push",
    "pull_request": "the change being opened or updated",
    "pull_request_target": "the change being opened or updated",
    "workflow_dispatch": "someone running it by hand",
    "schedule": "a schedule",
}


def _check_runs(checks: list[sqlite3.Row]) -> list[str]:
    """Each run of the checks: when, how it ended, and each check's time, what it ran on, the commit it
    ran for and what started its pipeline. A commit seen twice with different starters is two pipelines."""
    lines = []
    for n, run in enumerate(checks, 1):
        took = _span(seconds(run["started_at"], run["ended_at"])) if run["ended_at"] else "still running"
        if run["not_started"] is not None:
            head = f"  - Run {n}, from {run['started_at']}: checks could not run, {took}. {_reason(run)}"
        else:
            head = f"  - Run {n}, from {run['started_at']}: {run['state']}, {took}"
        if run["state"] == "failed":
            head += _failing(run)
        ran = json.loads(run["ran"] or "[]")
        if not ran:
            if run["head_commit"]:
                why = run["reason"] or "No check details received from the host."
                lines.append(f"{head}. Commit {run['head_commit'][:COMMIT_SHOWN]}. {why}")
            else:
                lines.append(f"{head}. Each check's time, what it ran on, commit and trigger: not recorded")
        each = []
        for check in ran:
            try:
                spent = _span(seconds(check["started_at"], check["completed_at"])) if check["completed_at"] else "?"
            except (KeyError, ValueError):
                spent = "?"
            on = check.get("ran_on") or "not reported"
            # The checks were asked for the commit the run watched: a check recorded before its own commit
            # was kept ran for that one.
            commit = (check.get("commit") or run["head_commit"] or "")[:COMMIT_SHOWN] or "not recorded"
            started = _TRIGGERS.get(check.get("trigger") or "", check.get("trigger") or "") or "not recorded"
            if (check.get("attempt") or 0) > 1:
                started += f", run again (attempt {check['attempt']})"
            each.append(
                f"{check['name']} ({check.get('conclusion') or 'no conclusion'}) {spent} on {on}, "
                f"commit {commit}, started by {started}"
            )
        if each:
            lines.append(f"{head}. " + "; ".join(each))
        for failure in json.loads(run["failed"] or "[]"):
            if excerpt := failure.get("output"):
                lines.append(f"    {failure['name']} log (no failing test named):")
                lines.extend(f"      {line}" for line in excerpt.splitlines())
    return lines


def _holds(session_turns: list[sqlite3.Row], session: sqlite3.Row) -> tuple[int, int]:
    """How many times a session was held at a usage limit, and for how long in all: from the turn the
    limit cut off to the next turn, or to the session's end, or to now."""
    count = held = 0
    for n, turn in enumerate(session_turns):
        if turn["end_reason"] != "limit" or not turn["ended_at"]:
            continue
        count += 1
        nxt = session_turns[n + 1]["started_at"] if n + 1 < len(session_turns) else session["ended_at"]
        held += seconds(turn["ended_at"], nxt)
    return count, held


def _tokens(turns: list[sqlite3.Row]) -> str:
    used = [t for t in turns if t["input_tokens"] is not None]
    if not used:
        return "no tokens reported"
    cached = sum(t["cached_tokens"] or 0 for t in used)
    return (
        f"{sum(t['input_tokens'] for t in used)} in ({cached} of them from cache), "
        f"{sum(t['output_tokens'] or 0 for t in used)} out"
    )


def _cache(turns: list[sqlite3.Row]) -> str:
    parts = []
    for column, label in (("cached_tokens", "reads"), ("cache_write_tokens", "writes")):
        counts = [t[column] for t in turns if t[column] is not None]
        value = str(sum(counts)) if counts else "not reported"
        if 0 < len(counts) < len(turns):
            value += f" ({len(counts)} of {len(turns)} turns)"
        parts.append(f"cache {label}: {value}")
    return ", ".join(parts)


def _estimated(turns: list[sqlite3.Row], model: str | None) -> str:
    missing = [t for t in turns if t["cost_usd"] is None]
    if not missing:
        return ""
    amounts = []
    for turn in missing:
        value = turn["estimated_usd"]
        if value is None:  # turns saved before estimates were kept
            value = prices.estimate(turn, model if turn["agent"] is None else None)
        if value is not None:
            amounts.append(value)
    if not amounts:
        return "; estimate unavailable (model price or token counts missing)"
    value = sum(amounts)
    money = f"${value:.2f}" if value >= .01 else f"${value:.6f}"
    coverage = "" if len(amounts) == len(turns) else f" for {len(amounts)} of {len(turns)} turns"
    return f"; estimated cost{coverage}: {money} at API list price"


def _cost(turns: list[sqlite3.Row]) -> str:
    """A session's cost in money, or that it was not reported, said plainly."""
    costs = [t["cost_usd"] for t in turns if t["cost_usd"] is not None]
    if not costs:
        return "cost not reported"
    if len(costs) == len(turns):
        return f"cost reported: ${sum(costs):.2f}"
    words = [f"cost reported: ${sum(costs):.2f}, for {len(costs)} of its {len(turns)} turns"]
    # A restart of the factory cut these off before the program reported their cost. What they used
    # up to then is in the tokens.
    cut = sum(1 for t in turns if t["cost_usd"] is None and t["end_reason"] == "restart")
    if cut:
        words.append(f"cut off by a restart of the factory before a cost came: {cut}, its tokens up to then counted")
    if len(costs) + cut < len(turns):
        words.append("not reported for the rest")
    return "; ".join(words)


def _recovery(phases, observations, comments, sessions, written, totals) -> list[str]:
    """One duration per visit to Checks, even across repeated holds. Include pre-upgrade stops."""
    lines = []
    outside = [c for c in comments if c["who"] == "factory" and " merged the change outside Foreman." in c["body"]]
    if outside:
        bypassed = sum("bypassed the required approval in Foreman." in c["body"] for c in outside)
        totals["outside"] += len(outside)
        totals["bypassed"] += bypassed
        lines.append(f"- Outside merges: {len(outside)} (approval bypasses: {bypassed}).")
    by_phase = {}
    for event in observations:
        by_phase.setdefault(event["phase_id"], []).append(event)
    for i, phase in enumerate(phases):
        events = by_phase.get(phase["id"], [])
        holds = [v for v in events if v["decision"] in ("hold", "stop") and v["attempt"]]
        if not holds or phase["state"] != "checks":
            continue
        following = phases[i + 1:i + 3]
        end = following[0]["at"] if following else written
        outcome = following[0]["state"] if following else "unresolved"
        checks = seconds(phase["at"], end)
        resumes = sum(v["decision"] == "resume" for v in events)
        paused = sum(
            seconds(v["at"], events[j + 1]["at"] if j + 1 < len(events) else end)
            for j, v in enumerate(events) if v["decision"] == "hold"
        )
        wait = 0
        forced = False
        new_session = "no"
        if outcome == "needs_owner":
            # Start moves a stopped ticket to ready. A close or outside merge is not a start.
            wait = seconds(end, following[1]["at"] if len(following) > 1 else written)
            forced = len(following) > 1 and following[1]["state"] == "ready"
            if forced:
                start = following[1]["at"]
                new_session = "yes" if any(s["started_at"] and s["started_at"] >= start for s in sessions) else "queued"
            outcome = following[1]["state"] if len(following) > 1 else "unresolved"
        if any(v["decision"] == "outside" for v in events):
            outcome = "outside merge"
        elif any(v["decision"] == "replaced" for v in events):
            outcome = "revision changed"
        elif following and any(v["decision"] == "repair" for v in by_phase.get(following[0]["id"], [])):
            outcome = "conflict sent for repair"
        totals["holds"] += len(holds)
        totals["resumes"] += resumes
        totals["recovery"] += checks
        totals["retry_wait"] += paused
        totals["start_wait"] += wait
        totals["forced"] += forced
        totals["still_held"] += outcome == "unresolved"
        totals["recovered"] += outcome in ("approval", "done")
        lines.append(
            f"- Verification recovery for {holds[0]['head_commit'][:12]}: {outcome}. "
            f"Holds: {len(holds)}. Retries requested: {resumes}. "
            f"Checks {timing.duration(checks)} (including {timing.duration(paused)} waiting for retry), "
            f"waiting for Start {timing.duration(wait)}, total held {timing.duration(checks + wait)}. "
            f"Forced starts: {int(forced)}. New session: {new_session}."
        )
    return lines


def _ticket(
    conn: sqlite3.Connection, ticket: sqlite3.Row, totals: dict, written: str, visits: list[dict] | None = None
) -> list[str]:
    ticket_id = ticket["id"]
    phases = conn.execute(
        "SELECT id, at, state, by, why FROM ticket_phases WHERE ticket_id = ? ORDER BY id", (ticket_id,)
    ).fetchall()
    spent, working = _in_phases(phases, written)
    sessions = conn.execute(
        f"SELECT id, agent, {work.SESSION_MODEL}, level, state, end_reason, restarts, started_at, ended_at "
        "FROM sessions WHERE ticket_id = ? ORDER BY id",
        (ticket_id,),
    ).fetchall()
    turns = conn.execute(
        "SELECT u.* FROM turns u JOIN sessions s ON s.id = u.session_id WHERE s.ticket_id = ? ORDER BY u.id",
        (ticket_id,),
    ).fetchall()
    changes = conn.execute(
        "SELECT check_rounds, merged_at, main_updates, main_conflicts, files_changed, lines_added, lines_removed "
        "FROM changes WHERE ticket_id = ? ORDER BY id",
        (ticket_id,),
    ).fetchall()
    runs = conn.execute(
        "SELECT kind, state, reason, failed, ran, not_started, head_commit, queued_at, started_at, ended_at "
        "FROM builds "
        "WHERE ticket_id = ? "
        "ORDER BY id",
        (ticket_id,),
    ).fetchall()
    comments = conn.execute(
        "SELECT who, body, created_at FROM ticket_comments WHERE ticket_id = ? ORDER BY id", (ticket_id,)
    ).fetchall()
    observations = conn.execute(
        "SELECT v.* FROM verifications v JOIN changes c ON c.id = v.change_id WHERE c.ticket_id = ? ORDER BY v.id",
        (ticket_id,),
    ).fetchall()
    recovery = _recovery(phases, observations, comments, sessions, written, totals)
    repairs = {v["phase_id"] for v in observations if v["decision"] == "repair"}
    withdrawn = 0
    for before, after in zip(phases, phases[1:], strict=False):
        if after["id"] in repairs:
            if before["state"] == "approval":
                withdrawn += seconds(before["at"], after["at"])
                totals["withdrawn"] += 1
            else:
                totals["before_approval"] += 1
    totals["withdrawn_time"] += withdrawn
    # Older versions made this explicit claim in their approval comment without verifying it.
    unsupported = sum(c["who"] == "factory" and c["body"].startswith("This repository has no checks.")
                      and "waits for your approval" in c["body"] for c in comments)
    unsupported += sum(v["decision"] == "approval" and
                       (not v["main_commit"] or not v["head_commit"] or
                        v["reason"] not in (verification.ABSENT, verification.PASSED)) for v in observations)
    totals["unsupported"] += unsupported
    owner = sum(spent.get(state, 0) for state in OWNERS) - withdrawn
    timed = [t for t in turns if timing.timed(t)]
    work_time = sum(working_seconds(t) for t in timed)
    missing = len(turns) - len(timed)
    totals["untimed"] += missing
    used = [t for t in turns if t["input_tokens"] is not None]
    costs = [t["cost_usd"] for t in turns if t["cost_usd"] is not None]
    stopped = [s for s in sessions if s["state"] == "failed"]
    totals["turns"] += len(turns)
    totals["work"] += work_time
    totals["owner"] += owner
    totals["input"] += sum(t["input_tokens"] for t in used)
    totals["output"] += sum(t["output_tokens"] or 0 for t in used)
    totals["failed"] += len(stopped)
    totals["cost"] += sum(costs)
    unreported = [t for t in turns if t["end_reason"] == NOTHING_REPORTED]
    totals["unreported"] += len(unreported)

    where = f"project {ticket['project']}" if ticket["project"] else "no project"
    lines = [
        f"### {ticket['key']} {ticket['title']}",
        "",
        f"- A {ticket['kind']} ticket, {where}, now {ticket['state']}",
    ]
    if ticket["prototype_first"]:
        lines.append("- It asked for a prototype first")
    in_words = ", ".join(f"{PHASE_WORDS.get(state, state)} {_span(time)}" for state, time in spent.items())
    if ticket["parent"]:
        # A draft a session filed: the first move of the ticket names who wrote it.
        filed = phases[0]["by"] if phases else "not recorded"
        lines.append(f"- Filed from {ticket['parent']}, by {filed}")
    lines.append(f"- Time in each phase: {in_words or 'none recorded'}")
    if working or turns:
        lines.append(f"- {timing.coverage(working, turns)}")
    lines.append("- Timeline, each move in order (UTC):" if phases else "- Timeline: none recorded")
    lines += _timeline(phases, written, visits)
    lines += recovery
    lines.append(f"- Waited on the owner: {_span(owner)}")
    if unsupported:
        lines.append(f"- Unsupported no-check approvals: {unsupported}")
    if withdrawn:
        lines.append(f"- Approval withdrawn for conflict after {_span(withdrawn)} (excluded from owner wait).")
    for _, group in groupby(observations, lambda v: (v["head_commit"], v["main_commit"], v["reason"], v["decision"])):
        v, *repeats = group
        count = f" ({len(repeats) + 1} reads)" if repeats else ""
        lines.append(
            f"- Verification {v['at']}, change {v['head_commit'][:12]}, main {v['main_commit'][:12] or 'unknown'}: "
            f"{v['reason']} Decision: {v['decision']}{count}."
        )
    waits = _owner_waits(phases, comments)
    lines += waits
    for comment in comments:
        body = comment["body"]
        if comment["who"] == "factory" and body.startswith("Your change was closed on ") and not any(
            body in wait for wait in waits
        ):
            lines.append(f"- {body}")
    merged = [change for change in changes if change["merged_at"]]
    if not merged:
        lines.append("- Size of the change: none merged")
    for n, change in enumerate(merged, 1):
        # A ticket that was sent back and later had a follow-up has more than one merged change: each is
        # told once, and numbered with when it merged so that the lines cannot be read as one printed twice.
        label = "Size of the change as merged"
        if len(merged) > 1:
            label += f" (change {n} of {len(merged)}, merged {change['merged_at']})"
        if change["files_changed"] is None:
            lines.append(f"- {label}: not recorded")
        else:
            lines.append(
                f"- {label}: {change['files_changed']} files changed, "
                f"{change['lines_added']} lines added, {change['lines_removed']} removed"
            )
    checks = [r for r in runs if r["kind"] == "checks"]
    totals["rounds"] += len(checks)
    if checks or any(change["check_rounds"] for change in changes):
        failed: dict[str, int] = {}
        tests: dict[str, dict[str, int]] = {}
        for check in checks:
            if check["state"] != "failed":
                continue
            listed = json.loads(check["failed"])
            for name in [f["name"] for f in listed] or ([check["reason"]] if check["reason"] else []):
                failed[name] = failed.get(name, 0) + 1
            for f in listed:
                for test in f.get("tests") or []:
                    tests.setdefault(f["name"], {})[test] = tests.setdefault(f["name"], {}).get(test, 0) + 1
        took = sum(seconds(r["started_at"], r["ended_at"]) for r in checks if r["ended_at"])
        named = "; ".join(f"{name} ×{count}{_tests_of(tests.get(name))}" for name, count in failed.items())
        named = named or "nothing"
        lines.append(
            f"- Checks: {len(checks)} runs taking {_span(took)} in all; "
            f"{sum(change['check_rounds'] for change in changes)} rounds failed and sent back to the agent. "
            f"What failed: {named}"
        )
        stuck = [r for r in checks if r["not_started"] is not None]
        if stuck:  # apart from what failed: these tested nothing, and none was sent back to the agent
            reasons = "; ".join(dict.fromkeys(_reason(r) for r in stuck))
            lines.append(f"- Checks could not run: {len(stuck)} runs, none sent back to the agent. {reasons}")
            totals["not_started"] += len(stuck)
        lines += _check_runs(checks)
    else:
        lines.append("- Checks: none ran")
    updates = sum(change["main_updates"] for change in changes)
    conflicts = sum(change["main_conflicts"] for change in changes)
    # Each time the factory stopped a change it could not merge and asked the owner, as its thread says.
    stops = [c for c in comments if c["who"] == "factory" and c["body"].startswith(NOT_MERGED)]
    totals["updates"] += updates
    totals["conflicts"] += conflicts
    totals["stops"] += len(stops)
    totals["stopped_tickets"] += bool(stops)
    if updates or conflicts or stops:
        lines.append(f"- Waiting to merge: {_moved(updates, conflicts, len(stops))}")
        lines += [f"  - {c['created_at']}: {_short(c['body'])}" for c in stops]
    jobs = [r for r in runs if r["kind"] == "job"]
    machine_wait = sum(t["waited_seconds"] for t in turns)
    ended = ", ".join(f"{sum(1 for j in jobs if j['state'] == s)} {s}" for s in ("done", "failed", "cancelled"))
    ran = sum(seconds(j["started_at"], j["ended_at"]) for j in jobs if j["started_at"] and j["ended_at"])
    lines.append(
        f"- Connected machines: {len(jobs)} jobs ({ended}), running for {_span(ran)}; "
        f"its sessions waited {timing.duration(machine_wait)} for a machine's turn"
    )
    by_session = {s["id"]: [t for t in turns if t["session_id"] == s["id"]] for s in sessions}
    holds = [_holds(by_session[s["id"]], s) for s in sessions]
    restarts = sum(s["restarts"] for s in sessions)
    lines.append(
        f"- Usage-limit holds: {sum(n for n, _ in holds)}, held for {_span(sum(h for _, h in holds))} in all. "
        f"Turns cut off by a restart of the factory: {restarts}"
    )
    lines.append(f"- Turns: {len(turns)}, {timing.turn_time(len(turns), work_time, missing)}")
    if used:
        lines.append(f"- Tokens: {_tokens(turns)}; {_ticket_cost(sessions, by_session)}")
    timings = {s["id"]: test_time.measured(conn, s["id"]) for s in sessions}
    lines.append(f"- Time running tests in sessions: {sum(t[0] for t in timings.values())}s")
    lines.append("- Sessions:" if sessions else "- Sessions: none")
    for session in sessions:
        own = by_session[session["id"]]
        timed_own = [t for t in own if timing.timed(t)]
        turn_time = timing.turn_time(len(own), sum(working_seconds(t) for t in timed_own), len(own) - len(timed_own))
        pick = "/".join(part for part in (session["agent"], session["model"], session["level"]) if part)
        why = " ".join((session["end_reason"] or "").split())[:300].rstrip(".")
        if why.startswith("Your change was closed on "):
            why = "change closed without merging"
        ending = {"done": "finished", "failed": f"stopped: {why}"}
        span = f"{session['started_at']} to {session['ended_at'] or 'now, still going'}"
        lines.append(
            f"  - Session {session['id']} ({pick}), {span}: "
            f"{ending.get(session['state'], 'still ' + session['state'])}. "
            f"Turns: {len(own)}, {turn_time}; "
            f"tokens {_tokens(own)}; {_cost(own) if own else 'no turns'}"
        )
        if own:
            lines[-1] += _estimated(own, session["model"])
            lines.append(f"    Session {_cache(own)}")
            for turn in own:
                lines.append(f"    Turn {turn['n']} {_cache([turn])}")
        elapsed, commands = timings[session["id"]]
        detail = f" ({', '.join(commands)})" if commands else ""
        lines.append(f"    Local tests: {elapsed}s{detail}")
        if own and not any(t["cost_usd"] is not None for t in own):
            totals["unpriced"] += 1
            totals["unpriced_input"] += sum(t["input_tokens"] or 0 for t in own)
        elif own:
            totals["priced"] += 1
    for turn in unreported:
        said = " ".join(last_words(conn, turn["id"]).split())[:300] or "nothing"
        lines.append(
            f"- Session {turn['session_id']}, turn {turn['n']}, ended without asking a question or reporting the "
            f"work done. Its last message: {said}"
        )
    if merged:
        lines.append(f"- Its change merged; {after_merge.plain_state(conn, ticket_id)}")
    return lines


def _ticket_cost(sessions: list[sqlite3.Row], by_session: dict[int, list[sqlite3.Row]]) -> str:
    """A ticket's cost, and which of its sessions it covers."""
    priced = [s for s in sessions if any(t["cost_usd"] is not None for t in by_session[s["id"]])]
    unpriced = [s for s in sessions if by_session[s["id"]] and s not in priced]
    total = sum(t["cost_usd"] for s in priced for t in by_session[s["id"]] if t["cost_usd"] is not None)
    if not priced:
        return "no cost in money was reported, by any of its sessions"
    words = f"cost reported: ${total:.2f}"
    if not unpriced:
        return words + ", covering every session"
    named = ", ".join(f"{s['id']} ({s['agent']}/{s['model'] or '?'})" for s in unpriced)
    covered = ", ".join(str(s["id"]) for s in priced)
    return f"{words}, from sessions {covered} only; not reported for sessions {named}"


async def write_report(engine: Engine, ticket_id: int, place: Place, workdir: Path, env: dict[str, str]) -> None:
    """Put the report in the review's working folder, written where the session runs, as the agent that reads it."""
    with engine.store.read() as conn:
        text = report(conn, ticket_id)
    await place.run(["sh", "-c", 'cat > "$1"', "sh", str(workdir / REPORT)], env, stdin=text.encode())


# --- what the Console shows -----------------------------------------------------------------------


def _drafts(conn: sqlite3.Connection, where: str, args: tuple) -> list[dict]:
    rows = conn.execute(
        "SELECT t.id, t.key, t.title, t.state, t.created_at, a.name AS project, t.project_id, r.id AS review_id, "
        "r.key AS review_key FROM tickets t JOIN tickets r ON r.id = t.parent_id "
        "JOIN projects a ON a.id = t.project_id "
        f"WHERE r.kind = 'review' AND {where} ORDER BY t.id",
        args,
    )
    return [dict(row) for row in rows]


def suggested(conn: sqlite3.Connection) -> list[dict]:
    """The tickets run reviews suggested that the owner has neither started nor closed."""
    return _drafts(conn, "t.state = 'draft'", ())


def one(conn: sqlite3.Connection, ticket_id: int) -> dict:
    """A review with what it found and what it suggested."""
    from factory import record  # noqa: PLC0415 - it uses this module's neighbours

    ticket = conn.execute(
        "SELECT id, key, title, state, created_by, created_at, updated_at FROM tickets "
        "WHERE id = ? AND kind = 'review'",
        (ticket_id,),
    ).fetchone()
    if ticket is None:
        raise Refused("no_such_review", "There is no such review.", 404)
    findings = conn.execute(
        "SELECT body, created_at FROM ticket_comments WHERE ticket_id = ? AND who = 'agent' ORDER BY id", (ticket_id,)
    )
    session = conn.execute(
        f"SELECT id, agent, {work.SESSION_MODEL}, level, state, started_at, ended_at, end_reason FROM sessions "
        "WHERE ticket_id = ? ORDER BY id DESC LIMIT 1",
        (ticket_id,),
    ).fetchone()
    return dict(ticket) | {
        "going": ticket["state"] in GOING,
        "findings": [{"body": row["body"], "at": row["created_at"]} for row in findings],
        "suggested": _drafts(conn, "r.id = ?", (ticket_id,)),
        "session": dict(session) if session else None,
        "cost": record.ticket_cost(conn, ticket_id),
    }


def listing(conn: sqlite3.Connection) -> dict:
    """Every review, newest first, and how the daily one is set."""
    config = settings.read(conn)
    ids = conn.execute("SELECT id FROM tickets WHERE kind = 'review' ORDER BY id DESC LIMIT 50").fetchall()
    skipped = conn.execute(
        "SELECT at, subject, details FROM events WHERE kind = 'review_skipped' ORDER BY id DESC LIMIT 1"
    ).fetchone()
    return {
        "reviews": [one(conn, row["id"]) for row in ids],
        "going": going(conn) is not None,
        "settings": {name: config[name] for name in ("review_on", "review_hour", "review_pick")},
        "days": DAYS,
        "up_next": up_next(conn),  # why tickets waited in Up next, as the next review will be told
        # The last day the daily review was passed over, and why; None if it never was.
        "last_skipped": {"at": skipped["at"], "day": skipped["subject"], "why": json.loads(skipped["details"])["why"]}
        if skipped
        else None,
    }
