from __future__ import annotations

from fastapi import Depends, FastAPI, Request
from pydantic import BaseModel

from factory.auth import Owner
from factory.engine import Engine

from . import web_push


class DeviceBody(BaseModel):
    subscription: dict
    label: str = ""


class EndpointBody(BaseModel):
    endpoint: str


def mount(web: FastAPI, engine: Engine, require_owner, session_of) -> None:
    store = engine.store
    signed_in = Depends(require_owner)

    @web.get("/api/push/key")
    async def push_key(owner: Owner = signed_in):
        with store.write() as conn:
            return {"key": web_push.keys(conn)[1]}

    @web.get("/api/push/devices")
    async def push_devices(owner: Owner = signed_in):
        with store.read() as conn:
            return {"devices": web_push.devices(conn)}

    @web.post("/api/push/devices")
    async def add_push_device(body: DeviceBody, request: Request, owner: Owner = signed_in):
        with store.write() as conn:
            web_push.add_device(conn, owner.id, body.subscription, body.label)
            # Push services want a way to reach whoever sends: this Console's own address, when it is https.
            origin = request.headers.get("origin", "")
            if origin.startswith("https://"):
                conn.execute(
                    "INSERT INTO meta (key, value) VALUES ('push_contact', ?) "
                    "ON CONFLICT (key) DO UPDATE SET value = excluded.value",
                    (origin,),
                )
        return {"ok": True}

    @web.post("/api/push/devices/remove")
    async def remove_push_device(body: EndpointBody, owner: Owner = signed_in):
        with store.write() as conn:
            web_push.remove_device(conn, body.endpoint)
        return {"ok": True}

    @web.post("/api/push/test")
    async def test_push(owner: Owner = signed_in):
        outcome = await web_push.send_test(store)
        return {"sent": outcome.sent, "failed": outcome.failed, "expired": outcome.expired}
