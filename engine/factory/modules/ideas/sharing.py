"""Owner-only prototype index and explicit sharing. Never publish the internal file token."""

from __future__ import annotations

import hashlib
import re
import secrets
import sqlite3
import tempfile
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import FastAPI, Response
from pydantic import BaseModel

from factory import designs, intake, modules, work
from factory.auth import Owner, Refused
from factory.connectors.base import UploadHost
from factory.engine import Engine

from . import previews, runtime


class Address(BaseModel):
    address: str


def _address(conn):
    row = conn.execute("SELECT value FROM meta WHERE key='prototype_console'").fetchone()
    return row[0] if row else ""


def _origin(value: str) -> str:
    value = value.strip()
    if not value:
        return ""
    try:
        url = urlsplit(value)
        if (
            re.fullmatch(r"https?://(?:[a-zA-Z0-9.-]+|\[[0-9a-fA-F:]+\])(?::[0-9]+)?/?", value)
            and url.hostname
            and url.port != 0
        ):
            return value.removesuffix("/")
    except ValueError:
        pass
    raise Refused("bad_address", "Use the Console address with http or https, without a path or credentials.")


def private_link(conn: sqlite3.Connection, preview_id: int) -> str | None:
    base = _address(conn)
    if not base or not modules.enabled(conn, "ideas"):
        return None
    row = conn.execute(
        "SELECT t.id, t.kind FROM previews p JOIN tickets t ON p.ticket_id=t.id WHERE p.id=?", (preview_id,)
    ).fetchone()
    if not row:
        return None
    page = "ideas" if row["kind"] == "idea" else "tickets"
    return f"{base}/{page}/{row['id']}?prototype={preview_id}"


def _digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


def resolve(conn, token):
    if not token.startswith("share."):
        return token
    row = conn.execute("SELECT path FROM previews WHERE share_hash=?", (_digest(token),)).fetchone()
    return row[0] if row else ""


def _one(conn, preview_id):
    row = conn.execute(
        "SELECT p.*, t.kind, t.issue, t.issue_seen, t.repo_id, r.connection_id FROM previews p "
        "JOIN tickets t ON t.id=p.ticket_id LEFT JOIN repos r ON r.id=t.repo_id WHERE p.id=?",
        (preview_id,),
    ).fetchone()
    if not row:
        raise Refused("missing_preview", "No such prototype.", 404)
    return row


def _items(conn):
    rows = conn.execute(
        "SELECT p.id, p.ticket_id, p.rev, p.title, p.created_at, p.description, p.has_thumbnail, p.selected, "
        "p.share_hash IS NOT NULL AS shared, p.snapshot_comment IS NOT NULL AS posted, "
        "t.title AS ticket_title, t.kind, t.state, t.key, t.issue, t.url AS issue_url, "
        "a.name AS project, r.host_ref AS repo, c.author AS feedback_author, substr(c.body,1,500) AS feedback, "
        "(SELECT url FROM changes WHERE ticket_id=t.id AND url!='' ORDER BY id DESC LIMIT 1) AS change_url "
        "FROM previews p JOIN tickets t ON t.id=p.ticket_id JOIN projects a ON a.id=t.project_id "
        "LEFT JOIN repos r ON r.id=t.repo_id "
        "LEFT JOIN ticket_comments c ON c.id=(SELECT max(id) FROM ticket_comments "
        "WHERE preview_id=p.id AND who='owner') ORDER BY p.id DESC"
    )
    return [dict(row) for row in rows]


def _thumbnail(engine, conn, item):
    image = previews.thumbnail(conn, runtime(engine).prototypes_dir, item)
    if not image:
        raise Refused("no_thumbnail", "This revision has no snapshot.", 404)
    return image


def _check_snapshot(conn, item):
    modules.require(conn, "ideas")
    source = intake.active_sources(conn).get(item["repo_id"])
    if not item["issue"] or not source:
        raise Refused("no_issue", "This ticket needs a connected issue with sync enabled.", 409)
    info = work.assignment(item, work.issue_workers(conn))
    if not info.get("mine"):
        raise Refused("not_assigned", "Assign the issue only to your connected login first.", 409)
    if item["snapshot_comment"]:
        raise Refused("already_posted", "This snapshot is already on the ticket.", 409)
    return source


async def _snapshot(engine, preview_id):
    with engine.store.read() as conn:
        item = _one(conn, preview_id)
        source = _check_snapshot(conn, item)
        image = _thumbnail(engine, conn, item)
    if not await intake.still_assigned(engine, source, item["issue"]):
        raise Refused("not_assigned", "The issue is no longer assigned only to you.", 409)
    repo, host = engine.repo_and_host(item["repo_id"])
    if not isinstance(host, UploadHost):
        raise Refused("no_upload", "This code host does not support uploading pictures.", 409)
    batch = host.uploads(engine, item["connection_id"], repo)
    if not batch.accepts("image/png", len(image)):
        raise Refused("large_snapshot", "This snapshot is too large for the host.", 409)
    with tempfile.TemporaryDirectory() as folder:
        snapshot = Path(folder) / f"prototype-{preview_id}.png"
        snapshot.write_bytes(image)
        url = await batch.send(snapshot.name, "image/png", snapshot)
    if not url:
        raise Refused("upload_failed", "Snapshot upload failed. Check the connection's upload settings.", 502)
    with engine.store.write() as conn:
        current = _one(conn, preview_id)
        _check_snapshot(conn, current)
        if (current["repo_id"], current["issue"]) != (item["repo_id"], item["issue"]):
            raise Refused("changed_issue", "The linked issue changed. Refresh this ticket.", 409)
        body = f"![Prototype revision {item['rev']}]({url})"
        comment = work.comment(conn, item["ticket_id"], "factory", "Factory", body, preview_id=preview_id)
        conn.execute("UPDATE previews SET snapshot_comment=? WHERE id=?", (comment, preview_id))
    engine.poke()


def mount(web: FastAPI, engine: Engine, signed_in):
    store = engine.store

    @web.get("/api/prototypes")
    def gallery(owner: Owner = signed_in):
        with store.read() as conn:
            return {"items": _items(conn)}

    @web.get("/api/prototypes/address")
    def address(owner: Owner = signed_in):
        with store.read() as conn:
            return {"address": _address(conn)}

    @web.post("/api/prototypes/address")
    def configure(body: Address, owner: Owner = signed_in):
        value = _origin(body.address)
        with store.write() as conn:
            conn.execute("INSERT OR REPLACE INTO meta VALUES ('prototype_console', ?)", (value,))
        return {"address": value}

    @web.get("/api/prototypes/{preview_id}/thumbnail")
    def thumbnail(preview_id: int, owner: Owner = signed_in):
        with store.read() as conn:
            item = _one(conn, preview_id)
            if preview_id not in designs.references(conn, item["ticket_id"]):
                raise Refused("missing_preview", "No such prototype.", 404)
            image = _thumbnail(engine, conn, item)
        return Response(image, media_type="image/png", headers=previews.HEADERS | {"Cache-Control": "no-store"})

    @web.post("/api/prototypes/{preview_id}/selection")
    def choose(preview_id: int, owner: Owner = signed_in):
        with store.write() as conn:
            item = _one(conn, preview_id)
            conn.execute("UPDATE previews SET selected=0 WHERE ticket_id=?", (item["ticket_id"],))
            conn.execute("UPDATE previews SET selected=1 WHERE id=?", (preview_id,))
        return {"ok": True}

    @web.delete("/api/prototypes/{preview_id}/selection")
    def clear(preview_id: int, owner: Owner = signed_in):
        with store.write() as conn:
            _one(conn, preview_id)
            conn.execute("UPDATE previews SET selected=0 WHERE id=?", (preview_id,))
        return {"ok": True}

    @web.post("/api/prototypes/{preview_id}/share")
    def share(preview_id: int, owner: Owner = signed_in):
        token = "share." + secrets.token_urlsafe(32)
        with store.write() as conn:
            item = _one(conn, preview_id)
            if not previews.file(conn, runtime(engine).prototypes_dir, item["path"], ""):
                raise Refused("missing_files", "This prototype's files are unavailable.", 404)
            conn.execute("UPDATE previews SET share_hash=? WHERE id=?", (_digest(token), preview_id))
        return {"path": f"/previews/{token}/"}

    @web.delete("/api/prototypes/{preview_id}/share")
    def revoke(preview_id: int, owner: Owner = signed_in):
        with store.write() as conn:
            _one(conn, preview_id)
            conn.execute("UPDATE previews SET share_hash=NULL WHERE id=?", (preview_id,))
        return {"ok": True}

    @web.post("/api/prototypes/{preview_id}/snapshot")
    async def snapshot(preview_id: int, owner: Owner = signed_in):
        sending = runtime(engine).sending_snapshots
        if preview_id in sending:
            raise Refused("sending_snapshot", "This snapshot is already being sent.", 409)
        sending.add(preview_id)
        try:
            await _snapshot(engine, preview_id)
        finally:
            sending.discard(preview_id)
        return {"ok": True}
