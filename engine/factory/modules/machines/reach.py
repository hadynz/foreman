"""Reaching a machine, and the five steps the Engine takes on one: copy, run, stop, fetch, remove.

Everything the Engine does on a machine is one of the short scripts below, run in a ticket's own
folder. The folder is made from the ticket's id; nothing an agent types is ever part of a command
line. There are two sets of scripts, for the two kinds of shell:

- **`sh`**, on Linux, macOS and development mode's stand-in. Each script is one line with no
  single quote in it, so it travels whole through whatever shell the machine's user has. What an
  agent does type (its command, the names of result files) is sent on standard input.
- **PowerShell**, on Windows, over the machine's OpenSSH server. Each script is handed to
  `powershell.exe -EncodedCommand`, named outright, so it runs the same whether the machine's
  default SSH shell is `cmd` or PowerShell. Nothing is sent on standard input there: what an
  agent types, and every archive, travels as a file through the SFTP subsystem, which passes
  through no shell and so cannot damage a binary file. The factory's key is kept to commands and
  SFTP by `restrict`, which rules out forwarding and terminals and leaves subsystems alone.

Every job is told which ticket and project it runs for, as `FACTORY_TICKET` and `FACTORY_PROJECT` in its
environment, so that a helper script kept on the machine can name things per ticket.

A `Reach` is how the Engine runs these on one machine. The tests put a stand-in in its place.
"""

from __future__ import annotations

import base64
import contextlib
import re
import secrets
import shlex
import tempfile
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO

from factory.procs import BASE_PATH, OWN, Place, stream

FOLDER = re.compile(r"/?[A-Za-z0-9._-]+(/[A-Za-z0-9._-]+)*")
WINDOWS_FOLDER = re.compile(r"([A-Za-z]:/)?[A-Za-z0-9._-]+(/[A-Za-z0-9._-]+)*")  # C:/factory-work, or inside the home
PLAIN = re.compile(r"[A-Za-z0-9._ +/=:,-]*")  # what may be written into a script: names the Engine made
LOST = 255  # what ssh and sftp exit with when they cannot connect
MOST_SCRIPT = 2900  # characters of one PowerShell script: encoded, it must fit the 8191 a `cmd` line may hold

# --- the scripts for sh ----------------------------------------------------------------------
# "$1" is the ticket's folder, or the machine's folder for the scripts that are about no ticket.

CHECK = "echo factory-ok"
# The tools the steps need are there, and the folder can be written.
TOOLS = (
    'mkdir -p "$1" && cd "$1" && : > .factory-probe && rm -f .factory-probe && '
    "{ command -v tar > /dev/null || { echo factory-no-tar; exit 3; }; } && echo factory-ok"
)
# The working copy arrives as a tar archive on standard input. Files the copy before put there
# are removed first, so a file deleted since is gone; everything else in the folder, such as
# build output the repository ignores, stays for the next job.
PUT = (
    'mkdir -p "$1" && cd "$1" && rm -f .factory-job.pgid && cat > .factory-copy.tar && '
    '{ if [ -f .factory-files ]; then tr "\\n" "\\0" < .factory-files | xargs -0 rm -f -- 2> /dev/null; fi; '
    "true; } && "
    "tar -tf .factory-copy.tar > .factory-files && tar -xf .factory-copy.tar && rm -f .factory-copy.tar"
)
# Standard input carries two lines, the ticket's key and the project's name, and then the command,
# which is run as a script with its process group written down so that the job can be stopped.
# {sh} is the shell that runs it.
RUN = (
    'cd "$1" && IFS= read -r FACTORY_TICKET && IFS= read -r FACTORY_PROJECT && '
    "export FACTORY_TICKET FACTORY_PROJECT && "
    '{ ps -o pgid= -p $$ 2> /dev/null || echo $$; } | tr -d " " > .factory-job.pgid && '
    "cat > .factory-job.sh && exec {sh} .factory-job.sh < /dev/null 2>&1"
)
# Stop a job's command and everything it started: its whole process group, or the command alone
# on a machine that could not say which group that was. Shells disagree on how a group is named
# to `kill`: dash, the `sh` of Debian and Ubuntu, refuses `kill -TERM -- -group`, so the form
# every shell takes is tried first.
KILL = (
    "if [ -f .factory-job.pgid ]; then P=$(cat .factory-job.pgid); "
    "kill -s TERM -- -$P 2> /dev/null || kill -TERM -$P 2> /dev/null || kill -TERM $P; "
    "rm -f .factory-job.pgid; fi"
)
STOP = f'cd "$1" && {KILL}'
# The names of the files wanted arrive on standard input, one a line; a tar archive goes back.
GET = 'cd "$1" && COPYFILE_DISABLE=1 tar -cf - -T -'
REMOVE = 'rm -rf -- "$1"'

# --- the scripts for PowerShell ----------------------------------------------------------------
# {folder} is the ticket's folder: inside the user's home folder unless it is a full path.

PS_HEAD = "$ErrorActionPreference = 'Stop'\n$ProgressPreference = 'SilentlyContinue'\n"
PS_FOLDER = (
    "$d = '{folder}'\n"
    "if (-not [IO.Path]::IsPathRooted($d)) { $d = Join-Path $env:USERPROFILE $d }\n"
    "$d = [IO.Path]::GetFullPath($d)\n"
)
PS_THERE = PS_HEAD + PS_FOLDER + "Set-Location -LiteralPath $d\n"
PS_TAR = "$t = Join-Path $env:SystemRoot 'System32\\tar.exe'\n"  # the `tar` Windows ships, and no other
# Stop what a job left running: the whole tree under the PowerShell that ran it. The number in the
# file is trusted only while it still names a PowerShell.
PS_KILL = (
    "if (Test-Path -LiteralPath .factory-job.pid) {\n"
    "  $p = [string](Get-Content -LiteralPath .factory-job.pid | Select-Object -First 1)\n"
    "  $alive = $p -match '^[0-9]+$' -and (Get-Process -Id $p -ErrorAction SilentlyContinue | "
    "Where-Object { $_.ProcessName -eq 'powershell' })\n"
    '  if ($alive) { & cmd.exe /d /c "taskkill /PID $p /T /F >NUL 2>&1" }\n'
    "  Remove-Item -LiteralPath .factory-job.pid -Force -ErrorAction SilentlyContinue\n"
    "}\n"
)
PS_ABOUT = (
    "$u = [Text.Encoding]::UTF8\n"
    "$env:FACTORY_TICKET = $u.GetString([Convert]::FromBase64String('{ticket}'))\n"
    "$env:FACTORY_PROJECT = $u.GetString([Convert]::FromBase64String('{project}'))\n"
)
PS_TOOLS = (
    PS_HEAD + PS_FOLDER + PS_TAR + "if (-not (Test-Path -LiteralPath $t)) { Write-Output 'factory-no-tar'; exit 3 }\n"
    "New-Item -ItemType Directory -Force -Path $d | Out-Null\n"
    "$probe = Join-Path $d '.factory-probe'\n"
    "Set-Content -LiteralPath $probe -Value ok\n"
    "Remove-Item -LiteralPath $probe -Force\n"
    "Write-Output ('factory-ok PowerShell ' + $PSVersionTable.PSVersion)\n"
    "exit 0\n"
)
# The working copy is already in the folder as `.factory-copy.tar`, put there over SFTP.
PS_PUT = (
    PS_THERE + PS_TAR + PS_KILL + "if (Test-Path -LiteralPath .factory-files) {\n"
    "  Get-Content -LiteralPath .factory-files | ForEach-Object {\n"
    "    if ($_ -and -not $_.EndsWith('/')) { Remove-Item -LiteralPath $_ -Force -ErrorAction SilentlyContinue }\n"
    "  }\n"
    "}\n"
    "& $t -tf .factory-copy.tar | Set-Content -LiteralPath .factory-files\n"
    "if ($LASTEXITCODE) { exit 1 }\n"
    "& $t -xf .factory-copy.tar\n"
    "if ($LASTEXITCODE) { exit 1 }\n"
    "Remove-Item -LiteralPath .factory-copy.tar -Force\n"
    "exit 0\n"
)
# The command is already in the folder as `.factory-job.ps1`. It runs in this PowerShell, whose
# number is written down so that the job can be stopped, and its exit code is the job's.
PS_RUN = (
    PS_THERE + PS_ABOUT + "$ErrorActionPreference = 'Continue'\n"
    "Set-Content -LiteralPath .factory-job.pid -Value $PID\n"
    "$global:LASTEXITCODE = 0\n"
    "try { & .\\.factory-job.ps1 } "
    "finally { Remove-Item -LiteralPath .factory-job.pid -Force -ErrorAction SilentlyContinue }\n"
    "exit $LASTEXITCODE\n"
)
PS_STOP = PS_THERE + PS_KILL + "exit 0\n"
# The names of the files wanted are in the folder as `.factory-get-{token}.txt`. The archive is
# made beside it, and its size is said before anything is fetched.
PS_GET = (
    PS_THERE + PS_TAR + "& $t -cf .factory-result-{token}.tar -T .factory-get-{token}.txt\n"
    "$c = $LASTEXITCODE\n"
    "Remove-Item -LiteralPath .factory-get-{token}.txt -Force -ErrorAction SilentlyContinue\n"
    "if ($c) { Remove-Item -LiteralPath .factory-result-{token}.tar -Force -ErrorAction SilentlyContinue; exit 1 }\n"
    "Write-Output ('factory-size ' + (Get-Item -LiteralPath .factory-result-{token}.tar).Length)\n"
    "exit 0\n"
)
PS_REMOVE = (
    PS_HEAD + PS_FOLDER + "if (Test-Path -LiteralPath $d) { Remove-Item -LiteralPath $d -Recurse -Force }\nexit 0\n"
)
POWERSHELL = "powershell.exe -NoProfile -NonInteractive -ExecutionPolicy Bypass -OutputFormat Text -EncodedCommand "


class Trouble(RuntimeError):
    """Why a step on a machine could not be taken. The message is for whoever asked for it."""

    def __init__(self, message: str, lost: bool = False) -> None:
        super().__init__(message)
        self.lost = lost  # the machine could not be reached at all


class TooLarge(RuntimeError):
    """The files asked for are more than may be fetched at once."""


# --- composing what is run -----------------------------------------------------------------------


def _options(known_hosts: Path) -> list[str]:
    """The options that keep `ssh` and `sftp` to the factory's key and the machine's pinned host key."""
    return [
        "BatchMode=yes",
        "StrictHostKeyChecking=yes",
        f'UserKnownHostsFile="{known_hosts}"',
        "GlobalKnownHostsFile=/dev/null",
        "UpdateHostKeys=no",
        "IdentitiesOnly=yes",
        "IdentityAgent=none",
        "PasswordAuthentication=no",
        "KbdInteractiveAuthentication=no",
        "ConnectTimeout=10",
        "ServerAliveInterval=30",
        "ServerAliveCountMax=4",
        "LogLevel=ERROR",
    ]


def ssh_argv(host: str, port: int, user: str, key: Path, known_hosts: Path, remote: str) -> list[str]:
    """The `ssh` command that runs `remote` on a machine as the factory.

    It uses only the factory's key and the machine's pinned host key, never asks anything, and
    reads nothing of the Engine user's own SSH setup."""
    argv = ["ssh", "-F", "/dev/null", "-T", "-i", str(key), "-p", str(port), "-l", user]
    for option in _options(known_hosts):
        argv += ["-o", option]
    return [*argv, host, remote]


def sftp_argv(host: str, port: int, user: str, key: Path, known_hosts: Path) -> list[str]:
    """The `sftp` command that moves files to and from a machine, as told on its standard input.
    The same key, the same pinned host key, and nothing of the Engine user's own SSH setup."""
    argv = ["sftp", "-F", "/dev/null", "-q", "-i", str(key), "-P", str(port)]
    for option in [*_options(known_hosts), f"User={user}"]:
        argv += ["-o", option]
    return [*argv, "-b", "-", f"[{host}]" if ":" in host else host]


def fill(script: str, **values: object) -> str:
    """A script with its `{name}` places filled in. Only names the Engine made go in: a ticket's
    folder, a job's number, a made-up token. Anything else is refused, so nothing typed by an
    agent or an owner can become part of a script."""
    for name, value in values.items():
        if not PLAIN.fullmatch(str(value)):
            raise ValueError(f"{name} is not plain enough to be written into a script")
        script = script.replace("{" + name + "}", str(value))
    return script


def remote_command(script: str, folder: str) -> str:
    """One of the `sh` scripts as the single line `ssh` hands to the machine's shell."""
    if "'" in script or not FOLDER.fullmatch(folder):
        raise ValueError("a script with a single quote, or a folder that is not a plain path")
    return f"sh -c {shlex.quote(script)} sh {folder}"


def powershell_command(script: str) -> str:
    """A PowerShell script as the single line `ssh` hands to a Windows machine. PowerShell is
    named outright and the script is encoded, so the line holds nothing that `cmd` or PowerShell,
    whichever the machine's default shell is, would read as its own."""
    if len(script) > MOST_SCRIPT:
        raise ValueError(f"a PowerShell script of {len(script)} characters is too long for one command line")
    return POWERSHELL + base64.b64encode(script.encode("utf-16-le")).decode()


def encoded(words: str) -> str:
    """Words as base64, the form in which they are written into a PowerShell script: data, never code."""
    return base64.b64encode(_one_line(words).encode()).decode()


def _one_line(words: str) -> str:
    return " ".join(str(words).splitlines()).strip()


def sftp_path(path: str) -> str:
    """A folder as the SFTP subsystem names it: a full Windows path starts with a slash there."""
    return f"/{path}" if re.match(r"[A-Za-z]:", path) else path


def _quoted(path: str) -> str:
    return '"' + path.replace("\\", "\\\\").replace('"', '\\"') + '"'


def sftp_put(files: list[tuple[Path, str]], folder: str) -> str:
    """What `sftp` is told, to put files into a folder: each part of the folder is made first.
    A line that starts with a dash may fail, as making a folder that is there already does."""
    if not WINDOWS_FOLDER.fullmatch(folder):
        raise ValueError("a folder that is not a plain path")
    parts = sftp_path(folder).split("/")
    first = 1 + sum(1 for part in parts[:2] if part == "" or part.endswith(":"))  # the drive itself is never made
    lines = [f"-mkdir {_quoted('/'.join(parts[:n]))}" for n in range(first, len(parts) + 1)]
    lines += [f"put {_quoted(str(local))} {_quoted(f'{sftp_path(folder)}/{name}')}" for local, name in files]
    return "\n".join(lines) + "\n"


def sftp_get(name: str, folder: str, into: Path, remove: list[str]) -> str:
    """What `sftp` is told, to bring one file back and remove what was made for it."""
    if not WINDOWS_FOLDER.fullmatch(folder):
        raise ValueError("a folder that is not a plain path")
    there = sftp_path(folder)
    lines = [f"get {_quoted(f'{there}/{name}')} {_quoted(str(into))}"]
    lines += [f"-rm {_quoted(f'{there}/{gone}')}" for gone in remove]
    return "\n".join(lines) + "\n"


@dataclass(frozen=True)
class Reach:
    """How the Engine runs things on one machine."""

    name: str
    kind: str
    root: str  # where tickets' folders are made on it
    shell: str  # what runs a job's command
    own_group: bool  # start the program in a process group of its own (a stand-in on this server)
    host: str = ""
    port: int = 22
    user: str = ""
    key: Path | None = None
    known_hosts: Path | None = None
    place: Place = OWN  # where a stand-in machine's commands run
    system: str = "linux"  # its operating system: linux, macos or windows
    scratch: Path | None = None  # a folder on this server for what is on its way to the machine

    @property
    def windows(self) -> bool:
        """Whether its scripts are the PowerShell ones. A stand-in is a folder here, whatever it says it is."""
        return self.kind == "ssh" and self.system == "windows"

    @property
    def desktop(self) -> str | None:
        """How a desktop job runs here: as a scheduled `task` on Windows, a launch `agent` on
        macOS, a `plain` job on a stand-in, and not at all (None) on Linux."""
        if self.system == "linux":
            return None
        if self.kind == "local":
            return "plain"
        return "task" if self.system == "windows" else "agent"

    def folder(self, ticket_id: int) -> str:
        """A ticket's own folder on the machine. Made from its id alone."""
        return f"{self.root}/t{int(ticket_id)}"

    def call(self, script: str, folder: str | None = None) -> tuple[list[str], dict[str, str]]:
        """The command and environment that run an `sh` script on the machine. With no folder,
        the script is a plain command that any shell takes."""
        script = script.replace("{sh}", self.shell)
        if self.kind == "local":
            argv = ["sh", "-c", script, "sh", *([folder] if folder else [])]
            started, env, _ = self.place.command(argv, self.place.env() | {"HOME": self.root})
            return started, env
        remote = remote_command(script, folder) if folder else script
        return ssh_argv(self.host, self.port, self.user, self.key, self.known_hosts, remote), {"PATH": BASE_PATH}

    def powershell(self, script: str, folder: str | None = None, **values: object) -> tuple[list[str], dict[str, str]]:
        """The command and environment that run a PowerShell script on a Windows machine."""
        if folder is not None and not WINDOWS_FOLDER.fullmatch(folder):
            raise ValueError("a folder that is not a plain path")
        remote = powershell_command(fill(script, **({"folder": folder} if folder is not None else {}), **values))
        return ssh_argv(self.host, self.port, self.user, self.key, self.known_hosts, remote), {"PATH": BASE_PATH}

    async def ask(self, command: str) -> tuple[int, str]:
        """Run a plain command that any shell takes, the machine's own default one included.
        Returns its exit code and what it said."""
        argv, env = self.call(command)
        said: list[bytes] = []
        code, _ = await stream(argv, said.append, env=env, own_group=self.own_group)
        return code, b"".join(said).decode(errors="replace").strip()

    async def say(
        self,
        script: str,
        folder: str | None = None,
        *,
        stdin: bytes | BinaryIO | None = None,
        on_output: Callable[[bytes], None] | None = None,
        apart: bool = False,
        **values: object,
    ) -> tuple[int, str]:
        """Run one of the scripts on the machine. Returns its exit code and what it said. When
        its output is handed to `on_output` as it arrives, what it said is only its errors, and
        only when they are kept `apart` from that output."""
        if self.windows:
            argv, env = self.powershell(script, folder, **values)
        else:
            argv, env = self.call(fill(script, **values), folder)
        if on_output is not None:
            return await stream(argv, on_output, env=env, stdin=stdin, merge_errors=not apart, own_group=self.own_group)
        said: list[bytes] = []
        code, _ = await stream(argv, said.append, env=env, stdin=stdin, own_group=self.own_group)
        return code, b"".join(said).decode(errors="replace").strip()

    async def _sftp(self, told: str) -> tuple[int, str]:
        argv = sftp_argv(self.host, self.port, self.user, self.key, self.known_hosts)
        said: list[bytes] = []
        code, _ = await stream(argv, said.append, env={"PATH": BASE_PATH}, stdin=told.encode())
        return code, b"".join(said).decode(errors="replace").strip()

    async def send(self, files: list[tuple[Path, str]], folder: str) -> tuple[int, str]:
        """Windows: put files from this server into a folder on the machine, over SFTP."""
        return await self._sftp(sftp_put(files, folder))

    async def bring(self, name: str, folder: str, into: Path, remove: list[str]) -> tuple[int, str]:
        """Windows: bring one file back from a folder on the machine, over SFTP, and remove
        there what was made for it."""
        return await self._sftp(sftp_get(name, folder, into, remove))


def last_line(said: str, code: int) -> str:
    lines = [line for line in said.strip().splitlines() if line.strip()]
    return lines[-1] if lines else f"exit {code}"


@contextlib.contextmanager
def held(there: Reach, data: bytes) -> Iterator[Path]:
    """Bytes kept as a file on this server for as long as it takes to send them."""
    folder = there.scratch or Path(tempfile.gettempdir())
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"sending-{secrets.token_hex(8)}"
    path.write_bytes(data)
    try:
        yield path
    finally:
        path.unlink(missing_ok=True)


def as_script(command: str) -> bytes:
    """A job's command as the PowerShell script file it becomes. The mark at its start is what
    makes the PowerShell that Windows ships read it as UTF-8."""
    return b"\xef\xbb\xbf" + command.encode() + b"\r\n"


async def send_bytes(there: Reach, files: list[tuple[bytes, str]], folder: str, what: str) -> None:
    """Windows: put what the Engine wrote into a folder on the machine, or say why not."""
    with contextlib.ExitStack() as stack:
        paths = [(stack.enter_context(held(there, data)), name) for data, name in files]
        code, said = await there.send(paths, folder)
    if code != 0:
        raise Trouble(f"{what} could not be put on {there.name}: {last_line(said, code)}", lost=code == LOST)


# --- the five steps ------------------------------------------------------------------------------


async def tools(there: Reach) -> tuple[int, str]:
    """Whether the tools the steps need are on the machine and its folder can be written."""
    return await there.say(PS_TOOLS if there.windows else TOOLS, there.root)


async def put(there: Reach, folder: str, archive: Path) -> None:
    """Step 1, copy: put a working copy, packed as a tar archive, into a ticket's folder."""
    if there.windows:
        code, said = await there.send([(archive, ".factory-copy.tar")], folder)
        if code == 0:
            code, said = await there.say(PS_PUT, folder)
    else:
        with open(archive, "rb") as packed:
            code, said = await there.say(PUT, folder, stdin=packed)
    if code != 0:
        lost = code == LOST and there.kind == "ssh"
        raise Trouble(f"The working copy could not be put on {there.name}: {last_line(said, code)}", lost=lost)


async def start(
    there: Reach, folder: str, command: str, about: dict[str, str], on_output: Callable[[bytes], None]
) -> int:
    """Step 2, run: run a job's command in its ticket's folder, handing over its output as it
    arrives. Returns the command's exit code. `about` is the ticket's key and the project's name."""
    if there.windows:
        await send_bytes(there, [(as_script(command), ".factory-job.ps1")], folder, "The command")
        values = {"ticket": encoded(about["ticket"]), "project": encoded(about["project"])}
        code, _ = await there.say(PS_RUN, folder, on_output=on_output, **values)
        return code
    lines = f"{_one_line(about['ticket'])}\n{_one_line(about['project'])}\n{command}\n"
    code, _ = await there.say(RUN, folder, stdin=lines.encode(), on_output=on_output)
    return code


async def stop(there: Reach, folder: str) -> None:
    """Step 3, stop: end a job's command and everything it started."""
    await there.say(PS_STOP if there.windows else STOP, folder)


async def fetch(there: Reach, folder: str, names: list[str], into: Path, most: int) -> None:
    """Step 4, fetch: bring named files back from a ticket's folder, as a tar archive written to
    `into`. More than `most` bytes is `TooLarge`."""
    listed = "".join(f"{name}\n" for name in names).encode()
    if not there.windows:
        size = 0
        with open(into, "wb") as file:

            def take(chunk: bytes) -> None:
                nonlocal size
                size += len(chunk)
                if size > most:
                    raise TooLarge
                file.write(chunk)

            code, said = await there.say(GET, folder, stdin=listed, on_output=take, apart=True)
        if code != 0:
            lines = [line for line in said.strip().splitlines() if line.strip()]
            raise Trouble(lines[0] if lines else f"exit {code}", lost=code == LOST and there.kind == "ssh")
        return
    token = secrets.token_hex(6)
    packed = f".factory-result-{token}.tar"
    await send_bytes(there, [(listed, f".factory-get-{token}.txt")], folder, "The names of the files")
    code, said = await there.say(PS_GET, folder, token=token)
    found = re.search(r"factory-size (\d+)", said)
    if code != 0 or not found:
        lines = [line for line in said.strip().splitlines() if line.strip()]
        raise Trouble(lines[0] if lines else f"exit {code}", lost=code == LOST)
    if int(found.group(1)) > most:
        await there.say(PS_REMOVE, f"{folder}/{packed}")
        raise TooLarge
    code, said = await there.bring(packed, folder, into, [packed])
    if code != 0:
        raise Trouble(last_line(said, code), lost=code == LOST)


async def remove(there: Reach, folder: str) -> tuple[int, str]:
    """Step 5, remove: take a ticket's folder off the machine."""
    return await there.say(PS_REMOVE if there.windows else REMOVE, folder)
