from __future__ import annotations

from fastapi import Depends, FastAPI, Request, Response
from fastapi.responses import FileResponse
from pydantic import BaseModel, StrictInt

from factory import connections, designs, modules, providers, work
from factory.api.console import IssuesBody
from factory.api.session import DesignLinkBody
from factory.auth import Owner, Refused
from factory.engine import Engine
from factory.modules.ideas import runtime

from . import discovery, previews, sharing


class IdeasRepoBody(BaseModel):
    connection_id: int
    repo: str


class BuildBody(BaseModel):
    note: str = ""
    project_id: int | None = None  # a project to build it in, and which of its repositories when it has several;
    repo_id: int | None = None
    connection_id: int | None = None  # or else a repository in no project yet, which becomes one now
    repo: str | None = None


class NoteBody(BaseModel):
    note: str = ""  # handed on with the owner's words


class RoundAnswerBody(BaseModel):
    preview_id: StrictInt | None = None
    option: str | None = None
    words: str = ""
    adjustments: dict | None = None  # settings the owner changed while trying the round's prototype
    pictures: list[StrictInt] = []  # ids of pictures pasted into the answer (`POST /api/pictures`)


class WordsBody(BaseModel):
    preview_id: StrictInt | None = None
    words: str = ""
    adjustments: dict | None = None


class RoundBody(BaseModel):
    round: dict | list | str | int | None = None


class DesignBody(BaseModel, extra="forbid"):
    expected: StrictInt | None
    preview_id: StrictInt | None
    adjustments: dict = {}


class PreviewBody(BaseModel):
    title: str = ""
    archive: str  # the folder as a tar archive, base64


def mount(web: FastAPI, engine: Engine, require_owner, session_of) -> None:
    store = engine.store
    signed_in = Depends(require_owner)
    sharing.mount(web, engine, signed_in)

    def _view(ticket_id: int, request: Request | None = None) -> dict:
        with store.read() as conn:
            conn.execute("BEGIN")
            private = request is None or "authorization" not in request.headers
            return {"ticket": work.ticket_view(conn, ticket_id, engine, private_evidence=private)}

    # --- the ideas repository, and where an idea can be built ------------------------------------

    async def _ideas_repository() -> dict:
        with store.read() as conn:
            chosen = work.ideas_repo(conn)
            former = work.former_ideas_repos(conn)
        # What could be chosen: what a code host can reach that is not a project, and any repository
        # that was the ideas repository before.
        choices = [
            {"connection_id": r["connection_id"], "name": r["name"], "connection_label": r["connection_label"]}
            for r in await connections.reachable(engine)
            if not r["is_project"] and not r["ideas"] and not r.get("removed")
        ]
        seen = {(c["connection_id"], c["name"]) for c in choices}
        choices += [
            {"connection_id": r["connection_id"], "name": r["host_ref"], "connection_label": r["label"]}
            for r in former
            if (r["connection_id"], r["host_ref"]) not in seen
        ]
        repository = None
        if chosen:
            repository = {
                "connection_id": chosen["connection_id"],
                "name": chosen["host_ref"],
                "label": chosen["label"],
                "issues": bool(chosen["issues"]),  # ideas are also taken from its issues
                "can_take_issues": chosen["kind"] in providers.TICKET_SOURCES,
            }
        return {"repository": repository, "choices": choices}

    @web.get("/api/ideas-repository")
    async def ideas_repository(owner: Owner = signed_in):
        return await _ideas_repository()

    @web.post("/api/ideas-repository")
    async def choose_ideas_repository(body: IdeasRepoBody, owner: Owner = signed_in):
        """Choose the ideas repository. Ideas explored in the one before stay there, so this is
        safe at any time and never refused because an idea is being explored."""
        main_branch = None
        if connections.one(engine, body.connection_id)["kind"] != "local":
            found = await _reachable_repo(body.connection_id, body.repo)
            main_branch = found["main_branch"]
        saved = await previews.head(runtime(engine).prototypes_dir)
        with store.write() as conn:
            modules.require(conn, "ideas")
            work.choose_ideas_repo(conn, body.connection_id, body.repo, main_branch)
            previews.push_later(conn, saved)  # the prototypes saved so far go to it too
        engine.poke()
        return await _ideas_repository()

    @web.post("/api/ideas-repository/settings")
    async def ideas_repository_settings(body: IssuesBody, owner: Owner = signed_in):
        with store.write() as conn:
            work.ideas_settings(conn, body.model_dump())
        engine.poke()
        return await _ideas_repository()

    async def _reachable_repo(connection_id: int, repo_name: str) -> dict:
        found = next((r for r in await connections.repos(engine, connection_id) if r["name"] == repo_name), None)
        if found is None:
            raise Refused("no_such_repo", f"This connection cannot reach a repository called {repo_name}.", 404)
        return found

    @web.get("/api/build-targets")
    async def build_targets(owner: Owner = signed_in):
        """Where an idea can be built: every repository of every project, then every repository a
        code host can reach that is in no project yet. Choosing one of those adds it, as a project."""
        with store.read() as conn:
            projects = work.projects(conn)
        targets = [
            {
                "project_id": project["id"],
                "repo_id": repo["id"],
                "name": project["name"],
                "connection_id": repo["connection_id"],
                "repo": repo["host_ref"],
                "is_project": True,
            }
            for project in projects
            for repo in project["repos"]
        ]
        targets += [
            {
                "project_id": None,
                "repo_id": None,
                "name": r["name"],
                "connection_id": r["connection_id"],
                "repo": r["name"],
                "is_project": False,
            }
            for r in await connections.reachable(engine)
            if not r["added"]
        ]
        return {"targets": targets}

    # --- discovery ------------------------------------------------------------------------------

    @web.post("/api/rounds/{round_id}/answer")
    async def answer_round(round_id: int, body: RoundAnswerBody, request: Request, owner: Owner = signed_in):
        with store.write() as conn:
            ticket_id = discovery.answer_round(
                conn, round_id, body.option, body.words, owner.name, body.adjustments, body.preview_id, body.pictures
            )
        engine.poke()
        return _view(ticket_id, request)

    @web.post("/api/tickets/{ticket_id}/shelve")
    async def shelve(ticket_id: int, owner: Owner = signed_in):
        with store.write() as conn:
            discovery.shelve(conn, ticket_id, owner.name)
        engine.poke()
        return _view(ticket_id)

    @web.post("/api/tickets/{ticket_id}/resume")
    async def resume(ticket_id: int, body: WordsBody, owner: Owner = signed_in):
        with store.write() as conn:
            discovery.resume(conn, ticket_id, owner.name, body.words, body.adjustments, body.preview_id)
        engine.poke()
        return _view(ticket_id)

    @web.post("/api/tickets/{ticket_id}/build")
    async def build(ticket_id: int, body: BuildBody, owner: Owner = signed_in):
        """The owner commits to an idea and says where to build it: a repository of a project, or a
        repository in no project yet, which is added now. The plan ticket is made in that project."""
        with store.read() as conn:
            discovery.buildable(conn, ticket_id)  # refused before anything is asked of a code host or made
            own = discovery.own_place(conn, ticket_id)
        found = None
        if body.project_id is None and body.connection_id is None and own is not None:
            body.project_id, body.repo_id = own  # an idea of a project is planned where it was explored, unless told
        if body.project_id is None:
            if body.connection_id is None or not body.repo:
                message = (
                    "Say where to build it: `project_id` for a project (and `repo_id` when it has several "
                    "repositories), or `connection_id` and `repo` for a repository that is in no project yet. "
                    "GET /api/build-targets lists both."
                )
                raise Refused("no_target", message)
            found = await _reachable_repo(body.connection_id, body.repo)
        with store.write() as conn:
            modules.require(conn, "ideas")
            project_id, repo_id = body.project_id, body.repo_id
            if found is not None:
                project_id, repo_id = work.project_for_repo(
                    conn, body.connection_id, found["name"], found["main_branch"]
                )
            plan_id = discovery.build(conn, ticket_id, body.note, owner.name, project_id, repo_id)
        engine.poke()
        return _view(plan_id)

    @web.post("/api/tickets/{ticket_id}/plan-now")
    async def plan_now(ticket_id: int, body: NoteBody, owner: Owner = signed_in):
        """Plan an idea of a project that was not explored, from the owner's words alone. The plan is
        made in the idea's project and repository; the answer is the plan."""
        with store.write() as conn:
            modules.require(conn, "ideas")
            plan_id = discovery.plan_now(conn, ticket_id, body.note, owner.name)
        engine.poke()
        return _view(plan_id)

    @web.post("/api/tickets/{ticket_id}/one-ticket")
    async def one_ticket(ticket_id: int, body: NoteBody, owner: Owner = signed_in):
        """Turn an explored idea of a project into one draft ticket in its repository. Nothing starts;
        the answer is the draft."""
        with store.write() as conn:
            modules.require(conn, "ideas")
            made = discovery.one_ticket(conn, ticket_id, body.note, owner.name)
        engine.poke()
        return _view(made)

    @web.post("/api/tickets/{ticket_id}/start-plan")
    async def start_plan(ticket_id: int, owner: Owner = signed_in):
        with store.write() as conn:
            discovery.start_plan(conn, ticket_id, owner.name)
        engine.poke()
        return _view(ticket_id)

    @web.get(previews.SCRIPT_PATH)
    async def prototype_script():
        """The script a prototype may include to pass the owner's adjustments to the page that
        frames it. Served like a prototype's own files, with the same headers."""
        return Response(previews.SCRIPT, media_type="text/javascript", headers=previews.HEADERS)

    @web.get("/previews/{token}/{path:path}")
    async def preview(token: str, path: str = ""):
        """A prototype's file. Open to anyone who has its address, which cannot be guessed; the
        headers keep the page from ever acting as the Console."""
        with store.read() as conn:
            found = previews.file(conn, runtime(engine).prototypes_dir, sharing.resolve(conn, token), path)
        if found is None:
            raise Refused("not_found", "There is no such prototype file.", 404)
        return FileResponse(found[0], media_type=found[1], headers=previews.HEADERS)

    @web.post("/session-api/round")
    async def publish_round(body: RoundBody, request: Request):
        session = session_of(request)
        with store.write() as conn:
            n = discovery.publish_round(conn, session, body.round)
        after = "End your turn now: the owner's reply arrives as your next message."
        return {"message": f"Round {n} is published. {after}"}

    @web.post("/api/tickets/{ticket_id}/design")
    def decide(ticket_id: int, body: DesignBody, owner: Owner = signed_in):
        with store.write() as conn:
            designs.decide(conn, ticket_id, body.preview_id, work.checked_adjustments(body.adjustments) or {},
                           body.expected)
        return _view(ticket_id)

    @web.post("/session-api/evidence/design")
    def link(body: DesignLinkBody, request: Request):
        session = session_of(request)
        with store.write() as conn:
            def available(preview_id):
                item = conn.execute("SELECT path, has_thumbnail FROM previews WHERE id=?", (preview_id,)).fetchone()
                return previews.thumbnail(conn, runtime(engine).prototypes_dir, item)

            designs.link(conn, session, body.evidence_id, body.preview_id, available)
        return {"message": f"Linked evidence {body.evidence_id} to prototype {body.preview_id}."}

    @web.post("/session-api/preview")
    async def publish_preview(body: PreviewBody, request: Request):
        preview_id, rev = await previews.publish(engine, session_of(request), body.title, body.archive)
        return {
            "preview_id": preview_id,
            "rev": rev,
            "message": f"{work.revision_label(rev, preview_id)} is published on the ticket.",
        }
