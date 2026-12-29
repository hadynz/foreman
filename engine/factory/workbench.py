"""Where things run as the agent: the one seam, and the container way behind it.

Everything the Engine runs for an agent runs in a place it gets from `Agents`: a session's turns
and git commands, an account's check, a run review's report, the stand-in machine's jobs. `Agents`
is the single place that decides how. There are two ways:

- **The process way** (`factory.procs.Process`): a process on the Engine's own machine. This is
  what runs when the Engine was told no workbench image: from a checkout, and in the tests.
- **The container way**, here: each session in a container of its own, started from the workbench
  image by the Engine through Docker's command-line client. This is a real install.

What a container gets, and nothing more:

- **Its own folders, at the paths the Engine knows them by.** A session's container holds that
  session's working copy and the folder of the account it runs on. An account's check holds that
  account's folder. A stand-in machine holds its own folder. Each is one sub-folder of the
  factory's data volume (`volume-subpath`, which Docker Engine 26.0 brought), or, where the data
  is a folder of the server, that sub-folder itself. The store, the push gate, other sessions and
  other accounts are never mounted.
- **A network of its own**, which the Engine joins under the name `factory-engine`. A session
  reaches the Engine's session routes and push gate there, and the internet. It cannot reach
  another session's container: each is on a different network.
- **No Docker socket, in any form.** The Engine holds the server's socket; nothing here mounts it,
  passes its address, or puts a client in the workbench.
- **No privileges**: every capability dropped, no gaining of new ones, the Engine's own user id
  (never root), and a limit on processes. Memory and processors are limited when the owner sets
  a limit in Settings, under Limits; they are not by default.

A turn's environment travels in the environment of the Docker client and is passed on by name
(`-e NAME`), so no value of it is ever on a command line.

Where the Engine was told a workbench image and Docker cannot be used (no socket, too old, no
image), nothing of a real agent's runs: `Agents.refusal` says why in one sentence, tickets wait,
and readiness shows it. Only development mode's fake agent still runs then, the process way, in
the Engine's own container.

**The evidence browser** (`Browser`, and `factory.modules.browser`) is a second container beside a
session's, started from the browser image the first time the session asks for a picture of a web page
it is serving. It joins the session's container's own network, so `localhost` in the browser
is the session's. It is given no folder at all, the same user and the same lack of privileges, and
a memory limit of its own. It goes with the session's container, and when nothing has asked for it
in a while.

**A repository's image** (`factory.images`) is the workbench with that repository's setup script
run on top. A session of such a repository is started from it, in the same way and with the same
lack of privileges: only the image differs. The Engine builds it here (`Containers.build`), with
Docker's own build, from a folder that holds the script and nothing else.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import secrets
import shutil
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from factory import modules
from factory.procs import BASE_PATH, CommandFailed, Place, Process, Result, engine_env, run, run_there, stream

if TYPE_CHECKING:
    from factory.engine import Engine

ENGINE_ALIAS = "factory-engine"  # the Engine's name on a session's network
TOOLS = "/opt/factory"  # in the workbench: the agent programs, their runtime and the `factory` command
HOME = "/home/agent"
PATH = f"{TOOLS}/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"
LEAST_API = (1, 45)  # Docker Engine 26.0, the first that mounts one sub-folder of a volume
OWNER, KIND, ID, SPEC = "foreman.factory", "foreman.kind", "foreman.id", "foreman.spec"  # labels
# Two more labels, of an image the factory built for a repository (`factory.images`): what names
# the image, and the workbench image it was built on.
FINGERPRINT, BUILT_ON = "foreman.fingerprint", "foreman.workbench"
BUILD_KEPT = 64_000  # bytes of a build's output that are kept while it runs: the last of it
UPDATE = "update"  # the kind of the helper container that updates the Engine (`factory.update`): never swept
FAKE = "fake"  # development mode's agent, which may run in the Engine's own container
TEND_EVERY = 60.0  # seconds between looks for containers whose session is over
DEFAULT_LIMITS = {"session_memory_mb": 0, "session_cpus": 0, "session_processes": 4096}
# The evidence browser's own limits. Memory is a setting, and is limited unless the owner clears
# it: a page can ask for any amount. Processes are not a setting: a browser needs a few hundred.
BROWSER_LIMITS = {"browser_memory_mb": 1024}
BROWSER_PROCESSES = 1024
BROWSER_IDLE = 15 * 60.0  # seconds with nothing asked of a browser before its container is removed
BROWSER_PORT = 9222  # where a session's own script finds the browser it asked for, on its own 127.0.0.1
BROWSER_SCRIPT = ["python", "/opt/browser/capture.py"]  # the one program of the browser image
SERVED_WITHIN = 20  # seconds a browser started for a session's own script may take to answer
SERVE = """echo '{"do": "serve"}' | python /opt/browser/capture.py > /dev/null 2>&1"""

AGAIN = "remove the factory's container and run deploy/install.sh from an up-to-date clone"
NO_CLIENT = (
    "The Engine has no Docker client, and each agent session runs in a container the Engine starts: "
    f"{AGAIN}, which builds an image that has one."
)
NO_DOCKER = (
    "The Engine cannot reach Docker ({why}), and each agent session runs in a container the Engine starts: "
    f"{AGAIN}, which gives the Engine the server's Docker socket."
)
NOT_ALLOWED = (
    "The Engine was given a Docker socket that its user may not use ({why}): the install script gives the "
    "Engine the group the socket belongs to, which works where that group may write to the socket. On Docker "
    "Desktop it may not after Docker Desktop restarts: run deploy/install.sh socket from the clone, and "
    "sessions run again within a minute."
)
AS_ROOT = (
    "The Engine runs as root, and a session's container runs as the Engine's user, which must never be "
    f"root: {AGAIN}, which runs the Engine as a user of its own."
)
TOO_OLD = (
    "Docker Engine {version} on this server is too old to give a session's container one folder of the "
    "factory's data volume: update Docker to 26.0 or newer, then restart the factory."
)
NOT_TOLD = (
    "The Engine runs in a container and was not told both its own name and its data volume "
    f"(FACTORY_CONTAINER, FACTORY_DATA_VOLUME): {AGAIN}, which tells it."
)
NO_IMAGE = "The workbench image {image} is not on this server: " + AGAIN + ", which builds it."
BUILD_BROWSER = "docker build -f deploy/browser.Dockerfile -t {image} ."
NO_BROWSER_NAMED = (
    "The Engine was not told a browser image (FACTORY_BROWSER_IMAGE), so no picture of a web page can "
    f"be taken: {AGAIN}, which builds the image and tells the Engine its name."
)
NO_BROWSER_IMAGE = (
    "The browser image {image} is not on this server, so no picture of a web page can be taken: "
    "build it from an up-to-date clone with `" + BUILD_BROWSER + "`, or run deploy/install.sh again, which "
    "builds it. Nothing needs restarting."
)
BROWSER_KILLED = (
    "The evidence browser ran out of memory{limit} and was stopped. Your turn carries on. Try a smaller size, "
    "a picture without the whole page, or a lighter page; if it still fails, tell the owner with `factory ask` "
    "that the browser's memory limit, the setting `browser_memory_mb`, is too low for these pages."
)
BROWSER_SILENT = "The evidence browser did not answer within {seconds} seconds and was stopped. Try again."
# What Docker said is the Engine's to log, not the agent's to read: it names this install's containers.
BROWSER_BROKEN = (
    "The evidence browser failed to answer. Try again; if it fails again, tell the owner with `factory ask`: "
    "the Engine's log says why."
)
BROWSER_NOT_STARTED = (
    "The evidence browser could not be started. Try again; if it fails again, tell the owner with "
    "`factory ask`: the Engine's log says why."
)
NOT_OURS = (
    "The folders for working copies and accounts belong to another user, from before each session had a "
    f"container: {AGAIN}, which hands them to the Engine's user."
)
KILLED = (
    "Since this session's container started, a process in it was killed for using too much memory{limit}. "
    "If that is what stopped the turn, raise or clear the limit in Settings, under Limits, or have the work use less."
)


class Unavailable(RuntimeError):
    """Nothing can run for this agent now. The message says why, and what to do."""


@dataclass(frozen=True)
class Docker:
    """What the Engine was told about running sessions in containers."""

    image: str  # the workbench image
    prefix: str  # every container and network the factory makes is named with it, and labelled with it
    data_dir: Path  # the factory's data, at the same path in the Engine and in every container
    port: int  # the Engine's port
    # What `data_dir` is to Docker: a named volume, or the full path of a folder on the Docker
    # host. None: the Engine runs on the Docker host itself, and `data_dir` is that folder.
    volume: str | None = None
    engine: str | None = None  # the Engine's own container; None: the Engine runs on the Docker host itself
    program: str = "docker"
    browser: str | None = None  # the image a session's evidence browser is started from; None: there is none

    @property
    def url(self) -> str:
        """Where the Engine is, seen from a container."""
        return f"http://{ENGINE_ALIAS if self.engine else 'host.docker.internal'}:{self.port}"

    @property
    def named(self) -> bool:
        """Whether the factory's data is a named volume, and not a folder of the Docker host."""
        return bool(self.volume) and not self.volume.startswith("/")

    def mount(self, folder: Path) -> str:
        """One folder of the factory's data, mounted where the Engine itself has it."""
        inside = Path(folder).relative_to(self.data_dir)  # anything outside the data is refused here
        if not inside.parts or ".." in inside.parts or "," in f"{folder}{self.volume}":
            raise ValueError(f"{folder} is not a folder inside the factory's data")
        if self.named:
            return f"type=volume,source={self.volume},target={folder},volume-subpath={inside}"
        return f"type=bind,source={Path(self.volume) / inside if self.volume else folder},target={folder}"


def _numbers(version: str) -> tuple[int, ...]:
    return tuple(int(part) for part in version.split(".") if part.isdigit())


class Containers:
    """The container way: what the Engine asks of Docker, and whether it can be asked at all."""

    def __init__(self, docker: Docker, limits: Callable[[], dict] = lambda: DEFAULT_LIMITS) -> None:
        self.docker, self.limits = docker, limits
        self.problem: str | None = "The Engine has not looked for Docker yet."  # None: sessions can run
        self.program = docker.program
        self.host = os.environ.get("DOCKER_HOST", "")
        self.answers = False  # whether Docker answered the last time it was looked for, whatever else is wrong
        self.image_id = ""
        self.user = f"{os.getuid()}:{os.getgid()}"  # the Engine's own: it makes the folders, the container uses them
        self.tended = 0.0
        # Evidence browsers. Why none can be started, when sessions themselves can; the ones this
        # Engine started, each with when it was last asked for; and one ask at a time of each.
        self.browser_problem: str | None = None
        self.browser_id = ""
        self.browsers: dict[str, float] = {}
        self.browser_locks: dict[str, asyncio.Lock] = {}

    # --- asking Docker ------------------------------------------------------------------------

    def client_env(self, passed: dict[str, str] | None = None) -> dict[str, str]:
        """The environment of one Docker client: what is passed on to the container by name, and
        where the daemon is. The client reads no settings file of anybody's."""
        for name in passed or {}:
            if name.startswith("DOCKER_"):  # the client itself would read it
                raise ValueError(f"{name} cannot be passed into a container")
        env = {**(passed or {}), "DOCKER_CONFIG": str(self.docker.data_dir / "docker-client")}
        return env | ({"DOCKER_HOST": self.host} if self.host else {})

    async def call(self, *args: str, check: bool = True) -> Result:
        return await run([self.program, *args], env=engine_env(self.client_env()), check=check)

    async def check(self, *, browser: bool = True) -> None:
        """Look whether sessions can run in containers now, and keep why not."""
        self.problem = await self._problem()
        if self.problem is None and browser:
            await self.check_browser()

    async def check_browser(self) -> None:
        """Look whether an evidence browser can be started now, and keep why not."""
        image = self.docker.browser
        if not image:
            self.browser_problem = NO_BROWSER_NAMED
            return
        found = await self.call("image", "inspect", "--format", "{{.Id}}", image, check=False)
        self.browser_id = found.out.strip() if found.code == 0 else ""
        self.browser_problem = None if self.browser_id else NO_BROWSER_IMAGE.format(image=image)

    async def _problem(self) -> str | None:
        docker = self.docker
        self.answers = False
        program = shutil.which(docker.program)
        if not program:
            return NO_CLIENT
        self.program = program
        if not self.host:  # where the client's own settings say the daemon is, read once
            said = await run([program, "context", "inspect", "--format", "{{.Endpoints.docker.Host}}"], check=False)
            self.host = said.out.strip() if said.code == 0 else ""
        asked = await self.call("version", "--format", "{{.Server.APIVersion}} {{.Server.Version}}", check=False)
        api, _, version = asked.out.strip().partition(" ")
        if asked.code != 0 or not api:
            lines = [line for line in asked.text.splitlines() if line.strip()]
            why = lines[-1].strip().partition(". ")[0].rstrip(".") if lines else "it did not answer"
            if "permission denied" in why.lower():
                return NOT_ALLOWED.format(why="permission denied")
            return NO_DOCKER.format(why=why)
        self.answers = True
        if os.getuid() == 0:
            return AS_ROOT
        if bool(docker.volume) != bool(docker.engine) or (not docker.engine and Path("/.dockerenv").exists()):
            return NOT_TOLD
        if docker.named and _numbers(api) < LEAST_API:
            return TOO_OLD.format(version=version or "of this age")
        found = await self.call("image", "inspect", "--format", "{{.Id}}", docker.image, check=False)
        if found.code != 0:
            return NO_IMAGE.format(image=docker.image)
        self.image_id = found.out.strip()
        for folder in (docker.data_dir / "work", docker.data_dir / "accounts"):
            if folder.exists() and not os.access(folder, os.W_OK | os.X_OK):
                return NOT_OURS
        return None

    # --- the command lines --------------------------------------------------------------------

    def _guarded(self, name: str, kind: str, of: int, folders: tuple[Path, ...]) -> list[str]:
        """What every container is started with: its name and labels, a network of its own, the
        Engine's user id, no privileges, its limits, and its own folders and nothing else."""
        limits = DEFAULT_LIMITS | self.limits()
        argv = ["--init", "--name", name, "--network", name]
        argv += ["--label", f"{OWNER}={self.docker.prefix}", "--label", f"{KIND}={kind}", "--label", f"{ID}={of}"]
        argv += ["--user", self.user, "--cap-drop", "ALL", "--security-opt", "no-new-privileges"]
        argv += ["--pids-limit", str(limits["session_processes"])]
        if limits["session_memory_mb"]:  # with no swap beyond it, so that the limit is the limit
            memory = f"{limits['session_memory_mb']}m"
            argv += ["--memory", memory, "--memory-swap", memory]
        if limits["session_cpus"]:
            argv += ["--cpus", str(limits["session_cpus"])]
        if not self.docker.engine:  # the Engine is on the Docker host: this name leads to it
            argv += ["--add-host", "host.docker.internal:host-gateway"]
        for folder in folders:
            argv += ["--mount", self.docker.mount(folder)]
        return argv

    def create(self, name: str, kind: str, of: int, folders: tuple[Path, ...], image: str | None = None) -> list[str]:
        """The arguments that start a container which stays, idle, until it is removed. `image` is
        a repository's own image, by its tag, for a session of that repository; None is the
        workbench. Everything else is the same either way."""
        made = self._guarded(name, kind, of, folders)
        # A repository image's tag holds its fingerprint, which the workbench image is part of.
        spec = hashlib.sha256(json.dumps([image or self.image_id, *made]).encode()).hexdigest()[:16]
        return ["run", "--detach", *made, "--label", f"{SPEC}={spec}", "--workdir", str(folders[0]),
                "--entrypoint", "sleep", image or self.docker.image, "infinity"]  # fmt: skip

    async def build(self, args: list[str], within: float) -> tuple[int | None, str]:
        """Run one `docker build` with these arguments, and return how it ended and the last of
        what it said. None: it was still going after `within` seconds, and was stopped.

        The client's environment is the Engine's own for Docker and nothing else: no credential
        of any registry, and nothing of a session."""
        said: deque[bytes] = deque()
        size = 0

        def take(chunk: bytes) -> None:
            nonlocal size
            said.append(chunk)
            size += len(chunk)
            while size > BUILD_KEPT and len(said) > 1:
                size -= len(said.popleft())

        def text() -> str:
            return b"".join(said).decode(errors="replace")

        # Plain lines of output, whichever of Docker's two ways of building the client uses.
        env = engine_env(self.client_env() | {"BUILDKIT_PROGRESS": "plain"})
        try:
            code, _ = await asyncio.wait_for(stream([self.program, "build", *args], take, env=env), within)
        except TimeoutError:
            return None, text()
        return code, text()

    def once(
        self, name: str, of: int, folders: tuple[Path, ...], argv: list[str], env: dict[str, str], cwd: Path | str
    ) -> list[str]:
        """The arguments that run one command in a container of its own, gone when the command ends."""
        passed = [word for name_ in env for word in ("--env", name_)]
        made = self._guarded(name, "account", of, folders)
        return ["run", "--rm", "--interactive", *made, "--workdir", str(cwd), *passed,
                "--entrypoint", argv[0], self.docker.image, *argv[1:]]  # fmt: skip

    def browser(self, name: str, session: str, of: int, started: str = "") -> list[str]:
        """The arguments that start a session's evidence browser, which stays, idle, until it is
        removed. It is on the session's container's own network and no other, runs as the same
        user with the same lack of privileges, and is given no folder, no environment and no
        socket: a picture leaves it as the answer to a command, never as a file. `started` is when
        the session's container started: a browser made for an earlier start is not kept."""
        limits = BROWSER_LIMITS | self.limits()
        argv = ["--init", "--name", name, "--network", f"container:{session}"]
        argv += ["--label", f"{OWNER}={self.docker.prefix}", "--label", f"{KIND}=browser", "--label", f"{ID}={of}"]
        argv += ["--user", self.user, "--cap-drop", "ALL", "--security-opt", "no-new-privileges"]
        argv += ["--pids-limit", str(BROWSER_PROCESSES)]
        if limits["browser_memory_mb"]:  # with no swap beyond it, as for a session
            memory = f"{limits['browser_memory_mb']}m"
            argv += ["--memory", memory, "--memory-swap", memory]
        spec = hashlib.sha256(json.dumps([self.browser_id, started, *argv]).encode()).hexdigest()[:16]
        return ["run", "--detach", *argv, "--label", f"{SPEC}={spec}", str(self.docker.browser)]

    def inside(self, name: str, argv: list[str], env: dict[str, str], cwd: Path | str | None) -> list[str]:
        """The arguments that run one command in a container that is already there."""
        passed = [word for name_ in env for word in ("--env", name_)]
        where = ["--workdir", str(cwd)] if cwd else []
        return ["exec", "--interactive", "--user", self.user, *where, *passed, name, *argv]

    # --- networks, and tidying up -------------------------------------------------------------

    async def network(self, name: str, kind: str, of: int) -> None:
        labels = ["--label", f"{OWNER}={self.docker.prefix}", "--label", f"{KIND}={kind}", "--label", f"{ID}={of}"]
        made = await self.call("network", "create", *labels, name, check=False)
        if made.code != 0 and "already exists" not in made.text:
            raise CommandFailed(["docker", "network", "create", name], made)

    async def join(self, name: str) -> None:
        """Put the Engine on a container's network, under the name sessions know it by."""
        if not self.docker.engine:
            return
        joined = await self.call("network", "connect", "--alias", ENGINE_ALIAS, name, self.docker.engine, check=False)
        if joined.code != 0 and "already exists" not in joined.text:
            raise CommandFailed(["docker", "network", "connect", name, self.docker.engine], joined)

    async def drop(self, name: str) -> None:
        """Remove a container and its network. Neither being there is not a failure."""
        await self.call("rm", "--force", name, check=False)
        if self.docker.engine:
            await self.call("network", "disconnect", "--force", name, self.docker.engine, check=False)
        await self.call("network", "rm", name, check=False)

    async def end_browser(self, name: str, known: bool = True) -> None:
        """Remove an evidence browser. With `known`, only one this Engine started: nothing is
        asked of Docker for a session that never had one."""
        if known and name not in self.browsers:
            return
        self.browsers.pop(name, None)
        self.browser_locks.pop(name, None)
        await self.call("rm", "--force", name, check=False)

    async def idle_browsers(self) -> None:
        """Remove the evidence browsers nothing has asked for in a while. The next ask starts a fresh one."""
        for name, last in list(self.browsers.items()):
            lock = self.browser_locks.get(name)
            if time.monotonic() - last >= BROWSER_IDLE and not (lock and lock.locked()):
                await self.end_browser(name)

    async def sweep(self, sessions: set[int], machines: set[int], everything_else: bool = False) -> None:
        """Remove the factory's containers and networks that nothing needs: every one but those
        of the sessions and stand-in machines named. Only what carries this factory's label is
        ever looked at. A container that lives for one command is left alone unless
        `everything_else`, which is for when the Engine starts and nothing can be running.
        An evidence browser stays only while its session does and this Engine remembers starting
        it: one left by an Engine that has since restarted goes, and is started again when asked for.
        The helper container of an update is never touched here: it is at work while the Engine it
        started is starting, and `factory.version` reports one that was left behind."""
        mine = f"label={OWNER}={self.docker.prefix}"
        labels = f'{{{{.Label "{KIND}"}}}} {{{{.Label "{ID}"}}}}'
        found = await self.call("ps", "--all", "--filter", mine, "--format", "{{.Names}} " + labels, check=False)
        nets = await self.call("network", "ls", "--filter", mine, "--format", "{{.Name}} " + labels, check=False)
        names = set()
        for listed in found.out.splitlines():  # browsers first: each shares the network of a container below
            name, kind, of = (listed.split() + ["", ""])[:3]
            stays = of.isdigit() and int(of) in sessions and name in self.browsers
            if kind == "browser" and not stays and name.startswith(self.docker.prefix):
                await self.end_browser(name, known=False)
        for listed in (found.out + nets.out).splitlines():
            name, kind, of = (listed.split() + ["", ""])[:3]
            if kind in ("browser", UPDATE):
                continue
            kept = {"session": sessions, "machine": machines}.get(kind)
            if kept is None and not everything_else:
                continue
            if not (kept is not None and of.isdigit() and int(of) in kept):
                names.add(name)
        for name in sorted(names):
            if name.startswith(self.docker.prefix):
                await self.drop(name)


class _Contained:
    """What both kinds of container place share."""

    def __init__(self, way: Containers, kind: str, of: int, name: str, folders: tuple[Path, ...], scratch: Path):
        self.way, self.kind, self.of, self.name, self.folders = way, kind, of, name, folders
        self.url, self.scratch = way.docker.url, scratch

    def env(self) -> dict[str, str]:
        env = {"PATH": PATH, "HOME": HOME, "LANG": "C.UTF-8"}
        if not self.way.docker.named:
            # A folder of the Docker host can show inside a container as another user's (Docker's
            # desktop versions do that), and git then refuses the working copy. It is the place's own.
            trusted = {"GIT_CONFIG_KEY_0": "safe.directory", "GIT_CONFIG_VALUE_0": str(self.folders[0])}
            env |= {"GIT_CONFIG_COUNT": "1", **trusted}
        return env

    def _folders(self) -> None:
        for folder in self.folders:  # by the Engine, whose user id the container runs as
            folder.mkdir(parents=True, exist_ok=True)

    async def run(
        self,
        argv: list[str],
        env: dict[str, str],
        cwd: Path | str | None = None,
        check: bool = True,
        stdin: bytes | None = None,
    ) -> Result:
        return await run_there(self, argv, env, cwd, check, stdin)

    async def trouble(self) -> str:
        return ""


class Kept(_Contained):
    """A container that stays for as long as what it is for: a session's, or a stand-in machine's.
    Everything run there is run inside it."""

    def __init__(
        self,
        way: Containers,
        kind: str,
        of: int,
        folders: tuple[Path, ...],
        engine: bool,
        image: str | None = None,
    ) -> None:
        super().__init__(way, kind, of, f"{way.docker.prefix}-{kind[0]}{of}", folders, folders[0])
        self.engine = engine  # whether what runs there talks to the Engine
        self.image = image  # a repository's own image, by its tag; None: the workbench
        self.browser_name = f"{self.name}-browser"  # a session's evidence browser, when it has asked for one
        self._killed = ""

    async def ready(self) -> None:
        way = self.way
        self._folders()
        create = way.create(self.name, self.kind, self.of, self.folders, self.image)
        spec = next(word for word in create if word.startswith(f"{SPEC}="))
        ask = "|".join(["{{.State.Running}}", *('{{index .Config.Labels "' + label + '"}}' for label in (OWNER, SPEC))])
        found = await way.call("container", "inspect", "--format", ask, self.name, check=False)
        running, owner, made_as = (found.out.strip().split("|") + ["", "", ""])[:3]
        if found.code == 0 and owner != way.docker.prefix:
            raise RuntimeError(f"A container called {self.name} is on this server, and this factory did not make it.")
        if found.code == 0 and f"{SPEC}={made_as}" != spec:
            # Made from another image (the workbench's, or the repository's own), or with other
            # limits: made afresh, at the start of a turn.
            await way.end_browser(self.browser_name)  # it shared the network of the one that goes
            await way.call("rm", "--force", self.name, check=False)
            found = Result(1, "", "")
        if found.code != 0:
            await way.network(self.name, self.kind, self.of)
            await way.call(*create)
        elif running != "true":
            await way.call("start", self.name)
        if self.engine:
            await way.join(self.name)

    def command(
        self, argv: list[str], env: dict[str, str], cwd: Path | str | None = None
    ) -> tuple[list[str], dict[str, str], Path | str | None]:
        return [self.way.program, *self.way.inside(self.name, argv, env, cwd)], self.way.client_env(env), None

    async def _oom(self) -> str:
        asked = await self.way.call("container", "inspect", "--format", "{{.State.OOMKilled}}", self.name, check=False)
        if asked.out.strip() != "true":
            return ""
        limit = (DEFAULT_LIMITS | self.way.limits())["session_memory_mb"]
        return KILLED.format(limit=f" (its limit is {limit} MB)" if limit else "")

    async def stop(self) -> None:
        """Stop everything in the container, and leave it there for the next turn. A command
        started in a container outlives the client that started it, so killing the client is not enough."""
        self._killed = self._killed or await self._oom()  # asked first: starting it again forgets
        await self.way.end_browser(self.browser_name)  # its network is this container's, which starts afresh
        await self.way.call("restart", "--time", "0", self.name, check=False)

    async def trouble(self) -> str:
        return self._killed or await self._oom()

    async def remove(self) -> None:
        await self.way.end_browser(self.browser_name)
        await self.way.drop(self.name)


class BrowserTrouble(RuntimeError):
    """The evidence browser itself failed: out of memory, or silent. The message is for the agent."""


class Browser:
    """A session's evidence browser: a container beside the session's own, from the browser image.

    It is started the first time it is asked for, and whenever the one that is there no longer
    fits: another image, another memory limit, or a session's container that has started again
    since. Everything asked of it is one run of the image's capture script, with the request on
    its standard input and the answer on its standard output. A failure here is never the failure
    of a turn: it is the answer to one command."""

    def __init__(self, way: Containers, session_id: int) -> None:
        self.way, self.of = way, session_id
        self.session = f"{way.docker.prefix}-s{session_id}"
        self.name = f"{self.session}-browser"

    @property
    def lock(self) -> asyncio.Lock:
        """One thing at a time is asked of a browser, so that two pictures never share its memory."""
        return self.way.browser_locks.setdefault(self.name, asyncio.Lock())

    async def ready(self) -> None:
        way = self.way
        if way.browser_problem is not None or not way.browser_id:
            await way.check_browser()  # the image may have been built since
        if way.browser_problem is not None:
            raise Unavailable(way.browser_problem)
        told = await way.call("container", "inspect", "--format", "{{.State.Running}}|{{.State.StartedAt}}",
                              self.session, check=False)  # fmt: skip
        running, _, started = told.out.strip().partition("|")
        if told.code != 0 or running != "true":
            raise BrowserTrouble("This session has no running container for a browser to join. Try again.")
        create = way.browser(self.name, self.session, self.of, started)
        spec = next(word for word in create if word.startswith(f"{SPEC}="))
        ask = "|".join(["{{.State.Running}}", *('{{index .Config.Labels "' + label + '"}}' for label in (OWNER, SPEC))])
        found = await way.call("container", "inspect", "--format", ask, self.name, check=False)
        up, owner, made_as = (found.out.strip().split("|") + ["", "", ""])[:3]
        if found.code == 0 and owner != way.docker.prefix:
            raise RuntimeError(f"A container called {self.name} is on this server, and this factory did not make it.")
        if found.code == 0 and (up != "true" or f"{SPEC}={made_as}" != spec):
            await way.call("rm", "--force", self.name, check=False)  # stopped, or made for something else
            found = Result(1, "", "")
        if found.code != 0:
            made = await way.call(*create, check=False)
            if made.code != 0:
                why = (made.text.splitlines() or ["Docker said nothing"])[-1][:300]
                print(f"factory: the evidence browser {self.name} could not be started: {why}", flush=True)
                raise BrowserTrouble(BROWSER_NOT_STARTED)
        way.browsers[self.name] = time.monotonic()

    async def _failed(self, why: str) -> BrowserTrouble:
        """Why the browser gave no answer. It is removed either way: the next ask starts a fresh one."""
        asked = await self.way.call("container", "inspect", "--format", "{{.State.OOMKilled}}", self.name, check=False)
        await self.way.end_browser(self.name)
        if asked.out.strip() == "true":
            limit = (BROWSER_LIMITS | self.way.limits())["browser_memory_mb"]
            return BrowserTrouble(BROWSER_KILLED.format(limit=f" (its limit is {limit} MB)" if limit else ""))
        return BrowserTrouble(why)

    async def ask(self, request: dict, within: float) -> dict:
        """Ask the browser one thing and wait for its answer: `{"ok": …}`, with what it made or why not."""
        async with self.lock:
            await self.ready()
            argv = [self.way.program, "exec", "--interactive", "--user", self.way.user, self.name, *BROWSER_SCRIPT]
            sent = (json.dumps(request) + "\n").encode()
            try:
                env = engine_env(self.way.client_env())
                done = await asyncio.wait_for(run(argv, env=env, check=False, stdin=sent), within)
            except TimeoutError:
                # What was started in the container outlives the client that started it: the container goes.
                raise await self._failed(BROWSER_SILENT.format(seconds=int(within))) from None
            self.way.browsers[self.name] = time.monotonic()
            lines = [line for line in done.out.splitlines() if line.strip()]
            try:
                answer = json.loads(lines[-1]) if lines else None
            except ValueError:
                answer = None
            if not isinstance(answer, dict) or (done.code != 0 and not answer.get("ok")):
                last = (done.err.strip().splitlines() or [f"it exited {done.code}"])[-1][:300]
                print(f"factory: the evidence browser {self.name} gave no answer: {last}", flush=True)
                raise await self._failed(BROWSER_BROKEN)
            if not answer.get("ok") and await self._killed():
                raise await self._failed("")
            return answer

    async def _killed(self) -> bool:
        asked = await self.way.call("container", "inspect", "--format", "{{.State.OOMKilled}}", self.name, check=False)
        return asked.out.strip() == "true"

    async def serve(self) -> dict:
        """Have a browser there that a session's own script can connect to, and say whether it answers."""
        answer = await self.ask({"do": "served", "wait": 0}, 30)
        if not answer.get("ok"):
            async with self.lock:  # started apart from any client, so that it stays when this call is over
                await self.way.call("exec", "--detach", "--user", self.way.user, self.name, "sh", "-c", SERVE)
            answer = await self.ask({"do": "served", "wait": SERVED_WITHIN}, SERVED_WITHIN + 30)
        return answer


class Once(_Contained):
    """A container for each command, gone when the command ends: for what runs outside a session,
    such as checking an account. It never talks to the Engine, so the Engine is not on its network."""

    def __init__(self, way: Containers, of: int, folders: tuple[Path, ...]) -> None:
        name = f"{way.docker.prefix}-a{of}-{secrets.token_hex(4)}"
        super().__init__(way, "account", of, name, folders, Path("/tmp"))

    async def ready(self) -> None:
        self._folders()
        await self.way.network(self.name, self.kind, self.of)

    def command(
        self, argv: list[str], env: dict[str, str], cwd: Path | str | None = None
    ) -> tuple[list[str], dict[str, str], Path | str | None]:
        made = self.way.once(self.name, self.of, self.folders, argv, env, cwd or self.scratch)
        return [self.way.program, *made], self.way.client_env(env), None

    async def stop(self) -> None:
        await self.way.call("rm", "--force", self.name, check=False)

    async def remove(self) -> None:
        await self.way.drop(self.name)


class Agents:
    """The seam: the one place that decides how anything runs as the agent.

    - No workbench image was named (a checkout, the tests): the process way, for everything.
    - One was named and Docker can be used (a real install): the container way, for everything,
      the fake agent included.
    - One was named and Docker cannot be used: nothing of a real agent's runs, and `refusal` says
      why. The fake agent, which development mode adds, runs the process way in the Engine's own
      container; so does the stand-in machine, which only development mode has."""

    def __init__(
        self,
        data_dir: Path,
        url: str,
        agent_user: str | None = None,
        home: Callable[[], Path] | None = None,
        containers: Containers | None = None,
    ) -> None:
        self.data_dir, self.url, self.agent_user, self.containers = Path(data_dir), url, agent_user, containers
        self.home = home or (lambda: self.data_dir / "home")  # the process way's home folder, asked when needed

    def refusal(self, agent: str) -> str | None:
        """Why nothing can run for this agent now, in one sentence; None when it can."""
        if self.containers is None or self.containers.problem is None or agent == FAKE:
            return None
        return self.containers.problem

    def _contained(self, agent: str) -> bool:
        why = self.refusal(agent)
        if why:
            raise Unavailable(why)
        return self.containers is not None and self.containers.problem is None

    def _process(self, scratch: Path, folders: tuple[Path, ...]) -> Process:
        path = f"{self.data_dir / 'bin'}:{BASE_PATH}"  # with the `factory` command the Engine writes there
        return Process(self.agent_user, self.url, path, self.home(), scratch, folders)

    def session(
        self, session_id: int, workdir: Path, agent: str, account_folder: Path, image: str | None = None
    ) -> Place:
        """Where a session runs: its working copy and its account's folder, and nothing else.
        `image` is its repository's own image, where it has one; a process has no image."""
        folders = (Path(workdir), Path(account_folder))
        if self._contained(agent):
            return Kept(self.containers, "session", session_id, folders, engine=True, image=image)
        return self._process(Path(workdir), folders)

    def account(self, account_id: int, agent: str, folder: Path) -> Place:
        """Where an agent program runs outside any session: that account's folder, and nothing else."""
        if self._contained(agent):
            return Once(self.containers, account_id, (Path(folder),))
        return self._process(self.data_dir / "work", (Path(folder),))

    def browser(self, session_id: int, agent: str) -> Browser | None:
        """A session's evidence browser. None where sessions are processes on the Engine's own
        machine (a checkout, the tests, development mode with no Docker): there is no browser
        there, and `factory.modules.browser` stands in for one."""
        if self._contained(agent):
            return Browser(self.containers, session_id)
        return None

    def browser_refusal(self) -> str:
        """Why no evidence browser can be started, in one sentence, where sessions themselves
        run in containers; empty when one can, and where the sessions' own trouble says it all."""
        way = self.containers
        return "" if way is None or way.problem is not None else (way.browser_problem or "")

    def machine(self, machine_id: int, root: Path) -> Place:
        """Where development mode's stand-in machine runs its jobs: its own folder, and nothing else."""
        if self._contained(FAKE):
            return Kept(self.containers, "machine", machine_id, (Path(root),), engine=False)
        return self._process(Path(root), (Path(root),))


async def tend(engine: Engine) -> None:
    """Once a minute: look again for Docker if it could not be used, and remove the containers of
    sessions that are over (done, failed, or their ticket closed) and of machines that are gone."""
    way = engine.agents.containers
    if way is None or time.monotonic() - way.tended < TEND_EVERY:
        return
    way.tended = time.monotonic()
    with engine.store.read() as conn:
        active = modules.switches(conn)
    if way.problem is not None:
        await way.check(browser=active["browser"])
        if way.problem is None:
            engine.poke()  # tickets that waited for this can start
        return
    for item in modules.PACKAGES:
        if item.tend and active[item.name]:
            await item.tend(engine)
    await way.sweep(*engine.places_in_use())
