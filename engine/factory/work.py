"""Projects, their repositories, tickets and their comments, as the store keeps them.

A project is what the factory works on: one or more repositories. No project is made by hand:
adding a repository makes one, named after it (`add_repos`); the owner can rename it, and move
another repository into it (`move_repo`). A ticket belongs to a project and names the one
repository of it that it works in.

What the owner wants of a ticket (its words, whether it is queued, its settings) lives on the
ticket's source. Where the factory takes tickets from a repository's issues, every ticket that
works in that repository is an issue, whichever side it was written on, and what the store holds
of the owner's side is a copy: a change made in the Console is saved here and written to the issue
(`to_issue`). A ticket whose repository's issues are not taken lives here alone, and for it the
store is the ticketing system.
"""

from __future__ import annotations

import json
import re
import sqlite3
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime, timedelta

from factory import (
    builds,
    check_starts,
    criteria,
    designs,
    evidence,
    floor,
    modules,
    outbound,
    outbox,
    owner_pictures,
    picks,
    providers,
    queue_waits,
    routing,
    settings,
    variables,
    verification,
)
from factory.auth import Refused
from factory.check_activity import classify as check_activity
from factory.store import hint, now

TICKET_STATES = ("draft", "ready", "working", "needs_owner", "checks", "approval", "done", "closed", "shelved")
LIVE = ("queued", "working", "needs_owner", "parked")  # session states that still hold the ticket
FINISHED = ("done", "closed")
# Internal actors. A transaction reading a ticket source marks itself with reading_source()
# so a source-side change is never echoed as a new owner action.
FACTORY, AGENT = "Factory", "The agent"


def slug(text: str, limit: int = 40) -> str:
    """Lower-case words joined by dashes, safe in a branch name or a folder name."""
    words = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return words[:limit].strip("-") or "work"


def _text(value: str, what: str, most: int, least: int = 1) -> str:
    value = value.strip()
    if not least <= len(value) <= most:
        got = "nothing" if not value else f"{len(value)} characters"
        raise Refused("bad_text", f"{what} must be {least} to {most} characters. Got {got}.")
    return value


# --- projects and their repositories ----------------------------------------------------------------


# What a row of `projects` is. Only a PROJECT is a project: it is listed as one, takes tickets to
# ship, and has settings. The others are kept in the same table so that a session of theirs gets a
# working copy and a push gate like any other, and nothing shown to an owner or told to an agent
# calls them a project: the ideas repository, one that used to be it, and REVIEWS, the one row run
# reviews belong to (`factory.modules.reviews`).
PROJECT, IDEAS, WAS_IDEAS, REVIEWS = 0, 1, 2, 3
IDEAS_NAME = "Ideas"  # the name of every ideas repository's row; never shown as a project's name
REVIEWS_NAME = "Run review"
MOST_NAME = 60  # characters of a project's name
MOST_FLOOR = 5000  # characters of a project's own safety-floor patterns
MOST_REPOS = 50  # repositories added in one go


def _named(conn: sqlite3.Connection, name: str, but: int | None = None) -> bool:
    """Whether a project, other than `but`, has this name. Capitals are not told apart."""
    return bool(conn.execute("SELECT 1 FROM active_projects WHERE name = ? AND id IS NOT ?", (name, but)).fetchone())


def checked_name(conn: sqlite3.Connection, name: object, but: int | None = None) -> str:
    """A project's name as it is kept: 1 to 60 characters on one line, that no other project has."""
    if not isinstance(name, str):
        raise Refused("bad_text", f"A project's name must be 1 to {MOST_NAME} characters. Got nothing.")
    name = _text(name, "A project's name", MOST_NAME)
    if any(not mark.isprintable() for mark in name):
        raise Refused("bad_name", "A project's name is one line of plain text, with no line break or tab in it.")
    if _named(conn, name, but):
        raise Refused("project_exists", f"There is already a project called {name}. Pick another name.", 409)
    return name


def add_project(conn: sqlite3.Connection, name: str) -> int:
    """A new project, with no repository yet. Nothing the owner does calls this by itself: a
    project is made for a repository that is being added (`add_repos`, `project_for_repo`)."""
    cur = conn.execute("INSERT INTO projects (name, created_at) VALUES (?, ?)", (checked_name(conn, name), now()))
    return int(cur.lastrowid)


def name_for(conn: sqlite3.Connection, host_ref: str, taken: set[str] | None = None) -> str:
    """The name of the project made for a repository: the repository's own name. When a project
    has that name already, the name with its owner (`owner/name`); when that is taken too, the
    first of `name 2`, `name 3` and so on that is free. `taken` are names about to be used, in
    lower case."""
    taken = taken or set()

    def free(name: str) -> bool:
        return name.lower() not in taken and not _named(conn, name)

    short = host_ref.rsplit("/", 1)[-1][:MOST_NAME] or "project"
    for name in (short, host_ref[:MOST_NAME]):
        if free(name):
            return name
    n = 2
    while not free(f"{short[: MOST_NAME - 4]} {n}"):
        n += 1
    return f"{short[: MOST_NAME - 4]} {n}"


def has_issues(conn: sqlite3.Connection, connection_id: int) -> bool:
    """Whether the code host behind a connection has issues the factory can take work from."""
    row = conn.execute("SELECT kind FROM connections WHERE id = ?", (connection_id,)).fetchone()
    return bool(row) and row["kind"] in providers.TICKET_SOURCES


def takes_issues(conn: sqlite3.Connection, repo_id: int | None) -> bool:
    """Whether the tickets that work in this repository, or the ideas of this ideas repository,
    are issues on its code host: its `issues` setting is on, and its code host has issues."""
    row = conn.execute(
        "SELECT r.issues, r.connection_id FROM repos r JOIN projects p ON p.id = r.project_id "
        "WHERE r.id = ? AND p.removed_at IS NULL",
        (repo_id,),
    ).fetchone()
    return bool(row) and bool(row["issues"]) and has_issues(conn, row["connection_id"])


# The kinds of ticket that are issues where their repository's issues are taken. A plan and a run
# review are the factory's own steps, made by it and not written by the owner: they live in the store.
# An idea is an issue only in the ideas repository: an idea of a project lives in the store alone
# (`project_idea`), so it never shows among the project's issues.
ON_ISSUES = ("ship", "idea")


def project_idea(conn: sqlite3.Connection, ticket_id: int) -> bool:
    """Whether a ticket is an idea that belongs to a project: it is explored against that project's
    code, in the one repository it names, and is never an issue."""
    return bool(
        conn.execute(
            "SELECT 1 FROM tickets t JOIN projects a ON a.id = t.project_id "
            "WHERE t.id = ? AND t.kind = 'idea' AND a.ideas = ?",
            (ticket_id, PROJECT),
        ).fetchone()
    )
# Every write the factory makes to a ticket's issue, as the outbox names them. `factory.intake`
# sends them. Each reads the store again when it is sent, so the newest of two is what lands.
ISSUE_WRITES = (
    "issue_track",  # keep imported drafts visible to other factories
    "issue_labels",  # the labels the factory uses, made on a repository
    "issue_create",  # an issue for a ticket written in the Console
    "issue_state",  # the one label that shows the ticket's state
    "issue_settings",  # the owner's labels, for settings changed in the Console
    "issue_text",  # the title and text, edited in the Console
    "issue_close",  # the ticket was closed in the Console
    "issue_reopen",  # a finished ticket was taken up again in the Console
)


def to_issue(conn: sqlite3.Connection, ticket_id: int, what: str, names: tuple[str, ...] | list[str] = ()) -> None:
    """Have one thing about a ticket written to its issue, through the outbox: `what` is one of
    `ISSUE_WRITES`, and `names` the settings an `issue_settings` write is about.

    Nothing is queued for a ticket whose repository's issues are not taken: it lives in the store
    alone. A ticket written in the Console that has no issue yet has one made instead, and that
    write carries everything the ticket holds at the moment it is sent."""
    ticket = conn.execute(
        "SELECT repo_id, kind, source, state, issue FROM tickets WHERE id = ?", (ticket_id,)
    ).fetchone()
    if ticket is None or not takes_issues(conn, ticket["repo_id"]) or project_idea(conn, ticket_id):
        return
    if ticket["issue"] is None:
        if ticket["source"] == "console" and ticket["kind"] in ON_ISSUES and ticket["state"] not in FINISHED:
            outbox.enqueue(conn, "issue_create", {"ticket_id": ticket_id}, f"issue_create:{ticket_id}")
        return
    if what == "issue_create":
        return
    turn = conn.execute("SELECT coalesce(max(id), 0) + 1 FROM outbox").fetchone()[0]
    outbox.enqueue(conn, what, {"ticket_id": ticket_id, "names": list(names)}, f"{what}:{ticket_id}:{turn}")


def add_repo(
    conn: sqlite3.Connection, project_id: int, connection_id: int, host_ref: str, main_branch: str, issues: bool = False
) -> int:
    """A repository of a project. `issues` says whether tickets are also taken from its issues."""
    cur = conn.execute(
        "INSERT INTO repos (project_id, connection_id, host_ref, main_branch, issues, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (project_id, connection_id, host_ref, main_branch, int(issues), now()),
    )
    return int(cur.lastrowid)


def _repo_row(conn: sqlite3.Connection, connection_id: int, host_ref: str) -> sqlite3.Row | None:
    return conn.execute(
        "SELECT r.id, r.project_id, a.ideas, a.name, a.removed_at, a.floor FROM repos r "
        "JOIN projects a ON a.id = r.project_id "
        "WHERE r.connection_id = ? AND r.host_ref = ?",
        (connection_id, host_ref),
    ).fetchone()


def _addable(conn: sqlite3.Connection, connection_id: int, host_ref: str) -> sqlite3.Row | None:
    """Return a removed repository to restore, or refuse one that is already in use."""
    row = _repo_row(conn, connection_id, host_ref)
    if row is None or row["removed_at"]:
        return row
    if row["ideas"] == PROJECT:
        raise Refused("repo_added", f"{host_ref} is already in the project {row['name']}.", 409)
    message = f"{host_ref} is the ideas repository, or was. Ideas are explored there; nothing is built in it."
    raise Refused("is_ideas_repository", message, 409)


def add_repos(
    conn: sqlite3.Connection, connection_id: int, found: list[dict], issues: bool | None = None
) -> list[int]:
    """Add repositories of one connection: a project is made for each, named after it (`name_for`).

    `found` is each repository as its code host gave it: its `name` there and its `main_branch`.
    `issues` says whether tickets are also taken from each one's issues; not given, they are where
    the host has issues for new repositories, or as set before for restored ones.
    All or none: one that cannot be is named."""
    take = has_issues(conn, connection_id) if issues is None else bool(issues) and has_issues(conn, connection_id)
    made, taken = [], set()
    for repo in found:
        previous = _addable(conn, connection_id, repo["name"])
        name = name_for(conn, repo["name"], taken)
        taken.add(name.lower())
        if previous is None:
            project_id = add_project(conn, name)
            repo_id = add_repo(conn, project_id, connection_id, repo["name"], repo["main_branch"], take)
            if repo.get("host_id"):
                conn.execute("UPDATE repos SET host_id = ? WHERE id = ?", (repo["host_id"], repo_id))
            if not repo.get("private") and has_issues(conn, connection_id):
                conn.execute("UPDATE repos SET owner_issues = 1 WHERE id = ?", (repo_id,))
        else:
            # Restore only the chosen repository, even if the owner had grouped several together.
            old_id = previous["project_id"]
            if conn.execute(
                "SELECT 1 FROM repos WHERE project_id = ? AND id != ?", (old_id, previous["id"])
            ).fetchone():
                project_id = add_project(conn, name)
                conn.execute("UPDATE projects SET floor = ? WHERE id = ?", (previous["floor"], project_id))
                conn.execute("UPDATE tickets SET project_id = ? WHERE repo_id = ?", (project_id, previous["id"]))
            else:
                project_id = old_id
                if not _named(conn, previous["name"]):
                    name = previous["name"]
                conn.execute("UPDATE projects SET removed_at = NULL, name = ? WHERE id = ?", (name, project_id))
            conn.execute(
                "UPDATE repos SET project_id = ?, main_branch = ?, issues = coalesce(?, issues) WHERE id = ?",
                (project_id, repo["main_branch"], None if issues is None else take, previous["id"]),
            )
        made.append(project_id)
    return made


def _repos(conn: sqlite3.Connection, project_id: int) -> list[dict]:
    """A project's repositories, oldest first, each with its connection and whether its issues are taken."""
    rows = conn.execute(
        "SELECT r.id, r.host_ref, r.main_branch, r.connection_id, r.issues, r.owner_issues, c.kind, c.label "
        "FROM repos r JOIN connections c ON c.id = r.connection_id WHERE r.project_id = ? ORDER BY r.id",
        (project_id,),
    )
    return [
        dict(r) | {
            "issues": bool(r["issues"]),
            "owner_issues": bool(r["owner_issues"]),
            "can_take_issues": r["kind"] in providers.TICKET_SOURCES,
        }
        for r in rows
    ]


def projects(conn: sqlite3.Connection) -> list[dict]:
    """Every project, by name: its own safety-floor patterns, and its repositories."""
    listed = conn.execute("SELECT id, name, floor FROM active_projects ORDER BY name")
    return [dict(row) | {"repos": _repos(conn, row["id"])} for row in listed.fetchall()]


def project(conn: sqlite3.Connection, project_id: int) -> dict:
    row = conn.execute("SELECT id, name, floor FROM active_projects WHERE id = ?", (project_id,)).fetchone()
    if row is None:
        raise Refused("no_such_project", "There is no such project.", 404)
    return dict(row) | {"repos": _repos(conn, project_id)}


def remove_project(conn: sqlite3.Connection, project_id: int) -> None:
    """Retire a project locally. Keep tickets, repositories and settings for history and re-adding."""
    project(conn, project_id)
    unfinished = conn.execute(
        "SELECT t.key FROM tickets t WHERE t.project_id = ? AND (t.state NOT IN ('done', 'closed') "
        "OR EXISTS (SELECT 1 FROM sessions s WHERE s.ticket_id = t.id "
        "AND s.state IN ('queued', 'working', 'needs_owner', 'parked')) "
        "OR EXISTS (SELECT 1 FROM builds b WHERE b.ticket_id = t.id AND b.state IN ('waiting', 'running'))) "
        "ORDER BY t.id LIMIT 1",
        (project_id,),
    ).fetchone()
    if unfinished:
        message = f"Finish or close {unfinished['key']} and wait for its jobs to stop before removing this project."
        raise Refused("project_busy", message, 409)
    if conn.execute(
        "SELECT 1 FROM image_builds b JOIN repos r ON r.id = b.repo_id "
        "WHERE r.project_id = ? AND b.state IN ('waiting', 'building')",
        (project_id,),
    ).fetchone():
        raise Refused("project_busy", "Wait for the image build to finish before removing this project.", 409)
    # A closed ticket can still have a push or pull request awaiting a reply. Keep the
    # project visible until those writes have settled, including writes already in flight.
    if conn.execute(
        "SELECT 1 FROM outbox o JOIN repos r ON r.id = CASE WHEN o.kind = 'change_text' THEN "
        "(SELECT repo_id FROM changes WHERE id = json_extract(o.payload, '$.change_id')) "
        "ELSE json_extract(o.payload, '$.repo_id') END WHERE o.state = 'pending' "
        "AND o.kind IN ('forward_branch', 'open_change', 'change_text') AND r.project_id = ? LIMIT 1",
        (project_id,),
    ).fetchone():
        raise Refused("project_busy", "Wait for pending pushes and pull requests to finish before removal.", 409)
    variables.clear(conn, project_id)
    conn.execute("DELETE FROM machine_projects WHERE project_id = ?", (project_id,))
    conn.execute("UPDATE projects SET removed_at = ? WHERE id = ?", (now(), project_id))


def project_settings(conn: sqlite3.Connection, project_id: int, changes: dict) -> None:
    """Change a project's settings: its own safety-floor patterns. Whether a change merges by
    itself is not one: that is the ticket's. Whether issues are taken is a repository's
    (`repo_settings`), and the name has a call of its own (`rename_project`)."""
    project(conn, project_id)
    if changes.get("floor") is not None:
        patterns = _text(changes["floor"], "The floor", MOST_FLOOR, 0)
        conn.execute("UPDATE projects SET floor = ? WHERE id = ?", (patterns, project_id))


def rename_project(conn: sqlite3.Connection, project_id: int, name: object) -> None:
    """Give a project another name. Its tickets, their keys and everything on the code host stay
    as they are: the name is the factory's own."""
    project(conn, project_id)
    conn.execute("UPDATE projects SET name = ? WHERE id = ?", (checked_name(conn, name, but=project_id), project_id))


def project_repo(conn: sqlite3.Connection, repo_id: int) -> sqlite3.Row:
    """A repository that is in a project, with that project. Refused for any other: the ideas
    repository and the factory's own have no settings, and no setup script (`factory.images`)."""
    row = conn.execute(
        "SELECT r.id, r.host_ref, r.connection_id, r.project_id, a.ideas, a.name AS project, a.floor "
        "FROM repos r JOIN projects a ON a.id = r.project_id WHERE r.id = ? AND a.removed_at IS NULL",
        (repo_id,),
    ).fetchone()
    if row is None:
        raise Refused("no_such_repo", "There is no such repository.", 404)
    if row["ideas"] != PROJECT:
        message = f"{row['host_ref']} is not a project's repository: it is the ideas repository, or the factory's own."
        raise Refused("not_in_a_project", message, 409)
    return row


def repo_settings(conn: sqlite3.Connection, repo_id: int, changes: dict) -> int:
    """Whether tickets are also taken from a repository's issues. Returns its project."""
    repo = project_repo(conn, repo_id)
    if changes.get("issues") is not None:
        if changes["issues"] and not has_issues(conn, repo["connection_id"]):
            message = f"{repo['host_ref']} is on a code host with no issues to take tickets from."
            raise Refused("no_issues_there", message, 409)
        conn.execute("UPDATE repos SET issues = ? WHERE id = ?", (int(bool(changes["issues"])), repo_id))
    if changes.get("owner_issues") is not None:
        if not has_issues(conn, repo["connection_id"]):
            raise Refused("no_issues_there", "This connection does not support issues.", 409)
        conn.execute(
            "UPDATE repos SET owner_issues = ?, refresh_issues = 1 WHERE id = ?",
            (int(changes["owner_issues"]), repo_id),
        )
    return repo["project_id"]


def move_repo(conn: sqlite3.Connection, repo_id: int, project_id: int) -> dict:
    """Move a repository into another project, with everything that is the repository's: the
    tickets that work in it, their sessions and changes, and what ran after their merges.

    From then on the project it joins decides. Its own safety-floor patterns apply, and the
    patterns of the project it leaves are added to them, so nothing becomes less guarded. Only the
    machines open to the project it joins are open to its tickets: none is opened by a move, and
    the answer names the ones its tickets can no longer use. Whether its issues are taken is the
    repository's own, and stays as it was.

    Refused while a session is working on one of its tickets: that session was told of the
    project it is leaving. A project left with no repository is removed."""
    repo = project_repo(conn, repo_id)
    joins = conn.execute("SELECT id, name, floor FROM active_projects WHERE id = ?", (project_id,))
    joins = joins.fetchone()
    if joins is None:
        raise Refused("no_such_project", "There is no such project to move it into.", 404)
    if joins["id"] == repo["project_id"]:
        raise Refused("same_project", f"{repo['host_ref']} is already in {joins['name']}.", 409)
    working = conn.execute(
        "SELECT DISTINCT t.key FROM sessions s JOIN tickets t ON t.id = s.ticket_id "
        "WHERE t.repo_id = ? AND s.state = 'working' ORDER BY t.id",
        (repo_id,),
    ).fetchall()
    if working:
        keys = ", ".join(row["key"] for row in working)
        message = f"A session is working on {keys} in {repo['host_ref']}. Move the repository once it has stopped."
        raise Refused("session_working", message, 409)
    has = set(floor.own_patterns(joins["floor"]))
    added = [pattern for pattern in dict.fromkeys(floor.own_patterns(repo["floor"])) if pattern not in has]
    if added:
        lines = [joins["floor"].rstrip()] if joins["floor"].strip() else []
        patterns = "\n".join([*lines, f"# From {repo['project']}:", *added])
        if len(patterns) > MOST_FLOOR:
            message = (
                f"The safety-floor patterns of {repo['project']} and {joins['name']} together are longer than "
                f"{MOST_FLOOR} characters. Shorten one of the two lists, then move the repository."
            )
            raise Refused("floor_too_long", message, 409)
        conn.execute("UPDATE projects SET floor = ? WHERE id = ?", (patterns, joins["id"]))
    lost = conn.execute(
        "SELECT m.name FROM machines m JOIN machine_projects x ON x.machine_id = m.id WHERE x.project_id = ? "
        "AND NOT EXISTS (SELECT 1 FROM machine_projects y WHERE y.machine_id = m.id AND y.project_id = ?) "
        "ORDER BY m.name",
        (repo["project_id"], joins["id"]),
    ).fetchall()
    conn.execute("UPDATE repos SET project_id = ? WHERE id = ?", (joins["id"], repo_id))
    moved = conn.execute("UPDATE tickets SET project_id = ? WHERE repo_id = ?", (joins["id"], repo_id)).rowcount
    left = {"id": repo["project_id"], "name": repo["project"], "removed": False, "kept_because": ""}
    if conn.execute("SELECT 1 FROM repos WHERE project_id = ?", (left["id"],)).fetchone():
        left["kept_because"] = "It still has a repository."
    else:
        stay = conn.execute("SELECT count(*) FROM tickets WHERE project_id = ?", (left["id"],)).fetchone()[0]
        if stay:  # never so while every ticket names a repository of its project; said, not hidden, if it is
            left["kept_because"] = f"{stay} ticket{'' if stay == 1 else 's'} still belong to it."
        else:
            conn.execute("DELETE FROM machine_projects WHERE project_id = ?", (left["id"],))
            variables.clear(conn, left["id"])
            conn.execute("DELETE FROM projects WHERE id = ?", (left["id"],))
            left["removed"] = True
    return {
        "project_id": joins["id"],
        "left": left,
        "tickets_moved": moved,
        "floor_added": added,
        "machines_lost": [row["name"] for row in lost],
    }


def _is_project(conn: sqlite3.Connection, project_id: int | None) -> bool:
    return bool(conn.execute("SELECT 1 FROM active_projects WHERE id = ?", (project_id,)).fetchone())


def repo_for(
    conn: sqlite3.Connection, project_id: int | None, repo_id: int | None = None, named: str | None = None
) -> int:
    """The repository of a project that a new ticket works in: the one given, by id or by the name
    its code host calls it; or the project's only one, when nothing is given. A project with
    several must be told which, and the refusal lists them."""
    repos = conn.execute("SELECT id, host_ref FROM repos WHERE project_id = ? ORDER BY id", (project_id,)).fetchall()
    listed = ", ".join(row["host_ref"] for row in repos) or "none"
    if repo_id is not None:
        if repo_id not in {row["id"] for row in repos}:
            raise Refused("no_such_repo", f"This project's repositories are: {listed}. Got the id {repo_id}.")
        return repo_id
    if named and named.strip():
        wanted = named.strip().lower()
        fits = [row for row in repos if wanted in (row["host_ref"].lower(), row["host_ref"].rsplit("/", 1)[-1].lower())]
        if len(fits) != 1:
            raise Refused("no_such_repo", f"This project's repositories are: {listed}. Got {named.strip()!r}.")
        return fits[0]["id"]
    if len(repos) == 1:
        return repos[0]["id"]
    if not repos:
        raise Refused("no_repository", "This project has no repository to work in.", 409)
    message = f"This project has {len(repos)} repositories: {listed}. Say which one the ticket works in."
    raise Refused("which_repository", message)


def project_for_repo(conn: sqlite3.Connection, connection_id: int, host_ref: str, main_branch: str) -> tuple[int, int]:
    """The project a repository is in, and the repository. One that is in no project yet is added
    now, as a project named after it."""
    row = _repo_row(conn, connection_id, host_ref)
    if row and row["ideas"] == PROJECT and not row["removed_at"]:
        return row["project_id"], row["id"]
    [project_id] = add_repos(conn, connection_id, [{"name": host_ref, "main_branch": main_branch}])
    return project_id, _repo_row(conn, connection_id, host_ref)["id"]


# --- the ideas repository -----------------------------------------------------------------------
# An idea belongs to the ideas repository, not to a project, so it stays out of every project's
# backlog and never ships. The repository is kept as a row of `projects` flagged IDEAS, with a
# `repos` row of its own: an exploring session then gets a working copy and a push gate like any
# other session. There is one at a time. One that was replaced is kept (WAS_IDEAS) while ideas
# were explored in it, since their sessions and working copies are of that repository.
#
# It is also where ideas come from besides the Console (its issues, read by `factory.intake` as a
# project's repository's are, when `issues` is on), and where prototypes are saved (`factory.modules.ideas`).


def ideas_repo(conn: sqlite3.Connection) -> sqlite3.Row | None:
    """The ideas repository chosen now: its own row, its repository, and its connection."""
    return conn.execute(
        "SELECT a.id AS project_id, r.issues, r.id AS repo_id, r.connection_id, r.host_ref, c.label, c.kind "
        "FROM projects a JOIN repos r ON r.project_id = a.id JOIN connections c ON c.id = r.connection_id "
        "WHERE a.ideas = ? ORDER BY a.id DESC LIMIT 1",
        (IDEAS,),
    ).fetchone()


def former_ideas_repos(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    """Repositories that used to be the ideas repository, and can be chosen again."""
    return conn.execute(
        "SELECT r.connection_id, r.host_ref, c.label FROM projects a JOIN repos r ON r.project_id = a.id "
        "JOIN connections c ON c.id = r.connection_id WHERE a.ideas = ? ORDER BY a.id",
        (WAS_IDEAS,),
    ).fetchall()


def choose_ideas_repo(conn: sqlite3.Connection, connection_id: int, host_ref: str, main_branch: str | None) -> None:
    """Make this repository the ideas repository. New ideas go to it from now on.

    Ideas already explored in the one it replaces stay there, so choosing another is safe while an
    idea is being explored. `main_branch` is None when the code host was not asked about the
    repository: it can then only be one that is, or was, the ideas repository."""
    row = _repo_row(conn, connection_id, host_ref)
    if row and row["ideas"] == PROJECT:
        message = f"{host_ref} is in the project {row['name']}. The ideas repository is in no project."
        raise Refused("is_a_project", message, 409)
    if row and row["ideas"] == IDEAS:
        return
    if row is None and main_branch is None:
        raise Refused("no_such_repo", f"This connection cannot reach a repository called {host_ref}.", 404)
    for old in conn.execute("SELECT id FROM projects WHERE ideas = ?", (IDEAS,)).fetchall():
        local = conn.execute(
            "SELECT 1 FROM repos r JOIN connections c ON c.id = r.connection_id "
            "WHERE r.project_id = ? AND c.kind = 'local'",  # development mode's stand-in: always kept, to choose again
            (old["id"],),
        ).fetchone()
        if local or conn.execute("SELECT 1 FROM tickets WHERE project_id = ?", (old["id"],)).fetchone():
            # No more ideas are taken from its issues, and nothing more is written to them.
            conn.execute("UPDATE projects SET ideas = ? WHERE id = ?", (WAS_IDEAS, old["id"]))
            conn.execute("UPDATE repos SET issues = 0 WHERE project_id = ?", (old["id"],))
        else:  # nothing was ever explored in it: forget it, so it can still be added as a project
            conn.execute("DELETE FROM repos WHERE project_id = ?", (old["id"],))
            conn.execute("DELETE FROM projects WHERE id = ?", (old["id"],))
    issues = int(has_issues(conn, connection_id))  # on from the start where the code host has issues
    if row:
        conn.execute("UPDATE projects SET ideas = ? WHERE id = ?", (IDEAS, row["project_id"]))
        conn.execute("UPDATE repos SET issues = ? WHERE id = ?", (issues, row["id"]))
        return
    cur = conn.execute(
        "INSERT INTO projects (name, ideas, created_at) VALUES (?, ?, ?)", (IDEAS_NAME, IDEAS, now())
    )
    add_repo(conn, int(cur.lastrowid), connection_id, host_ref, main_branch, bool(issues))


def ideas_settings(conn: sqlite3.Connection, changes: dict) -> None:
    """Whether ideas are also taken from the ideas repository's issues."""
    chosen = ideas_repo(conn)
    if chosen is None:
        message = "There is no ideas repository yet. Choose one under Settings → Modules → Ideas and prototypes."
        raise Refused("no_ideas_repository", message, 409)
    if changes.get("issues") is None:
        return
    if changes["issues"] and not has_issues(conn, chosen["connection_id"]):
        message = f"{chosen['label']} has no issues to take ideas from. Write ideas in the Console."
        raise Refused("no_issues_there", message, 409)
    conn.execute("UPDATE repos SET issues = ? WHERE id = ?", (int(bool(changes["issues"])), chosen["repo_id"]))


# --- tickets ------------------------------------------------------------------------------------


def _check_choice(conn, pick, difficulty, routing_agent) -> None:
    if pick and (difficulty is not None or routing_agent is not None):
        raise Refused("bad_routing", "Choose either an exact pick or a difficulty.")
    if difficulty is not None or routing_agent is not None:
        picks.check_request(difficulty, routing_agent, settings.read(conn))


def add_ticket(
    conn: sqlite3.Connection,
    project_id: int | None,
    title: str,
    wanted: str,
    done_when: str,
    owner: str,
    start: bool,
    approval: bool = False,
    *,
    source: str = "console",
    key: str | None = None,
    url: str = "",
    pick: dict | None = None,
    difficulty: str | None = None,
    routing_agent: str | None = None,
    priority: bool = False,
    kind: str = "ship",
    parent_id: int | None = None,
    follow_up_from: int | None = None,
    prototype_first: bool = False,
    issue: int | None = None,
    repo_id: int | None = None,
    repo: str | None = None,
    filed_by: str | None = None,
    pictures: Sequence[int] = (),
) -> int:
    """A new ticket. `pick` is one `picks.checked` has passed, or None to route by difficulty.
    `prototype_first` asks its session for a prototype, and the owner's answer, before any code.
    `issue` is the number of the issue it was read from. A ticket written here, whose repository's
    issues are taken, has an issue made for it (`to_issue`) and keeps its own key.

    `pictures` are the owner's pasted pictures (`owner_pictures`), tied to the ticket's text.

    `filed_by` says who wrote it when that is not `owner`: a session that filed it as a draft. It is
    what the ticket's first move, and so the run report and the record, name as who made it.

    The ticket names the one repository of its project that it works in: `repo_id`, or `repo` as
    its code host calls it, or the project's only repository when neither is given (`repo_for`).

    An idea may belong to a project: it then works in one repository of it, as a ticket does, and
    needs no ideas repository. An idea given no project goes to the ideas repository chosen now.
    (An idea read from an ideas repository's issues names that repository's own row.)"""
    title = _text(title, "A ticket's title", 200)
    wanted = _text(wanted, "What is wanted", 20_000)
    done_when = _text(done_when, "What done looks like", 20_000, least=0)
    context = None
    if follow_up_from is not None:
        original = _ticket(conn, follow_up_from)
        if kind != "ship" or original["kind"] in NO_FOLLOW_UP or original["state"] != "done":
            raise Refused("not_done", "Only a finished ticket or plan can give context to a new ticket.", 409)
        if project_id != original["project_id"] or repo_id not in (None, original["repo_id"]):
            raise Refused("wrong_repository", "Keep this follow-up in the original project and repository.", 409)
        repo_id, parent_id = original["repo_id"], follow_up_from
        context = _follow_up_context(conn, original)
    if kind == "idea" and project_id is not None and _is_project(conn, project_id):
        repo_id = repo_for(conn, project_id, repo_id, repo)
    elif kind == "idea":
        held = conn.execute("SELECT 1 FROM projects WHERE id = ? AND ideas != ?", (project_id, PROJECT)).fetchone()
        if project_id is not None and not held:
            raise Refused("no_such_project", "There is no such project. Pick one from the list of projects.", 404)
        chosen = None if held else ideas_repo(conn)
        if not held and chosen is None:
            message = (
                "There is no ideas repository yet. Choose one under Settings → Modules → Ideas and prototypes, "
                "then record the idea."
            )
            raise Refused("no_ideas_repository", message, 409)
        project_id = project_id if held else chosen["project_id"]
        repo_id = repo_for(conn, project_id, repo_id) if held else chosen["repo_id"]
    elif kind == "review":  # it belongs to the row `factory.modules.reviews` keeps, and to no project
        if not conn.execute("SELECT 1 FROM projects WHERE id = ? AND ideas = ?", (project_id, REVIEWS)).fetchone():
            message = "A run review is made by the factory itself, not written as a ticket."
            raise Refused("no_such_project", message, 404)
        repo_id = repo_for(conn, project_id)
    elif not _is_project(conn, project_id):
        raise Refused("no_such_project", "There is no such project. Pick one from the list of projects.", 404)
    else:
        repo_id = repo_for(conn, project_id, repo_id, repo)
    if start and source == "console" and kind in ON_ISSUES and not (kind == "idea" and _is_project(conn, project_id)):
        require_worker(assignment({"repo_id": repo_id, "kind": kind, "issue_seen": None}, issue_workers(conn)))
    state = "ready" if start else "draft"
    _check_choice(conn, pick, difficulty, routing_agent)
    pick = pick or {"agent": None, "model": None, "level": None}
    cur = conn.execute(
        "INSERT INTO tickets (project_id, repo_id, kind, parent_id, source, key, url, title, wanted, done_when, state, "
        "approval, agent, model, level, priority, created_by, created_at, updated_at, prototype_first, issue, "
        "difficulty, routing_agent) "
        "VALUES (?, ?, ?, ?, ?, '', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            project_id,
            repo_id,
            kind,
            parent_id,
            source,
            url,
            title,
            wanted,
            done_when,
            state,
            int(approval),
            pick["agent"],
            pick["model"],
            pick["level"],
            int(priority),
            owner,
            now(),
            now(),
            int(prototype_first),
            issue,
            difficulty,
            routing_agent,
        ),
    )
    ticket_id = int(cur.lastrowid)
    own = f"{'R' if kind == 'review' else 'T'}-{ticket_id}"
    conn.execute("UPDATE tickets SET key = ? WHERE id = ?", (key or own, ticket_id))
    if context is not None:
        conn.execute("UPDATE tickets SET follow_up_context = ? WHERE id = ?", (json.dumps(context), ticket_id))
        hint(conn, "ticket", parent_id)
    _phase(conn, ticket_id, state, filed_by or owner)
    owner_pictures.tie(conn, pictures, ticket_id)
    to_issue(conn, ticket_id, "issue_create")
    return ticket_id


def _phase(
    conn: sqlite3.Connection, ticket_id: int, state: str, by: str, at: str | None = None, why: str = ""
) -> None:
    hint(conn, "ticket", ticket_id)
    conn.execute(
        "INSERT INTO ticket_phases (ticket_id, at, state, by, why) VALUES (?, ?, ?, ?, ?)",
        (ticket_id, at or now(), state, by, why),
    )


def set_state(conn: sqlite3.Connection, ticket_id: int, state: str, by: str = "Factory", why: str = "") -> None:
    """Move a ticket to a state and record the move, together. `why` is kept with the move where the
    factory knows more than who made it, for the run report."""
    current = conn.execute(
        "SELECT t.state, p.removed_at FROM tickets t JOIN projects p ON p.id = t.project_id WHERE t.id = ?",
        (ticket_id,),
    ).fetchone()
    if current and current["removed_at"] and state not in FINISHED:
        raise Refused("project_removed", "Add this repository again under Projects before resuming work.", 409)
    hint(conn, "ticket", ticket_id)  # the page showing this ticket is told it is this one
    at = now()
    conn.execute("UPDATE tickets SET state = ?, updated_at = ? WHERE id = ?", (state, at, ticket_id))
    if current and current["state"] != state:
        _phase(conn, ticket_id, state, by, at, why)
        if current["state"] == "ready":
            queue_waits.left(conn, ticket_id, at)
        outbound.enqueue(conn, "ticket_state", at, ticket_id)
        _moved(conn, ticket_id, current["state"], state, by)
        if state in ("done", "closed"):
            # Store the end of all builds even in a distribution without the job runner.
            builds.ticket_over(conn, ticket_id, state)


def reading_source(conn: sqlite3.Connection) -> None:
    """Say that everything this transaction does is being read from a ticket's source. What an
    owner did there is on the issue already, so none of it is written back to it."""
    conn.reading_source = True  # the store's own connection takes a mark like this, as it takes hints


def _moved(conn: sqlite3.Connection, ticket_id: int, was: str, state: str, by: str) -> None:
    """A ticket moved: what its issue is told. None of it holds the move up, which is already saved.

    The state is shown as a label, whoever moved it. What an owner did in the Console is the owner's
    intent, so it is written where that lives: `ready` is put on when they queue the ticket and
    taken off when they shelve it, the issue is closed when they close the ticket, and opened again
    when they take a finished ticket up again."""
    owner_action = not getattr(conn, "reading_source", False) and by not in (FACTORY, AGENT)
    if owner_action and state in ("ready", "needs_owner", "shelved"):
        to_issue(conn, ticket_id, "issue_settings", ["ready"])
    to_issue(conn, ticket_id, "issue_state")
    if not owner_action:
        return
    if was in FINISHED and state not in FINISHED:
        to_issue(conn, ticket_id, "issue_reopen")
    if state == "closed":
        to_issue(conn, ticket_id, "issue_close")


def revision_label(rev: int, preview_id: int) -> str:
    return f"Prototype revision {rev} (ID {preview_id})"


def preview_revision(conn: sqlite3.Connection, ticket_id: int, preview_id: int) -> int:
    """Resolve only a revision on this ticket. IDs from round JSON are untyped."""
    if type(preview_id) is int and 0 < preview_id < 2**63:
        row = conn.execute(
            "SELECT rev FROM previews WHERE id = ? AND ticket_id = ?", (preview_id, ticket_id)
        ).fetchone()
        if row:
            return row["rev"]
    raise Refused("bad_preview", "Choose a prototype revision published on this ticket.")


def comment(
    conn: sqlite3.Connection, ticket_id: int, who: str, author: str, body: str, *, preview_id: int | None = None
) -> int:
    if preview_id is not None:
        preview_revision(conn, ticket_id, preview_id)
    hint(conn, "ticket", ticket_id)
    cur = conn.execute(
        "INSERT INTO ticket_comments (ticket_id, who, author, body, created_at, preview_id) VALUES (?, ?, ?, ?, ?, ?)",
        (ticket_id, who, author, body, now(), preview_id),
    )
    conn.execute("UPDATE tickets SET updated_at = ? WHERE id = ?", (now(), ticket_id))
    return int(cur.lastrowid)


def _ticket(conn: sqlite3.Connection, ticket_id: int) -> sqlite3.Row:
    row = conn.execute(
        "SELECT t.*, a.name AS project, a.ideas AS project_ideas, r.host_ref AS repo FROM tickets t "
        "JOIN projects a ON a.id = t.project_id "
        "LEFT JOIN repos r ON r.id = t.repo_id WHERE t.id = ?",
        (ticket_id,),
    ).fetchone()
    if row is None:
        raise Refused("no_such_ticket", "There is no such ticket.", 404)
    return row


class Workers(dict):
    """The connected person's login for each repository whose issues are taken. `ideas` are those of
    them whose ideas are issues too: the ideas repository's, never a project's (`project_idea`)."""

    def __init__(self, logins: dict[int, str], ideas: set[int]) -> None:
        super().__init__(logins)
        self.ideas = ideas


def issue_workers(conn: sqlite3.Connection) -> Workers:
    """Resolve the connected person's login once for each issue repository."""
    rows = conn.execute(
        "SELECT r.id, c.kind, c.settings, p.ideas FROM repos r JOIN connections c ON r.connection_id = c.id "
        "JOIN projects p ON p.id = r.project_id WHERE r.issues = 1"
    ).fetchall()
    sources = [r for r in rows if r["kind"] in providers.CONNECTIONS and r["kind"] in providers.TICKET_SOURCES]
    return Workers(
        {r["id"]: providers.CONNECTIONS[r["kind"]].view(json.loads(r["settings"])).get("worker", "") for r in sources},
        {r["id"] for r in sources if r["ideas"] != PROJECT},
    )


def assignment(ticket: Mapping, workers: dict[int, str]) -> dict:
    if ticket["kind"] not in ON_ISSUES or ticket["repo_id"] not in workers:
        return {}
    if ticket["kind"] == "idea" and ticket["repo_id"] not in getattr(workers, "ideas", workers):
        return {}  # an idea of a project is never an issue
    worker = workers[ticket["repo_id"]]
    seen = json.loads(ticket["issue_seen"] or "{}")
    names = seen.get("assignees", [])
    return {
        "worker": worker,
        "assignees": names,
        "mine": bool(worker) and len(names) == 1 and names[0].casefold() == worker.casefold(),
        "issue_ready": "ready" in seen.get("labels", []),
    }


def require_worker(info: dict) -> None:
    if not info:
        return
    if not info["worker"]:
        raise Refused("no_worker", "Choose your login in the ticket source’s settings under Settings → Modules.", 409)
    if info["assignees"] and not info["mine"]:
        raise Refused("another_worker", "This issue must be assigned only to you before you can start it.", 409)


def start(conn: sqlite3.Connection, ticket_id: int, by: str = "Factory") -> None:
    """Put a ticket in the queue: a draft, or one whose last session stopped."""
    ticket = _ticket(conn, ticket_id)
    live = conn.execute(
        f"SELECT state FROM sessions WHERE ticket_id = ? AND state IN ({','.join('?' * len(LIVE))})",
        (ticket_id, *LIVE),
    ).fetchone()
    if live and live["state"] == "needs_owner":
        raise Refused("waiting_for_answer", "The agent is waiting for your answer. Answer its question instead.", 409)
    if live or ticket["state"] in ("ready", "working", "checks", "approval"):
        raise Refused("already_started", "This ticket is already started.", 409)
    if ticket["state"] == "done":
        raise Refused("already_done", "This ticket is done. Write a new ticket for more work.", 409)
    if not getattr(conn, "reading_source", False):
        require_worker(assignment(ticket, issue_workers(conn)))
        if ticket["issue"] and not json.loads(ticket["issue_seen"] or "{}").get("trusted_author"):
            if conn.execute(
                "SELECT 1 FROM repos WHERE id = ? AND owner_issues AND issues", (ticket["repo_id"],)
            ).fetchone():
                raise Refused("issue_author", "Only issues verified as written by an owner or Foreman can start.", 409)
    check_starts.start_pressed(conn, ticket_id)  # on a ticket whose checks could not run: they can again
    set_state(conn, ticket_id, "ready", by)


def unqueue(conn: sqlite3.Connection, ticket_id: int, by: str = "Factory") -> None:
    """Take a ticket that is up next back out of the queue: it is a draft again. Only before a
    session has started on it."""
    if _ticket(conn, ticket_id)["state"] != "ready":
        raise Refused("not_queued", "Only a ticket that is up next can be taken out of the queue.", 409)
    set_state(conn, ticket_id, "draft", by)


# The kinds of ticket that are done without a change that merged: an idea the owner had built, and
# a run review that reported. There is nothing of theirs to make a new change on top of.
NO_FOLLOW_UP = ("idea", "review")


def _follow_up_context(conn: sqlite3.Connection, original: sqlite3.Row) -> dict:
    """Copy only the immediate source's text. Its last agent comment is the final report."""
    context = {k: original[k] for k in ("key", "title", "wanted", "done_when")}
    context["comments"] = [
        dict(row)
        for row in conn.execute(
            "SELECT who, body FROM ticket_comments WHERE ticket_id = ? ORDER BY id", (original["id"],)
        )
    ]
    return context


def follow_up(conn: sqlite3.Connection, ticket_id: int, by: str, body: str) -> None:
    """Reopen a ticket whose change merged, with what the owner now wants changed.

    The ticket already holds the intent and its merged change, so the comment only says what to
    change. A new session works on a new branch from the main branch, and the ticket closes again
    when that change merges.

    For a ticket that has an issue, the issue is opened again (`_moved`), and the owner's words are
    posted on it like anything else they say in the Console (`factory.intake.show`)."""
    body = _text(body, "What to change", 20_000)
    ticket = _ticket(conn, ticket_id)
    if ticket["state"] != "done":
        raise Refused("not_done", "Only a ticket that is done can be followed up. Comment on it instead.", 409)
    if ticket["kind"] in NO_FOLLOW_UP:
        message = "Only a ticket whose change merged can be followed up. For more work, write a new ticket."
        raise Refused("no_change_to_follow", message, 409)
    if not getattr(conn, "reading_source", False):
        require_worker(assignment(ticket, issue_workers(conn)))
    follow_up_id = comment(conn, ticket_id, "owner", by, body)
    conn.execute("UPDATE tickets SET round = round + 1, follow_up_comment = ? WHERE id = ?", (follow_up_id, ticket_id))
    set_state(conn, ticket_id, "ready", by)


def was_done(conn: sqlite3.Connection, ticket_id: int) -> bool:
    """Whether the ticket was done before: what is worked on now is a follow-up."""
    return conn.execute(
        "SELECT 1 FROM ticket_phases WHERE ticket_id = ? AND state = 'done' LIMIT 1", (ticket_id,)
    ).fetchone() is not None


def close_ticket(conn: sqlite3.Connection, ticket_id: int, by: str, why: str = "") -> list[int]:
    """Close a ticket the owner no longer wants worked on. Returns the sessions that must be stopped.
    `why` says what happened where it was closed, when that was not the Console (`set_state`)."""
    ticket = _ticket(conn, ticket_id)
    if ticket["state"] in ("done", "closed"):
        raise Refused("already_closed", "This ticket is already finished.", 409)
    live = stop_sessions(conn, ticket_id, "The owner closed the ticket.")
    set_state(conn, ticket_id, "closed", by, why)
    return live


def stop_sessions(conn: sqlite3.Connection, ticket_id: int, reason: str) -> list[int]:
    """Retire session credentials before cancelling the corresponding tasks."""
    live = [
        r["id"]
        for r in conn.execute(
            f"SELECT id FROM sessions WHERE ticket_id = ? AND state IN ({','.join('?' * len(LIVE))})",
            (ticket_id, *LIVE),
        )
    ]
    conn.execute(
        f"UPDATE sessions SET state = 'failed', key_hash = NULL, ended_at = ?, end_reason = ? "
        f"WHERE ticket_id = ? AND state IN ({','.join('?' * len(LIVE))})",
        (now(), reason, ticket_id, *LIVE),
    )
    conn.executemany(
        "UPDATE turns SET ended_at = ?, end_reason = ? WHERE session_id = ? AND ended_at IS NULL",
        [(now(), reason, session_id) for session_id in live],
    )
    return live


def edit_ticket(
    conn: sqlite3.Connection, ticket_id: int, title: str, wanted: str, done_when: str, write: bool = True
) -> None:
    """Change a ticket's words. Only before an agent has started on it.

    The words of a ticket that has an issue live on the issue, so an edit made here is written
    there. `write` is False when it is the issue's own edit that is being taken in."""
    ticket = _ticket(conn, ticket_id)
    if ticket["state"] not in ("draft", "ready"):
        raise Refused("already_started", "An agent has started on this ticket. Comment on it instead.", 409)
    conn.execute(
        "UPDATE tickets SET title = ?, wanted = ?, done_when = ?, updated_at = ? WHERE id = ?",
        (
            _text(title, "A ticket's title", 200),
            _text(wanted, "What is wanted", 20_000),
            _text(done_when, "What done looks like", 20_000, least=0),
            now(),
            ticket_id,
        ),
    )
    criteria.retire_changed_sources(conn, ticket_id)
    if write:
        to_issue(conn, ticket_id, "issue_text")


ADJUSTMENT_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9 ._-]{0,59}")
MOST_ADJUSTMENTS = 4096  # bytes, as JSON
ADJUSTMENTS_SHAPE = (
    "`adjustments` is an object of plain names and values, at most 4 KB: each name 1 to 60 letters, digits, "
    "spaces, dots, dashes or underscores, each value text on one line, a number, or true or false. "
    'For example: {"accent colour": "#0a7", "columns": 3}.'
)


def checked_adjustments(value: object) -> dict | None:
    """The settings an owner changed while trying a prototype, as they are kept; None when there are none."""
    if value is None or value == {}:
        return None
    if not isinstance(value, dict):
        raise Refused("bad_adjustments", f"{ADJUSTMENTS_SHAPE} Got {type(value).__name__}.")
    for name, setting in value.items():
        plain = isinstance(setting, bool | int | float) or (isinstance(setting, str) and "\n" not in setting)
        if not isinstance(name, str) or not ADJUSTMENT_NAME.fullmatch(name) or not plain:
            raise Refused("bad_adjustments", f"{ADJUSTMENTS_SHAPE} Got {name!r}: {setting!r}.")
    size = len(json.dumps(value).encode())
    if size > MOST_ADJUSTMENTS:
        raise Refused("bad_adjustments", f"{ADJUSTMENTS_SHAPE} Got {size} bytes.")
    return value


def adjustments_in_words(adjustments: dict) -> str:
    """Adjustments as the agent reads them, in the owner's voice: they are part of the owner's reply."""

    def said(setting: object) -> str:
        return ("yes" if setting else "no") if isinstance(setting, bool) else str(setting)

    lines = [f"- {name}: {said(setting)}" for name, setting in adjustments.items()]
    return "Settings I changed while trying the prototype:\n" + "\n".join(lines)


def pull_first(change: Mapping | None) -> str:
    """What a woken session is told when the factory itself merged the main branch into its branch
    while its change waited (`factory.delivery`): its working copy lacks that commit."""
    if not change or not change["main_updates"]:
        return ""
    return (
        "\n\nThe factory merged the main branch into your branch while it waited, so your branch has a commit "
        f"your working copy may not: run `git pull --no-rebase origin {change['branch']}` before you push."
    )


def _pictures_note(count: int) -> str:
    return (
        f"\n\n(The owner attached {count} picture{'s' if count != 1 else ''}. "
        "`factory ticket show` lists them, and `factory ticket picture <number> --to <file>` saves one to look at.)"
    )


def owner_said(
    conn: sqlite3.Connection, ticket_id: int, owner: str, body: str, adjustments: object = None,
    preview_id: int | None = None, *, answering: bool = True, pictures: Sequence[int] = (),
) -> bool:
    """Record the owner's words on a ticket. If an agent was waiting for them, its session is queued
    to carry on with them, and True is returned.

    `adjustments` are settings the owner changed while trying a prototype. They are kept with the
    comment, and written out in words at the end of it, so that they reach the agent, the ticket's
    thread and the ticket's source the same way the owner's own words do."""
    adjustments = checked_adjustments(adjustments)
    if adjustments:
        body = f"{body.strip()}\n\n{adjustments_in_words(adjustments)}".strip()
    body = _text(body, "A comment", 20_000)
    _ticket(conn, ticket_id)
    waiting = conn.execute(
        "SELECT id, state, question_preview_id FROM sessions "
        "WHERE ticket_id = ? AND state IN ('needs_owner', 'parked') "
        "ORDER BY id DESC LIMIT 1",
        (ticket_id,),
    ).fetchone()
    if preview_id is not None:
        modules.require(conn, "ideas")
    elif answering and waiting and waiting["state"] == "needs_owner":
        preview_id = waiting["question_preview_id"]
    comment_id = comment(conn, ticket_id, "owner", owner, body, preview_id=preview_id)
    owner_pictures.tie(conn, pictures, ticket_id, comment_id)
    if pictures:
        body += _pictures_note(len(pictures))
    if adjustments:
        conn.execute("UPDATE ticket_comments SET adjustments = ? WHERE id = ?", (json.dumps(adjustments), comment_id))
    if not waiting:
        return False
    if preview_id is not None:
        rev = preview_revision(conn, ticket_id, preview_id)
        body = f"{revision_label(rev, preview_id)}\n\n{body}"
    if waiting["state"] == "parked":  # the change is open: the owner wants it changed before it merges
        message = (
            f"The owner commented on the ticket while your change was waiting:\n\n{body}\n\n"
            "Do what it asks, push, and report done again with `factory report --done`."
        )
        change = conn.execute(
            "SELECT branch, main_updates FROM changes WHERE ticket_id = ? ORDER BY id DESC LIMIT 1", (ticket_id,)
        ).fetchone()
        message += pull_first(change)
    else:
        message = (
            f"The owner answered on the ticket:\n\n{body}\n\n"
            "Run `factory ticket show` if you need the whole thread again, then carry on."
        )
    conn.execute(
        "UPDATE sessions SET state = 'queued', question = NULL, question_preview_id = NULL, reported_done = 0, "
        "pending_message = ?, pending_reply = ? WHERE id = ?",
        (message, body, waiting["id"]),
    )
    set_state(conn, ticket_id, "working", owner)
    return True


# An idea is never one of a project's tickets, whichever row of `projects` holds it: it is shown with
# no project and no repository, so that nothing counts or lists it among a project's work. So is a run
# review. An idea that belongs to a project says which, and which of its repositories it is explored
# in, apart: as `in_project` (IN_PROJECT_OF, `in_project`).
NO_PROJECT = ("idea", "review")
IN_PROJECT_OF = (
    "CASE WHEN t.kind = 'idea' AND a.ideas = 0 THEN a.name END AS idea_project, "
    "CASE WHEN t.kind = 'idea' AND a.ideas = 0 THEN t.project_id END AS idea_project_id, "
    "CASE WHEN t.kind = 'idea' AND a.ideas = 0 THEN t.repo_id END AS idea_repo_id, "
    "CASE WHEN t.kind = 'idea' AND a.ideas = 0 THEN (SELECT r.host_ref FROM repos r WHERE r.id = t.repo_id) "
    "END AS idea_repo"
)
IN_PROJECT_NAMES = ("idea_project", "idea_project_id", "idea_repo_id", "idea_repo")


def in_project(row: Mapping) -> dict | None:
    """The project an idea belongs to and the repository it is explored in, from a row read with
    IN_PROJECT_OF; None for an idea of the ideas repository, and for any other ticket."""
    if row["idea_project_id"] is None:
        return None
    return {
        "project_id": row["idea_project_id"],
        "project": row["idea_project"],
        "repo_id": row["idea_repo_id"],
        "repo": row["idea_repo"],
    }
PROJECT_OF = "CASE WHEN t.kind IN ('idea', 'review') THEN NULL ELSE a.name END AS project"
PROJECT_ID_OF = "CASE WHEN t.kind IN ('idea', 'review') THEN NULL ELSE t.project_id END AS project_id"
# The repository a ticket works in: its id, and what its code host calls it.
REPO_OF = (
    "CASE WHEN t.kind IN ('idea', 'review') THEN NULL ELSE t.repo_id END AS repo_id, "
    "CASE WHEN t.kind IN ('idea', 'review') THEN NULL ELSE "
    "(SELECT r.host_ref FROM repos r WHERE r.id = t.repo_id) END AS repo"
)
# How what ran after the merge of a ticket's newest merged change stands (`factory.after_merge`);
# NULL when nothing of the ticket has merged, or its merge was not watched.
AFTER_MERGE_OF = (
    "(SELECT m.state FROM after_merges m JOIN changes c ON c.id = m.change_id WHERE c.ticket_id = t.id "
    "ORDER BY m.id DESC LIMIT 1) AS after_merge_state"
)


# Whether the ticket's issue is being made right now: it was written in the Console, and the
# write that makes its issue has not been sent yet.
ISSUE_PENDING = (
    "EXISTS (SELECT 1 FROM outbox o WHERE o.idem_key = 'issue_create:' || t.id AND o.state = 'pending') "
    "AS issue_pending"
)


def tickets(conn: sqlite3.Connection, kind: str | None = None) -> list[dict]:
    """Every ticket, newest change first. `phase_since` is when it entered the state it is in, and
    `waiting_on` the keys of the tickets it depends on that are not done yet; for one in Up next,
    `queue_wait` says what holds it now (`queue_waits.now_holding`). `issue` is the number
    of its issue and `url` where that is, once it has one; `issue_pending` says one is being made."""
    hidden = modules.hidden_kinds(conn)
    workers = issue_workers(conn)
    # A follow-up has a new change, but the previous merge can still be watched.
    # Find both ids in one pass. Only an open watcher ties the stored checks to this commit.
    rows = conn.execute(
        "WITH latest AS (SELECT c.ticket_id, max(c.id) AS change_id, max(m.id) AS merge_id "
        "FROM changes c LEFT JOIN after_merges m ON m.change_id = c.id GROUP BY c.ticket_id) "
        "SELECT t.issue_seen, t.id, t.key, t.title, t.state, t.updated_at, "
        "t.priority, t.approval, t.source, t.kind, "
        f"t.prototype_first, t.prepare, t.parent_id, t.issue, t.url, {ISSUE_PENDING}, {PROJECT_OF}, {PROJECT_ID_OF}, "
        f"{REPO_OF}, {IN_PROJECT_OF}, m.state AS after_merge_state, "
        "CASE WHEN c.head_commit != '' AND EXISTS (SELECT 1 FROM builds w "
        " WHERE w.ticket_id = t.id AND w.kind = 'checks' AND w.change_id = c.id "
        " AND w.head_commit = c.head_commit AND w.ended_at IS NULL) THEN c.checks END AS observed_checks, "
        "(SELECT b.state FROM image_builds b WHERE b.kind = 'trial' AND b.change_id = c.id "
        " AND c.head_commit != '' AND b.head_commit = c.head_commit ORDER BY b.id DESC LIMIT 1) AS observed_trial, "
        "(SELECT p.at FROM ticket_phases p WHERE p.ticket_id = t.id ORDER BY p.id DESC LIMIT 1) AS phase_since, "
        "(SELECT group_concat(p.key, ' ') FROM ticket_deps d JOIN tickets p ON p.id = d.depends_on "
        " WHERE d.ticket_id = t.id AND p.state != 'done') AS waiting_on "
        "FROM tickets t JOIN projects a ON a.id = t.project_id "
        "LEFT JOIN latest l ON l.ticket_id = t.id "
        "LEFT JOIN changes c ON c.id = l.change_id AND t.state = 'checks' AND c.merged_at IS NULL "
        "LEFT JOIN after_merges m ON m.id = l.merge_id "
        "WHERE (? IS NULL OR t.kind = ?) "
        "ORDER BY t.updated_at DESC, t.id DESC",
        (kind, kind),
    )
    rows = [r for r in rows if r["kind"] not in hidden]
    holding = queue_waits.now_holding(conn, [r["id"] for r in rows if r["state"] == "ready"])
    return [
        {k: r[k] for k in r.keys() if k not in ("issue_seen", "observed_checks", "observed_trial", *IN_PROJECT_NAMES)}
        | assignment(r, workers)
        | {
            "in_project": in_project(r),
            "priority": bool(r["priority"]),
            "approval": bool(r["approval"]),
            "prototype_first": bool(r["prototype_first"]),
            "prepare": bool(r["prepare"]),
            "issue_pending": bool(r["issue_pending"]),
            "check_activity": (
                check_activity(r["observed_checks"], r["observed_trial"]) if r["state"] == "checks" else None
            ),
            "phase_since": r["phase_since"] or r["updated_at"],
            "waiting_on": (r["waiting_on"] or "").split(),
            "queue_wait": holding.get(r["id"]),  # in Up next: why it has not started, and since when
        }
        for r in rows
    ]


def set_ticket_choice(conn, ticket_id, pick, difficulty, routing_agent, *, verified=True) -> None:
    """Replace all fields together after the caller has validated any exact pick."""
    _check_choice(conn, pick, difficulty, routing_agent)
    # Exact-only issue labels can be accepted without knowing who set them. Keep
    # provenance only for the assessment it could supersede, never across rounds.
    if pick:
        conn.execute(
            "UPDATE tickets SET classification = json_set(classification, '$._verified_exact', ?) "
            "WHERE id = ? AND json_extract(classification, '$.status') = 'classified'",
            (int(verified), ticket_id),
        )
    pick = pick or {"agent": None, "model": None, "level": None}
    conn.execute(
        "UPDATE tickets SET agent = ?, model = ?, level = ?, difficulty = ?, routing_agent = ? WHERE id = ?",
        (pick["agent"], pick["model"], pick["level"], difficulty, routing_agent, ticket_id),
    )


def ticket_settings(conn: sqlite3.Connection, ticket_id: int, changes: dict, adapters: Mapping) -> None:
    """The owner's choices on one ticket: approve it themselves, jump the queue, ask for a
    prototype first, and its pick.

    Sending any routing field replaces the ticket's whole choice for its next turn.
    Issue sync handles all explicit routing labels as one change named `pick`."""
    _ticket(conn, ticket_id)
    changed = []
    for name in ("approval", "priority", "prototype_first"):
        if changes.get(name) is not None:
            conn.execute(f"UPDATE tickets SET {name} = ? WHERE id = ?", (int(bool(changes[name])), ticket_id))
            changed.append(name.removesuffix("_first"))
    if changes.keys() & {"pick", "difficulty", "routing_agent"}:
        changed.append("pick")
        pick = picks.checked(changes.get("pick"), adapters)
        difficulty, agent = changes.get("difficulty"), changes.get("routing_agent")
        set_ticket_choice(conn, ticket_id, pick, difficulty, agent)
    if changed:
        to_issue(conn, ticket_id, "issue_settings", changed)


# --- choices left for the owner -----------------------------------------------------------------


def add_choice(conn: sqlite3.Connection, ticket_id: int, question: str, options: list[str]) -> int:
    question = _text(question, "A choice's question", 2000)
    options = [o.strip() for o in options if o.strip()]
    if not 1 <= len(options) <= 6:
        raise Refused(
            "bad_options",
            f"A choice needs 1 to 6 options, each given with --option. Got {len(options)}. "
            'For example: factory ask --not-blocking "Add a dark theme too?" --option "Yes" --option "No"',
        )
    cur = conn.execute(
        "INSERT INTO choices (ticket_id, question, options, created_at) VALUES (?, ?, ?, ?)",
        (ticket_id, question, json.dumps(options), now()),
    )
    return int(cur.lastrowid)


LEAVE_IT = "leave it"  # the option that asks for nothing, as `prompts/asking.md` tells an agent to word it


def settle_choice(conn: sqlite3.Connection, choice_id: int, answer: str | None, owner: str) -> int:
    """The owner picks an option, or dismisses the choice. Returns the ticket's id.

    Picking is the owner speaking: it goes on the ticket as their comment. On a ticket whose change
    merged it reopens the ticket as a follow-up; otherwise it reaches the agent like any other comment.
    "Leave it" asks for nothing, so it is kept as their comment and starts no agent."""
    choice = conn.execute("SELECT * FROM choices WHERE id = ?", (choice_id,)).fetchone()
    if choice is None:
        raise Refused("no_such_choice", "There is no such choice.", 404)
    if choice["state"] != "open":
        raise Refused("already_settled", "This choice was already settled.", 409)
    ticket_id = choice["ticket_id"]
    if answer is None:
        conn.execute("UPDATE choices SET state = 'dismissed', settled_at = ? WHERE id = ?", (now(), choice_id))
        return ticket_id
    options = json.loads(choice["options"])
    if answer not in options:
        raise Refused("bad_answer", f"Pick one of: {', '.join(options)}. Got {answer!r}.")
    conn.execute(
        "UPDATE choices SET state = 'answered', answer = ?, settled_at = ? WHERE id = ?", (answer, now(), choice_id)
    )
    words = f"On your question \"{choice['question']}\" I choose: {answer}"
    ticket = _ticket(conn, ticket_id)
    if answer.strip(" .").casefold() == LEAVE_IT:
        comment(conn, ticket_id, "owner", owner, words)
    elif ticket["state"] == "done" and ticket["kind"] not in NO_FOLLOW_UP:
        follow_up(conn, ticket_id, owner, words)
    else:
        owner_said(conn, ticket_id, owner, words, answering=False)
    return ticket_id


def choices(conn: sqlite3.Connection, ticket_id: int) -> list[dict]:
    rows = conn.execute(
        "SELECT id, question, options, answer, state, created_at FROM choices WHERE ticket_id = ? ORDER BY id",
        (ticket_id,),
    )
    return [dict(r) | {"options": json.loads(r["options"])} for r in rows]


# What a session ran with: the model its agent program reported, or else the one it was asked to use.
SESSION_MODEL = "COALESCE(model_seen, model) AS model"


def turn_history(conn: sqlite3.Connection, session_id: int) -> list[dict]:
    """Only the owner's reply is public. Never expose the full turn prompt in the Console."""
    return [
        dict(row) | {"routing": json.loads(row["routing"]) if row["routing"] else None}
        for row in conn.execute(
            "SELECT id, n, agent, model, model_seen, level, level_seen, started_at, ended_at, end_reason, "
            "reply, routing FROM turns WHERE session_id = ? ORDER BY id", (session_id,)
        )
    ]


def check_outcomes(phases, checks) -> bool:
    """Annotate ordered phases from finished checks (newest first). Did a failure send work back?"""
    # The ticket's check history belongs to delivery, even when Machines hides build details.
    # Timestamps have second precision. When a retry and its next run finish in the
    # same second, prefer the failed run for the phase that sent work back to the agent.
    retried = False
    for phase, following in zip(phases, phases[1:], strict=False):
        if phase["state"] != "checks":
            continue
        outcomes = [b["state"] for b in checks if phase["at"] <= b["ended_at"] <= following["at"]]
        if outcomes:
            retry = following["state"] == "working" and "failed" in outcomes
            retried |= retry
            phase["check_outcome"] = "failed" if retry else outcomes[0]
    return retried


def ticket_view(conn: sqlite3.Connection, ticket_id: int, engine=None, *, private_evidence: bool = True) -> dict:
    """Everything the ticket's page shows."""
    ticket = dict(_ticket(conn, ticket_id))
    if ticket["follow_up_context"]:
        ticket["follow_up_context"] = json.loads(ticket["follow_up_context"])
    ticket["comments"] = [
        dict(r) | {"adjustments": json.loads(r["adjustments"]) if r["adjustments"] else None}
        for r in conn.execute(
            "SELECT c.id, c.who, c.author, c.body, c.created_at, c.adjustments, c.preview_id, p.rev AS preview_rev "
            "FROM ticket_comments c LEFT JOIN previews p ON p.id = c.preview_id "
            "WHERE c.ticket_id = ? ORDER BY c.id",
            (ticket_id,),
        )
    ]
    pictures = owner_pictures.grouped(conn, ticket_id)
    ticket["pictures"] = pictures.get(None, [])
    for said in ticket["comments"]:
        said["pictures"] = pictures.get(said["id"], [])
    ticket["sessions"] = [
        dict(r)
        for r in conn.execute(
            # `build_wait_since` is set while it waits for its repository's image to be built;
            # `image_kind` and `image_note` say what its container was started from at its newest
            # turn; `copy_removed_at` is when the cleanup removed its working copy.
            f"SELECT id, agent, {SESSION_MODEL}, level, state, branch, question, question_preview_id, "
            "started_at, ended_at, end_reason, "
            "job_wait_since, build_wait_since, image, image_kind, image_note, copy_removed_at "
            "FROM sessions WHERE ticket_id = ? ORDER BY id",
            (ticket_id,),
        )
    ]
    for session in ticket["sessions"]:
        session["turns"] = turn_history(conn, session["id"])
    if engine is not None:
        live = conn.execute(
            "SELECT agent, model, level, account_id, routing_request, not_before FROM sessions WHERE ticket_id = ? "
            "AND state IN ('queued', 'working', 'needs_owner', 'parked') ORDER BY id DESC LIMIT 1",
            (ticket_id,),
        ).fetchone()
        decision = routing.resolve(engine, conn, ticket, settings.read(conn), now(), session=live)
        ticket["routing"] = decision.public
        ticket["effective_pick"] = decision.public["pick"]
    ticket["pick"] = picks.of_ticket(ticket)
    ticket.update(assignment(ticket, issue_workers(conn)))
    for name in ("agent", "model", "level", "issue_seen", "classification", "follow_up_comment"):
        del ticket[name]
    # `issue` is the number of its issue and `url` where that is; `issue_pending` says one is being made.
    ticket["issue_pending"] = ticket["issue"] is None and bool(
        conn.execute(
            "SELECT 1 FROM outbox WHERE idem_key = ? AND state = 'pending'", (f"issue_create:{ticket_id}",)
        ).fetchone()
    )
    ticket["in_project"] = None
    if ticket["kind"] == "idea" and ticket["project_ideas"] == PROJECT:  # an idea of a project says which, apart
        ticket["in_project"] = {k: ticket[k] for k in ("project_id", "project", "repo_id", "repo")}
    if ticket["kind"] in NO_PROJECT:  # never among a project's tickets: an idea, and a run review
        ticket["project"] = ticket["project_id"] = ticket["repo"] = ticket["repo_id"] = None
    del ticket["project_ideas"]
    change = conn.execute(
        "SELECT id, branch, host_number, url, title, body, head_commit, created_at, checks, merged_at FROM changes "
        "WHERE ticket_id = ? ORDER BY id DESC LIMIT 1",
        (ticket_id,),
    ).fetchone()
    ticket["change"] = None
    if change:
        shown = dict(change)
        last = verification.latest(conn, shown.pop("id"), change["head_commit"])
        shown["checks"] = json.loads(change["checks"])
        shown["recovery"] = verification.recovery(conn, ticket_id, last) if ticket["state"] in (
            "checks", "approval"
        ) else None
        shown["verification"] = ""
        if last and last["decision"] != "reported" and last["reason"] != verification.PASSED:
            shown["verification"] = verification.message(last)
        shown["can_approve"] = ticket["state"] == "approval" and verification.requested(
            conn, ticket_id, change["head_commit"]
        )
        if ticket["state"] == "approval" and not shown["can_approve"]:
            shown["verification"] = verification.SUPERSEDED
        ticket["change"] = shown
    ticket["approval"] = bool(ticket["approval"])
    ticket["priority"] = bool(ticket["priority"])
    ticket["prototype_first"] = bool(ticket["prototype_first"])
    ticket["prepare"] = bool(ticket["prepare"])  # it was made to prepare its repository: to write its setup script
    ticket["floor"] = json.loads(ticket["floor"])
    last = next((c for c in reversed(ticket["comments"]) if c["who"] == "agent"), None)
    ticket["last_word"] = {"body": last["body"], "at": last["created_at"]} if last else None
    ticket["evidence"] = evidence.listing(conn, ticket_id, private=private_evidence)
    if private_evidence and engine is not None:
        ticket["criteria_review"] = criteria.ticket_review(conn, ticket_id)
        ticket["evidence_summary"] = evidence.summary(conn, ticket)
    if private_evidence and modules.enabled(conn, "ideas"):
        ticket["designs"] = designs.decisions(conn, ticket_id)
    ticket["choices"] = choices(conn, ticket_id)
    ticket["builds"] = builds.of_ticket(conn, ticket_id)  # its jobs and checks runs, newest first
    from factory import after_merge, drafts, images, record  # noqa: PLC0415 - they use this module

    # The trial build of its change's setup script, when the change touches one; None otherwise.
    ticket["trial_build"] = images.trial_of(conn, ticket_id)
    ticket |= drafts.family(conn, ticket)
    ticket.update(rounds=[], previews=[], brief="")
    for item in modules.PACKAGES:
        if item.ticket and modules.enabled(conn, item.name):
            ticket.update(item.ticket(conn, ticket))
    hidden = modules.hidden_kinds(conn)
    if ticket["parent"] and ticket["parent"]["kind"] in hidden:
        ticket["parent"] = None
    ticket["phases"] = [
        dict(r)
        for r in conn.execute("SELECT at, state, by FROM ticket_phases WHERE ticket_id = ? ORDER BY id", (ticket_id,))
    ]
    checks = [b for b in ticket["builds"] if b["kind"] == "checks" and b["ended_at"]]
    check_outcomes(ticket["phases"], checks)
    if not modules.enabled(conn, "machines"):
        ticket["builds"] = []
    # What ran on the main branch after its newest merged change, and what its sessions used.
    ticket["after_merge"] = after_merge.of_ticket(conn, ticket_id)
    ticket["cost"] = record.ticket_cost(conn, ticket_id)
    ticket["up_next"] = queue_waits.of_ticket(conn, ticket_id, ticket["state"])  # why it waited in Up next
    return ticket


# --- the overview -------------------------------------------------------------------------------

# One rule per kind of thing that waits on the owner: how to spot it, and its next step in one line.
NEXT_STEP = {
    "choice": "Pick an option, or dismiss it.",
    "question": "Answer the agent's question.",
    "verification": "Open Checks to retry verification of this change.",
    "stopped": "Read why the session stopped, then press Start to try again.",
    "approval": "Look at the change and its evidence, then approve it.",
    # What failed after a merge has its own rule, in `factory.after_merge`.
}


IDEA_NEXT_STEP = {"question": "Read the newest round, then answer, make a plan or shelve it."}


def overview(conn: sqlite3.Connection) -> dict:
    """What needs the owner, what is being worked on, what is up next, what was done in the last
    day, and the tickets a run review suggested that the owner has not started."""
    rows = conn.execute(
        f"SELECT t.id, t.key, t.title, t.state, t.updated_at, t.kind, {PROJECT_OF}, {PROJECT_ID_OF}, {AFTER_MERGE_OF}, "
        "CASE WHEN t.state = 'checks' THEN (SELECT v.decision FROM verifications v JOIN changes c "
        "ON c.id = v.change_id AND c.head_commit = v.head_commit WHERE c.id = "
        "(SELECT max(id) FROM changes WHERE ticket_id = t.id) AND v.phase_id = "
        "(SELECT max(id) FROM ticket_phases WHERE ticket_id = t.id) ORDER BY v.id DESC LIMIT 1) END AS decision, "
        "(SELECT s.state FROM sessions s WHERE s.ticket_id = t.id ORDER BY s.id DESC LIMIT 1) AS session, "
        "(SELECT s.job_wait_since FROM sessions s WHERE s.ticket_id = t.id AND s.state = 'working' "
        "ORDER BY s.id DESC LIMIT 1) AS job_wait_since, "
        "(SELECT s.build_wait_since FROM sessions s WHERE s.ticket_id = t.id AND s.state = 'working' "
        "ORDER BY s.id DESC LIMIT 1) AS build_wait_since "
        "FROM tickets t JOIN projects a ON a.id = t.project_id ORDER BY t.updated_at, t.id"
    ).fetchall()
    # `job_wait_since` is set while the ticket's session waits for a connected machine, holding no slot;
    # `build_wait_since` while it waits for its repository's image to be built, holding none either.
    keep = ("id", "key", "title", "kind", "project", "project_id", "state", "updated_at", "job_wait_since")
    keep += ("build_wait_since", "after_merge_state")
    out: dict = {"needs_you": [], "working": [], "up_next": [], "done_today": [], "suggested": []}
    day_ago = (datetime.now(UTC) - timedelta(days=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
    hidden = modules.hidden_kinds(conn)
    for row in rows:
        if row["kind"] in hidden:
            continue
        ticket = {name: row[name] for name in keep}
        if row["state"] in ("needs_owner", "approval") or row["decision"] == "hold":
            if row["decision"] == "hold":
                kind = "verification"
            elif row["state"] == "approval":
                kind = "approval"
            else:
                kind = "question" if row["session"] == "needs_owner" else "stopped"
            out["needs_you"].append(
                {
                    "ticket_id": row["id"],
                    "key": row["key"],
                    "title": row["title"],
                    "project": row["project"],
                    "project_id": row["project_id"],
                    "kind": kind,
                    "ticket_kind": row["kind"],
                    "next_step": (IDEA_NEXT_STEP if row["kind"] == "idea" else {}).get(kind, NEXT_STEP[kind]),
                    "since": row["updated_at"],
                }
            )
        elif row["state"] in ("working", "checks"):
            out["working"].append(ticket)
        elif row["state"] == "ready":
            out["up_next"].append(ticket)
        elif row["state"] == "done" and row["updated_at"] >= day_ago:
            out["done_today"].append(ticket)
    open_choices = conn.execute(
        f"SELECT c.id, c.question, c.options, c.created_at, t.id AS ticket_id, t.key, t.title, t.kind, {PROJECT_OF}, "
        f"{PROJECT_ID_OF} FROM choices c JOIN tickets t ON t.id = c.ticket_id JOIN projects a ON a.id = t.project_id "
        "WHERE c.state = 'open' ORDER BY c.id"
    )
    for row in open_choices:
        if row["kind"] in hidden:
            continue
        out["needs_you"].append(
            {
                "ticket_id": row["ticket_id"],
                "key": row["key"],
                "title": row["title"],
                "project": row["project"],
                "project_id": row["project_id"],
                "kind": "choice",
                "ticket_kind": row["kind"],
                "next_step": NEXT_STEP["choice"],
                "since": row["created_at"],
                "choice": {"id": row["id"], "question": row["question"], "options": json.loads(row["options"])},
            }
        )
    from factory import after_merge  # noqa: PLC0415 - they use this module

    out["needs_you"] += after_merge.needing(conn)  # what failed after a merge, with its next step
    for item in modules.PACKAGES:
        if item.overview and modules.enabled(conn, item.name):
            out.update(item.overview(conn))
    return out
