"""Discovery: exploring an idea in rounds, committing to it, and planning it.

An idea is a ticket whose session builds nothing. It belongs to the ideas repository, or to a project:
then it is explored against that project's code, in one of its repositories, and is still never one of
the project's tickets (`factory.work`), so it stays out of every project's backlog. The agent explores it and
publishes rounds: each is a finding, or one decision for the owner with its options, what each
gains and loses, and a recommendation. The Engine checks a round's shape before it is kept, so the
Console can always show it. Only the newest round can be answered.

Ways to finish an idea:
- **Make a plan** (`build`): the owner says where, a repository of a project (an idea of a project
  offers its own). A plan ticket is made in that project, to work in that repository, and carries what
  the idea settled. Its agent asks only what is still open, then writes a spec as a change that needs
  approval, and draft tickets. The owner starts the drafts once they agree with the plan.
- **Make one ticket** (`one_ticket`): for an idea of a project, after its first round. One draft
  ticket in its repository, carrying the brief and the owner's decisions. It starts nothing.
- **Plan now** (`plan_now`): for an idea of a project that was not explored. The plan starts from the
  owner's words alone, and its agent is told so, to interview the owner on whatever is open.
- **Close** (`work.close_ticket`): the answer was all the owner wanted. Rounds and brief stay readable.
"""

from __future__ import annotations

import json
import re
import sqlite3
from collections.abc import Sequence

from factory import designs, picks, work
from factory.auth import Refused
from factory.store import now

ROUND_EXAMPLE = (
    '{"kind": "decision", "summary": "Two ways to show opening hours.", "question": "Where do the hours go?", '
    '"options": [{"id": "footer", "label": "In the footer", "tradeoff": "Always visible, but small."}, '
    '{"id": "page", "label": "On their own page", "tradeoff": "Room for detail, one more click."}], '
    '"recommend": "footer", "why": "Most visitors only want today\'s hours.", "brief": "What is settled so far…"}'
)


def _words(data: dict, name: str, most: int, faults: list[str], least: int = 1) -> str:
    value = data.get(name, "")
    if not isinstance(value, str) or not least <= len(value.strip()) <= most:
        got = type(value).__name__ if not isinstance(value, str) else f"{len(value.strip())} characters"
        faults.append(f"`{name}` must be text of {least} to {most} characters (got {got})")
        return ""
    return value.strip()


def checked_round(data: object) -> dict:
    """A round in the shape the factory keeps, or a refusal naming every fault at once."""
    if not isinstance(data, dict):
        raise Refused("bad_round", f"A round is one JSON object. For example: {ROUND_EXAMPLE}")
    faults: list[str] = []
    kind = data.get("kind")
    if kind not in ("finding", "decision"):
        faults.append(f'`kind` must be "finding" or "decision" (got {kind!r})')
    out = {
        "kind": kind,
        "summary": _words(data, "summary", 600, faults),
        "body": _words(data, "body", 20_000, faults, least=0),
        "brief": _words(data, "brief", 20_000, faults, least=0),
        "ready": bool(data.get("ready")) if kind == "finding" else False,
        "question": "",
        "options": [],
        "recommend": "",
        "why": "",
    }
    if kind == "decision":
        out["question"] = _words(data, "question", 600, faults)
        out["why"] = _words(data, "why", 600, faults)
        options = data.get("options")
        if not isinstance(options, list) or not 2 <= len(options) <= 4:
            count = len(options) if isinstance(options, list) else "none"
            faults.append(f"`options` must be a list of 2 to 4 options (got {count})")
            options = []
        seen: set[str] = set()
        for n, option in enumerate(options, 1):
            if not isinstance(option, dict):
                faults.append(f"option {n} must be an object with `id`, `label` and `tradeoff`")
                continue
            option_id = option.get("id")
            if not isinstance(option_id, str) or not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,30}", option_id):
                faults.append(f"option {n}: `id` must be a short lower-case name such as footer (got {option_id!r})")
            elif option_id in seen:
                faults.append(f"option {n}: the id {option_id!r} is used twice")
            seen.add(str(option_id))
            mark = len(faults)
            label = _words(option, "label", 80, faults)
            tradeoff = _words(option, "tradeoff", 400, faults)
            faults[mark:] = [f"option {n}: {fault}" for fault in faults[mark:]]
            out["options"].append({"id": option_id, "label": label, "tradeoff": tradeoff})
        out["recommend"] = data.get("recommend")
        if out["recommend"] not in seen:
            allowed = ", ".join(sorted(seen)) or "the ids of your options"
            faults.append(f"`recommend` must be one of the option ids: {allowed} (got {out['recommend']!r})")
    if faults:
        listed = "; ".join(faults)
        raise Refused("bad_round", f"The round was not kept. Fix: {listed}. A whole example: {ROUND_EXAMPLE}")
    return out


def publish_round(conn: sqlite3.Connection, session: sqlite3.Row, data: object) -> int:
    """Keep a round an exploring agent wrote. A decision makes the session wait for the owner."""
    ticket = conn.execute("SELECT kind FROM tickets WHERE id = ?", (session["ticket_id"],)).fetchone()
    if ticket["kind"] != "idea":
        message = "Rounds belong to exploring an idea. This ticket is to be built: do the work."
        raise Refused("not_an_idea", message, 409)
    round_ = checked_round(data)
    preview_id = data.get("preview_id", session["pending_preview_id"])
    if preview_id is not None:
        work.preview_revision(conn, session["ticket_id"], preview_id)
    n = conn.execute("SELECT count(*) FROM rounds WHERE ticket_id = ?", (session["ticket_id"],)).fetchone()[0] + 1
    conn.execute(
        "INSERT INTO rounds (ticket_id, session_id, n, kind, data, created_at, preview_id) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        (session["ticket_id"], session["id"], n, round_["kind"], json.dumps(round_), now(), preview_id),
    )
    # Findings also end an idea turn and can receive a reply, even without a question.
    conn.execute(
        "UPDATE sessions SET question = ?, question_preview_id = ?, pending_preview_id = NULL WHERE id = ?",
        (round_["question"] or None, preview_id, session["id"]),
    )
    work.comment(
        conn, session["ticket_id"], "agent", session["agent"], f"Round {n}: {_in_words(round_)}", preview_id=preview_id
    )
    return n


def _in_words(round_: dict) -> str:
    """A round as a comment anyone can read: on the ticket, and on the idea's issue if it has one."""
    if round_["kind"] != "decision":
        return round_["summary"] + ("\n\nThis looks ready to build." if round_.get("ready") else "")
    options = "\n".join(f"- **{option['label']}**: {option['tradeoff']}" for option in round_["options"])
    recommended = next(option["label"] for option in round_["options"] if option["id"] == round_["recommend"])
    return (
        f"{round_['summary']}\n\n{round_['question']}\n\n{options}\n\n"
        f"Recommended: **{recommended}**. {round_['why']}"
    )


def _answer_words(question: str, answer: dict) -> str:
    label = answer["label"]
    said = f'On "{question}" I choose: {label}.' if label else ""
    return f"{said} {answer['words']}".strip()


def answer_round(
    conn: sqlite3.Connection, round_id: int, option: str | None, words: str, owner: str,
    adjustments: object = None, preview_id: int | None = None, pictures: Sequence[int] = (),
) -> int:
    """The owner's answer to the newest round: an option, their own words, or both. Returns the ticket.

    `adjustments` are settings the owner changed while trying the round's prototype. They are kept
    with the answer and reach the agent in words (`work.owner_said`)."""
    adjustments = work.checked_adjustments(adjustments)
    row = conn.execute("SELECT * FROM rounds WHERE id = ?", (round_id,)).fetchone()
    if row is None:
        raise Refused("no_such_round", "There is no such round.", 404)
    newest = conn.execute("SELECT max(n) FROM rounds WHERE ticket_id = ?", (row["ticket_id"],)).fetchone()[0]
    if row["n"] != newest or row["answer"]:
        raise Refused("stale_round", "There is a newer round, or this one was answered. Look at the newest one.", 409)
    round_ = json.loads(row["data"])
    words = words.strip()
    label = next((o["label"] for o in round_["options"] if o["id"] == option), None)
    if option and label is None:
        allowed = ", ".join(o["id"] for o in round_["options"]) or "none: this round has no options"
        raise Refused("bad_answer", f"Pick one of: {allowed}. Got {option!r}.")
    if not label and not words and not adjustments:
        raise Refused("bad_answer", "Pick an option or say something in your own words.")
    answer = {"option": option if label else None, "label": label or "", "words": words, "at": now()}
    if preview_id is None:
        preview_id = row["preview_id"]
    if preview_id is not None:
        work.preview_revision(conn, row["ticket_id"], preview_id)
        answer["preview_id"] = preview_id
    if adjustments:
        answer["adjustments"] = adjustments
    conn.execute("UPDATE rounds SET answer = ?, answered_at = ? WHERE id = ?", (json.dumps(answer), now(), round_id))
    work.owner_said(
        conn, row["ticket_id"], owner, _answer_words(round_["question"], answer), adjustments, preview_id,
        pictures=pictures,
    )
    return row["ticket_id"]


def _idea(conn: sqlite3.Connection, ticket_id: int) -> sqlite3.Row:
    ticket = conn.execute("SELECT * FROM tickets WHERE id = ?", (ticket_id,)).fetchone()
    if ticket is None:
        raise Refused("no_such_ticket", "There is no such ticket.", 404)
    if ticket["kind"] != "idea":
        raise Refused("not_an_idea", "This works on an idea, and this ticket is not one.", 409)
    return ticket


def shelve(conn: sqlite3.Connection, ticket_id: int, by: str) -> None:
    """Park an idea: no work and no reminders until it is resumed."""
    ticket = _idea(conn, ticket_id)
    if ticket["state"] in ("done", "closed", "shelved"):
        raise Refused("cannot_shelve", "This idea is already finished or shelved.", 409)
    work.set_state(conn, ticket_id, "shelved", by)


def resume(
    conn: sqlite3.Connection, ticket_id: int, by: str, words: str,
    adjustments: object = None, preview_id: int | None = None,
) -> None:
    """Bring a shelved idea back, with anything the owner wants to add."""
    adjustments = work.checked_adjustments(adjustments)
    ticket = _idea(conn, ticket_id)
    if preview_id is not None:
        work.preview_revision(conn, ticket_id, preview_id)
    if ticket["state"] != "shelved":
        raise Refused("not_shelved", "Only a shelved idea can be resumed.", 409)
    waiting = conn.execute(
        "SELECT 1 FROM sessions WHERE ticket_id = ? AND state = 'needs_owner'", (ticket_id,)
    ).fetchone()
    work.set_state(conn, ticket_id, "needs_owner" if waiting else "ready", by)
    if words.strip() or adjustments:
        work.owner_said(conn, ticket_id, by, words, adjustments, preview_id)


def _unfinished(conn: sqlite3.Connection, ticket_id: int) -> sqlite3.Row:
    """An idea that has not been taken further yet: no plan and no ticket made from it, not closed."""
    idea = _idea(conn, ticket_id)
    made = conn.execute(
        "SELECT kind FROM tickets WHERE parent_id = ? AND kind IN ('plan', 'ship') ORDER BY id LIMIT 1", (ticket_id,)
    ).fetchone()
    if made:
        what = "a plan" if made["kind"] == "plan" else "a ticket made from it"
        raise Refused("already_built", f"This idea already has {what}.", 409)
    if idea["state"] in work.FINISHED:
        raise Refused("already_closed", "This idea is finished. Write a new idea to take it further.", 409)
    return idea


def _with_rounds(conn: sqlite3.Connection, ticket_id: int) -> list[dict]:
    return [json.loads(r["data"]) | {"answer": json.loads(r["answer"] or "null")} for r in _rounds(conn, ticket_id)]


def buildable(conn: sqlite3.Connection, ticket_id: int) -> tuple[sqlite3.Row, list[dict]]:
    """An idea that can be built, with its rounds; a refusal if it cannot."""
    idea = _unfinished(conn, ticket_id)
    rounds = _with_rounds(conn, ticket_id)
    if not rounds:
        message = "This idea has not been explored yet. Explore it first, then make a plan"
        if work.project_idea(conn, ticket_id):
            message += ", or use Plan now to plan it from your words alone"
        raise Refused("no_rounds", f"{message}.", 409)
    return idea, rounds


def _handover(idea: sqlite3.Row, rounds: list[dict], note: str, first: str) -> str:
    """What an idea settled, in words an agent that saw none of the conversation can work from."""
    brief = next((r["brief"] for r in reversed(rounds) if r["brief"]), "")
    settled = [
        f"- {r['question']} → {r['answer']['label'] or 'in the owner\'s words'}"
        + (f" ({r['answer']['words']})" if r["answer"]["words"] else "")
        for r in rounds
        if r["kind"] == "decision" and r["answer"]
    ]
    handover = [first, f"## The idea, in the owner's words\n\n{idea['wanted']}"]
    if brief:
        handover.append(f"## Where it stands\n\n{brief}")
    if settled:
        handover.append("## Decisions the owner made\n\n" + "\n".join(settled))
    if note.strip():
        handover.append(f"## The owner's note\n\n{note.strip()}")
    return "\n\n".join(handover)[:20_000]


def _finished(conn: sqlite3.Connection, ticket_id: int, owner: str) -> None:
    """The idea was taken further: it is done, and a session waiting on the owner ends with it."""
    conn.execute(
        "UPDATE sessions SET state = 'done', key_hash = NULL, ended_at = ? WHERE ticket_id = ? "
        "AND state IN ('queued', 'needs_owner')",
        (now(), ticket_id),
    )
    work.set_state(conn, ticket_id, "done", owner)


def _plan(conn: sqlite3.Connection, idea: sqlite3.Row, words: str, owner: str, project_id: int,
          repo_id: int | None) -> int:
    plan_id = work.add_ticket(
        conn,
        project_id,
        f"Plan: {idea['title']}"[:200],
        words,
        "A spec the owner has approved, and a draft ticket for each piece of work.",
        owner,
        start=True,
        approval=True,
        pick=picks.of_ticket(idea),  # the plan is written by the same pick that explored the idea
        kind="plan",
        parent_id=idea["id"],
        repo_id=repo_id,
    )
    designs.handover(conn, idea["id"], plan_id)
    _finished(conn, idea["id"], owner)
    return plan_id


def build(
    conn: sqlite3.Connection, ticket_id: int, note: str, owner: str, project_id: int, repo_id: int | None = None
) -> int:
    """The owner commits to an idea, to be built in one repository of one project. Returns the
    plan ticket, which is in that project, works in that repository and carries what the idea
    settled. `repo_id` may be left out for a project that has one repository.

    Nothing is built yet: the plan's agent asks what is still open, then writes a spec the owner
    must approve, and draft tickets the owner starts."""
    idea, rounds = buildable(conn, ticket_id)
    first = (
        f"Write the plan for this idea. It was explored with the owner in {len(rounds)} rounds; what follows "
        "is what that settled. Ask only what is still open."
    )
    return _plan(conn, idea, _handover(idea, rounds, note, first), owner, project_id, repo_id)


def own_place(conn: sqlite3.Connection, ticket_id: int) -> tuple[int, int] | None:
    """The project an idea belongs to and the repository it is explored in; None for an idea of the
    ideas repository."""
    if not work.project_idea(conn, ticket_id):
        return None
    row = conn.execute("SELECT project_id, repo_id FROM tickets WHERE id = ?", (ticket_id,)).fetchone()
    return row["project_id"], row["repo_id"]


def _of_a_project(conn: sqlite3.Connection, ticket_id: int, what: str) -> tuple[int, int]:
    place = own_place(conn, ticket_id)
    if place is None:
        message = f"{what} is for an idea of a project, and this idea belongs to none. Make a plan instead."
        raise Refused("no_project", message, 409)
    return place


def plan_now(conn: sqlite3.Connection, ticket_id: int, note: str, owner: str) -> int:
    """Skip exploring: plan an idea of a project from the owner's words alone. Returns the plan ticket,
    in the idea's project and repository. Its agent is told the idea was not explored, so it interviews
    the owner on whatever is open. Only before a first round, and not while an agent explores it."""
    idea = _unfinished(conn, ticket_id)
    project_id, repo_id = _of_a_project(conn, ticket_id, "Plan now")
    if _rounds(conn, ticket_id):
        raise Refused("explored", "This idea has been explored already. Make a plan from what it settled.", 409)
    if conn.execute("SELECT 1 FROM sessions WHERE ticket_id = ? AND state = 'working'", (ticket_id,)).fetchone():
        message = "An agent is exploring this idea right now. Wait for its first round, then make a plan."
        raise Refused("being_explored", message, 409)
    first = (
        "Write the plan for this idea. It was not explored: the owner chose to plan it straight away, and what "
        "follows is all they said. Nothing about it is settled yet. Before you write the spec, interview the owner "
        "on whatever is open: what it is, who it is for, what using it is like, and anything else a plan needs."
    )
    return _plan(conn, idea, _handover(idea, [], note, first), owner, project_id, repo_id)


def one_ticket(conn: sqlite3.Connection, ticket_id: int, note: str, owner: str) -> int:
    """Turn an explored idea of a project into one draft ticket in the idea's repository, carrying the
    brief and the owner's decisions, and linked to the idea. It starts nothing: the owner starts it.
    Returns the ticket. The idea is done."""
    idea, rounds = buildable(conn, ticket_id)
    project_id, repo_id = _of_a_project(conn, ticket_id, "Make one ticket")
    first = (
        f"Ship this. It comes from an idea explored with the owner in {len(rounds)} rounds; what follows is what "
        "that settled. Ask only what is still open."
    )
    made = work.add_ticket(
        conn,
        project_id,
        idea["title"],
        _handover(idea, rounds, note, first),
        "",
        owner,
        start=False,
        parent_id=ticket_id,
        repo_id=repo_id,
    )
    designs.handover(conn, ticket_id, made)
    _finished(conn, ticket_id, owner)
    return made


def start_plan(conn: sqlite3.Connection, ticket_id: int, by: str) -> int:
    """Queue every draft ticket of a plan. Those that depend on others wait their turn."""
    plan = conn.execute("SELECT kind FROM tickets WHERE id = ?", (ticket_id,)).fetchone()
    if plan is None or plan["kind"] != "plan":
        raise Refused("not_a_plan", "This works on a plan, and this ticket is not one.", 409)
    drafts = conn.execute("SELECT id FROM tickets WHERE parent_id = ? AND state = 'draft'", (ticket_id,)).fetchall()
    for draft in drafts:
        work.set_state(conn, draft["id"], "ready", by)
    return len(drafts)


# --- what the Console shows ---------------------------------------------------------------------


def _rounds(conn: sqlite3.Connection, ticket_id: int) -> list[sqlite3.Row]:
    return conn.execute("SELECT * FROM rounds WHERE ticket_id = ? ORDER BY n", (ticket_id,)).fetchall()


def _link_comments(rounds: list[dict], comments: list[dict]) -> None:
    """Locate the thread copies of rounds and answers, including on ideas written before this view.

    The two records are written together, but times only have second precision. Use the exact published
    words and comment order so an ordinary reply in that same second stays in the discussion.
    """
    publications = {f"Round {r['n']}: {_in_words(r)}": r for r in rounds}
    pending = None
    for comment in comments:
        if comment["who"] == "agent" and (r := publications.pop(comment["body"], None)):
            r["comment_id"] = comment["id"]
            pending = None
            if answer := r["answer"]:
                words = _answer_words(r["question"], answer)
                if changes := answer.get("adjustments"):
                    words = f"{words}\n\n{work.adjustments_in_words(changes)}".strip()
                pending = (r, words)
        elif pending and comment["who"] == "owner":
            r, words = pending
            if comment["created_at"] >= r["answer"]["at"] and comment["body"] == words:
                r["answer_comment_id"] = comment["id"]
                pending = None


def view(conn: sqlite3.Connection, ticket: dict) -> dict:
    """What a ticket's page shows of discovery: its rounds, brief and prototypes."""
    ticket_id = ticket["id"]
    rounds = [
        {"id": r["id"], "n": r["n"], "created_at": r["created_at"], "preview_id": r["preview_id"]}
        | json.loads(r["data"])
        | {"answer": json.loads(r["answer"]) if r["answer"] else None}
        for r in _rounds(conn, ticket_id)
    ]
    if rounds and ticket["comments"]:
        _link_comments(rounds, ticket["comments"])
    previews = conn.execute(
        "SELECT id, rev, title, path, created_at, selected, share_hash IS NOT NULL AS shared, "
        "snapshot_comment IS NOT NULL AS posted, has_thumbnail FROM previews WHERE ticket_id = ? ORDER BY rev",
        (ticket_id,),
    )
    return {
        "rounds": rounds,
        "brief": next((r["brief"] for r in reversed(rounds) if r["brief"]), ""),
        "previews": [dict(p) | {"issue": ticket.get("issue"), "path": f"/previews/{p['path']}/"} for p in previews],
    }
