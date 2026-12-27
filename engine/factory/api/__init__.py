"""The Engine's web side: the routes the Console calls, and the built Console itself.

Rules that hold for every route under /api:
- Scripts can use an API token for a few ticket and record routes (factory.tokens).
- `/api/stream` stays open and sends hints of what changed (`factory.stream`). It needs the same
  sign-in cookie as the other owner-only routes.
- A browser changing something with its cookie must carry the header `X-Factory-Request`, and if the browser
  says where it came from (`Origin`), that must be this Console. Another web page can do neither, so
  it cannot act for a signed-in owner.
- A refusal is JSON: {"error": {"code": ..., "message": ...}}; the message says what would pass.

One path lies outside /api and needs no sign-in: `/hooks/`, where incoming notifications arrive
(`factory.api.incoming`). It is the only path that may be made public.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from contextlib import asynccontextmanager
from importlib import import_module
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import Depends, FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel
from starlette.datastructures import Headers
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.types import ASGIApp, Receive, Scope, Send

from factory import __version__, auth, hooks, intake, modules, tokens
from factory.api import addresses, module_routes
from factory.api import console as console_routes
from factory.api import incoming as incoming_routes
from factory.api import session as session_routes
from factory.auth import Owner, Refused
from factory.engine import Engine
from factory.readiness import Facts, readiness, ready_to_ship
from factory.store import Store
from factory.stream import HintStream

COOKIE = "factory_session"
REQUEST_HEADER = "x-factory-request"
CHANGING = {"POST", "PUT", "PATCH", "DELETE"}


class ClaimBody(BaseModel):
    code: str
    name: str
    password: str


class SignInBody(BaseModel):
    name: str
    password: str


def _error(status: int, code: str, message: str) -> JSONResponse:
    return JSONResponse({"error": {"code": code, "message": message}}, status_code=status)


class FromTheConsole:
    """A request that changes something under /api must come from this Console.

    Plain ASGI, not Starlette's `BaseHTTPMiddleware`: that one puts its own `receive` between the
    server and the route, and a route behind it cannot tell that the browser has gone. The stream
    of hints has to."""

    def __init__(self, inner: ASGIApp) -> None:
        self.inner = inner

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and scope["path"].startswith("/api/") and scope["method"] in CHANGING:
            headers = Headers(scope=scope)
            refusal = None
            if REQUEST_HEADER not in headers and "authorization" not in headers:
                refusal = "A browser changing something with its cookie must carry the X-Factory-Request header."
            elif headers.get("origin") and urlsplit(headers["origin"]).netloc != headers.get("host", ""):
                refusal = "This request came from another web page, so it was refused."
            if refusal:
                await _error(403, "not_from_console", refusal)(scope, receive, send)
                return
        await self.inner(scope, receive, send)


def create_app(
    store: Store,
    static_dir: Path | None = None,
    announce_code: Callable[[str], None] = lambda code: None,
    engine: Engine | None = None,
) -> FastAPI:
    if engine is None:
        engine = Engine(store, store.path.parent)
        engine.prepare()

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        """While the server runs, so does the Engine's loop."""
        engine.hints.open()
        loop = asyncio.create_task(engine.run_forever())
        try:
            yield
        finally:
            engine.hints.close()  # open streams end here, if the server has not ended them already
            running = [loop, *engine.tasks.values(), *engine.beside]
            for runtime in engine.module_state.values():
                running.extend(runtime.tasks.values())
            for task in running:
                task.cancel()
            await asyncio.gather(*running, return_exceptions=True)

    async def check_token(request: Request) -> Owner | None:
        # Cover even sign-out and setup. An Authorization header never falls back to a cookie.
        # The session API outside /api has a different bearer key, good for just one turn.
        route = request.scope["route"].path
        headers = request.headers.getlist("authorization")
        if headers and route.startswith("/api/"):
            return await asyncio.to_thread(tokens.authorize, store, headers, request.method, route)
        return None

    async def check_module(request: Request) -> None:
        if not request.scope["route"].path.startswith("/api/"):
            module_routes.check(store, request)

    token_access = Depends(check_token)
    web = FastAPI(
        title="factory", docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan,
        dependencies=[token_access, Depends(check_module)],
    )
    attempts = auth.Attempts()

    # --- rules for every request ----------------------------------------------------------------

    web.add_middleware(FromTheConsole)

    @web.exception_handler(Refused)
    async def refused(_: Request, exc: Refused):
        return _error(exc.status, exc.code, exc.message)

    @web.exception_handler(RequestValidationError)
    async def bad_request(_: Request, exc: RequestValidationError):
        fields = ", ".join(sorted({str(e["loc"][-1]) for e in exc.errors()}))
        return _error(400, "bad_request", f"The request is missing or has a wrong type for: {fields}.")

    @web.exception_handler(StarletteHTTPException)
    async def http_error(_: Request, exc: StarletteHTTPException):
        code = "not_found" if exc.status_code == 404 else "http_error"
        return _error(exc.status_code, code, str(exc.detail))

    def require_owner(request: Request, script: Owner | None = token_access) -> Owner:
        owner = script or auth.owner_for(store, request.cookies.get(COOKIE))
        if owner is None:
            raise Refused("not_signed_in", "Sign in to use this.", 401)
        module_routes.check(store, request)
        return owner

    def _signed_in(request: Request, response: Response, token: str) -> None:
        response.set_cookie(
            COOKIE,
            token,
            max_age=auth.SIGN_IN_DAYS * 24 * 3600,
            httponly=True,
            samesite="lax",
            secure=request.url.scheme == "https",
            path="/",
        )

    # --- open routes ----------------------------------------------------------------------------

    @web.get("/api/health")
    def health():
        # `build` is the version that runs (`factory.version`): a page that waits for an update reads it here.
        return {
            "status": "ok",
            "version": __version__,
            "schema": store.schema_version(),
            "build": engine.versions.build,
        }

    @web.get("/api/setup")
    def setup():
        with store.read() as conn:
            return {"claimed": auth.is_claimed(conn)}

    @web.post("/api/setup/claim")
    def claim(body: ClaimBody, request: Request, response: Response):
        try:
            owner, token, _ = auth.claim(store, body.code, body.name, body.password)
        except Refused as refusal:
            new_code = getattr(refusal, "new_code", None)
            if new_code:
                announce_code(new_code)
            raise
        _signed_in(request, response, token)
        return {"owner": {"name": owner.name}}

    @web.post("/api/sign-in")
    def sign_in(body: SignInBody, request: Request, response: Response):
        owner, token = auth.sign_in(store, attempts, body.name, body.password)
        _signed_in(request, response, token)
        return {"owner": {"name": owner.name}}

    @web.post("/api/sign-out")
    def sign_out(request: Request, response: Response):
        auth.sign_out(store, request.cookies.get(COOKIE))
        response.delete_cookie(COOKIE, path="/")
        return {"ok": True}

    # --- routes for a signed-in owner -----------------------------------------------------------

    @web.get("/api/me")
    def me(owner: Owner = Depends(require_owner)):  # noqa: B008
        return {"owner": {"name": owner.name}}

    @web.get("/api/readiness")
    def get_readiness(owner: Owner = Depends(require_owner)):  # noqa: B008
        with store.read() as conn:
            answering = conn.execute("SELECT agent FROM accounts WHERE last_check_ok = 1").fetchall()
            facts = Facts(
                owner_claimed=auth.is_claimed(conn),
                accounts_answering=sum(1 for a in answering if a["agent"] in engine.adapters),
                projects_on_a_code_host=conn.execute(  # the ideas repository is not a project
                    "SELECT count(*) FROM active_projects a WHERE EXISTS "
                    "(SELECT 1 FROM repos r WHERE r.project_id = a.id)"
                ).fetchone()[0],
                outside_ticket_sources=len(intake.active_sources(conn)),
                # A public address is set, it leads here, and a code host gets through to it.
                reachable_from_outside=hooks.reachable(conn),
                sessions_cannot_run=engine.agents.refusal("") or "",  # for any agent but the fake one
                fake_agent="fake" in engine.adapters,
                browser_cannot_run=engine.agents.browser_refusal() if modules.enabled(conn, "browser") else "",
            )
        items = readiness(facts)
        return {"ready": ready_to_ship(items), "items": [item.as_dict() for item in items]}

    @web.get("/api/stream")
    async def stream(request: Request, after: int | None = None, owner: Owner = Depends(require_owner)):  # noqa: B008
        """Hints of what changed, as server-sent events, for as long as the page stays open. A
        page that reconnects says the last number it saw: the browser does, in `Last-Event-ID`,
        and a page that opens a new stream itself may say it as `?after=`."""
        said = request.headers.get("last-event-id", "")
        last = int(said) if said.isascii() and said.isdigit() else after
        return HintStream(engine.hints, owner.id, last)

    module_routes.mount(web, engine, require_owner)
    addresses.mount(web, store, require_owner)
    console_routes.mount(web, engine, require_owner)
    session_of = session_routes.mount(web, engine)
    for item in modules.PACKAGES:
        if item.routes:
            routes = import_module(f"factory.modules.{item.name}.routes")
            first = len(web.routes)
            routes.mount(web, engine, require_owner, session_of)
            for route in web.routes[first:]:
                if modules.route_module(route.path) != item.name:
                    raise ValueError(f"{item.name} did not declare its route {route.path}")
    incoming_routes.mount(web, engine)

    @web.api_route("/api/{rest:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE"])
    def no_such_route(rest: str):
        return _error(404, "not_found", f"There is no /api/{rest}.")

    @web.api_route("/session-api/{rest:path}", methods=["GET", "POST"])
    def no_such_command(rest: str):
        return _error(404, "not_found", "There is no such session command.")

    # --- the built Console ----------------------------------------------------------------------

    if static_dir is not None:
        root = static_dir.resolve()
        index = root / "index.html"

        @web.get("/{path:path}")
        def console(path: str):
            # Never turn a missing session command or expired prototype into a successful HTML response.
            if path.startswith(("previews/", "gate/")):
                return _error(404, "not_found", "There is no such route.")
            file = (root / path).resolve()
            if path and file.is_file() and file.is_relative_to(root):
                return FileResponse(file)
            if "." in path.rsplit("/", 1)[-1]:  # a file that isn't there, not a page of the Console
                return _error(404, "not_found", f"There is no /{path}.")
            return FileResponse(index, headers={"Cache-Control": "no-cache"})

    return web
