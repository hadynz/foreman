"""The factory's own version: which one runs, whether a newer one is published, and the update button.

A **version** is the factory's code at one commit, named by the short form of that commit. The
Engine's image has it baked in (`factory.config`), with when the commit was made, whether the
image is a published one, and where the published images are kept.

**Looking for a newer version.** Every 15 minutes, and when the owner asks, the Engine asks the registry
what the published Engine image at the tag `main` says about itself: its commit, and the subjects
of the last commits before it, which the pipeline writes into a label. That label is how an install
with no access to the repository learns what changed. The look is anonymous and says nothing about
this install: no build, no address, no header but a general client name. The factory signs in
nowhere for it, so images that are not public cannot be read, and the look says so. The setting
`version_check` turns automatic checks off.

**The update button.** For an install from published images, the Engine pulls the new Engine image,
refers to it from then on by its id, so that the tag moving again cannot change what is started,
and starts the helper container that does the rest (`factory.update`). It answers at once. An
install built from a clone may look, and is updated on the server, with `deploy/update.sh`.

Owners can opt into automatic installs. The scheduler starts one between turns, using the same
helper and safeguards as the button. No agent route can enable or start an update.
"""

from __future__ import annotations

import asyncio
import json
import sys
import time
from dataclasses import dataclass
from datetime import datetime
from typing import TYPE_CHECKING

import httpx

from factory import __version__, notify, settings, update
from factory.auth import Refused
from factory.procs import engine_env
from factory.store import now, seconds

if TYPE_CHECKING:
    from factory.engine import Engine

DEV = "dev"  # a build that was told no commit: a checkout
TAG = "main"  # the tag that moves with every published version
CLIENT = "foreman"  # all the registry is told of who asks
CREATED, CHANGES = "org.opencontainers.image.created", "foreman.changes"  # two more labels of a published image
LISTED = 50  # how many commits the pipeline lists in the label
KEPT = "version_look"  # where the last look is kept, in `meta`
CHECK_EVERY = 15 * 60  # seconds between automatic registry checks, including after a failed check
PASS_EVERY = 60.0  # seconds between asking the store whether a look is due, and Docker what an update left
# How the look leaves: None is the network. The tests put a stand-in here, so that nothing they do
# ever reaches a registry.
TRANSPORT: httpx.AsyncBaseTransport | None = None
ACCEPT = ", ".join(
    [
        "application/vnd.oci.image.index.v1+json",
        "application/vnd.docker.distribution.manifest.list.v2+json",
        "application/vnd.oci.image.manifest.v1+json",
        "application/vnd.docker.distribution.manifest.v2+json",
    ]
)

DEV_BUILD = "This is a development build, which names no version, so there is nothing to compare."
NOT_TOLD = "This Engine was not told where the published images are kept (FACTORY_REGISTRY), so it asks nowhere."
NOT_REACHED = "The registry at {host} could not be reached ({why})."
NOT_UNDERSTOOD = "The registry at {host} answered with something that is not a published image of the factory."
ANSWERED = "The registry at {host} answered {status}."
NO_REVISION = "The published image does not say which version it is: it has no revision label."

BUILT = "This factory was built from a clone, so it is updated on the server: run deploy/update.sh in the clone there."
NO_DOCKER = (
    "The Engine has no Docker socket it can use, so it cannot replace its own container. Update on the server, "
    "with deploy/update.sh."
)
RUNNING = "An update is running."
LEFT = (
    "A container left by an update that did not finish is on the server: {names}. Look at it there, then remove "
    "it, as docs/guides/update-and-back-up.md says, and the factory can be updated again."
)
NOT_LOOKED = "The factory has not looked for a newer version yet."
NEWEST = "This factory runs the newest published version."
NOT_PULLED = "The new version's image could not be pulled ({why}). Nothing was changed."
CUT_SHORT = "The Engine stopped before the update began. Nothing was changed."


@dataclass
class Versions:
    """What this Engine is, and what it remembers about updates between two passes."""

    build: str = DEV
    built_at: str | None = None
    published: bool = False  # from published images; not: built from a clone
    registry: str | None = None  # where the published Engine image is kept
    passed: float | None = None  # when the store and Docker were last asked, on the loop's clock
    left: tuple[str, ...] = ()  # containers an update that did not finish left on the server
    inspected: bool = False  # checked for leftover containers since this Engine started
    starting: bool = False  # pulling the image or starting the helper
    told: str | None = None  # the update whose outcome the Engine's log already holds, by when it ended


class Unreadable(RuntimeError):
    """The registry gave no answer the Engine can use. The message is one sentence for the owner."""


# --- asking the registry --------------------------------------------------------------------------


async def _get(client: httpx.AsyncClient, image: str, url: str, **more) -> httpx.Response:
    response = await client.get(url, **more)
    if response.status_code in (401, 403):
        raise Unreadable(
            f"The registry refused anonymous access to {image} (HTTP {response.status_code}). "
            "Check the Engine package's visibility and the configured image name, then check again."
        )
    if response.status_code == 404:
        raise Unreadable(f"The published image {image} was not found (HTTP 404). Check the package name and tag.")
    if response.status_code >= 400:
        raise Unreadable(ANSWERED.format(host=response.url.host, status=response.status_code))
    return response


def _for_a_server(manifests: list[dict]) -> str:
    """The digest of the image itself in an index: the one for linux/amd64, or else the first that
    is an image at all. What a build attaches beside an image names no platform."""
    real = [m for m in manifests if (m.get("platform") or {}).get("os") not in (None, "unknown")]
    for manifest in real:
        platform = manifest["platform"]
        if platform.get("os") == "linux" and platform.get("architecture") == "amd64":
            return manifest["digest"]
    return (real or manifests)[0]["digest"]


def _changes(label: str) -> list[dict]:
    found = []
    for line in label.splitlines():
        build, _, subject = line.strip().partition(" ")
        if build:
            found.append({"build": build, "subject": subject.strip()})
    return found[:LISTED]


async def published(registry: str, tag: str = TAG) -> dict:
    """What the published Engine image says about itself: `{"revision", "created", "changes"}`.

    Anonymous: a token anybody is given, the tag's manifest (through an index, when the tag is
    one), the image's config, and the labels in it. Nothing about this install is sent."""
    host, _, repository = registry.partition("/")
    if not host or not repository:
        raise Unreadable(NOT_TOLD)
    image = f"{registry}:{tag}"
    base, at = f"https://{host}", f"https://{host}/v2/{repository}"
    try:
        async with httpx.AsyncClient(
            timeout=20, transport=TRANSPORT, follow_redirects=True, headers={"User-Agent": CLIENT}
        ) as client:
            asked = {"scope": f"repository:{repository}:pull", "service": host}
            token = (await _get(client, image, f"{base}/token", params=asked)).json().get("token")
            signed = {"Authorization": f"Bearer {token}"} if token else {}
            wanted = {**signed, "Accept": ACCEPT}
            manifest = (await _get(client, image, f"{at}/manifests/{tag}", headers=wanted)).json()
            if manifest.get("manifests"):  # an index: the image is one step further
                digest = _for_a_server(manifest["manifests"])
                manifest = (await _get(client, image, f"{at}/manifests/{digest}", headers=wanted)).json()
            config = (await _get(client, image, f"{at}/blobs/{manifest['config']['digest']}", headers=signed)).json()
            labels = (config.get("config") or {}).get("Labels") or {}
    except httpx.HTTPError as problem:
        raise Unreadable(NOT_REACHED.format(host=host, why=type(problem).__name__)) from None
    except (ValueError, KeyError, TypeError, AttributeError, IndexError):
        raise Unreadable(NOT_UNDERSTOOD.format(host=host)) from None
    if not isinstance(labels.get(update.REVISION), str) or not labels[update.REVISION]:
        raise Unreadable(NO_REVISION)
    return {
        "revision": labels[update.REVISION],
        "created": labels.get(CREATED) or None,
        "changes": _changes(str(labels.get(CHANGES) or "")),
    }


# --- what is newer --------------------------------------------------------------------------------


def _same(one: str, other: str) -> bool:
    """Whether two forms of a commit, short or whole, name the same one."""
    return bool(one and other) and (one.startswith(other) or other.startswith(one))


def _when(said: str | None) -> datetime | None:
    try:
        return datetime.fromisoformat(said) if said else None
    except ValueError:
        return None


def newer(own: Versions, said: dict | None) -> dict | None:
    """The published version, when it is another one than this Engine's, with what changed since
    this one: the commits listed before its own. None when it is the same, or cannot be compared.

    A build that is not among those listed is more than that many behind, or is a commit that was
    never published: then `behind` is None and `more` is true. One made later than the published
    version is ahead of it, and nothing is newer."""
    revision = (said or {}).get("revision") or ""
    if not revision or own.build == DEV or _same(own.build, revision):
        return None
    changes = list(said.get("changes") or [])
    index = next((i for i, change in enumerate(changes) if _same(own.build, change["build"])), None)
    mine, theirs = _when(own.built_at), _when(said.get("created"))
    if index is None and mine and theirs and mine.tzinfo and theirs.tzinfo and mine >= theirs:
        return None
    first = changes[0]["build"] if changes and _same(changes[0]["build"], revision) else revision[:7]
    return {
        "build": first,
        "built_at": said.get("created"),
        "behind": index,
        "changes": changes if index is None else changes[:index],
        "more": index is None and bool(changes),
    }


def _kept(conn) -> dict | None:
    row = conn.execute("SELECT value FROM meta WHERE key = ?", (KEPT,)).fetchone()
    return json.loads(row["value"]) if row else None


async def look(engine: Engine) -> dict:
    """Ask now, and keep the answer: when, whether it was read, why not, and what was read.
    What an earlier look read is kept when this one reads nothing."""
    own = engine.versions
    with engine.store.read() as conn:
        before = _kept(conn)
    said, message = (before or {}).get("said"), ""
    if own.build == DEV:
        message = DEV_BUILD
    elif not own.registry:
        message = NOT_TOLD
    else:
        try:
            said = await published(own.registry)
        except Unreadable as problem:
            message = str(problem)
    at = now()
    previous = before and (before["at"] if before["ok"] else before.get("successful_at"))
    kept = {"at": at, "ok": not message, "message": message, "said": said, "successful_at": previous if message else at}
    with engine.store.write() as conn:
        conn.execute(
            "INSERT INTO meta (key, value) VALUES (?, ?) ON CONFLICT (key) DO UPDATE SET value = excluded.value",
            (KEPT, json.dumps(kept)),
        )
    engine.poke()  # consider a newly detected update before dispatching more work
    return kept


# --- the view, and the button ---------------------------------------------------------------------


def _docker(engine: Engine) -> update.Call | None:
    """Docker's client as the Engine uses it, when Docker answers and the Engine knows its own container."""
    way = engine.agents.containers
    if way is None or not way.answers or not way.docker.engine:
        return None
    return update.docker(way.program, engine_env(way.client_env()))


def _why_not(engine: Engine, found: dict | None, state: dict, looked: bool) -> tuple[str, str] | None:
    """Why the button cannot be used now, as a refusal's code and one sentence; None when it can."""
    own = engine.versions
    if not own.published:
        return "built_from_clone", BUILT
    if _docker(engine) is None:
        return "no_docker", NO_DOCKER
    if state["running"] or own.starting:
        return "already_running", RUNNING
    if own.left:
        return "left_over", LEFT.format(names=", ".join(own.left))
    if found is None:
        return "nothing_newer", NEWEST if looked else NOT_LOOKED
    return None


def _read(engine: Engine) -> tuple[dict, dict | None, int]:
    with engine.store.read() as conn:
        working = conn.execute("SELECT count(*) FROM sessions WHERE state = 'working'").fetchone()[0]
        return settings.read(conn), _kept(conn), working


def view(engine: Engine) -> dict:
    """Everything the Console shows of the version: `GET /api/version`."""
    own = engine.versions
    config, kept, working = _read(engine)
    state = update.state(engine.data_dir)
    found = newer(own, (kept or {}).get("said"))
    why = _why_not(engine, found, state, bool(kept and kept.get("ok")))
    return {
        "build": own.build,
        "built_at": own.built_at,
        "installed": "published" if own.published else "built",
        "check": {
            "enabled": bool(config["version_check"]),
            "at": kept["at"] if kept else None,
            "ok": kept["ok"] if kept else None,
            "successful_at": kept and (kept["at"] if kept["ok"] else kept.get("successful_at")),
            "message": kept["message"] if kept else "",
        },
        "newer": found,
        "update": {
            "automatic": config["version_auto_update"],
            "supported": not why or why[0] not in ("built_from_clone", "no_docker"),
            "can": why is None,
            "why_not": why[1] if why else "",
            "running": bool(state["running"] or own.starting),
            "working_sessions": working,  # sessions whose turn would be cut off right now
            "last": state["last"],
        },
    }


async def start(engine: Engine) -> None:
    """The button: refuse with a sentence, or mark an update as running and begin it beside the
    loop. The image is pulled and the helper started there, so the owner is answered at once."""
    own = engine.versions
    _, kept, _ = _read(engine)
    found = newer(own, (kept or {}).get("said"))
    why = _why_not(engine, found, update.state(engine.data_dir), bool(kept and kept.get("ok")))
    if why and why[0] == "nothing_newer":  # check the cached result before refusing
        kept = await look(engine)
        found = newer(own, kept.get("said"))
        why = _why_not(engine, found, update.state(engine.data_dir), bool(kept.get("ok")))
        if why and not kept.get("ok"):
            why = (why[0], kept["message"])
    if why:
        raise Refused(why[0], why[1], 409)
    _launch(engine, found["build"])


def hold_for_update(engine: Engine, conn, config: dict) -> bool:
    """Reserve the gap between turns for an update. No await between checking and reserving it."""
    own = engine.versions
    if not own.published:
        return False
    state = update.state(engine.data_dir)
    if own.starting or state["running"]:
        return True
    if not (config["version_auto_update"] and config["version_check"] and own.inspected and own.registry):
        return False
    kept = _kept(conn)
    if not kept or not kept["ok"] or seconds(kept["at"]) >= CHECK_EVERY:
        return False  # a failed check can still contain an older successful result
    found = newer(own, kept["said"])
    if not found or _why_not(engine, found, state, True):
        return False
    last = state["last"]
    if last and not last["ok"] and last["to"] == found["build"]:
        return False  # don't loop on a broken release, especially after a rollback
    if engine.tasks or conn.execute("SELECT 1 FROM sessions WHERE state = 'working' LIMIT 1").fetchone():
        return False
    _launch(engine, found["build"], automatic=True)
    return True


def _launch(engine: Engine, to: str, *, automatic: bool = False) -> None:
    update.begin(engine.data_dir, engine.versions.build, to)
    engine.versions.starting = True
    task = asyncio.create_task(_begin(engine, to, automatic))
    engine.beside.add(task)
    task.add_done_callback(engine.beside.discard)


async def _begin(engine: Engine, to: str, automatic: bool) -> None:
    """Pull the new Engine image and start the helper from it, by its id."""
    own, call = engine.versions, _docker(engine)
    name, target = engine.agents.containers.docker.engine, f"{own.registry}:{TAG}"

    def work() -> None:
        pulled = call("pull", "--quiet", target)
        if pulled.code != 0:
            raise update.Stopped(NOT_PULLED.format(why=update._last(pulled)))
        new = update.image_facts(call, target)
        if _same(own.build, new.revision or new.build):
            raise update.Stopped(NEWEST)
        if automatic and not _same(to, new.revision or new.build):
            raise update.Stopped("The published build changed during the download. Check for updates again.")
        update.launch(call, name, new.id)

    try:
        await asyncio.to_thread(work)
    except update.Stopped as stopped:
        update.end(engine.data_dir, own.build, to, False, str(stopped))
    except BaseException:
        update.end(engine.data_dir, own.build, to, False, CUT_SHORT)
        raise
    finally:
        own.starting = False


async def _left(engine: Engine) -> None:
    """Look for what an update left on the server. A helper that ended and left nothing else is
    over, and is removed. A kept old container with no helper at work beside it is an update that
    did not finish: it is reported, never removed."""
    own, call = engine.versions, _docker(engine)
    if call is None or own.starting:
        return
    name = engine.agents.containers.docker.engine
    own.inspected = False
    found = await asyncio.to_thread(update.leftovers, call, name)
    mine, previous = f"{name}{update.HELPER}", f"{name}{update.PREVIOUS}"
    if found.get(mine) == "running":
        return
    if mine in found and previous not in found:
        await asyncio.to_thread(call, "rm", "--force", mine)
        found.pop(mine)
    left = tuple(sorted(found))
    if left and left != own.left:
        print(f"factory: {LEFT.format(names=', '.join(left))}", flush=True)
    own.left = left
    own.inspected = True


def _notify_update(engine: Engine, last: dict) -> None:
    """The helper leaves its result on disk across restarts. Record it together with the notification."""
    build = engine.versions.build
    if not last["ok"] or last["to"] != build or not last["from"] or last["from"] == build:
        return
    with engine.store.write() as conn:
        saved = conn.execute(
            "INSERT INTO meta (key, value) VALUES ('notified_update', ?) "
            "ON CONFLICT (key) DO UPDATE SET value = excluded.value WHERE meta.value != excluded.value",
            (f"{last['at']}:{build}",),
        )
        if saved.rowcount:
            notify.add(
                conn, "update", None, f"Foreman updated to v{__version__} · {build}",
                "Open About for update details.", link=notify.UPDATE_LINK,
            )


async def due(engine: Engine) -> None:
    """Once a minute: see what an update left behind, say in the log how the last one went, and
    check the registry if 15 minutes have passed and automatic checks are on."""
    own = engine.versions
    if own.passed is not None and time.monotonic() - own.passed < PASS_EVERY:
        return
    own.passed = time.monotonic()
    await _left(engine)
    # How the last update went, from the helper that did it. It is written once this Engine
    # answers, or once the old one is back, so it is read here and not at the start.
    state = update.state(engine.data_dir)
    last = state["last"]
    if last and not state["running"] and last["at"] != own.told:
        _notify_update(engine, last)
        own.told = last["at"]
        print(f"factory: the last update, {last['at']}: {last['message']}", flush=True)
    config, kept, _ = _read(engine)
    if not config["version_check"] or own.build == DEV or not own.registry:
        return
    if kept and seconds(kept["at"]) < CHECK_EVERY:
        return
    await look(engine)


# --- from the server: `deploy/update.sh check` ------------------------------------------------------


def main() -> int:
    """Print the version this image is, and what is published now. Changes nothing."""
    from factory.config import Settings  # noqa: PLC0415 - only this command reads the environment

    told = Settings.from_env()
    own = Versions(told.build, told.built_at, told.published, told.registry)
    print(f"This factory runs {own.build}" + (f", made {own.built_at}." if own.built_at else "."))
    if own.build == DEV or not own.registry:
        print(DEV_BUILD if own.build == DEV else NOT_TOLD)
        return 0
    try:
        said = asyncio.run(published(own.registry))
    except Unreadable as problem:
        print(problem)
        return 1
    found = newer(own, said)
    if found is None:
        print(f"The newest published version is {said['revision'][:7]}: nothing is newer.")
        return 0
    behind = f"more than {len(found['changes'])}" if found["more"] else str(found["behind"] or len(found["changes"]))
    print(f"The newest published version is {found['build']}, {behind} change(s) ahead:")
    for change in found["changes"]:
        print(f"  {change['build']} {change['subject']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
