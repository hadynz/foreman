"""Updating the factory: the Engine's container replaced by one from a newer image, with a way back.

The steps are written once, here, and both ways of updating use them: `deploy/update.sh` on the
server, and the button in the Console (`factory.version`). They run in a short-lived **helper**
container started from the *new* Engine image, because the Engine cannot replace the container it
is running in. The helper is given the Docker socket, the factory's data where the Engine has it,
and the Engine's user and socket group. It is called after the Engine's container, with `-update`.

What the helper does (`run`):

1. Reads the running container: its image, ports, mounts, groups, restart policy, and the
   environment it was *started with*. That is its environment less what its image set, so a value
   baked into the old image, such as its build, is never carried over to the new one.
2. Pulls the workbench and browser images that belong to the new Engine image, when that is a
   published one. A locally built one names the images the script has just built.
3. Stops the old container and renames it, with `-previous`. A stopped container kept whole is
   the way back: nothing has to be worked out again to go back.
4. Copies the store, after the stop, into a dated folder of the data, and keeps the newest three.
5. Starts the new container with the same name, ports, mounts, groups, restart policy and
   started-with environment.
6. Waits up to a minute for it to answer.
7. It answers: the old container is removed. It does not: the new one is removed, the store's
   copy is put back, and the old container gets its name back and is started.
8. Writes how it went to a small file in the data, which the Engine that comes up reads.

While it runs there is a marker file in the data; one older than ten minutes is an update that
never finished.

Nothing here is reachable from a session: no `factory` command and no session route leads to it.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from factory import modules
from factory.config import store_file
from factory.procs import Result
from factory.store import now, seconds
from factory.workbench import KIND, OWNER, UPDATE

HELPER, PREVIOUS = "-update", "-previous"  # after the Engine's container's own name
SOCKET = "/var/run/docker.sock"  # where a container that is given the Docker socket has it
FOLDER = "updates"  # in the data: the store's copies, the marker and the outcome
MARKER, OUTCOME = "running.json", "outcome.json"
KEEP = 3  # copies of the store
STOP_WITHIN = 30  # seconds the old Engine is given to stop
HEALTH_WITHIN = 60  # seconds the new Engine is given to answer
STALE = 10 * 60  # seconds after which a marker is an update that never finished
LOG_LINES, LOG_CHARS = 20, 2000  # how much of the new version's log is kept when it did not start
REVISION = "org.opencontainers.image.revision"  # a published image's label: the commit it was built from
BY_VALUE = ("PATH", "HOME")  # with every DOCKER_ name: what the client would read itself if passed by name
HEALTH = "import urllib.request; urllib.request.urlopen('http://127.0.0.1:{port}/api/health', timeout=2)"

NEVER_FINISHED = (
    "An update started and never finished. Look on the server: `docker ps -a` shows what it left, and "
    "docs/guides/update-and-back-up.md says how to go back by hand."
)

# One call of Docker's command-line client: its arguments, and what to add to its environment.
Call = Callable[..., Result]


class Stopped(RuntimeError):
    """The update cannot go on. The message is one sentence for the owner."""


def docker(program: str = "docker", base: dict[str, str] | None = None) -> Call:
    """Docker's command-line client, waited for. `base` is its environment; None is this process's own."""

    def call(*args: str, env: dict[str, str] | None = None) -> Result:
        whole = {**(os.environ if base is None else base), **(env or {})}
        done = subprocess.run(
            [program, *args], env=whole, capture_output=True, text=True, errors="replace", stdin=subprocess.DEVNULL
        )
        return Result(done.returncode, done.stdout, done.stderr)

    return call


def _last(result: Result) -> str:
    """The last line Docker said, cut short: why a call failed."""
    lines = [line.strip() for line in result.text.splitlines() if line.strip()]
    return (lines[-1] if lines else f"it exited {result.code}")[:300]


def _pairs(env: list[str] | None) -> dict[str, str]:
    return dict(entry.split("=", 1) for entry in env or [] if "=" in entry)


def started_with(container: list[str] | None, image: list[str] | None) -> dict[str, str]:
    """The environment a container was started with: its own, less every entry its image set.

    An entry the image set and the start repeated with the same value is left out too, and the
    new image's own value then holds."""
    baked = set(image or [])
    return _pairs([entry for entry in container or [] if entry not in baked])


# --- what is read from Docker ---------------------------------------------------------------------


@dataclass(frozen=True)
class Running:
    """The Engine's container, as it was started."""

    name: str
    image: str  # as it was named when the container was started
    image_id: str
    build: str  # the version it runs
    data: str  # where it has the factory's data
    port: str  # the port it listens on, inside
    started: dict[str, str]  # the environment it was started with
    binds: tuple[str, ...]  # each volume or folder, as `source:target`
    mounts: tuple[str, ...]  # each one given the long way
    ports: tuple[str, ...]
    groups: tuple[str, ...]
    restart: str
    network: str
    init: bool
    user: str  # only when it was started as another user than its image's


@dataclass(frozen=True)
class Image:
    """An Engine image that is on this server."""

    id: str
    build: str
    published: bool
    registry: str  # where its published images are kept
    revision: str  # the whole commit, for a published one


def _inspect(call: Call, what: str, name: str) -> dict | None:
    asked = call(what, "inspect", name)
    try:
        found = json.loads(asked.out) if asked.code == 0 else None
    except ValueError:
        found = None
    return found[0] if isinstance(found, list) and found and isinstance(found[0], dict) else None


def _ports(bindings: dict | None) -> tuple[str, ...]:
    found = []
    for inside, outside in (bindings or {}).items():
        for one in outside or []:
            address = f"{one['HostIp']}:" if one.get("HostIp") else ""
            found.append(f"{address}{one.get('HostPort', '')}:{inside}")
    return tuple(found)


def _mounts(mounts: list[dict] | None) -> tuple[str, ...]:
    found = []
    for mount in mounts or []:
        words = [f"type={mount.get('Type', 'volume')}", f"target={mount['Target']}"]
        words += [f"source={mount['Source']}"] if mount.get("Source") else []
        words += ["readonly"] if mount.get("ReadOnly") else []
        found.append(",".join(words))
    return tuple(found)


def read(call: Call, name: str) -> Running:
    """The Engine's container as it was started, read back from Docker. Nothing is changed."""
    facts = _inspect(call, "container", name)
    if facts is None:
        raise Stopped(f"There is no container called {name} on this server, so there is nothing to update.")
    config, host = facts.get("Config") or {}, facts.get("HostConfig") or {}
    image = _inspect(call, "image", facts.get("Image", ""))
    if image is None:
        raise Stopped(
            f"The image that {name} was started from is no longer on this server, so what the container was "
            "started with cannot be told from what its image set. Nothing was changed."
        )
    baked = image.get("Config") or {}
    env = _pairs(config.get("Env"))
    policy = host.get("RestartPolicy") or {}
    restart = policy.get("Name") or ""
    if restart == "on-failure" and policy.get("MaximumRetryCount"):
        restart = f"on-failure:{policy['MaximumRetryCount']}"
    network = host.get("NetworkMode") or ""
    user = config.get("User") or ""
    return Running(
        name=name,
        image=config.get("Image") or facts.get("Image", ""),
        image_id=facts.get("Image", ""),
        build=env.get("FACTORY_BUILD") or "dev",
        data=env.get("FACTORY_DATA") or "/data",
        port=env.get("FACTORY_PORT") or "8080",
        started=started_with(config.get("Env"), baked.get("Env")),
        binds=tuple(host.get("Binds") or []),
        mounts=_mounts(host.get("Mounts")),
        ports=_ports(host.get("PortBindings")),
        groups=tuple(str(group) for group in host.get("GroupAdd") or []),
        restart="" if restart == "no" else restart,
        network="" if network in ("default", "bridge") else network,
        init=bool(host.get("Init")),
        user="" if user == (baked.get("User") or "") else user,
    )


def image_facts(call: Call, image: str) -> Image:
    """What an Engine image on this server says about itself."""
    facts = _inspect(call, "image", image)
    if facts is None:
        raise Stopped(f"The image {image} is not on this server. Nothing was changed.")
    config = facts.get("Config") or {}
    env, labels = _pairs(config.get("Env")), config.get("Labels") or {}
    return Image(
        id=facts.get("Id", ""),
        build=env.get("FACTORY_BUILD") or "dev",
        published=env.get("FACTORY_PUBLISHED", "") not in ("", "0"),
        registry=env.get("FACTORY_REGISTRY") or "",
        revision=labels.get(REVISION) or "",
    )


def belonging(new: Image) -> dict[str, str]:
    """The workbench and browser images that belong to a published Engine image: the ones published
    from the same commit. Empty for an image built from a clone, whose two were built beside it."""
    if not (new.published and new.registry and new.revision):
        return {}
    return {
        "FACTORY_WORKBENCH_IMAGE": f"{new.registry}-workbench:{new.revision}",
        "FACTORY_BROWSER_IMAGE": f"{new.registry}-browser:{new.revision}",
    }


def leftovers(call: Call, name: str) -> dict[str, str]:
    """The helper and the kept old container of this Engine that are on the server, each with its state."""
    listed = call("ps", "--all", "--filter", f"name={name}-", "--format", "{{.Names}} {{.State}}")
    found = {}
    for line in listed.out.splitlines() if listed.code == 0 else []:
        container, _, state = line.strip().partition(" ")
        if container in (f"{name}{HELPER}", f"{name}{PREVIOUS}"):
            found[container] = state.strip()
    return found


# --- the command lines ----------------------------------------------------------------------------


def _target(bind: str) -> str:
    parts = bind.split(":")
    return parts[1] if len(parts) > 1 else ""


def helper(old: Running, image: str, socket: str = "", group: str = "") -> list[str]:
    """The arguments that start the helper: the new image, the Docker socket, the factory's data
    where the Engine has it, and the Engine's user and groups. It is on no network: Docker itself
    does the pulling. `socket` and `group` are for an Engine that was given no socket of its own."""
    given = next((bind for bind in old.binds if _target(bind) == SOCKET), "")
    given = given or (f"{socket}:{SOCKET}" if socket else "")
    if not given:
        raise Stopped("The Engine was given no Docker socket, so nothing here can start the update's helper.")
    data = next((bind for bind in old.binds if _target(bind) == old.data), "")
    if not data:
        raise Stopped(
            f"The container {old.name} has no volume or folder at {old.data} that the update can find, so its "
            "data could not be handed to a new one. Nothing was changed."
        )
    argv = ["run", "--detach", "--name", f"{old.name}{HELPER}", "--network", "none"]
    argv += ["--label", f"{OWNER}={old.name}", "--label", f"{KIND}={UPDATE}"]
    for one in old.groups or ((group,) if group else ()):
        argv += ["--group-add", one]
    argv += ["--user", old.user] if old.user else []
    argv += ["--volume", given, "--volume", data, "--env", f"DOCKER_CONFIG={old.data}/docker-client"]
    return [*argv, "--entrypoint", "python", image, "-m", "factory.update", "run", "--container", old.name,
            "--image", image]  # fmt: skip


def engine(old: Running, image: str, replace: dict[str, str] | None = None) -> tuple[list[str], dict[str, str]]:
    """The arguments that start the new Engine as the old one was started, and the environment of
    the client that carries the values: each is passed on by name, so none is on a command line."""
    argv = ["run", "--detach", "--name", old.name]
    argv += ["--init"] if old.init else []
    argv += ["--restart", old.restart] if old.restart else []
    argv += ["--network", old.network] if old.network else []
    for port in old.ports:
        argv += ["--publish", port]
    for bind in old.binds:
        argv += ["--volume", bind]
    for mount in old.mounts:
        argv += ["--mount", mount]
    for group in old.groups:
        argv += ["--group-add", group]
    argv += ["--user", old.user] if old.user else []
    passed = {}
    for name, value in (old.started | (replace or {})).items():
        if name in BY_VALUE or name.startswith("DOCKER_"):
            argv += ["--env", f"{name}={value}"]
        else:
            argv += ["--env", name]
            passed[name] = value
    return [*argv, image], passed


# --- the store's copies ---------------------------------------------------------------------------


def _folder(data: Path) -> Path:
    folder = Path(data) / FOLDER
    folder.mkdir(parents=True, exist_ok=True)
    folder.chmod(0o700)  # a copy of the store holds what the store holds
    return folder


def _store_files(data: Path) -> list[Path]:
    store = store_file(data)
    return [store, store.with_name(store.name + "-wal"), store.with_name(store.name + "-shm")]


def copy_store(data: Path, stamp: str) -> Path:
    """Copy the store, and the two files SQLite may keep beside it, into a folder of its own.
    Only ever after the Engine has stopped: a copy of a store in use is not a whole one."""
    copy = _folder(data) / f"store-{stamp}"
    copy.mkdir(mode=0o700, exist_ok=True)
    for file in _store_files(data):
        if file.exists():
            shutil.copy2(file, copy / file.name)
    return copy


def restore_store(copy: Path, data: Path) -> None:
    """Put a copy of the store back as it was: a file the copy does not hold was not there."""
    files = _store_files(data)
    if not (copy / files[0].name).exists():
        return  # there was no store to copy
    for file in files:
        if (copy / file.name).exists():
            shutil.copy2(copy / file.name, file)
        else:
            file.unlink(missing_ok=True)


def rotate(data: Path, keep: int = KEEP) -> list[str]:
    """Remove all but the newest copies of the store, and return the names of those removed."""
    copies = sorted(path for path in _folder(data).glob("store-*") if path.is_dir())
    gone = copies[:-keep] if keep else copies
    for old in gone:
        shutil.rmtree(old, ignore_errors=True)
    return [old.name for old in gone]


# --- the marker and the outcome -------------------------------------------------------------------


def _write(file: Path, value: dict) -> None:
    waiting = file.with_name(file.name + ".new")
    waiting.write_text(json.dumps(value))
    waiting.replace(file)


def _load(file: Path) -> dict | None:
    try:
        value = json.loads(file.read_text())
    except (OSError, ValueError):
        return None
    return value if isinstance(value, dict) and isinstance(value.get("at"), str) else None


def begin(data: Path, was: str, to: str) -> None:
    """Say that an update is running, for a Console that reconnects in the middle of one."""
    _write(_folder(data) / MARKER, {"at": now(), "from": was, "to": to})


def end(data: Path, was: str, to: str, ok: bool, message: str, log: str = "") -> None:
    """Keep how an update went, and say that none is running any more."""
    _write(_folder(data) / OUTCOME, {"at": now(), "from": was, "to": to, "ok": ok, "message": message, "log": log})
    (Path(data) / FOLDER / MARKER).unlink(missing_ok=True)


def state(data: Path) -> dict:
    """Whether an update is running, and how the last one went: `{"running", "last"}`.
    Nothing is written. A marker older than ten minutes is an update that never finished."""
    folder = Path(data) / FOLDER
    marker, last = _load(folder / MARKER), _load(folder / OUTCOME)
    running = False
    if marker:
        try:
            running = seconds(marker["at"]) <= STALE
        except ValueError:
            running = False
        if not running and (last is None or last["at"] < marker["at"]):
            last = {"at": marker["at"], "from": marker.get("from"), "to": marker.get("to"), "ok": False,
                    "message": NEVER_FINISHED}  # fmt: skip
    if last:
        last = {"at": last["at"], "from": last.get("from"), "to": last.get("to"), "ok": bool(last.get("ok")),
                "message": str(last.get("message") or ""), "log": str(last.get("log") or "")}  # fmt: skip
    return {"running": running, "last": last}


# --- the routine ----------------------------------------------------------------------------------


def launch(call: Call, name: str, image: str, socket: str = "", group: str = "") -> str:
    """Start the helper that updates the Engine's container to `image`, and return its name.
    Nothing is changed when this refuses."""
    old = read(call, name)
    left = leftovers(call, name)
    mine, previous = f"{name}{HELPER}", f"{name}{PREVIOUS}"
    if left.get(mine) == "running":
        raise Stopped("An update is already running.")
    if previous in left:
        raise Stopped(
            f"A container called {previous} is on this server, left by an update that did not finish. It is the "
            f"factory as it was before that update. Look at it (`docker logs {previous}`), then remove it "
            f"(`docker rm {previous}`), or go back to it as docs/guides/update-and-back-up.md says."
        )
    if mine in left:  # one that ended and left nothing behind: it is over
        call("rm", "--force", mine)
    made = call(*helper(old, image, socket, group))
    if made.code != 0:
        raise Stopped(f"The update's helper container could not be started ({_last(made)}). Nothing was changed.")
    return mine


def _healthy(call: Call, old: Running, sleep: Callable[[float], None]) -> bool:
    probe = HEALTH.format(port=old.port)
    for _ in range(HEALTH_WITHIN):
        if call("exec", old.name, "python", "-c", probe).code == 0:
            return True
        told = call("container", "inspect", "--format", "{{.State.Status}}", old.name)
        if told.code != 0 or told.out.strip() in ("exited", "dead"):
            return False
        sleep(1)
    return False


def _go_back(call: Call, old: Running, copy: Path | None, data: Path) -> str:
    """Remove the new container, put the store back, and start the old container under its own
    name again. Returns what to tell the owner."""
    previous = f"{old.name}{PREVIOUS}"
    call("rm", "--force", old.name)  # the new one, if it was made: the old one is called `previous` now
    by_hand = f"on the server, run `docker rename {previous} {old.name}` and `docker start {old.name}`"
    if copy is not None:
        try:
            restore_store(copy, data)
        except OSError as problem:
            return (
                f"The store's copy in {copy} could not be put back ({problem}), so the old version was not "
                f"started. Put the copy's files back in {store_file(data).parent} by hand; then, {by_hand}."
            )
    renamed = call("rename", previous, old.name)
    started = call("start", old.name) if renamed.code == 0 else renamed
    if started.code != 0:
        return f"The factory could not be put back by itself ({_last(started)}): {by_hand}."
    return f"The factory went back to {old.build}, with its store as it was before the update."


def _replace(
    call: Call, old: Running, new: Image, image: str, data: Path, say: Callable[[str], None], sleep
) -> tuple[bool, str, str]:
    previous = f"{old.name}{PREVIOUS}"
    replace = belonging(new)
    for key, wanted in replace.items():
        # Keep the new name for a later re-enable, without downloading an unused image.
        if key == "FACTORY_BROWSER_IMAGE" and not modules.browser_enabled(data):
            continue
        say(f"pulling {wanted}")
        pulled = call("pull", "--quiet", wanted)
        if pulled.code != 0:
            raise Stopped(f"The image {wanted} could not be pulled ({_last(pulled)}). Nothing was changed.")
    if previous in leftovers(call, old.name):
        raise Stopped(
            f"A container called {previous} is on this server, left by an update that did not finish. "
            "Nothing was changed."
        )
    say(f"stopping {old.name}; its container is kept as {previous} until the new version answers")
    stopped = call("stop", "--time", str(STOP_WITHIN), old.name)
    if stopped.code != 0:
        raise Stopped(f"The container {old.name} could not be stopped ({_last(stopped)}). Nothing was changed.")
    renamed = call("rename", old.name, previous)
    if renamed.code != 0:
        call("start", old.name)
        raise Stopped(
            f"The container {old.name} could not be renamed ({_last(renamed)}). It was started again, and "
            "nothing else was changed."
        )
    copy, log = None, ""
    try:
        copy = copy_store(data, f"{datetime.now(UTC):%Y-%m-%dT%H%M%SZ}-{old.build}")
        rotate(data)
        say(f"the store is copied to {copy}; starting {new.build}")
        argv, passed = engine(old, image, replace)
        made = call(*argv, env=passed)
        if made.code != 0:
            raise Stopped(f"The new version's container could not be started ({_last(made)}).")
        if _healthy(call, old, sleep):
            call("rm", "--force", previous)
            return True, f"The factory was updated from {old.build} to {new.build}.", ""
        said = call("logs", "--tail", str(LOG_LINES * 2), old.name)
        log = "\n".join(said.text.splitlines()[-LOG_LINES:])[-LOG_CHARS:]
        why = f"The new version, {new.build}, did not answer within a minute."
    except Stopped as stopped_here:
        why = str(stopped_here)
    except Exception as problem:  # noqa: BLE001 - whatever went wrong, the factory must come back
        why = f"The update stopped on something it did not expect ({type(problem).__name__}: {problem})."
    back = _go_back(call, old, copy, data)
    last = log.splitlines()[-1].strip()[:300] if log.strip() else ""
    return False, f"{why} {back}" + (f" Its last log line: {last}" if last else ""), log


def run(
    call: Call, name: str, image: str, say: Callable[[str], None] = print, sleep: Callable[[float], None] = time.sleep
) -> bool:
    """Update the Engine's container `name` to `image`, or go back. True when the new version runs."""
    try:
        old, new = read(call, name), image_facts(call, image)
    except Stopped as stopped:
        say(str(stopped))
        # The Engine marks an update as running when the button is pressed. Where the data is could
        # not be read from the container, so it is looked for where this image has it.
        data = Path(os.environ.get("FACTORY_DATA") or "/data")
        marked = _load(data / FOLDER / MARKER)
        if marked:
            end(data, str(marked.get("from")), str(marked.get("to")), False, str(stopped))
        return False
    data = Path(old.data)
    begin(data, old.build, new.build)
    say(f"updating {name} from {old.build} to {new.build}")
    log = ""
    try:
        ok, message, log = _replace(call, old, new, image, data, say, sleep)
    except Stopped as stopped:
        ok, message = False, str(stopped)
    except Exception as problem:  # noqa: BLE001 - how it went is always written down
        ok, message = False, f"The update stopped on something it did not expect ({type(problem).__name__}: {problem})."
    end(data, old.build, new.build, ok, message, log)
    if log:
        say("the new version's last log lines:\n" + log)
    say(message)
    return ok


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m factory.update", description="Update the factory's Engine.")
    doing = parser.add_subparsers(dest="doing", required=True, metavar="start|run")
    for word, what in (
        ("start", "start the helper container that does the update, and print its name"),
        ("run", "do the update: what the helper container runs"),
    ):
        one = doing.add_parser(word, help=what)
        one.add_argument("--container", required=True, help="the Engine's container's name")
        one.add_argument("--image", required=True, help="the new Engine image, by name or by id")
        if word == "start":
            one.add_argument("--socket", default="", help="the Docker socket's path on the server")
    args = parser.parse_args(argv)
    call = docker()
    if args.doing == "run":
        return 0 if run(call, args.container, args.image, lambda words: print(f"update: {words}", flush=True)) else 1
    try:  # as root, in a container of its own: the group the socket belongs to is read from the socket
        group = str(os.stat(SOCKET).st_gid) if os.path.exists(SOCKET) else ""
        print(launch(call, args.container, args.image, args.socket, group), flush=True)
    except Stopped as stopped:
        print(f"update: {stopped}", file=sys.stderr, flush=True)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
