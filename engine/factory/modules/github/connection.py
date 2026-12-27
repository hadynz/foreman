"""GitHub App setup, installation, owner details and evidence credentials.

GitHub is connected by giving the factory a GitHub App of its own. There are two ways to get one:
- the Console sends the owner to GitHub with a description of the App, GitHub creates it and sends
  the owner's browser back with a code, and the Engine swaps the code for the App's key;
- or the owner makes an App by hand and pastes its id and private key.
Both end with the same facts stored. The owner then installs the App on their account or
organisation, and the Engine finds out where.

This version supports one GitHub connection, installed in one place.

**Who counts as an owner there.** Only an owner's comments and labels direct the factory. Each
connection carries a list of GitHub user names that count as owners, set in the Console. With none
listed, the owner is the account the App is installed on, which works for a personal account and
means nobody for an organisation.

**The upload token.** GitHub takes a picture for a pull request's text only from a person's
token, not from an App (`factory.modules.github.api.upload`). So the owner may give a GitHub
connection one personal access token, which the Engine uses for nothing but uploading evidence
(`factory.evidence`). It is kept as the connection's other secrets are, is never shown back, and
no agent ever sees it. When it is set, GitHub is asked whose it is, which shows that GitHub
accepts it; whether it may upload is only known from the first upload, and what the last upload
came to is kept on the connection and shown with it.
"""

from __future__ import annotations

import json
import secrets
import sqlite3
from typing import TYPE_CHECKING

from factory.auth import Refused
from factory.store import now

from . import api as github
from .api import GitHubApp, GitHubError
from .issues import owner_names as owner_names
from .issues import worker

if TYPE_CHECKING:
    from factory.engine import Engine

NOT_INSTALLED = "The App is not installed anywhere yet. Install it on your account or organisation, then check again."
UPLOAD = "evidence_upload"  # in a connection's settings: whether it has an upload token, and its last upload
NOT_CHECKED = (
    "Not checked: whether that account may push to your repositories, and whether GitHub takes an upload "
    "from this token. The first picture on a pull request shows both, and what came of it is shown here."
)


def screen() -> dict:
    return {
        "title": "Add a connection",
        "description": "GitHub makes an App for this factory, asks you to confirm it, and sends you back here.",
        "note": (
            "When GitHub has sent you back, the connection is in the list with one step left. "
            "Install the App on your account or organisation."
        ),
        "submit": "Connect GitHub",
        "submitting": "Opening GitHub…",
        "fields": [],
        "alternative": {
            "title": "Connect an App you made yourself",
            "description": "To connect a GitHub App you made by hand, paste its App ID and private key here.",
            "submit": "Connect this App",
            "submitting": "Connecting…",
            "fields": [
                {
                    "name": "app_id",
                    "kind": "text",
                    "numeric": True,
                    "label": "App ID",
                    "description": "The number shown as App ID on the App's settings page on GitHub.",
                },
                {
                    "name": "private_key",
                    "kind": "long_text",
                    "label": "Private key",
                    "description": (
                        "The whole contents of a private key file made on the App's settings page on GitHub, "
                        "from its first line to its last. The factory signs in as the App with it."
                    ),
                    "placeholder": "-----BEGIN RSA PRIVATE KEY-----",
                    "rows": 6,
                },
            ],
        },
    }


def view(settings: dict) -> dict:
    page = settings.get("html_url", "")
    kept = settings.get(UPLOAD) or {}
    return {
        "details": {
            "app_name": settings.get("name", ""),
            "app_url": page,
            "install_url": f"{page}/installations/new" if page else "",
            "installed": bool(settings.get("installation_id")),
            "account": settings.get("account", ""),
            "account_type": settings.get("account_type", ""),
        },
        "worker": worker(settings),
        "owners_needed": settings.get("account_type") == "Organization" and not settings.get("owners"),
        UPLOAD: {
            "token_set": bool(kept.get("token_set")),
            "ok": kept.get("ok"),
            "message": kept.get("message"),
            "at": kept.get("at"),
        },
    }


def forget(engine: Engine, connection_id: int) -> None:
    """Discard both cached roles when an installation changes or is removed."""
    from . import runtime

    runtime(engine).apps.pop(connection_id, None)
    engine.forget_host(connection_id)


def upload_secret(connection_id: int) -> str:
    """Where a connection's upload token is kept, among the secrets."""
    return f"github:{connection_id}:evidence_token"


def _keep_upload(conn: sqlite3.Connection, connection_id: int, **changed: object) -> None:
    kept = conn.execute("SELECT settings FROM connections WHERE id = ?", (connection_id,)).fetchone()
    if kept is None:
        return
    settings = json.loads(kept["settings"])
    settings[UPLOAD] = (settings.get(UPLOAD) or {}) | changed
    conn.execute("UPDATE connections SET settings = ? WHERE id = ?", (json.dumps(settings), connection_id))


def uploaded(engine: Engine, connection_id: int, ok: bool, message: str) -> None:
    """Keep what the last upload of evidence came to, for the connection's page."""
    with engine.store.write() as conn:
        _keep_upload(conn, connection_id, ok=ok, message=message[:600], at=now())


async def check_token(token: str) -> str:
    if not 20 <= len(token) <= 400 or any(mark.isspace() or not mark.isprintable() for mark in token):
        raise Refused("bad_token", "Paste the whole personal access token, and nothing else.")
    try:
        login = await github.whose(token)
    except GitHubError as problem:
        if problem.status in (401, 403):
            words = f"GitHub did not accept that token ({problem.status}). Make a new one and paste it whole."
            raise Refused("bad_token", words) from None
        raise Refused("github_error", f"The token could not be checked: {problem}. Try again.", 502) from None
    except Exception as problem:  # noqa: BLE001 - GitHub could not be asked: nothing is kept
        words = f"GitHub could not be reached to check the token ({type(problem).__name__}). Try again."
        raise Refused("github_error", words, 502) from None
    return f"GitHub accepts the token, as {login or 'an account it did not name'}. {NOT_CHECKED}"


def save_token(conn: sqlite3.Connection, connection_id: int, token: str, checked: str) -> None:
    conn.execute(
        "INSERT INTO secrets (name, value, updated_at) VALUES (?, ?, ?) "
        "ON CONFLICT (name) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at",
        (upload_secret(connection_id), token, now()),
    )
    _keep_upload(conn, connection_id, token_set=True, ok=None, message=checked, at=now())


def clear_upload_token(engine: Engine, connection_id: int) -> None:
    with engine.store.write() as conn:
        conn.execute("DELETE FROM secrets WHERE name = ?", (upload_secret(connection_id),))
        _keep_upload(conn, connection_id, token_set=False, ok=None, message=None, at=None)


def _no_github_yet(conn: sqlite3.Connection) -> None:
    if conn.execute("SELECT 1 FROM connections WHERE kind = 'github'").fetchone():
        message = "GitHub is already connected. Remove that connection to connect another."
        raise Refused("github_connected", message, 409)


def github_app(engine: Engine, connection_id: int) -> tuple[GitHubApp, dict]:
    from factory.connections import _row

    row = _row(engine, connection_id)
    if row["kind"] != "github":
        raise Refused("not_github", "This is not a GitHub connection.", 409)
    with engine.store.read() as conn:
        key = conn.execute("SELECT value FROM secrets WHERE name = ?", (f"github:{connection_id}:pem",)).fetchone()
    settings = json.loads(row["settings"])
    return GitHubApp(settings["app_id"], key["value"]), settings


# --- creating the App ---------------------------------------------------------------------------


def github_start(engine: Engine, origin: str, notifications: bool = True) -> dict:
    """What the Console needs to send the owner to GitHub to create the factory's App.

    With a public address set, the App is described subscribed to the events the factory uses and
    with its notifications switched on and sent there. With none, or with `notifications=False`,
    it is described as it always was, with no events: the description known to work."""
    from factory import hooks  # noqa: PLC0415 - it uses this module

    origin = origin.rstrip("/")
    if not origin.startswith(("http://", "https://")):
        raise Refused("bad_origin", "The Console must say its own address, such as http://factory.example:8080.")
    state = secrets.token_urlsafe(16)
    with engine.store.write() as conn:
        _no_github_yet(conn)
        install = conn.execute("SELECT value FROM meta WHERE key = 'install_id'").fetchone()["value"]
        conn.execute(
            "INSERT INTO meta (key, value) VALUES ('github_state', ?) "
            "ON CONFLICT (key) DO UPDATE SET value = excluded.value",
            (state,),
        )
        where = hooks.address(conn)
    # The connection has no id until the App exists, so this address is a first one: the real one
    # is set on the App, with its secret, as soon as the App is kept (`_keep`).
    first = f"{where}{hooks.PREFIX}/github/0" if where else None
    described = github.manifest(origin, f"factory-{install[:6]}", first, notifications)
    return {"action": f"https://github.com/settings/apps/new?state={state}", "manifest": json.dumps(described)}


async def github_finish(engine: Engine, code: str, state: str) -> int:
    """GitHub sent the owner back with a code: swap it for the App, and keep the App."""
    with engine.store.read() as conn:
        expected = conn.execute("SELECT value FROM meta WHERE key = 'github_state'").fetchone()
    if not code or not expected or not secrets.compare_digest(expected["value"], state):
        raise Refused("bad_state", "That did not come from this factory's Connect GitHub step. Start it again.")
    made = await github.exchange(code)
    return await _keep(engine, made["id"], made["pem"], made, {"webhook_secret": made.get("webhook_secret")})


async def github_paste(engine: Engine, app_id: str, private_key: str) -> int:
    """The owner made an App by hand: check its id and key against GitHub, and keep it."""
    app_id, private_key = str(app_id).strip(), private_key.strip()
    if not app_id.isdigit() or "PRIVATE KEY" not in private_key:
        message = "Give the App's numeric id and its whole private key, including the BEGIN and END lines."
        raise Refused("bad_app", message)
    try:
        made = await GitHubApp(app_id, private_key + "\n").as_app("GET", "/app")
    except (GitHubError, ValueError) as problem:
        raise Refused("bad_app", f"GitHub did not accept that id and key: {problem}") from problem
    return await _keep(engine, app_id, private_key + "\n", made, {})


async def _keep(engine: Engine, app_id: object, pem: str, made: dict, more_secrets: dict) -> int:
    settings = {
        "app_id": str(app_id),
        "slug": made.get("slug", ""),
        "name": made.get("name", ""),
        "html_url": made.get("html_url", ""),
        "ok": False,
        "message": NOT_INSTALLED,
    }
    with engine.store.write() as conn:
        _no_github_yet(conn)
        connection_id = int(
            conn.execute(
                "INSERT INTO connections (kind, role, label, settings, created_at) "
                "VALUES ('github', 'code_host', ?, ?, ?)",
                (f"GitHub ({settings['name'] or settings['slug']})", json.dumps(settings), now()),
            ).lastrowid
        )
        for name, value in {"pem": pem, **more_secrets}.items():
            if value:
                conn.execute(
                    "INSERT INTO secrets (name, value, updated_at) VALUES (?, ?, ?)",
                    (f"github:{connection_id}:{name}", value, now()),
                )
        conn.execute("DELETE FROM meta WHERE key = 'github_state'")
    await refresh(engine, connection_id)
    from factory import hooks  # noqa: PLC0415 - it uses this module

    try:  # with a public address already set, the App is told it straight away
        await hooks.set_up(engine, connection_id)
    except Exception:  # noqa: BLE001, S110 - the connection is made either way; its checks say what is missing
        pass
    return connection_id


# --- where it is installed ----------------------------------------------------------------------


async def refresh(engine: Engine, connection_id: int) -> None:
    """Ask GitHub where the App is installed, and keep the answer."""
    app_, settings = github_app(engine, connection_id)
    try:
        installations = await app_.as_app("GET", "/app/installations")
        if installations:
            first = installations[0]
            where = first["account"]["login"]
            settings |= {"installation_id": first["id"], "account": where, "ok": True, "message": ""}
            settings["account_type"] = first["account"].get("type", "")  # an organisation is nobody's own account
            if not settings.get("bot_id") and settings.get("slug"):
                try:  # the App's own user id, for the address its commits carry; it works without
                    bot = await app_.installed(first["id"], "GET", f"/users/{settings['slug']}%5Bbot%5D")
                    settings["bot_id"] = bot.json()["id"]
                except GitHubError:
                    pass
        else:
            settings |= {"installation_id": None, "account": "", "ok": False, "message": NOT_INSTALLED}
        heard = now()
    except GitHubError as problem:
        settings |= {"ok": False, "message": str(problem)}
        heard = None
    with engine.store.write() as conn:
        # Only what this check learned is written: the owners listed meanwhile are kept as they are.
        kept = json.loads(conn.execute("SELECT settings FROM connections WHERE id = ?", (connection_id,)).fetchone()[0])
        settings["owners"] = kept.get("owners") or []
        settings["worker"] = kept.get("worker", "")
        if UPLOAD in kept:  # so is the upload token's state, and what the last upload came to
            settings[UPLOAD] = kept[UPLOAD]
        conn.execute(
            "UPDATE connections SET settings = ?, heard_at = coalesce(?, heard_at) WHERE id = ?",
            (json.dumps(settings), heard, connection_id),
        )
    forget(engine, connection_id)
