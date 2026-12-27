"""Built-in providers by role. Each Engine gets its own agents and keeps its own host cache."""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from typing import TYPE_CHECKING

from factory import modules
from factory.agents.base import AgentAdapter
from factory.agents.claude_code import ClaudeCode
from factory.agents.codex import Codex
from factory.agents.fake import FakeAgent
from factory.channels import Channel
from factory.connectors.base import CodeHost
from factory.store import now

if TYPE_CHECKING:
    from factory.engine import Engine

AGENTS: dict[str, Callable[[], AgentAdapter]] = {agent.name: agent for agent in (ClaudeCode, Codex, FakeAgent)}
DEVELOPMENT_AGENT = FakeAgent.name


def adapters(dev: bool = False) -> dict[str, AgentAdapter]:
    return {name: make() for name, make in AGENTS.items() if dev or name != DEVELOPMENT_AGENT}


def development_account(conn: sqlite3.Connection) -> None:
    """Development's agent needs no credentials. It always has one account."""
    if not conn.execute("SELECT 1 FROM accounts WHERE agent = ?", (DEVELOPMENT_AGENT,)).fetchone():
        conn.execute(
            "INSERT INTO accounts (agent, label, kind, last_check_at, last_check_ok, "
            "last_check_message, created_at) VALUES (?, ?, 'none', ?, 1, 'The fake agent is always available.', ?)",
            (DEVELOPMENT_AGENT, FakeAgent.label, now(), now()),
        )


def _local(engine: Engine, conn: sqlite3.Connection, row: sqlite3.Row) -> CodeHost:
    return engine.local_host


CODE_HOSTS: dict[str, Callable[[Engine, sqlite3.Connection, sqlite3.Row], CodeHost]] = {
    **{m.name: m.code_host for m in modules.PACKAGES if m.code_host},
    "local": _local,
    "internal": _local,  # the factory's own repositories are also kept on this server
}
TICKET_SOURCES = {m.name: m.ticket_source for m in modules.PACKAGES if m.ticket_source}
CHANNELS: dict[str, Channel] = {m.name: m.channel for m in modules.PACKAGES if m.channel}
CONNECTIONS = {m.name: m.connection for m in modules.PACKAGES if m.connection}
