"""Running other programs: git and ssh for the Engine, and everything an agent session runs.

Whatever runs for an agent runs in a **place** (`Place`), always with a clean environment: only
what is passed, never the Engine's own. A caller asks the Engine for a place and runs things
there; it never knows how. `Process`, here, is the first of two ways: a process on the Engine's
own machine, as a separate user where one is set. The second, a container of the place's own, is
in `factory.workbench`, which is also where the choice between the two is made.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from contextlib import suppress
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO, Protocol


@dataclass(frozen=True)
class Result:
    code: int
    out: str
    err: str

    @property
    def text(self) -> str:
        return (self.out + self.err).strip()


class CommandFailed(RuntimeError):
    def __init__(self, argv: list[str], result: Result) -> None:
        self.argv, self.result = argv, result
        last = result.text.splitlines()[-1] if result.text else "no output"
        super().__init__(f"`{' '.join(argv[:3])} …` exited {result.code}: {last}")


async def run(
    argv: list[str],
    cwd: Path | str | None = None,
    env: dict[str, str] | None = None,
    check: bool = True,
    stdin: bytes | None = None,
) -> Result:
    proc = await asyncio.create_subprocess_exec(
        *argv,
        cwd=cwd,
        env=env,
        stdin=asyncio.subprocess.PIPE if stdin is not None else asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    try:
        out, err = await proc.communicate(stdin)
    except BaseException:  # cancelled: the program is stopped and reaped, not left to outlive the loop
        with suppress(ProcessLookupError, PermissionError):  # gone already, or started as another user
            proc.kill()
        await proc.wait()
        raise
    result = Result(proc.returncode or 0, out.decode(errors="replace"), err.decode(errors="replace"))
    if check and result.code != 0:
        raise CommandFailed(argv, result)
    return result


async def stream(
    argv: list[str],
    on_output: Callable[[bytes], None],
    cwd: Path | str | None = None,
    env: dict[str, str] | None = None,
    stdin: bytes | BinaryIO | None = None,
    merge_errors: bool = True,
    own_group: bool = False,
) -> tuple[int, str]:
    """Run a program, handing over its output as it arrives. Returns its exit code and, when its
    errors are not merged into its output, what it wrote to standard error.

    `stdin` is bytes to send, or an open file the program reads by itself. `own_group` starts the
    program in a process group of its own, apart from the Engine's. The program is stopped if this
    is cancelled or `on_output` raises."""
    proc = await asyncio.create_subprocess_exec(
        *argv,
        cwd=cwd,
        env=env,
        stdin=asyncio.subprocess.DEVNULL if stdin is None else asyncio.subprocess.PIPE
        if isinstance(stdin, bytes)
        else stdin,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.STDOUT if merge_errors else asyncio.subprocess.PIPE,
        start_new_session=own_group,
    )

    async def feed() -> None:
        try:
            proc.stdin.write(stdin)
            await proc.stdin.drain()
        except (BrokenPipeError, ConnectionResetError):
            pass
        finally:
            proc.stdin.close()

    async def errors() -> str:
        return (await proc.stderr.read()).decode(errors="replace") if proc.stderr else ""

    feeder = asyncio.create_task(feed()) if isinstance(stdin, bytes) else None
    said = asyncio.create_task(errors())
    try:
        while chunk := await proc.stdout.read(65536):
            on_output(chunk)
        return await proc.wait(), await said
    except BaseException:
        said.cancel()
        try:
            proc.terminate()
        except (ProcessLookupError, PermissionError):  # gone already, or started as another user
            pass
        try:
            await asyncio.wait_for(proc.wait(), 5)
        except TimeoutError:
            try:
                proc.kill()
            except (ProcessLookupError, PermissionError):
                pass
        raise
    finally:
        if feeder:
            feeder.cancel()


BASE_PATH = "/usr/local/bin:/usr/bin:/bin:/opt/homebrew/bin"


def engine_env(extra: dict[str, str] | None = None) -> dict[str, str]:
    """The environment for git commands the Engine itself runs."""
    return {"PATH": BASE_PATH, "GIT_TERMINAL_PROMPT": "0", "LC_ALL": "C", **(extra or {})}


def as_agent(agent_user: str | None, argv: list[str], env: dict[str, str]) -> tuple[list[str], dict[str, str]]:
    """The command and environment that run `argv` as the agent user with exactly `env`."""
    if not agent_user:
        return argv, env
    # Pass names alone to sudo. Prefix them so neither sudo nor the interpreter
    # consumes the target's settings, then restore exactly the requested environment.
    passed = {"FOREMAN_PASS_" + key: value for key, value in env.items()}
    restore = (
        "import os, sys; "
        "env = {k.removeprefix('FOREMAN_PASS_'): v for k, v in os.environ.items() if k.startswith('FOREMAN_PASS_')}; "
        "os.execvpe(sys.argv[1], sys.argv[1:], env)"
    )
    keep = ["--preserve-env=" + ",".join(passed)] if passed else []
    return ["sudo", "-n", "-u", agent_user, *keep, "--", "python3", "-I", "-c", restore, *argv], {
        "PATH": BASE_PATH, **passed,
    }


class Place(Protocol):
    """Somewhere things run as the agent: a session's, an account's, or a stand-in machine's."""

    url: str  # where the Engine is, seen from there
    scratch: Path  # a folder there to start a program in when it has none of its own

    def env(self) -> dict[str, str]:
        """The path, the home folder and the language, as they are there."""

    async def ready(self) -> None:
        """Make sure the place is there, with its folders."""

    def command(
        self, argv: list[str], env: dict[str, str], cwd: Path | str | None = None
    ) -> tuple[list[str], dict[str, str], Path | str | None]:
        """What to start, with which environment and in which folder, so that `argv` runs there
        in `cwd` with exactly `env`."""

    async def run(
        self,
        argv: list[str],
        env: dict[str, str],
        cwd: Path | str | None = None,
        check: bool = True,
        stdin: bytes | None = None,
    ) -> Result:
        """Run `argv` there and wait for it. A failure names `argv`, not how it was started."""

    async def stop(self) -> None:
        """Stop whatever is still running there."""

    async def trouble(self) -> str:
        """What went wrong with the place itself, in a sentence; empty when nothing did."""

    async def remove(self) -> None:
        """The place is no longer needed. Its folders stay."""


class Process:
    """The process way: a process on the Engine's own machine, as the agent user where one is set
    and as the Engine's own user where none is. Development mode and the tests run this way."""

    def __init__(
        self,
        agent_user: str | None = None,
        url: str = "",
        path: str = BASE_PATH,
        home: Path | str = "/",
        scratch: Path | str = "/",
        folders: tuple[Path, ...] = (),
    ) -> None:
        self.agent_user, self.url, self.path, self.home = agent_user, url, path, str(home)
        self.scratch, self.folders = Path(scratch), folders

    def env(self) -> dict[str, str]:
        return {"PATH": self.path, "HOME": self.home, "LANG": "C.UTF-8"}

    async def ready(self) -> None:
        if self.folders:  # made as the agent user, who is the one that reads and writes them
            argv, env = as_agent(self.agent_user, ["mkdir", "-p", *map(str, self.folders)], {"PATH": BASE_PATH})
            await run(argv, env=env)

    def command(
        self, argv: list[str], env: dict[str, str], cwd: Path | str | None = None
    ) -> tuple[list[str], dict[str, str], Path | str | None]:
        return (*as_agent(self.agent_user, argv, env), cwd)

    async def run(
        self,
        argv: list[str],
        env: dict[str, str],
        cwd: Path | str | None = None,
        check: bool = True,
        stdin: bytes | None = None,
    ) -> Result:
        return await run_there(self, argv, env, cwd, check, stdin)

    async def stop(self) -> None:
        return None  # whoever started a process here holds it, and stops it

    async def trouble(self) -> str:
        return ""

    async def remove(self) -> None:
        return None


async def run_there(
    place: Place, argv: list[str], env: dict[str, str], cwd: Path | str | None, check: bool, stdin: bytes | None
) -> Result:
    started, its_env, its_cwd = place.command(argv, env, cwd)
    result = await run(started, cwd=its_cwd, env=its_env, check=False, stdin=stdin)
    if check and result.code != 0:
        raise CommandFailed(argv, result)
    return result


OWN = Process()  # as the Engine's own user, with no folders: what a turn runs in when it is given no place
