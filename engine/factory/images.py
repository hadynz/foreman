"""A repository's setup script, and the image built from it.

The workbench holds only what the factory needs to run a session. A repository whose setup, tests
or checks need other tools says so with one **setup script**: a file of the repository, chosen by
the owner, that installs those tools. The Engine runs it once, as root, while it builds that
**repository's image**: the workbench with the script run on top. Sessions of the repository start
from that image, exactly as from the workbench, and never run as root.

**The script.**

- It is one path in the repository. The owner chooses it from what a look at the main branch
  offers (`scan`), or types it. Nothing is chosen by the factory itself, with one exception: when
  the change of a ticket made by "Prepare this repository" (`prepare`) merges with the owner's
  approval, and the repository has no script, the `.factory/setup.sh` that change added becomes
  it (`merged`).
- It is read from the Engine's own copy of the main branch (the push gate's), never from a
  working copy and never from a ticket's branch. The one exception is a trial build (below),
  whose image no session ever runs from.
- It stands alone: the build is given the script and nothing else of the repository. So a merge
  that does not touch the script never asks for a new image.
- Its path is on that repository's safety floor (`factory.floor.touched`), so a change to it
  always waits for the owner.
- The build holds no secret: no credential of the factory's and nothing of a session. It may
  reach the network, since it installs things.

**The image.**

- It is named after the factory and the repository, and tagged with its **fingerprint**: a hash of
  the script's content, the workbench image it is built on, and the repository's rebuild count
  (`fingerprint`). It carries the factory's labels, so the factory can tell its own images apart.
- When a session starts, the fingerprint is worked out. An image with that tag is used. One that
  is not there is built first, and the session waits, holding no slot (`for_session`).
- After a merge in a repository that has a script, and once when the Engine starts, the image is
  built beside the loop when it is not there, so that the next session rarely waits. One build
  runs at a time (`Images.lock`).
- A build that fails is not tried again by itself: the same script on the same workbench would
  fail the same way, and every session would wait for it. Sessions then run on the last image of
  the repository that built, or on the workbench when there is none, and the ticket says which
  (`Chosen.note`). The owner is told once. "Rebuild" tries again.
- **Rebuild** raises the repository's rebuild count, which makes a new fingerprint, and builds
  without Docker's cache: for newer versions of the same tools.
- **A trial build** is made for a change that touches the script: the script as that change's
  branch has it, built once for each commit, with the outcome on the ticket before the owner
  approves (`trial`). Its image is removed as soon as the build ends.
- Where the Engine cannot use Docker (`off`), nothing is built. The choice is still saved.

An image that is no longer current is removed by the cleanup (`factory.cleanup`), not here.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import re
import shutil
import sqlite3
import tempfile
import traceback
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from factory import floor, gate, notify, settings, work
from factory.auth import Refused
from factory.procs import engine_env, run
from factory.store import now
from factory.workbench import BUILT_ON, FINGERPRINT, ID, KIND, OWNER

if TYPE_CHECKING:
    from factory.engine import Engine

DEFAULT_PATH = ".factory/setup.sh"  # where an agent that prepares a repository writes the script
# How an image is made from a script (`recipe`). It is part of every fingerprint, so a change to
# the recipe builds every repository's image again.
RECIPE = "1"
LARGEST = 256 * 1024  # bytes of a setup script
MOST_PATH = 300  # characters of its path
MOST_OFFERED = 20  # scripts a scan offers
TAIL_LINES, TAIL_CHARS = 40, 4000  # how much of a build's output is kept
KEPT_BUILDS = 20  # builds remembered for each repository
REPOSITORY, TRIAL = "repository", "trial"  # the kinds of image, as their label says
WORKBENCH, EARLIER = "workbench", "earlier"  # what else a session can run on
# Where a scan looks, besides `.factory/`: folders at the top of the repository, and the names a
# script that sets a machine up usually has there, with `.sh` or with no ending.
PLACES = ("", "script", "scripts", "bin", "tools", "dev", "ci", ".devcontainer")
NAMES = ("setup", "bootstrap", "provision", "install-tools", "setup-tools")

NO_CONTAINERS = (
    "No image is built here: sessions run as processes on the Engine's own machine, not in containers, and have "
    "the tools that machine has. The choice is saved for when they do."
)
NO_DOCKER = "No image is built while the Engine cannot use Docker. {why}"
NOT_ON_MAIN = "The setup script {path} is not on the main branch ({branch}) of {repo}."
TOO_LARGE = "The setup script {path} is larger than 256 KB. A setup script installs tools and holds no data."
NO_WORKBENCH = "The workbench image {image} is not on this server."
NOT_OURS = "An image called {image} is on this server, and this factory did not make it."
TOOK_TOO_LONG = (
    "The build was stopped after {minutes} minutes. If the script needs longer, raise the limit in Settings, under "
    "Limits, then press Rebuild."
)
BUILD_FAILED = "A command in the script did not succeed."
FAILED = "Its build failed. {reason} The last lines of its output are with the repository, under Settings, Projects."
NOT_RUN = "The build could not be run ({why})."
ON_EARLIER = (
    "This session runs on the image of {repo} that was built on {when}, from an earlier version of its setup "
    "script or of the workbench. The image for the current version is not there. {why}"
)
ON_WORKBENCH = (
    "This session runs on the workbench, without the tools the setup script of {repo} installs. That "
    "repository's image is not there. {why}"
)
ADOPTED = (
    "{path} is now the setup script of {repo}: you approved it with this change. Its image is built now, and "
    "later sessions of this repository start from it."
)
PATH_RULE = (
    "A setup script is named by its path in the repository, such as .factory/setup.sh: at most 300 characters, "
    "with no `..`, no backslash, and no slash at its start or end."
)


class Missing(RuntimeError):
    """The image a repository should have cannot be worked out or built. The message says why."""


@dataclass(frozen=True)
class Wanted:
    """The image a repository should have now, worked out from its script on the main branch."""

    repo_id: int
    path: str
    script: bytes
    fingerprint: str
    image: str  # its name and tag
    workbench: str  # the id of the workbench image it is built on
    base: str  # that image, as the build names it
    user: str  # the user and the folder the workbench ends with, which the image ends with too
    workdir: str


@dataclass(frozen=True)
class Chosen:
    """What a session runs on: an image by its tag, or None for the workbench; which of the three
    it is; and, when it is not the repository's current image, a sentence for the ticket."""

    image: str | None
    kind: str  # workbench, repository or earlier; empty where sessions are processes
    note: str = ""


class Images:
    """What the Engine keeps about images while it runs."""

    def __init__(self, engine: Engine) -> None:
        # What asks Docker. It is the Engine's own way to containers; the tests put a stand-in here.
        self.way = engine.agents.containers
        self.lock = asyncio.Lock()  # one build at a time
        self.tasks: dict[str, asyncio.Task] = {}  # the builds waiting or running, by the image each makes
        self.started = False  # whether the look at every repository's image, made once at start, was made


def off(engine: Engine) -> str:
    """Why no image is built here, in one sentence; empty when images are built."""
    way = engine.images.way
    if way is None:
        return NO_CONTAINERS
    if way.problem is not None:
        return NO_DOCKER.format(why=way.problem)
    return ""


# --- the script ---------------------------------------------------------------------------------


def checked_path(value: object) -> str:
    """A setup script's path as it is kept: from the top of the repository, with no way out of it."""
    text = value.strip() if isinstance(value, str) else ""
    parts = text.split("/")
    plain = all(mark.isprintable() and mark != "\\" for mark in text)
    inside = not text.startswith("-") and not any(part in ("", ".", "..") for part in parts)
    if not text or len(text) > MOST_PATH or not plain or not inside:
        raise Refused("bad_path", f"{PATH_RULE} Got {str(value)[:200]!r}.")
    return text


def fingerprint(script: bytes, workbench: str, rebuilds: int) -> str:
    """What names one image of a repository: its setup script's content, the workbench image it
    is built on, and the repository's rebuild count. Any of them changing makes another image."""
    whole = hashlib.sha256()
    for part in (RECIPE, hashlib.sha256(script).hexdigest(), workbench, str(int(rebuilds))):
        whole.update(part.encode() + b"\0")
    return whole.hexdigest()[:16]


def name_of(prefix: str, repo_id: int) -> str:
    """The name of a repository's images, without a tag: the factory's own name, then the repository."""
    plain = re.sub(r"[^a-z0-9]+", "-", prefix.lower()).strip("-") or "factory"
    return f"{plain}-repository-{int(repo_id)}"


def recipe(base: str, user: str, workdir: str) -> str:
    """The Dockerfile of a repository's image: the workbench, the script run once as root in a
    folder that holds nothing else, and then the user and the folder the workbench ends with."""
    lines = [
        f"FROM {base}",
        "USER root",
        "WORKDIR /tmp/factory-setup",
        "COPY setup.sh ./setup.sh",
        "RUN chmod 0755 ./setup.sh && DEBIAN_FRONTEND=noninteractive ./setup.sh && cd / && rm -rf /tmp/factory-setup",
        f"WORKDIR {workdir or '/'}",
    ]
    return "\n".join(lines + ([f"USER {user}"] if user else [])) + "\n"


async def _bytes(folder: Path, *args: str) -> tuple[int, bytes]:
    proc = await asyncio.create_subprocess_exec(
        "git",
        *args,
        cwd=folder,
        env=engine_env(),
        stdin=asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,
    )
    out, _ = await proc.communicate()
    return proc.returncode or 0, out


async def read(gate_path: Path, ref: str, path: str) -> bytes | None:
    """The file at `path` as `ref` has it, read from the Engine's own copy of the repository. None
    when it is not there or is not a plain file: a link is never followed."""
    if not (gate_path / "HEAD").exists():
        return None
    found = await run(["git", "ls-tree", "-z", ref, "--", path], cwd=gate_path, env=engine_env(), check=False)
    entry = found.out.split("\0")[0] if found.code == 0 else ""
    facts, _, named = entry.partition("\t")
    mode, kind, blob = (facts.split() + ["", "", ""])[:3]
    if named != path or kind != "blob" or not mode.startswith("100"):
        return None
    size = await run(["git", "cat-file", "-s", blob], cwd=gate_path, env=engine_env(), check=False)
    if size.code != 0:
        return None
    if int(size.out.strip() or 0) > LARGEST:
        raise Missing(TOO_LARGE.format(path=path))
    code, data = await _bytes(gate_path, "cat-file", "blob", blob)
    return data if code == 0 else None


def offered(names: list[str]) -> list[str]:
    """The files of a repository that a scan offers as its setup script, by path alone:
    `.factory/setup.sh` first, then any other shell script under `.factory/`, then a file with a
    usual name for one (`NAMES`) at the top or in a usual folder (`PLACES`)."""
    found = []
    for name in names:
        folder, _, last = name.rpartition("/")
        stem = last.removesuffix(".sh")
        in_factory = folder == ".factory" and last.endswith(".sh")
        usual = folder in PLACES and stem in NAMES and (last == stem or last.endswith(".sh"))
        if in_factory or usual:
            found.append(name)
    return sorted(found, key=lambda name: (name != DEFAULT_PATH, not name.startswith(".factory/"), name))


def _repo(conn: sqlite3.Connection, repo_id: int) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM repos WHERE id = ?", (repo_id,)).fetchone()


async def _fetched(engine: Engine, repo_id: int) -> tuple[Path, str]:
    """The Engine's own copy of a repository with its main branch brought up to date, and why that
    could not be done just now (empty when it was)."""
    repo, host = engine.repo_and_host(repo_id)
    gate_path = await gate.ensure(engine.gate_dir, repo.id)
    try:
        await gate.fetch_main(gate_path, await host.git_access(repo), repo.main_branch)
    except Exception as problem:  # noqa: BLE001 - what the copy already holds can still be read
        return gate_path, str(problem) or type(problem).__name__
    return gate_path, ""


async def _has_main(gate_path: Path, branch: str) -> bool:
    return await gate.head(gate_path, branch) is not None if (gate_path / "HEAD").exists() else False


async def scan(engine: Engine, repo_id: int) -> dict:
    """What a repository's main branch offers as a setup script. The main branch is fetched
    first; when that fails, the answer is from the copy the Engine already has, and says so."""
    with engine.store.read() as conn:
        repo = work.project_repo(conn, repo_id)
        chosen = _repo(conn, repo_id)["setup_script"]
        branch = _repo(conn, repo_id)["main_branch"]
    gate_path, problem = await _fetched(engine, repo_id)
    ref = f"refs/heads/{branch}"
    if not await _has_main(gate_path, branch):
        why = f"The main branch of {repo['host_ref']} could not be read, so nothing can be offered. {problem}".strip()
        return {"repo_id": repo_id, "main_branch": branch, "chosen": chosen, "chosen_there": None, "offered": [],
                "problem": why}  # fmt: skip
    listed = await run(["git", "ls-tree", "-r", "--name-only", "-z", ref], cwd=gate_path, env=engine_env())
    paths = []
    for path in offered([name for name in listed.out.split("\0") if name]):
        if not path.endswith(".sh"):  # a file with no ending is offered only when it says it is a shell script
            try:
                first = (await read(gate_path, ref, path) or b"").split(b"\n", 1)[0]
            except Missing:
                continue
            if not (first.startswith(b"#!") and first.rstrip().endswith((b"sh", b"bash"))):
                continue
        paths.append(path)
    try:
        there = None if not chosen else await read(gate_path, ref, chosen) is not None
    except Missing:
        there = True
    if problem:
        problem = f"The main branch could not be fetched just now, so this is as it was last read. {problem}"
    return {
        "repo_id": repo_id,
        "main_branch": branch,
        "chosen": chosen,
        "chosen_there": there,  # whether the chosen script is on the main branch; None when none is chosen
        "offered": [{"path": path, "first": path == DEFAULT_PATH} for path in paths[:MOST_OFFERED]],
        "problem": problem,
    }


async def choose(engine: Engine, repo_id: int, path: object, by: str) -> None:
    """The owner chooses a repository's setup script, or, with no path, says it has none. A path
    must be a file on the main branch. The image is then built beside the loop."""
    with engine.store.read() as conn:
        repo = work.project_repo(conn, repo_id)
        branch = _repo(conn, repo_id)["main_branch"]
    if path is None or (isinstance(path, str) and not path.strip()):
        with engine.store.write() as conn:
            conn.execute(
                "UPDATE repos SET setup_script = NULL, setup_script_by = '', image = NULL, image_fingerprint = NULL, "
                "image_built_at = NULL, image_told = NULL WHERE id = ?",
                (repo_id,),
            )
        return
    path = checked_path(path)
    gate_path, problem = await _fetched(engine, repo_id)
    if not await _has_main(gate_path, branch):
        message = f"The main branch of {repo['host_ref']} could not be read, so the script could not be looked for."
        raise Refused("host_unreachable", f"{message} {problem} Try again in a minute.".replace("  ", " "), 503)
    try:
        script = await read(gate_path, f"refs/heads/{branch}", path)
    except Missing as too_large:
        raise Refused("bad_script", str(too_large)) from None
    if script is None:
        message = (
            f"There is no file {path} on the main branch ({branch}) of {repo['host_ref']}. Choose a file that is "
            "there, or have an agent write one with Prepare this repository."
        )
        raise Refused("no_such_file", message, 409)
    with engine.store.write() as conn:
        conn.execute(
            "UPDATE repos SET setup_script = ?, setup_script_by = ?, image_told = NULL WHERE id = ?",
            (path, by, repo_id),
        )
    await begin(engine, repo_id, "chosen")


async def rebuild(engine: Engine, repo_id: int) -> None:
    """The owner asks for a repository's image to be built again from nothing: its rebuild count
    goes up, which makes a new fingerprint, and the build uses none of Docker's cache."""
    with engine.store.read() as conn:
        repo = work.project_repo(conn, repo_id)
        chosen = _repo(conn, repo_id)["setup_script"]
    if not chosen:
        message = f"{repo['host_ref']} has no setup script, so it has no image to rebuild. Choose a script first."
        raise Refused("no_setup_script", message, 409)
    why = off(engine)
    if why:
        raise Refused("no_image_built", why, 409)
    with engine.store.write() as conn:
        conn.execute("UPDATE repos SET image_rebuilds = image_rebuilds + 1, image_told = NULL WHERE id = ?", (repo_id,))
    await begin(engine, repo_id, "rebuild", no_cache=True)


def beside(engine: Engine, work_: object) -> asyncio.Task:
    """Run something beside the loop: it is the Engine's to cancel when it stops."""

    async def safely() -> None:
        try:
            await work_
        except Exception:  # noqa: BLE001 - a build that cannot be made must not stop anything else
            traceback.print_exc()

    task = asyncio.create_task(safely())
    engine.beside.add(task)
    task.add_done_callback(engine.beside.discard)
    return task


# --- asking Docker --------------------------------------------------------------------------------


async def inspect(way, image: str) -> dict | None:
    """What Docker says of an image that is on this server; None when it is not."""
    asked = await way.call("image", "inspect", "--format", "{{json .}}", image, check=False)
    if asked.code != 0:
        return None
    try:
        facts = json.loads(asked.out.strip().splitlines()[-1])
    except (ValueError, IndexError):
        return None
    return facts if isinstance(facts, dict) else None


def labels(facts: dict) -> dict:
    return (facts.get("Config") or {}).get("Labels") or {}


async def ours(way, image: str, kind: str = REPOSITORY) -> dict | None:
    """An image of that name, when it is there and this factory built it as that kind. None when
    it is not there. One that is there and is not this factory's is refused."""
    facts = await inspect(way, image)
    if facts is None:
        return None
    said = labels(facts)
    if said.get(OWNER) != way.docker.prefix or said.get(KIND) != kind:
        raise Missing(NOT_OURS.format(image=image))
    return facts


async def _wanted(engine: Engine, repo: sqlite3.Row) -> Wanted:
    way = engine.images.way
    path, branch = repo["setup_script"], repo["main_branch"]
    script = await read(gate.path(engine.gate_dir, repo["id"]), f"refs/heads/{branch}", path)
    if script is None:
        raise Missing(NOT_ON_MAIN.format(path=path, branch=branch, repo=repo["host_ref"]))
    base = await inspect(way, way.docker.image)
    if base is None or not base.get("Id"):
        raise Missing(NO_WORKBENCH.format(image=way.docker.image))
    config = base.get("Config") or {}
    print_ = fingerprint(script, base["Id"], repo["image_rebuilds"])
    return Wanted(
        repo_id=repo["id"],
        path=path,
        script=script,
        fingerprint=print_,
        image=f"{name_of(way.docker.prefix, repo['id'])}:{print_}",
        workbench=base["Id"],
        base=way.docker.image,
        user=config.get("User") or "",
        workdir=config.get("WorkingDir") or "",
    )


async def wanted(engine: Engine, repo_id: int) -> Wanted | None:
    """The image a repository should have now. None: it has no script, or no image is built here.
    `Missing` is raised when it has a script and the image cannot be worked out."""
    with engine.store.read() as conn:
        repo = _repo(conn, repo_id)
    if repo is None or not repo["setup_script"] or off(engine):
        return None
    return await _wanted(engine, repo)


def _tail(said: str) -> str:
    """The last lines of what a build said, as plain text: Docker colours some of them."""
    said = re.sub(r"\x1b\[[0-9;]*[A-Za-z]", "", said)
    lines = [line.rstrip() for line in said.replace("\r", "\n").splitlines() if line.strip()]
    return "\n".join(lines[-TAIL_LINES:])[-TAIL_CHARS:]


async def _docker_build(
    way, want: Wanted, image: str, kind: str, no_cache: bool, minutes: int
) -> tuple[bool, str, str]:
    """Build one image from one script. Returns whether it built, why not, and the last lines it said.

    The build is given a folder that holds the script and the recipe, and nothing else."""
    folder = Path(tempfile.mkdtemp(prefix="factory-image-"))
    try:
        (folder / "setup.sh").write_bytes(want.script)
        (folder / "Dockerfile").write_text(recipe(want.base, want.user, want.workdir))
        args = ["--file", str(folder / "Dockerfile"), "--tag", image]
        said = {OWNER: way.docker.prefix, KIND: kind, ID: want.repo_id, FINGERPRINT: want.fingerprint,
                BUILT_ON: want.workbench}  # fmt: skip
        for label, value in said.items():
            args += ["--label", f"{label}={value}"]
        args += ["--no-cache"] if no_cache else []
        code, output = await way.build([*args, str(folder)], minutes * 60)
    finally:
        shutil.rmtree(folder, ignore_errors=True)
    if code is None:
        return False, TOOK_TOO_LONG.format(minutes=minutes), _tail(output)
    if code != 0:
        return False, BUILD_FAILED, _tail(output)
    return True, "", _tail(output)


def _minutes(engine: Engine) -> int:
    with engine.store.read() as conn:
        return settings.read(conn)["image_build_minutes"]


# --- a repository's image -------------------------------------------------------------------------


def _row(conn: sqlite3.Connection, want: Wanted, kind: str, why: str, image: str, no_cache: bool, **more) -> int:
    cur = conn.execute(
        "INSERT INTO image_builds (repo_id, kind, why, ticket_id, change_id, head_commit, path, fingerprint, image, "
        "state, no_cache, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'waiting', ?, ?)",
        (want.repo_id, kind, why, more.get("ticket_id"), more.get("change_id"), more.get("head_commit"), want.path,
         want.fingerprint, image, int(no_cache), now()),
    )  # fmt: skip
    return int(cur.lastrowid)


def _ended(conn: sqlite3.Connection, build_id: int, ok: bool, reason: str, output: str) -> None:
    conn.execute(
        "UPDATE image_builds SET state = ?, reason = ?, output = ?, ended_at = ? WHERE id = ?",
        ("built" if ok else "failed", reason, output, now(), build_id),
    )


async def _build(engine: Engine, want: Wanted, build_id: int, no_cache: bool) -> str:
    """Build a repository's image, when its turn comes. Returns why it did not build; empty when it did."""
    store, way = engine.store, engine.images.way
    ok, reason, output = False, "", ""
    try:
        async with engine.images.lock:
            with store.write() as conn:
                conn.execute(
                    "UPDATE image_builds SET state = 'building', started_at = ? WHERE id = ?", (now(), build_id)
                )
            ok, reason, output = await _docker_build(way, want, want.image, REPOSITORY, no_cache, _minutes(engine))
    except asyncio.CancelledError:  # the Engine is stopping: forgotten, and asked for again when next needed
        _forget(engine, build_id)
        raise
    except Exception as problem:  # noqa: BLE001 - whatever went wrong is the build's stated reason
        ok, reason = False, NOT_RUN.format(why=f"{type(problem).__name__}: {problem}")
    with store.write() as conn:
        _ended(conn, build_id, ok, reason, output)
        repo = _repo(conn, want.repo_id)
        if ok:
            conn.execute(
                "UPDATE repos SET image = ?, image_fingerprint = ?, image_built_at = ?, image_told = NULL WHERE id = ?",
                (want.image, want.fingerprint, now(), want.repo_id),
            )
        elif repo["image_told"] != want.fingerprint:  # the owner is told once
            conn.execute("UPDATE repos SET image_told = ? WHERE id = ?", (want.fingerprint, want.repo_id))
            title = f"{repo['host_ref']}: {notify.KINDS['image'].lower()}"
            body = f"The build of {want.path} failed. {reason}"
            notify.add(
                conn, "image", None, title, body, link=f"/setup/projects/{repo['project_id']}", repo_id=want.repo_id
            )
        conn.execute(
            "DELETE FROM image_builds WHERE repo_id = ? AND kind = 'main' AND id NOT IN (SELECT id FROM "
            "image_builds WHERE repo_id = ? AND kind = 'main' ORDER BY id DESC LIMIT ?)",
            (want.repo_id, want.repo_id, KEPT_BUILDS),
        )
    return "" if ok else FAILED.format(reason=reason)


def _forget(engine: Engine, build_id: int) -> None:
    with engine.store.write() as conn:
        conn.execute("DELETE FROM image_builds WHERE id = ?", (build_id,))


def _begun(engine: Engine, want: Wanted, why: str, no_cache: bool) -> asyncio.Task:
    """The build of a repository's image, begun beside the loop unless it is going already. Its
    row is in the store when this returns, so the repository's line says at once that it is built."""
    images = engine.images
    task = images.tasks.get(want.image)
    if task is None:
        with engine.store.write() as conn:
            build_id = _row(conn, want, "main", why, want.image, no_cache)
        task = asyncio.create_task(_build(engine, want, build_id, no_cache))
        images.tasks[want.image] = task
        engine.beside.add(task)
        task.add_done_callback(engine.beside.discard)
        task.add_done_callback(lambda _: images.tasks.pop(want.image, None))
    return task


async def _built(engine: Engine, want: Wanted, why: str, no_cache: bool) -> str:
    """Have a repository's image built, and wait for it. Two that ask for the same image wait
    for one build. Whoever waits may be cancelled; the build goes on."""
    return await asyncio.shield(_begun(engine, want, why, no_cache))


def _failed_before(conn: sqlite3.Connection, repo_id: int, print_: str) -> str | None:
    """Why the newest build of this very image failed; None when it did not, or was never tried."""
    last = conn.execute(
        "SELECT state, reason FROM image_builds WHERE repo_id = ? AND kind = 'main' AND fingerprint = ? "
        "ORDER BY id DESC LIMIT 1",
        (repo_id, print_),
    ).fetchone()
    return FAILED.format(reason=last["reason"]) if last and last["state"] == "failed" else None


def _there(engine: Engine, repo: sqlite3.Row, want: Wanted) -> None:
    """The image a repository should have is on the server: it is the repository's last that built."""
    if repo["image"] != want.image:  # built by an Engine that stopped before it could say so
        with engine.store.write() as conn:
            conn.execute(
                "UPDATE repos SET image = ?, image_fingerprint = ?, image_built_at = ? WHERE id = ?",
                (want.image, want.fingerprint, now(), repo["id"]),
            )


async def begin(engine: Engine, repo_id: int, why: str, no_cache: bool = False) -> None:
    """Begin building a repository's image beside the loop, when it is not there and its build has
    not failed before. Nothing is waited for. When the image cannot even be worked out, that is
    kept as a build that failed, so that the repository's line says why."""
    with engine.store.read() as conn:
        repo = _repo(conn, repo_id)
    if repo is None or not repo["setup_script"] or off(engine):
        return
    try:
        want = await _wanted(engine, repo)
        if await ours(engine.images.way, want.image) is not None:
            _there(engine, repo, want)
            return
    except Missing as missing:
        with engine.store.write() as conn:
            conn.execute(
                "INSERT INTO image_builds (repo_id, kind, why, path, state, reason, created_at, ended_at) "
                "VALUES (?, 'main', ?, ?, 'failed', ?, ?, ?)",
                (repo_id, why, repo["setup_script"], str(missing), now(), now()),
            )
        return
    with engine.store.read() as conn:
        failed = _failed_before(conn, repo_id, want.fingerprint)
    if failed is None:
        _begun(engine, want, why, no_cache)


async def ready(engine: Engine, repo_id: int, why: str, no_cache: bool = False, on_wait=None) -> Chosen:
    """What a session of this repository runs on now. The repository's image is built first when
    it is not there and its build has not already failed. `on_wait` is told when a wait for a
    build begins (True) and ends (False). `why` says what asked: session, merge, start, chosen or
    rebuild."""
    with engine.store.read() as conn:
        repo = _repo(conn, repo_id)
    if repo is None or not repo["setup_script"]:
        return Chosen(None, "" if off(engine) else WORKBENCH)
    if off(engine):
        return Chosen(None, "")
    way = engine.images.way
    try:
        want = await _wanted(engine, repo)
        if await ours(way, want.image) is not None:
            _there(engine, repo, want)
            return Chosen(want.image, REPOSITORY)
        with engine.store.read() as conn:
            why_not = _failed_before(conn, repo_id, want.fingerprint)
        if why_not is None:
            if on_wait:
                on_wait(True)
            try:
                why_not = await _built(engine, want, why, no_cache)
            finally:
                if on_wait:
                    on_wait(False)
            if not why_not:
                return Chosen(want.image, REPOSITORY)
    except Missing as missing:
        why_not = str(missing)
    with engine.store.read() as conn:
        repo = _repo(conn, repo_id)
    try:
        last = await ours(way, repo["image"]) if repo["image"] else None
    except Missing:
        last = None
    if last is not None:
        when = (repo["image_built_at"] or "an earlier day")[:10]
        note = ON_EARLIER.format(repo=repo["host_ref"], when=when, why=why_not)
        return Chosen(repo["image"], EARLIER, note)
    return Chosen(None, WORKBENCH, ON_WORKBENCH.format(repo=repo["host_ref"], why=why_not))


async def for_session(engine: Engine, session: sqlite3.Row) -> Chosen:
    """The image this session's container is started from at this turn, waited for when it has to
    be built first. While it waits the session holds no slot, and its ticket can show the wait.
    What it runs on is kept with the session, and said on the ticket when it is not the
    repository's current image."""
    store = engine.store
    waited = False

    def waiting(on: bool) -> None:
        nonlocal waited
        if on == waited:
            return
        waited = on
        with store.write() as conn:
            conn.execute(
                "UPDATE sessions SET build_wait_since = ? WHERE id = ?", (now() if on else None, session["id"])
            )
        if on:
            engine.poke()  # a slot is free meanwhile

    try:
        chosen = await ready(engine, session["repo_id"], "session", on_wait=waiting)
    except Exception as problem:  # noqa: BLE001 - trouble with an image never stops a session: it runs on the workbench
        traceback.print_exc()
        with store.read() as conn:
            repo = _repo(conn, session["repo_id"])
        why = f"What it should be could not be worked out ({type(problem).__name__}: {problem})."
        chosen = Chosen(None, WORKBENCH, ON_WORKBENCH.format(repo=repo["host_ref"], why=why))
    finally:
        waiting(False)
    with store.write() as conn:
        conn.execute(
            "UPDATE sessions SET image = ?, image_kind = ?, image_note = ? WHERE id = ?",
            (chosen.image, chosen.kind or None, chosen.note, session["id"]),
        )
        if chosen.note and chosen.note != session["image_note"]:
            work.comment(conn, session["ticket_id"], "factory", "Factory", chosen.note)
    return chosen


async def due(engine: Engine) -> None:
    """Once, when the Engine has started and can use Docker: have the image of every repository
    that has a script, built where it is not there. That is what follows an update of the factory
    that brought a new workbench image: every repository's image is built once more, here, beside
    the loop, and not while a session waits."""
    images = engine.images
    if images.started or off(engine):
        return
    images.started = True
    with engine.store.read() as conn:
        repos = [
            row["id"]
            for row in conn.execute(
                "SELECT r.id FROM repos r JOIN active_projects p ON p.id = r.project_id "
                "WHERE r.setup_script IS NOT NULL ORDER BY r.id"
            )
        ]
    for repo_id in repos:
        try:
            if not (gate.path(engine.gate_dir, repo_id) / "HEAD").exists():
                await _fetched(engine, repo_id)  # no session of it ran yet: there is no copy to read
            await ready(engine, repo_id, "start")
        except Exception:  # noqa: BLE001 - one repository's trouble must not stop the others
            traceback.print_exc()


def restarted(conn: sqlite3.Connection) -> None:
    """The Engine starts: a build that was waiting or running is gone, and is asked for again when
    it is next needed. No session is waiting for one any more."""
    conn.execute("DELETE FROM image_builds WHERE state IN ('waiting', 'building')")
    conn.execute("UPDATE sessions SET build_wait_since = NULL WHERE build_wait_since IS NOT NULL")


# --- after a merge --------------------------------------------------------------------------------


async def merged(engine: Engine, ticket_id: int, repo_id: int, by: str) -> None:
    """A change of this repository merged. Where the repository has a script, its image is built
    beside the loop if the merge changed it. Where it has none and the ticket was made to prepare
    the repository, the script that change added becomes the repository's: the owner approved it
    by approving the change, so a merge the factory made by itself never does this."""
    with engine.store.read() as conn:
        repo = _repo(conn, repo_id)
        ticket = conn.execute("SELECT prepare FROM tickets WHERE id = ?", (ticket_id,)).fetchone()
    adopt = not repo["setup_script"] and bool(ticket and ticket["prepare"]) and by != work.FACTORY
    if repo["setup_script"] or adopt:
        beside(engine, _after_merge(engine, ticket_id, repo_id, by, adopt))


async def _after_merge(engine: Engine, ticket_id: int, repo_id: int, by: str, adopt: bool) -> None:
    gate_path, _ = await _fetched(engine, repo_id)
    if adopt:
        with engine.store.read() as conn:
            repo = _repo(conn, repo_id)
            key = conn.execute("SELECT key FROM tickets WHERE id = ?", (ticket_id,)).fetchone()["key"]
        try:
            there = await read(gate_path, f"refs/heads/{repo['main_branch']}", DEFAULT_PATH) is not None
        except Missing:
            there = False
        if not there:
            return
        with engine.store.write() as conn:
            took = conn.execute(
                "UPDATE repos SET setup_script = ?, setup_script_by = ? WHERE id = ? AND setup_script IS NULL",
                (DEFAULT_PATH, f"{by}, by approving {key}", repo_id),
            ).rowcount
            if took:
                words = ADOPTED.format(path=DEFAULT_PATH, repo=repo["host_ref"])
                work.comment(conn, ticket_id, "factory", "Factory", words)
    await ready(engine, repo_id, "merge")


# --- a trial build --------------------------------------------------------------------------------

TRIAL_WORDS = {
    "waiting": "A trial build of {path}, as this change leaves it, is waiting its turn.",
    "building": "A trial build of {path}, as this change leaves it, is running.",
    "built": "A trial build of {path}, as this change leaves it, built.",
    "failed": "A trial build of {path}, as this change leaves it, failed. {reason}",  # with why, in one more sentence
    "not_tried": "No trial build of {path} was made. {reason}",
}
REMOVES = "This change removes the file, so there is nothing to build."


def trial_view(row: sqlite3.Row) -> dict:
    return {
        "id": row["id"],
        "state": row["state"],
        "path": row["path"],
        "commit": row["head_commit"],
        "words": TRIAL_WORDS[row["state"]].format(path=row["path"], reason=row["reason"]).strip(),
        "reason": row["reason"],
        "output": row["output"],
        "created_at": row["created_at"],
        "started_at": row["started_at"],
        "ended_at": row["ended_at"],
    }


def trial_of(conn: sqlite3.Connection, ticket_id: int) -> dict | None:
    """The newest trial build of a ticket's change, for the ticket's page. `current` says whether
    it is of the commit the change stands at now."""
    row = conn.execute(
        "SELECT b.*, c.head_commit AS stands_at FROM image_builds b JOIN changes c ON c.id = b.change_id "
        "WHERE b.kind = 'trial' AND b.ticket_id = ? ORDER BY b.id DESC LIMIT 1",
        (ticket_id,),
    ).fetchone()
    return trial_view(row) | {"current": row["stands_at"] == row["head_commit"]} if row else None


async def trial(engine: Engine, change: sqlite3.Row, repo) -> dict | None:
    """The trial build of a change that touches its repository's setup script: begun the first
    time it is asked for, once for each commit, and given as it stands. None: the change does not
    touch the script. The script is the repository's own, or `.factory/setup.sh` where it has none
    yet, which is where an agent that prepares a repository writes one."""
    store = engine.store
    with store.read() as conn:
        row = _repo(conn, repo.id)
    path = row["setup_script"] or DEFAULT_PATH
    gate_path = gate.path(engine.gate_dir, repo.id)
    files = await floor.changed_files(gate_path, repo.main_branch, change["branch"])
    status = next((status for status, name in files if name == path), None)
    if status is None:
        return None
    commit, image = change["head_commit"], ""
    if not off(engine):
        image = f"{name_of(engine.images.way.docker.prefix, repo.id)}:trial-{change['id']}-{commit[:12]}"
    with store.write() as conn:
        found = conn.execute(
            "SELECT * FROM image_builds WHERE kind = 'trial' AND change_id = ? AND head_commit = ? ORDER BY id DESC "
            "LIMIT 1",
            (change["id"], commit),
        ).fetchone()
        going = found is not None and found["state"] in ("waiting", "building")
        if found is not None and not (going and found["image"] not in engine.images.tasks):
            return trial_view(found)
        if found is not None:  # it was cut off: tried again
            conn.execute("DELETE FROM image_builds WHERE id = ?", (found["id"],))
        why_not = REMOVES if status == "D" else off(engine)
        cur = conn.execute(
            "INSERT INTO image_builds (repo_id, kind, why, ticket_id, change_id, head_commit, path, image, state, "
            "reason, created_at, ended_at) VALUES (?, 'trial', 'trial', ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (repo.id, change["ticket_id"], change["id"], commit, path, image, "not_tried" if why_not else "waiting",
             why_not, now(), now() if why_not else None),
        )  # fmt: skip
        build_id = int(cur.lastrowid)
        made = conn.execute("SELECT * FROM image_builds WHERE id = ?", (build_id,)).fetchone()
    if not why_not:
        task = asyncio.create_task(_try(engine, build_id, row, commit, path, image))
        engine.images.tasks[image] = task
        engine.beside.add(task)
        task.add_done_callback(engine.beside.discard)
        task.add_done_callback(lambda _: engine.images.tasks.pop(image, None))
    return trial_view(made)


async def _try(engine: Engine, build_id: int, repo: sqlite3.Row, commit: str, path: str, image: str) -> None:
    """Build a change's script once, keep how it went, and remove the image: no session runs from it."""
    from factory import delivery  # noqa: PLC0415 - it uses this module

    store, way = engine.store, engine.images.way
    ok, reason, output = False, "", ""
    try:
        async with engine.images.lock:
            with store.write() as conn:
                conn.execute(
                    "UPDATE image_builds SET state = 'building', started_at = ? WHERE id = ?", (now(), build_id)
                )
            script = await read(gate.path(engine.gate_dir, repo["id"]), commit, path)
            base = await inspect(way, way.docker.image)
            if script is None:
                raise Missing(f"{path} could not be read at the change's commit.")
            if base is None or not base.get("Id"):
                raise Missing(NO_WORKBENCH.format(image=way.docker.image))
            config = base.get("Config") or {}
            print_ = fingerprint(script, base["Id"], repo["image_rebuilds"])
            user, folder = config.get("User") or "", config.get("WorkingDir") or ""
            want = Wanted(repo["id"], path, script, print_, image, base["Id"], way.docker.image, user, folder)
            try:
                ok, reason, output = await _docker_build(way, want, image, TRIAL, False, _minutes(engine))
            finally:
                await way.call("image", "rm", image, check=False)
    except asyncio.CancelledError:  # the Engine is stopping: forgotten, and made again at the next look
        _forget(engine, build_id)
        raise
    except Missing as missing:
        ok, reason = False, str(missing)
    except Exception as problem:  # noqa: BLE001 - whatever went wrong is the trial's stated reason
        ok, reason = False, NOT_RUN.format(why=f"{type(problem).__name__}: {problem}")
    with store.write() as conn:
        _ended(conn, build_id, ok, reason, output)
    delivery.due_now()  # the change that waited for this can go on to the owner
    engine.poke()


# --- "Prepare this repository" --------------------------------------------------------------------

PREPARE = (Path(__file__).parent / "prompts" / "prepare.md").read_text().strip()
PREPARE_TITLE = "Prepare {repo}: a setup script, and how to set it up and check it"
PREPARE_DONE = (
    f"A change is open that adds {DEFAULT_PATH} and says in the repository's agents file how to set it up and how "
    "to run its checks. The trial build of the script, shown on this ticket, built. Or the report says that the "
    "repository needs no tool beyond what a session already has."
)


def _preparing(conn: sqlite3.Connection, repo_id: int) -> sqlite3.Row | None:
    return conn.execute(
        "SELECT id, key, title, state FROM tickets WHERE repo_id = ? AND prepare = 1 AND state NOT IN "
        "('done', 'closed') ORDER BY id DESC LIMIT 1",
        (repo_id,),
    ).fetchone()


def prepare(conn: sqlite3.Connection, repo_id: int, owner: str, start: bool = True) -> int:
    """Make the ticket that has an agent write a repository's setup script: an ordinary ticket of
    that repository, with fixed words (`prompts/prepare.md`). Only ever at the owner's asking, for
    a repository that has no script and no such ticket open."""
    repo = work.project_repo(conn, repo_id)
    if _repo(conn, repo_id)["setup_script"]:
        message = (
            f"{repo['host_ref']} already has a setup script. To change what it installs, write a ticket that "
            "says which tool is missing."
        )
        raise Refused("has_setup_script", message, 409)
    going = _preparing(conn, repo_id)
    if going:
        message = f"{going['key']} is already preparing {repo['host_ref']}. Open that ticket."
        raise Refused("already_preparing", message, 409)
    ticket_id = work.add_ticket(
        conn,
        repo["project_id"],
        PREPARE_TITLE.format(repo=repo["host_ref"])[:200],
        PREPARE,
        PREPARE_DONE,
        owner,
        start,
        repo_id=repo_id,
    )
    conn.execute("UPDATE tickets SET prepare = 1 WHERE id = ?", (ticket_id,))
    return ticket_id


# --- what the Console shows -----------------------------------------------------------------------

WORDS = {
    "none": "This repository has no setup script. Its sessions run on the workbench.",
    "not_built": "No image has been built yet. It is built when the next session of this repository starts.",
    "building": "The image is being built. A session that starts now waits for it.",
    "ready": "Sessions of this repository run on its image.",
    "failed_earlier": (
        "The last build failed, so sessions run on the last image that built, from an earlier version of the "
        "script or of the workbench."
    ),
    "failed": "The last build failed, so sessions run on the workbench, without this repository's tools.",
}


def _build_view(row: sqlite3.Row | None) -> dict | None:
    if row is None:
        return None
    keep = ("id", "why", "state", "path", "fingerprint", "reason", "output", "created_at", "started_at", "ended_at")
    return {name: row[name] for name in keep} | {"no_cache": bool(row["no_cache"])}


def view(engine: Engine, conn: sqlite3.Connection, repo_id: int) -> dict:
    """What a repository carries about its setup script and its image, from what the store holds:
    nothing is asked of git or Docker here."""
    repo = _repo(conn, repo_id)
    last = conn.execute(
        "SELECT * FROM image_builds WHERE repo_id = ? AND kind = 'main' ORDER BY id DESC LIMIT 1", (repo_id,)
    ).fetchone()
    going = _preparing(conn, repo_id)
    script, why = repo["setup_script"], off(engine)
    if not script:
        state, words, uses = "none", WORDS["none"], WORKBENCH
    elif why:
        state, words, uses = "off", why, WORKBENCH
    elif last is None:
        state, words, uses = "not_built", WORDS["not_built"], WORKBENCH
    elif last["state"] in ("waiting", "building"):
        state, words, uses = "building", WORDS["building"], REPOSITORY
    elif last["state"] == "built":
        state, words, uses = "ready", WORDS["ready"], REPOSITORY
    elif repo["image"]:
        state, words, uses = "failed", WORDS["failed_earlier"], EARLIER
    else:
        state, words, uses = "failed", WORDS["failed"], WORKBENCH
    return {
        "script": script,  # the chosen path; None: the repository has none
        "chosen_by": repo["setup_script_by"],
        "state": state,  # none, off, not_built, building, ready or failed
        "words": words,  # that state in one sentence
        "uses": uses,  # what a session that starts now runs on: workbench, repository or earlier
        "building": bool(last and last["state"] in ("waiting", "building")),
        "rebuilds": repo["image_rebuilds"],
        "image": repo["image"] if script else None,  # the last image that built, by its name and tag
        "fingerprint": repo["image_fingerprint"] if script else None,
        "image_built_at": repo["image_built_at"] if script else None,
        "problem": last["reason"] if last and last["state"] == "failed" and script else "",
        "last_build": _build_view(last) if script else None,
        "can_rebuild": bool(script) and not why,
        "can_prepare": not script and going is None,
        "prepare_ticket": dict(going) if going else None,  # the open ticket that is preparing it
    }
