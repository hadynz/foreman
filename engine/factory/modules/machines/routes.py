from __future__ import annotations

from fastapi import Depends, FastAPI, Request, Response
from fastapi.responses import FileResponse, PlainTextResponse
from pydantic import BaseModel, SecretStr
from starlette.background import BackgroundTask

from factory import builds, work
from factory.auth import Owner, Refused
from factory.engine import Engine

from . import connect, jobs, join, machines, runtime


class MachineBody(BaseModel):
    """A connected machine. Adding one needs `name` and `os`, and for kind `ssh` also `host` and
    `user`. Changing one takes only what changes."""

    name: str | None = None
    kind: str | None = None  # ssh; in development mode also local, a folder on this server
    host: str | None = None
    port: int | None = None  # 22 unless given
    user: str | None = None
    # Where tickets' folders are made on it, factory-work unless given: inside the machine user's home
    # folder, unless it starts with / (on Windows: unless it is a full path, such as C:/factory-work).
    folder: str | None = None
    os: str | None = None  # linux, macos or windows
    offers: list[str] | None = None  # short lower-case words, such as xcode
    projects: list[int] | None = None  # the ids of the projects whose sessions may use it; none unless given
    notes: str | None = None  # facts about this machine, for the agents that use it
    jobs_at_once: int | None = None  # how many jobs it runs at once; 1 unless given, and never less


class AccessBody(BaseModel):
    allowed: bool


class MachineCheckBody(BaseModel):
    forget_host_key: bool = False  # read the machine's host key afresh and pin that one


class ConfirmBody(BaseModel):
    challenge: str
    fingerprint: str


class InstallBody(BaseModel):
    confirmation: str
    password: SecretStr


class JobBody(BaseModel):
    on: str | None = None  # a machine's name
    needs: list[str] | None = None  # or what a machine must offer
    get: list[str] = []  # files to bring back afterwards
    command: str = ""
    diagnostics: str | None = None  # collect evidence after the command returns, even on failure
    desktop: bool = False  # run it inside the desktop session of the machine's signed-in user


class PictureBody(BaseModel):
    on: str | None = None  # a machine's name
    needs: list[str] | None = None  # or what a machine must offer


class FilesBody(BaseModel):
    paths: list[str] = []  # none means the files the job itself named


def mount(web: FastAPI, engine: Engine, require_owner, session_of) -> None:
    store = engine.store
    signed_in = Depends(require_owner)

    # --- connected machines ---------------------------------------------------------------------

    def _machine(machine_id: int) -> dict:
        found = machines.row(store, machine_id)
        with store.read() as conn:
            return {"machine": machines.view(conn, found)}

    @web.get("/api/machines")
    async def list_machines(owner: Owner = signed_in):
        with store.read() as conn:
            kinds = ["ssh", "local"] if engine.dev else ["ssh"]
            return {"machines": machines.listing(conn), "kinds": kinds, "systems": list(machines.SYSTEMS)}

    @web.get("/api/machines/key")
    async def machines_key(owner: Owner = signed_in):
        """The public half of the factory's own SSH key, and the line to add to a machine."""
        return await machines.key_view(engine)

    @web.post("/api/machines/join")
    async def start_join(body: join.Start, response: Response, owner: Owner = signed_in):
        response.headers["Cache-Control"] = "no-store"
        return join.start(engine, owner, body)

    @web.get("/api/machines/join/{join_id}")
    async def join_status(join_id: str, response: Response, owner: Owner = signed_in):
        response.headers["Cache-Control"] = "no-store"
        return join.status(engine, owner, join_id)

    @web.delete("/api/machines/join/{join_id}")
    async def cancel_join(join_id: str, owner: Owner = signed_in):
        joins = runtime(engine).joins
        pending = joins.get(owner.id)
        if pending and pending.id == join_id:
            if pending.stage == "checking":
                raise Refused("join_busy", "Windows has reported back. Wait for the check to finish.", 409)
            del joins[owner.id]
        return {"ok": True}

    @web.post("/join")
    async def windows_script(request: Request):
        code = bytearray()
        async for part in request.stream():
            code.extend(part)
            if len(code) > 64:
                raise Refused("invalid_join", join.INVALID, 410)
        source = request.client.host if request.client else "unknown"
        text = await join.script(engine, bytes(code), source)
        return PlainTextResponse(text, headers={"Cache-Control": "no-store"})

    @web.post("/join/report")
    async def windows_report(body: join.Report, request: Request):
        source = request.client.host if request.client else "unknown"
        pending = join.redeem(engine, body.token.encode(), source, download=False)
        if body.error:
            pending.update("failed", join.FAILURES.get(body.error, join.FAILURES["setup"]))
        else:
            pending.update("checking", "Trying the reported addresses and verifying the SSH host key.")
            return Response(status_code=204, background=BackgroundTask(join.finish, engine, pending, body))
        return Response(status_code=204)

    @web.post("/api/machines")
    async def add_machine(body: MachineBody, owner: Owner = signed_in):
        return _machine(machines.add(engine, body.model_dump()))

    def secure_owner(request: Request, owner: Owner = signed_in):
        if request.url.scheme != "https":
            raise Refused("https_required", "Open the Console over HTTPS or add the key by hand.", 403)
        return owner

    secure = Depends(secure_owner)

    @web.post("/api/machines/{machine_id}/fingerprint")
    async def fingerprint(machine_id: int, owner: Owner = secure):
        return await connect.fingerprint(engine, machine_id, owner.id)

    @web.post("/api/machines/{machine_id}/confirm")
    async def confirm(machine_id: int, body: ConfirmBody, owner: Owner = secure):
        return {"confirmation": await connect.confirm(engine, machine_id, owner.id, body.challenge, body.fingerprint)}

    @web.post("/api/machines/{machine_id}/install-key")
    async def install_key(machine_id: int, body: InstallBody, owner: Owner = secure):
        await connect.install(engine, machine_id, owner.id, body.confirmation, body.password.get_secret_value())
        return {"ok": True}

    @web.post("/api/machines/{machine_id}/check")
    async def check_machine(machine_id: int, body: MachineCheckBody | None = None, owner: Owner = signed_in):
        """Check a machine by doing what a job needs of it. The answer has each line of the check."""
        await machines.check(engine, machine_id, bool(body and body.forget_host_key))
        return _machine(machine_id)

    @web.get("/api/machines/{machine_id}/screenshot")
    async def machine_screenshot(machine_id: int, owner: Owner = signed_in):
        """The picture of the machine's desktop that its last check took."""
        machines.row(store, machine_id)
        picture = machines.picture_path(engine, machine_id)
        if not picture.is_file():
            raise Refused("no_picture", "This machine's last check took no picture of its desktop.", 404)
        return FileResponse(picture, media_type="image/png", headers={"Cache-Control": "no-store"})

    @web.post("/api/machines/{machine_id}/projects/{project_id}")
    async def project_access(machine_id: int, project_id: int, body: AccessBody, owner: Owner = signed_in):
        """Change this pair only. Another project's grants can change concurrently."""
        with store.write() as conn:
            work.project(conn, project_id)
            if not conn.execute("SELECT 1 FROM machines WHERE id = ?", (machine_id,)).fetchone():
                raise Refused("no_such_machine", "There is no such machine.", 404)
            conn.execute(
                "INSERT OR IGNORE INTO machine_projects (machine_id, project_id) VALUES (?, ?)"
                if body.allowed
                else "DELETE FROM machine_projects WHERE machine_id = ? AND project_id = ?",
                (machine_id, project_id),
            )
        return _machine(machine_id)

    @web.post("/api/machines/{machine_id}/settings")
    async def machine_settings(machine_id: int, body: MachineBody, owner: Owner = signed_in):
        async with machines.lock(engine, machine_id):
            machines.change(engine, machine_id, body.model_dump())
        jobs.pump(engine)  # a machine that now takes more jobs at once may start some
        return _machine(machine_id)

    @web.delete("/api/machines/{machine_id}")
    async def remove_machine(machine_id: int, owner: Owner = signed_in):
        async with machines.lock(engine, machine_id):
            machines.remove(engine, machine_id)
        return {"ok": True}

    # --- builds: jobs on connected machines, and runs of a project's checks ------------------------

    @web.get("/api/builds")
    async def list_builds(
        project_id: int | None = None,
        ticket_id: int | None = None,
        kind: str | None = None,
        state: str | None = None,
        before: int | None = None,
        limit: int = builds.PAGE,
        owner: Owner = signed_in,
    ):
        """Newest first. For the page after, ask again with `before` set to `next_before`."""
        with store.read() as conn:
            return builds.listing(conn, project_id, ticket_id, kind, state, before, limit)

    def _build(build_id: int) -> dict:
        with store.read() as conn:
            build = builds.one(conn, build_id)
        # A job's log is its command's output. A checks run has none here: its link and what failed.
        return {"build": build | {"log": jobs.log_text(engine, build_id) if build["kind"] == "job" else ""}}

    @web.get("/api/builds/{build_id}")
    async def get_build(build_id: int, owner: Owner = signed_in):
        return _build(build_id)

    @web.post("/api/jobs/{job_id}/cancel")
    async def cancel_job(job_id: int, owner: Owner = signed_in):
        await jobs.cancel(engine, job_id, owner.name)
        return _build(job_id)

    # --- steps on a connected machine -----------------------------------------------------------

    @web.get("/session-api/machines")
    async def session_machines(request: Request):
        """The machines open to this session's project, and no other: `factory machines`."""
        session = session_of(request)
        with store.read() as conn:
            project_id = machines.project_of(conn, session)
            keep = ("name", "os", "offers", "jobs_at_once", "notes", "ok", "message", "desktop", "running", "waiting")
            return {"machines": [{k: m[k] for k in keep} for m in machines.listing_for(conn, project_id)]}

    @web.post("/session-api/jobs/check")
    async def check_job(body: JobBody, request: Request):
        """Whether a job would be taken, asked before the working copy is packed and sent."""
        machine, _, _, note = await jobs.check(engine, session_of(request), body.model_dump())
        return {"machine": machine["name"], "largest_copy": jobs.LARGEST_COPY, "note": note}

    @web.post("/session-api/desktop/screenshot")
    async def desktop_screenshot(body: PictureBody, request: Request):
        """A picture of a machine's desktop as it is now, as a PNG. It waits for no job."""
        machine, picture, words = await jobs.picture(engine, session_of(request), body.model_dump())
        told = {"X-Factory-Machine": machine["name"], "X-Factory-Note": words}
        return Response(picture, media_type="image/png", headers=told)

    @web.post("/session-api/jobs")
    async def add_job(request: Request):
        """A job: one line of JSON (as for the check above), then the working copy as a tar
        archive, streamed and never held whole."""
        job = await jobs.submit(engine, session_of(request), request.stream())
        return {"job": job, "message": f"{job['key']} is queued for {job['machine']}."}

    @web.get("/session-api/jobs/{key}")
    async def show_job(key: str, request: Request):
        job = jobs.of_session(store, session_of(request), key)
        return {"job": jobs.view(engine, job["id"], tail=True)}

    @web.get("/session-api/jobs/{key}/follow")
    async def follow_job(key: str, request: Request, after: int = 0, seen: str = "", wait: float = 0):
        """A job's output from byte `after`, answered once there is some, or the job is no longer
        in the state the caller saw, or `wait` seconds have passed (15 at most: ask again)."""
        session = session_of(request)
        job = jobs.of_session(store, session, key)
        return await jobs.follow(engine, session, job["id"], max(0, after), seen, wait)

    @web.post("/session-api/jobs/{key}/files")
    async def job_files(key: str, body: FilesBody, request: Request):
        """Files from the ticket's folder on the job's machine, as a tar archive."""
        job = jobs.of_session(store, session_of(request), key)
        packed = await jobs.files(engine, job, body.paths)
        return FileResponse(packed, media_type="application/x-tar", background=BackgroundTask(packed.unlink, True))

    @web.post("/session-api/jobs/{key}/cancel")
    async def cancel_session_job(key: str, request: Request):
        session = session_of(request)
        job = jobs.of_session(store, session, key)
        await jobs.cancel(engine, job["id"], "the agent")
        return {"job": jobs.view(engine, job["id"]), "message": f"{jobs.key_of(job['id'])} is cancelled."}
