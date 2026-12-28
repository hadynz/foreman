"""Evidence: what an agent attaches to back its claim about its work.

An image, a recording, or the output of a command. The agent adds it with the `factory` command;
the Engine keeps the file in its own folder and shows it on the ticket. Evidence is the agent's
claim, not proof: the checks decide pass or fail.

**On the change.** The Engine also lists a ticket's evidence in the text of its change, under the
`## Evidence` heading, so that whoever opens the pull request sees it there. It writes that list
itself, from the ticket's evidence, each time the text is sent to the code host: when the change
is opened, when the agent sends a new description, and when evidence is added afterwards. The
rest of the text is the agent's, as the store holds it, untouched. So the text on the code host
has one writer, and an edit made there by hand lasts until the next of those three.

- **A picture or a recording is uploaded to the code host,** where it takes uploads, and shown in
  the list. Nothing is ever stored in the repository. Each file is uploaded once, and the address
  it was given is kept (`host_url`).
- **A file that was not uploaded is still listed,** with its caption, and the list says that it is
  on the ticket in the Console, naming the ticket by its key. So is a file that is neither a
  picture nor a recording.
- **Nothing of the install goes into the text.** The list names the ticket and never says where
  the Console is: a change's text can be read by whoever can read the repository, and the
  Console's address is the owner's own.
- **A failed upload never holds anything up.** The change is opened, or its text sent, without
  the picture. What happened is kept on the connection and
  shown with it. The next pass tries again.
"""

from __future__ import annotations

import re
import sqlite3
import traceback
from collections.abc import Mapping
from pathlib import Path
from typing import TYPE_CHECKING

from factory.auth import Refused
from factory.connectors.base import CodeHost, Repo, UploadHost
from factory.store import now

if TYPE_CHECKING:
    from factory.engine import Engine

MEDIA = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".gif": "image/gif",
    ".webp": "image/webp",
    ".mp4": "video/mp4",
    ".webm": "video/webm",
    ".mov": "video/quicktime",
    ".txt": "text/plain",
    ".log": "text/plain",
    ".md": "text/plain",
    ".json": "text/plain",
    ".csv": "text/plain",
    ".pdf": "application/pdf",
}
LARGEST = 25 * 1024 * 1024
SHOWN = ("image/", "video/")  # what a code host shows in a change's text: a picture, or a recording as a player
HEADING = "## Evidence"
START, END = "<!-- factory:evidence -->", "<!-- /factory:evidence -->"  # round the part the factory writes


def add(conn: sqlite3.Connection, folder: Path, session: sqlite3.Row, name: str, caption: str, data: bytes) -> int:
    """Keep one file as evidence on the session's ticket."""
    name = Path(name).name
    kind = MEDIA.get(Path(name).suffix.lower())
    if kind is None:
        raise Refused("bad_file", f"Evidence can be one of: {', '.join(sorted(MEDIA))}. Got {name!r}.")
    if not 0 < len(data) <= LARGEST:
        size = f"{len(data) / 1024 / 1024:.1f} MB"
        raise Refused("bad_file", f"An evidence file must be 1 byte to 25 MB. {name} is {size}. Shorten a recording.")
    cur = conn.execute(
        "INSERT INTO evidence (ticket_id, session_id, name, caption, media_type, path, size, created_at) "
        "VALUES (?, ?, ?, ?, ?, '', ?, ?)",
        (session["ticket_id"], session["id"], name, caption.strip()[:500], kind, len(data), now()),
    )
    evidence_id = int(cur.lastrowid)
    target = folder / str(session["ticket_id"]) / f"{evidence_id}-{re.sub(r'[^A-Za-z0-9._-]', '_', name)}"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(data)
    conn.execute("UPDATE evidence SET path = ? WHERE id = ?", (str(target), evidence_id))
    return evidence_id


def listing(conn: sqlite3.Connection, ticket_id: int) -> list[dict]:
    """A ticket's evidence as the Console shows it. `on_change`: the code host has the file, so the
    change's own text shows it."""
    rows = conn.execute(
        "SELECT id, name, caption, media_type, size, created_at, host_url IS NOT NULL AND host_url != '' AS on_change "
        "FROM evidence WHERE ticket_id = ? ORDER BY id",
        (ticket_id,),
    )
    return [dict(r) | {"on_change": bool(r["on_change"]), "url": f"/api/evidence/{r['id']}"} for r in rows]


def file(conn: sqlite3.Connection, evidence_id: int) -> sqlite3.Row:
    row = conn.execute("SELECT name, media_type, path FROM evidence WHERE id = ?", (evidence_id,)).fetchone()
    if row is None or not Path(row["path"]).is_file():
        raise Refused("no_such_evidence", "There is no such evidence.", 404)
    return row


# --- on the change --------------------------------------------------------------------------------


def attached(conn: sqlite3.Connection, ticket_id: int) -> list[sqlite3.Row]:
    """A ticket's evidence, oldest first, with where its file is and where the code host shows it."""
    return conn.execute(
        "SELECT id, name, caption, media_type, path, size, host_url FROM evidence WHERE ticket_id = ? ORDER BY id",
        (ticket_id,),
    ).fetchall()


def _alt(words: str) -> str:
    """Words that stay inside a picture's own brackets."""
    return words.replace("\\", "\\\\").replace("[", "\\[").replace("]", "\\]").replace("\n", " ").replace("\r", " ")


def listed(items: list[Mapping], ticket_key: str | None = None) -> str:
    """The part of a change's text the factory writes: each piece of evidence with its caption,
    and the picture itself where the code host has it. Empty when the ticket has no evidence.
    What is not shown is said to be on the ticket in the Console, by the ticket's key: never by
    an address, which is the install's own and has no place in text that leaves it."""
    if not items:
        return ""
    lines, elsewhere = [START, "### Attached to the ticket", ""], 0
    for number, item in enumerate(items, 1):
        caption = " ".join(str(item["caption"] or "").split()) or "No caption."
        name = str(item["name"]).replace("`", "'")
        lines += [f"**{number}. `{name}`** {caption}", ""]
        if item["host_url"] and item["media_type"].startswith("video/"):
            lines += [item["host_url"], ""]  # a recording: its address alone on a line is shown as a player
        elif item["host_url"]:
            lines += [f"![{_alt(item['name'])}]({item['host_url']})", ""]
        else:
            elsewhere += 1
    if elsewhere:
        which = "These are not shown here: they are" if elsewhere == len(items) else "What is not shown here is"
        where = f"ticket {ticket_key} in the Console" if ticket_key else "the ticket in the Console"
        lines += [f"*{which} on {where}.*", ""]
    return "\n".join([*lines[:-1], END])


def placed(body: str, part: str) -> str:
    """A change's text with the factory's part in its Evidence section, and everything else as it
    was. The part goes at the end of the section the agent wrote under `## Evidence`; a text with
    no such heading gets one, at its end. A part left in the text from an earlier time is taken out."""
    body = re.sub(rf"\n*{re.escape(START)}.*?{re.escape(END)}\n?", "\n", body, flags=re.DOTALL).strip()
    if not part:
        return body
    heading = re.search(r"^##[ \t]+Evidence[ \t]*$", body, flags=re.MULTILINE | re.IGNORECASE)
    if heading is None:
        return f"{body}\n\n{HEADING}\n\n{part}".strip()
    following = re.search(r"^#{1,2}[ \t]+\S", body[heading.end() :], flags=re.MULTILINE)
    end = heading.end() + following.start() if following else len(body)
    before, after = body[:end].rstrip(), body[end:]
    return f"{before}\n\n{part}" + (f"\n\n{after}" if after else "")


async def _show(engine: Engine, repo: Repo, host: CodeHost, items: list[sqlite3.Row]) -> None:
    """Store each successful upload immediately. A later failure must not duplicate it."""
    waiting = [item for item in items if not item["host_url"] and item["media_type"].startswith(SHOWN)]
    if not waiting or not isinstance(host, UploadHost):
        return
    with engine.store.read() as conn:
        connection_id = conn.execute("SELECT connection_id FROM repos WHERE id = ?", (repo.id,)).fetchone()[0]
    batch = host.uploads(engine, connection_id, repo)
    for item in waiting:
        if not batch.accepts(item["media_type"], item["size"]):
            continue
        url = await batch.send(item["name"], item["media_type"], Path(item["path"]))
        if not url:
            break
        with engine.store.write() as conn:
            conn.execute("UPDATE evidence SET host_url = ? WHERE id = ?", (url, item["id"]))


async def described(engine: Engine, ticket_id: int, repo: Repo, host: CodeHost, body: str) -> str:
    """A change's text as the code host is given it: the agent's own, with the ticket's evidence
    listed in its Evidence section. Pictures the code host does not have yet are uploaded first.
    It never fails: with anything wrong, the text is the agent's own."""
    try:
        with engine.store.read() as conn:
            items = attached(conn, ticket_id)
        await _show(engine, repo, host, items)
        with engine.store.read() as conn:
            items = attached(conn, ticket_id)
            ticket = conn.execute("SELECT key FROM tickets WHERE id = ?", (ticket_id,)).fetchone()
        text = placed(body, listed(items, ticket["key"] if ticket else None))
        limit = getattr(host, "description_limit", None)
        return text if limit is None or len(text) <= limit else body
    except Exception:  # noqa: BLE001 - the change is opened, or updated, with or without its list
        traceback.print_exc()
        return body
