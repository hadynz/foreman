"""Signed events. A write holds a snapshot of the public fields and an address id, never a key.

The notification body may quote a question, a build log or an error. Only a fixed sentence
leaves with the ticket's own details. What the owner previews uses the same field list.
"""

from __future__ import annotations

import asyncio
import hmac
import json
import secrets
import sqlite3
from typing import TYPE_CHECKING

from httpx import URL, AsyncClient, InvalidURL

from factory import notify, outbox
from factory.auth import Refused
from factory.store import Store, now

if TYPE_CHECKING:
    from factory.engine import Engine

KINDS = {**notify.KINDS, "ticket_state": "A ticket changed state"}
WRITE = "event"


def _body(kind: str, at: str, path: str, ticket: sqlite3.Row | dict | None, repo: sqlite3.Row | dict | None) -> dict:
    return {
        "kind": kind,
        "at": at,
        "key": ticket["key"] if ticket else None,
        "title": ticket["title"] if ticket else None,
        "project": repo["project"] if repo else None,
        "repository": repo["repository"] if repo else None,
        "state": ticket["state"] if ticket else None,
        "sentence": KINDS[kind],
        "path": path,
    }


def previews() -> dict[str, dict]:
    repo = {"project": "Garden", "repository": "garden/calendar"}
    states = {
        "approval": "approval", "merged": "done", "after_merge": "done", "question": "needs_owner",
        "verification": "checks", "stopped": "needs_owner", "review": "done",
    }
    examples = {}
    for kind in KINDS:
        if kind == "update":
            examples[kind] = _body(kind, "2026-12-21T14:30:00Z", notify.UPDATE_LINK, None, None)
            continue
        ticket = {"key": "T-42", "title": "Show the next watering day", "state": states.get(kind, "working")}
        if kind == "review":
            ticket.update(key="R-42", title="Run review, 2026-12-21")
        path = "/setup/projects/3" if kind == "image" else "/tickets/42"
        examples[kind] = _body(kind, "2026-12-21T14:30:00Z", path, None if kind == "image" else ticket, repo)
    return examples


def listing(conn: sqlite3.Connection) -> dict:
    rows = conn.execute("SELECT id, url, kinds, last_at, last_outcome FROM event_addresses ORDER BY id")
    return {
        "addresses": [{**row, "kinds": json.loads(row["kinds"])} for row in rows],
        "kinds": KINDS,
        "previews": previews(),
    }


def add(conn: sqlite3.Connection, url: str, kinds: list[str]) -> str:
    """Give a new address its own signing key. Only this reply includes the key."""
    try:
        address = URL(url.strip())
        host = address.host
        if not host or "%" in host or "\\" in host or (address.port is not None and not 1 <= address.port <= 65535):
            raise ValueError
    except (InvalidURL, ValueError):
        raise Refused("bad_address", "Enter a valid https address.") from None
    local = address.scheme == "http" and host in ("127.0.0.1", "localhost", "::1")
    if address.userinfo or "#" in url or (address.scheme != "https" and not local):
        raise Refused("bad_address", "Use https (or http on this machine), without a login or a # fragment.")
    if not kinds or any(kind not in KINDS for kind in kinds):
        raise Refused("bad_kind", "Choose one or more of the listed events.")
    secret = secrets.token_urlsafe(32)
    saved = conn.execute(
        "INSERT INTO event_addresses (url, kinds, secret) VALUES (?, ?, ?) ON CONFLICT (url) DO NOTHING",
        (str(address), json.dumps(list(dict.fromkeys(kinds))), secret),
    )
    if not saved.rowcount:
        raise Refused("duplicate_address", "This address already receives events. Remove it first to replace it.", 409)
    return secret


def remove(conn: sqlite3.Connection, address_id: int) -> None:
    if not conn.execute("DELETE FROM event_addresses WHERE id = ?", (address_id,)).rowcount:
        raise Refused("no_address", "There is no such event address.", 404)


def enqueue(conn: sqlite3.Connection, kind: str, at: str, ticket_id: int | None, *, repo_id: int | None = None) -> None:
    """Called in the transaction that records a notification or a move to another ticket state."""
    addresses = conn.execute(
        "SELECT id FROM event_addresses WHERE ? IN (SELECT value FROM json_each(kinds))", (kind,)
    ).fetchall()
    if not addresses:
        return
    ticket = None
    if ticket_id is not None:
        ticket = conn.execute("SELECT key, title, state, repo_id FROM tickets WHERE id = ?", (ticket_id,)).fetchone()
        repo_id = ticket["repo_id"]
    repo = conn.execute(
        "SELECT p.name AS project, r.host_ref AS repository, p.id FROM repos r "
        "JOIN projects p ON p.id = r.project_id WHERE r.id = ?",
        (repo_id,),
    ).fetchone()
    # Only paths we build here. Neither a notification's free text nor an absolute address can escape.
    path = f"/tickets/{ticket_id}" if ticket else f"/setup/projects/{repo['id']}" if repo else "/"
    if kind == "update":
        path = notify.UPDATE_LINK
    body = _body(kind, at, path, ticket, repo)
    event_id = secrets.token_hex(16)
    for row in addresses:
        payload = {"address_id": row["id"], "body": body}
        outbox.enqueue(conn, WRITE, payload, f"event:{event_id}:{row['id']}")


async def send(store: Store, payload: dict) -> None:
    """Read the key at send time. Removing an address also cancels its pending retries."""
    address_id = payload["address_id"]
    with store.read() as conn:
        address = conn.execute("SELECT url, secret FROM event_addresses WHERE id = ?", (address_id,)).fetchone()
    if not address:
        raise outbox.Drop("The event address was removed.")
    body = json.dumps(payload["body"], separators=(",", ":")).encode()
    signature = hmac.digest(address["secret"].encode(), body, "sha256").hex()
    headers = {"Content-Type": "application/json", "X-Foreman-Signature": f"sha256={signature}"}
    try:
        async with asyncio.timeout(10), AsyncClient(follow_redirects=False) as client:
            # Never read or store an untrusted response body, even on error.
            async with client.stream("POST", address["url"], headers=headers, content=body) as response:
                ok = response.is_success
                outcome = f"{'Delivered' if ok else 'Failed'} (HTTP {response.status_code})."
    except Exception as problem:  # noqa: BLE001 - even transport setup errors may quote sensitive addresses
        ok = False
        outcome = f"Could not deliver the event ({type(problem).__name__})."
    with store.write() as conn:
        conn.execute(
            "UPDATE event_addresses SET last_at = ?, last_outcome = ? WHERE id = ?", (now(), outcome, address_id)
        )
    if not ok:
        raise RuntimeError(outcome)


async def due(engine: Engine) -> None:
    """At most one delivery pass, beside the Engine loop. The outbox owns retry timing."""
    if WRITE in engine.busy:
        return
    engine.busy.add(WRITE)
    try:
        await outbox.send_due(engine.store, engine.handlers, only=(WRITE,))
    finally:
        engine.busy.discard(WRITE)
