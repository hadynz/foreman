"""Notifications: messages to the owner. Every one opens the page it is about.

A notification is written to the store in the same transaction as the thing it is about, so the
Console's list is always complete. The Engine then pushes each new one to the browsers and
phones the owner asked to be told on. A kind the owner turned off is still listed, never pushed.

Pushing uses the web's own push standard, which needs the Console to be opened over https.
"""

from __future__ import annotations

import sqlite3
from typing import TYPE_CHECKING

from factory import modules, providers, settings
from factory.channels import Notification, Outcome
from factory.store import now

if TYPE_CHECKING:
    from factory.engine import Engine

UPDATE_LINK = "/setup/about"

KINDS = {
    "question": "An agent asks you something",
    "choice": "An agent left you a choice",
    "approval": "A change waits for your approval",
    "verification": "Verification is on hold in Checks",
    "stopped": "A session stopped and needs you",
    "merged": "A change merged",
    "limit": "An account hit its usage limit",
    "after_merge": "Something failed after a merge",
    **{k: v for item in modules.PACKAGES for k, v in item.notifications.items()},
    "image": "A repository's image could not be built",
    "update": "Foreman updated",
}


def add(
    conn: sqlite3.Connection,
    kind: str,
    ticket_id: int | None,
    title: str,
    body: str = "",
    link: str | None = None,
    *,
    repo_id: int | None = None,
) -> None:
    """`link` is the Console page the notification opens: the ticket's unless another is given."""
    from factory import outbound  # its event list includes the notification kinds above

    at = now()
    muted = kind in settings.read(conn)["muted_kinds"]
    link = link or (f"/tickets/{ticket_id}" if ticket_id else "/")
    conn.execute(
        "INSERT INTO notifications (at, kind, ticket_id, title, body, link, pushed_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
        (at, kind, ticket_id, title, body[:500], link, at if muted else None),
    )
    outbound.enqueue(conn, kind, at, ticket_id, repo_id=repo_id)


def about(conn: sqlite3.Connection, kind: str, ticket_id: int, body: str = "") -> None:
    """A notification about a ticket, titled with the ticket's key and what happened."""
    ticket = conn.execute("SELECT key, title FROM tickets WHERE id = ?", (ticket_id,)).fetchone()
    add(conn, kind, ticket_id, f"{ticket['key']}: {KINDS[kind].lower()}", body or ticket["title"])


def listing(conn: sqlite3.Connection) -> dict:
    rows = conn.execute(
        "SELECT n.*, t.kind AS ticket_kind FROM notifications n LEFT JOIN tickets t ON t.id = n.ticket_id "
        "ORDER BY n.id DESC LIMIT 100"
    ).fetchall()
    unread = conn.execute("SELECT count(*) FROM notifications WHERE read_at IS NULL").fetchone()[0]
    items = [
        {
            "id": r["id"],
            "at": r["at"],
            "kind": r["kind"],
            "ticket_kind": r["ticket_kind"],
            "title": r["title"],
            "body": r["body"],
            "link": r["link"],
            "read": r["read_at"] is not None,
        }
        for r in rows
    ]
    return {"notifications": items, "unread": unread}


def mark_read(conn: sqlite3.Connection, ids: list[int] | None) -> None:
    if ids is None:
        conn.execute("UPDATE notifications SET read_at = ? WHERE read_at IS NULL", (now(),))
    else:
        marks = ",".join("?" * len(ids))
        conn.execute(f"UPDATE notifications SET read_at = ? WHERE read_at IS NULL AND id IN ({marks})", (now(), *ids))


async def push_new(engine: Engine) -> dict[str, list[Outcome]]:
    """Offer each unmuted notification once to every channel. Failure on one leaves the others alone."""
    if not providers.CHANNELS or "notifications" in engine.busy:
        return {}
    engine.busy.add("notifications")
    try:
        with engine.store.read() as conn:
            waiting = conn.execute(
                "SELECT * FROM notifications WHERE pushed_at IS NULL ORDER BY id LIMIT 20"
            ).fetchall()
        if not waiting:
            return {}
        reports: dict[str, list[Outcome]] = {name: [] for name in providers.CHANNELS}
        for row in waiting:
            item = Notification(row["kind"], row["title"], row["body"], row["link"])
            for name, channel in providers.CHANNELS.items():
                try:
                    report = await channel.send(engine.store, item)
                except Exception:  # noqa: BLE001 - another channel can still deliver this notification
                    report = Outcome(failed=1)
                reports[name].append(report)
        with engine.store.write() as conn:
            marks = ",".join("?" for _ in waiting)
            conn.execute(
                f"UPDATE notifications SET pushed_at = ? WHERE id IN ({marks})", (now(), *[w["id"] for w in waiting])
            )
        return reports
    finally:
        engine.busy.discard("notifications")
