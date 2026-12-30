"""Shared ticket families. Plans, run reviews and tickets being shipped can all file drafts."""

import json
import sqlite3
from typing import Literal

from pydantic import BaseModel, Field, StrictFloat, StrictInt, field_validator

from factory import designs, work
from factory.auth import Refused

MOST_SUGGESTIONS = 10  # drafts one run review, or one ticket being shipped, may file
MOST_BESIDE = 50  # of a project's other tickets, how many a session is shown
NO_DRAFTS = "An exploration files no draft tickets: the owner has the idea built when it is ready. Publish a round."
NO_NAMING = "--project is for a run review. A draft goes in this ticket's own project."


class ReviewMeasure(BaseModel, extra="forbid", allow_inf_nan=False, str_strip_whitespace=True):
    """One aim of a suggestion. Both numbers use the same unit and denominator or time window."""

    measure: str | None = Field(None, max_length=100)
    unit: str | None = Field(None, max_length=40)
    baseline: StrictInt | StrictFloat | None = None
    basis: str | None = Field(None, max_length=100)
    target: StrictInt | StrictFloat | None = None
    operator: Literal["<", "<=", "=", ">=", ">"] = "="

    @field_validator("measure", "unit", "basis")
    @classmethod
    def label(cls, value: str | None) -> str | None:
        if not value or value.casefold() == "unknown":
            return None
        if not value.isprintable():
            raise ValueError("Use a short label on one line.")
        return value


def draft_ticket(
    conn: sqlite3.Connection,
    session: sqlite3.Row,
    title: str,
    wanted: str,
    done_when: str,
    depends_on: list[str],
    project: str | None = None,
    repo: str | None = None,
    measures: list[ReviewMeasure] | None = None,
) -> str:
    """A planning agent files one piece of work as a draft ticket, in the plan's project. An agent
    shipping a ticket files other work it came across, in its ticket's project. A run review files
    one fix it suggests, in the project it names. Each is a child of the session's ticket and
    stays a draft until the owner starts it. Returns the draft's key.

    The draft names the repository it works in: the session's own ticket's, unless `repo` names
    another of the project's. A run review names one with `repo` when the project has several."""
    plan = conn.execute(
        "SELECT id, key, kind, project_id, repo_id, created_by FROM tickets WHERE id = ?", (session["ticket_id"],)
    ).fetchone()
    if plan["kind"] not in ("plan", "review", "ship"):
        raise Refused("not_a_plan", NO_DRAFTS, 409)
    project_id, repo_id = plan["project_id"], None if repo else plan["repo_id"]
    if plan["kind"] == "review":
        named = conn.execute("SELECT id FROM active_projects WHERE name = ?", ((project or "").strip(),))
        target = named.fetchone()
        if target is None:
            known = conn.execute("SELECT name FROM active_projects ORDER BY name")
            allowed = ", ".join(r["name"] for r in known) or "none: this factory has no project to suggest a ticket for"
            message = "--project must name the project the ticket is for. "
            message += f"The projects are: {allowed}. Got {project!r}."
            raise Refused("no_such_project", message)
        project_id, repo_id = target["id"], None
    elif measures is not None:
        raise Refused("not_a_review", "--measures-file is only for a run review.", 409)
    elif project:
        raise Refused("not_a_review", NO_NAMING, 409)
    if plan["kind"] != "plan":  # a plan files as many as its work needs
        filed = conn.execute(
            "SELECT count(*) FROM tickets WHERE parent_id = ? AND follow_up_context IS NULL", (plan["id"],)
        ).fetchone()[0]
        if filed >= MOST_SUGGESTIONS:
            who, where = ("A run review", "findings") if plan["kind"] == "review" else ("A ticket", "report")
            message = f"{who} files at most {MOST_SUGGESTIONS} draft tickets. Put the rest in your {where}."
            raise Refused("too_many", message, 409)
    if repo_id is None:  # refused, naming the project's repositories, when it does not say which
        try:
            repo_id = work.repo_for(conn, project_id, named=repo)
        except Refused as refused:
            raise Refused(refused.code, f"{refused.message} Name it with --repo.", refused.status) from None
    siblings = {
        r["key"]: r["id"] for r in conn.execute("SELECT id, key FROM tickets WHERE parent_id = ?", (plan["id"],))
    }
    unknown = [key for key in depends_on if key not in siblings]
    if unknown:
        allowed = ", ".join(siblings) or "none yet: file the ticket it depends on first"
        message = f"--depends-on takes the key of a draft filed from this ticket: {allowed}. Got {unknown}."
        raise Refused("no_such_ticket", message)
    draft_id = work.add_ticket(
        conn,
        project_id,
        title,
        wanted,
        done_when,
        plan["created_by"],
        start=False,
        parent_id=plan["id"],
        repo_id=repo_id,
        filed_by=f"session {session['id']} of {plan['key']}",
    )
    if plan["kind"] == "review":
        conn.execute(
            "INSERT INTO review_measures (ticket_id, measures) VALUES (?, ?)",
            (draft_id, json.dumps([item.model_dump() for item in measures or []])),
        )
    if plan["kind"] == "plan":
        designs.handover(conn, plan["id"], draft_id)
    for key in depends_on:
        conn.execute("INSERT INTO ticket_deps (ticket_id, depends_on) VALUES (?, ?)", (draft_id, siblings[key]))
    return conn.execute("SELECT key FROM tickets WHERE id = ?", (draft_id,)).fetchone()["key"]


def open_beside(conn: sqlite3.Connection, ticket_id: int) -> list[dict]:
    """The project's other tickets that are not finished, newest first, by key, title and state: what an
    agent looks through before it files a draft, so that the same thing is not filed twice."""
    rows = conn.execute(
        "SELECT o.key, o.title, o.state FROM tickets o JOIN tickets t ON t.project_id = o.project_id "
        "WHERE t.id = ? AND t.kind IN ('ship', 'plan') AND o.id != t.id AND o.kind IN ('ship', 'plan') "
        "AND o.state NOT IN ('done', 'closed') ORDER BY o.id DESC LIMIT ?",
        (ticket_id, MOST_BESIDE),
    )
    return [dict(row) for row in rows]


def family(conn: sqlite3.Connection, ticket: dict) -> dict:
    ticket_id = ticket["id"]
    parent = conn.execute(
        "SELECT id, key, title, kind FROM tickets WHERE id = ?", (ticket.get("parent_id"),)
    ).fetchone()
    children = []
    for child in conn.execute(
        "SELECT id, key, title, state, kind FROM tickets WHERE parent_id = ? ORDER BY id", (ticket_id,)
    ).fetchall():
        waits = conn.execute(
            "SELECT t.key FROM ticket_deps d JOIN tickets t ON t.id = d.depends_on WHERE d.ticket_id = ? ORDER BY t.id",
            (child["id"],),
        )
        children.append(dict(child) | {"depends_on": [w["key"] for w in waits]})
    depends_on = conn.execute(
        "SELECT t.id, t.key, t.title, t.state FROM ticket_deps d JOIN tickets t ON t.id = d.depends_on "
        "WHERE d.ticket_id = ? ORDER BY t.id",
        (ticket_id,),
    )
    return {
        "parent": dict(parent) if parent else None,
        "children": children,
        "depends_on": [dict(d) for d in depends_on],
    }
