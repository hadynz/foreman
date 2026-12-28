"""Opening the store and bringing its schema up to date.

The store is one SQLite file with write-ahead logging. There is no ORM: callers write plain SQL.
Migrations are numbered SQL files in `migrations/`, applied in order at start, each in one
transaction. The schema version is kept in the `meta` table.
"""

from __future__ import annotations

import sqlite3
import traceback
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

MIGRATIONS = Path(__file__).parent / "migrations"


class StoreTooNew(RuntimeError):
    """The store was written by a newer version of the factory than this one."""


def now() -> str:
    """The current time as the store keeps it: UTC, to the second, sortable as text."""
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


FORM = "%Y-%m-%dT%H:%M:%SZ"  # how the store writes a time


def at(when: str) -> datetime:
    """A time the store wrote, as a time."""
    return datetime.strptime(when, FORM).replace(tzinfo=UTC)


def seconds(start: str | None, end: str | None = None) -> int:
    """Whole seconds from one stored time to another, or to now. Never less than none."""
    if not start:
        return 0
    return max(0, int(((at(end) if end else datetime.now(UTC)) - at(start)).total_seconds()))


def known_migrations(folder: Path | None = None) -> list[tuple[int, Path]]:
    """The migration files in order. Their numbers must run 1, 2, 3 with no gap."""
    files = sorted((folder or MIGRATIONS).glob("*.sql"))
    found = [(int(f.name.split("_", 1)[0]), f) for f in files]
    numbers = [n for n, _ in found]
    if numbers != list(range(1, len(found) + 1)):
        raise RuntimeError(f"migration files must be numbered 1..{len(found)} with no gap, found {numbers}")
    return found


WRITES = (sqlite3.SQLITE_INSERT, sqlite3.SQLITE_UPDATE, sqlite3.SQLITE_DELETE)


class Connection(sqlite3.Connection):
    """A connection that remembers what it wrote: which tables, and which things its writers named.

    `wrote` is filled by SQLite itself, for every statement that inserts, updates or deletes, so no
    writer can forget it. `named` is filled by `hint`, by the few writers that know an id worth telling."""

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self.wrote: set[str] = set()
        self.named: set[tuple[str, int]] = set()


def hint(conn: sqlite3.Connection, topic: str, thing: int) -> None:
    """Say which thing a write is about (`"ticket"`, 12), so a page showing it is told by its id.

    Only ever a refinement. A write that names nothing is still told of, by its table: see
    `factory.stream`. A transaction that names some of a topic's things is trusted to name every
    one of them it touches."""
    named = getattr(conn, "named", None)
    if named is not None:
        named.add((topic, int(thing)))


class Store:
    def __init__(self, path: Path | str) -> None:
        self.path = Path(path)
        # Called after every transaction that changed something, never before it is saved, with
        # the tables it wrote and the things its writers named. The Engine's hints listen here.
        self.on_write: Callable[[frozenset[str], frozenset[tuple[str, int]]], None] | None = None

    def connect(self) -> Connection:
        conn = sqlite3.connect(self.path, isolation_level=None, timeout=10, factory=Connection)
        wrote = conn.wrote

        def note(action: int, table: str | None, *_: object) -> int:
            if action in WRITES and table:
                wrote.add(table)
            return sqlite3.SQLITE_OK

        conn.set_authorizer(note)  # SQLite asks this of every statement it prepares
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode = WAL")
        conn.execute("PRAGMA synchronous = NORMAL")
        conn.execute("PRAGMA foreign_keys = ON")
        return conn

    def _tell(self, conn: Connection, changed: int) -> None:
        """What was written is saved: tell whoever listens. Their trouble is never the writer's."""
        if self.on_write is None or not changed or not conn.wrote:
            return
        try:
            self.on_write(frozenset(conn.wrote), frozenset(conn.named))
        except Exception:  # noqa: BLE001 - a hint that cannot be sent must not fail what was saved
            traceback.print_exc()

    @contextmanager
    def read(self) -> Iterator[sqlite3.Connection]:
        conn = self.connect()
        changed = 0
        try:
            yield conn
        finally:
            changed = conn.total_changes  # a statement written here saved itself; none should be
            conn.close()
        self._tell(conn, changed)

    @contextmanager
    def write(self) -> Iterator[sqlite3.Connection]:
        """One transaction: everything inside is saved together, or nothing is."""
        conn = self.connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            yield conn
            conn.execute("COMMIT")
            changed = conn.total_changes
        except BaseException:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise
        finally:
            conn.close()
        self._tell(conn, changed)  # only reached once the transaction is saved, never before

    def schema_version(self) -> int:
        with self.read() as conn:
            return _version(conn)

    def migrate(self, folder: Path | None = None) -> int:
        """Apply every migration the store has not had yet. Returns the schema version it ends at."""
        known = known_migrations(folder)
        latest = known[-1][0] if known else 0
        conn = self.connect()
        try:
            conn.execute("CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL) STRICT")
            have = _version(conn)
            if have > latest:
                raise StoreTooNew(
                    f"This store is at schema {have}, but this version of the factory only knows schema "
                    f"{latest}. Run a newer version of the factory, or restore an older copy of the store."
                )
            # A migration may rebuild a table that others refer to, which needs the references
            # unchecked while it runs. They are checked across the whole store before it is saved.
            conn.execute("PRAGMA foreign_keys = OFF")
            for number, file in known:
                if number <= have:
                    continue
                try:
                    conn.executescript(f"BEGIN IMMEDIATE;\n{file.read_text()}")
                    broken = conn.execute("PRAGMA foreign_key_check").fetchall()
                    if broken:
                        raise RuntimeError(f"migration {file.name} left {len(broken)} broken references")
                    conn.execute(
                        "INSERT INTO meta (key, value) VALUES ('schema_version', ?) "
                        "ON CONFLICT (key) DO UPDATE SET value = excluded.value",
                        (str(number),),
                    )
                    conn.execute("COMMIT")
                except BaseException:
                    if conn.in_transaction:
                        conn.execute("ROLLBACK")
                    raise
            return latest
        finally:
            conn.close()


def _version(conn: sqlite3.Connection) -> int:
    has_meta = conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'meta'").fetchone()
    if not has_meta:
        return 0
    row = conn.execute("SELECT value FROM meta WHERE key = 'schema_version'").fetchone()
    return int(row["value"]) if row else 0
