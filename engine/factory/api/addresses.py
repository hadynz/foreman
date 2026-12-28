"""Manage receivers from the Console. Only creation returns a signing key."""

from collections.abc import Callable

from fastapi import Depends, FastAPI, Response
from pydantic import BaseModel

from factory import outbound
from factory.auth import Owner
from factory.store import Store


class AddressBody(BaseModel):
    url: str
    kinds: list[str]


def mount(web: FastAPI, store: Store, require_owner: Callable[..., Owner]) -> None:
    signed_in = Depends(require_owner)

    @web.get("/api/event-addresses")
    def addresses(owner: Owner = signed_in):
        with store.read() as conn:
            return outbound.listing(conn)

    @web.post("/api/event-addresses")
    def add_address(body: AddressBody, response: Response, owner: Owner = signed_in):
        response.headers["Cache-Control"] = "no-store"
        with store.write() as conn:
            return {"secret": outbound.add(conn, body.url, body.kinds)}

    @web.delete("/api/event-addresses/{address_id}")
    def remove_address(address_id: int, owner: Owner = signed_in):
        with store.write() as conn:
            outbound.remove(conn, address_id)
        return {"ok": True}
