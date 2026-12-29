"""Private design decisions. Only explicit handovers grant access beyond the source ticket."""

import json
import sqlite3
from pathlib import Path

from factory import modules
from factory.auth import Refused
from factory.store import hint, now


def _ticket(conn, ticket_id):
    row = conn.execute(
        "SELECT t.id, t.kind, t.project_id, t.parent_id, t.follow_up_context FROM tickets t "
        "JOIN projects a ON a.id=t.project_id JOIN repos r ON r.id=t.repo_id AND r.project_id=a.id "
        "WHERE t.id=? AND a.removed_at IS NULL", (ticket_id,)
    ).fetchone()
    if row and (module := modules.TICKETS.get(row["kind"])) and not modules.enabled(conn, module):
        return None
    return row


def _handover(parent, child):
    if not parent or not child or child["parent_id"] != parent["id"] or child["follow_up_context"] is not None:
        return False
    if parent["kind"] == "idea" and child["kind"] == "plan":
        # Build it explicitly chooses the destination, even for an idea with no project.
        return True
    return (parent["kind"] in ("idea", "plan") and child["kind"] == "ship"
            and child["project_id"] == parent["project_id"])


def _valid(conn, decision, ticket):
    """Recheck the recorded path, including intermediate repositories, after a move or removal."""
    while ticket and decision and ticket["project_id"] == decision["project_id"]:
        if not decision["inherited_from"]:
            return ticket["id"] == decision["origin"]
        parent = _ticket(conn, ticket["parent_id"])
        if not _handover(parent, ticket):
            return False
        decision = conn.execute(
            "SELECT d.*, p.ticket_id AS origin FROM design_decisions d JOIN previews p ON p.id=d.preview_id "
            "WHERE d.id=? AND d.ticket_id=? AND d.preview_id=? AND d.id<?",
            (decision["inherited_from"], parent["id"], decision["preview_id"], decision["id"]),
        ).fetchone()
        ticket = parent
    return False


def decisions(conn: sqlite3.Connection, ticket_id: int) -> list[dict]:
    if not modules.enabled(conn, "ideas") or not (ticket := _ticket(conn, ticket_id)):
        return []
    result = []
    for row in conn.execute(
        "SELECT d.*, p.rev, p.title, p.has_thumbnail, p.ticket_id AS origin, t.kind "
        "FROM design_decisions d LEFT JOIN previews p ON p.id=d.preview_id "
        "LEFT JOIN tickets t ON t.id=p.ticket_id WHERE d.ticket_id=? ORDER BY d.id DESC", (ticket_id,)
    ):
        if row["preview_id"] is not None and not _valid(conn, row, ticket):
            # Never promote an older decision when the latest is inaccessible.
            if not result:
                return []
            continue
        result.append(dict(id=row["id"], preview_id=row["preview_id"], created_at=row["created_at"],
                           ticket_id=row["origin"], kind=row["kind"], rev=row["rev"], title=row["title"],
                           has_thumbnail=bool(row["has_thumbnail"]), adjustments=json.loads(row["adjustments"])))
    return result


def _record(conn, ticket, preview_id, adjustments, inherited=None):
    conn.execute(
        "INSERT INTO design_decisions(ticket_id, project_id, preview_id, adjustments, inherited_from, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (ticket["id"], ticket["project_id"], preview_id, json.dumps(adjustments), inherited, now()),
    )
    hint(conn, "ticket", ticket["id"])


def decide(conn, ticket_id, preview_id, adjustments, expected):
    modules.require(conn, "ideas")
    ticket = _ticket(conn, ticket_id)
    if not ticket:
        raise Refused("missing_ticket", "This ticket is unavailable.", 404)
    prior = decisions(conn, ticket_id)
    if expected != (prior[0]["id"] if prior else None):
        raise Refused("changed_design", "The decision has changed. Refresh before confirming.", 409)
    if preview_id is None:
        if adjustments or not prior or prior[0]["preview_id"] is None:
            raise Refused("no_design", "There is no such agreement to clear.")
    elif not 0 < preview_id < 2**63 or not conn.execute(
        "SELECT 1 FROM previews WHERE ticket_id=? AND id=?", (ticket_id, preview_id)
    ).fetchone():
        raise Refused("bad_preview", "Choose a revision on this ticket.")
    _record(conn, ticket, preview_id, adjustments)


def handover(conn, parent_id, child_id):
    prior = decisions(conn, parent_id)
    if prior and prior[0]["preview_id"] is not None:
        child = _ticket(conn, child_id)
        if _handover(_ticket(conn, parent_id), child):
            design = prior[0]
            _record(conn, child, design["preview_id"], design["adjustments"], design["id"])


def references(conn, ticket_id):
    """Current agreement first, followed by local prototypes. Never expose a file token."""
    if not modules.enabled(conn, "ideas") or not _ticket(conn, ticket_id):
        return {}
    prior = decisions(conn, ticket_id)
    refs = {}
    if prior and prior[0]["preview_id"] is not None:
        refs[prior[0]["preview_id"]] = prior[0]
    for row in conn.execute(
        "SELECT id AS preview_id, rev, title, has_thumbnail FROM previews WHERE ticket_id=? ORDER BY rev DESC",
        (ticket_id,),
    ):
        refs.setdefault(row["preview_id"], dict(row))
    return refs


def link(conn, session, evidence_id, preview_id, snapshot):
    modules.require(conn, "ideas")
    ticket_id = session["ticket_id"]
    file = conn.execute(
        "SELECT e.path FROM tickets t JOIN sessions s ON s.ticket_id=t.id AND s.repo_id=t.repo_id "
        "JOIN evidence_work w ON w.ticket_id=t.id AND w.ticket_round=t.round "
        "LEFT JOIN changes c ON c.id=w.change_id "
        "JOIN evidence_details d ON d.ticket_id=t.id AND d.ticket_round=t.round "
        "JOIN evidence e ON e.id=d.evidence_id "
        "WHERE t.id=? AND t.round=? AND s.id=? AND s.key_hash=? AND s.state='working' "
        "AND t.state='working' "
        "AND (c.id IS NULL OR (c.branch=s.branch AND c.repo_id=s.repo_id AND c.merged_at IS NULL)) "
        "AND d.role='after' AND e.id=? AND e.media_type LIKE 'image/%'",
        (ticket_id, session["ticket_round"], session["id"], session["key_hash"], evidence_id),
    ).fetchone() if 0 < evidence_id < 2**63 else None
    if not file or not Path(file["path"]).is_file():
        raise Refused("bad_result", "Choose an After picture in this work.")
    ref = references(conn, ticket_id).get(preview_id)
    if not ref or not ref["has_thumbnail"] or not snapshot(preview_id):
        raise Refused("bad_preview", "Choose an available snapshot for this work.")
    conn.execute(
        "INSERT INTO evidence_designs(ticket_id,ticket_round,evidence_id,preview_id,decision_id) "
        "VALUES (?,?,?,?,?) ON CONFLICT(evidence_id) DO UPDATE SET "
        "preview_id=excluded.preview_id, decision_id=excluded.decision_id",
        (ticket_id, session["ticket_round"], evidence_id, preview_id, ref.get("id")),
    )
    hint(conn, "ticket", ticket_id)


def mappings(conn, ticket_id):
    if not modules.enabled(conn, "ideas") or not _ticket(conn, ticket_id):
        return {}
    known = {d["id"]: d["preview_id"] for d in decisions(conn, ticket_id)}
    links = {}
    for row in conn.execute(
        "SELECT m.evidence_id, m.decision_id, m.preview_id, p.rev, p.title, p.has_thumbnail, p.ticket_id, t.kind "
        "FROM evidence_designs m JOIN previews p ON p.id=m.preview_id JOIN tickets t ON t.id=p.ticket_id "
        "WHERE m.ticket_id=? AND (p.ticket_id=m.ticket_id OR m.decision_id IS NOT NULL)", (ticket_id,)
    ):
        if row["decision_id"] is None or known.get(row["decision_id"]) == row["preview_id"]:
            links[row["evidence_id"]] = dict(row)
    return links
