"""Project environment variables. Only a turn reads the values from the store's secrets."""

import re
import sqlite3

from factory.auth import Refused
from factory.store import now

# A container turn passes its environment through the Docker client. Protect the client,
# shell and program loaders as well as the factory's own variables and provider sign-ins.
RESERVED = frozenset("""
    PATH HOME LANG LANGUAGE TZ USER LOGNAME SHELL TERM PWD OLDPWD SHLVL _ TMP TMPDIR TEMP
    ENV IFS CDPATH PS1 PS2 PS4 SHELLOPTS BASHOPTS PROMPT_COMMAND HISTFILE
    HTTP_PROXY HTTPS_PROXY ALL_PROXY NO_PROXY FTP_PROXY SSL_CERT_FILE SSL_CERT_DIR
    REQUESTS_CA_BUNDLE CURL_CA_BUNDLE
    GODEBUG GOMAXPROCS GOTRACEBACK GOENV GOPATH GOROOT BROWSER EDITOR VISUAL
    GLIBC_TUNABLES GCONV_PATH LOCPATH NLSPATH LOCALDOMAIN RES_OPTIONS HOSTALIASES
    RUST_LOG RUST_BACKTRACE RUST_LIB_BACKTRACE RUST_MIN_STACK BUN_OPTIONS BUN_INSTALL
    GH_TOKEN GITHUB_TOKEN GH_ENTERPRISE_TOKEN GITHUB_ENTERPRISE_TOKEN
""".split())
PREFIXES = (
    "FACTORY_", "FOREMAN_", "GIT_", "DOCKER_", "BUILDKIT_", "COMPOSE_", "CONTAINERD_",
    "CLAUDE_", "ANTHROPIC_", "CODEX_", "OPENAI_", "SSH_", "SUDO_", "XDG_", "LC_",
    "LD_", "DYLD_", "BASH_", "PYTHON", "NODE_", "OTEL_", "AWS_", "AZURE_", "GOOGLE_APPLICATION_",
)


def problem(name: str) -> str:
    if not name:
        return "Enter a variable name."
    if name[0].isdigit():
        return "A name can’t start with a digit. Start with a letter or underscore."
    if not re.fullmatch(r"[A-Za-z_][A-Za-z_0-9]*", name):
        return "Use only letters A–Z or a–z, digits and underscores. Spaces and dashes aren’t allowed."
    if name.upper() in RESERVED or name.upper().startswith(PREFIXES):
        return f"{name} is reserved for running sessions. Choose a different name."
    return ""


def _prefix(project_id: int) -> str:
    return f"project:{project_id}:variable:"


def listing(conn: sqlite3.Connection, project_id: int) -> list[dict]:
    prefix = _prefix(project_id)
    rows = conn.execute("SELECT name, updated_at FROM secrets WHERE name GLOB ? ORDER BY name", (prefix + "*",))
    return [{"name": row["name"][len(prefix):], "updated_at": row["updated_at"]} for row in rows]


def save(conn: sqlite3.Connection, project_id: int, name: str, value: str, replace: bool) -> None:
    if why := problem(name):
        raise Refused("bad_variable_name", why)
    if "\0" in value:
        raise Refused("bad_variable_value", "An environment variable can’t contain a null character.")
    key = _prefix(project_id) + name
    if replace:
        updated = conn.execute("UPDATE secrets SET value = ?, updated_at = ? WHERE name = ?", (value, now(), key))
        if not updated.rowcount:
            raise Refused("no_variable", "This variable no longer exists. Add it again.", 404)
    else:
        added = conn.execute(
            "INSERT INTO secrets (name, value, updated_at) VALUES (?, ?, ?) ON CONFLICT(name) DO NOTHING",
            (key, value, now()),
        )
        if not added.rowcount:
            raise Refused("variable_exists", f"{name} already exists. Use the pencil to replace its value.", 409)


def remove(conn: sqlite3.Connection, project_id: int, name: str) -> None:
    if not conn.execute("DELETE FROM secrets WHERE name = ?", (_prefix(project_id) + name,)).rowcount:
        raise Refused("no_variable", "This variable no longer exists.", 404)


def clear(conn: sqlite3.Connection, project_id: int) -> None:
    conn.execute("DELETE FROM secrets WHERE name GLOB ?", (_prefix(project_id) + "*",))


def for_turn(conn: sqlite3.Connection, project_id: int, kind: str) -> dict[str, str]:
    if kind not in ("ship", "plan"):
        return {}
    prefix = _prefix(project_id)
    rows = conn.execute("SELECT name, value FROM secrets WHERE name GLOB ? ORDER BY name", (prefix + "*",))
    env = {}
    for row in rows:
        name = row["name"][len(prefix):]
        if not problem(name):  # recheck older stores against today's reserved names
            env[name] = row["value"]
    return env
