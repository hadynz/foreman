"""Only the agent working on this project sees its environment, one turn at a time."""

import asyncio
import json
import subprocess
from pathlib import Path

import pytest

from factory import variables
from factory.agents.base import Account, Ended, Message, TurnSpec
from factory.agents.claude_code import ClaudeCode
from factory.agents.codex import Codex
from factory.procs import Process
from factory.workbench import Containers, Docker, Kept

NAME = "TEST_API_KEY"
VALUE = """  first 'word' "$sample" = one
second line
"""
NEXT = "a different sample"


def path(project):
    return f"/api/projects/{project['id']}/variables"


def save(factory, project, value=VALUE, name=NAME, replace=False):
    return factory.http.post(path(project), json={"name": name, "value": value, "replace": replace})


def test_only_the_owner_can_write_variables(client):
    assert client.get("/api/projects/1/variables").status_code == 401
    assert client.post("/api/projects/1/variables", json={"name": NAME, "value": VALUE}).status_code == 401
    assert client.delete("/api/projects/1/variables/" + NAME).status_code == 401


def test_api_returns_only_names_and_times_and_project_removal_erases_values(desk, caplog):
    project = desk.project()
    assert desk.http.get(path(project)).json()["variables"] == []
    assert save(desk, project).json() == {"ok": True}
    duplicate = save(desk, project, NEXT)
    assert duplicate.status_code == 409 and NEXT not in duplicate.text
    assert save(desk, project, NEXT, replace=True).json() == {"ok": True}
    assert NAME not in desk.http.get("/api/projects").text
    [row] = desk.http.get(path(project)).json()["variables"]
    assert set(row) == {"name", "updated_at"} and row["name"] == NAME and row["updated_at"].endswith("Z")
    with desk.store.read() as conn:
        assert variables.for_turn(conn, project["id"], "plan") == {NAME: NEXT}
        assert conn.execute("SELECT count(*) FROM secrets WHERE value = ?", (NEXT,)).fetchone()[0] == 1
    assert desk.http.delete(f"/api/projects/{project['id']}").status_code == 200
    assert save(desk, project).status_code == 404
    with desk.store.read() as conn:
        assert not conn.execute("SELECT 1 FROM secrets WHERE value IN (?, ?)", (VALUE, NEXT)).fetchone()
    assert NEXT not in caplog.text and "second line" not in caplog.text


def test_moving_the_last_repository_discards_the_old_projects_variables(desk):
    old, new = desk.project("Old"), desk.project("New")
    save(desk, old).raise_for_status()
    save(desk, new, NEXT).raise_for_status()
    desk.http.post(f"/api/repos/{old['repos'][0]['id']}/move", json={"project_id": new["id"]}).raise_for_status()
    with desk.store.read() as conn:
        assert not conn.execute("SELECT 1 FROM secrets WHERE value = ?", (VALUE,)).fetchone()
        assert variables.for_turn(conn, new["id"], "ship") == {NAME: NEXT}


def test_names_explain_refusals_and_reserved_names_cannot_override_a_turn(desk):
    project = desk.project()
    for name in (
        "PATH", "HOME", "GIT_CONFIG_COUNT", "FACTORY_SESSION_KEY", "DOCKER_HOST", "DOCKER_CONFIG", "LD_PRELOAD",
        "ANTHROPIC_API_KEY", "CLAUDE_CODE_OAUTH_TOKEN", "CLAUDE_CONFIG_DIR", "CODEX_HOME", "CODEX_API_KEY",
        "OPENAI_API_KEY", "TZ", "HTTPS_PROXY", "http_proxy", "BASH_ENV", "NODE_OPTIONS", "PYTHONPATH",
    ):
        response = save(desk, project, name=name)
        assert response.status_code == 400 and "reserved" in response.text
        assert "second line" not in response.text
    for name, reason in [("", "Enter"), ("2NAME", "digit"), ("a-b", "underscores"), ("a\n", "underscores")]:
        response = save(desk, project, name=name)
        assert response.status_code == 400 and reason in response.text
    for value in ["invalid\0sample", {"field": "invalid sample"}]:
        response = save(desk, project, value)
        assert response.status_code == 400 and "sample" not in response.text
    save(desk, project, name="_Mixed_2").raise_for_status()
    with desk.store.write() as conn:
        for name in ("PATH", "DOCKER_HOST", "FACTORY_URL", "CODEX_HOME", "CLAUDE_CODE_OAUTH_TOKEN"):
            conn.execute("INSERT INTO secrets VALUES (?, ?, ?)", (f"project:{project['id']}:variable:{name}", NEXT, ""))
        assert variables.for_turn(conn, project["id"], "ship") == {"_Mixed_2": VALUE}


@pytest.mark.parametrize("adapter", [ClaudeCode(), Codex()])
def test_agent_commands_receive_the_exact_value_without_putting_it_in_arguments(adapter, tmp_path):
    account = Account(1, adapter.program, "Example", "api_key", str(tmp_path), "fake")
    env = Process().env() | adapter.turn_env(account) | {NAME: VALUE}
    turn = TurnSpec("Run a check.", tmp_path, env, account)
    args = adapter.argv(turn)
    way = Containers(Docker("workbench", "factory", Path("/data"), 8080), lambda: {})
    way.user = "1000:1000"
    kept = Kept(way, "session", 1, (Path("/data/work/s1"),), engine=True)
    argv, passed, _ = kept.command(args, env)
    assert NAME in argv and passed[NAME] == VALUE and VALUE not in " ".join(argv)
    argv, passed, _ = Process(agent_user="worker").command(args, env)
    assert VALUE not in " ".join(argv)
    # Run the host's environment restoration step directly, without switching users.
    command = ["sh", "-c", 'printf %s "$TEST_API_KEY"']
    restore = argv[argv.index("--") + 1:-len(args)]
    assert subprocess.check_output(restore + command, env=passed).decode() == VALUE


def test_both_repositories_get_exact_values_and_only_the_next_turn_sees_changes(live, caplog):
    project, site = live.project(), live.project("Site")
    repo = site["repos"][0]["id"]
    live.http.post(f"/api/repos/{repo}/move", json={"project_id": project["id"]}).raise_for_status()
    save(live, project).raise_for_status()
    seen = []

    async def script(turn, sh):
        # Change the store while this turn is still running, before its shell command and help request.
        if not seen:
            (await asyncio.to_thread(save, live, project, NEXT, replace=True)).raise_for_status()
        elif len(seen) == 1:
            (await asyncio.to_thread(live.http.delete, path(project) + "/" + NAME)).raise_for_status()
        actual = await sh('printf %s "${TEST_API_KEY-unset}"')
        seen.append((actual.out, (await sh("factory help")).out, turn.message))
        await sh("factory ask 'Continue?'")
        yield Message("Checked.")

    live.fake.script = script
    request = {"project_id": project["id"], "title": "Compare", "wanted": "Compare both.", "start": True}
    tid = live.http.post("/api/tickets", json=request | {"repo_id": repo}).json()["ticket"]["id"]
    for i in range(3):
        if i:
            live.http.post(f"/api/tickets/{tid}/comments", json={"body": "Yes."}).raise_for_status()
        [session] = live.wait(tid, "needs_owner")["sessions"]
        assert len(session["turns"]) == i + 1
    assert [s[0] for s in seen] == [VALUE, NEXT, "unset"]
    assert NAME in seen[0][2] and [NAME in s[1] for s in seen] == [True, True, False]
    assert len({t.workdir for t in live.fake.turns}) == 1
    outputs = [live.view(tid), live.events(session["id"]), caplog.text, [(h, m) for _, h, m in seen]]
    assert "second line" not in json.dumps(outputs) and NEXT not in json.dumps(outputs)
    save(live, project).raise_for_status()
    first = project["repos"][0]["id"]
    other = live.http.post("/api/tickets", json=request | {"repo_id": first}).json()["ticket"]
    live.wait(other["id"], "needs_owner")
    assert seen[-1][0] == VALUE


def test_other_projects_project_ideas_and_run_reviews_get_no_names_or_values(live):
    project = live.project()
    save(live, project).raise_for_status()
    seen = []
    demo = live.fake.script

    async def check(turn, sh):
        seen.append((turn.env, turn.message, (await sh("factory help")).out))
        if "run review" in turn.message:
            await sh("factory report --done 'Reviewed.'")
            yield Message("Reviewed.")
        else:
            async for event in demo(turn, sh):
                yield event

    live.fake.script = check
    live.wait(live.ticket(live.project("Other")["id"])["id"], "done")
    idea = {"kind": "idea", "title": "Explore", "wanted": "Explore.", "project_id": project["id"], "start": True}
    live.wait(live.http.post("/api/tickets", json=idea).json()["ticket"]["id"], "needs_owner")
    review = live.http.post("/api/reviews").json()["review"]
    live.wait(review["id"], "done")
    assert len(seen) == 3
    for env, message, help_text in seen:
        assert NAME not in env and VALUE not in env.values()
        assert NAME not in message + help_text and VALUE not in message + help_text


def test_provider_errors_do_not_copy_values_to_events_comments_or_logs(live, caplog):
    project = live.project()
    save(live, project).raise_for_status()

    async def fail(turn, sh):
        yield Ended("failed", "Diagnostic: " + turn.env[NAME])

    live.fake.script = fail
    ticket = live.wait(live.ticket(project["id"])["id"], "needs_owner")
    events = live.events(ticket["sessions"][0]["id"])
    assert "withheld" in str(events)
    assert "second line" not in json.dumps([ticket, events, caplog.text])
