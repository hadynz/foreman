"""A script gets a name in the ticket's history and a small part of the Console API.

The allowlists use the route template FastAPI matched, never a prefix of the URL someone sent.
Any new route is for the signed-in owner alone until it is listed here.
"""

from __future__ import annotations

import hashlib
import secrets
import sqlite3

from factory.auth import Owner, Refused
from factory.store import Store, now

READ = frozenset(
    {
        "/api/tickets",
        "/api/tickets/{ticket_id}",
        "/api/projects",
        "/api/overview",
        "/api/activity",
        "/api/cost",
        "/api/after-merge",
    }
)
WRITE = frozenset(
    {
        "/api/tickets",
        "/api/tickets/{ticket_id}/edit",
        "/api/tickets/{ticket_id}/comments",
        "/api/tickets/{ticket_id}/start",
        "/api/tickets/{ticket_id}/close",
        "/api/choices/{choice_id}",
        "/api/rounds/{round_id}/answer",
    }
)


def _digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def issue(conn: sqlite3.Connection, owner_id: int, name: str, scope: str) -> str:
    name = " ".join(name.split())
    if not 1 <= len(name) <= 80:
        raise Refused("bad_name", "Give this API token a name of 1 to 80 characters.")
    if scope not in ("read", "write"):
        raise Refused("bad_scope", "Choose read or read and write tickets.")
    token = "foreman_" + secrets.token_urlsafe(32)
    conn.execute(
        "INSERT INTO api_tokens (owner_id, name, scope, digest, created_at) VALUES (?, ?, ?, ?, ?)",
        (owner_id, name, scope, _digest(token), now()),
    )
    return token


def listing(conn: sqlite3.Connection, owner_id: int) -> list[dict]:
    return [
        dict(row)
        for row in conn.execute(
            "SELECT id, name, scope, created_at, last_used_at FROM api_tokens WHERE owner_id = ? ORDER BY id",
            (owner_id,),
        )
    ]


def remove(conn: sqlite3.Connection, owner_id: int, token_id: int) -> None:
    removed = conn.execute("DELETE FROM api_tokens WHERE owner_id = ? AND id = ?", (owner_id, token_id))
    if not removed.rowcount:
        raise Refused("no_such_token", "There is no such API token.", 404)


def authorize(store: Store, headers: list[str], method: str, route: str) -> Owner:
    """Check a single bearer credential. Only a permitted call counts as a use."""
    scheme, _, token = headers[0].partition(" ")
    invalid = Refused("bad_token", "Supply a valid API token as Authorization: Bearer <token>.", 401)
    if len(headers) != 1 or scheme.lower() != "bearer" or not token:
        raise invalid
    with store.write() as conn:
        row = conn.execute(
            "SELECT id, owner_id, name, scope FROM api_tokens WHERE digest = ?", (_digest(token),)
        ).fetchone()
        if row is None:
            raise invalid
        read = method == "GET" and route in READ
        write = method == "POST" and route in WRITE and row["scope"] == "write"
        if not (read or write):
            raise Refused("token_forbidden", "This API token does not allow that request.", 403)
        conn.execute("UPDATE api_tokens SET last_used_at = ? WHERE id = ?", (now(), row["id"]))
        return Owner(row["owner_id"], f"API token ({row['name']})")
