"""The built-in catalog. Switches are durable, and never remove a module's data."""

from __future__ import annotations

import asyncio
import sqlite3
from collections.abc import Awaitable, Callable
from contextlib import closing
from dataclasses import dataclass, field
from importlib import import_module
from pathlib import Path
from pkgutil import iter_modules
from typing import TYPE_CHECKING, Literal

from factory.auth import Refused
from factory.config import store_file

if TYPE_CHECKING:
    from factory.channels import Channel
    from factory.connectors.base import CodeHost, ConnectionProvider, Notifier, TicketSource
    from factory.engine import Engine

VERSION = 1


class Runtime:
    """Resources scoped to one Engine. Shutdown cancels any tasks still running."""

    def __init__(self, data: Path):
        self.tasks: dict[int, asyncio.Task] = {}


@dataclass(frozen=True)
class Setting:
    default: object
    kind: Literal["pick", "switch", "hour", "memory", "minutes"]
    description: str
    page: str

    def __post_init__(self):
        if not self.description.strip() or not self.page.strip():
            raise ValueError("Describe each module setting and say where the owner can change it.")


@dataclass(frozen=True)
class Module:
    name: str
    label: str
    description: str
    routes: tuple[str, ...] = ()
    commands: tuple[str, ...] = ()
    settings: dict[str, Setting] = field(default_factory=dict)
    tickets: tuple[str, ...] = ()
    notifications: dict[str, str] = field(default_factory=dict)
    needs: Callable[[Engine, sqlite3.Connection], list[str]] | None = None
    busy: Callable[[sqlite3.Connection], str | None] | None = None
    runtime: type[Runtime] | None = None
    restart: Callable[[Engine, sqlite3.Connection], None] | None = None
    prepare: Callable[[Engine], None] | None = None
    tick: Callable[[Engine], Awaitable[None]] | None = None
    background: Callable[[Engine], Awaitable[None]] | None = None
    writes: dict[str, Callable[[Engine, dict], Awaitable[None]]] = field(default_factory=dict)
    overview: Callable[[sqlite3.Connection], dict] | None = None
    ticket: Callable[[sqlite3.Connection, dict], dict] | None = None
    private_link: Callable[[sqlite3.Connection, int], str | None] | None = None
    before_turn: Callable[..., Awaitable[None]] | None = None
    completed: Callable[[sqlite3.Connection, int], None] | None = None
    channel: Channel | None = None
    code_host: Callable[[Engine, sqlite3.Connection, sqlite3.Row], CodeHost] | None = None
    connection: ConnectionProvider | None = None
    notifier: Notifier | None = None
    ticket_source: Callable[[Engine, int, str, dict], TicketSource] | None = None
    meta: dict[str, str] = field(default_factory=dict)
    browser_state: Callable[[Engine, str], str] | None = None
    machine_list: Callable[[sqlite3.Connection, sqlite3.Row | None], list[dict]] | None = None
    before_switch: Callable[[Engine, bool], None] | None = None
    switched: Callable[[Engine, bool], Awaitable[None]] | None = None
    tend: Callable[[Engine], Awaitable[None]] | None = None
    screens: tuple[str, ...] = ()
    provides: tuple[str, ...] = ()
    image: str | None = None
    locked: str | None = None
    # What the owner has set up inside it, for the number beside its settings: (how many, of what).
    count: Callable[[sqlite3.Connection], int] | None = None
    counted: str = ""
    version: int = VERSION

    def __post_init__(self):
        if bool(self.count) != bool(self.counted):
            raise ValueError("A module that counts what is set up must name what it counts.")


def _discover() -> tuple[Module, ...]:
    """Only packages shipped under factory.modules. A broken installation must fail loudly."""
    found = []
    for entry in iter_modules(__path__):
        if entry.ispkg and not entry.name.startswith("_"):
            item = import_module(f"{__name__}.{entry.name}").MODULE
            if not isinstance(item, Module) or item.name != entry.name:
                raise ValueError(f"Invalid built-in declaration in {entry.name}")
            found.append(item)
    return tuple(found)


PACKAGES = _discover()
BUILTINS = PACKAGES
CATALOG = {item.name: item for item in BUILTINS}
# The database and wire format outlive any one build. A missing package must not
# let old queued work fall through to shipping, even if it used to be enabled.
TICKETS = {"review": "reviews", "idea": "ideas", "plan": "ideas"}
CAPABILITIES = ("reviews", "ideas", "browser", "machines", "web_push")
for item in PACKAGES:
    for kind in item.tickets:
        if kind == "ship" or TICKETS.setdefault(kind, item.name) != item.name:
            raise ValueError(f"Conflicting ticket kind {kind}")


def enabled(conn: sqlite3.Connection, name: str) -> bool:
    if name not in CATALOG:
        return False
    row = conn.execute("SELECT enabled FROM module_switches WHERE name = ?", (name,)).fetchone()
    return row is None or bool(row["enabled"])


def switches(conn: sqlite3.Connection) -> dict[str, bool]:
    off = {r["name"] for r in conn.execute("SELECT name FROM module_switches WHERE enabled = 0")}
    return dict.fromkeys(CAPABILITIES, False) | {m.name: m.name not in off for m in BUILTINS}


def unavailable(name: str, status: int = 409) -> Refused:
    if name not in CATALOG:
        return Refused("module_missing", "That module is not installed.", status)
    return Refused("module_off", f"{CATALOG[name].label} is off. Turn it on under Setup, Modules.", status)


def require(conn: sqlite3.Connection, name: str, status: int = 409) -> None:
    if not enabled(conn, name):
        raise unavailable(name, status)


def route_module(path: str) -> str | None:
    for item in BUILTINS:
        if any(path == prefix or path.startswith(prefix + "/") for prefix in item.routes):
            return item.name
    return None


def _busy(conn: sqlite3.Connection, name: str) -> str | None:
    item = CATALOG.get(name)
    if item and item.busy:
        return item.busy(conn)
    if item and item.tickets:
        for row in conn.execute(
            "SELECT t.kind, t.prototype_first FROM tickets t JOIN sessions s ON s.ticket_id = t.id "
            "WHERE s.state = 'working'"
        ):
            if TICKETS.get(row["kind"]) == name or (name == "ideas" and row["prototype_first"]):
                return "Wait for the current agent turn to finish before turning this module off."
    return None


def change(conn: sqlite3.Connection, name: str, on: bool, *, catalog: dict[str, Module] = CATALOG) -> None:
    item = catalog.get(name)
    if not item:
        raise Refused("no_module", "There is no such module.", 404)
    reason = item.locked or (None if on else _busy(conn, name))
    if reason:
        raise Refused("module_locked", reason, 409)
    conn.execute(
        "INSERT INTO module_switches (name, enabled) VALUES (?, ?) "
        "ON CONFLICT (name) DO UPDATE SET enabled = excluded.enabled",
        (name, int(on)),
    )


def catalog(engine: Engine) -> dict[str, Module]:
    """Resolve each provider and described screen once, before serving any requests."""
    from factory import accounts, providers

    agents = [
        Module(
            a.name,
            a.label,
            f"Run agent sessions with {a.label}.",
            provides=("agent",),
            screens=("accounts",),
            locked="Manage the accounts available to this agent under Setup → Agents → Providers.",
            count=lambda conn, name=a.name: accounts.counts(conn).get(name, 0),
            counted="accounts",
        )
        for a in engine.adapters.values()
    ]
    items = (*BUILTINS, *agents)
    registry = {
        "agent": engine.adapters,
        "code_host": providers.CODE_HOSTS,
        "ticket_source": providers.TICKET_SOURCES,
        "channel": providers.CHANNELS,
    }
    for item in items:
        if item.version != VERSION or any(item.name not in registry[role] for role in item.provides):
            raise ValueError(f"Unsupported module or provider: {item.name}")
        if set(item.screens) - engine.screens.keys():
            raise ValueError(f"Unknown screen in {item.name}")
    if len({item.name for item in items}) != len(items):
        raise ValueError("Module names must be unique.")
    return {item.name: item for item in items}


def listing(engine: Engine) -> dict:
    with engine.store.read() as conn:
        active = switches(conn)
        return {
            "modules": [
                {
                    "name": m.name,
                    "label": m.label,
                    "description": m.description,
                    "enabled": active.get(m.name, True),
                    "needs": m.needs(engine, conn) if m.needs else [],
                    "provides": list(m.provides),
                    "permanent": bool(m.locked),
                    "locked": m.locked or _busy(conn, m.name),
                    "count": m.count(conn) if m.count else None,
                    "counted": m.counted,
                }
                for m in engine.modules.values()
            ]
        }


def hidden_kinds(conn: sqlite3.Connection) -> set[str]:
    active = switches(conn)
    return {kind for kind, name in TICKETS.items() if not active[name]}


def held(active: dict[str, bool], ticket: sqlite3.Row) -> bool:
    """Do not bypass a requested prototype by running the ticket without it."""
    return not active.get(TICKETS.get(ticket["kind"]), True) or (ticket["prototype_first"] and not active["ideas"])


def browser_enabled(data: Path) -> bool:
    """Install and update read the old store without opening it for writes or migrating it."""
    if "browser" not in CATALOG:
        return False
    path = store_file(data)
    if not path.exists():
        return True
    # A cleanly closed WAL database has no shared memory file. On a read-only mount SQLite
    # cannot create one. An active log must always be consulted when it exists.
    uri = path.resolve().as_uri() + "?mode=ro"
    if not path.with_name(path.name + "-wal").exists():
        uri += "&immutable=1"
    with closing(sqlite3.connect(uri, uri=True)) as conn:
        conn.row_factory = sqlite3.Row
        if not conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='module_switches'").fetchone():
            return True
        return enabled(conn, "browser")


def browser_state(engine: Engine, agent: str) -> str:
    for item in PACKAGES:
        if item.browser_state:
            return item.browser_state(engine, agent)
    return ""


def machines(conn: sqlite3.Connection, session=None) -> list[dict]:
    for item in PACKAGES:
        if item.machine_list and enabled(conn, item.name):
            return item.machine_list(conn, session)
    return []
