"""Owner-only GitHub App creation and callback routes."""

from collections.abc import Callable
from urllib.parse import quote

from fastapi import Depends, FastAPI
from fastapi.responses import RedirectResponse
from pydantic import BaseModel

from factory import connections
from factory.auth import Owner, Refused
from factory.engine import Engine

from . import connection


class OriginBody(BaseModel):
    origin: str
    notifications: bool = True  # describe the App already subscribed to the events the factory uses


class PasteBody(BaseModel):
    app_id: str  # the id GitHub gave the GitHub App
    private_key: str


def mount(web: FastAPI, engine: Engine, require_owner: Callable[..., Owner], session_of) -> None:
    signed_in = Depends(require_owner)

    @web.post("/api/connections/github/start")
    async def github_start(body: OriginBody, owner: Owner = signed_in):
        return connection.github_start(engine, body.origin, body.notifications)

    @web.get("/api/connections/github/callback")
    async def github_callback(code: str = "", state: str = "", owner: Owner = signed_in):
        """Where GitHub sends the owner's browser after creating the App. It goes on to the Console's
        Connections page, which says how it went."""
        try:
            await connection.github_finish(engine, code, state)
        except Exception as problem:  # noqa: BLE001 - the owner is mid-navigation: show them what happened
            words = problem.message if isinstance(problem, Refused) else f"{type(problem).__name__}: {problem}"
            return RedirectResponse(f"/setup/connections?error={quote(words)}", status_code=303)
        return RedirectResponse("/setup/connections?created=1", status_code=303)

    @web.post("/api/connections/github/paste")
    async def github_paste(body: PasteBody, owner: Owner = signed_in):
        connection_id = await connection.github_paste(engine, body.app_id, body.private_key)
        return {"connection": connections.one(engine, connection_id)}
