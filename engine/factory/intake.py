"""Synchronise repository issues through the registered ticket source.

Each fact has one writer. What the owner wants lives on the issue, as its text, its comments and
its labels, and `poll` reads it. What the factory is doing lives in the store, and is shown on the
issue (one `state:` label, the agent's and the factory's comments, and closing the issue of a
ticket that is done) without ever being read back.

Whether tickets are taken from issues is a repository's own setting (`repos.issues`). Where they
are, every ticket that works in that repository is an issue. A ticket read from an issue has
the source's kind and key, belongs to the repository's project and works in that
repository. A ticket written in the Console keeps its own key and has an issue made for it, in
the repository it names; `tickets.issue` holds the issue's number either way. An issue's number
is its repository's, so two repositories of one project can each have an issue of the same number.
A comment that is on the issue carries the issue comment's id in `source_ref`, whichever side
wrote it, so nothing is imported or posted twice.

The labels:
- The owner's: `foreman` (track), `ready` (queue for sole assignee), `approval`, `priority`, `prototype`, and the pick
  `agent:<name>`, `model:<id>` and `level:<level>`, or a difficulty with an optional agent restriction.
  Only an owner or the factory can change routing. These are the ticket's settings, whichever side
  they were set from: a setting changed in the Console is written to the issue as a label.
  For exact picks, a label that only starts like a pick label is not one (`_pick_part`): `agent:<x>` where `<x>` is
  no agent of this factory, or `level:<x>` where it is no level of any. It is another system's,
  and is neither read, nor counted, nor taken off, nor spoken of.
- The factory's: one of `state:up-next`, `state:working`, `state:needs-owner`, `state:checks`,
  `state:approval`, `state:done`, `state:shelved`. A draft and a closed ticket show none. The
  factory writes it and decides nothing by it; one changed by hand is put right at the next look.

Which side wins. The store's copy of the owner's side is a cache, and with it the store keeps what
it last saw on the issue (`tickets.issue_seen`). At each look a setting, or the text, is taken
from the issue only when it differs from what was last seen there: then it was changed on the
issue, and the issue wins. What is the same as last time says nothing, so a change made in the
Console that has not reached the issue yet is not undone. When the write lands, what it wrote
becomes what was last seen.

What an issue says is followed for as long as that is safe:
- `ready` queues only for the sole assignee, when an owner put the label on or the factory's own App did,
  which it does only for an owner who pressed Start in the Console. Who did is read from the
  issue's own events. When it was someone else, or the events do not say, the ticket is kept as a
  draft and says why.
- `ready` taken off again takes the ticket back out of the queue, if no session has started.
- `approval` taken off by someone who is not an owner is put back, and the ticket says so.
- Closing the issue closes its ticket, stopping its session as closing it in the Console does.
- A new title or body is read while the ticket is a draft or up next; after that, the owner comments.

The source identifies owners and the factory account from the connection settings.

The ideas repository is read the same way, by the same code. The one difference is what an issue
becomes: there, every open issue is an idea, kept as a draft until it is labelled `ready`, which
starts exploring it. The owner's comments on it reach the exploring session as their words, and the
agent's rounds are shown on the issue as its comments are for any ticket.

Every write to an issue that this module adds goes through the outbox (`work.ISSUE_WRITES`), sent
by `show` beside the Engine's loop. Comments, and closing the issue of a done ticket, are still
posted by `show` itself, which keeps its own record of what is on the issue.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import sqlite3
import time
import weakref
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any

import httpx

from factory import delivery, hooks, modules, outbox, owner_pictures, picks, providers, work
from factory.auth import Refused
from factory.connectors.base import Actor, CodeHostError, Issue, IssueComment, IssueError, IssueGone, TicketSource
from factory.outbox import Drop
from factory.store import hint, now

if TYPE_CHECKING:
    from factory.engine import Engine

POLL_EVERY = 60.0  # seconds between two reads of one repository's issues
# ...while its connection's notifications are arriving and their checks pass (`factory.hooks`). Each
# notification makes the read due at once, so this only bounds what a tunnel that broke can cost.
POLL_EVERY_NOTIFIED = 600.0
OVERLAP = 120  # seconds the next read reaches back before the newest change seen, so nothing is missed
REOPEN_SLACK = 10  # seconds: "Reopen with a comment" writes the comment just before the reopening
RETRY_AFTER = 60.0  # seconds before posting is tried again for a ticket or a repository that failed
CLOSES_PER_PASS = 5  # done tickets whose issue is looked at in one pass (all of them are, after a restart)
MOST = 20_000  # characters `work` takes for what is wanted, and for a comment
REARM_AFTER = 600  # seconds before making an issue is tried afresh, once the outbox has given up on it

# --- the labels -------------------------------------------------------------------------------
# The factory's: the one label that shows a ticket's state. A draft and a closed ticket show none.
STATE = "state:"
STATE_LABELS = {
    "ready": "state:up-next",
    "working": "state:working",
    "needs_owner": "state:needs-owner",
    "checks": "state:checks",
    "approval": "state:approval",
    "done": "state:done",
    "shelved": "state:shelved",
}
# The owner's. `ready` queues; these three are a ticket's settings, each kept in one column; and
# a ticket can carry an exact pick or a routing request.
FLAGS = {"approval": "approval", "priority": "priority", "prototype": "prototype_first"}
PICK = ("agent", "model", "level")
REQUEST = (*PICK, "difficulty")
SETTINGS = ("ready", *FLAGS, "pick")  # what an `issue_settings` write may be about
STARTED = ("ready", "working", "needs_owner", "checks", "approval")  # states in which `ready` is on the issue


# How each label looks on the source when the factory makes it: a colour, and a description that says
# whose label it is. The factory's are one colour, so they are told from the owner's at a glance.
STATE_COLOUR, PICK_COLOUR = "d4c5f9", "c5def5"
ABOUT = {
    **{
        f"difficulty:{name}": (PICK_COLOUR, f"Owner: use the {name} route, optionally restricted by an agent label.")
        for name in picks.DIFFICULTIES
    },
    "foreman": ("0366d6", "Owner: include this issue in Foreman, even while it is a draft."),
    "ready": ("0e8a16", "Owner: import and queue for the sole assignee when an owner adds it."),
    "approval": ("d93f0b", "Owner: I approve this change myself before it merges."),
    "priority": ("b60205", "Owner: ahead of everything else in the queue."),
    "prototype": ("fbca04", "Owner: show me a prototype and wait for my answer before any code."),
    "state:up-next": (STATE_COLOUR, "Factory: queued. It starts when a slot is free."),
    "state:working": (STATE_COLOUR, "Factory: an agent is working on this."),
    "state:needs-owner": (STATE_COLOUR, "Factory: waiting for the owner. See the newest comment."),
    "state:checks": (STATE_COLOUR, "Factory: a change is open and its checks are running."),
    "state:approval": (STATE_COLOUR, "Factory: a change is waiting for the owner's approval."),
    "state:done": (STATE_COLOUR, "Factory: done."),
    "state:shelved": (STATE_COLOUR, "Factory: this idea is shelved until the owner resumes it."),
}
PICK_ABOUT = {
    "agent": "Owner: the agent this ticket's sessions use.",
    "model": "Owner: the model this ticket's sessions use.",
    "level": "Owner: the reasoning level this ticket's sessions use.",
}

# Why a repository's issues could not be read or written the last time, by repository id. Empty when all is well.
problems: dict[int, str] = {}


@dataclass
class _Memory:
    """What one Engine remembers between calls. All of it can be lost: it only saves requests."""

    asked: dict[int, float] = field(default_factory=dict)  # repository -> when its issues were last asked for
    seen: dict[int, dict[int, tuple]] = field(default_factory=dict)  # repo -> issue -> last source snapshot
    closed: set[tuple[int, int]] = field(default_factory=set)  # (ticket id, round) whose issue needs no closing
    hold: dict[tuple[str, int], float] = field(default_factory=dict)  # ("repo" | "ticket", id) -> not before
    reading: dict[int, str] = field(default_factory=dict)  # repository -> why reading failed
    posting: dict[int, str] = field(default_factory=dict)  # repository -> why posting failed
    writing: dict[int, str] = field(default_factory=dict)  # repository -> why an outgoing write is being tried again
    labels: dict[tuple[int, str], set[str]] = field(default_factory=dict)  # repository -> the labels it has
    checking: set[int] = field(default_factory=set)
    verified: dict[int, tuple[tuple, float]] = field(default_factory=dict)
    busy: set[str] = field(default_factory=set)  # "poll", "show": a pass that is still running


_memories: weakref.WeakKeyDictionary[Any, _Memory] = weakref.WeakKeyDictionary()


def _memory(engine: Engine) -> _Memory:
    if engine not in _memories:
        _memories[engine] = _Memory()
    return _memories[engine]


def _report(memory: _Memory, repo_id: int) -> None:
    parts = []
    if repo_id in memory.reading:
        parts.append(f"Reading its issues: {memory.reading[repo_id]}")
    if repo_id in memory.posting or repo_id in memory.writing:
        parts.append(f"Writing to its issues: {memory.posting.get(repo_id) or memory.writing[repo_id]}")
    if parts:
        problems[repo_id] = " ".join(parts)
    else:
        problems.pop(repo_id, None)


def _why(problem: BaseException) -> str:
    return (str(problem) or type(problem).__name__)[:300]


def _shift(at: str, seconds: int) -> str:
    """A time as the source and the store both write it, moved by some seconds."""
    moved = datetime.fromisoformat(at.replace("Z", "+00:00")) + timedelta(seconds=seconds)
    return moved.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


HOW_TO_QUEUE = "An owner can take the label off and put it on again, or press Start in the Console."


def _may_queue(actor: Actor, client: TicketSource) -> str:
    """Why a `ready` label does not queue its ticket; empty when it does: an owner put it on.

    The factory's own App counts as the owner here. The factory puts `ready` on
    an issue in one case only, for an owner who queued the ticket in the Console, and nothing but
    the factory can act as its App. A store that was lost has no other record of that."""
    if not actor.name:
        return (
            f"This issue is labelled `ready`, but its record on {client.label} does not say who added the label, so it "
            f"was not queued. {HOW_TO_QUEUE}"
        )
    if actor.factory:
        return ""
    if not actor.owner:
        listed = ""
        if not client.has_owners:
            listed = f" No owner is listed for this connection yet. Add one under Settings → Modules → {client.label}."
        return (
            f"This issue is labelled `ready`, but {actor.name} added the label and is not an owner of this factory, "
            f"so it was not queued.{listed} {HOW_TO_QUEUE}"
        )
    return ""


# --- which repositories, and who may direct the factory --------------------------------------------


def active_sources(conn: sqlite3.Connection, *, writing: int | None = None) -> dict[int, sqlite3.Row]:
    """Repositories with an active ticket source. A paused source keeps its queued writes."""
    ideas = modules.enabled(conn, "ideas")
    rows = conn.execute(
        "SELECT r.id AS repo_id, r.project_id, r.issues, r.issues_cursor, r.refresh_issues, r.owner_issues, a.ideas, "
        "r.host_ref, r.connection_id, "
        "c.kind, c.settings FROM repos r JOIN projects a ON a.id = r.project_id "
        "JOIN connections c ON c.id = r.connection_id WHERE r.issues = 1 AND a.removed_at IS NULL ORDER BY r.id"
    )
    sources = {}
    for row in rows:
        if row["kind"] not in providers.TICKET_SOURCES or (row["ideas"] and not ideas):
            if writing == row["repo_id"]:
                raise outbox.Paused
            continue
        sources[row["repo_id"]] = row
    return sources


def _client(engine: Engine, source: sqlite3.Row) -> TicketSource:
    return providers.TICKET_SOURCES[source["kind"]](
        engine, source["connection_id"], source["host_ref"], json.loads(source["settings"] or "{}")
    )


def _labels(issue: Issue) -> set[str]:
    return {name.lower() for name in issue.labels}


def _part(label: str) -> str:
    """Which part of an exact pick or routing request a label is written as; empty when none.
    This is its shape only. Whether a label on an issue is a pick label is `_pick_part`."""
    part, colon, value = label.partition(":")
    return part.strip().lower() if colon and value.strip() and part.strip().lower() in REQUEST else ""


def _pick_part(label: str, adapters: Mapping) -> str:
    """Which part of a pick a label on an issue names; empty when it is no pick label of this factory.

    A legacy pick label names something this factory has: `agent:<x>` where `<x>` is an agent
    it offers, `level:<x>` where one of its agents offers that level. Leave other systems' labels
    on the issue. Beside a difficulty, ambiguous labels can block a request (`_request_labels`).

    A `model:` label always is one. A model's name is open-ended, so the factory cannot tell
    another system's from a mistyped one, and a model its agent does not offer is a mistake worth
    saying (`_pick_of`)."""
    part = _part(label)
    value = label.partition(":")[2].strip().lower()
    if part == "difficulty" and value not in picks.DIFFICULTIES:
        return ""
    if part == "agent" and value not in adapters:
        return ""
    if part == "level" and not any(value in picks.all_levels(adapter) for adapter in adapters.values()):
        return ""
    return part


def _owners_labels(names: Iterable[str], adapters: Mapping) -> set[str]:
    """The owner's labels among an issue's, in lower case: `ready`, the settings, and the pick."""
    lower = {name.lower() for name in names}
    return {name for name in lower if name == "ready" or name in FLAGS} | _pick_set(lower, adapters)


def _covers(setting: str, label: str, adapters: Mapping) -> bool:
    """Whether a label (in lower case) is the one, or one of those, that a setting is kept as."""
    return bool(_pick_part(label, adapters)) if setting == "pick" else label == setting


def _pick_of(names: Iterable[str], adapters: Mapping) -> tuple[dict | None, str]:
    """Read either a route or a legacy exact pick. Conflicting labels preserve the prior choice."""
    found: dict[str, list[str]] = {part: [] for part in REQUEST}
    for name in _request_labels(names, adapters):
        found[_part(name)].append(name.partition(":")[2].strip())
    if not any(found.values()):
        return None, ""
    many = [f"{len(values)} `{part}:` labels" for part, values in found.items() if len(values) > 1]
    if many:
        raise Refused("conflicting_labels", f"This issue has {' and '.join(many)}. Keep one label of each kind.")
    agent = found["agent"][0].lower() if found["agent"] else None
    if found["difficulty"]:
        if found["model"] or found["level"]:
            raise Refused(
                "conflicting_labels",
                "Use a difficulty with an optional agent, or an exact pick with `model:` and `level:`.",
            )
        return {"difficulty": found["difficulty"][0].lower(), "routing_agent": agent}, ""
    adapter = adapters.get(agent)
    model = found["model"][0] if found["model"] else None
    if model and not getattr(adapter, "any_model", False):
        model = model.lower()  # the source does not tell a label's capitals apart; a model's own name may
    level = found["level"][0].lower() if found["level"] else None
    try:
        return picks.checked({"agent": agent, "model": model, "level": level}, adapters), ""
    except Refused as refused:
        # Legacy unsupported exact picks explicitly fall back to Automatic.
        return None, refused.message


def _request_labels(names: Iterable[str], adapters: Mapping) -> list[str]:
    """An unknown agent is foreign to a legacy pick. Beside a difficulty it might be a
    misspelled restriction, so never silently broaden that request to all providers."""
    names = list(names)
    if any(_pick_part(name, adapters) == "difficulty" for name in names):
        return [name for name in names if _part(name)]
    return [name for name in names if _pick_part(name, adapters)]


def _pick_set(names: Iterable[str], adapters: Mapping) -> set[str]:
    return {name.lower() for name in _request_labels(names, adapters)}


def _trusted(actor: Actor) -> bool:
    return bool(actor.name) and (actor.owner or actor.factory)


def _allowed(source: sqlite3.Row, issue: Issue) -> bool:
    return not source["owner_issues"] or _trusted(issue.author)


def _accepts(conn: sqlite3.Connection, repo_id: int, issue: Issue) -> bool:
    row = conn.execute("SELECT owner_issues FROM repos WHERE id = ?", (repo_id,)).fetchone()
    return row is not None and _allowed(row, issue)


def _routing_checks(ticket: Mapping | None, issue: Issue, adapters: Mapping) -> set[str]:
    """Verify the whole request, including an agent left behind and any restriction taken off.

    Include the saved route even after a rejected edit. Otherwise a second edit could make an
    unverified removal look like a change to an ordinary exact pick.
    """
    seen = _pick_set(_seen(ticket)["labels"], adapters) if ticket else set()
    current = _pick_set(issue.labels, adapters)
    if current == seen:
        return set()
    if ticket and ticket["difficulty"]:
        seen.update(_pick_labels(ticket))
    names = current | seen
    return names if any(_part(name) == "difficulty" for name in names) else set()


def _plain(text: str | None) -> str:
    """Compare text regardless of line endings."""
    return (text or "").replace("\r\n", "\n").strip()


def _digest(title: str | None, body: str | None) -> str:
    """A short name for an issue's title and text, to tell whether they changed."""
    return hashlib.sha256(f"{(title or '').strip()}\n\n{_plain(body)}".encode()).hexdigest()[:32]


def _seen(ticket: Mapping) -> dict:
    """What the factory last saw on, or wrote to, a ticket's issue: the digest of its title and
    text (None when never), and its owner's labels, in lower case."""
    return {"text": None, "labels": []} | json.loads(ticket["issue_seen"] or "{}")


def _remember(
    conn: sqlite3.Connection,
    ticket_id: int,
    text: str | None = None,
    labels: set[str] | None = None,
    assignees: tuple[str, ...] | None = None,
    trusted_author: bool | None = None,
) -> None:
    """Keep what is on the issue now, of its text, its owner's labels, or both."""
    row = conn.execute("SELECT issue_seen FROM tickets WHERE id = ?", (ticket_id,)).fetchone()
    seen = _seen(row)
    if text is not None:
        seen["text"] = text
    if labels is not None:
        seen["labels"] = sorted(labels)
    if assignees is not None:
        seen["assignees"] = list(assignees)
    if trusted_author is not None:
        seen["trusted_author"] = trusted_author
    kept = json.dumps(seen)
    if kept != row["issue_seen"]:
        hint(conn, "ticket", ticket_id)
        conn.execute("UPDATE tickets SET issue_seen = ? WHERE id = ?", (kept, ticket_id))


def _pending(conn: sqlite3.Connection, kind: str, ticket_id: int) -> bool:
    """Whether a write of this kind for this ticket is still waiting to be sent."""
    return bool(
        conn.execute(
            "SELECT 1 FROM outbox WHERE state = 'pending' AND kind = ? AND idem_key GLOB ?",
            (kind, f"{kind}:{ticket_id}:*"),
        ).fetchone()
    )


# --- what the factory writes on an issue for a ticket ------------------------------------------


def _origin(conn: sqlite3.Connection, ticket: Mapping) -> str:
    """The line that says where a ticket written in the factory came from; empty for one that was
    read from an issue."""
    if ticket["source"] != "console":
        return ""
    if ticket["follow_up_context"]:
        return f"Written in the factory's Console by {ticket['created_by']} as a follow-up."
    parent = conn.execute("SELECT kind, title FROM tickets WHERE id = ?", (ticket["parent_id"],)).fetchone()
    if parent and parent["kind"] == "review":
        return "Suggested by the factory's run review."
    if parent and parent["kind"] == "plan":
        return f"Filed by the factory's planning agent, from {ticket['created_by']}'s plan \"{parent['title']}\"."
    if parent and parent["kind"] == "ship":
        return f"Filed by the factory's agent, which came across it while working on \"{parent['title']}\"."
    return f"Written in the factory's Console by {ticket['created_by']}."


def _tail(origin: str) -> str:
    return f"\n\n---\n*{origin}*" if origin else ""


def _body(ticket: Mapping, origin: str, pictures: str = "") -> str:
    """An issue's text for a ticket: what is wanted, the pictures pasted with it, what done looks like,
    and where it came from. `pictures` is the text that shows them (`owner_pictures.shown`)."""
    shown = f"\n\n{pictures}" if pictures else ""
    done_when = f"\n\n## Done when\n\n{ticket['done_when']}" if ticket["done_when"] else ""
    return f"{ticket['wanted']}{shown}{done_when}{_tail(origin)}"


def _pick_labels(ticket: Mapping) -> list[str]:
    if ticket["difficulty"]:
        restriction = [f"agent:{ticket['routing_agent']}"] if ticket["routing_agent"] else []
        return [f"difficulty:{ticket['difficulty']}", *restriction]
    return [f"{part}:{ticket[part]}" for part in PICK if ticket[part]]


def _settings_labels(ticket: Mapping) -> list[str]:
    """The owner's labels for what a ticket holds: `ready` once it is queued, its settings, its pick."""
    names = ["ready"] if ticket["state"] in STARTED else []
    names += [label for label, column in FLAGS.items() if ticket[column]]
    return names + _pick_labels(ticket)


def every_label(adapters: Mapping) -> list[str]:
    """Starter labels for issue repositories. Never publish an account’s cached catalogue."""
    names = [*ABOUT]
    names += [f"agent:{adapter.name}" for adapter in adapters.values()]
    names += [f"model:{model['id']}" for adapter in adapters.values() for model in adapter.models]
    levels = dict.fromkeys(
        level for adapter in adapters.values() for level in picks.all_levels(adapter, bundled_only=True)
    )
    return list(dict.fromkeys(names + [f"level:{level}" for level in levels]))


def _look_of(name: str) -> tuple[str, str]:
    """The colour and the description a label is made with."""
    return ABOUT.get(name.lower()) or (PICK_COLOUR, PICK_ABOUT.get(_part(name), ""))


def _words(comment: IssueComment) -> str:
    return comment.body.strip()[:MOST]


def _fresh(comments: list[IssueComment], have: set[str]) -> list[IssueComment]:
    """Only an owner's own words, oldest first, once."""
    wanted = [c for c in comments if c.author.owner and str(c.id) not in have and _words(c)]
    return sorted(wanted, key=lambda c: (c.created_at, c.id))


# --- reading: issues become tickets, owners' comments reach sessions -------------------------


async def poll(engine: Engine) -> None:
    """Read what changed on the issues of every repository whose issues are taken.

    Safe to call every few seconds: each repository's issues are asked for at most once a minute.
    One repository's failure does not stop the others; its reason is kept in `problems`."""
    memory = _memory(engine)
    if "poll" in memory.busy:
        return
    memory.busy.add("poll")
    try:
        with engine.store.read() as conn:
            sources = active_sources(conn).values()
        changed: list[str] = []
        for source in sources:
            repo_id = source["repo_id"]
            every = POLL_EVERY_NOTIFIED if hooks.slow(engine, source["connection_id"]) else POLL_EVERY
            if time.monotonic() - memory.asked.get(repo_id, float("-inf")) < every:
                continue
            memory.asked[repo_id] = time.monotonic()
            try:
                await _read_repo(engine, memory, source, changed)
            except outbox.Paused:
                memory.asked.pop(repo_id, None)
                continue
            except Exception as problem:  # noqa: BLE001 - one repository's trouble must not stop the others
                memory.reading[repo_id] = _why(problem)
            _report(memory, repo_id)
        if changed:
            engine.poke()
    finally:
        memory.busy.discard("poll")


def refresh_connection(engine: Engine, connection_id: int) -> None:
    memory = _memory(engine)
    with engine.store.read() as conn:
        for repo_id, source in active_sources(conn).items():
            if source["connection_id"] == connection_id:
                memory.seen.pop(repo_id, None)
                due_now(engine, repo_id)
    engine.poke()


def due_now(engine: Engine, repo_id: int) -> None:
    """A notification pointed at this repository's issues: read them on the next pass, not when the
    timer says. The read is `poll`'s own, so a notification can cause nothing a timer could not."""
    _memory(engine).asked.pop(repo_id, None)


async def _read_repo(engine: Engine, memory: _Memory, source: sqlite3.Row, changed: list[str]) -> None:
    repo_id, since = source["repo_id"], source["issues_cursor"]
    client = _client(engine, source)
    with engine.store.write() as conn:
        if source["ideas"] and not modules.enabled(conn, "ideas"):
            raise outbox.Paused
        _catch_up(conn, repo_id, engine.adapters)
    # An upgrade or change of identity also needs older open issues. Read the incremental
    # feed last so closures and edits during that scan take precedence.
    older = []
    if since and source["refresh_issues"]:
        older, _ = await client.changes(None)
    issues, newest = await client.changes(since)
    if older:
        recent = {i.number for i in issues}
        issues.extend(i for i in older if i.number not in recent)
    seen = memory.seen.setdefault(repo_id, {})
    refused = []
    for issue in issues:
        # Two assignments can share a timestamp because the feed only records whole seconds.
        snapshot = (issue.updated_at, issue.assignees, issue.open, frozenset(_labels(issue)))
        if seen.get(issue.number) == snapshot and not source["refresh_issues"]:
            continue
        try:
            took = await _read_issue(engine, client, repo_id, issue, bool(source["ideas"]))
            if took is None:  # the factory is making this issue right now: it is looked at again
                continue
            if took:
                changed.append(issue.key)
        except Refused as problem:  # this issue cannot be taken as it is; the others still can
            refused.append(f"{issue.key}: {problem.message}")
        seen[issue.number] = snapshot
    if newest or source["refresh_issues"]:
        cursor = max(_shift(newest, -OVERLAP), since or "") if newest else since
        with engine.store.write() as conn:
            if source["ideas"] and not modules.enabled(conn, "ideas"):
                raise outbox.Paused
            conn.execute(
                "UPDATE repos SET issues_cursor = ?, refresh_issues = 0 "
                "WHERE id = ? AND owner_issues = ? AND connection_id IN "
                "(SELECT id FROM connections WHERE id = ? AND settings = ?)",
                (cursor, repo_id, source["owner_issues"], source["connection_id"], source["settings"]),
            )
        memory.seen[repo_id] = {n: value for n, value in seen.items() if cursor and value[0] >= cursor}
    if refused:
        memory.reading[repo_id] = "; ".join(refused)[:300]
    else:
        memory.reading.pop(repo_id, None)
    with engine.store.write() as conn:  # the connection answered
        conn.execute("UPDATE connections SET heard_at = ? WHERE id = ?", (now(), source["connection_id"]))


def _catch_up(conn: sqlite3.Connection, repo_id: int, adapters: Mapping) -> None:
    """What the factory still owes a repository whose issues it takes, queued once at each look.

    The labels are made there. A ticket written in the Console that is still open and has no issue
    gets one: one written before issues were made for such tickets, or before its issues were taken.
    And a ticket whose issue was never compared with the store is shown its state, and has what was
    set in the Console written to it as labels, which nothing did before the labels were the settings."""
    version = hashlib.sha256("\n".join(every_label(adapters)).encode()).hexdigest()[:12]
    # The key says it names a repository: an older write of this kind named something else by number.
    outbox.enqueue(conn, "issue_labels", {"repo_id": repo_id}, f"issue_labels:r{repo_id}:{version}")
    open_ones = conn.execute(
        "SELECT * FROM tickets WHERE repo_id = ? AND state NOT IN ('done', 'closed') AND (issue IS NULL OR "
        "issue_seen IS NULL) ORDER BY id",
        (repo_id,),
    ).fetchall()
    stale = (datetime.now(UTC) - timedelta(seconds=REARM_AFTER)).strftime("%Y-%m-%dT%H:%M:%SZ")
    for ticket in open_ones:
        if ticket["issue"] is None:
            work.to_issue(conn, ticket["id"], "issue_create")
            conn.execute(  # the outbox gave up on it, or dropped it while no issues were taken: try afresh
                "UPDATE outbox SET state = 'pending', attempts = 0, last_error = '', next_try_at = ?, created_at = ? "
                "WHERE idem_key = ? AND state IN ('failed', 'dropped') AND created_at < ?",
                (now(), now(), f"issue_create:{ticket['id']}", stale),
            )
            continue
        outbox.enqueue(conn, "issue_state", {"ticket_id": ticket["id"]}, f"issue_state:{ticket['id']}:first")
        names = [name for name in _settings_labels(ticket) if not _part(name) and name != "ready"]
        names += ["pick"] if _pick_labels(ticket) else []
        if names:
            write = {"ticket_id": ticket["id"], "names": names}
            outbox.enqueue(conn, "issue_settings", write, f"issue_settings:{ticket['id']}:first")


def _ticket_of(conn: sqlite3.Connection, repo_id: int, number: int) -> sqlite3.Row | None:
    """The ticket whose issue this is, whichever side it was written on."""
    return conn.execute(
        "SELECT * FROM tickets WHERE repo_id = ? AND issue = ? ORDER BY id LIMIT 1", (repo_id, number)
    ).fetchone()


def _being_made(conn: sqlite3.Connection, repo_id: int) -> bool:
    """Whether the factory is making an issue for one of this repository's tickets right now."""
    return bool(
        conn.execute(
            "SELECT 1 FROM outbox o JOIN tickets t ON o.idem_key = 'issue_create:' || t.id "
            "WHERE o.state = 'pending' AND t.repo_id = ? AND t.issue IS NULL",
            (repo_id,),
        ).fetchone()
    )


def _queued_by_label(conn: sqlite3.Connection, ticket_id: int, by: str) -> bool:
    """Whether the ticket is up next because of the `ready` label, and not because an owner
    pressed Start in the Console or reopened it with a comment."""
    row = conn.execute(
        "SELECT by FROM ticket_phases WHERE ticket_id = ? AND state = 'ready' ORDER BY id DESC LIMIT 1", (ticket_id,)
    ).fetchone()
    return bool(row) and row["by"] == by


def _say_once(conn: sqlite3.Connection, ticket_id: int, words: str) -> None:
    """Say something on the ticket as the factory, unless it is the last thing the factory said there."""
    last = conn.execute(
        "SELECT body FROM ticket_comments WHERE ticket_id = ? AND who = 'factory' ORDER BY id DESC LIMIT 1",
        (ticket_id,),
    ).fetchone()
    if last is None or last["body"] != words:
        work.comment(conn, ticket_id, "factory", "Factory", words)


def _words_of(issue: Issue, tail: str = "") -> tuple[str, str]:
    """An issue's title and what is wanted, as a ticket keeps them. `tail` is the line the factory
    ended the text with when it made the issue; it is no part of what is wanted."""
    title = (issue.title or "").strip()[:200] or f"Issue {issue.key}"
    body = _plain(issue.body)
    if tail and body.endswith(tail.strip()):
        body = body[: -len(tail.strip())].strip()
    return title, body[:MOST] or title


def _refs(conn: sqlite3.Connection, ticket_id: int) -> set[str]:
    rows = conn.execute(
        "SELECT source_ref FROM ticket_comments WHERE ticket_id = ? AND source_ref IS NOT NULL", (ticket_id,)
    )
    return {row["source_ref"] for row in rows}


def _done_at(conn: sqlite3.Connection, ticket_id: int) -> str:
    row = conn.execute(
        "SELECT at FROM ticket_phases WHERE ticket_id = ? AND state = 'done' ORDER BY id DESC LIMIT 1", (ticket_id,)
    ).fetchone()
    return row["at"] if row else ""


async def still_assigned(engine: Engine, source: sqlite3.Row, number: int) -> bool:
    """Check again with the source before uploading a snapshot to an issue."""
    try:
        client = _client(engine, source)
        issue = await client.issue(number)
    except (LookupError, IssueError, CodeHostError, httpx.HTTPError) as problem:
        raise Refused("unverified_issue", "Cannot verify the issue assignment.", 502) from problem
    return _allowed(source, issue) and issue.assigned_to(client.worker)


async def may_merge(engine: Engine, repo_id: int, ticket_id: int) -> bool:
    """Delivery can run before the next poll, including immediately after a restart."""
    with engine.store.read() as conn:
        row = conn.execute(
            "SELECT r.issues, t.issue FROM tickets t JOIN repos r ON r.id = t.repo_id WHERE t.id = ? AND r.id = ?",
            (ticket_id, repo_id),
        ).fetchone()
        if row is None or not row["issues"]:
            return row is not None
        source = active_sources(conn).get(repo_id)
    if not source or not row["issue"]:
        return False
    try:
        client = _client(engine, source)
        issue = await client.issue(row["issue"])
    except (LookupError, IssueError) as problem:
        raise CodeHostError("Cannot verify the issue assignment.") from problem
    if not issue.open or not issue.assigned_to(client.worker):
        due_now(engine, repo_id)
        return False
    with engine.store.read() as conn:
        return _accepts(conn, repo_id, issue) and work.issue_workers(conn).get(repo_id) == client.worker


def can_dispatch(engine: Engine, conn: sqlite3.Connection, ticket_id: int) -> bool:
    """Consume a single fresh source check. A slow source must not block local tickets."""
    ticket = conn.execute(
        "SELECT t.repo_id, t.issue, t.state, t.round, t.issue_seen, r.connection_id, r.owner_issues, c.settings "
        "FROM tickets t JOIN repos r ON r.id = t.repo_id JOIN connections c ON c.id = r.connection_id "
        "JOIN projects p ON p.id = r.project_id "  # an idea of a project is never an issue (`work.project_idea`)
        "WHERE t.id = ? AND r.issues = 1 AND (t.kind = 'ship' OR (t.kind = 'idea' AND p.ideas != 0))",
        (ticket_id,),
    ).fetchone()
    if ticket is None:
        return True
    if not ticket["issue"] or _pending(conn, "issue_settings", ticket_id) or _pending(conn, "issue_reopen", ticket_id):
        return False
    memory = _memory(engine)
    key = tuple(ticket)
    at = time.monotonic()
    verified = memory.verified.pop(ticket_id, None)
    if verified and verified[0] == key and verified[1] > at:
        return True
    if memory.checking or memory.hold.get(("dispatch", ticket_id), 0) > at:
        return False
    source = active_sources(conn).get(ticket["repo_id"])
    if source is None:
        return False
    memory.checking.add(ticket_id)
    task = asyncio.create_task(_verify(engine, source, ticket_id, ticket, memory))
    engine.beside.add(task)
    task.add_done_callback(engine.beside.discard)
    return False


async def _verify(engine: Engine, source: sqlite3.Row, ticket_id: int, ticket: sqlite3.Row, memory: _Memory) -> None:
    repo_id = source["repo_id"]
    try:
        client = _client(engine, source)
        issue = await client.issue(ticket["issue"])
        ready = ticket["state"] == "ready"
        allowed = _allowed(source, issue) and issue.open and issue.assigned_to(client.worker)
        if allowed and ready:
            allowed = "ready" in _labels(issue) and not _may_queue(
                await client.label_actor(issue.number, "ready"), client
            )
        if allowed and ready:
            # A fresh assignment alone is insufficient. The owner may have edited
            # the work or its routing during assessment, before the next poll.
            seen = _seen(ticket)
            if (
                seen["text"] != _digest(issue.title, issue.body)
                or set(seen["labels"]) != _owners_labels(issue.labels, engine.adapters)
            ):
                await _read_issue(engine, client, repo_id, issue, bool(source["ideas"]))
                # Accepted changes update issue_seen, invalidating this verification's
                # key. Rejected labels leave the existing instructions in force.
        if allowed:
            memory.verified[ticket_id] = (tuple(ticket), time.monotonic() + 5)
        else:
            memory.hold["dispatch", ticket_id] = time.monotonic() + RETRY_AFTER
            await _read_issue(engine, client, repo_id, issue, bool(source["ideas"]))
    except Exception as problem:  # noqa: BLE001 - leave the slot free and retry after a source failure
        memory.hold["dispatch", ticket_id] = time.monotonic() + RETRY_AFTER
        memory.reading[repo_id] = _why(problem)
        _report(memory, repo_id)
    finally:
        memory.checking.discard(ticket_id)
        engine.poke()


def _inbox_source(engine: Engine, repo_id: int) -> TicketSource:
    with engine.store.read() as conn:
        source = active_sources(conn).get(repo_id)
    if not source or source["ideas"]:
        raise Refused("no_issue_source", "Choose a project repository with issue sync enabled.", 409)
    try:
        return _client(engine, source)
    except LookupError as problem:
        raise Refused("source_unavailable", "Check the repository connection under Settings.", 503) from problem


async def inbox(engine: Engine, repo_id: int) -> list[dict]:
    """Read open issues on demand, independently of the incremental poll cursor."""
    client = _inbox_source(engine, repo_id)
    try:
        issues, _ = await client.changes(None)
    except (IssueError, CodeHostError, httpx.HTTPError) as problem:
        raise Refused("source_unavailable", "Could not read the repository’s issues. Try again.", 503) from problem
    with engine.store.read() as conn:
        source = active_sources(conn).get(repo_id)
        if source is None:
            return []
        tracked = {r[0] for r in conn.execute("SELECT issue FROM tickets WHERE repo_id = ?", (repo_id,))}
    return [
        {
            "number": i.number,
            "title": i.title,
            "url": i.url,
            "author": i.author.name,
            "labels": i.labels,
            "assignees": list(i.assignees),
        }
        for i in reversed(issues)
        if _allowed(source, i) and i.open and i.number not in tracked and not _wanted(i, False)
    ]


async def import_issues(engine: Engine, repo_id: int, numbers: list[int]) -> dict:
    """Re-read each selection. The normal poll handles issues that became ready meanwhile."""
    client = _inbox_source(engine, repo_id)
    imported, skipped = [], []
    for number in dict.fromkeys(numbers):
        with engine.store.read() as conn:
            if _ticket_of(conn, repo_id, number):
                skipped.append(number)
                continue
        try:
            issue = await client.issue(number)
            if not issue.open or _wanted(issue, False):
                skipped.append(number)
                continue
            taken = await _read_issue(engine, client, repo_id, issue, manual=True)
        except IssueGone:
            skipped.append(number)
            continue
        except (IssueError, CodeHostError, httpx.HTTPError, outbox.Paused) as problem:
            engine.poke()
            count = len(imported)
            message = (
                f"Imported {count} draft{'s' if count != 1 else ''} before the connection stopped. "
                "Check issue sync and try again. Already imported issues will be skipped."
            )
            raise Refused("import_interrupted", message, 503) from problem
        (imported if taken else skipped).append(number)
    due_now(engine, repo_id)
    engine.poke()
    return {"imported": imported, "skipped": skipped}


_CLOSED_AS = {"completed": "as completed", "not_planned": "as not planned", "duplicate": "as a duplicate"}


async def _closed_why(client: TicketSource, issue: Issue) -> str:
    """What happened on the source to a closed issue, in words kept with the move that closes its
    ticket, for the run report: who closed it and how, as far as the source says. A list of issues
    may leave out who closed one, so the issue itself is asked; when that fails it is left unsaid."""
    closer = issue.closed_by
    if not closer:
        try:
            closer = (await client.issue(issue.number)).closed_by
        except Exception:  # noqa: BLE001 - only the report loses this; the ticket closes all the same
            closer = ""
    how = _CLOSED_AS.get(issue.closed_reason, f"as {issue.closed_reason}" if issue.closed_reason else "")
    return (
        f"its issue {issue.key} was closed there by {closer or 'someone the issue does not name'}"
        + (f", {how}" if how else "")
    )


def _wanted(issue: Issue, ideas: bool) -> bool:
    """Whether an issue becomes a ticket: one labelled `foreman` or `ready`; or, in the
    ideas repository, any open one; or one the factory itself wrote, for a ticket written in the
    Console, which a store that was lost finds again this way, queued or not."""
    ours = issue.author.factory
    return issue.open and (ideas or ours or bool({"ready", "foreman"} & _labels(issue)))


APPROVAL_KEPT = (
    "The `approval` label was taken off this issue by {who}, who is not an owner of this factory, so its "
    "change still waits for approval, and the label was put back. An owner can take it off, or turn it off "
    "in the Console."
)


async def _read_issue(
    engine: Engine, client: TicketSource, repo_id: int, issue: Issue, ideas: bool = False, *, manual: bool = False
) -> bool | None:
    """Take in one changed issue. The source is asked first, then everything is saved together.

    None says the issue was left for the next look: the factory itself is making it right now, for
    a ticket written in the Console, and its number is not kept yet."""
    number = issue.number
    is_open = issue.open
    with engine.store.read() as conn:
        if ideas and not modules.enabled(conn, "ideas"):
            raise outbox.Paused
        if not _accepts(conn, repo_id, issue):
            return False
        ticket = _ticket_of(conn, repo_id, number)
        have = _refs(conn, ticket["id"]) if ticket else set()
        done_at = _done_at(conn, ticket["id"]) if ticket and ticket["state"] == "done" else None
        if ticket is None and issue.author.factory and _being_made(conn, repo_id):
            return None
    if ticket is None and not manual and not _wanted(issue, ideas):
        return False
    comments = await client.comments(number) if issue.has_comments else []
    fresh = _fresh(comments, have)
    reopened = None
    if done_at is not None and is_open and fresh:
        reopened = await client.reopened_since(number, done_at)
    labels = _labels(issue)
    not_queued = ""
    if is_open and "ready" in labels and (ticket is None or ticket["state"] in ("draft", "ready")):
        # Only an owner's label queues work: who put it on is read from the issue's own events.
        not_queued = _may_queue(await client.label_actor(number, "ready"), client)
    verified = set()
    for name in sorted(_routing_checks(ticket, issue, engine.adapters)):
        actor = await client.label_actor(number, name, removed=name not in labels)
        if _trusted(actor):
            verified.add(name)
    approval_kept = ""
    if ticket is not None and ticket["approval"] and "approval" not in labels and "approval" in _seen(ticket)["labels"]:
        # `approval` was on the issue and is gone. Taking it off lets a change merge by itself, so
        # that counts only from an owner.
        actor = await client.label_actor(number, "approval", removed=True)
        if not actor.owner:
            approval_kept = APPROVAL_KEPT.format(who=actor.name or "someone the issue's record does not name")
    if ticket is not None and not is_open and ticket["state"] not in work.FINISHED:
        if not await delivery.before_issue_close(engine, ticket["id"]):
            return None
    closing = ticket is not None and not is_open and ticket["state"] not in work.FINISHED
    closed_why = await _closed_why(client, issue) if closing else ""
    stopped: list[int] = []
    with engine.store.write() as conn:
        if ideas and not modules.enabled(conn, "ideas"):
            raise outbox.Paused
        # The owner may have removed this project during the network requests above.
        if not work.takes_issues(conn, repo_id):
            raise outbox.Paused
        if not _accepts(conn, repo_id, issue) or (manual and _ticket_of(conn, repo_id, number)):
            return False
        changed = _apply(
            conn,
            repo_id,
            client,
            issue,
            fresh,
            reopened,
            ideas,
            not_queued,
            stopped,
            engine.adapters,
            approval_kept,
            verified=verified,
            manual=manual,
            closed_why=closed_why,
        )
    for session_id in stopped:  # a turn that is running is cut off, as when a ticket is closed in the Console
        task = engine.tasks.get(session_id)
        if task:
            task.cancel()
    return changed


def _take_flags(
    conn: sqlite3.Connection, ticket_id: int, seen: set[str], theirs: set[str], approval_kept: str, updated_at: str
) -> None:
    """Read only flags changed on the issue. Leave a pending Console write alone."""
    for label, column in FLAGS.items():
        on = label in theirs
        if on == (label in seen):
            continue
        if label == "approval" and not on and approval_kept:
            # Taken off by someone who is not an owner: it stays, and the label is put back.
            _say_once(conn, ticket_id, approval_kept)
            write = {"ticket_id": ticket_id, "names": ["approval"]}
            outbox.enqueue(conn, "issue_settings", write, f"issue_settings:{ticket_id}:kept:{updated_at}")
            theirs.add("approval")  # still what was last seen, so it is looked at again until it is back
            continue
        conn.execute(f"UPDATE tickets SET {column} = ? WHERE id = ?", (int(on), ticket_id))


def _take_choice(
    conn: sqlite3.Connection,
    ticket_id: int,
    issue: Issue,
    seen: set[str],
    theirs: set[str],
    adapters: Mapping,
    required: set[str],
    verified: set[str],
) -> None:
    """An explicit choice applies to the next turn, even if it starts a follow-up round."""
    previous, current = _pick_set(seen, adapters), _pick_set(theirs, adapters)
    if current != previous:
        try:
            pick, fault = _pick_of(issue.labels, adapters)
            if unverified := required - verified:
                # Retry on the next issue change. An owner might remove and reapply the very
                # same labels between polls, leaving only their events to tell us who did it.
                theirs.difference_update(current)
                theirs.update(previous)
                labels = ", ".join(f"`{name}`" for name in sorted(unverified))
                raise Refused("unverified_labels", f"Could not verify that an owner or the factory changed {labels}.")
            if fault:
                if any(_part(name) == "difficulty" for name in seen):
                    raise Refused("bad_pick", fault)
                _say_once(conn, ticket_id, f"The ticket uses Automatic. {fault}")
            if pick and "difficulty" in pick:
                work.set_ticket_choice(conn, ticket_id, None, pick["difficulty"], pick["routing_agent"])
            else:
                work.set_ticket_choice(conn, ticket_id, pick, None, None, verified=current <= verified)
        except Refused as refused:
            _say_once(conn, ticket_id, f"The ticket's model choice was left unchanged. {refused.message}")


def _apply(
    conn: sqlite3.Connection,
    repo_id: int,
    client: TicketSource,
    issue: Issue,
    fresh: list[IssueComment],
    reopened: str | None,
    ideas: bool = False,
    not_queued: str = "",
    stopped: list[int] | None = None,
    adapters: Mapping | None = None,
    approval_kept: str = "",
    *,
    verified: set[str],
    manual: bool = False,
    closed_why: str = "",
) -> bool:
    """Save what one issue says now. Doing it again with the same issue changes nothing.

    `ideas` says the issue is in the ideas repository: it is an idea, a draft until labelled `ready`.
    `not_queued` is why its `ready` label queues nothing; empty when an owner put it on. The
    sessions a closed issue stopped are added to `stopped`, for their turns to be cut off.
    `approval_kept` is why an `approval` label that was taken off still holds. `client` identifies the source.
    `closed_why` is what happened on the source, kept with the move when a closed issue closes its ticket."""
    work.reading_source(conn)  # whatever an owner did here is on the issue already
    number = issue.number
    labels = _labels(issue)
    is_open = issue.open
    ticket = _ticket_of(conn, repo_id, number)
    changed = False
    if ticket is None:
        if not manual and not _wanted(issue, ideas):
            return False
        title, wanted = _words_of(issue)
        home = conn.execute("SELECT project_id FROM repos WHERE id = ?", (repo_id,)).fetchone()
        ticket_id = work.add_ticket(
            conn,
            home["project_id"],
            title,
            wanted,
            "",
            issue.author.name or client.label,
            False,  # a draft first: it is queued just below, by the label, if an owner put that on
            source=client.kind,
            key=issue.key,
            url=issue.url,
            kind="idea" if ideas else "ship",
            issue=number,
            repo_id=repo_id,  # a ticket that comes from an issue works in that issue's repository
        )
        state, changed, seen = "draft", True, _seen({"issue_seen": None})
    else:
        ticket_id, state, seen = ticket["id"], ticket["state"], _seen(ticket)
        if state in ("draft", "ready"):
            if seen["text"] is None:  # a ticket from before the issue's text was compared with what was seen
                title, wanted = _words_of(issue)
                edited, done_when = (title, wanted) != (ticket["title"], ticket["wanted"]), ticket["done_when"]
            else:  # the text changed on the issue: all of it is now what is wanted
                title, wanted = _words_of(issue, _tail(_origin(conn, ticket)))
                edited, done_when = _digest(issue.title, issue.body) != seen["text"], ""
            if edited:
                work.edit_ticket(conn, ticket_id, title, wanted, done_when, write=False)
    mine = issue.assigned_to(client.worker)
    legacy = ticket is not None and "assignees" not in seen and not ideas
    if is_open and "foreman" not in labels and (manual or legacy or "ready" in labels or issue.author.factory):
        if not _pending(conn, "issue_track", ticket_id):
            work.to_issue(conn, ticket_id, "issue_track")
    seen_labels = set(seen["labels"])
    kept = _owners_labels(issue.labels, adapters or {})
    if state not in work.FINISHED:
        _take_flags(conn, ticket_id, seen_labels, kept, approval_kept, issue.updated_at)
    if state not in work.FINISHED or (state == "done" and not ideas):
        required = _routing_checks(ticket, issue, adapters or {})
        _take_choice(conn, ticket_id, issue, seen_labels, kept, adapters or {}, required, verified)
    if not is_open:
        # The issue was closed: so is its ticket. Not while the factory is opening it again, for an
        # owner who took the ticket up again in the Console.
        if ticket is not None and state not in work.FINISHED and not _pending(conn, "issue_reopen", ticket_id):
            closed = work.close_ticket(conn, ticket_id, client.label, closed_why)
            if stopped is not None:
                stopped += closed
            changed = True
    elif state in ("working", "needs_owner", "checks", "approval") and not mine:
        ended = work.stop_sessions(conn, ticket_id, "The issue is no longer assigned to this factory.")
        if stopped is not None:
            stopped.extend(ended)
        conn.execute("UPDATE tickets SET round = round + 1, follow_up_comment = NULL WHERE id = ?", (ticket_id,))
        work.set_state(conn, ticket_id, "draft", client.label)
        changed = True
    elif state == "draft" and "ready" in labels:
        if not_queued:
            _say_once(conn, ticket_id, not_queued)
        elif mine:
            try:
                work.start(conn, ticket_id, client.label)
                changed = True
            except Refused:
                pass
    elif state == "ready" and not_queued and not _pending(conn, "issue_settings", ticket_id):
        work.unqueue(conn, ticket_id, client.label)
        _say_once(conn, ticket_id, not_queued)
        changed = True
    elif state == "ready" and not mine and (issue.assignees or not _pending(conn, "issue_settings", ticket_id)):
        work.unqueue(conn, ticket_id, client.label)
        changed = True
    elif state == "ready" and "ready" not in labels:
        # The label was taken off before any session started. One that was never on the issue takes
        # nothing back: a ticket queued in the Console whose label is still on its way there.
        if "ready" in seen_labels or _queued_by_label(conn, ticket_id, client.label):
            work.unqueue(conn, ticket_id, client.label)
    _remember(conn, ticket_id, _digest(issue.title, issue.body), kept, issue.assignees, _trusted(issue.author))

    have = _refs(conn, ticket_id)
    fresh = [comment for comment in fresh if str(comment.id) not in have]
    follow = None
    if fresh and reopened and is_open and fresh[-1].created_at >= _shift(reopened, -REOPEN_SLACK):
        follow = fresh.pop()  # the owner reopened a done ticket: their newest words say what to change
    for comment in fresh:
        work.owner_said(conn, ticket_id, comment.author.name, _words(comment))
        _mark(conn, ticket_id, comment.id)
        changed = True
    if follow is not None:
        state = conn.execute("SELECT state FROM tickets WHERE id = ?", (ticket_id,)).fetchone()["state"]
        if state == "done" and not ideas and mine:  # an idea that was built is not explored again: the words are kept
            work.follow_up(conn, ticket_id, follow.author.name, _words(follow))
        else:
            work.owner_said(conn, ticket_id, follow.author.name, _words(follow))
        _mark(conn, ticket_id, follow.id)
        changed = True
    if mine:
        _state_shown(conn, ticket_id, labels, issue.updated_at)
    return changed


def _state_shown(conn: sqlite3.Connection, ticket_id: int, labels: set[str], at: str) -> None:
    """Put the state label right if the issue shows another, or none, or two.

    This is the only use the factory makes of a `state:` label it reads: comparing it with the
    state the store holds. It never decides anything by it."""
    state = conn.execute("SELECT state FROM tickets WHERE id = ?", (ticket_id,)).fetchone()["state"]
    want = STATE_LABELS.get(state)
    if {name for name in labels if name.startswith(STATE)} == ({want} if want else set()):
        return
    if not _pending(conn, "issue_state", ticket_id):  # a move just made is already on its way
        outbox.enqueue(conn, "issue_state", {"ticket_id": ticket_id}, f"issue_state:{ticket_id}:seen:{at}")


def _mark(conn: sqlite3.Connection, ticket_id: int, comment_id: object) -> None:
    """Say where the comment just recorded on this ticket came from, so it is never taken in again."""
    conn.execute(
        "UPDATE ticket_comments SET source_ref = ? "
        "WHERE id = (SELECT max(id) FROM ticket_comments WHERE ticket_id = ?)",
        (str(comment_id), ticket_id),
    )


# --- writing: the factory's side of a ticket, shown on its issue -----------------------------


@dataclass
class _Job:
    """What one ticket's issue still has to be shown."""

    ticket_id: int
    number: int
    comments: list[sqlite3.Row] = field(default_factory=list)
    close: sqlite3.Row | None = None


async def show(engine: Engine) -> None:
    """Show on each issue what the factory did on its ticket, and what the owner did in the Console.

    First the outgoing writes that are due are sent (`write`): issues for tickets written in the
    Console, the state label, the owner's labels, an edit, a close. Then every comment that is not
    on the issue yet is posted as the App, oldest first: the agent's and the factory's as they
    are, an owner's from the Console under their name. The issue of a ticket that is done is
    closed, once. What failed is tried again later, and is kept in `problems`.

    Nothing is written to the issues of a repository whose issues are no longer taken."""
    memory = _memory(engine)
    if "show" in memory.busy:
        return
    memory.busy.add("show")
    try:
        await outbox.send_due(engine.store, engine.handlers, only=work.ISSUE_WRITES)
        with engine.store.read() as conn:
            sources = active_sources(conn)
            workers = work.issue_workers(conn)
            late = _late(conn)
            waiting = conn.execute(
                "SELECT c.id, c.ticket_id, c.who, c.author, c.body, c.preview_id, t.repo_id, t.issue, "
                "t.issue_seen, t.kind FROM ticket_comments c "
                "JOIN tickets t ON t.id = c.ticket_id WHERE t.issue IS NOT NULL AND c.source_ref IS NULL "
                "ORDER BY c.id"
            ).fetchall()
            done = conn.execute(
                "SELECT t.id AS ticket_id, t.repo_id, t.issue, t.round, t.issue_seen, t.kind, "
                "(SELECT max(p.at) FROM ticket_phases p "
                "WHERE p.ticket_id = t.id AND p.state = 'done') AS done_at FROM tickets t "
                "WHERE t.issue IS NOT NULL AND t.state = 'done' ORDER BY t.id"
            ).fetchall()
        told = set(memory.writing) | set(late)  # writes the outbox is still trying, by repository
        memory.writing = late
        for repo_id in told:
            _report(memory, repo_id)
        at = time.monotonic()
        held = {ticket_id for (what, ticket_id), until in memory.hold.items() if what == "ticket" and until > at}
        jobs: dict[int, dict[int, _Job]] = {}
        skipped: set[int] = set()  # repositories with a ticket that is waiting to be tried again

        def job(row: sqlite3.Row) -> _Job | None:
            number = row["issue"]
            if row["repo_id"] not in sources:
                return None
            if "assignees" in _seen(row) and not work.assignment(row, workers).get("mine"):
                return None  # no repeated source reads for an observer's local notes
            if row["ticket_id"] in held:
                skipped.add(row["repo_id"])
                return None
            return jobs.setdefault(row["repo_id"], {}).setdefault(row["ticket_id"], _Job(row["ticket_id"], number))

        for row in waiting:
            if (found := job(row)) is not None:
                found.comments.append(row)
        closing = 0
        for row in done:
            if (row["ticket_id"], row["round"]) in memory.closed or closing >= CLOSES_PER_PASS:
                continue
            if (found := job(row)) is not None:
                found.close = row
                closing += 1

        for repo_id, tickets in jobs.items():
            if memory.hold.get(("repo", repo_id), 0) > at:
                continue
            source = sources[repo_id]
            failed = None
            try:
                client = _client(engine, source)
                for found in tickets.values():
                    try:
                        await _show(engine, memory, client, found, repo_id)
                    except IssueError as problem:
                        memory.hold[("ticket", found.ticket_id)] = time.monotonic() + RETRY_AFTER
                        failed = f"#{found.number}: {_why(problem)}"
            except Exception as problem:  # noqa: BLE001 - one repository's trouble must not stop the others
                memory.hold[("repo", repo_id)] = time.monotonic() + RETRY_AFTER
                failed = _why(problem)
            if failed:
                memory.posting[repo_id] = failed
            elif repo_id not in skipped:
                memory.posting.pop(repo_id, None)
            _report(memory, repo_id)
    finally:
        memory.busy.discard("show")


async def _show(engine: Engine, memory: _Memory, client: TicketSource, job: _Job, repo_id: int) -> None:
    issue = await client.issue(job.number)
    with engine.store.read() as conn:
        allowed = _accepts(conn, repo_id, issue)
    if not allowed or not issue.assigned_to(client.worker):
        memory.hold["ticket", job.ticket_id] = time.monotonic() + RETRY_AFTER
        return
    for comment in job.comments:
        text = comment["body"]
        # Older publication responses contained the private file capability. Strip only
        # known internal paths, including in queued comments that predate revision IDs.
        if "/previews/" in text:
            with engine.store.read() as conn:
                for row in conn.execute("SELECT path FROM previews WHERE instr(?, '/previews/' || path)", (text,)):
                    text = text.replace(f"/previews/{row['path']}", "[private prototype]")
        preview_id = comment["preview_id"]
        if preview_id is not None and comment["who"] in ("agent", "owner"):
            with engine.store.read() as conn:
                rev = work.preview_revision(conn, job.ticket_id, preview_id)
                heading = work.revision_label(rev, preview_id)
                if modules.enabled(conn, "ideas"):
                    link = modules.CATALOG["ideas"].private_link
                    if link and (url := link(conn, preview_id)):
                        heading += f" · [Open in the Console]({url})"
            text = f"{heading}\n\n{text}"
        if comment["who"] == "owner":  # said in the Console: posted by the factory, marked as the owner's
            if pictures := await owner_pictures.shown(engine, repo_id, job.ticket_id, comment["id"]):
                text = f"{text}\n\n{pictures}"
            text = f"**{comment['author']}** said in the Console:\n\n{text}"
        made = await client.post_comment(job.number, text)
        with engine.store.write() as conn:
            conn.execute(
                "UPDATE ticket_comments SET source_ref = ? WHERE id = ? AND source_ref IS NULL",
                (made, comment["id"]),
            )
    if job.close is None:
        return
    try:
        # An issue the owner reopened after the ticket was done is theirs to leave open.
        if issue.open and not await client.reopened_since(job.number, job.close["done_at"] or ""):
            await client.close(job.number, completed=True)
    except IssueGone:
        pass
    memory.closed.add((job.ticket_id, job.close["round"]))


# --- writing through the outbox: what the owner did in the Console, and the ticket's state -----
# Each of these is one outgoing write (`work.ISSUE_WRITES`), saved in the transaction that decided
# it and sent by `show`. Each reads the store again when it is sent and writes what it holds
# then, so sending one twice changes nothing, and the newest of two is what lands. A write for a
# ticket whose repository's issues are no longer taken is dropped: the issue stays, and nothing
# more is written.


def _late(conn: sqlite3.Connection) -> dict[int, str]:
    """Why writes to issues are still being tried, by repository: the newest reason for each."""
    marks = ",".join("?" * len(work.ISSUE_WRITES))
    rows = conn.execute(
        f"SELECT o.payload, o.last_error FROM outbox o WHERE o.state = 'pending' AND o.last_error != '' "
        f"AND o.kind IN ({marks}) ORDER BY o.id",
        work.ISSUE_WRITES,
    ).fetchall()
    late: dict[int, str] = {}
    for row in rows:
        asked = json.loads(row["payload"])
        repo_id = asked.get("repo_id")
        if repo_id is None:
            ticket = conn.execute("SELECT repo_id, key FROM tickets WHERE id = ?", (asked.get("ticket_id"),)).fetchone()
            if ticket is None:
                continue
            repo_id, error = ticket["repo_id"], f"{ticket['key']}: {row['last_error']}"
        else:
            error = row["last_error"]
        late[repo_id] = error[:300]
    return late


def _target(engine: Engine, ticket_id: int, issue: bool = True) -> tuple[sqlite3.Row, sqlite3.Row, TicketSource, str]:
    """A ticket, its repository, its ticket source, and the line that says where the ticket came
    from. A write that no longer makes sense is dropped here, with the reason."""
    with engine.store.read() as conn:
        ticket = conn.execute("SELECT * FROM tickets WHERE id = ?", (ticket_id,)).fetchone()
        source = active_sources(conn, writing=ticket["repo_id"]).get(ticket["repo_id"]) if ticket else None
        origin = _origin(conn, ticket) if ticket else ""
    if ticket is None:
        raise Drop("The ticket is gone.")
    if source is None:
        raise Drop("Tickets are not taken from its repository's issues now: nothing more is written to them.")
    if issue and source["owner_issues"] and not _seen(ticket).get("trusted_author"):
        raise Drop("The issue author has not been verified as an owner or Foreman.")
    if issue and ticket["issue"] is None:
        raise Drop("The ticket has no issue.")
    return ticket, source, _client(engine, source), origin


async def _ensure(memory: _Memory, client: TicketSource, source: sqlite3.Row, names: Iterable[str]) -> None:
    """Make the labels that the repository does not have yet, each with its colour and description."""
    ref = source["host_ref"]
    known = memory.labels.get((source["connection_id"], ref))
    if known is None:
        known = {name.lower() for name in await client.repository_labels()}
        memory.labels[(source["connection_id"], ref)] = known
    for name in names:
        if name.lower() in known:
            continue
        colour, about = _look_of(name)
        await client.create_label(name, colour, about)
        known.add(name.lower())


async def _relabel(
    memory: _Memory, client: TicketSource, source: sqlite3.Row, number: int, add: list[str], remove: list[str]
) -> None:
    """Take some labels off an issue and put others on."""
    for name in remove:
        await client.remove_label(number, name)
    if add:
        await _ensure(memory, client, source, add)
        await client.add_labels(number, add)


async def _write_labels(engine: Engine, memory: _Memory, asked: dict) -> None:
    """Make every label the factory uses on a repository."""
    with engine.store.read() as conn:
        source = active_sources(conn, writing=asked["repo_id"]).get(asked["repo_id"])
    if source is None:
        raise Drop("Tickets are not taken from this repository's issues now.")
    await _ensure(memory, _client(engine, source), source, every_label(engine.adapters))


async def _made_before(
    engine: Engine, client: TicketSource, ticket: sqlite3.Row, title: str, body: str
) -> Issue | None:
    """Recover a creation whose answer was lost without claiming another ticket's issue."""
    found = await client.recent_creations()
    with engine.store.read() as conn:
        taken = {
            row["issue"]
            for row in conn.execute(
                "SELECT issue FROM tickets WHERE repo_id = ? AND issue IS NOT NULL", (ticket["repo_id"],)
            )
        }
    for issue in found:
        if issue.number not in taken and _digest(issue.title, issue.body) == _digest(title, body):
            return issue
    return None


async def _write_create(engine: Engine, memory: _Memory, asked: dict) -> None:
    """Make the issue of a ticket written in the Console: its title and text as they were written,
    a line saying where it came from, and its labels. From then on it is read like any issue."""
    ticket, source, client, origin = _target(engine, asked["ticket_id"], issue=False)
    if ticket["issue"] is not None:
        raise Drop("The ticket has an issue already.")
    if ticket["state"] in work.FINISHED:
        raise Drop("The ticket was finished before its issue was made.")
    pictures = await owner_pictures.shown(engine, ticket["repo_id"], ticket["id"], None)
    title, body = ticket["title"], _body(ticket, origin, pictures)
    owners = [name for name in _settings_labels(ticket) if len(name) <= client.label_limit]
    state = STATE_LABELS.get(ticket["state"])
    labels = ["foreman", *owners] + ([state] if state else [])
    await _ensure(memory, client, source, labels)
    made = await _made_before(engine, client, ticket, title, body)
    if made is None:
        made = await client.create(title, body, labels)
    with engine.store.write() as conn:
        # The number is kept at once, with nothing awaited since the source answered: an issue with a
        # number here is never made twice, and never read as somebody else's.
        hint(conn, "ticket", ticket["id"])
        conn.execute(
            "UPDATE tickets SET issue = ?, url = ? WHERE id = ? AND issue IS NULL",
            (made.number, made.url, ticket["id"]),
        )
        delivery.link_issue(conn, ticket["id"])
        _remember(
            conn, ticket["id"], _digest(title, body), {name.lower() for name in owners},
            made.assignees, _trusted(made.author),
        )
        # What changed in the Console while the source was being asked is written after it.
        after = conn.execute("SELECT * FROM tickets WHERE id = ?", (ticket["id"],)).fetchone()
        if STATE_LABELS.get(after["state"]) != state:
            work.to_issue(conn, ticket["id"], "issue_state")
        if _settings_labels(after) != _settings_labels(ticket):
            work.to_issue(conn, ticket["id"], "issue_settings", SETTINGS)
        if (after["title"], _body(after, origin, pictures)) != (title, body):
            work.to_issue(conn, ticket["id"], "issue_text")
        if after["state"] == "closed":
            work.to_issue(conn, ticket["id"], "issue_close")


async def _write_track(engine: Engine, memory: _Memory, asked: dict) -> None:
    ticket, source, client, _ = _target(engine, asked["ticket_id"])
    await _relabel(memory, client, source, ticket["issue"], ["foreman"], [])


async def _write_state(engine: Engine, memory: _Memory, asked: dict) -> None:
    """Show the ticket's state as the one `state:` label: the right one on, any other off."""
    ticket, source, client, _ = _target(engine, asked["ticket_id"])
    want = STATE_LABELS.get(ticket["state"])
    issue = await client.issue(ticket["issue"])
    if not issue.assigned_to(client.worker):
        raise Drop("Only the assignee's factory publishes its state.")
    on = issue.labels
    shown = [name for name in on if name.lower().startswith(STATE)]
    add = [want] if want and want not in {name.lower() for name in shown} else []
    await _relabel(memory, client, source, ticket["issue"], add, [name for name in shown if name.lower() != want])


async def _write_settings(engine: Engine, memory: _Memory, asked: dict) -> None:
    """Write settings the owner changed in the Console to the issue, as its labels.

    Only the settings named are touched, each as the store holds it now. `ready` is put on a
    ticket that is queued or further, taken off an idea that was shelved, and left alone otherwise:
    the factory never takes it off by itself."""
    ticket, source, client, _ = _target(engine, asked["ticket_id"])
    issue = await client.issue(ticket["issue"])
    starting = "ready" in asked.get("names", []) and ticket["state"] in STARTED
    if starting:
        if not issue.assignees and client.worker:
            issue = await client.assign(issue.number)
        if not issue.assigned_to(client.worker):
            await _read_issue(engine, client, source["repo_id"], issue, bool(source["ideas"]))
            if not issue.assignees:
                raise IssueError("The source did not confirm your assignment. Check repository access.")
            raise Drop("Another person is assigned to this issue.")
    on = {name.lower(): name for name in issue.labels}
    if starting and "ready" in on and _may_queue(await client.label_actor(issue.number, "ready"), client):
        # An explicit Start replaces an untrusted label with the App's own recorded event.
        await client.remove_label(issue.number, on.pop("ready"))
    add: list[str] = []
    remove: list[str] = []
    written: dict[str, set[str]] = {}  # setting -> the labels it is now kept as, in lower case
    unfit: list[str] = []  # settings whose label is longer than the source allows
    for setting in asked.get("names") or ():
        if setting == "ready":
            if ticket["state"] not in (*STARTED, "shelved"):
                continue
            want = ["ready"] if ticket["state"] in STARTED else []
        elif setting in FLAGS:
            want = [setting] if ticket[FLAGS[setting]] else []
        elif setting == "pick":
            want = _pick_labels(ticket)
            if ticket["difficulty"]:
                # A Console confirmation of an untrusted label needs its own event for a future import.
                for name in want:
                    if name in on and not _trusted(await client.label_actor(issue.number, name)):
                        remove.append(on.pop(name))
        else:
            continue
        fits = {name.lower(): name for name in want if len(name) <= client.label_limit}
        if len(fits) < len(want):
            unfit.append(setting)
        written[setting] = set(fits)
        add += [name for lower, name in fits.items() if lower not in on]
        # Only the factory's own labels come off: another system's `agent:` label is not the pick's.
        remove += [name for lower, name in on.items() if _covers(setting, lower, engine.adapters) and lower not in fits]
    await _relabel(memory, client, source, ticket["issue"], add, remove)
    with engine.store.write() as conn:
        row = conn.execute("SELECT issue_seen FROM tickets WHERE id = ?", (ticket["id"],)).fetchone()
        was = _seen(row)["labels"]
        kept = {name for name in was if not any(_covers(setting, name, engine.adapters) for setting in written)}
        for names in written.values():
            kept |= names
        _remember(conn, ticket["id"], labels=kept, assignees=issue.assignees)
        for setting in unfit:
            _say_once(
                conn,
                ticket["id"],
                f"This ticket's {setting} could not all be written to its issue as labels: "
                f"{client.label} allows up to {client.label_limit} characters per label. "
                "What does not fit is kept in the factory's store only.",
            )


async def _write_text(engine: Engine, memory: _Memory, asked: dict) -> None:
    """Write a ticket's title and text, as edited in the Console, to its issue."""
    ticket, _, client, origin = _target(engine, asked["ticket_id"])
    pictures = await owner_pictures.shown(engine, ticket["repo_id"], ticket["id"], None)
    title, body = ticket["title"], _body(ticket, origin, pictures)
    await client.edit(ticket["issue"], title, body)
    with engine.store.write() as conn:
        _remember(conn, ticket["id"], _digest(title, body))


async def _write_close(engine: Engine, memory: _Memory, asked: dict) -> None:
    """Close the issue of a ticket the owner closed in the Console, as not planned."""
    ticket, _, client, _ = _target(engine, asked["ticket_id"])
    if ticket["state"] != "closed":
        raise Drop("The ticket is not closed any more.")
    if await client.is_open(ticket["issue"]):
        await client.close(ticket["issue"], completed=False)


async def _write_reopen(engine: Engine, memory: _Memory, asked: dict) -> None:
    """Open the issue again for a finished ticket the owner took up again in the Console."""
    ticket, _, client, _ = _target(engine, asked["ticket_id"])
    if ticket["state"] in work.FINISHED:
        raise Drop("The ticket is finished again.")
    if not await client.is_open(ticket["issue"]):
        await client.reopen(ticket["issue"])


_WRITERS = {
    "issue_labels": _write_labels,
    "issue_track": _write_track,
    "issue_create": _write_create,
    "issue_state": _write_state,
    "issue_settings": _write_settings,
    "issue_text": _write_text,
    "issue_close": _write_close,
    "issue_reopen": _write_reopen,
}


async def write(engine: Engine, kind: str, asked: dict) -> None:
    """Send one outgoing write to an issue. The Engine's outbox calls this for each of
    `work.ISSUE_WRITES`, and tries again what the source could not take.

    An issue that is gone is nothing to write to: that write is dropped. Making an issue is
    never dropped for what the source answered: it is tried again, and the reason is kept in `problems`."""
    try:
        await _WRITERS[kind](engine, _memory(engine), asked)
    except IssueGone as problem:
        if kind != "issue_create":
            raise Drop(f"The issue, or its repository, is gone. {_why(problem)}") from problem
        raise
