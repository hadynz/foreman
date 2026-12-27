"""The Web Push channel, its browser subscriptions and this factory's signing key."""

from __future__ import annotations

import asyncio
import base64
import json
import sqlite3

from factory.auth import Refused
from factory.channels import Notification, Outcome
from factory.store import Store, now


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def keys(conn: sqlite3.Connection) -> tuple[str, str]:
    """This factory's own key pair for pushing (private, public), made the first time it is needed."""
    row = conn.execute("SELECT value FROM secrets WHERE name = 'push:keys'").fetchone()
    if row:
        pair = json.loads(row["value"])
        return pair["private"], pair["public"]
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ec

    key = ec.generate_private_key(ec.SECP256R1())
    private = _b64(key.private_numbers().private_value.to_bytes(32, "big"))
    public = _b64(
        key.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    )
    conn.execute(
        "INSERT INTO secrets (name, value, updated_at) VALUES ('push:keys', ?, ?)",
        (json.dumps({"private": private, "public": public}), now()),
    )
    return private, public


def add_device(conn: sqlite3.Connection, owner_id: int, subscription: dict, label: str) -> None:
    endpoint, device_keys = subscription.get("endpoint"), subscription.get("keys")
    if not isinstance(endpoint, str) or not isinstance(device_keys, dict):
        message = "A device needs the subscription the browser made, with its endpoint and keys."
        raise Refused("bad_subscription", message)
    conn.execute(
        "INSERT INTO push_devices (owner_id, endpoint, keys, label, created_at) VALUES (?, ?, ?, ?, ?) "
        "ON CONFLICT (endpoint) DO UPDATE SET keys = excluded.keys, label = excluded.label",
        (owner_id, endpoint, json.dumps(device_keys), label.strip()[:80], now()),
    )


def devices(conn: sqlite3.Connection) -> list[dict]:
    rows = conn.execute("SELECT id, label, created_at, endpoint FROM push_devices ORDER BY id")
    return [dict(r) for r in rows]


def remove_device(conn: sqlite3.Connection, endpoint: str) -> None:
    conn.execute("DELETE FROM push_devices WHERE endpoint = ?", (endpoint,))


def _send(device: sqlite3.Row, message: dict, private: str, contact: str) -> str:
    """Distinguish a lost device from a temporary refusal."""
    from pywebpush import WebPushException, webpush

    try:
        webpush(
            subscription_info={"endpoint": device["endpoint"], "keys": json.loads(device["keys"])},
            data=json.dumps(message),
            vapid_private_key=private,
            vapid_claims={"sub": contact},
            ttl=3600,
        )
    except WebPushException as problem:
        status = getattr(problem.response, "status_code", None)
        return "expired" if status in (404, 410) else "failed"
    return "sent"


class WebPush:
    async def send(self, store: Store, item: Notification) -> Outcome:
        with store.read() as conn:
            known = conn.execute("SELECT * FROM push_devices").fetchall()
            contact = conn.execute("SELECT value FROM meta WHERE key = 'push_contact'").fetchone()
        if not known:
            return Outcome()
        with store.write() as conn:
            private, _ = keys(conn)
        sub = contact["value"] if contact else "mailto:factory@example.com"
        message = {"title": item.title, "body": item.body, "link": item.link}
        sent = failed = expired = 0
        for device in known:
            try:
                result = await asyncio.to_thread(_send, device, message, private, sub)
            except Exception:  # noqa: BLE001 - one unavailable device must not stop the rest
                result = "failed"
            if result == "expired":
                with store.write() as conn:
                    conn.execute(
                        "DELETE FROM push_devices WHERE id = ? AND endpoint = ? AND keys = ?",
                        (device["id"], device["endpoint"], device["keys"]),
                    )
                expired += 1
            elif result == "sent":
                sent += 1
            else:
                failed += 1
        return Outcome(sent, failed, expired)


async def send_test(store: Store) -> Outcome:
    """Push a test message to every device, so the owner can see that one arrives. It is not a notification of
    the factory's: it is not listed in the Console, and the kinds that are switched off do not hold it back."""
    with store.read() as conn:
        count = conn.execute("SELECT COUNT(*) FROM push_devices").fetchone()[0]
    if not count:
        raise Refused("no_devices", "No device is told yet. Turn on \"Tell me on this device\" first.")
    body = "If you can read this, this device is told."
    item = Notification("test", "Test notification", body, "/setup/notifications")
    return await WebPush().send(store, item)
