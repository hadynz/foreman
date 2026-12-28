"""Temporary Windows enrollment. One Engine, one event loop, no credentials in URLs or on disk."""

from __future__ import annotations

import asyncio
import base64
import hashlib
import ipaddress
import json
import re
import secrets
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field

from factory import auth, modules, work
from factory.auth import Refused
from factory.engine import Engine
from factory.store import now

from . import machines, reach, runtime

LIFETIME = 15 * 60
INVALID = "This command was used, expired or cancelled. Get a new command in Machines."
FAILURES = {
    "install": "Windows could not install OpenSSH Server. Check Windows Update or ask your administrator for "
    "matching offline Features on Demand media, then get a new command.",
    "restart": "Windows needs a restart to finish installing OpenSSH Server. Restart and get a new command.",
    "setup": "Windows setup stopped. Check administrator approval, the SSH service and firewall, then retry.",
    "account": "Use a local Windows account with a simple sign-in name, or switch to manual setup.",
}


class Start(BaseModel):
    model_config = ConfigDict(extra="forbid")
    origin: str = Field(max_length=300)
    project_id: int | None = None


class Report(BaseModel):
    model_config = ConfigDict(extra="forbid")
    token: str = Field(max_length=64)
    error: str = Field(default="", max_length=24)
    name: str = Field(default="", max_length=40)
    user: str = Field(default="", max_length=64)
    addresses: list[str] = Field(default_factory=list, max_length=16)
    host_key: str = Field(default="", max_length=512)


@dataclass
class Join:
    id: str
    origin: str
    project_id: int | None
    expires: float
    code_hash: bytes | None
    token_hash: bytes | None = None
    stage: str = "waiting"
    message: str = "Waiting for Windows to download the script."
    machine_id: int | None = None

    def update(self, stage: str, message: str):
        self.stage, self.message = stage, message

    def expire(self):
        if self.stage in ("waiting", "installing") and time.monotonic() >= self.expires:
            self.code_hash = self.token_hash = None
            self.update("failed", "This command expired. Get a new command.")


def start(engine: Engine, owner: auth.Owner, body: Start) -> dict:
    # The browser knows the external scheme and port even behind a proxy. Never interpolate
    # arbitrary URL text into PowerShell, or take the callback from the unauthenticated request.
    origin = body.origin
    try:
        parsed = urlsplit(origin)
        valid = re.fullmatch(r"https?://(?:[a-zA-Z0-9.-]+|\[[a-fA-F0-9:]+\])(?::[0-9]+)?", origin)
        if not valid or not parsed.hostname or parsed.port == 0:
            raise ValueError
    except ValueError:
        raise Refused("bad_origin", "Open the Console at its HTTP or HTTPS network address.") from None
    if body.project_id is not None:
        with engine.store.read() as conn:
            work.project(conn, body.project_id)
    state = runtime(engine)
    previous = state.joins.get(owner.id)
    if previous and previous.stage == "checking":
        raise Refused("join_busy", "Wait for the current Windows check to finish.", 409)
    code = auth.new_code()
    join = Join(
        secrets.token_hex(12),
        origin,
        body.project_id,
        time.monotonic() + LIFETIME,
        hashlib.sha256(code.encode()).digest(),
    )
    state.joins[owner.id] = join
    return {"id": join.id, "command": f"irm {origin}/join -Method Post -Body '{code}' | iex"}


def status(engine: Engine, owner: auth.Owner, join_id: str) -> dict:
    join = runtime(engine).joins.get(owner.id)
    if not join or join.id != join_id:
        return {"stage": "failed", "message": INVALID}
    join.expire()
    result = {"stage": join.stage, "message": join.message}
    if join.machine_id and join.stage == "done":
        with engine.store.read() as conn:
            row = conn.execute("SELECT * FROM machines WHERE id = ?", (join.machine_id,)).fetchone()
            if row:
                result["machine"] = machines.view(conn, row)
    return result


def redeem(engine: Engine, value: bytes, source: str, *, download: bool) -> Join:
    # Compare and consume without yielding. Two simultaneous requests cannot both win.
    state = runtime(engine)
    if state.join_attempts.wait_left(source):
        raise Refused("too_many_attempts", "Wait a minute before trying again.", 429)
    digest = hashlib.sha256(value).digest()
    for join in state.joins.values():
        join.expire()
        expected = join.code_hash if download else join.token_hash
        if expected and secrets.compare_digest(expected, digest):
            join.code_hash = join.token_hash = None
            state.join_attempts.right(source)
            return join
    state.join_attempts.wrong(source)
    raise Refused("invalid_join", INVALID, 410)


async def script(engine: Engine, code: bytes, source: str) -> str:
    join = redeem(engine, code.strip().upper(), source, download=True)
    join.update("installing", "Waiting for administrator approval and OpenSSH setup on Windows.")
    try:
        line = (await machines.key_view(engine))["authorized_keys_line"]
    except Exception:
        join.update("failed", "Could not prepare the factory’s SSH key. Check the server and retry.")
        raise
    join.expire()
    if join not in runtime(engine).joins.values() or join.stage != "installing":
        raise Refused("invalid_join", INVALID, 410)
    token = secrets.token_urlsafe(32)
    join.token_hash = hashlib.sha256(token.encode()).digest()
    template = Path(__file__).with_name("join.ps1").read_text()
    return template.replace("{origin}", join.origin).replace("{token}", token).replace("{line}", line)


def addresses(values: list[str]) -> list[str]:
    result = []
    for raw in values:
        if "%" in raw or len(raw) > 45:
            continue
        try:
            ip = ipaddress.ip_address(raw)
        except ValueError:
            continue
        if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
            ip = ip.ipv4_mapped
        if ip.is_loopback or ip.is_link_local or ip.is_unspecified or ip.is_multicast or ip.is_reserved:
            continue
        if str(ip) not in result:
            result.append(str(ip))
    return result[:6]


def host_key(value: str) -> tuple[str, str]:
    # Only an Ed25519 public key. No host patterns, options, additional lines or comments.
    parts = value.split()
    if len(parts) != 2 or parts[0] != "ssh-ed25519":
        raise ValueError
    raw = base64.b64decode(parts[1], validate=True)
    if len(raw) != 51 or not raw.startswith(b"\0\0\0\x0bssh-ed25519\0\0\0\x20"):
        raise ValueError
    fingerprint = base64.b64encode(hashlib.sha256(raw).digest()).decode().rstrip("=")
    return " ".join(parts), f"ED25519 SHA256:{fingerprint}"


async def answers(engine: Engine, host: str, report: Report, key: str) -> bool:
    identity = await machines.ensure_key(engine)
    with tempfile.TemporaryDirectory(dir=runtime(engine).ssh_dir) as folder:
        pin = Path(folder) / "known_hosts"
        pin.write_text(f"{host} {key}\n")
        there = reach.Reach(
            report.name, "ssh", "factory-work", "sh", False, host, 22, report.user, identity, pin, system="windows"
        )
        try:
            code, said = await asyncio.wait_for(there.ask(reach.CHECK), 12)
        except TimeoutError:
            return False
        return code == 0 and "factory-ok" in said


def register(engine: Engine, join: Join, report: Report, host: str, key: str, fingerprint: str) -> int:
    with engine.store.write() as conn:
        modules.require(conn, "machines")
        if join.project_id is not None:
            work.project(conn, join.project_id)
        for row in conn.execute("SELECT * FROM machines"):
            same_key = any(line.split()[1:3] == key.split() for line in row["host_key"].splitlines())
            same_address = row["host"] == host and row["port"] == 22
            if same_key and same_address and row["user"].lower() == report.user.lower() and row["os"] == "windows":
                machine_id = row["id"]
                break
            if same_key or same_address or row["name"].lower() == report.name.lower():
                raise Refused(
                    "conflict",
                    "A saved machine has this name, address or key. Check its settings "
                    "in Machines before trying again. Its saved key and access are unchanged.",
                )
        else:
            cur = conn.execute(
                "INSERT INTO machines (name, kind, os, user, host, host_key, host_key_prints, created_at) "
                "VALUES (?, 'ssh', 'windows', ?, ?, ?, ?, ?)",
                (report.name, report.user, host, f"{host} {key}\n", json.dumps([fingerprint]), now()),
            )
            machine_id = int(cur.lastrowid)
        if join.project_id is not None:
            conn.execute(
                "INSERT OR IGNORE INTO machine_projects (machine_id, project_id) VALUES (?, ?)",
                (machine_id, join.project_id),
            )
        return machine_id


async def finish(engine: Engine, join: Join, report: Report):
    try:
        if not machines.NAME.fullmatch(report.name) or not machines.USER.fullmatch(report.user):
            raise Refused("bad_account", FAILURES["account"])
        key, fingerprint = host_key(report.host_key)
        for host in addresses(report.addresses):
            if await answers(engine, host, report, key):
                break
        else:
            raise Refused(
                "no_match",
                "No reported address accepted the factory login with this PC’s host key. "
                "Check port 22 and the Windows account, or use manual setup with a reachable address.",
            )
        if join not in runtime(engine).joins.values():
            return
        join.machine_id = register(engine, join, report, host, key, fingerprint)
        join.message = "Connected over SSH. Checking tools, folder and desktop."
        await machines.check(engine, join.machine_id)
        join.update("done", "Machine check finished.")
    except Refused as problem:
        join.update("failed", problem.message)
    except ValueError:
        join.update("failed", "Windows did not send a valid SSH host key. Check OpenSSH and retry.")
    except Exception:
        join.update("failed", "The server could not check this PC. Check the SSH tools and retry in Machines.")
