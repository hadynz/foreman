from __future__ import annotations

from fastapi import FastAPI, Request
from pydantic import BaseModel

from factory.engine import Engine

from . import browser


class ShotBody(BaseModel):
    address: str = ""
    size: str | None = None  # phone, tablet or desktop, or a width and height such as 1280x720
    full_page: bool = False
    wait_until: str | None = None
    wait_for: str | None = None  # a selector to wait for once the page is open


class RecordBody(BaseModel):
    steps: list[str] = []  # each as it is typed: `click #save`
    size: str | None = None


def mount(web: FastAPI, engine: Engine, require_owner, session_of) -> None:
    # --- the evidence browser ---------------------------------------------------------------------
    # Each answers with what the browser made, in base64: the `factory` command writes the file,
    # in the session's own container. The Engine never writes to a path an agent named.

    @web.post("/session-api/browser/screenshot")
    async def browser_screenshot(body: ShotBody, request: Request):
        """A picture of a web page the session is serving: `factory screenshot`."""
        return await browser.screenshot(engine, session_of(request), body.model_dump())

    @web.post("/session-api/browser/record")
    async def browser_record(body: RecordBody, request: Request):
        """A recording of a few steps through it: `factory record`."""
        return await browser.record(engine, session_of(request), body.model_dump())

    @web.post("/session-api/browser/address")
    async def browser_address(request: Request):
        """Where the session's own test script finds a browser to drive: `factory browser`."""
        return await browser.address(engine, session_of(request))
