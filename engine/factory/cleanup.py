"""The cleanup: once a day, and when the owner asks, the factory removes what nothing needs.

Two things pile up on a server that runs a factory: the working copies of sessions that are long
over, and images of the factory's own that are no longer used. One sweep removes both, and says
what it did and how much room each thing takes.

**Working copies.** A session's working copy is removed when all of these hold:

- the session is over (done or failed), and ended more than `cleanup_days` days ago;
- its ticket is done or closed, and no session of that ticket is still alive. A ticket that needs
  the owner, or was taken up again as a follow-up, keeps every working copy it has;
- every commit in the working copy is on the code host (`on_code_host`): each branch of it is
  held by the main branch as the Engine last fetched it, or by a branch at the push gate whose
  newest push was sent on. Work that was committed and never pushed is never removed.

Nothing else needs a working copy once its session is over: a follow-up is a new session with a
copy of its own, a session that ended is never resumed, and evidence is kept in the Engine's own
folder. Files that were never committed go with the copy. The Engine never asks git for the state
of the files in a working copy, because that can run programs the repository names.

**Images.** Only images the factory can prove are its own are ever looked at (`plan_images`):

- an image it built for a repository (`factory.images`): it carries this factory's labels *and*
  has the exact name the factory gives such an image. A label alone proves nothing, because an
  image built on top of one of these inherits its labels. It is removed when it is not the
  repository's current image nor the last one that built, and every trial image is removed;
- the Engine, workbench and browser images of earlier versions: the exact images this Engine was
  started with before, which it writes down each time it starts (`remember`). One is removed
  when it is not among those it runs with now, and it still has no other name than the one the
  factory knew it by.

An image that a container uses is kept, and so is one that is being built. While an update is
running, or left a container behind, no image of an earlier version is removed: the way back
needs them. Each image is removed by its own name, or by its id when it has none, and never with
force, so Docker itself refuses one that is still used. Nothing here ever prunes: no command that
could remove an image the factory did not make is run.

**Docker's build cache** is shared with everything else on the server. Its size is reported, and
it is never cleared.

What a sweep did is kept (`view`), with the sizes: working copies, the factory's images, the
store's copies that updates make, and the build cache.
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import shutil
import sqlite3
import time
import traceback
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import TYPE_CHECKING

from factory import clock, gate, images, settings, update, work
from factory.auth import Refused
from factory.procs import engine_env, run
from factory.store import now, seconds
from factory.workbench import BUILT_ON, FINGERPRINT, ID, KIND, OWNER

if TYPE_CHECKING:
    from factory.engine import Engine

LAST, SIZES, SEEN, DAY = "cleanup", "cleanup_sizes", "images_seen", "cleanup_day"  # where each is kept, in `meta`
SETTLE = 300  # seconds the Engine runs before the daily cleanup may start: sessions cut off by a restart come first
MOST_SEEN = 30  # starts of the Engine that are remembered
MOST_LISTED = 50  # things named in one part of a report; the counts are always whole
ROLES = ("engine", "workbench", "browser")
RUNNING = "A cleanup is already running."
UNITS = {"b": 1, "kb": 10**3, "mb": 10**6, "gb": 10**9, "tb": 10**12}  # as Docker writes a size

IN_USE = "A container uses it."
BEING_BUILT = "It is being built."
CANNOT_TELL = "Its repository's current image could not be worked out, so every image of that repository is kept."
OTHER_NAME = "It has another name now ({name}), which the factory did not give it."
UPDATING = "An update is running, or left a container on the server, and its way back may need this image."
NOT_PUSHED = "It holds a commit that is not on the code host."
NOT_SENT = "A push of its branch has not reached the code host yet."
NO_GATE = "The Engine has no copy of its repository to compare it with."
ELSEWHERE = "Its folder is not where the factory makes working copies."
UNREADABLE = "Its commits could not be read ({why})."


@dataclass
class State:
    """What the Engine keeps about the cleanup while it runs."""

    running: bool = False
    noted: bool = False  # whether the images this Engine runs with were written down, once, at its start


@dataclass(frozen=True)
class Found:
    """One image on the server, as Docker describes it."""

    id: str
    tags: tuple[str, ...] = ()
    labels: dict = field(default_factory=dict)
    size: int = 0


# --- sizes ----------------------------------------------------------------------------------------


def folder_bytes(folder: Path) -> int:
    """The room a folder takes on disk, links not followed. A file that goes meanwhile counts for nothing."""
    total = 0
    for top, _, files in os.walk(folder, onerror=lambda _: None):
        for name in [*files, "."]:
            try:
                total += os.lstat(os.path.join(top, name)).st_blocks * 512
            except OSError:
                pass
    return total


def docker_bytes(said: str) -> int | None:
    """A size as Docker writes it (`1.21GB`, `512MB`, `0B`), in bytes; None when it is not one."""
    found = re.match(r"\s*([0-9]+(?:\.[0-9]+)?)\s*([kmgt]?b)\b", said.strip().lower())
    return int(float(found[1]) * UNITS[found[2]]) if found else None


def in_words(count: int) -> str:
    """A number of bytes as a person reads it."""
    size = float(count)
    for unit in ("bytes", "KB", "MB", "GB"):
        if size < 1000 or unit == "GB":
            return f"{int(size)} {unit}" if unit == "bytes" else f"{size:.1f} {unit}"
        size /= 1000
    return f"{size:.1f} GB"


# --- working copies -------------------------------------------------------------------------------


def copies_due(conn: sqlite3.Connection, days: int) -> list[sqlite3.Row]:
    """The sessions whose working copy may go, as far as the store can tell: over for more than
    `days` days, their ticket done or closed, and no session of that ticket still alive."""
    cutoff = (datetime.now(UTC) - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")
    live = ",".join("?" * len(work.LIVE))
    return conn.execute(
        "SELECT s.id, s.workdir, s.repo_id, s.branch, s.ended_at, t.key, r.main_branch FROM sessions s "
        "JOIN tickets t ON t.id = s.ticket_id JOIN repos r ON r.id = s.repo_id "
        "WHERE s.state IN ('done', 'failed') AND s.ended_at IS NOT NULL AND s.ended_at <= ? "
        "AND s.workdir IS NOT NULL AND s.copy_removed_at IS NULL AND t.state IN ('done', 'closed') "
        f"AND NOT EXISTS (SELECT 1 FROM sessions o WHERE o.ticket_id = s.ticket_id AND o.state IN ({live})) "
        "ORDER BY s.id",
        (cutoff, *work.LIVE),
    ).fetchall()


async def on_code_host(engine: Engine, session: sqlite3.Row) -> str:
    """Why a session's working copy cannot go: a commit in it is not on the code host. Empty when
    every commit is. Only refs are read from the working copy, and no command that looks at its
    files is run there: a repository can name programs for git to run on those."""
    copy = Path(session["workdir"])
    if not (copy / ".git").exists():
        return ""  # no repository was ever made in it: there is no commit to lose
    gate_path = gate.path(engine.gate_dir, session["repo_id"])
    if not (gate_path / "HEAD").exists():
        return NO_GATE
    env = engine_env()
    asked = ["git", "-c", f"safe.directory={copy}", f"--git-dir={copy / '.git'}"]
    heads = await run([*asked, "for-each-ref", "--format=%(objectname)", "refs/heads"], env=env, check=False)
    head = await run([*asked, "rev-parse", "--verify", "--quiet", "HEAD^{commit}"], env=env, check=False)
    if heads.code != 0:
        return UNREADABLE.format(why=(heads.err.strip().splitlines() or ["git said nothing"])[-1][:200])
    commits = {line.strip() for line in [*heads.out.splitlines(), head.out] if line.strip()}
    sent: dict[str, bool] = {}
    for commit in sorted(commits):
        held = await run(
            ["git", "branch", "--contains", commit, "--format=%(refname:short)"], cwd=gate_path, env=env, check=False
        )
        branches = [name.strip() for name in held.out.splitlines() if name.strip()] if held.code == 0 else []
        if not branches:
            return NOT_PUSHED
        for branch in branches:
            if branch not in sent:
                sent[branch] = branch == session["main_branch"] or await _sent(engine, gate_path, session, branch)
        if not any(sent[branch] for branch in branches):
            return NOT_SENT
    return ""


async def _sent(engine: Engine, gate_path: Path, session: sqlite3.Row, branch: str) -> bool:
    """Whether a branch at the push gate, as it stands, was sent on to the code host."""
    commit = await gate.head(gate_path, branch)
    with engine.store.read() as conn:
        write = conn.execute(
            "SELECT state FROM outbox WHERE idem_key = ?", (f"forward:{session['repo_id']}:{branch}:{commit}",)
        ).fetchone()
    return bool(write) and write["state"] == "sent"


async def _copies(engine: Engine, days: int) -> dict:
    with engine.store.read() as conn:
        due_ = copies_due(conn, days)
    removed, kept, freed = [], [], 0
    for session in due_:
        copy, named = Path(session["workdir"]), {"session_id": session["id"], "ticket": session["key"]}
        if copy != engine.work_dir / f"s{session['id']}" or copy.is_symlink():
            kept.append(named | {"why": ELSEWHERE})
            continue
        if not copy.exists():  # gone already: only said so in the store
            with engine.store.write() as conn:
                conn.execute("UPDATE sessions SET copy_removed_at = ? WHERE id = ?", (now(), session["id"]))
            continue
        try:
            why = await on_code_host(engine, session)
        except Exception as problem:  # noqa: BLE001 - what cannot be checked is kept
            why = UNREADABLE.format(why=f"{type(problem).__name__}: {problem}"[:200])
        if why:
            kept.append(named | {"why": why})
            continue
        size = await asyncio.to_thread(folder_bytes, copy)
        try:
            await asyncio.to_thread(shutil.rmtree, copy)
        except OSError as problem:
            kept.append(named | {"why": f"It could not be removed ({problem})."[:300]})
            continue
        with engine.store.write() as conn:
            conn.execute("UPDATE sessions SET copy_removed_at = ? WHERE id = ?", (now(), session["id"]))
        removed.append(named | {"bytes": size})
        freed += size
    return {
        "removed": removed[:MOST_LISTED],
        "removed_count": len(removed),
        "kept": kept[:MOST_LISTED],
        "kept_count": len(kept),
        "freed_bytes": freed,
    }


# --- images ---------------------------------------------------------------------------------------


def own_tags(image: Found, prefix: str) -> tuple[str, int, list[str]]:
    """Whether this factory built an image for a repository, proven twice over: by its labels, and
    by a tag that is exactly the name the factory gives such an image. Returns the kind it was
    built as, the repository, and those tags; no tags when it is not provably the factory's.

    The labels alone prove nothing: an image somebody builds on top of one of these inherits them."""
    said = image.labels
    kind, of = said.get(KIND), str(said.get(ID) or "")
    if said.get(OWNER) != prefix or kind not in (images.REPOSITORY, images.TRIAL) or not of.isdigit():
        return "", 0, []
    name, tags = images.name_of(prefix, int(of)), []
    for tag in image.tags:
        repository, _, version = tag.rpartition(":")
        fits = version == said.get(FINGERPRINT) if kind == images.REPOSITORY else version.startswith("trial-")
        if repository == name and fits:
            tags.append(tag)
    return kind, int(of), tags


def plan_images(
    found: list[Found],
    *,
    prefix: str,
    used: set[str],
    current: dict[int, set[str] | None],
    going: set[str],
    seen: list[dict],
    runs_with: set[str],
    updating: bool,
) -> tuple[list[dict], list[dict]]:
    """Which images the factory removes, and which of its own it keeps although nothing current
    needs them, each with why. An image the factory cannot prove is its own is in neither list.

    - `found`: the images on the server that might be the factory's, as Docker describes them.
    - `prefix`: this factory's own name, which its labels and its images' names carry.
    - `used`: the ids of images a container was made from.
    - `current`: for each repository that has a setup script, the tags to keep (its current image
      and the last one that built), or None when they could not be worked out.
    - `going`: the tags of images that are being built.
    - `seen`: every set of images this Engine was started with (`remember`), oldest first.
    - `runs_with`: the ids of the images it runs with now.
    - `updating`: an update is running, or left a container behind."""
    remove, kept = [], []
    by_id = {image.id: image for image in found}

    # 1. Images built for a repository, and trial images: this factory's labels and its exact name.
    for image in found:
        kind, of, tags = own_tags(image, prefix)
        for tag in tags:  # under a name the factory did not give, it is not provably its own
            one = {"name": tag, "kind": kind, "id": image.id, "ref": tag, "bytes": image.size}
            keeps = current.get(of, set()) if kind == images.REPOSITORY else set()
            if keeps is not None and tag in keeps:
                continue  # needed: nothing to say
            if image.id in used:
                kept.append(one | {"why": IN_USE})
            elif tag in going:
                kept.append(one | {"why": BEING_BUILT})
            elif keeps is None:
                kept.append(one | {"why": CANNOT_TELL})
            else:
                remove.append(one)

    # 2. The Engine, workbench and browser images of earlier versions: the exact ones it was started with.
    known: dict[str, tuple[str, set[str]]] = {}  # by id: its role, and the names the factory knew it by
    for start in seen:
        for role in ROLES:
            image = (start.get("images") or {}).get(role) or {}
            if image.get("id"):
                names = known.setdefault(image["id"], (role, set()))[1]
                if image.get("name") and not image["name"].startswith("sha256:"):
                    names.add(image["name"])
    for image_id, (role, names) in known.items():
        image = by_id.get(image_id)
        if image is None or image_id in runs_with:
            continue
        shown = image.tags[0] if image.tags else image_id[:19]
        one = {"name": shown, "kind": role, "id": image_id, "bytes": image.size}
        other = next((tag for tag in image.tags if tag not in names), None)
        if updating:
            kept.append(one | {"why": UPDATING})
        elif image_id in used:
            kept.append(one | {"why": IN_USE})
        elif other:
            kept.append(one | {"why": OTHER_NAME.format(name=other)})
        elif image.tags:
            remove += [one | {"name": tag, "ref": tag} for tag in image.tags]
        else:
            remove.append(one | {"ref": image_id})
    return remove, kept


def _found(facts: dict) -> Found:
    return Found(
        id=facts.get("Id") or "",
        tags=tuple(facts.get("RepoTags") or ()),
        labels=images.labels(facts),
        size=int(facts.get("Size") or 0),
    )


def _seen(conn: sqlite3.Connection) -> list[dict]:
    row = conn.execute("SELECT value FROM meta WHERE key = ?", (SEEN,)).fetchone()
    return json.loads(row["value"]) if row else []


def _keep(conn: sqlite3.Connection, key: str, value: object) -> None:
    conn.execute(
        "INSERT INTO meta (key, value) VALUES (?, ?) ON CONFLICT (key) DO UPDATE SET value = excluded.value",
        (key, json.dumps(value)),
    )


async def _runs_with(engine: Engine) -> dict[str, dict]:
    """The images this Engine runs with now, each by its id and the name it was started with:
    its own, the workbench's and the browser's. One that cannot be found is left out."""
    way = engine.images.way
    named = {"workbench": way.docker.image, "browser": way.docker.browser}
    if way.docker.engine:
        asked = await way.call(
            "container", "inspect", "--format", "{{.Image}}|{{.Config.Image}}", way.docker.engine, check=False
        )
        image_id, _, name = asked.out.strip().partition("|")
        if asked.code == 0 and image_id:
            named["engine"] = name or image_id
    with_ = {}
    for role, name in named.items():
        facts = await images.inspect(way, name) if name else None
        if facts and facts.get("Id"):
            with_[role] = {"id": facts["Id"], "name": name}
    return with_


async def remember(engine: Engine) -> None:
    """Write down the images this Engine runs with, when they are not the ones written down last.
    This is the only proof the cleanup takes that an image of an earlier version is the factory's."""
    if images.off(engine):
        return
    with_ = await _runs_with(engine)
    if not with_:
        return
    with engine.store.write() as conn:
        seen = _seen(conn)
        if seen and seen[-1].get("images") == with_:
            return
        _keep(conn, SEEN, [*seen, {"at": now(), "build": engine.versions.build, "images": with_}][-MOST_SEEN:])


async def _used(way, image_id: str) -> bool:
    """Whether a container, running or stopped, was made from this image or from one built on it."""
    asked = await way.call("ps", "--all", "--quiet", "--filter", f"ancestor={image_id}", check=False)
    return asked.code != 0 or bool(asked.out.strip())  # what cannot be asked counts as used


async def _candidates(engine: Engine) -> tuple[list[Found], list[dict], dict[str, dict]]:
    """The images on the server that might be the factory's own: those that carry its label, and
    those it was started with. No other image is asked about."""
    way = engine.images.way
    with engine.store.read() as conn:
        seen = _seen(conn)
    with_ = await _runs_with(engine)
    ids = {image["id"] for start in seen for image in (start.get("images") or {}).values() if image.get("id")}
    mine = f"label={OWNER}={way.docker.prefix}"
    listed = await way.call("image", "ls", "--no-trunc", "--quiet", "--filter", mine, check=False)
    ids |= {line.strip() for line in listed.out.splitlines() if line.strip()} if listed.code == 0 else set()
    found = []
    for image_id in sorted(ids):
        facts = await images.inspect(way, image_id)
        if facts and facts.get("Id"):
            found.append(_found(facts))
    return found, seen, with_


async def _current(engine: Engine) -> dict[int, set[str] | None]:
    """For each repository that has a setup script: the tags of its images that are needed."""
    with engine.store.read() as conn:
        repos = conn.execute("SELECT id, image FROM repos WHERE setup_script IS NOT NULL").fetchall()
    keeps: dict[int, set[str] | None] = {}
    for repo in repos:
        try:
            want = await images.wanted(engine, repo["id"])
            keeps[repo["id"]] = {tag for tag in (repo["image"], want.image if want else None) if tag}
        except Exception:  # noqa: BLE001 - what cannot be worked out is kept
            keeps[repo["id"]] = None
    return keeps


def _updating(engine: Engine) -> bool:
    return bool(update.state(engine.data_dir)["running"] or engine.versions.starting or engine.versions.left)


async def _images(engine: Engine) -> dict:
    why = images.off(engine)
    if why:
        return {"removed": [], "removed_count": 0, "kept": [], "kept_count": 0, "freed_bytes": 0, "problem": why}
    way = engine.images.way
    found, seen, with_ = await _candidates(engine)
    used = {image.id for image in found if await _used(way, image.id)}
    remove, kept = plan_images(
        found,
        prefix=way.docker.prefix,
        used=used,
        current=await _current(engine),
        going=set(engine.images.tasks),
        seen=seen,
        runs_with={image["id"] for image in with_.values()},
        updating=_updating(engine),
    )
    removed, freed = [], 0
    for one in remove:
        # By its own name, or its id when it has none, and never with force: Docker refuses an
        # image that a container still uses, or that another image is built on.
        done = await way.call("image", "rm", one["ref"], check=False)
        shown = {name: one[name] for name in ("name", "kind", "bytes")}
        if done.code == 0:
            removed.append(shown)
            freed += one["bytes"]
        else:
            said = (done.text.splitlines() or ["it said nothing"])[-1][:300]
            kept.append(shown | {"why": f"Docker refused to remove it: {said}"})
    kept = [{name: one[name] for name in ("name", "kind", "bytes", "why")} for one in kept]
    return {
        "removed": removed[:MOST_LISTED],
        "removed_count": len(removed),
        "kept": kept[:MOST_LISTED],
        "kept_count": len(kept),
        # As Docker counts each image. Images share layers, so less than this may have come free.
        "freed_bytes": freed,
        "problem": "",
    }


async def measure(engine: Engine) -> dict:
    """How much room each thing takes now, kept for the Console: the working copies, the factory's
    own images, the store's copies that updates make, and Docker's build cache, which is shared
    with everything else on the server and is only ever reported."""
    copies = [folder for folder in engine.work_dir.glob("s[0-9]*") if folder.is_dir() and not folder.is_symlink()]
    kept = sorted((engine.data_dir / update.FOLDER).glob("store-*"))
    sizes: dict = {
        "at": now(),
        "copies": {"count": len(copies), "bytes": await asyncio.to_thread(lambda: sum(map(folder_bytes, copies)))},
        "store_copies": {"count": len(kept), "bytes": await asyncio.to_thread(lambda: sum(map(folder_bytes, kept)))},
        "images": {"count": 0, "bytes": 0, "listed": [], "problem": images.off(engine)},
        "build_cache": {"bytes": None, "words": "", "problem": images.off(engine)},
    }
    if not images.off(engine):
        way = engine.images.way
        found, seen, with_ = await _candidates(engine)
        started_with = {image["id"] for start in seen for image in (start.get("images") or {}).values()}
        roles = {image["id"]: (role, image["name"]) for role, image in with_.items()}
        needed = {tag for keeps in (await _current(engine)).values() for tag in keeps or ()}
        base = {image.id: image.size for image in found}
        listed = []
        for image in found:
            role, known_as = roles.get(image.id, ("", ""))
            kind, _, tags = own_tags(image, way.docker.prefix)
            if not (role or tags or image.id in started_with):
                continue  # not provably the factory's: not counted as its own
            built_on = image.labels.get(BUILT_ON) if tags else None
            listed.append(
                {
                    # By the name the factory knows it by; an image with no name, by the start of its id.
                    "name": known_as or (tags or image.tags or [image.id[:19]])[0],
                    # engine, workbench or browser for what it runs with now; repository or trial for
                    # one it built; earlier for an image of an earlier version.
                    "kind": role or kind or "earlier",
                    "bytes": image.size,  # as Docker counts it
                    # An image built for a repository shares the workbench's layers: what it adds is the rest.
                    "own_bytes": max(image.size - base.get(built_on, 0), 0) if built_on else image.size,
                    "needed": bool(role) or any(tag in needed for tag in tags),
                }
            )
        listed.sort(key=lambda one: -one["own_bytes"])
        total = sum(one["own_bytes"] for one in listed)
        sizes["images"] |= {"count": len(listed), "bytes": total, "listed": listed[:MOST_LISTED]}
        asked = await way.call("system", "df", "--format", "{{json .}}", check=False)
        for line in asked.out.splitlines() if asked.code == 0 else []:
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if isinstance(row, dict) and str(row.get("Type", "")).lower() == "build cache":
                sizes["build_cache"] |= {"bytes": docker_bytes(str(row.get("Size", ""))), "words": row.get("Size", "")}
        if sizes["build_cache"]["bytes"] is None:
            sizes["build_cache"]["problem"] = "Docker did not say how large its build cache is."
    with engine.store.write() as conn:
        _keep(conn, SIZES, sizes)
    return sizes


# --- the sweep ------------------------------------------------------------------------------------


def _words(report: dict) -> str:
    copies, images_ = report["copies"], report["images"]
    if not copies["removed_count"] and not images_["removed_count"]:
        return "Nothing was removed: nothing was old enough, or everything is still needed."
    parts = []
    if copies["removed_count"]:
        n = copies["removed_count"]
        parts.append(f"{n} working cop{'y' if n == 1 else 'ies'} ({in_words(copies['freed_bytes'])})")
    if images_["removed_count"]:
        n = images_["removed_count"]
        parts.append(f"{n} image{'' if n == 1 else 's'} (up to {in_words(images_['freed_bytes'])})")
    return f"Removed {' and '.join(parts)}."


async def sweep(engine: Engine, by: str = "Factory") -> dict | None:
    """Run the cleanup now. One at a time: None when one is already running."""
    state = engine.cleanup
    if state.running:
        return None
    state.running = True
    began = time.monotonic()
    try:
        with engine.store.read() as conn:
            days = settings.read(conn)["cleanup_days"]
        report: dict = {"at": now(), "by": by, "days": days}
        try:
            report["copies"] = await _copies(engine, days)
        except Exception as problem:  # noqa: BLE001 - one part's trouble must not stop the other
            traceback.print_exc()
            report["copies"] = {"removed": [], "removed_count": 0, "kept": [], "kept_count": 0, "freed_bytes": 0,
                                "problem": f"{type(problem).__name__}: {problem}"[:300]}  # fmt: skip
        try:
            report["images"] = await _images(engine)
        except Exception as problem:  # noqa: BLE001
            traceback.print_exc()
            report["images"] = {"removed": [], "removed_count": 0, "kept": [], "kept_count": 0, "freed_bytes": 0,
                                "problem": f"{type(problem).__name__}: {problem}"[:300]}  # fmt: skip
        report["copies"].setdefault("problem", "")
        report["freed_bytes"] = report["copies"]["freed_bytes"] + report["images"]["freed_bytes"]
        report["words"] = _words(report)
        report["seconds"] = int(time.monotonic() - began)
        with engine.store.write() as conn:
            _keep(conn, LAST, report)
        try:
            await measure(engine)
        except Exception:  # noqa: BLE001 - the sweep is done; only its sizes could not be taken
            traceback.print_exc()
        print(f"factory: cleanup, asked by {by}: {report['words']}", flush=True)
        return report
    finally:
        state.running = False
        with engine.store.write() as conn:  # a page that shows the cleanup is told that it ended
            _keep(conn, "cleanup_ended", now())


def start(engine: Engine, by: str) -> None:
    """The owner starts a cleanup: refused while one runs, otherwise begun beside the loop."""
    if engine.cleanup.running:
        raise Refused("already_running", RUNNING, 409)
    images.beside(engine, sweep(engine, by))


async def due(engine: Engine) -> None:
    """Each pass of the loop: write down the images this Engine runs with, once; and run today's
    cleanup, once its hour has come, unless the owner turned the daily one off."""
    state = engine.cleanup
    if not state.noted and not images.off(engine):
        state.noted = True
        await remember(engine)
    with engine.store.read() as conn:
        config = settings.read(conn)
        last = conn.execute("SELECT value FROM meta WHERE key = ?", (DAY,)).fetchone()
    local = clock.now(clock.zone(config["time_zone"]))
    day = local.date().isoformat()
    if not config["cleanup_on"] or local.hour < config["cleanup_hour"] or (last and last["value"] == day):
        return
    if state.running or seconds(engine.started_at) < SETTLE:
        return
    with engine.store.write() as conn:
        conn.execute(
            "INSERT INTO meta (key, value) VALUES (?, ?) ON CONFLICT (key) DO UPDATE SET value = excluded.value",
            (DAY, day),
        )
    await sweep(engine)


def view(engine: Engine) -> dict:
    """What the Console shows of the cleanup: its settings, whether one is running, what the last
    one did, and the sizes as they were last measured. Nothing is measured here."""
    with engine.store.read() as conn:
        config = settings.read(conn)
        kept = {
            row["key"]: json.loads(row["value"])
            for row in conn.execute("SELECT key, value FROM meta WHERE key IN (?, ?)", (LAST, SIZES))
        }
    return {
        "settings": {name: config[name] for name in ("cleanup_on", "cleanup_hour", "cleanup_days")},
        "running": engine.cleanup.running,
        "last": kept.get(LAST),  # None: no cleanup has run yet
        "sizes": kept.get(SIZES),  # None: nothing was measured yet
        "images_off": images.off(engine),  # why no image is looked at here; empty when images are
    }
