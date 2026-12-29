"""The factory's settings: the few things the owner tunes, and the history of every change.

They live in the store, as one JSON value. Every change is written to the Engine's log in the
same transaction, with what it was, what it became, and who changed it.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Mapping
from urllib.parse import urlsplit

from factory import clock, modules, picks
from factory.agents.base import AgentAdapter
from factory.auth import Refused
from factory.store import now

MODULE_SETTINGS = {key: field for item in modules.PACKAGES for key, field in item.settings.items()}


def _empty_routing() -> dict:
    return {difficulty: {"order": [], "mappings": {}} for difficulty in picks.DIFFICULTIES}


DEFAULTS: dict = {
    "paused": False,  # start no new work; sessions already going carry on
    # How many agent sessions may be working at the same time. One that waits holds no slot: on the
    # owner, on its change's checks or approval, or on a connected machine (`Engine._next_session`).
    "slots": 1,
    "turn_minutes": 120,  # how long one turn may run before it is stopped
    "model_routing": _empty_routing(),
    "classify_tickets": True,
    "muted_kinds": [],  # kinds of notification the owner turned off
    # How long after a merge the factory watches what runs on the main branch (`factory.after_merge`).
    "after_merge_minutes": 60,
    # A public https address the owner brings, for incoming notifications only (`factory.hooks`).
    # None: the factory asks for changes on a timer, which is a full equal.
    "public_address": None,
    # Limits on each session's container (`factory.workbench`), used when one is made. 0 is no
    # limit. Memory and processors are not limited unless the owner says so: a limit set too low
    # makes real builds fail. A limit on processes is always there.
    "session_memory_mb": 0,  # megabytes of memory, with no swap beyond it
    "session_cpus": 0,  # processors, which may be a fraction
    "session_processes": 4096,  # processes and threads at once
    # Whether the Engine checks the registry every 15 minutes for a newer version
    # (`factory.version`). The owner can still ask at any time.
    "version_check": True,
    "version_auto_update": False,  # installing a build always requires an explicit opt-in
    # How long one build of a repository's image may take before it is stopped (`factory.images`).
    "image_build_minutes": 20,
    # The cleanup (`factory.cleanup`): once a day the factory removes the working copies of
    # sessions that ended more than `cleanup_days` days ago and whose ticket is finished, and its
    # own images that nothing needs. The owner can also run it at any time.
    "cleanup_on": True,
    "cleanup_hour": 4,  # the hour of the day it runs, on the factory's clock
    "cleanup_days": 7,
    # The time zone the factory's days and the hours of its daily work are counted in, by name, such
    # as "Pacific/Auckland" (`factory.clock`). None: the zone the Engine's process runs in.
    "time_zone": None,
    **{key: field.default for key, field in MODULE_SETTINGS.items()},
}
PUBLIC_ADDRESS = (
    "The public address is an https address with nothing after its path, such as https://factory.example.com. "
    "Leave it empty to have none."
)


def checked_address(value: object) -> str | None:
    """A public address as it is kept: https, lower-case, no slash at its end. None for none.

    The refusal never repeats what was given: it may hold a password."""

    def refuse(fault: str) -> Refused:
        return Refused("bad_address", f"{fault} {PUBLIC_ADDRESS}")

    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    if not isinstance(value, str) or len(value) > 300 or any(mark.isspace() for mark in value.strip()):
        raise refuse("That is not an address.")
    try:
        parts = urlsplit(value.strip())
        port = parts.port
    except ValueError as problem:
        raise refuse("That is not an address.") from problem
    if parts.scheme.lower() != "https":
        raise refuse("The public address must start with https://: a code host sends notifications nowhere else.")
    if "@" in parts.netloc:
        raise refuse("The public address must not hold a user name or a password.")
    if parts.query or "?" in value:
        raise refuse("The public address must not hold a query (a `?` and what follows).")
    if parts.fragment or "#" in value:
        raise refuse("The public address must not hold a fragment (a `#` and what follows).")
    if not parts.hostname:
        raise refuse("The public address names no server.")
    host = parts.netloc.lower().removesuffix(":443") if port == 443 else parts.netloc.lower()
    return f"https://{host}{parts.path.rstrip('/')}"


def _stored(conn: sqlite3.Connection) -> dict:
    row = conn.execute("SELECT value FROM meta WHERE key = 'settings'").fetchone()
    return json.loads(row["value"]) if row else {}


def _save(conn: sqlite3.Connection, values: dict) -> None:
    conn.execute(
        "INSERT INTO meta (key, value) VALUES ('settings', ?) ON CONFLICT (key) DO UPDATE SET value = excluded.value",
        (json.dumps(values),),
    )


def seed_routing(conn: sqlite3.Connection, adapters: Mapping[str, AgentAdapter]) -> None:
    """Upgrade the old default once, or wait until the first successful account check.

    A saved table, even a completely empty one, belongs to the owner from then on.
    """
    stored = _stored(conn)
    if "model_routing" in stored:
        return
    default = stored.pop("default_pick", None)
    if default:
        mappings = {default["agent"]: default}
    else:
        checked = {row["agent"] for row in conn.execute("SELECT agent FROM accounts WHERE last_check_ok = 1")}
        mappings = {name: {"agent": name, "model": None, "level": None} for name in adapters if name in checked}
        if not mappings:
            return
    routing = _empty_routing()
    for difficulty in picks.DIFFICULTIES:
        if difficulty != "premium":
            routing[difficulty] = {"order": list(mappings), "mappings": mappings}
    _save(conn, stored | {"model_routing": routing})


def _current(stored: dict) -> dict:
    current = DEFAULTS | {"model_routing": _empty_routing()} | stored
    current.pop("default_pick", None)
    return current


def read(conn: sqlite3.Connection) -> dict:
    return _current(_stored(conn))


def _checked(name: str, value: object, adapters: Mapping[str, AgentAdapter], kinds: set[str]) -> object:
    if name not in DEFAULTS:
        raise Refused("no_such_setting", f"There is no setting called {name}. The settings are: {', '.join(DEFAULTS)}.")
    kind = MODULE_SETTINGS[name].kind if name in MODULE_SETTINGS else name
    if name in ("paused", "classify_tickets") and isinstance(value, bool):
        return value
    if name == "slots" and isinstance(value, int) and not isinstance(value, bool) and 1 <= value <= 20:
        return value
    if name == "turn_minutes" and isinstance(value, int) and not isinstance(value, bool) and 5 <= value <= 1440:
        return value
    if kind == "minutes" and isinstance(value, int) and not isinstance(value, bool) and 1 <= value <= 1440:
        return value
    if kind == "pick":
        return picks.checked(value, adapters)  # refuses with `bad_pick`, naming what the agent offers
    if name == "after_merge_minutes" and isinstance(value, int) and not isinstance(value, bool) and 5 <= value <= 1440:
        return value
    if kind in ("switch", "version_check", "version_auto_update", "cleanup_on") and isinstance(value, bool):
        return value
    if kind in ("hour", "cleanup_hour") and isinstance(value, int) and not isinstance(value, bool):
        if 0 <= value <= 23:
            return value
    if name == "muted_kinds" and isinstance(value, list) and all(isinstance(k, str) and k in kinds for k in value):
        return sorted(set(value))
    if name == "public_address":
        return checked_address(value)  # refuses with `bad_address`, naming the fault
    if name == "time_zone":
        if value is None or value == "":
            return None
        if isinstance(value, str) and value in clock.names():
            return value
        raise Refused(
            "bad_setting",
            "time_zone must be the name of a time zone this server knows, such as Pacific/Auckland or "
            f"Europe/London, or empty for the server's own clock. Got {value!r}.",
        )
    whole = isinstance(value, int) and not isinstance(value, bool)
    if kind in ("session_memory_mb", "memory") and whole and (value == 0 or 256 <= value <= 4_194_304):
        return value
    if name == "session_cpus" and (whole or isinstance(value, float)) and (value == 0 or 0.1 <= value <= 1024):
        return value
    if name == "session_processes" and whole and 64 <= value <= 4_194_304:
        return value
    if name == "image_build_minutes" and whole and 1 <= value <= 240:
        return value
    if name == "cleanup_days" and whole and 1 <= value <= 365:
        return value
    rules = {
        "paused": "true or false",
        "classify_tickets": "true or false",
        "slots": "a whole number from 1 to 20",
        "turn_minutes": "a whole number of minutes from 5 to 1440",
        "minutes": "a whole number of minutes from 1 to 1440",
        "muted_kinds": f"a list of kinds from {', '.join(sorted(kinds))}",
        "after_merge_minutes": "a whole number of minutes from 5 to 1440",
        "switch": "true or false",
        "hour": "a whole number from 0 to 23, the hour of the day on the factory's clock",
        "session_memory_mb": "0 for no limit, or a whole number of megabytes from 256",
        "session_cpus": "0 for no limit, or a number of processors from 0.1, such as 2 or 1.5",
        "session_processes": "a whole number from 64",
        "memory": "0 for no limit, or a whole number of megabytes from 256",
        "version_check": "true or false",
        "version_auto_update": "true or false",
        "image_build_minutes": "a whole number of minutes from 1 to 240",
        "cleanup_on": "true or false",
        "cleanup_hour": "a whole number from 0 to 23, the hour of the day on the factory's clock",
        "cleanup_days": "a whole number of days from 1 to 365",
    }
    raise Refused("bad_setting", f"{name} must be {rules[kind]}. Got {value!r}.")


def _hours() -> list[str]:
    """The settings that name an hour of the day on the factory's clock."""
    return ["cleanup_hour", *(key for key, field in MODULE_SETTINGS.items() if field.kind == "hour")]


def change(
    conn: sqlite3.Connection, changes: dict, by: str, adapters: Mapping[str, AgentAdapter], kinds: set[str]
) -> dict:
    """Change some settings, and log each one that actually changed."""
    stored = _stored(conn)
    current = _current(stored)
    for name, value in changes.items():
        if name == "model_routing":
            value = picks.checked_routing(value, current[name], adapters)
            stored.pop("default_pick", None)
        elif name == "muted_kinds":
            # A smaller build cannot edit an absent feature's preference, even by omission.
            missing = set(current[name]) - kinds
            value = sorted(missing.union(_checked(name, value, adapters, kinds | missing)))
        else:
            value = _checked(name, value, adapters, kinds)
        # Only persist settings supplied by the caller. Saving an unrelated setting must
        # leave the first account check free to seed routing.
        stored[name] = value
        if current[name] == value:
            continue
        if name == "time_zone":
            # The daily work keeps its moment: each hour is said again on the new clock, unless
            # the same change sets it too.
            for hour in _hours():
                said = clock.moved(current[hour], clock.zone(current[name]), clock.zone(value))
                if hour in changes or said == current[hour]:
                    continue
                details = {"from": current[hour], "to": said, "by": by}
                conn.execute(
                    "INSERT INTO events (at, kind, subject, details) VALUES (?, 'setting_changed', ?, ?)",
                    (now(), hour, json.dumps(details)),
                )
                stored[hour] = current[hour] = said
        if name == "classify_tickets" and not value:
            conn.execute(
                "UPDATE tickets SET classification = NULL WHERE json_extract(classification, '$.status') = 'assessing'"
            )
        details = {"from": current[name], "to": value, "by": by}
        conn.execute(
            "INSERT INTO events (at, kind, subject, details) VALUES (?, 'setting_changed', ?, ?)",
            (now(), name, json.dumps(details)),
        )
        current[name] = value
    if current["version_auto_update"] and not current["version_check"]:
        raise Refused("checks_required", "Automatic installs require automatic checks. Turn on checks first.")
    _save(conn, stored)
    return current


def history(conn: sqlite3.Connection) -> list[dict]:
    rows = conn.execute(
        "SELECT at, subject, details FROM events WHERE kind = 'setting_changed' ORDER BY id DESC LIMIT 200"
    )
    return [{"at": r["at"], "name": r["subject"], **json.loads(r["details"])} for r in rows]
