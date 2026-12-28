"""Outgoing writes: every write the factory makes to an outside system.

A write is saved first, in the same transaction as whatever decided it. It is then sent at once,
retried with growing waits while the outside system cannot be reached, and given up on after an
hour with the reason kept. Each write carries a key, so asking for the same write twice makes one
row and sends once. Just before sending, the write is looked at again: one that no longer makes
sense is dropped with a reason, not sent.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta

from factory.store import Store, now

RETRY_AFTER = [10, 30, 120, 600, 1800]  # seconds to wait after the 1st, 2nd, ... failed try
GIVE_UP_AFTER = 3600  # seconds since the write was made

Handler = Callable[[dict], Awaitable[None]]


class Paused(Exception):
    """An optional module is off. Leave the write pending without counting an attempt."""


class Drop(Exception):
    """Raised by a handler for a write that no longer makes sense. The message is the reason."""


def _later(seconds: int) -> str:
    return (datetime.now(UTC) + timedelta(seconds=seconds)).strftime("%Y-%m-%dT%H:%M:%SZ")


def _age(created_at: str) -> float:
    made = datetime.strptime(created_at, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)
    return (datetime.now(UTC) - made).total_seconds()


def enqueue(conn: sqlite3.Connection, kind: str, payload: dict, key: str) -> int:
    """Save a write to be sent. The same `key` again returns the first write's id and adds nothing."""
    conn.execute(
        "INSERT INTO outbox (kind, payload, idem_key, state, next_try_at, created_at) "
        "VALUES (?, ?, ?, 'pending', ?, ?) ON CONFLICT (idem_key) DO NOTHING",
        (kind, json.dumps(payload), key, now(), now()),
    )
    return conn.execute("SELECT id FROM outbox WHERE idem_key = ?", (key,)).fetchone()["id"]


def retry_failed(conn: sqlite3.Connection, write_id: int, payload: dict, *, reason: str | None = None) -> None:
    """An explicit request can retry a failed write, or a drop with a known, recoverable reason."""
    conn.execute(
        "UPDATE outbox SET state = 'pending', attempts = 0, created_at = ?, next_try_at = ?, "
        "last_error = '', payload = ? WHERE id = ? AND (state = 'failed' OR (state = 'dropped' AND last_error = ?))",
        (now(), now(), json.dumps(payload), write_id, reason),
    )


async def send(store: Store, handlers: dict[str, Handler], outbox_id: int) -> str:
    """Try to send one write now. Returns the state it ends in: sent, dropped, failed or pending."""
    with store.read() as conn:
        row = conn.execute("SELECT * FROM outbox WHERE id = ?", (outbox_id,)).fetchone()
    if row is None or row["state"] != "pending":
        return row["state"] if row else "dropped"
    try:
        await handlers[row["kind"]](json.loads(row["payload"]))
    except Paused:
        return "pending"
    except Drop as dropped:
        return _finish(store, outbox_id, "dropped", str(dropped))
    except Exception as problem:  # noqa: BLE001 - any failure to send is retried, then reported
        attempts = row["attempts"] + 1
        error = f"{type(problem).__name__}: {problem}"[:500]
        if _age(row["created_at"]) >= GIVE_UP_AFTER:
            return _finish(store, outbox_id, "failed", error, attempts)
        wait = RETRY_AFTER[min(attempts, len(RETRY_AFTER)) - 1]
        with store.write() as conn:
            conn.execute(
                "UPDATE outbox SET attempts = ?, last_error = ?, next_try_at = ? WHERE id = ?",
                (attempts, error, _later(wait), outbox_id),
            )
        return "pending"
    return _finish(store, outbox_id, "sent", "", row["attempts"] + 1)


def _finish(store: Store, outbox_id: int, state: str, error: str, attempts: int | None = None) -> str:
    with store.write() as conn:
        conn.execute(
            "UPDATE outbox SET state = ?, last_error = ?, sent_at = ?, attempts = coalesce(?, attempts) WHERE id = ?",
            (state, error, now() if state == "sent" else None, attempts, outbox_id),
        )
    return state


async def send_due(
    store: Store, handlers: dict[str, Handler], only: tuple[str, ...] | None = None, skip: tuple[str, ...] = ()
) -> None:
    """Send every pending write whose time has come, oldest first.

    `only` sends just those kinds, and `skip` leaves some out: the writes to a ticket source are
    sent beside the Engine's loop, never in it, so a slow one does not hold up starting sessions."""
    with store.read() as conn:
        due = [
            r["id"]
            for r in conn.execute(
                "SELECT id, kind FROM outbox WHERE state = 'pending' AND next_try_at <= ? ORDER BY id", (now(),)
            )
            if (only is None or r["kind"] in only) and r["kind"] not in skip
        ]
    for outbox_id in due:
        await send(store, handlers, outbox_id)
