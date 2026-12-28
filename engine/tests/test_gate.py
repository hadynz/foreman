"""The push gate, driven with real git over HTTP against a running Engine."""

import asyncio
import os
import secrets
import subprocess
import time
from pathlib import Path

import pytest

from factory import gate, sessions
from factory.store import now

OTHER_BRANCH = "factory/99-someone-elses"


def git(cwd: Path, *args: str, key: str | None = None) -> subprocess.CompletedProcess:
    """Run git as a session would: its key in a header, and nothing of this machine's own settings."""
    header = ["-c", f"http.extraHeader=Authorization: Bearer {key}"] if key else []
    env = {
        "PATH": os.environ["PATH"],
        "HOME": str(cwd.parent),
        "GIT_TERMINAL_PROMPT": "0",
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_AUTHOR_NAME": "Agent",
        "GIT_AUTHOR_EMAIL": "agent@localhost.invalid",
        "GIT_COMMITTER_NAME": "Agent",
        "GIT_COMMITTER_EMAIL": "agent@localhost.invalid",
    }
    return subprocess.run(["git", *header, *args], cwd=cwd, env=env, capture_output=True, text=True)


class Session:
    """A session whose turn is running, with a working copy cloned through the gate."""

    def __init__(self, live, tmp_path: Path) -> None:
        self.live, self.project = live, live.project("Gated")
        self.repo_id = self.project["repos"][0]["id"]
        ticket = live.ticket(self.project["id"], start=False)
        self.ticket_id = ticket["id"]
        self.key, self.branch = secrets.token_urlsafe(32), f"factory/{ticket['id']}-add-a-line"
        with live.store.write() as conn:
            account = conn.execute("SELECT id FROM accounts WHERE agent = 'fake'").fetchone()["id"]
            conn.execute("UPDATE tickets SET state = 'working' WHERE id = ?", (ticket["id"],))
            self.id = conn.execute(
                "INSERT INTO sessions (ticket_id, repo_id, account_id, agent, state, branch, key_hash, started_at) "
                "VALUES (?, ?, ?, 'fake', 'working', ?, ?, ?)",
                (ticket["id"], self.repo_id, account, self.branch, sessions.key_hash(self.key), now()),
            ).lastrowid
        repo, host = live.engine.repo_and_host(self.repo_id)

        async def fill_the_gate() -> None:
            path = await gate.ensure(live.engine.gate_dir, self.repo_id)
            await gate.fetch_main(path, await host.git_access(repo), repo.main_branch)

        asyncio.run(fill_the_gate())
        self.url = f"{live.base}/gate/{self.repo_id}.git"
        self.work = tmp_path / "work"
        cloned = git(tmp_path, "clone", "--quiet", self.url, str(self.work), key=self.key)
        assert cloned.returncode == 0, cloned.stderr
        assert git(self.work, "checkout", "--quiet", "-b", self.branch).returncode == 0
        self.commit("first")

    def commit(self, name: str, size: int = 20) -> str:
        (self.work / f"{name}.bin").write_bytes(os.urandom(size))
        git(self.work, "add", "-A")
        assert git(self.work, "commit", "--quiet", "-m", name).returncode == 0
        return git(self.work, "rev-parse", "HEAD").stdout.strip()

    def push(self, *refspecs: str, force: bool = False) -> subprocess.CompletedProcess:
        return git(self.work, "push", *(["--force"] if force else []), self.url, *refspecs, key=self.key)

    def on_code_host(self, branch: str) -> str | None:
        found = git(self.live.host_repo(self.project), "rev-parse", "--verify", "--quiet", f"refs/heads/{branch}")
        return found.stdout.strip() or None

    def wait_for_code_host(self, branch: str, commit: str) -> None:
        deadline = time.monotonic() + 15
        while self.on_code_host(branch) != commit:
            assert time.monotonic() < deadline, f"{branch} never reached the code host at {commit}"
            time.sleep(0.05)


@pytest.fixture
def session(live, tmp_path) -> Session:
    return Session(live, tmp_path)


def refused(push: subprocess.CompletedProcess, *words: str) -> None:
    assert push.returncode != 0, "the push was accepted"
    for word in words:
        assert word in push.stderr, push.stderr


def test_a_session_pushes_its_own_branch_and_it_reaches_the_code_host(session):
    commit = git(session.work, "rev-parse", "HEAD").stdout.strip()

    assert session.push(session.branch).returncode == 0

    session.wait_for_code_host(session.branch, commit)


def test_a_second_ordinary_push_is_accepted(session):
    session.push(session.branch)
    commit = session.commit("second")

    assert session.push(session.branch).returncode == 0

    session.wait_for_code_host(session.branch, commit)


def test_the_main_branch_is_refused(session):
    refused(session.push(f"{session.branch}:main"), "refused refs/heads/main", f"only refs/heads/{session.branch}")
    assert session.on_code_host("main") != git(session.work, "rev-parse", "HEAD").stdout.strip()


def test_another_tickets_branch_is_refused(session):
    refused(session.push(f"{session.branch}:{OTHER_BRANCH}"), f"refused refs/heads/{OTHER_BRANCH}")
    assert session.on_code_host(OTHER_BRANCH) is None


def test_a_new_branch_with_another_name_is_refused(session):
    refused(session.push(f"{session.branch}:sneaky"), "refused refs/heads/sneaky")


def test_a_tag_is_refused(session):
    git(session.work, "tag", "v9")

    refused(session.push("v9"), "refused refs/tags/v9")


def test_own_branch_and_main_in_one_push_is_refused_as_a_whole(session):
    refused(session.push(session.branch, f"{session.branch}:main"), "refused refs/heads/main")
    assert session.on_code_host(session.branch) is None


def test_a_rewritten_history_is_refused(session):
    session.push(session.branch)
    git(session.work, "commit", "--quiet", "--amend", "-m", "rewritten")

    refused(session.push(session.branch, force=True), "Rewriting the history")


def test_deleting_its_own_branch_is_refused(session):
    session.push(session.branch)

    refused(session.push(f":{session.branch}"), "may not delete")


def test_no_key_and_a_made_up_key_are_refused(session, tmp_path):
    assert git(tmp_path, "clone", "--quiet", session.url, "no-key").returncode != 0
    assert git(tmp_path, "clone", "--quiet", session.url, "bad-key", key="made-up").returncode != 0
    session.key = "made-up"
    assert session.push(session.branch).returncode != 0


def test_a_key_stops_working_when_its_turn_ends(session):
    with session.live.store.write() as conn:
        sessions.close(conn, session.id, session.ticket_id, "failed", "test")

    assert session.push(session.branch).returncode != 0


def test_a_session_cannot_reach_another_repository(session):
    other = session.live.project("Another")

    answer = session.live.http.get(
        f"/gate/{other['repos'][0]['id']}.git/info/refs?service=git-upload-pack",
        headers={"Authorization": f"Bearer {session.key}"},
    )

    assert answer.status_code == 403


def test_only_gits_own_addresses_are_served(session):
    answer = session.live.http.get(
        f"/gate/{session.repo_id}.git/config", headers={"Authorization": f"Bearer {session.key}"}
    )

    assert answer.status_code == 404


def test_a_large_push_goes_through(session):
    commit = session.commit("large", size=50_000_000)

    pushed = session.push(session.branch)

    assert pushed.returncode == 0, pushed.stderr
    session.wait_for_code_host(session.branch, commit)


def test_workflow_rejection_explains_permission_and_allows_same_commit_retry(session, monkeypatch):
    from factory.auth import Refused
    from factory.modules.github.api import GitHubCodeHost
    from factory.procs import CommandFailed, Result

    # The local remote simulates GitHub's reply for this push only.
    monkeypatch.setattr(session.live.engine.local_host, "push_permission", GitHubCodeHost.push_permission)
    original = gate.run

    async def denied(argv, **kwargs):
        if argv[:2] == ["git", "push"]:
            error = ("! [remote rejected] branch (refusing to allow a GitHub App to create or update workflow "
                     "`.github/workflows/build.yml` without `workflows` permission)\n"
                     "error: failed to push some refs to 'private-url'")
            raise CommandFailed(argv, Result(1, "", error))
        return await original(argv, **kwargs)

    monkeypatch.setattr(gate, "run", denied)
    assert session.push(session.branch).returncode == 0
    with session.live.store.read() as conn:
        row = conn.execute("SELECT * FROM sessions WHERE id = ?", (session.id,)).fetchone()
    with pytest.raises(Refused) as problem:
        asyncio.run(sessions.open_change(session.live.engine, row, "Change checks", "Details"))
    assert problem.value.code == "workflow_permission"
    assert "Workflows" in problem.value.message and "private-url" not in problem.value.message
    with session.live.store.read() as conn:
        entry = conn.execute("SELECT * FROM outbox WHERE kind = 'forward_branch'").fetchone()
        assert entry["state"] == "dropped" and "private-url" not in entry["last_error"]
    monkeypatch.setattr(gate, "run", original)
    opened = asyncio.run(sessions.open_change(session.live.engine, row, "Change checks", "Details"))
    assert opened["branch"] == session.branch
    assert session.on_code_host(session.branch) == git(session.work, "rev-parse", "HEAD").stdout.strip()
