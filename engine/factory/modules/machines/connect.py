"""An owner's one-time SSH sign-in. Jobs and ordinary checks still accept only the factory's key."""

from __future__ import annotations

import asyncio
import json
import secrets
import shlex
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from factory.auth import Refused
from factory.procs import engine_env, run, stream

from . import machines, reach, runtime

if TYPE_CHECKING:
    from factory.engine import Engine

STALE = "The machine or confirmation changed or expired. Check the fingerprint again."
CHANGED = (
    "The SSH host key changed. No password was sent to the machine. Verify its identity separately before "
    "trusting a replacement in Diagnostics."
)
UNREACHABLE = "SSH did not answer. Check the host, port, firewall and SSH service, then try again."


@dataclass(frozen=True)
class Verification:
    target: tuple
    line: str
    fingerprint: str
    challenge: str
    expires: float
    confirmation: str = ""


def _target(machine) -> tuple:
    return tuple(machine[name] for name in ("host", "port", "user", "os", "host_key"))


async def fingerprint(engine: Engine, machine_id: int, owner: int) -> dict:
    """Read one key without trusting it. Never offer a replacement for a previously pinned key."""
    async with machines.lock(engine, machine_id):
        machine = machines.row(engine.store, machine_id)
        if machine["kind"] != "ssh":
            raise Refused("not_ssh", "Only an SSH machine can use a password.")
        pending = runtime(engine).verifications
        for key, saved in list(pending.items()):
            if saved.expires < time.monotonic() or key == (machine_id, owner):
                del pending[key]
        try:
            lines = await machines.scan(machine)
            pinned = machine["host_key"].splitlines()
            if pinned:
                if not set(pinned).issubset(lines):
                    raise Refused("host_changed", CHANGED, 409)
                lines = pinned
            line = next((line for line in lines if " ssh-ed25519 " in line), lines[0])
            result = await run(["ssh-keygen", "-lf", "-"], env=engine_env(), stdin=(line + "\n").encode())
            fields = result.out.split()
            if len(fields) < 4 or not fields[1].startswith("SHA256:"):
                raise RuntimeError
        except (OSError, RuntimeError):
            raise Refused("unreachable", UNREACHABLE) from None
        fingerprint = f"{fields[-1].strip('()')} {fields[1]}"
        challenge = secrets.token_urlsafe()
        pending[machine_id, owner] = Verification(
            _target(machine), line, fingerprint, challenge, time.monotonic() + 300
        )
        return {
            "host": machine["host"],
            "port": machine["port"],
            "user": machine["user"],
            "os": machine["os"],
            "fingerprint": fingerprint,
            "challenge": challenge,
        }


def _current(engine, machine_id, owner):
    machine = machines.row(engine.store, machine_id)
    saved = runtime(engine).verifications.get((machine_id, owner))
    if not saved or saved.expires < time.monotonic() or saved.target != _target(machine):
        raise Refused("verify_again", STALE, 409)
    return machine, saved


async def confirm(engine: Engine, machine_id: int, owner: int, challenge: str, fingerprint: str) -> str:
    """Only this second, password-free request can pin a new key and enable password entry."""
    async with machines.lock(engine, machine_id):
        machine, saved = _current(engine, machine_id, owner)
        if saved.confirmation or challenge != saved.challenge or fingerprint != saved.fingerprint:
            raise Refused("verify_again", STALE, 409)
        if not machine["host_key"]:
            with engine.store.write() as conn:
                conn.execute(
                    "UPDATE machines SET host_key = ?, host_key_prints = ? WHERE id = ?",
                    (saved.line + "\n", json.dumps([saved.fingerprint]), machine_id),
                )
            machine = machines.row(engine.store, machine_id)
        confirmation = secrets.token_urlsafe()
        runtime(engine).verifications[machine_id, owner] = Verification(
            _target(machine), saved.line, fingerprint, challenge, saved.expires, confirmation
        )
        return confirmation


# Keep the last old line intact even when the file has no final newline.
UNIX = """set -eu
umask 077
cd "$HOME"
mkdir -p .ssh
chmod 700 .ssh
file=.ssh/authorized_keys
touch "$file"
chmod 600 "$file"
if ! grep -Fqx "$line" "$file"; then
    if [ -s "$file" ] && [ -n "$(tail -c 1 "$file")" ]; then printf "\\n" >> "$file"; fi
    printf "%s\\n" "$line" >> "$file"
fi
echo factory-installed
"""

WINDOWS = (
    reach.PS_HEAD
    + r"""
$identity = [Security.Principal.WindowsIdentity]::GetCurrent()
$admin = $identity.Groups.Value -contains 'S-1-5-32-544'
if ($admin) {
    $file = Join-Path $env:ProgramData 'ssh\administrators_authorized_keys'
} else {
    $file = Join-Path $env:USERPROFILE '.ssh\authorized_keys'
}
[IO.Directory]::CreateDirectory((Split-Path $file)) | Out-Null
if (!(Test-Path -LiteralPath $file)) { New-Item -ItemType File -Path $file | Out-Null }
if ($admin) {
    $acl = New-Object Security.AccessControl.FileSecurity
    $acl.SetAccessRuleProtection($true, $false)
    foreach ($sid in 'S-1-5-32-544','S-1-5-18') {
        $who = [Security.Principal.SecurityIdentifier]::new($sid)
        $acl.AddAccessRule([Security.AccessControl.FileSystemAccessRule]::new($who,'FullControl','Allow'))
    }
    Set-Acl -LiteralPath $file -AclObject $acl
}
$text = [IO.File]::ReadAllText($file)
if (($text -split "`r?`n") -cnotcontains $line) {
    if ($text -and !$text.EndsWith("`n")) { $line = "`r`n" + $line }
    [IO.File]::AppendAllText($file, $line + "`r`n", [Text.Encoding]::ASCII)
}
Write-Output 'factory-installed'
"""
)


def command(system: str, line: str) -> str:
    if system == "windows":
        return reach.powershell_command("$line = '" + line.replace("'", "''") + "'\n" + WINDOWS)
    return "sh -c " + shlex.quote("line=" + shlex.quote(line) + "\n" + UNIX)


async def _sign_in(machine, host_line: str, remote: str, password: str) -> None:
    """An isolated known_hosts file, a single password prompt and no raw SSH output in diagnostics."""
    with tempfile.TemporaryDirectory() as folder:
        known = Path(folder) / "known_hosts"
        known.write_text(host_line + "\n")
        channel = str(Path(folder) / "askpass")
        env = engine_env(
            {
                "SSH_ASKPASS": str(Path(__file__).with_name("askpass.py")),
                "SSH_ASKPASS_REQUIRE": "force",
                "FACTORY_ASKPASS_SOCKET": channel,
            }
        )
        argv = ["ssh", "-F", "/dev/null", "-T", "-p", str(machine["port"]), "-l", machine["user"]]
        for option in (
            "StrictHostKeyChecking=yes",
            f'UserKnownHostsFile="{known}"',
            "GlobalKnownHostsFile=/dev/null",
            "UpdateHostKeys=no",
            "IdentityAgent=none",
            "PubkeyAuthentication=no",
            "KbdInteractiveAuthentication=no",
            "PreferredAuthentications=password",
            "PasswordAuthentication=yes",
            "NumberOfPasswordPrompts=1",
            "ConnectTimeout=10",
            "LogLevel=ERROR",
        ):
            argv.extend(["-o", option])
        sent = False

        def answer(reader, writer):
            nonlocal sent
            if not sent:
                sent = True
                writer.write(password.encode() + b"\n")
            writer.close()

        output = bytearray()

        def collect(chunk):
            output.extend(chunk[: max(0, 4096 - len(output))])

        async with await asyncio.start_unix_server(answer, path=channel):
            code, error = await stream([*argv, machine["host"], remote], collect, env=env, merge_errors=False)
    if code == 0 and b"factory-installed" in output.splitlines():
        return
    if "Host key verification failed" in error or "HOST IDENTIFICATION HAS CHANGED" in error:
        raise Refused("host_changed", CHANGED, 409)
    if code == reach.LOST:
        if "Permission denied" in error:
            if not sent:
                raise Refused(
                    "password_disabled",
                    "SSH did not offer password sign-in. Add the key by hand or "
                    "ask the machine administrator to allow password sign-in, then retry.",
                )
            raise Refused(
                "password_refused",
                "Sign-in refused. Check the username and password and try again. The account may also be restricted.",
            )
        raise Refused("unreachable", UNREACHABLE)
    raise Refused(
        "install_failed",
        "Could not install the key. Check the user's key file and its permissions, then retry or add the key by hand.",
    )


async def install(engine: Engine, machine_id: int, owner: int, confirmation: str, password: str) -> None:
    async with machines.lock(engine, machine_id):
        machine, saved = _current(engine, machine_id, owner)
        if not saved.confirmation or confirmation != saved.confirmation:
            raise Refused("verify_again", STALE, 409)
        if not password or len(password.encode()) > 1024 or any(c in password for c in "\0\r\n"):
            raise Refused("bad_password", "Enter a non-empty, single-line machine password of at most 1024 bytes.")
        pending = runtime(engine).verifications
        del pending[machine_id, owner]
        try:
            line = (await machines.key_view(engine))["authorized_keys_line"]
            remote = command(machine["os"], line)
            await asyncio.wait_for(_sign_in(machine, saved.line, remote, password), machines.CHECK_WITHIN)
        except (OSError, RuntimeError):
            raise Refused("setup_failed", "SSH setup could not finish. Check the connection and retry.") from None
        except Refused as error:
            if error.code == "password_refused":
                pending[machine_id, owner] = saved  # let the owner retry until the original confirmation expires
            raise
