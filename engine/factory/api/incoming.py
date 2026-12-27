"""The one path that may be public: `/hooks/`. Incoming notifications arrive here.

Nothing under it needs a sign-in cookie, so everything under it is one of three things: a delivery
whose signature is checked, the self-test the Engine sends itself, or nothing. A refusal never
says why. See `factory.hooks`.
"""

from __future__ import annotations

import json

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from factory import hooks
from factory.engine import Engine

EVERY_METHOD = ["GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"]


def _answer(status: int, code: str, message: str) -> JSONResponse:
    return JSONResponse({"error": {"code": code, "message": message}}, status_code=status)


async def _body(request: Request, most: int) -> bytes | None:
    """The request's body, or None when it is larger than `most`. It is never read past that."""
    declared = request.headers.get("content-length", "")
    if declared.isdigit() and int(declared) > most:
        return None
    got = bytearray()
    async for piece in request.stream():
        got += piece
        if len(got) > most:
            return None
    return bytes(got)


def mount(web: FastAPI, engine: Engine) -> None:
    def nothing() -> JSONResponse:
        return _answer(404, "not_found", "There is nothing here.")

    @web.post(hooks.SELF_TEST)
    async def self_test(request: Request):
        """The Engine's own call to its public address, come back in at the front door. A value
        the Engine did not send out just now finds nothing here."""
        body = await _body(request, 1024)
        try:
            value = json.loads(body or b"")["value"]
        except (ValueError, KeyError, TypeError):
            value = None
        proof = hooks.seen(engine, value)
        if proof is None:
            return nothing()
        return {"proof": proof}

    @web.post(hooks.PREFIX + "/{kind}/{connection_id}")
    async def delivery(kind: str, connection_id: str, request: Request):
        """One notification from a ticket source or a code host. It is checked, recorded and
        answered at once; what it points at is looked at afterwards, by the timers' own code."""
        body = await _body(request, hooks.MOST_BODY)
        if body is None:
            return _answer(413, "too_large", "This delivery is too large to take.")
        headers = {name.lower(): value for name, value in request.headers.items()}
        number = int(connection_id) if connection_id.isascii() and connection_id.isdigit() else -1
        if hooks.receive(engine, kind, number, headers, body) is None:
            return _answer(401, "refused", "This delivery was refused.")
        return JSONResponse({"ok": True}, status_code=202)

    @web.api_route(hooks.PREFIX, methods=EVERY_METHOD)
    @web.api_route(hooks.PREFIX + "/{rest:path}", methods=EVERY_METHOD)
    async def nothing_else(rest: str = ""):
        """Nothing else is reachable under the public path: not the Console, not its files."""
        return nothing()
