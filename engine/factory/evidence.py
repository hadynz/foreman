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
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING, Literal

from pydantic import BaseModel, StrictInt

from factory import designs, modules
from factory.auth import Refused
from factory.connectors.base import CodeHost, Repo, UploadHost
from factory.store import hint, now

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


class Details(BaseModel, extra="forbid"):
    """Only the agent's optional claims. Ticket, work and attachment time come from the Engine."""

    role: str | None = None
    scenario: str | None = None
    source: str | None = None
    machine: str | None = None
    external: str | None = None
    state: str | None = None
    commit_id: str | None = None
    base_commit: str | None = None
    captured_at: str | None = None
    preview_id: StrictInt | None = None
    before_id: StrictInt | None = None

    def check(self, conn: sqlite3.Connection, ticket_id: int, ticket_round: int) -> None:
        if self.role not in (None, "before", "after", "verification", "prototype", "unspecified"):
            raise Refused("bad_role", "Use before, after, verification, prototype or unspecified.")
        for field in ("scenario", "machine", "external"):
            value = getattr(self, field)
            if value is not None:
                if not 1 <= len(value.strip()) <= 200:
                    raise Refused("bad_source", f"Give {field} in 1 to 200 characters.")
                setattr(self, field, value.strip())
        if self.source not in (None, "browser", "machine", "external", "unknown"):
            raise Refused("bad_source", "Use browser, machine, external or unknown.")
        if (self.source == "machine") != (self.machine is not None):
            raise Refused("bad_source", "Source machine requires a name. Omit the name for other sources.")
        if (self.source == "external") != (self.external is not None):
            raise Refused("bad_source", "Source external requires a description. Omit it for other sources.")
        if self.state not in (None, "clean", "changed", "unknown"):
            raise Refused("bad_state", "Use clean, changed or unknown for the working copy.")
        if (self.state == "clean") != (self.commit_id is not None):
            raise Refused("bad_state", "A clean capture requires a commit. Omit it for other states.")
        if self.base_commit is not None and self.state != "changed":
            raise Refused("bad_state", "Only a changed working copy can name a base commit.")
        for field in ("commit_id", "base_commit"):
            if (commit := getattr(self, field)) is not None:
                if not re.fullmatch(r"[0-9a-fA-F]{40}(?:[0-9a-fA-F]{24})?", commit) or not commit.strip("0"):
                    raise Refused("bad_commit", "Give the full Git commit ID (40 or 64 hexadecimal digits).")
                setattr(self, field, commit.lower())
        if self.captured_at is not None:
            try:
                captured = datetime.fromisoformat(self.captured_at)
                if captured.tzinfo is None:
                    raise ValueError
            except ValueError:
                raise Refused("bad_time", "Give an ISO 8601 capture time with a time zone.") from None
        if self.preview_id is not None:
            modules.require(conn, "ideas")
            if self.preview_id not in designs.references(conn, ticket_id):
                raise Refused("bad_preview", "Choose a prototype available to this ticket.")
        if self.before_id is not None:
            if self.role != "after" or not 0 < self.before_id < 2**63:
                raise Refused("bad_before", "Only an after can link to a positive before ID.")
            before = conn.execute(
                "SELECT e.path FROM evidence_details d JOIN evidence e ON e.id = d.evidence_id "
                "WHERE d.ticket_id = ? AND d.ticket_round = ? AND d.evidence_id = ? "
                "AND d.role = 'before' AND d.scenario IS ?",
                (ticket_id, ticket_round, self.before_id, self.scenario),
            ).fetchone()
            if not before or not Path(before["path"]).is_file():
                raise Refused("bad_before", "Choose a before file in this round with the same scenario.")


def bind_change(conn: sqlite3.Connection, ticket_id: int, ticket_round: int, change_id: int) -> None:
    """A change may open after the files arrive. Never move a file to a different change."""
    conn.execute(
        "INSERT INTO evidence_work (ticket_id, ticket_round, change_id) VALUES (?, ?, ?) "
        "ON CONFLICT(ticket_id, ticket_round) DO UPDATE SET change_id = excluded.change_id "
        "WHERE evidence_work.change_id IS NULL",
        (ticket_id, ticket_round, change_id),
    )


def ensure_work(conn: sqlite3.Connection, ticket_id: int, ticket_round: int) -> None:
    conn.execute(
        "INSERT INTO evidence_work (ticket_id, ticket_round) VALUES (?, ?) ON CONFLICT DO NOTHING",
        (ticket_id, ticket_round),
    )


def add(
    conn: sqlite3.Connection, folder: Path, session: sqlite3.Row, name: str, caption: str, data: bytes,
    details: Details | None = None,
) -> int:
    """Validate every reference in the write transaction before creating the file."""
    name = Path(name).name
    kind = MEDIA.get(Path(name).suffix.lower())
    if kind is None:
        raise Refused("bad_file", f"Evidence can be one of: {', '.join(sorted(MEDIA))}. Got {name!r}.")
    if not 0 < len(data) <= LARGEST:
        size = f"{len(data) / 1024 / 1024:.1f} MB"
        raise Refused("bad_file", f"An evidence file must be 1 byte to 25 MB. {name} is {size}. Shorten a recording.")
    ticket_id = session["ticket_id"]
    current = conn.execute(
        "SELECT t.round, c.repo_id, c.branch FROM tickets t "
        "LEFT JOIN evidence_work w ON w.ticket_id = t.id AND w.ticket_round = t.round "
        "LEFT JOIN changes c ON c.id = w.change_id WHERE t.id = ?", (ticket_id,)
    ).fetchone()
    ticket_round = current["round"]
    if "ticket_round" in session.keys() and session["ticket_round"] != ticket_round:
        raise Refused("bad_work", "This turn no longer belongs to the current round.", 409)
    if current["branch"] is not None and session["id"] is not None:
        if session["branch"] != current["branch"] or session["repo_id"] != current["repo_id"]:
            raise Refused("bad_work", "This turn does not belong to the current change.", 409)
    details = details or Details()
    details.check(conn, ticket_id, ticket_round)
    ensure_work(conn, ticket_id, ticket_round)
    cur = conn.execute(
        "INSERT INTO evidence (ticket_id, session_id, name, caption, media_type, path, size, created_at) "
        "VALUES (?, ?, ?, ?, ?, '', ?, ?)",
        (session["ticket_id"], session["id"], name, caption.strip()[:500], kind, len(data), now()),
    )
    evidence_id = int(cur.lastrowid)
    conn.execute(
        "INSERT INTO evidence_details (ticket_id, ticket_round, evidence_id, role, scenario, source, machine, "
        "external, state, commit_id, base_commit, captured_at, preview_id, before_id) "
        "VALUES (:ticket_id, :ticket_round, :id, :role, :scenario, :source, :machine, :external, :state, "
        ":commit_id, :base_commit, :captured_at, :preview_id, :before_id)",
        dict(ticket_id=ticket_id, ticket_round=ticket_round, id=evidence_id) | details.model_dump(),
    )
    target = folder / str(session["ticket_id"]) / f"{evidence_id}-{re.sub(r'[^A-Za-z0-9._-]', '_', name)}"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(data)
    conn.execute("UPDATE evidence SET path = ? WHERE id = ?", (str(target), evidence_id))
    return evidence_id


def reuse(
    conn: sqlite3.Connection, session: sqlite3.Row, evidence_id: int, target_commit: str, reason: str,
) -> None:
    """Recheck the turn, work and expected revision under the same write lock as the explanation."""
    reason = reason.strip()
    if not reason:
        raise Refused("bad_reason", "Explain why the original capture still applies to this revision.")
    target_commit = target_commit.lower()
    current = conn.execute(
        "SELECT c.head_commit, s.agent FROM sessions s JOIN tickets t ON t.id = s.ticket_id "
        "JOIN evidence_work w ON w.ticket_id = t.id AND w.ticket_round = t.round "
        "JOIN changes c ON c.id = w.change_id AND c.repo_id = s.repo_id AND c.branch = s.branch "
        "WHERE s.id = ? AND s.key_hash = ? AND s.state = 'working' AND t.id = ? AND t.round = ? "
        "AND t.state = 'working' AND c.merged_at IS NULL",
        (session["id"], session["key_hash"], session["ticket_id"], session["ticket_round"]),
    ).fetchone()
    if not current or current["head_commit"] != target_commit or not re.fullmatch(
        r"[0-9a-f]{40}(?:[0-9a-f]{24})?", target_commit
    ):
        raise Refused("stale_target", "Check the current change with factory evidence list --review.", 409)
    source = conn.execute(
        "SELECT d.commit_id, e.path FROM evidence_details d JOIN evidence e ON e.id = d.evidence_id "
        "WHERE d.ticket_id = ? AND d.ticket_round = ? AND d.evidence_id = ? "
        "AND d.role IN ('after', 'verification') AND d.state = 'clean'",
        (session["ticket_id"], session["ticket_round"], evidence_id),
    ).fetchone() if 0 < evidence_id < 2**63 else None
    if not source or source["commit_id"] == target_commit or not Path(source["path"]).is_file():
        raise Refused("bad_result", "Choose a clean result from a different commit in this round.")
    previous = conn.execute(
        "SELECT reason FROM evidence_reuse WHERE evidence_id = ? AND target_commit = ?", (evidence_id, target_commit)
    ).fetchone()
    if previous:
        if previous["reason"] != reason:
            raise Refused("already_reused", "This file already has an explanation for that revision.", 409)
        return
    conn.execute(
        "INSERT INTO evidence_reuse (ticket_id, ticket_round, evidence_id, target_commit, session_id, "
        "agent, reason, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (session["ticket_id"], session["ticket_round"], evidence_id, target_commit, session["id"],
         current["agent"], reason, now()),
    )
    hint(conn, "ticket", session["ticket_id"])


def _freshness(row: sqlite3.Row, history: list[dict]) -> dict:
    """Only explicit results participate. Never substitute a base or attachment head for a capture."""
    source, target = row["commit_id"], row["target"] or None
    if row["ticket_round"] != row["current_round"]:
        status, reason = "earlier_round", "Captured in an earlier round."
    elif not target:
        status, reason = "no_target", "No change open yet."
    elif row["state"] == "changed":
        status, reason = "changed", "Changed working copy"
    elif row["state"] != "clean" or not source:
        status, reason = "unknown", "No capture version reported."
    elif source == target:
        status, reason = "match", "Clean capture"
    elif explanation := next((h for h in history if h["target_commit"] == target), None):
        status, reason = "reused", explanation["reason"]
    else:
        status, reason = "different", "Different revision"
    return dict(source=source, target=target, status=status, reason=reason)


def listing(conn: sqlite3.Connection, ticket_id: int, *, private: bool = True) -> list[dict]:
    """Keep the original list intact. Only the Console and this ticket's agent see review details."""
    reuse_by_file: dict[int, list[dict]] = {}
    if private:
        for entry in conn.execute(
            "SELECT evidence_id, target_commit, agent, created_at, reason FROM evidence_reuse "
            "WHERE ticket_id = ? ORDER BY id", (ticket_id,)
        ):
            reuse_by_file.setdefault(entry["evidence_id"], []).append(dict(entry))
    links = designs.mappings(conn, ticket_id) if private else {}
    refs = designs.references(conn, ticket_id) if private else {}
    rows = conn.execute(
        "SELECT t.round AS current_round, c.head_commit AS target, e.id, e.name, e.caption, "
        "e.media_type, e.size, e.created_at, "
        "e.host_url IS NOT NULL AND e.host_url != '' AS on_change, "
        "d.ticket_round, w.change_id, d.role, d.scenario, d.source, d.machine, d.external, "
        "d.state, d.commit_id, d.base_commit, d.captured_at, d.preview_id, d.before_id "
        "FROM evidence e JOIN tickets t ON t.id = e.ticket_id "
        "LEFT JOIN evidence_work current ON current.ticket_id = t.id AND current.ticket_round = t.round "
        "LEFT JOIN changes c ON c.id = current.change_id "
        "LEFT JOIN evidence_details d ON d.evidence_id = e.id AND ? "
        "LEFT JOIN evidence_work w ON w.ticket_id = d.ticket_id AND w.ticket_round = d.ticket_round "
        "WHERE e.ticket_id = ? ORDER BY e.id",
        (private, ticket_id),
    )
    items = []
    for row in rows:
        item = {key: row[key] for key in ("id", "name", "caption", "media_type", "size", "created_at")}
        item.update(on_change=bool(row["on_change"]), url=f"/api/evidence/{row['id']}")
        if row["ticket_round"] is not None:
            facts = {key: row[key] for key in Details.model_fields if row[key] is not None}
            if ref := refs.get(row["preview_id"]):
                facts["preview_rev"] = ref["rev"]
            else:
                facts.pop("preview_id", None)
            if facts:
                facts["reported_by"] = "agent"
            if link := links.get(row["id"]):
                item["design"] = link
            if row["change_id"] is not None:
                facts["change_id"] = row["change_id"]
            item["review"] = {"ticket_round": row["ticket_round"], **facts}
            if row["role"] in ("after", "verification"):
                history = reuse_by_file.get(row["id"], [])
                item["freshness"] = _freshness(row, history)
                if history:
                    item["reuse"] = history
        items.append(item)
    return items


Scope = Literal["existing-visual", "new-visual", "non-visual", "not-applicable", "unknown"]


def declare(
    conn: sqlite3.Connection, session: sqlite3.Row, comment_id: int, scope: Scope, explanation: str,
) -> None:
    explanation = explanation.strip()
    if scope == "not-applicable" and not explanation:
        raise Refused("bad_scope", "Explain why evidence does not apply with --explanation.")
    if len(explanation) > 2000:
        raise Refused("bad_scope", "Keep the explanation to 2000 characters.")
    current = conn.execute(
        "SELECT t.round, c.head_commit, c.branch, c.repo_id FROM tickets t "
        "LEFT JOIN evidence_work w ON w.ticket_id = t.id AND w.ticket_round = t.round "
        "LEFT JOIN changes c ON c.id = w.change_id WHERE t.id = ?", (session["ticket_id"],)
    ).fetchone()
    if ("ticket_round" in session.keys() and current["round"] != session["ticket_round"]) or (
        current["branch"] is not None and
        (session["repo_id"], session["branch"]) != (current["repo_id"], current["branch"])
    ):
        raise Refused("bad_work", "This turn no longer belongs to the current work.", 409)
    ensure_work(conn, session["ticket_id"], current["round"])
    conn.execute(
        "INSERT INTO evidence_scopes (comment_id, ticket_id, ticket_round, target_commit, scope, explanation) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (comment_id, session["ticket_id"], current["round"], current["head_commit"], scope, explanation),
    )


def summary(conn: sqlite3.Connection, ticket: dict) -> dict | None:
    review = ticket["criteria_review"]
    declaration = conn.execute(
        "SELECT scope, explanation FROM evidence_scopes "
        "WHERE ticket_id = ? AND ticket_round = ? AND target_commit IS ? ORDER BY comment_id DESC LIMIT 1",
        (ticket["id"], review["ticket_round"], review["target_commit"]),
    ).fetchone()
    if not declaration and ticket["kind"] != "ship":
        return None
    if not declaration and not review["criteria"] and not any("freshness" in f for f in ticket["evidence"]):
        # A legacy archive, draft or unstarted ticket has no new review facts to question.
        if ticket["state"] in ("done", "closed") or (
            not review["target_commit"] and ticket["state"] in ("draft", "ready")
        ):
            return None
    scope, explanation = declaration or ("unknown", "")
    return findings(review, ticket["evidence"], scope, explanation)


def findings(review: dict, files: list[dict], scope: Scope, explanation: str) -> dict:
    """Read only the explicit claims. One reason can point to several rows and files."""
    groups = {}
    results = {f["id"]: f for f in files if "freshness" in f}
    current = {i for i, f in results.items() if f["freshness"]["status"] in ("match", "reused")}

    def add(reason, criterion=None, file=None, detail=""):
        group = groups.setdefault((reason, detail), dict(reason=reason, detail=detail, criteria=[], files=[]))
        if criterion is not None and criterion not in group["criteria"]:
            group["criteria"].append(criterion)
        if file is not None and file not in group["files"]:
            group["files"].append(file)

    def limitations(ids, criterion=None):
        if current.intersection(ids):
            return
        for i in ids:
            status = results[i]["freshness"]["status"]
            if status != "no_target":
                add(status, criterion, i)

    if not review["target_commit"]:
        add("no_target")
    if scope in ("existing-visual", "new-visual"):
        screens: dict[str | None, list[int]] = {}
        for i, f in results.items():
            facts = f["review"]
            if (facts["role"] == "after" and facts["ticket_round"] == review["ticket_round"]
                    and f["media_type"].startswith(SHOWN)):
                screens.setdefault(facts.get("scenario"), []).append(i)
        if not screens:
            add("missing_visual")
            if scope == "existing-visual":
                add("missing_before")
        for visuals in screens.values():
            # A recording and a picture of the same scenario can share a comparison.
            limitations(visuals)
            shown = [i for i in visuals if i in current] or visuals
            if scope == "existing-visual" and not any(results[i]["review"].get("before_id") for i in shown):
                for i in shown:
                    add("missing_before", file=i)

    if review["target_commit"]:
        limitations(list(results))
    for item in review["criteria"]:
        cid, report = item["id"], item["assessment"]
        if not report:
            add("unassessed", cid)
            continue
        if report["result"] != "demonstrated":
            add(report["result"], cid, detail=report["gaps"] or report["explanation"])
        elif report["gaps"]:
            add("reported_gap", cid, detail=report["gaps"])
        support = [i for i in report["file_ids"] if i in results]
        if support:
            limitations(support, cid)
        elif report["result"] == "demonstrated" and not report["not_applicable_reason"] and scope != "not-applicable":
            add("unsupported", cid)
    return dict(scope=scope, explanation=explanation, gaps=list(groups.values()),
                reused=[i for i, f in results.items() if f["freshness"]["status"] == "reused"])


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
