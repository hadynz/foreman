"""Who owns this install and who is signed in.

A fresh install has no owner. The Engine prints a one-time setup code; whoever enters it becomes the
first owner, with a name and a password. After that, owners sign in with their name and password and
the browser holds a sign-in token. The store keeps only hashes: of the code, the password and the token.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
import sqlite3
import threading
import time
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from factory.store import Store, now

CODE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"  # no 0/O, 1/I/L: the code is read off a screen and typed
CODE_GROUPS, CODE_GROUP_LENGTH = 3, 4
MAX_WRONG_CODES = 5
MIN_PASSWORD_LENGTH = 10
MAX_NAME_LENGTH = 60
SIGN_IN_DAYS = 30
SCRYPT_N, SCRYPT_R, SCRYPT_P = 2**14, 8, 1


class Refused(Exception):
    """A request the Engine will not carry out. `message` says what was wrong and what would pass."""

    def __init__(self, code: str, message: str, status: int = 400) -> None:
        super().__init__(message)
        self.code, self.message, self.status = code, message, status


@dataclass(frozen=True)
class Owner:
    id: int
    name: str


# --- setup code -----------------------------------------------------------------------------


def new_code() -> str:
    def group() -> str:
        return "".join(secrets.choice(CODE_ALPHABET) for _ in range(CODE_GROUP_LENGTH))

    return "-".join(group() for _ in range(CODE_GROUPS))


def _code_hash(code: str) -> str:
    """Hash of the code as typed: case, spaces and dashes don't matter."""
    plain = "".join(ch for ch in code.upper() if ch.isalnum())
    return hashlib.sha256(plain.encode()).hexdigest()


def _replace_code(conn: sqlite3.Connection) -> str:
    code = new_code()
    conn.execute(
        "INSERT INTO setup_code (id, code_hash, created_at) VALUES (1, ?, ?) "
        "ON CONFLICT (id) DO UPDATE SET code_hash = excluded.code_hash, created_at = excluded.created_at, "
        "failed_tries = 0, used_at = NULL",
        (_code_hash(code), now()),
    )
    return code


def issue_setup_code(store: Store) -> str | None:
    """A fresh setup code for an install with no owner, replacing any earlier one; None once it is claimed.

    Called at every start. Only the hash is kept, so a code can never be shown again: a restart before
    the claim makes a new one."""
    with store.write() as conn:
        if is_claimed(conn):
            return None
        return _replace_code(conn)


def is_claimed(conn: sqlite3.Connection) -> bool:
    return conn.execute("SELECT 1 FROM owners LIMIT 1").fetchone() is not None


def claim(store: Store, code: str, name: str, password: str) -> tuple[Owner, str, str | None]:
    """Make the first owner. Returns (owner, sign-in token, None).

    A wrong code raises Refused; after MAX_WRONG_CODES of them the code is replaced, and the new one is
    carried on the exception as `new_code` for the Engine to print."""
    name = _checked_name(name)
    _check_password(password)
    refusal: Refused | None = None
    replaced: str | None = None
    with store.write() as conn:
        if is_claimed(conn):
            raise Refused("already_claimed", "This factory already has an owner. Sign in instead.", 409)
        row = conn.execute("SELECT code_hash, failed_tries, used_at FROM setup_code WHERE id = 1").fetchone()
        if row is None or row["used_at"]:
            message = "There is no setup code to use. Restart the factory to get one."
            raise Refused("no_setup_code", message, 409)
        if hmac.compare_digest(row["code_hash"], _code_hash(code)):
            owner = _add_owner(conn, name, password)
            conn.execute("UPDATE setup_code SET used_at = ? WHERE id = 1", (now(),))
            token = _start_sign_in(conn, owner.id)
            _log(conn, "owner_claimed", owner.name)
            return owner, token, None
        # Wrong code: the count must be saved, so refuse only after this transaction commits.
        tries = row["failed_tries"] + 1
        if tries >= MAX_WRONG_CODES:
            replaced = _replace_code(conn)
            _log(conn, "setup_code_replaced", details={"after_wrong_tries": tries})
            refusal = Refused(
                "wrong_setup_code",
                f"That setup code is wrong. After {MAX_WRONG_CODES} wrong tries the factory made a new one: "
                "read it from the factory's log and enter that.",
                403,
            )
        else:
            conn.execute("UPDATE setup_code SET failed_tries = ? WHERE id = 1", (tries,))
            left = MAX_WRONG_CODES - tries
            refusal = Refused(
                "wrong_setup_code",
                f"That setup code is wrong. Enter the code from the factory's log, such as ABCD-EFGH-JKMN. "
                f"{left} {'try' if left == 1 else 'tries'} left before a new code is made.",
                403,
            )
    refusal.new_code = replaced  # type: ignore[attr-defined]
    raise refusal


# --- owners and passwords ---------------------------------------------------------------------


def _checked_name(name: str) -> str:
    name = " ".join(name.split())
    if not name or len(name) > MAX_NAME_LENGTH:
        got = "nothing" if not name else f"{len(name)} characters"
        raise Refused("bad_name", f"A name must be 1 to {MAX_NAME_LENGTH} characters. Got {got}.")
    return name


def _check_password(password: str) -> None:
    if len(password) < MIN_PASSWORD_LENGTH:
        raise Refused(
            "weak_password",
            f"A password must be at least {MIN_PASSWORD_LENGTH} characters. Got {len(password)}.",
        )


def hash_password(password: str) -> str:
    salt = os.urandom(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=SCRYPT_N, r=SCRYPT_R, p=SCRYPT_P, dklen=32)
    return f"scrypt${SCRYPT_N}${SCRYPT_R}${SCRYPT_P}${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        kind, n, r, p, salt, digest = stored.split("$")
        if kind != "scrypt":
            return False
        cost = {"n": int(n), "r": int(r), "p": int(p)}
        got = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), dklen=32, **cost)
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(got.hex(), digest)


_NO_SUCH_OWNER = hash_password(secrets.token_hex(16))  # checked for unknown names, so they take as long


def _add_owner(conn: sqlite3.Connection, name: str, password: str) -> Owner:
    cur = conn.execute(
        "INSERT INTO owners (name, password_hash, created_at) VALUES (?, ?, ?)",
        (name, hash_password(password), now()),
    )
    return Owner(int(cur.lastrowid), name)


# --- signing in ---------------------------------------------------------------------------------


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _start_sign_in(conn: sqlite3.Connection, owner_id: int) -> str:
    token = secrets.token_urlsafe(32)
    ends = (datetime.now(UTC) + timedelta(days=SIGN_IN_DAYS)).strftime("%Y-%m-%dT%H:%M:%SZ")
    conn.execute(
        "INSERT INTO sign_ins (token_hash, owner_id, created_at, expires_at) VALUES (?, ?, ?, ?)",
        (_token_hash(token), owner_id, now(), ends),
    )
    conn.execute("DELETE FROM sign_ins WHERE expires_at <= ?", (now(),))
    return token


class Attempts:
    """Slows down password guessing: after MAX wrong passwords for a name, that name waits LOCK seconds."""

    MAX, LOCK = 5, 60.0

    def __init__(self, clock=time.monotonic) -> None:
        self._clock, self._lock = clock, threading.Lock()
        self._wrong: dict[str, tuple[int, float]] = {}

    def wait_left(self, name: str) -> float:
        with self._lock:
            count, until = self._wrong.get(name.lower(), (0, 0.0))
            return max(0.0, until - self._clock()) if count >= self.MAX else 0.0

    def wrong(self, name: str) -> None:
        with self._lock:
            count, _ = self._wrong.get(name.lower(), (0, 0.0))
            self._wrong[name.lower()] = (count + 1, self._clock() + self.LOCK)

    def right(self, name: str) -> None:
        with self._lock:
            self._wrong.pop(name.lower(), None)


def sign_in(store: Store, attempts: Attempts, name: str, password: str) -> tuple[Owner, str]:
    name = " ".join(name.split())
    wait = attempts.wait_left(name)
    if wait:
        raise Refused(
            "too_many_tries",
            f"Too many wrong passwords for this name. Try again in {int(wait) + 1} seconds.",
            429,
        )
    with store.read() as conn:
        row = conn.execute("SELECT id, name, password_hash FROM owners WHERE name = ?", (name,)).fetchone()
    ok = verify_password(password, row["password_hash"] if row else _NO_SUCH_OWNER)
    if not row or not ok:
        attempts.wrong(name)
        raise Refused("wrong_sign_in", "That name and password don't match an owner of this factory.", 401)
    attempts.right(name)
    owner = Owner(row["id"], row["name"])
    with store.write() as conn:
        token = _start_sign_in(conn, owner.id)
        _log(conn, "signed_in", owner.name)
    return owner, token


def owner_for(store: Store, token: str | None) -> Owner | None:
    """The owner a sign-in token belongs to, or None if it is unknown or has ended."""
    if not token:
        return None
    with store.read() as conn:
        row = conn.execute(
            "SELECT o.id, o.name FROM sign_ins s JOIN owners o ON o.id = s.owner_id "
            "WHERE s.token_hash = ? AND s.expires_at > ?",
            (_token_hash(token), now()),
        ).fetchone()
    return Owner(row["id"], row["name"]) if row else None


def sign_out(store: Store, token: str | None) -> None:
    if not token:
        return
    with store.write() as conn:
        conn.execute("DELETE FROM sign_ins WHERE token_hash = ?", (_token_hash(token),))


def _log(conn: sqlite3.Connection, kind: str, subject: str = "", details: dict | None = None) -> None:
    conn.execute(
        "INSERT INTO events (at, kind, subject, details) VALUES (?, ?, ?, ?)",
        (now(), kind, subject, json.dumps(details or {})),
    )
