"""A code host that is just a folder of bare git repositories on this server.

It exists for development mode and for tests: it lets a ticket go all the way to a change with no
outside system. A change here is only a record in the store; there is nowhere to open it.
It is also the second implementation of `CodeHost`, which keeps that interface from taking
GitHub's shape.
"""

from __future__ import annotations

import json
from pathlib import Path

from factory.connectors.base import Change, Doc, GitAccess, NotBuiltYet, Repo, Repository
from factory.procs import engine_env, run
from factory.store import now

MAIN = "main"
RUN_STATES = {"running": ("in_progress", None), "passed": ("completed", "success"), "failed": ("completed", "failure")}


class LocalCodeHost:
    kind = "local"
    push_permission = None
    description_limit = None
    merges = False  # a change here is only a record: a ticket is done when its change is open

    def __init__(self, root: Path) -> None:
        self.root = root

    def path(self, host_ref: str) -> Path:
        return self.root / f"{host_ref}.git"

    async def create_repo(self, host_ref: str, title: str, files: dict[str, str] | None = None) -> None:
        """A new repository with one commit on its main branch: a README, and any `files` given."""
        path = self.path(host_ref)
        path.mkdir(parents=True)
        who = {
            "GIT_AUTHOR_NAME": "Factory",
            "GIT_AUTHOR_EMAIL": "factory@localhost.invalid",
            "GIT_COMMITTER_NAME": "Factory",
            "GIT_COMMITTER_EMAIL": "factory@localhost.invalid",
        }
        env = engine_env(who)
        await run(["git", "init", "--quiet", "--bare", f"--initial-branch={MAIN}", str(path)], env=env)
        entries = ""
        for name, text in sorted(({"README.md": f"# {title}\n"} | (files or {})).items()):
            blob = await run(["git", "hash-object", "-w", "--stdin"], cwd=path, env=env, stdin=text.encode())
            entries += f"100644 blob {blob.out.strip()}\t{name}\n"
        tree = await run(["git", "mktree"], cwd=path, env=env, stdin=entries.encode())
        commit = await run(["git", "commit-tree", tree.out.strip(), "-m", "Start"], cwd=path, env=env)
        await run(["git", "update-ref", f"refs/heads/{MAIN}", commit.out.strip()], cwd=path, env=env)

    async def repositories(self) -> list[Repository]:
        return [Repository(name, MAIN) for name in self.repos()]

    async def git_access(self, repo: Repo) -> GitAccess:
        return GitAccess(url=str(self.path(repo.host_ref)))

    async def open_change(self, repo: Repo, branch: str, base: str, title: str, body: Doc) -> Change:
        return Change(number="", url="")

    async def update_change(self, repo: Repo, change: Change, title: str, body: Doc) -> None:
        return None

    async def comment(self, repo: Repo, change: Change, body: Doc) -> str:
        raise NotBuiltYet("comments on a change")

    async def checks_expected(self, repo: Repo, commit: str, main: str) -> bool:
        """The stand-in has no configured checks. Only explicitly reported runs exist."""
        return bool(self._runs(repo.host_ref))

    async def checks(self, repo: Repo, commit: str) -> list[dict]:
        """What was said to have run for a commit (`report_run`). Nothing runs here by itself."""
        return [
            {"name": run["name"], "status": run["status"], "conclusion": run["conclusion"], "url": ""}
            for run in self._runs(repo.host_ref)
            if run["commit"] == commit
        ]

    async def checks_ran(self, repo: Repo, commit: str) -> list[dict]:
        """When each stand-in run was said to start and end. What it ran on is not said: nothing runs."""
        return [
            {
                "name": run["name"],
                "conclusion": run["conclusion"],
                "started_at": run.get("started_at", ""),
                "completed_at": run.get("completed_at", ""),
                "ran_on": "",
                "commit": run["commit"],
                "trigger": "",
                "pipeline": "",
                "attempt": 0,
                "runner": None,
                "said": "",
            }
            for run in self._runs(repo.host_ref)
            if run["commit"] == commit
        ]

    async def check_log(self, repo: Repo, commit: str, name: str) -> str:
        """What a stand-in run was said to print (`report_run`)."""
        said = [r for r in self._runs(repo.host_ref) if r["commit"] == commit and r["name"] == name]
        return str(said[-1].get("output") or "") if said else ""

    async def change_status(self, repo: Repo, change: Change) -> None:
        return None

    async def merge_if_at(self, repo: Repo, change: Change, commit: str) -> str | None:
        raise NotBuiltYet("merging")

    def repos(self) -> list[str]:
        """Every repository kept here, by name."""
        if not self.root.is_dir():
            return []
        return sorted(path.name.removesuffix(".git") for path in self.root.glob("*.git"))

    # --- stand-in runs --------------------------------------------------------------------------
    # Nothing runs here. The runs are a file beside the repository, written when development mode
    # or a test says that something is running, passed or failed for a commit, so that the whole
    # path from a merge to what ran after it can be shown with no outside system.

    def _runs_file(self, host_ref: str) -> Path:
        return self.root / f"{host_ref}.runs.json"

    def _runs(self, host_ref: str) -> list[dict]:
        kept = self._runs_file(host_ref)
        return json.loads(kept.read_text()) if kept.exists() else []

    def report_run(self, host_ref: str, commit: str, name: str, state: str, output: str = "") -> dict:
        """Say that a run called `name`, for `commit`, is running, passed or failed, and what it
        printed (`check_log`). Said again of the same name and commit, it is that run that moves."""
        if state not in RUN_STATES:
            raise ValueError(f"a stand-in run is one of {', '.join(RUN_STATES)}; got {state!r}")
        runs = self._runs(host_ref)
        run = next((run for run in runs if run["commit"] == commit and run["name"] == name), None)
        if run is None:
            run = {"commit": commit, "name": name}
            runs.append(run)
        run["status"], run["conclusion"] = RUN_STATES[state]
        run.setdefault("started_at", now())
        run["completed_at"] = now() if run["status"] == "completed" else ""
        if output:
            run["output"] = output
        self._runs_file(host_ref).write_text(json.dumps(runs))
        return run
