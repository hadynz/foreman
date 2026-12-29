"""Connection records, role selection and project membership for reachable repositories."""

from __future__ import annotations

import json
import secrets
import sqlite3
from typing import TYPE_CHECKING

from factory import outbox, providers, work
from factory.auth import Refused

if TYPE_CHECKING:
    from factory.connectors.base import ConnectionProvider
    from factory.engine import Engine

HIDDEN = "internal"  # the factory's own repositories on this server: not a connection the owner made


def view(row: sqlite3.Row, notifying: bool = False) -> dict:
    """`notifying` says its notifications are arriving and their checks pass (`factory.hooks`)."""
    from factory import hooks  # noqa: PLC0415 - it uses this module

    settings = json.loads(row["settings"])
    provider = providers.CONNECTIONS.get(row["kind"])
    fields = provider.view(settings) if provider else {}
    can_set_owners = provider is not None and row["kind"] in providers.TICKET_SOURCES
    return fields | {
        "id": row["id"],
        "kind": row["kind"],
        "role": row["role"],
        "roles": [
            role
            for role, registry in (("code_host", providers.CODE_HOSTS), ("ticket_source", providers.TICKET_SOURCES))
            if row["kind"] in registry
        ],
        "label": row["label"],
        "ok": settings.get("ok", True),
        "message": settings.get("message", ""),
        "details": fields.get("details", {}),
        "owners": list(settings.get("owners") or []),
        "can_set_owners": can_set_owners,
        "owners_needed": can_set_owners and fields.get("owners_needed", False),
        "heard_at": row["heard_at"],  # when it last answered the Engine, or notified it
        "notified_at": row["notified_at"],  # when its last notification arrived; None: never
        "can_notify": row["kind"] in hooks.NOTIFIERS,
        "notifying": notifying,  # false: the Engine asks it on a timer, at the usual pace
        "pace": hooks.pace(notifying) if row["kind"] in hooks.NOTIFIERS else "",
    }


def listing(engine: Engine) -> list[dict]:
    from factory import hooks  # noqa: PLC0415 - it uses this module

    with engine.store.read() as conn:
        rows = conn.execute("SELECT * FROM connections WHERE kind != ? ORDER BY id", (HIDDEN,)).fetchall()
    return [view(row, hooks.slow(engine, row["id"])) for row in rows]


def _provider(engine: Engine, connection_id: int) -> ConnectionProvider:
    row = _row(engine, connection_id)
    provider = providers.CONNECTIONS.get(row["kind"])
    if provider is None:
        # Preserve the original Console error code for unsupported connection actions.
        raise Refused("not_github", "This connection does not support that action.", 409)
    return provider


async def refresh(engine: Engine, connection_id: int) -> None:
    await _provider(engine, connection_id).refresh(engine, connection_id)


def set_owners(engine: Engine, connection_id: int, owners: list[str], worker: str | None = None) -> None:
    names = _provider(engine, connection_id).owner_names(owners)
    with engine.store.write() as conn:
        kept = conn.execute("SELECT settings FROM connections WHERE id = ?", (connection_id,)).fetchone()
        settings = json.loads(kept["settings"])
        settings["owners"] = names
        if worker is not None:
            if worker and worker not in names:
                raise Refused("bad_owner", "Choose a login from the trusted owners.")
            settings["worker"] = worker
        if len(names) <= 1 or settings.get("worker") not in names:
            settings.pop("worker", None)
        conn.execute("UPDATE repos SET refresh_issues = 1 WHERE connection_id = ?", (connection_id,))
        conn.execute("UPDATE connections SET settings = ? WHERE id = ?", (json.dumps(settings), connection_id))
    from factory import intake  # noqa: PLC0415

    intake.refresh_connection(engine, connection_id)


def _open_changes(conn: sqlite3.Connection, connection_id: int) -> list[sqlite3.Row]:
    """The changes on this connection that are not merged and have a picture the code host lacks."""
    return conn.execute(
        "SELECT DISTINCT c.id FROM changes c JOIN repos r ON r.id = c.repo_id JOIN evidence e ON e.ticket_id = "
        "c.ticket_id WHERE r.connection_id = ? AND c.merged_at IS NULL AND e.host_url IS NULL "
        "AND (e.media_type LIKE 'image/%' OR e.media_type LIKE 'video/%')",
        (connection_id,),
    ).fetchall()


async def set_upload_token(engine: Engine, connection_id: int, token: str) -> str:
    provider = _provider(engine, connection_id)
    token = token.strip() if isinstance(token, str) else ""
    checked = await provider.check_token(token)
    with engine.store.write() as conn:
        provider.save_token(conn, connection_id, token, checked)
        for change in _open_changes(conn, connection_id):  # pictures that waited for a token are shown now
            key = f"change_text:{change['id']}:{secrets.token_hex(4)}"
            outbox.enqueue(conn, "change_text", {"change_id": change["id"]}, key)
    engine.poke()
    return checked


def clear_upload_token(engine: Engine, connection_id: int) -> None:
    _provider(engine, connection_id).clear_upload_token(engine, connection_id)


def one(engine: Engine, connection_id: int) -> dict:
    from factory import hooks  # noqa: PLC0415 - it uses this module

    return view(_row(engine, connection_id), hooks.slow(engine, connection_id))


def _row(engine: Engine, connection_id: int) -> sqlite3.Row:
    with engine.store.read() as conn:
        row = conn.execute("SELECT * FROM connections WHERE id = ?", (connection_id,)).fetchone()
    if row is None:
        raise Refused("no_such_connection", "There is no such connection.", 404)
    return row


async def repos(engine: Engine, connection_id: int) -> list[dict]:
    """The repositories a connection can reach, and what each already is here.

    `added` means it cannot be added: it is in a project (`is_project`, with `project_id` and
    `project`), or it is, or was, the ideas repository (`ideas` says it is the one chosen now).

    A removed repository can be added again with its project history, but cannot be used for ideas.

    Development mode's own code host lists the repositories kept on this server, less the
    factory's own. A repository is made there by adding one under a name it does not have yet."""
    row = _row(engine, connection_id)
    if row["kind"] == HIDDEN or row["kind"] not in providers.CODE_HOSTS:
        raise Refused("no_code_host", "This connection does not provide a code host.", 409)
    try:
        host = engine.code_host(connection_id)
    except LookupError as problem:
        raise Refused("not_installed", str(problem), 409) from problem
    found = await host.repositories()
    # Observe only repositories already connected here. Names can be reused by
    # different repositories, so only the same host id establishes a rename.
    names = {r.host_id: r.name for r in found if r.host_id}
    if names:
        ids = {name: key for key, name in names.items()}
        with engine.store.write() as conn:
            for repo in conn.execute(
                "SELECT id, host_id, host_ref, observed_ref FROM repos WHERE connection_id = ?", (connection_id,)
            ).fetchall():
                key = repo["host_id"] or ids.get(repo["host_ref"])
                if key in names and (not repo["host_id"] or names[key] != (repo["observed_ref"] or repo["host_ref"])):
                    conn.execute("UPDATE repos SET host_id = ?, observed_ref = ? WHERE id = ?",
                                 (key, names[key], repo["id"]))
    with engine.store.read() as conn:
        rows = conn.execute(
            "SELECT r.host_ref, r.connection_id, a.id, a.name, a.ideas, a.removed_at FROM repos r "
            "JOIN projects a ON a.id = r.project_id JOIN connections c ON c.id = r.connection_id "
            "WHERE r.connection_id = ? OR (? = 'local' AND c.kind = ?)",
            (connection_id, row["kind"], HIDDEN),
        ).fetchall()
    used = {r["host_ref"]: r for r in rows if r["connection_id"] == connection_id}
    own = {r["host_ref"] for r in rows if r["connection_id"] != connection_id}  # the factory's own, on this server
    out = []
    for repo in sorted(found, key=lambda r: r.name.lower()):
        name = repo.name
        if name in own:
            continue
        kept = used.get(name)
        removed = kept is not None and kept["removed_at"] is not None
        is_project = kept is not None and not removed and kept["ideas"] == work.PROJECT
        out.append(
            {
                "name": name,
                "main_branch": repo.main_branch,
                "private": repo.private,
                **({"host_id": repo.host_id} if repo.host_id else {}),
                "added": kept is not None and not removed,
                **({"removed": True} if removed else {}),
                "is_project": is_project,
                "project_id": kept["id"] if is_project else None,
                "project": kept["name"] if is_project else None,
                "ideas": kept is not None and kept["ideas"] == work.IDEAS,
            }
        )
    return out


async def reachable(engine: Engine) -> list[dict]:
    """Every repository a code host connection can reach, each with the connection it is on.

    A connection that cannot list its repositories right now gives none here; the Connections page
    says what is wrong with it."""
    with engine.store.read() as conn:
        hosts = conn.execute("SELECT id, label, kind FROM connections ORDER BY id").fetchall()
    out: list[dict] = []
    for host in hosts:
        if host["kind"] == HIDDEN or host["kind"] not in providers.CODE_HOSTS:
            continue
        try:
            found = await repos(engine, host["id"])
        except Exception:  # noqa: BLE001 - one code host that cannot answer must not hide the others
            continue
        out += [repo | {"connection_id": host["id"], "connection_label": host["label"]} for repo in found]
    return out


def remove(engine: Engine, connection_id: int) -> None:
    row = _row(engine, connection_id)
    with engine.store.write() as conn:
        if conn.execute("SELECT 1 FROM repos WHERE connection_id = ?", (connection_id,)).fetchone():
            message = "A project or the ideas repository uses this connection, so it cannot be removed."
            raise Refused("connection_in_use", message, 409)
        if row["kind"] == "local":
            raise Refused("connection_in_use", "This server's own repositories are part of development mode.", 409)
        prefix = f"{row['kind']}:{connection_id}:"
        conn.execute("DELETE FROM secrets WHERE substr(name, 1, ?) = ?", (len(prefix), prefix))
        conn.execute("DELETE FROM connections WHERE id = ?", (connection_id,))
    if provider := providers.CONNECTIONS.get(row["kind"]):
        provider.forget(engine, connection_id)
    else:
        engine.forget_host(connection_id)
    engine.hooks.notified = None
