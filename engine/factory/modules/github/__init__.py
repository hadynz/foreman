"""GitHub App authentication shared by the code host and repository issue feeds."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import TYPE_CHECKING, cast

from factory.modules import Module, Runtime

from . import connection, hooks
from .api import GitHubApp, GitHubCodeHost
from .connection import forget as forget
from .issues import GitHubIssues

if TYPE_CHECKING:
    from factory.engine import Engine


class State(Runtime):
    def __init__(self, data: Path):
        super().__init__(data)
        self.apps: dict[int, GitHubApp] = {}


def runtime(engine: Engine) -> State:
    return cast(State, engine.module_state["github"])


def app(engine: Engine, conn: sqlite3.Connection, connection_id: int, settings: dict) -> GitHubApp:
    """Share the installation token cache, never the repository or owner settings."""
    if not settings.get("installation_id"):
        raise LookupError("The GitHub App is not installed anywhere yet. Install it, then check it again.")
    apps = runtime(engine).apps
    if connection_id not in apps:
        key = conn.execute("SELECT value FROM secrets WHERE name = ?", (f"github:{connection_id}:pem",)).fetchone()
        if not key:
            raise LookupError("The connection has no GitHub App key.")
        apps[connection_id] = GitHubApp(settings["app_id"], key["value"])
    return apps[connection_id]


def code_host(engine: Engine, conn: sqlite3.Connection, row: sqlite3.Row) -> GitHubCodeHost:
    settings = json.loads(row["settings"])
    client = app(engine, conn, row["id"], settings)
    slug, bot_id = settings["slug"], settings.get("bot_id")
    email = f"{slug}[bot]@users.noreply.github.com"
    if bot_id:
        email = f"{bot_id}+{email}"
    return GitHubCodeHost(client, settings["installation_id"], f"{slug}[bot]", email)


def ticket_source(engine: Engine, connection_id: int, ref: str, settings: dict) -> GitHubIssues:
    with engine.store.read() as conn:
        client = app(engine, conn, connection_id, settings)
    return GitHubIssues(client, ref, settings)


MODULE = Module(
    "github",
    "GitHub",
    "Connect repositories and take tickets from issues.",
    provides=("code_host", "ticket_source"),
    runtime=State,
    code_host=code_host,
    connection=connection,
    notifier=hooks,
    routes=("/api/connections/github",),
    ticket_source=ticket_source,
    screens=("connections",),
    locked="GitHub is the built-in code host and ticket source for connected repositories.",
    count=lambda conn: conn.execute("SELECT COUNT(*) FROM connections WHERE kind = 'github'").fetchone()[0],
    counted="connections",
)
