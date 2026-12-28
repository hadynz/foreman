"""Connected machines: other computers the server can run single steps on.

An agent's session never moves to one. The owner registers a machine with a name, how the server
reaches it, its operating system, what it offers (short words such as `xcode`; its operating
system counts as one), how many jobs it runs at once, notes for the agents that use it, and which
projects may use it.

**Access is per project, and the owner gives it.** A machine is open to the projects the owner
chose for it, and to no other: a session of another project is not told that the machine exists,
and is refused if it names it, in words that say no more than that no machine of that name is open
to its project. The choice is kept here, in the store, and never in a file of a repository: an
agent can change such a file. A new machine is open to no project until the owner chooses, and a
repository that moves into another project has the machines of the project it joins, and no other.

**Notes** are the owner's own words about one machine, for the agents of the projects it is open
to: where a program is installed, the helper scripts kept on it, what not to touch. How a
repository's code is built or tested on such a machine is that repository's business, and stays
in its own instructions for agents.

The server reaches a machine over SSH with the system's own `ssh`, as the factory and never as
the owner:

- **The factory's key.** One ed25519 key pair per factory, made the first time it is needed and
  kept in a folder only the Engine's user can read. The owner adds its public half by hand or with a
  password used once over HTTPS. Agents never hold it: the `factory` command is their only way in.
- **The machine's host key** is pinned at confirmation or at the first ordinary check, and must
  match from then on. A machine that answers with another key is refused until the owner checks
  it again and says to forget the pinned one.
- Nothing of the owner's own SSH setup is used: no config file, no agent, no other key.

What the Engine runs on a machine is in `factory.modules.machines` (the five steps of a job) and
`factory.modules.machines` (a job inside the signed-in user's desktop session).

**A check verifies by doing,** a line for each thing, in order: SSH answers; the tools are there
and the folder can be written; the machine's user is signed in to a desktop that is not locked; a
tiny desktop job really runs inside that desktop and is removed; a picture of the desktop is
taken, and kept for the machine's page. A line is not run when one it depends on failed, and the
last three do not apply to a Linux machine. "It answers" is the first two. A line that fails
says what to do about it, so that a fault can be placed before any agent is involved. When all
is well a line takes a few seconds; each is given up after 45, so a whole check is over within
four minutes at the very worst.

In development mode there is also a stand-in machine of kind `local`: a folder on this server,
used the same way, so the whole path can be tried with no second computer. Its commands run as
the agent, like everything else an agent starts: in a place of the machine's own.
"""

from __future__ import annotations

import asyncio
import json
import re
import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING

from factory.auth import Refused
from factory.modules.machines import runtime
from factory.procs import engine_env, run
from factory.refusals import NO_PROJECT
from factory.store import now

from . import desktop
from . import reach as steps
from .reach import FOLDER, WINDOWS_FOLDER, Reach

if TYPE_CHECKING:
    from factory.engine import Engine

SYSTEMS = ("linux", "macos", "windows")
OFFER = re.compile(r"[a-z0-9][a-z0-9._-]{0,39}")  # one thing a machine offers: a short lower-case word
NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,39}")
HOST = re.compile(r"[A-Za-z0-9]([A-Za-z0-9.:-]{0,250}[A-Za-z0-9])?")  # a name, or an IPv4 or IPv6 address
USER = re.compile(r"[A-Za-z_][A-Za-z0-9._-]{0,63}")
FRESH_FOR = 300  # seconds a passed check is trusted before a job asks again
CHECK_WITHIN = 30  # seconds the machine has to answer a trivial command
LINE_WITHIN = 45  # seconds one line of a check may take: a whole check of five lines is over within four minutes
MOST_NOTES = 4000  # characters of notes for agents
MOST_AT_ONCE = 20  # jobs at once on one machine: as many as there can be slots
# Where a ticket's folder is made on a machine. Said wherever the folder is described.
FOLDER_RULE = (
    "inside the machine user's home folder, unless it starts with / (on Windows: unless it is a full path, "
    "such as C:/factory-work)"
)

CHANGED_KEY = (
    "The machine answered with a host key that is not the one pinned when it was first checked. If you "
    "reinstalled or replaced the machine, check it again and choose to forget the pinned key. If you did "
    "not, something else is answering at its address."
)


# --- reaching a machine --------------------------------------------------------------------------


def lock(engine: Engine, machine_id: int) -> asyncio.Lock:
    """One check or picture at a time on a machine: each starts something of its own there."""
    return runtime(engine).machine_locks.setdefault(machine_id, asyncio.Lock())


def picture_path(engine: Engine, machine_id: int) -> Path:
    """Where the picture of the desktop taken at a machine's last check is kept."""
    return runtime(engine).shots_dir / f"{int(machine_id)}.png"


async def ensure_key(engine: Engine) -> Path:
    """The factory's own SSH key, made the first time it is needed. Returns the private key's path."""
    key = runtime(engine).ssh_dir / "id_ed25519"
    async with runtime(engine).key_lock:
        if not key.exists():
            runtime(engine).ssh_dir.mkdir(parents=True, exist_ok=True)
            runtime(engine).ssh_dir.chmod(0o700)
            await run(
                ["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", "factory", "-f", str(key)], env=engine_env()
            )
            key.chmod(0o600)
    return key


# What the owner pastes into an elevated PowerShell window on a Windows machine. OpenSSH for
# Windows reads the keys of a user in the Administrators group from one file under ProgramData,
# which only administrators and the system may write, and never from the user's own file.
WINDOWS_SNIPPET = """\
# Paste into a PowerShell window opened with "Run as administrator", on the Windows machine.
$user = $env:USERNAME   # the user the factory signs in as; change it if that is not you
$line = '{line}'

if (-not (Get-Service sshd -ErrorAction SilentlyContinue)) {
    Add-WindowsCapability -Online -Name OpenSSH.Server~~~~0.0.1.0
}
Set-Service -Name sshd -StartupType Automatic
Start-Service sshd
if (-not (Get-NetFirewallRule -Name 'OpenSSH-Server-In-TCP' -ErrorAction SilentlyContinue)) {
    New-NetFirewallRule -Name 'OpenSSH-Server-In-TCP' -DisplayName 'OpenSSH Server (sshd)' `
        -Enabled True -Direction Inbound -Protocol TCP -Action Allow -LocalPort 22 | Out-Null
}

$sid = (New-Object Security.Principal.NTAccount($user)).Translate([Security.Principal.SecurityIdentifier])
$admin = [bool](Get-LocalGroupMember -SID 'S-1-5-32-544' -ErrorAction SilentlyContinue |
    Where-Object { $_.SID -eq $sid })
if ($admin) {
    $file = Join-Path $env:ProgramData 'ssh\\administrators_authorized_keys'
} else {
    $folder = (Get-CimInstance Win32_UserProfile | Where-Object { $_.SID -eq $sid.Value }).LocalPath
    $file = Join-Path $folder '.ssh\\authorized_keys'
}
New-Item -ItemType Directory -Force -Path (Split-Path $file) | Out-Null
if (-not (Test-Path $file) -or -not (Select-String -Path $file -SimpleMatch $line -Quiet)) {
    Add-Content -Path $file -Value $line -Encoding ascii
}
if ($admin) {
    icacls.exe $file /inheritance:r /grant '*S-1-5-32-544:F' /grant '*S-1-5-18:F' | Out-Null
}
Write-Output "The factory's key is in $file, and the OpenSSH server is running."
"""
WINDOWS_MANUAL = [
    "Set Windows to sign that user in by itself when it starts, so that a desktop is there after a restart. "
    "A desktop job runs only while that user is signed in.",
    "Turn off everything that locks the desktop: the lock after a time, the screen saver's password, and "
    "asking to sign in again after sleep. A locked desktop takes no desktop job.",
    "Turn off sleep and hibernation, so that the machine answers whenever a job arrives.",
    "Leave the desktop as it is when you are done: signing out ends it, and disconnecting a remote desktop "
    "session locks it.",
    "Then add the machine here and check it. The check says, line by line, what is still missing.",
]


async def key_view(engine: Engine) -> dict:
    """The public half of the factory's key, the line to add to a machine's `authorized_keys`, and
    what sets a Windows machine up for it."""
    key = await ensure_key(engine)
    public = key.with_name(key.name + ".pub").read_text().strip()
    printed = await run(["ssh-keygen", "-l", "-f", str(key.with_name(key.name + ".pub"))], env=engine_env())
    # `restrict` leaves the key able to run commands and to move files over SFTP, and nothing else:
    # no forwarding, no terminal.
    line = f"restrict {public}"
    return {
        "public_key": public,
        "authorized_keys_line": line,
        "fingerprint": (printed.out.split() + ["", ""])[1],
        "windows_setup": {"snippet": WINDOWS_SNIPPET.replace("{line}", line), "manual": WINDOWS_MANUAL},
    }


async def reach(engine: Engine, machine: sqlite3.Row) -> Reach:
    if machine["kind"] == "local":
        root = engine.work_dir / f"machine-{machine['id']}"
        place = engine.agents.machine(machine["id"], root)
        await place.ready()
        return Reach(machine["name"], "local", str(root), "sh", True, place=place, system=machine["os"])
    key = await ensure_key(engine)
    known_hosts = runtime(engine).ssh_dir / f"known-hosts-{machine['id']}"
    if not known_hosts.exists() or known_hosts.read_text() != machine["host_key"]:
        known_hosts.write_text(machine["host_key"])
    return Reach(
        machine["name"],
        "ssh",
        machine["folder"],
        "sh -l",  # a login shell, so the machine's own profile sets the path its tools are on
        False,
        machine["host"],
        machine["port"],
        machine["user"],
        key,
        known_hosts,
        system=machine["os"],
        scratch=runtime(engine).jobs_dir,
    )


# --- checking ------------------------------------------------------------------------------------

# The lines of a check, in the order they are run, each with what it is called.
LINES = {
    "ssh": "SSH answers",
    "tools": "Tools and folder",
    "signed_in": "Signed in to a desktop",
    "desktop_job": "A desktop job runs",
    "screenshot": "A picture of the desktop",
}
DESKTOP_LINES = ("signed_in", "desktop_job", "screenshot")
NOT_ANSWERING = "Not run: the machine did not answer. Put the first line right, then check again."
NOT_REACHED = (
    " Make sure the machine is on and awake, that its SSH server is running, and that it can be reached at "
    "{host} port {port} from the server the factory runs on."
)
NO_TAR = "The machine has no `tar`, which every job needs to unpack its working copy. Install it there."
NO_FOLDER = (
    " Make sure {user} may make and write that folder on the machine, or choose another folder in the machine's "
    "settings. It is {rule}."
)
NO_PROOF = {
    "task": " Make sure {user} may register scheduled tasks on the machine and that its Task Scheduler is running, "
    "sign out and in again there, then check again.",
    "agent": " Make sure {user} is the one signed in at the Mac's own screen, sign out and in again there, then "
    "check again.",
}
NO_PICTURE = {
    "task": " A picture can be taken only of a desktop that is shown: not of a locked one, and not of a remote "
    "desktop session that was disconnected. Sign in at the machine itself, then check again.",
    "agent": "",
}
NO_TAR_WINDOWS = (
    "This Windows has no `tar` of its own (System32\\tar.exe), which every job needs to unpack its working copy. "
    "Windows 10 from version 1803 on, and every later Windows, ships one."
)


def _line(key: str, ok: bool | None, message: str) -> dict:
    """One line of a check. `ok` is None for a line that was not run."""
    return {"key": key, "label": LINES[key], "ok": ok, "message": message}


def _why(machine: sqlite3.Row, code: int, said: str) -> str:
    if "HOST IDENTIFICATION HAS CHANGED" in said or "Host key verification failed" in said:
        return CHANGED_KEY
    if "Permission denied" in said:
        if machine["os"] == "windows":
            where = (
                "on Windows that is `administrators_authorized_keys` under ProgramData\\ssh when the user is an "
                "administrator, and the user's own `.ssh\\authorized_keys` when not"
            )
        else:
            where = "the `authorized_keys` of that user"
        return (
            f"The machine refused the factory's key for {machine['user']}. Add the factory's key there ({where}), "
            f"then check it again."
        )
    lines = [line for line in said.strip().splitlines() if line.strip()]
    found = lines[-1] if lines else f"It did not answer as expected (exit {code})."
    return found + NOT_REACHED.format(host=machine["host"], port=machine["port"])


async def scan(machine: sqlite3.Row) -> list[str]:
    """Read host keys without changing which keys the factory trusts."""
    scan = ["ssh-keyscan", "-T", "10", "-p", str(machine["port"]), machine["host"]]
    scanned = await run(scan, env=engine_env(), check=False)
    lines = [line for line in scanned.out.splitlines() if line.strip() and not line.startswith("#")]
    if not lines:
        said = [line for line in scanned.err.splitlines() if line.strip() and not line.startswith("#")]
        why = said[-1] if said else "nothing answered"
        reached = NOT_REACHED.format(host=machine["host"], port=machine["port"])
        raise RuntimeError(f"No host key could be read from {machine['host']} port {machine['port']}: {why}.{reached}")
    return lines


async def _pin(engine: Engine, machine: sqlite3.Row) -> None:
    """Read the machine's host key and pin it: trust on first use."""
    lines = await scan(machine)
    host_key = "\n".join(lines) + "\n"
    runtime(engine).ssh_dir.mkdir(parents=True, exist_ok=True)
    runtime(engine).ssh_dir.chmod(0o700)
    scratch = runtime(engine).ssh_dir / f"scanned-{machine['id']}"
    scratch.write_text(host_key)
    try:
        printed = await run(["ssh-keygen", "-l", "-f", str(scratch)], env=engine_env())
    finally:
        scratch.unlink(missing_ok=True)
    prints = []
    for line in printed.out.splitlines():  # "256 SHA256:… host (ED25519)"
        parts = line.split()
        if len(parts) >= 2:
            prints.append(f"{parts[-1].strip('()')} {parts[1]}")
    with engine.store.write() as conn:
        conn.execute(
            "UPDATE machines SET host_key = ?, host_key_prints = ? WHERE id = ?",
            (host_key, json.dumps(sorted(set(prints))), machine["id"]),
        )


async def _tried(key: str, doing) -> dict:
    """One line of a check, from doing it: `doing` gives its words, or raises with why it failed."""
    try:
        return _line(key, True, await asyncio.wait_for(doing, LINE_WITHIN))
    except TimeoutError:
        return _line(key, False, f"The machine did not finish this within {LINE_WITHIN} seconds. Check it again.")
    except Exception as problem:  # noqa: BLE001 - whatever went wrong is what the owner needs to read
        return _line(key, False, str(problem) or type(problem).__name__)


async def _ssh(engine: Engine, machine_id: int, forget_host_key: bool) -> str:
    """(a) SSH answers: the factory's key is accepted and the host key is the pinned one."""
    machine = row(engine.store, machine_id)
    if machine["kind"] == "ssh" and (forget_host_key or not machine["host_key"]):
        await _pin(engine, machine)
        machine = row(engine.store, machine_id)
    there = await reach(engine, machine)
    code, said = await asyncio.wait_for(there.ask(steps.CHECK), CHECK_WITHIN)
    if code != 0 or "factory-ok" not in said:
        raise RuntimeError(_why(machine, code, said))
    return "It answers." if machine["kind"] == "local" else "It answers: its key is accepted and its host key matches."


async def _tools(machine: sqlite3.Row, there: Reach) -> str:
    """(b) The tools the steps need are there, and the machine's folder can be written."""
    code, said = await steps.tools(there)
    if "factory-no-tar" in said:
        raise RuntimeError(NO_TAR_WINDOWS if there.windows else NO_TAR)
    if code != 0 or "factory-ok" not in said:
        advice = NO_FOLDER.format(user=machine["user"] or "the machine's user", rule=FOLDER_RULE)
        why = steps.last_line(said, code)
        raise RuntimeError(f"The folder {machine['folder']} could not be written: {why}.{advice}")
    found = re.search(r"PowerShell ([0-9.]+)", said)
    tools = f"PowerShell {found.group(1)} and `tar` are" if found else "`tar` is"
    return f"{tools} there, and the folder {machine['folder']} can be written."


async def _signed_in(there: Reach) -> str:
    """(c) The machine's user is signed in to a desktop that is not locked."""
    state, words = await desktop.signed_in(there)
    if state != "ok":
        raise RuntimeError(words)
    return words


async def _desktop_job(engine: Engine, machine_id: int, there: Reach) -> str:
    """(d) A tiny desktop job really runs inside the desktop session, and is removed. What earlier
    desktop jobs left behind is cleared first."""
    with engine.store.read() as conn:
        running = conn.execute(
            "SELECT id FROM builds WHERE kind = 'job' AND machine_id = ? AND state = 'running' AND desktop = 1",
            (machine_id,),
        ).fetchall()
    await desktop.sweep(there, [job["id"] for job in running])
    try:
        return await desktop.proof(there)
    except steps.Trouble as trouble:
        advice = NO_PROOF.get(there.desktop, "").format(user=there.user or "the machine's user")
        raise RuntimeError(f"{trouble}{advice}") from None


async def _picture(there: Reach) -> tuple[bytes, str]:
    """(e) A picture of the desktop is taken, to be kept for the machine's page."""
    try:
        return await desktop.screenshot(there, check=True)
    except steps.Trouble as trouble:
        raise RuntimeError(f"{trouble}{NO_PICTURE.get(there.desktop, '')}") from None


async def check(engine: Engine, machine_id: int, forget_host_key: bool = False, quick: bool = False) -> bool:
    """Check a machine by doing each thing a job needs of it, and keep each line: whether it
    passed and what was found. Returns whether the machine answers, which is the first two.

    A `quick` check is those two alone, as a job asks before it uses a machine: the lines about
    its desktop stay as the last whole check left them."""
    async with lock(engine, machine_id):
        lines = [await _tried("ssh", _ssh(engine, machine_id, forget_host_key))]
        machine, there = row(engine.store, machine_id), None
        if lines[0]["ok"]:
            there = await reach(engine, machine)
            lines.append(await _tried("tools", _tools(machine, there)))
        else:
            lines.append(_line("tools", None, NOT_ANSWERING))
        picture = None
        if machine["os"] != "linux" and not quick:
            if there is None:
                lines += [_line(key, None, NOT_ANSWERING) for key in DESKTOP_LINES]
            else:
                lines.append(await _tried("signed_in", _signed_in(there)))
                ready = lines[1]["ok"] and lines[2]["ok"]
                missing = "Not run: nobody is signed in to a desktop that is not locked. Put that line right first."
                if not lines[1]["ok"]:
                    missing = "Not run: the tools and the folder are not right yet. Put that line right first."
                lines.append(
                    await _tried("desktop_job", _desktop_job(engine, machine_id, there))
                    if ready
                    else _line("desktop_job", None, missing)
                )
                if lines[3]["ok"]:
                    taken: list[bytes] = []

                    async def take() -> str:
                        found, words = await _picture(there)
                        taken.append(found)
                        return words

                    lines.append(await _tried("screenshot", take()))
                    picture = taken[0] if taken else None
                else:
                    lines.append(_line("screenshot", None, "Not run: no desktop job ran. Put that line right first."))
        _keep(engine, machine_id, lines, quick, picture)
        return bool(lines[0]["ok"] and lines[1]["ok"])


def _keep(engine: Engine, machine_id: int, lines: list[dict], quick: bool, picture: bytes | None) -> None:
    """Keep what a check found: its lines, whether the machine answers, and the picture taken."""
    failed = next((line["message"] for line in lines[:2] if line["ok"] is False), None)
    path = picture_path(engine, machine_id)
    if not quick:
        if picture:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(picture)
        else:
            path.unlink(missing_ok=True)
    with engine.store.write() as conn:
        if quick:  # the lines about the desktop stay as the last whole check left them
            before = json.loads(conn.execute("SELECT checks FROM machines WHERE id = ?", (machine_id,)).fetchone()[0])
            lines = lines + [line for line in before if line["key"] in DESKTOP_LINES]
        conn.execute(
            "UPDATE machines SET last_check_at = ?, last_check_ok = ?, last_check_message = ?, checks = ? "
            "WHERE id = ?",
            (now(), int(failed is None), failed or "It answers.", json.dumps(lines), machine_id),
        )
        if not quick:
            conn.execute(
                "UPDATE machines SET screenshot_at = ? WHERE id = ?", (now() if picture else None, machine_id)
            )


def record(store, machine_id: int, why: str | None) -> None:
    """Keep the result of reaching a machine while using it: `why` it could not be reached, or
    None when it answered. The first line of its last check is made to say the same."""
    with store.write() as conn:
        found = conn.execute("SELECT checks FROM machines WHERE id = ?", (machine_id,)).fetchone()
        lines = json.loads(found[0]) if found else []
        for line in lines:
            if line["key"] == "ssh":
                line["ok"], line["message"] = why is None, why or "It answers."
        conn.execute(
            "UPDATE machines SET last_check_at = ?, last_check_ok = ?, last_check_message = ?, checks = ? "
            "WHERE id = ?",
            (now(), int(why is None), why or "It answers.", json.dumps(lines), machine_id),
        )


async def answers(engine: Engine, machine: sqlite3.Row) -> bool:
    """Whether a machine can be used now. A check that passed a few minutes ago is trusted;
    otherwise it is asked again, quickly: whether it answers, and nothing about its desktop."""
    if machine["last_check_ok"] and machine["last_check_at"]:
        at = datetime.strptime(machine["last_check_at"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)
        if (datetime.now(UTC) - at).total_seconds() < FRESH_FOR:
            return True
    return await check(engine, machine["id"], quick=True)


# --- the registry --------------------------------------------------------------------------------


def row(store, machine_id: int) -> sqlite3.Row:
    with store.read() as conn:
        found = conn.execute("SELECT * FROM machines WHERE id = ?", (machine_id,)).fetchone()
    if found is None:
        raise Refused("no_such_machine", "There is no such machine.", 404)
    return found


def offering(machine: sqlite3.Row) -> set[str]:
    """Everything a machine offers: the words the owner gave, and its operating system."""
    return {*json.loads(machine["offers"]), machine["os"]}


def _desktop(machine: sqlite3.Row, lines: list[dict]) -> dict:
    """Whether desktop jobs can run on a machine, from its last check: it is signed in to a
    desktop, and a tiny desktop job ran there. `ok` is None when that is not known."""
    if machine["os"] == "linux":
        return {"supported": False, "ok": None, "message": "Desktop jobs are built for Windows and macOS only."}
    found = {line["key"]: line for line in lines}
    signed_in, ran = found.get("signed_in"), found.get("desktop_job")
    if signed_in is None or ran is None:
        return {"supported": True, "ok": None, "message": None}
    for line in (signed_in, ran):
        if line["ok"] is not True:  # the first that failed, or was not run, says why
            return {"supported": True, "ok": line["ok"], "message": line["message"]}
    return {"supported": True, "ok": True, "message": ran["message"]}


def view(conn: sqlite3.Connection, machine: sqlite3.Row) -> dict:
    running = conn.execute(
        "SELECT b.id, t.id AS ticket_id, t.key AS ticket_key, b.started_at, b.desktop FROM builds b "
        "JOIN tickets t ON t.id = b.ticket_id WHERE b.kind = 'job' AND b.machine_id = ? AND b.state = 'running' "
        "ORDER BY b.id",
        (machine["id"],),
    ).fetchall()
    waiting = conn.execute(
        "SELECT count(*) FROM builds WHERE kind = 'job' AND machine_id = ? AND state = 'waiting'", (machine["id"],)
    ).fetchone()[0]
    projects = conn.execute(
        "SELECT project_id FROM machine_projects WHERE machine_id = ? ORDER BY project_id", (machine["id"],)
    )
    lines = json.loads(machine["checks"])
    return {
        "id": machine["id"],
        "name": machine["name"],
        "kind": machine["kind"],
        "host": machine["host"],
        "port": machine["port"],
        "user": machine["user"],
        "folder": machine["folder"],
        "os": machine["os"],
        "offers": json.loads(machine["offers"]),
        "projects": [found["project_id"] for found in projects.fetchall()],  # the projects whose sessions may use it
        "notes": machine["notes"],
        "jobs_at_once": machine["jobs_at_once"],
        "ok": None if machine["last_check_ok"] is None else bool(machine["last_check_ok"]),  # None: never checked
        "message": machine["last_check_message"],
        "checked_at": machine["last_check_at"],
        "desktop": _desktop(machine, lines),
        "checks": lines,
        "screenshot_at": machine["screenshot_at"],
        "host_key_fingerprints": json.loads(machine["host_key_prints"]),
        "running": [dict(r) | {"key": f"J-{r['id']}", "desktop": bool(r["desktop"])} for r in running],
        "waiting": waiting,
    }


def listing(conn: sqlite3.Connection) -> list[dict]:
    """Every machine, as the owner sees them."""
    return [view(conn, machine) for machine in conn.execute("SELECT * FROM machines ORDER BY name").fetchall()]


def listing_for(conn: sqlite3.Connection, project_id: int | None) -> list[dict]:
    """The machines open to one project, which are all that a session of it is told of."""
    return [view(conn, machine) for machine in sorted(open_to(conn, project_id), key=lambda m: m["name"].lower())]


# --- which projects may use a machine ------------------------------------------------------------------


def project_of(conn: sqlite3.Connection, session: sqlite3.Row) -> int | None:
    """The project a session works for, or None: an idea and a run review are never a project's work, and so
    no machine is open to them. Not even an idea that belongs to a project: exploring sessions are given
    no connected machine (`jobs.choose` refuses them in words of their own)."""
    from factory import work  # noqa: PLC0415 - it uses this module

    ticket = conn.execute("SELECT kind, project_id FROM tickets WHERE id = ?", (session["ticket_id"],)).fetchone()
    return None if ticket is None or ticket["kind"] in work.NO_PROJECT else ticket["project_id"]


def open_to(conn: sqlite3.Connection, project_id: int | None) -> list[sqlite3.Row]:
    """The machines the owner opened to a project, oldest first."""
    if project_id is None:
        return []
    return conn.execute(
        "SELECT m.* FROM machines m JOIN machine_projects x ON x.machine_id = m.id WHERE x.project_id = ? "
        "ORDER BY m.id",
        (project_id,),
    ).fetchall()


def in_words(found: list[sqlite3.Row]) -> str:
    """Machines in one line, for a refusal: each one's name, system and what it offers."""
    out = []
    for machine in sorted(found, key=lambda m: m["name"].lower()):
        offers = json.loads(machine["offers"])
        out.append(f"{machine['name']} ({machine['os']}{'; offers ' + ', '.join(offers) if offers else ''})")
    return ", ".join(out)


def _set_projects(conn: sqlite3.Connection, machine_id: int, projects: list[int]) -> None:
    known = {found["id"] for found in conn.execute("SELECT id FROM active_projects")}
    unknown = sorted(set(projects) - known)
    if unknown:
        raise Refused("bad_machine", f"`projects` names a project there is not: {unknown[0]}.")
    conn.execute("DELETE FROM machine_projects WHERE machine_id = ?", (machine_id,))
    conn.executemany(
        "INSERT INTO machine_projects (machine_id, project_id) VALUES (?, ?)",
        [(machine_id, project) for project in sorted(set(projects))],
    )


# --- registering and changing ------------------------------------------------------------------------


def _checked(fields: dict, dev: bool) -> dict:
    """The fields of a machine, each checked. Only the fields given are looked at."""
    out: dict = {}
    wrong: list[str] = []

    def take(name: str, ok: bool, rule: str, value: object = None) -> None:
        if ok:
            out[name] = fields[name] if value is None else value
        else:
            wrong.append(f"`{name}` must be {rule} (got {fields[name]!r})")

    def whole(value: object, least: int, most: int) -> bool:
        return isinstance(value, int) and not isinstance(value, bool) and least <= value <= most

    for name, value in fields.items():
        text = value.strip() if isinstance(value, str) else None
        if name == "name":
            rule = "1 to 40 letters, digits, dots and dashes, starting with a letter or digit"
            take(name, bool(text and NAME.fullmatch(text)), rule, text)
        elif name == "kind":
            kinds = ("ssh", "local") if dev else ("ssh",)
            take(name, value in kinds, " or ".join(kinds))
        elif name == "host":
            take(name, bool(text and HOST.fullmatch(text)), "a host name or an address", text)
        elif name == "port":
            take(name, whole(value, 1, 65535), "1 to 65535")
        elif name == "user":
            take(name, bool(text and USER.fullmatch(text)), "the name of a user on the machine", text)
        elif name == "folder":
            path = text.replace("\\", "/") if text else ""
            plain = bool(FOLDER.fullmatch(path) or WINDOWS_FOLDER.fullmatch(path))
            plain = plain and ".." not in path.split("/") and not path.startswith("-")
            take(name, plain, f"a plain path, such as factory-work: {FOLDER_RULE}", path)
        elif name == "os":
            take(name, value in SYSTEMS, " or ".join(SYSTEMS))
        elif name == "offers":
            words = isinstance(value, list) and all(isinstance(w, str) and OFFER.fullmatch(w) for w in value)
            rule = "a list of short lower-case words, such as xcode"
            take(name, words, rule, json.dumps(sorted(set(value))) if words else None)
        elif name == "projects":
            ids = isinstance(value, list) and all(whole(project, 1, 2**62) for project in value)
            take(name, ids, "a list of the ids of the projects that may use the machine")
        elif name == "notes":
            fits = isinstance(value, str) and len(value) <= MOST_NOTES
            take(name, fits, f"words for the agents, {MOST_NOTES} characters at most", text if fits else None)
        elif name == "jobs_at_once":
            take(name, whole(value, 1, MOST_AT_ONCE), f"a whole number from 1 to {MOST_AT_ONCE}")
    if wrong:
        raise Refused("bad_machine", f"{'; '.join(wrong)}.")
    return out


def _folder_fits(system: str, kind: str, folder: str) -> None:
    """A full path is written as its system writes one: with a drive on Windows, and from / elsewhere."""
    drive = bool(re.match(r"[A-Za-z]:", folder))
    if kind != "ssh" or (system == "windows" and not folder.startswith("/")) or (system != "windows" and not drive):
        return
    how = "starts with a drive, such as C:/factory-work" if system == "windows" else "starts with /"
    raise Refused("bad_machine", f"`folder` is {FOLDER_RULE}. On this machine's system a full path {how}.")


def add(engine: Engine, fields: dict) -> int:
    """Register a machine. It is open to the projects given, and to none when none is given."""
    given = {name: value for name, value in fields.items() if value is not None}
    given.setdefault("kind", "ssh")
    checked = _checked(given, engine.dev)
    needed = ["name", "os"] + (["host", "user"] if checked["kind"] == "ssh" else [])
    missing = [name for name in needed if name not in checked]
    if missing:
        raise Refused("bad_machine", f"A machine needs: {', '.join(missing)}.")
    _folder_fits(checked["os"], checked["kind"], checked.get("folder", "factory-work"))
    projects = checked.pop("projects", [])
    with engine.store.write() as conn:
        if conn.execute("SELECT 1 FROM machines WHERE name = ?", (checked["name"],)).fetchone():
            raise Refused("machine_exists", f"There is already a machine called {checked['name']}.", 409)
        names = ", ".join(checked)
        cur = conn.execute(
            f"INSERT INTO machines ({names}, created_at) VALUES ({', '.join('?' * len(checked))}, ?)",
            (*checked.values(), now()),
        )
        _set_projects(conn, int(cur.lastrowid), projects)
        return int(cur.lastrowid)


def change(engine: Engine, machine_id: int, fields: dict) -> None:
    """Change a machine's settings. A new address forgets the pinned host key and the last check:
    it may be another computer."""
    machine = row(engine.store, machine_id)
    given = {name: value for name, value in fields.items() if value is not None and name != "kind"}
    checked = _checked(given, engine.dev)
    if not checked:
        return
    _folder_fits(checked.get("os", machine["os"]), machine["kind"], checked.get("folder", machine["folder"]))
    projects = checked.pop("projects", None)
    moved = any(name in checked and checked[name] != machine[name] for name in ("host", "port"))
    with engine.store.write() as conn:
        if "name" in checked and conn.execute(
            "SELECT 1 FROM machines WHERE name = ? AND id != ?", (checked["name"], machine_id)
        ).fetchone():
            raise Refused("machine_exists", f"There is already a machine called {checked['name']}.", 409)
        if checked:
            sets = ", ".join(f"{name} = ?" for name in checked)
            conn.execute(f"UPDATE machines SET {sets} WHERE id = ?", (*checked.values(), machine_id))
        if projects is not None:
            _set_projects(conn, machine_id, projects)
        if moved:
            conn.execute(
                "UPDATE machines SET host_key = '', host_key_prints = '[]', last_check_at = NULL, "
                "last_check_ok = NULL, last_check_message = '', checks = '[]', screenshot_at = NULL WHERE id = ?",
                (machine_id,),
            )
    if moved:
        picture_path(engine, machine_id).unlink(missing_ok=True)


def remove(engine: Engine, machine_id: int) -> None:
    row(engine.store, machine_id)
    with engine.store.write() as conn:
        busy = conn.execute(
            "SELECT 1 FROM builds WHERE kind = 'job' AND machine_id = ? AND state IN ('waiting', 'running')",
            (machine_id,),
        ).fetchone()
        if busy:
            message = "A job is waiting or running on this machine. Cancel it or wait for it, then remove the machine."
            raise Refused("machine_in_use", message, 409)
        conn.execute("DELETE FROM machine_projects WHERE machine_id = ?", (machine_id,))
        conn.execute("DELETE FROM machines WHERE id = ?", (machine_id,))  # its jobs stay, with its name
    (runtime(engine).ssh_dir / f"known-hosts-{machine_id}").unlink(missing_ok=True)
    picture_path(engine, machine_id).unlink(missing_ok=True)


# --- choosing one for a job ----------------------------------------------------------------------

NONE_OPEN = (
    "No connected machine is open to this project. The owner chooses which projects may use a machine, in the "
    "Console, under Machines."
)


def candidates(
    conn: sqlite3.Connection, project_id: int | None, on: str | None, needs: list[str] | None
) -> list[sqlite3.Row]:
    """The machines a job of a project could run on, best first: only those open to the project are
    looked at. Refused, saying what machines are open to it, when none fits or it is not said
    which. A machine that is there but not open to the project is refused in the words a machine
    that is not there gets."""
    if project_id is None:
        raise Refused("no_project", NO_PROJECT, 409)
    every = open_to(conn, project_id)
    there = f"The machines open to it are: {in_words(every)}." if every else NONE_OPEN
    if on:
        named = [m for m in every if m["name"].lower() == on.strip().lower()]
        if not named:
            raise Refused("no_machine", f"No machine called {on.strip()} is open to this project. {there}", 409)
        return named
    if not needs:
        raise Refused(
            "which_machine",
            f"Say where to run it: `--on <machine name>`, or `--needs <offer,offer>` for any machine that "
            f"offers all of them. {there}",
        )
    bad = [word for word in needs if not isinstance(word, str) or not OFFER.fullmatch(word)]
    if bad:
        raise Refused("bad_needs", f"`--needs` takes short lower-case words, such as macos,xcode. Got {bad[0]!r}.")
    fits = [m for m in every if set(needs) <= offering(m)]
    if not fits:
        said = f"No machine open to this project offers all of: {', '.join(needs)}. {there}"
        raise Refused("no_machine_fits", said, 409)
    queued = dict(
        conn.execute(
            "SELECT machine_id, count(*) FROM builds WHERE kind = 'job' AND state IN ('waiting', 'running') "
            "GROUP BY machine_id"
        ).fetchall()
    )
    return sorted(fits, key=lambda m: (queued.get(m["id"], 0), m["id"]))  # the least busy first
