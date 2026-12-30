"""Private acceptance criteria and the agent's claims. Never part of issue or change text."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, Field, StrictInt, StringConstraints

from factory import evidence
from factory.auth import Refused
from factory.store import hint, now

Id = Annotated[StrictInt, Field(gt=0, lt=2**63)]
Short = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]


class Words(BaseModel, extra="forbid"):
    wording: Short
    source_ref: Short
    source_words: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=20_000)]


class Version(BaseModel, extra="forbid"):
    criterion_id: Id
    version: Id


class Correction(Words, Version):
    pass


class Order(BaseModel, extra="forbid"):
    ids: list[Id]


class Target(BaseModel, extra="forbid"):
    ticket_round: Id
    target_commit: str | None  # required, explicitly null before a change opens


class Proposal(Words, Target):
    pass


class Report(Version, Target):
    result: Literal["demonstrated", "partly_demonstrated", "unverified"]
    explanation: Short
    gaps: Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)] = ""
    not_applicable_reason: Short | None = None
    file_ids: list[Id] = Field(default_factory=list)


def _work(conn: sqlite3.Connection, ticket_id: int) -> sqlite3.Row:
    row = conn.execute(
        "SELECT t.round AS ticket_round, t.wanted, t.done_when, w.change_id, c.head_commit AS target_commit, "
        "c.branch, c.repo_id FROM tickets t LEFT JOIN evidence_work w "
        "ON w.ticket_id = t.id AND w.ticket_round = t.round "
        "LEFT JOIN changes c ON c.id = w.change_id WHERE t.id = ?", (ticket_id,)
    ).fetchone()
    if row is None:
        raise Refused("no_such_ticket", "There is no such ticket.", 404)
    return row


def _sources(conn: sqlite3.Connection, ticket_id: int, work: sqlite3.Row) -> dict[str, str]:
    sources = {key: work[key] for key in ("wanted", "done_when")}
    for row in conn.execute(
        "SELECT id, body FROM ticket_comments WHERE ticket_id = ? AND who = 'owner' ORDER BY id", (ticket_id,)
    ):
        sources[f"comment:{row['id']}"] = row["body"]
    return sources


def _current(conn: sqlite3.Connection, ticket_id: int, item: Version) -> sqlite3.Row:
    row = conn.execute(
        "SELECT v.* FROM criteria c JOIN criterion_versions v ON c.id = v.criterion_id "
        "WHERE c.ticket_id = ? AND c.id = ? AND c.retired_at IS NULL ORDER BY version DESC LIMIT 1",
        (ticket_id, item.criterion_id),
    ).fetchone()
    if not row or row["version"] != item.version:
        raise Refused("stale_criterion", "Choose a current criterion and version from the list.", 409)
    return row


def write_words(
    conn: sqlite3.Connection, ticket_id: int, words: Words, author: str, *, proposal: bool = False,
) -> dict:
    """Append a proposal or owner item, or keep the ID and position when correcting wording."""
    work = _work(conn, ticket_id)
    if proposal or words.source_ref != "clarification":
        sources = _sources(conn, ticket_id, work)
        if words.source_words not in sources.get(words.source_ref, ""):
            raise Refused("bad_source", "Quote the current ticket or an owner comment from the list.")
    if isinstance(words, Correction):
        current = _current(conn, ticket_id, words)
        criterion_id, version = words.criterion_id, words.version + 1
        if all(current[k] == getattr(words, k) for k in Words.model_fields):
            raise Refused("unchanged", "Change the wording or source, or confirm the proposal.")
    else:
        existing = conn.execute(
            "SELECT c.id, v.version FROM criteria c JOIN criterion_versions v ON c.id = v.criterion_id "
            "WHERE c.ticket_id = ? AND c.retired_at IS NULL AND v.wording = ? AND v.source_ref = ? "
            "AND v.source_words = ? AND v.version = (SELECT max(version) FROM criterion_versions "
            "WHERE ticket_id = c.ticket_id AND criterion_id = c.id)",
            (ticket_id, words.wording, words.source_ref, words.source_words),
        ).fetchone()
        if existing:
            return dict(existing)
        criterion_id = conn.execute(
            "INSERT INTO criteria (ticket_id, position) SELECT ?, coalesce(max(position), -1) + 1 "
            "FROM criteria WHERE ticket_id = ?", (ticket_id, ticket_id)
        ).lastrowid
        version = 1
    conn.execute(
        "INSERT INTO criterion_versions (ticket_id, criterion_id, version, wording, source_ref, source_words, "
        "authority, author, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (ticket_id, criterion_id, version, words.wording, words.source_ref, words.source_words,
         "proposed" if proposal else "owner", author, now()),
    )
    hint(conn, "ticket", ticket_id)
    return {"id": criterion_id, "version": version}


def confirm(conn: sqlite3.Connection, ticket_id: int, item: Version) -> None:
    """Unchanged words keep their version, original author and assessments."""
    if _current(conn, ticket_id, item)["authority"] == "proposed":
        conn.execute(
            "UPDATE criterion_versions SET authority = 'confirmed' "
            "WHERE ticket_id = ? AND criterion_id = ? AND version = ?", (ticket_id, item.criterion_id, item.version)
        )
        hint(conn, "ticket", ticket_id)


def retire(conn: sqlite3.Connection, ticket_id: int, item: Version) -> None:
    _current(conn, ticket_id, item)
    conn.execute("UPDATE criteria SET retired_at = ? WHERE id = ?", (now(), item.criterion_id))
    hint(conn, "ticket", ticket_id)


def retire_changed_sources(conn: sqlite3.Connection, ticket_id: int) -> None:
    """Called in the ticket edit transaction, including edits imported from an issue.
    Once a quote disappears, even restoring the original prose cannot revive an old claim.
    """
    conn.execute(
        "UPDATE criteria AS c SET retired_at = ? WHERE c.ticket_id = ? AND c.retired_at IS NULL AND EXISTS ("
        "SELECT 1 FROM criterion_versions v JOIN tickets t ON t.id = v.ticket_id "
        "WHERE v.ticket_id = c.ticket_id AND v.criterion_id = c.id AND v.version = "
        "(SELECT max(version) FROM criterion_versions WHERE ticket_id = c.ticket_id AND criterion_id = c.id) "
        "AND ((v.source_ref = 'wanted' AND instr(t.wanted, v.source_words) = 0) OR "
        "(v.source_ref = 'done_when' AND instr(t.done_when, v.source_words) = 0)))", (now(), ticket_id)
    )


def reorder(conn: sqlite3.Connection, ticket_id: int, order: Order) -> None:
    _work(conn, ticket_id)
    ids = [r[0] for r in conn.execute(
        "SELECT id FROM criteria WHERE ticket_id = ? AND retired_at IS NULL ORDER BY id", (ticket_id,)
    )]
    if sorted(order.ids) != ids:
        raise Refused("bad_order", "Give each current criterion ID once.", 409)
    conn.executemany("UPDATE criteria SET position = ? WHERE id = ?", enumerate(order.ids))
    hint(conn, "ticket", ticket_id)


def submit(conn: sqlite3.Connection, session: sqlite3.Row, body: Proposal | Report) -> dict:
    """Check the work, version and every file under the same write lock as the insert."""
    ticket_id = session["ticket_id"]
    work = _work(conn, ticket_id)
    if not conn.execute(
        "SELECT 1 FROM sessions WHERE id = ? AND ticket_id = ? AND state = 'working' AND key_hash = ?",
        (session["id"], ticket_id, session["key_hash"]),
    ).fetchone():
        raise Refused("no_session", "This turn is no longer running.", 401)
    if (
        work["ticket_round"] != body.ticket_round
        or work["target_commit"] != body.target_commit
        or session["ticket_round"] != body.ticket_round
        or (work["change_id"] is not None and
            (session["branch"], session["repo_id"]) != (work["branch"], work["repo_id"]))
    ):
        raise Refused("bad_work", "Read the current round and target again before writing.", 409)
    if isinstance(body, Proposal):
        return write_words(conn, ticket_id, body, session["agent"], proposal=True)
    _current(conn, ticket_id, body)
    files = sorted(set(body.file_ids))
    if body.not_applicable_reason and files:
        raise Refused("bad_exception", "An exception explains why evidence does not apply. Omit the files.")
    for file_id in files:
        row = conn.execute(
            "SELECT e.path FROM evidence_details d JOIN evidence e ON e.id = d.evidence_id "
            "WHERE d.ticket_id = ? AND d.ticket_round = ? AND d.evidence_id = ?",
            (ticket_id, body.ticket_round, file_id),
        ).fetchone()
        if not row or not Path(row["path"]).is_file():
            raise Refused("bad_file", "Choose available evidence IDs from this ticket round.")
    values = body.model_dump(exclude={"file_ids"})
    key = hashlib.sha256(json.dumps([values, files], sort_keys=True).encode()).hexdigest()
    evidence.ensure_work(conn, ticket_id, body.ticket_round)
    row = conn.execute(
        "INSERT INTO criterion_reports (ticket_id, ticket_round, criterion_id, version, target_commit, session_id, "
        "agent, result, explanation, gaps, not_applicable_reason, created_at, idem_key) "
        "VALUES (:ticket_id, :ticket_round, :criterion_id, :version, :target_commit, :session_id, :agent, "
        ":result, :explanation, :gaps, :not_applicable_reason, :created_at, :key) "
        "ON CONFLICT(ticket_id, ticket_round, idem_key) DO NOTHING RETURNING id",
        values | dict(ticket_id=ticket_id, session_id=session["id"], agent=session["agent"], created_at=now(), key=key),
    ).fetchone()
    if not row:
        return dict(conn.execute(
            "SELECT id FROM criterion_reports WHERE ticket_id = ? AND ticket_round = ? AND idem_key = ?",
            (ticket_id, body.ticket_round, key),
        ).fetchone())
    conn.executemany(
        "INSERT INTO criterion_files (ticket_id, ticket_round, report_id, evidence_id) VALUES (?, ?, ?, ?)",
        [(ticket_id, body.ticket_round, row["id"], file_id) for file_id in files],
    )
    hint(conn, "ticket", ticket_id)
    return dict(row)


def _review(conn: sqlite3.Connection, ticket_id: int, work: sqlite3.Row) -> dict:
    """One ordered row per active item. Everything superseded stays accessible separately."""
    items, versions = {}, []
    for row in conn.execute(
        "SELECT c.id, c.retired_at, v.version, v.wording, v.source_ref, v.source_words, v.authority, "
        "v.author, v.created_at FROM criteria c JOIN criterion_versions v ON v.criterion_id = c.id "
        "WHERE c.ticket_id = ? ORDER BY c.position, c.id, v.version DESC", (ticket_id,)
    ):
        if row["retired_at"] or row["id"] in items:
            versions.append(dict(row))
        else:
            items[row["id"]] = dict(row) | {"assessment": None}
    links: dict[int, list[int]] = {}
    for row in conn.execute(
        "SELECT report_id, evidence_id FROM criterion_files WHERE ticket_id = ? ORDER BY report_id, evidence_id",
        (ticket_id,),
    ):
        links.setdefault(row["report_id"], []).append(row["evidence_id"])
    history = []
    for row in conn.execute(
        "SELECT r.id, r.criterion_id, r.version, r.ticket_round, w.change_id, r.target_commit, r.agent, "
        "r.result, r.explanation, r.gaps, r.not_applicable_reason, r.created_at "
        "FROM criterion_reports r JOIN evidence_work w USING (ticket_id, ticket_round) "
        "WHERE r.ticket_id = ? ORDER BY r.id DESC", (ticket_id,)
    ):
        report = dict(row) | {"file_ids": links.get(row["id"], [])}
        item = items.get(row["criterion_id"])
        if row["ticket_round"] != work["ticket_round"]:
            reason = "earlier_round"
        elif not item or item["version"] != row["version"]:
            reason = "earlier_wording"
        elif row["target_commit"] != work["target_commit"]:
            reason = "earlier_revision"
        elif item["assessment"]:
            reason = "superseded"
        else:
            item["assessment"] = report
            continue
        history.append(report | {"reason": reason})
    return {
        "ticket_round": work["ticket_round"], "target_commit": work["target_commit"],
        "criteria": list(items.values()), "history": history, "earlier_versions": versions,
    }


def ticket_review(conn: sqlite3.Connection, ticket_id: int) -> dict:
    """The owner ticket already carries its original words and files in this transaction."""
    return _review(conn, ticket_id, _work(conn, ticket_id))


def listing(conn: sqlite3.Connection, ticket_id: int) -> dict:
    work = _work(conn, ticket_id)
    result = _review(conn, ticket_id, work)
    return result | {
        "change_id": work["change_id"],
        "done_when": work["done_when"], "has_done_when": bool(work["done_when"].strip()),
        "sources": _sources(conn, ticket_id, work), "structure": "listed" if result["criteria"] else "missing",
        "files": [{k: f[k] for k in ("id", "review") if k in f} for f in evidence.listing(conn, ticket_id)],
    }
