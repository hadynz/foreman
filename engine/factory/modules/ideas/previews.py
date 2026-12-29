"""Previews: prototypes an agent publishes for the owner to open from any device.

A prototype is a folder of static files with an `index.html`. The agent sends it with the
`factory` command and holds no credential for anything. The Engine unpacks and checks it, then
saves it in its own git repository of prototypes: one branch, `prototypes`, holding nothing else,
grouped by repository and ticket. Each revision holds a manifest and a separate site folder.
A folder that exists is never written again. Prototypes are served from that repository's files, at
an address that cannot be guessed; the store keeps which address is which folder.

When there is an ideas repository, the branch is also pushed there, by the Engine with its own
credential, as an outgoing write. Saving comes first: a prototype is served whether or not the
push has worked, and the push is tried again. Before pushing, whatever the ideas repository
already has on that branch is fetched and built on, so nothing there is lost. With no ideas
repository, prototypes are kept and served here and nothing is pushed.

Agents write these pages, so they must never act as the Console. Every file is served with a
policy that puts the page in a sandbox with an origin of its own: it can run its scripts, but it
cannot read the Console's sign-in, call the Engine as the owner, send a form, or reach any other
site. This holds whether the page is shown inside the Console or opened in its own tab.
"""

from __future__ import annotations

import base64
import binascii
import io
import json
import mimetypes
import re
import secrets
import shutil
import sqlite3
import tarfile
import tempfile
import traceback
from pathlib import Path
from typing import TYPE_CHECKING

from factory import gate, outbox, work
from factory.auth import Refused
from factory.connectors.base import GitAccess
from factory.modules.ideas import runtime
from factory.procs import Result, engine_env, run
from factory.store import now

from . import SCRIPT_PATH as SCRIPT_PATH

if TYPE_CHECKING:
    from factory.engine import Engine

BRANCH = "prototypes"
LARGEST = 30 * 1024 * 1024
MOST_FILES = 2000
POLICY = (
    "sandbox allow-scripts; default-src 'self' 'unsafe-inline' data: blob:; connect-src 'none'; "
    "form-action 'none'; base-uri 'none'; frame-ancestors 'self'"
)
HEADERS = {
    "Content-Security-Policy": POLICY,
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Cache-Control": "no-cache",
}
# The one script a prototype may include, served at a fixed address beside the prototypes
# (`/previews/factory.js`) with the same headers. It lets a prototype record named settings the
# owner changed while trying it, and passes them to the page that frames it, which is the Console.
# The prototype's own origin is opaque, so the messages are sent to any origin and carry nothing but
# those settings; the Console tells them by the window they came from.
#
#   prototype -> the page that frames it:
#     {source: "factory-prototype", type: "ready",  adjustments: {}}
#     {source: "factory-prototype", type: "staged", adjustments: {<name>: <value>, ...},
#      name: <the one just staged>, value: <its value, or null when it was taken back>}
#     (`name` and `value` are left out of a "staged" that answers an "apply")
#   the page that frames it -> prototype:
#     {source: "factory-console", type: "apply", adjustments: {<name>: <value>, ...}}
#     {source: "factory-console", type: "back"}   the owner pressed Back in the full-screen viewer: the
#                                                  prototype goes back one step in its own history

SCRIPT = r"""/* The factory's script for prototypes. It gives the page stage(name, value) and onApply(fn). */
(function () {
  "use strict";
  var staged = {};
  var handlers = [];
  var NAME = /^[A-Za-z0-9][A-Za-z0-9 ._-]{0,59}$/;
  var MOST = 4096;

  function plain(value) {
    return typeof value === "boolean" || (typeof value === "number" && isFinite(value)) ||
      (typeof value === "string" && value.indexOf("\n") < 0);
  }

  function tell(type, more) {
    if (window.parent === window) return; // opened in a tab of its own: nobody frames it
    var message = { source: "factory-prototype", type: type, adjustments: Object.assign({}, staged) };
    Object.keys(more || {}).forEach(function (key) { message[key] = more[key]; });
    window.parent.postMessage(message, "*");
  }

  function apply(name, value) {
    handlers.forEach(function (fn) {
      try { fn(name, value); } catch (problem) { console.error(problem); }
    });
  }

  function set(name, value) {
    name = String(name).trim();
    if (!NAME.test(name)) {
      throw new Error("stage: a name is 1 to 60 letters, digits, spaces, dots, dashes or underscores. Got " +
        JSON.stringify(name));
    }
    if (value === null || value === undefined) {
      delete staged[name];
      apply(name, null);
      return null;
    }
    if (!plain(value)) throw new Error("stage: a value is text on one line, a number, or true or false.");
    var next = Object.assign({}, staged);
    next[name] = value;
    if (JSON.stringify(next).length > MOST) throw new Error("stage: at most 4 KB of settings can be staged.");
    staged = next;
    apply(name, value);
    return value;
  }

  /* Record that the owner set something. A value of null takes it back. */
  function stage(name, value) {
    tell("staged", { name: String(name).trim(), value: set(name, value) });
  }

  /* Register fn(name, value), called for every value staged: by the page, or sent back by the Console. */
  function onApply(fn) {
    handlers.push(fn);
    Object.keys(staged).forEach(function (name) { fn(name, staged[name]); });
  }

  window.addEventListener("message", function (event) {
    var data = event.data;
    if (event.source !== window.parent || !data || data.source !== "factory-console") return;
    if (data.type === "back") { window.history.back(); return; }
    if (data.type !== "apply" || !data.adjustments || typeof data.adjustments !== "object") return;
    Object.keys(data.adjustments).forEach(function (name) {
      try { set(name, data.adjustments[name]); } catch (problem) { console.error(problem); }
    });
    tell("staged");
  });

  window.factory = { stage: stage, onApply: onApply, staged: function () { return Object.assign({}, staged); } };
  window.stage = stage;
  window.onApply = onApply;
  tell("ready");
})();
"""
WHO = {
    "GIT_AUTHOR_NAME": "Factory",
    "GIT_AUTHOR_EMAIL": "factory@localhost.invalid",
    "GIT_COMMITTER_NAME": "Factory",
    "GIT_COMMITTER_EMAIL": "factory@localhost.invalid",
}


# --- the Engine's repository of prototypes ------------------------------------------------------


async def _git(repo: Path, *args: str, env: dict[str, str] | None = None, check: bool = True) -> Result:
    return await run(["git", *args], cwd=repo, env=env or engine_env(WHO), check=check)


async def ensure(repo: Path) -> Path:
    """The repository of prototypes, made if it is not there: one branch, with no commit yet."""
    if repo.is_symlink() or (repo / ".git").is_symlink():
        raise Refused("bad_preview", "Cannot store a prototype through a link.")
    if not (repo / ".git").exists():
        repo.mkdir(parents=True, exist_ok=True)
        await run(["git", "init", "--quiet", f"--initial-branch={BRANCH}", str(repo)], env=engine_env())
    return repo


async def head(repo: Path) -> str | None:
    """The newest commit of prototypes, or None when there is none yet."""
    if not (repo / ".git").exists():
        return None
    found = await _git(repo, "rev-parse", "--verify", "--quiet", "HEAD^{commit}", check=False)
    return found.out.strip() or None


def _inside(root: Path, name: str) -> Path | None:
    """A relative path with no links, including links planted in a fetched branch or an old site."""
    path = Path(name)
    if path.is_absolute() or root.is_symlink():
        return None
    for part in path.parts:
        root = root / part
        if part == ".." or part.lower() == ".git" or root.is_symlink():
            return None
    return root


def _free_folder(repo: Path, key: str, rev: int) -> str:
    """A folder for a ticket's prototype that nothing is in yet: its key and revision, or the next free one."""
    name = re.sub(r"[^A-Za-z0-9._-]+", "-", key).strip("-.") or "ticket"
    while (target := _inside(repo, f"{name}/r{rev}")) is not None:
        if not target.exists():
            return f"{name}/r{rev}"
        rev += 1
    raise Refused("bad_preview", "Cannot store a prototype through a link.")


async def _commit(repo: Path, folder: str, message: str) -> None:
    # Forced, so that nothing a prototype's own ignore file names is left out of what is saved.
    await _git(repo, "add", "--force", "--", folder)
    await _git(repo, "commit", "--quiet", "-m", message, "--", folder)


def _unpack(archive_b64: str, target: Path) -> None:
    """Unpack a prototype into `target`, which must not exist yet. Refused, and nothing left, if it is not one."""
    try:
        packed = base64.b64decode(archive_b64, validate=True)
    except (binascii.Error, ValueError) as problem:
        raise Refused("bad_preview", "The prototype did not arrive whole. Send it again.") from problem
    if len(packed) > LARGEST:
        raise Refused("bad_preview", f"A prototype must be under 30 MB packed. This one is {len(packed) // 2**20} MB.")
    target.mkdir(parents=True)
    try:
        with tarfile.open(fileobj=io.BytesIO(packed)) as tar:
            members = tar.getmembers()
            if len(members) > MOST_FILES:
                message = f"A prototype holds at most {MOST_FILES} files. This one has {len(members)}."
                raise Refused("bad_preview", message)
            for member in members:
                path = Path(member.name)
                if path.is_absolute() or any(part.lower() in {".git", ".."} for part in path.parts):
                    raise Refused("bad_preview", "Use relative paths without .git or .. inside a prototype.")
                if not (member.isfile() or member.isdir()):
                    raise Refused(
                        "bad_preview", "A prototype can only contain regular files and folders. Remove links."
                    )
            tar.extractall(target, filter="data")
    except (tarfile.TarError, OSError) as problem:
        shutil.rmtree(target, ignore_errors=True)
        raise Refused("bad_preview", f"The prototype could not be unpacked: {problem}.") from problem
    except Refused:
        shutil.rmtree(target, ignore_errors=True)
        raise
    if not (target / "index.html").is_file():
        shutil.rmtree(target, ignore_errors=True)
        raise Refused("bad_preview", "A prototype needs an index.html at the top of the folder you publish.")


def _revision(ticket: dict, latest: sqlite3.Row | None, rev: int) -> str:
    """Reuse the first readable ticket name, even after a rename or a change of issue number."""
    if latest and latest["folder"] and latest["folder"].endswith("/site"):
        group = Path(latest["folder"]).parents[1]
    else:
        # Two factories can independently publish the same issue and revision before either pushes.
        # The public suffix belongs to this ticket and is independent of all preview credentials.
        number = work.slug(str(ticket["issue"] or ticket["key"]))
        name = f"{number}-{work.slug(ticket['title'])}-{secrets.token_hex(8)}"
        group = Path(work.slug(ticket["repository"], 80)) / name
    return str(group / f"r{rev}")


def snapshot(image: Path) -> bytes | None:
    """Keep a bounded, static PNG for review and upload. Discard metadata and trailing data.
    The Console additionally waits for the browser to decode it before enabling upload.
    """
    if not image.is_file() or image.stat().st_size > 10 * 1024 * 1024:
        return None
    data = image.read_bytes()
    if not data.startswith(b"\x89PNG\r\n\x1a\n"):
        return None
    clean = bytearray(data[:8])
    at, pixels = 8, False
    while at + 12 <= len(data):
        size = int.from_bytes(data[at : at + 4], "big")
        kind = data[at + 4 : at + 8]
        end = at + size + 12
        if end > len(data) or binascii.crc32(data[at + 4 : end - 4]) != int.from_bytes(data[end - 4 : end], "big"):
            return None
        if at == 8:
            if kind != b"IHDR" or size != 13:
                return None
            width = int.from_bytes(data[16:20], "big")
            height = int.from_bytes(data[20:24], "big")
            if not 0 < width * height <= 16_000_000:
                return None
        elif kind == b"IHDR":
            return None
        if kind in (b"IHDR", b"PLTE", b"tRNS", b"IDAT", b"IEND"):
            clean.extend(data[at:end])
        if kind == b"IEND":
            return bytes(clean) if pixels and size == 0 else None
        if kind == b"IDAT" and size:
            pixels = True
        at = end
    return None


def thumbnail(conn, repo: Path, item) -> bytes | None:
    if not item["has_thumbnail"]:
        return None
    found = file(conn, repo, item["path"], "thumbnail.png")
    return snapshot(found[0]) if found else None


def _gallery(site: Path) -> tuple[str, bool]:
    description = ""
    if (site / "description.txt").is_file():
        with (site / "description.txt").open(encoding="utf-8", errors="replace") as text:
            description = text.read(500).strip()
    return description, snapshot(site / "thumbnail.png") is not None


async def publish(engine: Engine, session: sqlite3.Row, title: str, archive_b64: str) -> tuple[int, int]:
    """Save a whole revision and return its id and revision number. Only the store holds its address."""
    token = secrets.token_urlsafe(18)
    incoming = engine.data_dir / "prototypes-incoming" / token  # beside the repository, so it moves in whole
    ticket_id = session["ticket_id"]
    try:
        _unpack(archive_b64, incoming / "site")
        description, thumbnail = _gallery(incoming / "site")
        async with runtime(engine).prototypes_lock:  # one change to the repository at a time
            repo = await ensure(runtime(engine).prototypes_dir)
            with engine.store.read() as conn:
                ticket = conn.execute(
                    "SELECT t.key, t.title, t.kind, t.source, t.issue, r.host_ref AS repository, c.kind AS host "
                    "FROM tickets t JOIN repos r ON r.id = t.repo_id JOIN connections c ON c.id = r.connection_id "
                    "WHERE t.id = ?",
                    (ticket_id,),
                ).fetchone()
                latest = conn.execute(
                    "SELECT rev, folder FROM previews WHERE ticket_id = ? ORDER BY rev DESC LIMIT 1", (ticket_id,)
                ).fetchone()
            # Code hosts normally supply a name such as owner/repo. Never copy a remote URL
            # (which can include credentials) into either a path or the portable manifest.
            ticket = dict(ticket)
            if not re.fullmatch(r"[\w.-]+(?:/[\w.-]+)*", ticket["repository"]):
                ticket["repository"] = "repository"
            rev = latest["rev"] + 1 if latest else 1
            title = title.strip()[:120] or f"Prototype {rev}"
            folder = _revision(ticket, latest, rev)
            target = _inside(repo, folder)
            if target is None or target.exists():
                raise Refused("bad_preview", "The prototype folder is already in use or contains a link.")
            created = now()
            manifest = {
                "version": 1,
                "repository": ticket["repository"],
                "host": ticket["host"],
                "ticket": {key: ticket[key] for key in ("source", "key", "issue", "kind", "title")},
                "revision": rev,
                "title": title,
                "created_at": created,
                "description": description,
                "entrypoint": "site/index.html",
                "thumbnail": "site/thumbnail.png" if thumbnail else None,
            }
            (incoming / "manifest.json").write_text(
                json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
            )
            target.parent.mkdir(parents=True, exist_ok=True)
            incoming.rename(target)
            try:
                await _commit(repo, folder, f"{folder}: {title}")
            except BaseException:
                shutil.rmtree(repo / folder, ignore_errors=True)  # not saved, so not kept
                await _git(repo, "rm", "-r", "--cached", "--quiet", "--ignore-unmatch", "--", folder, check=False)
                raise
            saved = await head(repo)
            with engine.store.write() as conn:
                preview_id = conn.execute(
                    "INSERT INTO previews (ticket_id, rev, title, path, folder, created_at, description, has_thumbnail)"
                    " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    (ticket_id, rev, title, token, f"{folder}/site", created, description, thumbnail),
                ).lastrowid
                if "id" in session.keys():
                    conn.execute("UPDATE sessions SET pending_preview_id = ? WHERE id = ?", (preview_id, session["id"]))
                push_later(conn, saved)
    finally:
        shutil.rmtree(incoming, ignore_errors=True)
    engine.poke()  # the push, if there is one, is sent by the Engine's loop: publishing does not wait for it
    return preview_id, rev


# --- sending them on to the ideas repository ----------------------------------------------------


def push_later(conn: sqlite3.Connection, commit: str | None) -> None:
    """Queue sending the prototypes to the ideas repository, if there is one and there is anything to send."""
    chosen = work.ideas_repo(conn)
    if chosen and commit:
        write = {"repo_id": chosen["repo_id"], "commit": commit}
        outbox.enqueue(conn, "push_prototypes", write, f"prototypes:{chosen['repo_id']}:{commit}")


async def _join(repo: Path, ours: str, theirs: str) -> None:
    """Add other factories' revisions without ever checking out edits to a local one.

    A normal merge accepts a remote-only edit or deletion without a conflict. Build the
    combined tree in a separate index, replacing each existing revision as a whole.
    """
    paths = (await _git(repo, "ls-tree", "-rz", "--name-only", ours)).out.split("\0")
    folders = set()
    for path in filter(None, paths):
        # Legacy ticket/rN and new repository/ticket/rN. Preserve other files individually.
        match = re.match(r"^[^/]+/(?:[^/]+/)?r[0-9]+(?=/)", path)
        folders.add(match[0] if match else path)
    with tempfile.TemporaryDirectory(dir=repo.parent) as temp:
        env = engine_env(WHO | {"GIT_INDEX_FILE": str(Path(temp) / "index"), "GIT_LITERAL_PATHSPECS": "1"})
        await _git(repo, "read-tree", theirs, env=env)
        if folders:
            await run(
                ["git", "restore", "--staged", "--source", ours, "--pathspec-from-file=-", "--pathspec-file-nul"],
                env=env,
                cwd=repo,
                stdin="\0".join(sorted(folders)).encode(),
            )
        tree = (await _git(repo, "write-tree", env=env)).out.strip()
    words = "Join the prototypes already in the ideas repository"
    joined = (await _git(repo, "commit-tree", tree, "-p", ours, "-p", theirs, "-m", words)).out.strip()
    await _git(repo, "merge", "--quiet", "--ff-only", joined)


async def push(repo: Path, access: GitAccess) -> None:
    """Send the branch of prototypes to the ideas repository, building on what is already there.

    The code host's credential travels in the environment of each git command, never on its
    command line. Sending the same commits twice changes nothing."""
    env = gate.host_env(access) | WHO
    there = (await _git(repo, "ls-remote", "--heads", access.url, BRANCH, env=env)).out.split()
    if there:
        theirs = there[0]
        await _git(repo, "fetch", "--quiet", access.url, f"refs/heads/{BRANCH}", env=env)
        ours = await head(repo)
        if ours is None:  # nothing saved here yet: start from what the ideas repository has
            await _git(repo, "reset", "--quiet", "--hard", theirs)
        elif (await _git(repo, "merge-base", "--is-ancestor", theirs, ours, check=False)).code != 0:
            await _join(repo, ours, theirs)
    if await head(repo):
        await _git(repo, "push", "--quiet", access.url, f"HEAD:refs/heads/{BRANCH}", env=env)


# --- prototypes from before they were kept in a repository ---------------------------------------


async def adopt(engine: Engine) -> None:
    """Move each prototype that was kept as a loose folder into the repository of prototypes.

    Done when the Engine starts. One that cannot be moved is left as it was, and is not served."""
    with engine.store.read() as conn:
        loose = conn.execute(
            "SELECT p.id, p.path, p.rev, p.title, t.key FROM previews p JOIN tickets t ON t.id = p.ticket_id "
            "WHERE p.folder IS NULL ORDER BY p.id"
        ).fetchall()
    if not loose:
        return
    repo = await ensure(runtime(engine).prototypes_dir)
    for row in loose:
        old = engine.data_dir / "previews" / row["path"]
        if not old.is_dir():
            continue
        try:
            folder = _free_folder(repo, row["key"], row["rev"])
            shutil.copytree(old, repo / folder, symlinks=True)
            await _commit(repo, folder, f"{folder}: {row['title']}")
            saved = await head(repo)
            with engine.store.write() as conn:
                conn.execute("UPDATE previews SET folder = ? WHERE id = ?", (folder, row["id"]))
                push_later(conn, saved)
            shutil.rmtree(old, ignore_errors=True)
        except Exception:  # noqa: BLE001 - one prototype that cannot be moved must not stop the Engine starting
            traceback.print_exc()


# --- serving ------------------------------------------------------------------------------------


def file(conn: sqlite3.Connection, repo: Path, token: str, path: str) -> tuple[Path, str] | None:
    """The file to serve for a preview address, and its type; None if there is none."""
    kept = conn.execute("SELECT folder FROM previews WHERE path = ?", (token,)).fetchone() if token else None
    if kept is None or not kept["folder"]:
        return None
    root = _inside(repo, kept["folder"])
    if root is None or not root.is_dir():
        return None
    found = _inside(root, path)
    if found is not None and found.is_dir():
        found = _inside(found, "index.html")
    if found is None or not found.is_file():
        return None
    return found, mimetypes.guess_type(found.name)[0] or "application/octet-stream"
