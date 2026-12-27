"""Module controls and route boundaries, including the session API and public prototype files."""

from collections.abc import Callable

from fastapi import Depends, FastAPI, Request
from pydantic import BaseModel, StrictBool

from factory import modules
from factory.auth import Owner
from factory.engine import Engine
from factory.store import Store


class Switch(BaseModel):
    enabled: StrictBool


def check(store: Store, request: Request) -> None:
    route = request.scope["route"].path
    name = modules.route_module(route)
    ticket_id = request.path_params.get("ticket_id")
    choice_id = request.path_params.get("choice_id")
    if not (name or ticket_id or choice_id):
        return
    with store.read() as conn:
        if name:
            modules.require(conn, name, 409 if route.startswith("/session-api/") else 404)
        if ticket_id or choice_id:
            ticket = conn.execute(
                "SELECT kind FROM tickets WHERE id = ?"
                if ticket_id
                else "SELECT t.kind FROM tickets t JOIN choices c ON c.ticket_id = t.id WHERE c.id = ?",
                (ticket_id or choice_id,),
            ).fetchone()
            if ticket and (owner := modules.TICKETS.get(ticket["kind"])):
                modules.require(conn, owner, 404)


def mount(web: FastAPI, engine: Engine, require_owner: Callable[..., Owner]) -> None:
    signed_in = Depends(require_owner)

    @web.get("/api/modules")
    async def listed(owner: Owner = signed_in):
        return modules.listing(engine)

    @web.post("/api/modules/{name}")
    async def toggle(name: str, body: Switch, owner: Owner = signed_in):
        item = engine.modules.get(name)
        if item and item.before_switch:
            item.before_switch(engine, body.enabled)
        with engine.store.write() as conn:
            modules.change(conn, name, body.enabled, catalog=engine.modules)
        if item and item.switched:
            await item.switched(engine, body.enabled)
        engine.poke()
        return modules.listing(engine)
