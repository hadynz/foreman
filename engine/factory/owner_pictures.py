"""Pictures the owner pastes into a text box of the Console.

A picture is uploaded on its own as soon as it is pasted, and kept in the Engine's folder with no
ticket. Sending the text (a new ticket, or a comment) ties the pictures to it. From then on:

- **The Console shows them** under the ticket's text, or the comment's, and its owner can open one.
- **The agent can read them:** `factory ticket show` lists each with a number, and
  `factory ticket picture <number> --to <file>` saves one in its working copy.
- **The ticket's source shows them too.** When the ticket or the comment is written to its issue,
  each picture is uploaded to the code host and put in the text as a picture, so the issue holds
  what the owner meant to say wherever it is read. A failed upload never holds anything up: the text
  goes without the picture, with a line saying the pictures are on the ticket in the Console.
"""

from __future__ import annotations

import re
import sqlite3
import traceback
from collections.abc import Sequence
from pathlib import Path
from typing import TYPE_CHECKING

from factory.auth import Refused
from factory.connectors.base import UploadHost
from factory.store import now

if TYPE_CHECKING:
    from factory.engine import Engine

LARGEST = 5 * 1024 * 1024
MOST = 6  # to one ticket's text, or one comment
KEPT_UNSENT = "-1 day"  # a picture pasted and never sent is removed after this
SIGNS = (
    (b"\x89PNG\r\n\x1a\n", "image/png", ".png"),
    (b"\xff\xd8\xff", "image/jpeg", ".jpg"),
    (b"GIF87a", "image/gif", ".gif"),
    (b"GIF89a", "image/gif", ".gif"),
)


def kind(data: bytes) -> tuple[str, str] | None:
    """The media type and file ending of a picture, from its own first bytes; None for anything else."""
    for sign, media_type, ending in SIGNS:
        if data.startswith(sign):
            return media_type, ending
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp", ".webp"
    return None


def add(conn: sqlite3.Connection, folder: Path, name: str, data: bytes) -> dict:
    """Keep one pasted picture, tied to nothing yet. What is kept is judged by its bytes, not its name."""
    found = kind(data)
    if found is None:
        raise Refused("bad_picture", "Paste a PNG, JPEG, GIF or WebP picture.")
    if len(data) > LARGEST:
        raise Refused("bad_picture", f"A picture can be at most 5 MB. This one is {len(data) / 1024 / 1024:.1f} MB.")
    media_type, ending = found
    stem = re.sub(r"[^A-Za-z0-9._ -]", "_", Path(name or "picture").stem)[:60].strip() or "picture"
    name = stem + ending
    for old in conn.execute(
        "SELECT id, path FROM owner_pictures "
        "WHERE ticket_id IS NULL AND created_at < strftime('%Y-%m-%dT%H:%M:%SZ', 'now', ?)",
        (KEPT_UNSENT,),
    ).fetchall():
        Path(old["path"]).unlink(missing_ok=True)
        conn.execute("DELETE FROM owner_pictures WHERE id = ?", (old["id"],))
    cur = conn.execute(
        "INSERT INTO owner_pictures (name, media_type, path, size, created_at) VALUES (?, ?, '', ?, ?)",
        (name, media_type, len(data), now()),
    )
    picture_id = int(cur.lastrowid)
    target = folder / f"{picture_id}-{re.sub(r'[^A-Za-z0-9._-]', '_', name)}"
    folder.mkdir(parents=True, exist_ok=True)
    target.write_bytes(data)
    conn.execute("UPDATE owner_pictures SET path = ? WHERE id = ?", (str(target), picture_id))
    return {"id": picture_id, "name": name, "media_type": media_type, "size": len(data), "url": url(picture_id)}


def url(picture_id: int) -> str:
    return f"/api/pictures/{picture_id}"


def file(conn: sqlite3.Connection, picture_id: int, ticket_id: int | None = None) -> sqlite3.Row:
    """One picture's file. With `ticket_id`, only a picture of that ticket."""
    row = conn.execute(
        "SELECT name, media_type, path, ticket_id FROM owner_pictures WHERE id = ?", (picture_id,)
    ).fetchone()
    if row is None or not Path(row["path"]).is_file() or (ticket_id is not None and row["ticket_id"] != ticket_id):
        raise Refused("no_such_picture", "There is no such picture.", 404)
    return row


def tie(conn: sqlite3.Connection, ids: Sequence[int], ticket_id: int, comment_id: int | None = None) -> None:
    """Tie pasted pictures to the ticket, or to its comment, they were sent with. A picture is tied once."""
    ids = list(dict.fromkeys(ids))
    if not ids:
        return
    if len(ids) > MOST:
        raise Refused("bad_picture", f"Send at most {MOST} pictures with one text.")
    for picture_id in ids:
        done = conn.execute(
            "UPDATE owner_pictures SET ticket_id = ?, comment_id = ? WHERE id = ? AND ticket_id IS NULL",
            (ticket_id, comment_id, picture_id),
        )
        if done.rowcount != 1:
            raise Refused("bad_picture", "A picture was not found, or was sent already. Paste it again.")


def of(conn: sqlite3.Connection, ticket_id: int, comment_id: int | None = None) -> list[dict]:
    """The pictures sent with a ticket's own text (`comment_id` None), or with one of its comments."""
    rows = conn.execute(
        "SELECT id, name, media_type, size FROM owner_pictures WHERE ticket_id = ? AND comment_id IS ? ORDER BY id",
        (ticket_id, comment_id),
    )
    return [dict(r) | {"url": url(r["id"])} for r in rows]


def grouped(conn: sqlite3.Connection, ticket_id: int) -> dict[int | None, list[dict]]:
    """Every picture of a ticket, grouped by the comment it came with (None: the ticket's own text)."""
    out: dict[int | None, list[dict]] = {}
    rows = conn.execute(
        "SELECT id, comment_id, name, media_type, size FROM owner_pictures WHERE ticket_id = ? ORDER BY id",
        (ticket_id,),
    )
    for r in rows:
        out.setdefault(r["comment_id"], []).append(
            {"id": r["id"], "name": r["name"], "media_type": r["media_type"], "size": r["size"], "url": url(r["id"])}
        )
    return out


def alt(words: str) -> str:
    return re.sub(r"[\[\]\\\r\n]", " ", words)


async def shown(engine: Engine, repo_id: int, ticket_id: int, comment_id: int | None) -> str:
    """The text to add under a ticket's text, or a comment, written to its issue: each picture as a
    picture, uploaded to the code host first. What could not be uploaded is said in one line. It never
    fails: with anything wrong the text goes without the pictures."""
    try:
        with engine.store.read() as conn:
            rows = conn.execute(
                "SELECT id, name, media_type, path, size, host_url FROM owner_pictures "
                "WHERE ticket_id = ? AND comment_id IS ? ORDER BY id",
                (ticket_id, comment_id),
            ).fetchall()
        if not rows:
            return ""
        waiting = [r for r in rows if not r["host_url"]]
        if waiting:
            repo, host = engine.repo_and_host(repo_id)
            if isinstance(host, UploadHost):
                with engine.store.read() as conn:
                    row = conn.execute("SELECT connection_id FROM repos WHERE id = ?", (repo_id,)).fetchone()
                connection_id = row[0]
                batch = host.uploads(engine, connection_id, repo)
                for r in waiting:
                    if not batch.accepts(r["media_type"], r["size"]):
                        continue
                    address = await batch.send(r["name"], r["media_type"], Path(r["path"]))
                    if not address:
                        break
                    with engine.store.write() as conn:
                        conn.execute("UPDATE owner_pictures SET host_url = ? WHERE id = ?", (address, r["id"]))
        with engine.store.read() as conn:
            rows = conn.execute(
                "SELECT name, host_url FROM owner_pictures WHERE ticket_id = ? AND comment_id IS ? ORDER BY id",
                (ticket_id, comment_id),
            ).fetchall()
        lines = [f"![{alt(r['name'])}]({r['host_url']})" for r in rows if r["host_url"]]
        missing = sum(1 for r in rows if not r["host_url"])
        if missing:
            many = "s" if missing != 1 else ""
            lines.append(
                f"*{missing} picture{many} pasted in the Console could not be shown here. "
                "They are on the ticket in the Console.*"
            )
        return "\n\n".join(lines)
    except Exception:  # noqa: BLE001 - the text is written with or without its pictures
        traceback.print_exc()
        return ""
