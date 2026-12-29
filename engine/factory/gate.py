"""The push gate: the only way a session's work reaches a code host.

Each repository of a project has a bare repository here, owned by the Engine's user. A session's
working copy is a clone whose only remote is this gate, reached over HTTP with the session's key.
The gate lets a session fetch anything, and push only its ticket's own branch: no other branch, no
tag, no delete and no rewritten history. After a push the Engine forwards the branch to the code
host with its own credential, which the session never holds.

A session that explores an idea pushes nothing at all, whether the idea belongs to a project or to the
ideas repository: the gate refuses every push it makes, and says why (`EXPLORING`). It may still fetch.
"""

from __future__ import annotations

import asyncio
import secrets
import shutil
import subprocess
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from functools import cache
from pathlib import Path

from starlette.requests import Request
from starlette.responses import JSONResponse, Response, StreamingResponse

from factory.connectors.base import GitAccess
from factory.procs import BASE_PATH, engine_env, run

PRE_RECEIVE = """#!/bin/sh
# Installed by the factory. A session may push only its own branch, forwards only.
zero=0000000000000000000000000000000000000000
allowed="$FACTORY_ALLOWED_REF"
if [ -n "$FACTORY_REFUSED" ]; then
  echo "factory: refused. $FACTORY_REFUSED" >&2
  exit 1
fi
if [ -z "$allowed" ]; then
  echo "factory: refused. This push did not come through the factory's push gate." >&2
  exit 1
fi
while read old new ref; do
  if [ "$ref" != "$allowed" ]; then
    echo "factory: refused $ref. This session may push only $allowed" >&2
    exit 1
  fi
  if [ "$new" = "$zero" ]; then
    echo "factory: refused. A session may not delete $ref" >&2
    exit 1
  fi
  if [ "$old" != "$zero" ] && ! git merge-base --is-ancestor "$old" "$new"; then
    echo "factory: refused. Rewriting the history of $ref is not allowed. Add a new commit instead." >&2
    exit 1
  fi
done
"""

# Why a session that explores an idea may not push, as the gate tells it.
EXPLORING = (
    "This session explores an idea: it reads the code and pushes nothing. Anything you tried in your working "
    "copy stays there and is thrown away. Say what you found in your round instead."
)
FETCH_TRIES = 3  # times the main branch is fetched when another fetch of it holds its lock
SERVICES = {("GET", "info/refs"), ("POST", "git-upload-pack"), ("POST", "git-receive-pack")}


@cache
def _backend() -> str:
    exec_path = subprocess.check_output(["git", "--exec-path"], text=True).strip()
    return str(Path(exec_path) / "git-http-backend")


def path(gate_dir: Path, repo_id: int) -> Path:
    return gate_dir / f"{repo_id}.git"


async def ensure(gate_dir: Path, repo_id: int) -> Path:
    """The gate repository for `repo_id`, made if it is not there yet."""
    gate = path(gate_dir, repo_id)
    if not (gate / "HEAD").exists():
        # Made beside its place and moved in whole, so that two callers at once (a session starting
        # while the repository's main branch is being read) never see, or write to, a half-made repository.
        gate_dir.mkdir(parents=True, exist_ok=True)
        fresh = gate_dir / f".{repo_id}.{secrets.token_hex(4)}.new"
        await run(["git", "init", "--quiet", "--bare", str(fresh)], env=engine_env())
        await run(["git", "config", "http.receivepack", "true"], cwd=fresh, env=engine_env())
        try:
            fresh.rename(gate)
        except OSError:  # another caller made it meanwhile
            shutil.rmtree(fresh, ignore_errors=True)
    hook = gate / "hooks" / "pre-receive"
    hook.parent.mkdir(exist_ok=True)
    if not hook.exists() or hook.read_text() != PRE_RECEIVE:
        hook.write_text(PRE_RECEIVE)
    hook.chmod(0o755)
    return gate


def host_env(access: GitAccess) -> dict[str, str]:
    """The environment for one git command that reaches the code host.

    The code host's credential travels in the environment, never on the command line: another user
    on this server can read a command line, but not another user's environment."""
    settings = {"GIT_CONFIG_COUNT": str(len(access.config))}
    for n, setting in enumerate(access.config):
        name, _, value = setting.partition("=")
        settings[f"GIT_CONFIG_KEY_{n}"], settings[f"GIT_CONFIG_VALUE_{n}"] = name, value
    return engine_env(settings)


class NoMainBranch(RuntimeError):
    """The repository on the code host has no main branch to start work from."""


async def fetch_main(gate: Path, access: GitAccess, main_branch: str) -> None:
    """Bring the gate's copy of the main branch up to date from the code host."""
    ref = f"refs/heads/{main_branch}"
    for _ in range(FETCH_TRIES):
        fetched = await run(
            ["git", "fetch", "--quiet", access.url, f"+{ref}:{ref}"], cwd=gate, env=host_env(access), check=False
        )
        if fetched.code == 0 or ".lock" not in fetched.err:
            break
        await asyncio.sleep(0.2)  # another fetch of the same branch held its lock: it is free in a moment
    if fetched.code != 0:
        if "couldn't find remote ref" in fetched.err:
            raise NoMainBranch(
                f"The repository has no branch called {main_branch}. If the repository is empty, add a first "
                f"commit to it (a README is enough). If its main branch was given another name after the "
                f"repository was added here, the factory still looks for the old one."
            )
        last = fetched.text.splitlines()[-1] if fetched.text else "no output"
        raise RuntimeError(f"The repository could not be fetched from the code host: {last}")
    await run(["git", "symbolic-ref", "HEAD", ref], cwd=gate, env=engine_env())


async def head(gate: Path, branch: str) -> str | None:
    """The commit a branch is at in the gate, or None if the branch is not there."""
    found = await run(
        ["git", "rev-parse", "--verify", "--quiet", f"refs/heads/{branch}^{{commit}}"],
        cwd=gate,
        env=engine_env(),
        check=False,
    )
    return found.out.strip() or None


async def after(gate: Path, branch: str, commit: str) -> list[str]:
    """The commits made on a branch after `commit`, nearest first, along the branch's own line (its
    first parents). Empty when `commit` is not on the branch, or is not in the gate at all."""
    ref = f"refs/heads/{branch}"
    on = await run(["git", "merge-base", "--is-ancestor", commit, ref], cwd=gate, env=engine_env(), check=False)
    if on.code != 0:
        return []
    span = f"{commit}..{ref}"
    listed = await run(["git", "rev-list", "--first-parent", "--reverse", span], cwd=gate, env=engine_env())
    return listed.out.split()


async def ahead(gate: Path, branch: str, main_branch: str) -> bool:
    """Whether a branch in the gate holds a commit the main branch does not."""
    if await head(gate, branch) is None:
        return False
    span = f"refs/heads/{main_branch}..refs/heads/{branch}"
    counted = await run(["git", "rev-list", "--count", span], cwd=gate, env=engine_env())
    return int(counted.out) > 0


@dataclass(frozen=True)
class WithMain:
    """What bringing a branch up to date with the main branch would do (`with_main`).

    `state` is `current` when the branch already holds the main branch's newest commit, `merged`
    when the main branch was merged into it cleanly (`commit` is the merge, and the branch now
    stands there), and `conflict` when it cannot be, with the files in conflict in `files`."""

    state: str
    commit: str = ""
    files: tuple[str, ...] = ()


async def merge_tree(gate: Path, commit: str, main: str) -> tuple[str, tuple[str, ...]]:
    """Test two revisions without moving either branch. An empty tree means a confirmed conflict."""
    tried = await run(
        ["git", "merge-tree", "--write-tree", "--name-only", "--no-messages", commit, main],
        cwd=gate,
        env=engine_env(),
        check=False,
    )
    if tried.code not in (0, 1):
        raise RuntimeError(f"The main branch could not be merged in: {tried.text.strip()[-300:] or 'no output'}")
    tree, *files = tried.out.split("\n")
    if tried.code == 1:
        return "", tuple(name for name in files if name)
    if not tree:
        raise RuntimeError("Git returned no merge tree.")
    return tree, ()


async def has_workflows(gate: Path, commit: str) -> bool:
    paths = await run(
        ["git", "ls-tree", "--name-only", "-r", commit, "--", ".github/workflows/"], cwd=gate, env=engine_env()
    )
    return any(name.endswith((".yml", ".yaml")) for name in paths.out.splitlines())


async def with_main(gate: Path, access: GitAccess, branch: str, commit: str, main_branch: str) -> WithMain:
    """Bring `branch`, which stands at `commit`, up to date with the gate's copy of the main branch.

    Nothing is checked out: the merge is made in git's object store alone. The branch moves only on
    a clean merge, and only if it still stands at `commit`; a merge commit adds to its history and
    rewrites none of it, so the session's next push from the merge still passes the gate."""
    main = f"refs/heads/{main_branch}"
    env = engine_env()
    current = await run(["git", "merge-base", "--is-ancestor", main, commit], cwd=gate, env=env, check=False)
    if current.code == 0:
        return WithMain("current")
    tree, files = await merge_tree(gate, commit, main)
    if not tree:
        return WithMain("conflict", files=files)
    who = {
        "GIT_AUTHOR_NAME": access.author_name,
        "GIT_AUTHOR_EMAIL": access.author_email,
        "GIT_COMMITTER_NAME": access.author_name,
        "GIT_COMMITTER_EMAIL": access.author_email,
    }
    words = f"Merge {main_branch} into {branch}\n\nThe main branch moved on while the change waited to merge."
    made = await run(
        ["git", "commit-tree", tree.strip(), "-p", commit, "-p", main, "-m", words], cwd=gate, env=engine_env(who)
    )
    merged = made.out.strip()
    await run(["git", "update-ref", f"refs/heads/{branch}", merged, commit], cwd=gate, env=env)
    return WithMain("merged", commit=merged)


async def forward(gate: Path, access: GitAccess, branch: str, commit: str) -> None:
    """Send a branch on to the code host, with the Engine's own credential."""
    await run(["git", "push", "--quiet", access.url, f"{commit}:refs/heads/{branch}"], cwd=gate, env=host_env(access))


async def serve(
    request: Request,
    gate_dir: Path,
    repo_id: int,
    rest: str,
    allowed_branch: str | None,
    pushed: Callable[[], Awaitable[None]],
    refused: str = "",
) -> Response:
    """Answer one git request by handing it to git's own web program, streaming both ways.

    `allowed_branch` is the one branch the session may push. With `refused`, it may push none, and
    those words say why; `allowed_branch` is then None, so that a gate whose hook is older than
    `refused` still refuses."""
    if (request.method, rest) not in SERVICES:
        return JSONResponse({"error": {"code": "not_found", "message": "The push gate has no such address."}}, 404)
    env = {
        "PATH": BASE_PATH,
        "GIT_PROJECT_ROOT": str(gate_dir),
        "GIT_HTTP_EXPORT_ALL": "1",
        "REQUEST_METHOD": request.method,
        "PATH_INFO": f"/{repo_id}.git/{rest}",
        "QUERY_STRING": request.url.query,
        "CONTENT_TYPE": request.headers.get("content-type", ""),
        "REMOTE_USER": "session",
        "REMOTE_ADDR": "127.0.0.1",
        "FACTORY_ALLOWED_REF": f"refs/heads/{allowed_branch}" if allowed_branch and not refused else "",
    }
    if refused:
        env["FACTORY_REFUSED"] = refused
    for header, name in (
        ("content-length", "CONTENT_LENGTH"),
        ("content-encoding", "HTTP_CONTENT_ENCODING"),
        ("git-protocol", "GIT_PROTOCOL"),
    ):
        if header in request.headers:
            env[name] = request.headers[header]
    proc = await asyncio.create_subprocess_exec(
        _backend(),
        env=env,
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,
    )

    async def feed() -> None:
        try:
            async for chunk in request.stream():
                proc.stdin.write(chunk)
                await proc.stdin.drain()
        except (BrokenPipeError, ConnectionResetError):
            pass
        finally:
            proc.stdin.close()

    feeder = asyncio.create_task(feed())

    # The program answers with headers, a blank line, then the body.
    raw = b""
    while b"\r\n\r\n" not in raw and b"\n\n" not in raw:
        chunk = await proc.stdout.read(65536)
        if not chunk:
            break
        raw += chunk
    separator = b"\r\n\r\n" if b"\r\n\r\n" in raw else b"\n\n"
    head_part, _, first = raw.partition(separator)
    status, headers = 200, {}
    for line in head_part.decode(errors="replace").splitlines():
        name, _, value = line.partition(":")
        if name.lower() == "status":
            status = int(value.strip().split()[0])
        elif name:
            headers[name.strip()] = value.strip()

    # The whole request must be handed over before the answer starts. Once a streamed answer begins,
    # the web server itself reads from the request to notice a closed connection, and would take
    # pieces of a large push that is still arriving. Git's programs read all they are sent before
    # they write more than these headers, so waiting here cannot block them.
    await feeder

    async def body():
        try:
            if first:
                yield first
            while chunk := await proc.stdout.read(65536):
                yield chunk
        finally:
            code = await proc.wait()
            if code == 0 and rest == "git-receive-pack":
                await pushed()

    return StreamingResponse(body(), status_code=status, headers=headers)
