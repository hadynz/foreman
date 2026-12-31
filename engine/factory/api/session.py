"""What a running session may reach: the routes behind the `factory` command, and the push gate.

Both take the key of the session's running turn, as `Authorization: Bearer <key>`. The key
identifies the session, so a session can only ever act on its own ticket and its own branch.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Callable

from fastapi import FastAPI, Request
from pydantic import BaseModel, StrictInt

from factory import criteria, drafts, evidence, gate, guide, modules, sessions
from factory.auth import Refused
from factory.engine import Engine


class AskBody(BaseModel):
    question: str
    preview_id: StrictInt | None = None


class ReportBody(BaseModel):
    words: str
    done: bool = False
    scope: evidence.Scope | None = None
    explanation: str = ""


class ChangeBody(BaseModel):
    title: str
    body: str


class ChoiceBody(BaseModel):
    question: str
    options: list[str]


class DraftBody(BaseModel):
    title: str
    wanted: str
    done_when: str = ""
    depends_on: list[str] = []
    measures: list[drafts.ReviewMeasure] | None = None
    project: str | None = None  # a run review names the project the ticket is for
    repo: str | None = None  # the repository of that project it works in, when the project has several


class DesignLinkBody(BaseModel, extra="forbid"):
    evidence_id: StrictInt
    preview_id: StrictInt


class ReuseBody(BaseModel, extra="forbid"):
    evidence_id: StrictInt
    target_commit: str
    reason: str


class EvidenceBody(evidence.Details):
    name: str
    caption: str = ""
    data: str  # the file, base64


def mount(web: FastAPI, engine: Engine) -> Callable[[Request], sqlite3.Row]:
    store = engine.store

    def session_of(request: Request) -> sqlite3.Row:
        scheme, _, key = request.headers.get("authorization", "").partition(" ")
        session = sessions.for_key(store, key if scheme.lower() == "bearer" else None)
        if session is None:
            raise Refused("no_session", "This works only from inside a session whose turn is running.", 401)
        return session

    @web.get("/session-api/help")
    async def help_(request: Request):
        """What this session can use, as it is now: `factory help`."""
        session = session_of(request)
        with store.read() as conn:
            browser = modules.browser_state(engine, session["agent"])
            names = engine.variable_names.get(session["id"], ())
            return {"text": guide.help_text(conn, session, browser, names)}

    @web.get("/session-api/ticket")
    async def ticket(request: Request):
        return {"ticket": sessions.ticket(store, session_of(request))}

    @web.get("/session-api/picture/{picture_id}")
    async def picture(picture_id: int, request: Request):
        """One picture the owner pasted on this session's ticket."""
        return sessions.picture(store, session_of(request), picture_id)

    @web.post("/session-api/ask")
    async def ask(body: AskBody, request: Request):
        sessions.ask(store, session_of(request), body.question, body.preview_id)
        return {"message": "Asked. End your turn now: the owner's answer will arrive as your next message."}

    @web.post("/session-api/draft")
    async def draft_ticket(body: DraftBody, request: Request):
        session = session_of(request)
        key = sessions.draft_ticket(
            store, session, body.title, body.wanted, body.done_when, body.depends_on, body.project, body.repo,
            measures=body.measures,
        )
        return {"message": f"Filed as draft {key}.", "key": key}

    @web.post("/session-api/choice")
    async def choice(body: ChoiceBody, request: Request):
        sessions.leave_choice(store, session_of(request), body.question, body.options)
        return {"message": "Left for the owner to decide. It does not hold up your work: carry on."}

    @web.get("/session-api/criteria")
    async def list_criteria(request: Request):
        return sessions.list_criteria(store, session_of(request))

    @web.post("/session-api/criteria/propose")
    async def propose(body: criteria.Proposal, request: Request):
        return sessions.submit_criterion(store, session_of(request), body)

    @web.post("/session-api/criteria/report")
    async def assess(body: criteria.Report, request: Request):
        return sessions.submit_criterion(store, session_of(request), body)

    @web.get("/session-api/evidence")
    async def list_evidence(request: Request, review: bool = False):
        return sessions.list_evidence(store, session_of(request), review=review)

    @web.post("/session-api/evidence/reuse")
    async def reuse_evidence(body: ReuseBody, request: Request):
        session = session_of(request)
        with store.write() as conn:
            evidence.reuse(conn, session, body.evidence_id, body.target_commit, body.reason)
        return {"message": f"Confirmed reuse of evidence {body.evidence_id} for {body.target_commit[:8]}."}

    @web.post("/session-api/evidence")
    async def add_evidence(body: EvidenceBody, request: Request):
        details = evidence.Details(**body.model_dump(exclude={"name", "caption", "data"}))
        evidence_id = sessions.add_evidence(engine, session_of(request), body.name, body.caption, body.data, details)
        return {"message": f"Attached {body.name} to the ticket as evidence.", "id": evidence_id}

    @web.post("/session-api/report")
    async def report(body: ReportBody, request: Request):
        session = session_of(request)
        unopened = body.done and await sessions.unopened(engine, session)
        sessions.report(store, session, body.words, body.done, unopened, scope=body.scope, explanation=body.explanation)
        return {"message": "Reported done. End your turn now." if body.done else "Reported."}

    @web.post("/session-api/change")
    async def change(body: ChangeBody, request: Request):
        opened = await sessions.open_change(engine, session_of(request), body.title, body.body)
        where = opened["url"] or f"branch {opened['branch']}"
        return {"message": f"The change is open: {where}", "change": opened}

    @web.api_route("/gate/{name}/{rest:path}", methods=["GET", "POST"])
    async def push_gate(name: str, rest: str, request: Request):
        session = session_of(request)
        if name != f"{session['repo_id']}.git":
            raise Refused("not_your_repository", "This session has no access to that repository.", 403)

        async def pushed() -> None:
            await engine.pushed(session["id"])

        async def nothing() -> None:
            return None

        with store.read() as conn:
            kind = conn.execute("SELECT kind FROM tickets WHERE id = ?", (session["ticket_id"],)).fetchone()["kind"]
        if kind == "idea":  # an exploration pushes nothing, with a project or without one
            return await gate.serve(request, engine.gate_dir, session["repo_id"], rest, None, nothing, gate.EXPLORING)
        return await gate.serve(request, engine.gate_dir, session["repo_id"], rest, session["branch"], pushed)

    return session_of
