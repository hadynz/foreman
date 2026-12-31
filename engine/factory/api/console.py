"""The routes the Console calls for setup, tickets and sessions. A few also take API tokens."""

from __future__ import annotations

import json
from collections.abc import Callable

from fastapi import Depends, FastAPI, Request, Response
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field, PositiveInt, StrictInt

from factory import (
    __version__,
    accounts,
    after_merge,
    cleanup,
    clock,
    connections,
    criteria,
    delivery,
    evidence,
    floor,
    hooks,
    images,
    intake,
    modules,
    notify,
    owner_pictures,
    picks,
    record,
    routing_report,
    settings,
    tokens,
    variables,
    velocity,
    version,
    work,
)
from factory.auth import Owner, Refused
from factory.engine import Engine

NO_CODE_HOST = (
    "Connect a code host first, under Settings → Modules, then pick one of its repositories. "
    "To try the factory with no code host, start it in development mode (FACTORY_DEV=1), which keeps "
    "repositories on this server."
)


class ReposBody(BaseModel):
    """Repositories of one connection to add. A project is made for each, named after it."""

    connection_id: int | None = None  # in development mode it may be left out: this server's own repositories
    repos: list[str]  # each as its code host calls it, such as owner/name
    issues: bool | None = None  # defaults to on where supported, or the previous setting for restored repositories


class VariableBody(BaseModel):
    name: str
    value: str
    replace: bool = False


class RenameBody(BaseModel):
    name: str


class MoveBody(BaseModel):
    project_id: int  # the project the repository moves into


class IssuesBody(BaseModel):
    issues: bool


class RepoIssuesBody(BaseModel):
    issues: bool | None = None
    owner_issues: bool | None = None


class SetupScriptBody(BaseModel):
    path: str | None = None  # the script's path in the repository; None or empty: the repository has none


class PrepareBody(BaseModel):
    start: bool = True  # queue the ticket at once; false leaves it a draft


class ApiTokenBody(BaseModel):
    name: str
    scope: str


class ModelRouteChange(BaseModel):
    expected: dict
    route: dict


class TicketBody(BaseModel):
    follow_up_from: StrictInt | None = None
    project_id: int | None = None  # an idea of no project goes to the ideas repository
    repo_id: int | None = None  # the repository of the project it works in; not needed when the project has one
    title: str
    wanted: str
    done_when: str = ""
    start: bool = False
    approval: bool = False
    pick: dict | None = None
    difficulty: str | None = None
    routing_agent: str | None = None
    priority: bool = False
    kind: str = "ship"
    prototype_first: bool = False  # a ship ticket: a prototype, and the owner's answer, before any code
    pictures: list[StrictInt] = []  # ids of pictures pasted into the text (`POST /api/pictures`)


class ApproveBody(BaseModel):
    commit: str


class RetryVerificationBody(BaseModel):
    commit: str
    hold: StrictInt


class ProjectSettingsBody(BaseModel):
    floor: str | None = None  # the project's own safety-floor patterns, one to a line


class EditBody(BaseModel):
    title: str
    wanted: str
    done_when: str = ""


class AnswerBody(BaseModel):
    answer: str | None = None


class ReadBody(BaseModel):
    ids: list[int] | None = None


class CommentBody(BaseModel):
    preview_id: StrictInt | None = None
    body: str = ""  # may be empty when `adjustments` says it all
    adjustments: dict | None = None  # plain names and values, at most 4 KB
    pictures: list[StrictInt] = []  # ids of pictures pasted into the comment (`POST /api/pictures`)


class ImportBody(BaseModel):
    numbers: list[PositiveInt] = Field(min_length=1, max_length=100)


class OwnersBody(BaseModel):
    worker: str | None = None
    owners: list[str]  # the user names that count as owners on this connection; empty: the installed account


class StandInRunBody(BaseModel):
    name: str = "Pipeline"  # what the stand-in run is called
    state: str  # running, passed or failed


class UpdateModelsBody(BaseModel):
    agent: str | None = None  # one agent's name; left out, every agent that has accounts


class AccountBody(BaseModel):
    agent: str
    label: str | None = None  # the owner's own name for it; left out or empty, the Engine names the account
    kind: str
    secret: str


class AddressBody(BaseModel):
    address: str | None = None  # a public https address; None or empty clears it


class RedeliverBody(BaseModel):
    delivery_id: int | None = None  # one of the deliveries shown; not given means the newest


class TokenBody(BaseModel):
    token: str  # a personal access token, used only to upload evidence


class VersionCheckBody(BaseModel):
    enabled: bool  # whether the Engine checks for a newer version every 15 minutes


def mount(web: FastAPI, engine: Engine, require_owner: Callable[..., Owner]) -> None:
    store = engine.store
    signed_in = Depends(require_owner)

    @web.get("/api/tokens")
    async def list_tokens(owner: Owner = signed_in):
        with store.read() as conn:
            return {"tokens": tokens.listing(conn, owner.id)}

    @web.post("/api/tokens")
    async def issue_token(body: ApiTokenBody, response: Response, owner: Owner = signed_in):
        response.headers["Cache-Control"] = "no-store"
        with store.write() as conn:
            return {"token": tokens.issue(conn, owner.id, body.name, body.scope)}

    @web.delete("/api/tokens/{token_id}")
    async def remove_token(token_id: int, owner: Owner = signed_in):
        with store.write() as conn:
            tokens.remove(conn, owner.id, token_id)
        return {"ok": True}

    def _agents() -> list[dict]:
        """What each agent offers, and how many accounts it has: a picker lists only agents that are set up."""
        engine.refresh_models()
        with store.read() as conn:
            counts = accounts.counts(conn)
        return [picks.offer(a) | {"accounts": counts.get(a.name, 0)} for a in engine.adapters.values()]

    @web.get("/api/meta")
    async def meta(request: Request, owner: Owner = signed_in):
        with store.read() as conn:
            active = modules.switches(conn)
            zone = clock.of(conn)
        agents = _agents()
        # Prototypes are served by this same server, each page in a sandbox of its own. The port
        # is the one the owner's browser used to get here, which may not be the Engine's own.
        port = request.url.port or (443 if request.url.scheme == "https" else 80)
        return {
            "version": __version__,
            "dev": engine.dev,
            "modules": active,
            "screens": engine.screens,
            "agents": agents,
            "previews_port": port,
            "timezone": record.timezone(zone),  # the zone the factory's days and daily hours are counted in
            "prototype_script": "",
            **{key: value for item in modules.PACKAGES if active[item.name] for key, value in item.meta.items()},
        }

    def _kind(kind: str) -> str:
        if kind not in ("ship", "idea"):
            raise Refused("bad_kind", f'A ticket written here is "ship" or "idea". Got {kind!r}.')
        return kind

    def _view(ticket_id: int, request: Request | None = None) -> dict:
        with store.read() as conn:
            # The change, its approval prompt and all evidence labels must describe one snapshot.
            conn.execute("BEGIN")
            private = request is None or "authorization" not in request.headers
            return {"ticket": work.ticket_view(conn, ticket_id, engine, private_evidence=private)}

    # --- settings and notifications -------------------------------------------------------------

    def _settings() -> dict:
        agents = _agents()
        with store.read() as conn:
            return {
                "settings": settings.read(conn),
                "kinds": [
                    {"kind": kind, "label": label} for kind, label in notify.KINDS.items()
                    if all(kind not in m.notifications or modules.enabled(conn, m.name) for m in modules.PACKAGES)
                ],
                "agents": agents,
                "history": settings.history(conn),
            }

    @web.get("/api/settings")
    async def get_settings(owner: Owner = signed_in):
        return _settings()

    @web.post("/api/settings")
    async def change_settings(changes: dict, owner: Owner = signed_in):
        with store.write() as conn:
            for item in modules.BUILTINS:
                if changes.keys() & set(item.settings):
                    modules.require(conn, item.name)
            settings.change(conn, changes, owner.name, engine.adapters, set(notify.KINDS))
        engine.poke()
        return _settings()

    @web.put("/api/settings/model-routing/{difficulty}")
    async def change_route(difficulty: str, body: ModelRouteChange, owner: Owner = signed_in):
        """Edit one difficulty without overwriting a change made in another tab."""
        with store.write() as conn:
            routes = settings.read(conn)["model_routing"]
            if difficulty not in routes:
                raise Refused("bad_routing", f"Choose a difficulty from {', '.join(picks.DIFFICULTIES)}.")
            if body.expected != routes[difficulty]:
                raise Refused("route_changed", "This route changed. Check the latest settings and try again.", 409)
            changes = {"model_routing": routes | {difficulty: body.route}}
            settings.change(conn, changes, owner.name, engine.adapters, set(notify.KINDS))
        engine.poke()
        return _settings()

    # --- the factory's own version --------------------------------------------------------------
    # For an owner only. Nothing here has a `factory` command or a session route: an agent can
    # neither look for a version nor start an update.

    @web.get("/api/version")
    async def get_version(owner: Owner = signed_in):
        return version.view(engine)

    @web.post("/api/version/check")
    async def look_for_a_version(owner: Owner = signed_in):
        await version.look(engine)
        return version.view(engine)

    @web.put("/api/version/check")
    async def set_the_daily_look(body: VersionCheckBody, owner: Owner = signed_in):
        with store.write() as conn:
            settings.change(conn, {"version_check": body.enabled}, owner.name, engine.adapters, set(notify.KINDS))
        return version.view(engine)

    @web.post("/api/version/update", status_code=202)
    async def update_the_factory(owner: Owner = signed_in):
        await version.start(engine)  # refuses with 409 and a sentence, or begins beside the loop
        return {"version": version.view(engine)}

    @web.get("/api/notifications")
    async def notifications(owner: Owner = signed_in):
        with store.read() as conn:
            return notify.listing(conn)

    @web.post("/api/notifications/read")
    async def read_notifications(body: ReadBody, owner: Owner = signed_in):
        with store.write() as conn:
            notify.mark_read(conn, body.ids)
        return {"ok": True}

    # --- sessions and evidence ------------------------------------------------------------------

    @web.get("/api/sessions")
    async def list_sessions(live: int = 0, owner: Owner = signed_in):
        where = "WHERE s.state IN ('queued', 'working', 'needs_owner', 'parked')" if live else ""
        with store.read() as conn:
            hidden = modules.hidden_kinds(conn)
            rows = conn.execute(
                "SELECT s.id, s.ticket_id, t.key AS ticket_key, t.title AS ticket_title, "
                f"t.kind AS ticket_kind, {work.PROJECT_OF}, s.agent, "  # an idea and a run review: no project
                "COALESCE(s.model_seen, s.model) AS model, s.level, "
                "c.label AS account_label, s.state, s.branch, s.started_at, s.ended_at, s.end_reason, "
                "s.job_wait_since, "  # set while it waits for a connected machine, holding no slot
                # Set while it waits for its repository's image to be built; then what it runs on.
                "s.build_wait_since, s.image_kind "
                "FROM sessions s JOIN tickets t ON t.id = s.ticket_id JOIN projects a ON a.id = t.project_id "
                f"JOIN accounts c ON c.id = s.account_id {where} ORDER BY s.id DESC LIMIT 200"
            ).fetchall()
        labels = {a.name: a.label for a in engine.adapters.values()}
        return {"sessions": [
            dict(r) | {"agent_label": labels.get(r["agent"], r["agent"])}
            for r in rows if r["ticket_kind"] not in hidden
        ]}

    @web.get("/api/evidence/{evidence_id}")
    async def evidence_file(evidence_id: int, owner: Owner = signed_in):
        with store.read() as conn:
            found = evidence.file(conn, evidence_id)
        # Agents made these files, so a browser must never run one: no scripts, no guessing its type.
        safe = {"X-Content-Type-Options": "nosniff", "Content-Security-Policy": "sandbox; default-src 'none'"}
        return FileResponse(found["path"], media_type=found["media_type"], filename=found["name"], headers=safe,
                            content_disposition_type="inline")

    @web.post("/api/pictures")
    async def add_picture(request: Request, name: str = "picture", owner: Owner = signed_in):
        """Keep one picture pasted into a text box: the request's body is the file. Send its id with the text."""
        data = await request.body()
        with store.write() as conn:
            return {"picture": owner_pictures.add(conn, engine.data_dir / "owner-pictures", name, data)}

    @web.get("/api/pictures/{picture_id}")
    async def picture_file(picture_id: int, owner: Owner = signed_in):
        with store.read() as conn:
            found = owner_pictures.file(conn, picture_id)
        safe = {"X-Content-Type-Options": "nosniff", "Content-Security-Policy": "sandbox; default-src 'none'",
                "Cache-Control": "private, max-age=3600"}
        return FileResponse(found["path"], media_type=found["media_type"], filename=found["name"], headers=safe,
                            content_disposition_type="inline")

    @web.get("/api/floor")
    async def floor_rules(owner: Owner = signed_in):
        return {"rules": floor.rules_view()}

    @web.post("/api/choices/{choice_id}")
    async def settle_choice(choice_id: int, body: AnswerBody, request: Request, owner: Owner = signed_in):
        with store.write() as conn:
            ticket_id = work.settle_choice(conn, choice_id, body.answer, owner.name)
        engine.poke()
        return _view(ticket_id, request)

    @web.post("/api/tickets/{ticket_id}/edit")
    async def edit_ticket(ticket_id: int, body: EditBody, request: Request, owner: Owner = signed_in):
        with store.write() as conn:
            work.edit_ticket(conn, ticket_id, body.title, body.wanted, body.done_when)
        engine.poke()  # a ticket that has an issue has the edit written there
        return _view(ticket_id, request)

    @web.post("/api/tickets/{ticket_id}/close")
    async def close_ticket(ticket_id: int, request: Request, owner: Owner = signed_in):
        with store.write() as conn:
            stopped = work.close_ticket(conn, ticket_id, owner.name)
        for session_id in stopped:  # a turn that is running is cut off; its agent program is stopped with it
            task = engine.tasks.get(session_id)
            if task:
                task.cancel()
        engine.poke()
        return _view(ticket_id, request)

    @web.post("/api/tickets/{ticket_id}/follow-up")
    async def follow_up(ticket_id: int, body: CommentBody, owner: Owner = signed_in):
        with store.write() as conn:
            work.follow_up(conn, ticket_id, owner.name, body.body)
        engine.poke()
        return _view(ticket_id)

    @web.post("/api/tickets/{ticket_id}/settings")
    async def ticket_settings(ticket_id: int, changes: dict, owner: Owner = signed_in):
        with store.write() as conn:
            if "prototype_first" in changes:
                modules.require(conn, "ideas")
            work.ticket_settings(conn, ticket_id, changes, engine.adapters)
        engine.poke()  # for a ticket that has an issue these are its labels, written there
        return _view(ticket_id)

    @web.get("/api/overview")
    async def overview(owner: Owner = signed_in):
        with store.read() as conn:
            return work.overview(conn)

    # --- the record: cost, what ran after each merge, activity, health --------------------------

    def _labels() -> dict[str, str]:
        return {adapter.name: adapter.label for adapter in engine.adapters.values()}

    @web.get("/api/routing-report")
    def routing_outcomes(
        days: int = 30, project_id: PositiveInt | None = None, by: str = "difficulty",
        filter: str | None = None, page: PositiveInt = 1, owner: Owner = signed_in,
    ):
        """Implementation tickets grouped by their first turn, with optional drill-down."""
        with store.read() as conn:
            conn.execute("BEGIN")  # Read starts, usage and delivery outcomes from the same snapshot.
            return routing_report.report(conn, days, project_id, by, filter, page, _labels())

    @web.get("/api/cost")
    async def cost(request: Request, by: str = "ticket", owner: Owner = signed_in):
        """Tokens and time for a run of the server's days (`from` and `to`, each YYYY-MM-DD; the
        last 30 days unless given), grouped by ticket, project, kind, agent or day. Money only where an
        agent program reported it: `cost_usd` is null on a row none of whose turns did."""
        asked = request.query_params
        with store.read() as conn:
            return record.cost(conn, asked.get("from"), asked.get("to"), by, _labels())

    @web.get("/api/after-merge")
    async def list_after_merge(
        project_id: int | None = None,
        repo_id: int | None = None,
        state: str | None = None,
        before: int | None = None,
        limit: int = after_merge.PAGE,
        owner: Owner = signed_in,
    ):
        """What ran on the main branch after each merge, newest first: one record per merged
        change. For the page after, ask again with `before` set to `next_before`."""
        with store.read() as conn:
            return after_merge.listing(conn, project_id, repo_id, state, before, limit)

    @web.post("/api/tickets/{ticket_id}/after-merge/look")
    async def look_after_merge(ticket_id: int, owner: Owner = signed_in):
        """Read again, now, what ran after the ticket's newest merge: for a run that was run again
        on the code host."""
        with store.read() as conn:
            work.ticket_view(conn, ticket_id, engine)  # refuses a ticket there is not
        await after_merge.look_again(engine, ticket_id)
        return _view(ticket_id)

    @web.post("/api/tickets/{ticket_id}/stand-in-run")
    async def stand_in_run(ticket_id: int, body: StandInRunBody, owner: Owner = signed_in):
        """Development mode only: have the stand-in code host say that a run, for the commit of this
        ticket's newest change, is running, passed or failed. Nothing is run."""
        with store.read() as conn:
            work.ticket_view(conn, ticket_id, engine)
            found = conn.execute(
                "SELECT m.head_commit, r.host_ref, c.kind FROM after_merges m JOIN changes x ON x.id = m.change_id "
                "JOIN repos r ON r.id = m.repo_id JOIN connections c ON c.id = r.connection_id "
                "WHERE x.ticket_id = ? ORDER BY m.id DESC LIMIT 1",
                (ticket_id,),
            ).fetchone()
        if not engine.dev or found is None or found["kind"] != "local":
            message = (
                "Only a ticket that is done, in a repository kept on this server in development mode, has "
                "stand-in runs."
            )
            raise Refused("not_stand_in", message, 409)
        name = body.name.strip()
        if not 1 <= len(name) <= 80:
            raise Refused("bad_text", f"A run's name must be 1 to 80 characters. Got {len(name)}.")
        try:
            engine.local_host.report_run(found["host_ref"], found["head_commit"], name, body.state)
        except ValueError as problem:
            raise Refused("bad_state", f"`state` must be running, passed or failed. Got {body.state!r}.") from problem
        await after_merge.look_again(engine, ticket_id)
        return _view(ticket_id)

    @web.get("/api/velocity")
    def velocity_report(
        period: str = "week", day: str | None = None, project_id: PositiveInt | None = None, owner: Owner = signed_in,
    ):
        """Changes merged and agent work on the factory's clock."""
        with store.read() as conn:
            conn.execute("BEGIN")
            return velocity.report(conn, period, day, project_id, _labels())

    @web.get("/api/activity")
    async def activity(day: str | None = None, project_id: int | None = None, owner: Owner = signed_in):
        """What happened on one of the server's days (today unless given), newest first."""
        with store.read() as conn:
            return record.activity(conn, day, project_id, _labels())

    @web.get("/api/status")
    async def status(owner: Owner = signed_in):
        """The health of what this install has, from what is already recorded. It starts no check."""
        return record.status(engine)

    # --- accounts -------------------------------------------------------------------------------

    @web.get("/api/accounts")
    async def list_accounts(owner: Owner = signed_in):
        return accounts.listing(engine)

    @web.post("/api/accounts")
    async def add_account(body: AccountBody, owner: Owner = signed_in):
        account_id = accounts.add(engine, body.agent, body.label, body.kind, body.secret)
        await accounts.check(engine, account_id)
        return {"account": accounts.one(engine, account_id)}

    @web.post("/api/accounts/{account_id}/check")
    async def check_account(account_id: int, owner: Owner = signed_in):
        await accounts.check(engine, account_id)
        return {"account": accounts.one(engine, account_id)}

    @web.post("/api/models/update")
    async def update_models(body: UpdateModelsBody | None = None, owner: Owner = signed_in):
        return {"agents": await accounts.update_models(engine, body.agent if body else None)}

    @web.delete("/api/accounts/{account_id}")
    async def remove_account(account_id: int, owner: Owner = signed_in):
        accounts.remove(engine, account_id)
        return {"ok": True}

    # --- connections ----------------------------------------------------------------------------

    @web.get("/api/connections")
    async def list_connections(owner: Owner = signed_in):
        return {"connections": connections.listing(engine)}

    @web.post("/api/connections/{connection_id}/check")
    async def check_connection(connection_id: int, owner: Owner = signed_in):
        await connections.refresh(engine, connection_id)
        return {"connection": connections.one(engine, connection_id)}

    @web.post("/api/connections/{connection_id}/settings")
    async def connection_settings(connection_id: int, body: OwnersBody, owner: Owner = signed_in):
        """Who counts as an owner on this connection: only their comments and labels direct the factory."""
        connections.set_owners(engine, connection_id, body.owners, body.worker)
        return {"connection": connections.one(engine, connection_id)}

    @web.post("/api/connections/{connection_id}/evidence-token")
    async def set_evidence_token(connection_id: int, body: TokenBody, owner: Owner = signed_in):
        """Give a connection a personal access token for uploading evidence. `message` says
        what was checked of it, and what was not. The token is never sent back."""
        checked = await connections.set_upload_token(engine, connection_id, body.token)
        return {"connection": connections.one(engine, connection_id), "message": checked}

    @web.delete("/api/connections/{connection_id}/evidence-token")
    async def remove_evidence_token(connection_id: int, owner: Owner = signed_in):
        connections.clear_upload_token(engine, connection_id)
        return {"connection": connections.one(engine, connection_id)}

    @web.get("/api/connections/{connection_id}/repos")
    async def connection_repos(connection_id: int, owner: Owner = signed_in):
        return {"repos": await connections.repos(engine, connection_id)}

    @web.delete("/api/connections/{connection_id}")
    async def remove_connection(connection_id: int, owner: Owner = signed_in):
        connections.remove(engine, connection_id)
        return {"ok": True}

    # --- the public address, for incoming notifications only -------------------------------------
    # Every one of these answers with the same thing: the address, the one path that must be
    # public, and three checks per connection that can notify.

    @web.get("/api/public-address")
    async def public_address(owner: Owner = signed_in):
        return hooks.view(engine)

    @web.post("/api/public-address")
    async def set_public_address(body: AddressBody, owner: Owner = signed_in):
        """Save the address, or clear it, and check that it leads to this factory."""
        await hooks.save(engine, body.address, owner.name)
        engine.poke()
        return hooks.view(engine)

    @web.post("/api/public-address/check")
    async def check_public_address(owner: Owner = signed_in):
        """Check again that the address leads here, and read again what each code host got back."""
        await hooks.check(engine)
        return hooks.view(engine)

    @web.post("/api/connections/{connection_id}/notifications")
    async def set_up_notifications(connection_id: int, owner: Owner = signed_in):
        """Set the public address and a secret on the connection, then read the host's
        record of its newest deliveries."""
        await hooks.set_up(engine, connection_id)
        return hooks.view(engine)

    @web.post("/api/connections/{connection_id}/notifications/redeliver")
    async def redeliver_notification(connection_id: int, body: RedeliverBody | None = None, owner: Owner = signed_in):
        """Have the host send a delivery again."""
        await hooks.redeliver(engine, connection_id, body.delivery_id if body else None)
        return hooks.view(engine)

    # --- projects and their repositories ---------------------------------------------------------
    # No project is made by hand. Adding a repository makes one, named after it; the owner can
    # rename it, and move another repository into it.

    def _with_setup(conn, project: dict) -> dict:
        """A project with what each of its repositories carries about its setup script and image."""
        for repo in project["repos"]:
            repo["setup"] = images.view(engine, conn, repo["id"])
        return project

    def _project(project_id: int) -> dict:
        with store.read() as conn:
            return {"project": _with_setup(conn, work.project(conn, project_id))}

    @web.get("/api/projects")
    async def list_projects(owner: Owner = signed_in):
        with store.read() as conn:
            return {"projects": [_with_setup(conn, project) for project in work.projects(conn)]}

    @web.post("/api/projects")
    async def add_repositories(body: ReposBody, owner: Owner = signed_in):
        """Add repositories of one connection. A project is made for each, named after it. All of
        them are added, or none: a repository that cannot be added is named in the refusal."""
        names = list(dict.fromkeys(name.strip() for name in body.repos if name.strip()))
        if not 1 <= len(names) <= work.MOST_REPOS:
            message = f"Name 1 to {work.MOST_REPOS} repositories to add, in `repos`. Got {len(names)}."
            raise Refused("bad_request", message)
        connection_id = body.connection_id
        if connection_id is None:
            with store.read() as conn:
                local = conn.execute("SELECT id FROM connections WHERE kind = 'local'").fetchone()
            if local is None:
                raise Refused("no_code_host", NO_CODE_HOST, 409)
            connection_id = local["id"]
        kind = connections.one(engine, connection_id)["kind"]
        if kind == "local":
            await _make_local(names)
        reachable = {repo["name"]: repo for repo in await connections.repos(engine, connection_id)}
        missing = [name for name in names if name not in reachable]
        if missing:
            message = f"This connection cannot reach a repository called {missing[0]}."
            raise Refused("no_such_repo", message, 404)
        with store.write() as conn:
            made = work.add_repos(conn, connection_id, [reachable[name] for name in names], body.issues)
        engine.poke()
        with store.read() as conn:
            return {"projects": [_with_setup(conn, work.project(conn, project_id)) for project_id in made]}

    async def _make_local(names: list[str]) -> None:
        """Development mode: a repository named here that this server does not keep yet is made,
        since nothing else can put one on the stand-in code host."""
        for name in names:
            if work.slug(name, 60) != name:
                message = (
                    f"A repository kept on this server is named in lower-case letters, digits and dashes, such as "
                    f"{work.slug(name, 60)}. Got {name!r}."
                )
                raise Refused("bad_name", message)
        for name in names:
            if not engine.local_host.path(name).exists():
                await engine.local_host.create_repo(name, name)

    @web.delete("/api/projects/{project_id}")
    async def remove_project(project_id: int, owner: Owner = signed_in):
        with store.write() as conn:
            work.remove_project(conn, project_id)
        return {"ok": True}

    @web.get("/api/projects/{project_id}/variables")
    async def list_variables(project_id: int, owner: Owner = signed_in):
        with store.read() as conn:
            work.project(conn, project_id)
            return {"variables": variables.listing(conn, project_id)}

    @web.post("/api/projects/{project_id}/variables")
    async def save_variable(project_id: int, body: VariableBody, owner: Owner = signed_in):
        with store.write() as conn:
            work.project(conn, project_id)
            variables.save(conn, project_id, body.name, body.value, body.replace)
        return {"ok": True}

    @web.delete("/api/projects/{project_id}/variables/{name}")
    async def remove_variable(project_id: int, name: str, owner: Owner = signed_in):
        with store.write() as conn:
            work.project(conn, project_id)
            variables.remove(conn, project_id, name)
        return {"ok": True}

    @web.post("/api/projects/{project_id}/settings")
    async def project_settings(project_id: int, body: ProjectSettingsBody, owner: Owner = signed_in):
        with store.write() as conn:
            work.project_settings(conn, project_id, body.model_dump())
        return _project(project_id)

    @web.post("/api/projects/{project_id}/rename")
    async def rename_project(project_id: int, body: RenameBody, owner: Owner = signed_in):
        with store.write() as conn:
            work.rename_project(conn, project_id, body.name)
        return _project(project_id)

    @web.post("/api/repos/{repo_id}/settings")
    async def repo_settings(repo_id: int, body: RepoIssuesBody, owner: Owner = signed_in):
        """Whether tickets are also taken from this repository's issues."""
        with store.write() as conn:
            project_id = work.repo_settings(conn, repo_id, body.model_dump())
        intake.due_now(engine, repo_id)
        engine.poke()
        return _project(project_id)

    @web.post("/api/repos/{repo_id}/move")
    async def move_repo(repo_id: int, body: MoveBody, owner: Owner = signed_in):
        """Move a repository into another project, with its tickets, their changes and what ran
        after their merges. `moved` says what came of it: the project it left and whether that was
        removed, the safety-floor patterns added to the project it joined, and the machines its
        tickets can no longer use."""
        with store.write() as conn:
            moved = work.move_repo(conn, repo_id, body.project_id)
        engine.poke()
        return _project(body.project_id) | {"moved": moved}

    # --- a repository's setup script and image (`factory.images`) --------------------------------

    def _project_of(repo_id: int) -> dict:
        with store.read() as conn:
            return _project(work.project_repo(conn, repo_id)["project_id"])

    @web.get("/api/repos/{repo_id}/setup-scripts")
    async def setup_scripts(repo_id: int, owner: Owner = signed_in):
        """What the repository's main branch offers as a setup script: shell scripts at likely
        places, `.factory/setup.sh` first. The owner may also type a path that is not offered."""
        return await images.scan(engine, repo_id)

    @web.post("/api/repos/{repo_id}/setup-script")
    async def choose_setup_script(repo_id: int, body: SetupScriptBody, owner: Owner = signed_in):
        """Choose the repository's setup script by its path, or, with no path, say it has none.
        The path must be a file on the main branch. Its image is then built beside the loop."""
        await images.choose(engine, repo_id, body.path, owner.name)
        return _project_of(repo_id)

    @web.post("/api/repos/{repo_id}/rebuild", status_code=202)
    async def rebuild_image(repo_id: int, owner: Owner = signed_in):
        """Build the repository's image again from nothing, for newer versions of the same tools."""
        await images.rebuild(engine, repo_id)
        return _project_of(repo_id)

    @web.post("/api/repos/{repo_id}/prepare")
    async def prepare_repository(repo_id: int, body: PrepareBody | None = None, owner: Owner = signed_in):
        """Make the ticket that has an agent write the repository's setup script. Only for a
        repository that has no script, and no such ticket open."""
        with store.write() as conn:
            ticket_id = images.prepare(conn, repo_id, owner.name, body.start if body else True)
        engine.poke()
        return _view(ticket_id)

    # --- the cleanup (`factory.cleanup`) ---------------------------------------------------------

    @web.get("/api/cleanup")
    async def get_cleanup(owner: Owner = signed_in):
        """The cleanup's settings, whether one is running, what the last one did, and the sizes
        as they were last measured."""
        return cleanup.view(engine)

    @web.post("/api/cleanup", status_code=202)
    async def run_cleanup(owner: Owner = signed_in):
        """Run the cleanup now. It answers at once; `running` is true until it has ended."""
        cleanup.start(engine, owner.name)
        return cleanup.view(engine) | {"running": True}

    @web.post("/api/cleanup/measure")
    async def measure_sizes(owner: Owner = signed_in):
        """Measure the sizes again, now, and remove nothing."""
        await cleanup.measure(engine)
        return cleanup.view(engine)

    # --- tickets --------------------------------------------------------------------------------

    @web.get("/api/repos/{repo_id}/inbox")
    async def issue_inbox(repo_id: int, owner: Owner = signed_in):
        return {"issues": await intake.inbox(engine, repo_id)}

    @web.post("/api/repos/{repo_id}/import")
    async def import_issues(repo_id: int, body: ImportBody, owner: Owner = signed_in):
        return await intake.import_issues(engine, repo_id, body.numbers)

    @web.get("/api/tickets")
    async def list_tickets(kind: str | None = None, owner: Owner = signed_in):
        with store.read() as conn:
            return {"tickets": work.tickets(conn, kind)}

    @web.post("/api/tickets")
    async def add_ticket(body: TicketBody, request: Request, owner: Owner = signed_in):
        kind = _kind(body.kind)
        if kind != "idea" and body.project_id is None:
            raise Refused("bad_request", "The request is missing or has a wrong type for: project_id.")
        with store.write() as conn:
            if kind == "idea" or body.prototype_first:
                modules.require(conn, "ideas")
            ticket_id = work.add_ticket(
                conn,
                body.project_id,
                body.title,
                body.wanted,
                body.done_when,
                owner.name,
                body.start,
                body.approval,
                pick=picks.checked(body.pick, engine.adapters),
                difficulty=body.difficulty,
                routing_agent=body.routing_agent,
                priority=body.priority,
                kind=kind,
                prototype_first=body.prototype_first and kind == "ship",
                repo_id=body.repo_id,
                pictures=body.pictures,
                follow_up_from=body.follow_up_from,
            )
        engine.poke()
        return _view(ticket_id, request)

    @web.get("/api/tickets/{ticket_id}")
    async def get_ticket(ticket_id: int, request: Request, owner: Owner = signed_in):
        return _view(ticket_id, request)

    @web.get("/api/tickets/{ticket_id}/criteria")
    async def list_criteria(ticket_id: int, owner: Owner = signed_in):
        with store.read() as conn:
            conn.execute("BEGIN")
            return criteria.listing(conn, ticket_id)

    @web.post("/api/tickets/{ticket_id}/criteria")
    async def add_criterion(ticket_id: int, body: criteria.Words, owner: Owner = signed_in):
        with store.write() as conn:
            return criteria.write_words(conn, ticket_id, body, owner.name)

    @web.post("/api/tickets/{ticket_id}/criteria/correct")
    async def correct_criterion(ticket_id: int, body: criteria.Correction, owner: Owner = signed_in):
        with store.write() as conn:
            return criteria.write_words(conn, ticket_id, body, owner.name)

    @web.post("/api/tickets/{ticket_id}/criteria/confirm")
    async def confirm_criterion(ticket_id: int, body: criteria.Version, owner: Owner = signed_in):
        with store.write() as conn:
            criteria.confirm(conn, ticket_id, body)
            return {"message": "Criterion confirmed."}

    @web.post("/api/tickets/{ticket_id}/criteria/retire")
    async def retire_criterion(ticket_id: int, body: criteria.Version, owner: Owner = signed_in):
        with store.write() as conn:
            criteria.retire(conn, ticket_id, body)
            return {"message": "Criterion retired."}

    @web.post("/api/tickets/{ticket_id}/criteria/order")
    async def order_criteria(ticket_id: int, body: criteria.Order, owner: Owner = signed_in):
        with store.write() as conn:
            criteria.reorder(conn, ticket_id, body)
            return {"message": "Order saved."}

    @web.post("/api/tickets/{ticket_id}/start")
    async def start_ticket(ticket_id: int, request: Request, owner: Owner = signed_in):
        with store.write() as conn:
            work.start(conn, ticket_id, owner.name)
        engine.poke()
        return _view(ticket_id, request)

    @web.post("/api/tickets/{ticket_id}/retry-verification")
    async def retry_verification(ticket_id: int, body: RetryVerificationBody, owner: Owner = signed_in):
        await delivery.retry_verification(engine, ticket_id, body.commit, body.hold)
        return _view(ticket_id)

    @web.post("/api/tickets/{ticket_id}/approve")
    async def approve_ticket(ticket_id: int, body: ApproveBody, owner: Owner = signed_in):
        """The owner approves the change as they saw it. Only that exact commit is merged."""
        await delivery.approve(engine, ticket_id, body.commit, owner.name)
        return _view(ticket_id)

    @web.post("/api/tickets/{ticket_id}/comments")
    async def add_comment(ticket_id: int, body: CommentBody, request: Request, owner: Owner = signed_in):
        with store.write() as conn:
            work.owner_said(
                conn, ticket_id, owner.name, body.body, body.adjustments, body.preview_id, pictures=body.pictures
            )
        engine.poke()
        return _view(ticket_id, request)

    # --- sessions -------------------------------------------------------------------------------

    @web.get("/api/sessions/{session_id}/events")
    async def session_events(session_id: int, after: int = 0, owner: Owner = signed_in):
        """What the agent did, oldest first. Ask again with `after` set to the last id seen."""
        with store.read() as conn:
            session = conn.execute("SELECT id, state FROM sessions WHERE id = ?", (session_id,)).fetchone()
            if session is None:
                raise Refused("no_such_session", "There is no such session.", 404)
            turns = work.turn_history(conn, session_id)
            rows = conn.execute(
                "SELECT id, turn_id, at, type, data FROM session_events WHERE session_id = ? AND id > ? ORDER BY id",
                (session_id, after),
            ).fetchall()
        events = [
            {"id": r["id"], "at": r["at"], "type": r["type"], **json.loads(r["data"]), "turn_id": r["turn_id"]}
            for r in rows
        ]
        return {"state": session["state"], "events": events, "turns": turns}
