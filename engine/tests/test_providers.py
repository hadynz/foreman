"""Shared contracts run against every built-in, including development's stand-ins."""

import asyncio
import json
from unittest.mock import AsyncMock

import httpx
import pytest

from factory import notify, providers
from factory.agents.base import ENDINGS, Account, Capabilities, Ended, TurnSpec
from factory.agents.fake import FakeAgent, steps
from factory.channels import Notification, Outcome
from factory.connectors.base import Change, Doc, GitAccess, Repo, TicketSource
from factory.connectors.local import LocalCodeHost
from factory.engine import Engine
from factory.modules.github.api import GitHubApp
from factory.modules.web_push import web_push
from factory.store import now


@pytest.mark.parametrize("name", providers.AGENTS)
def test_an_agent_reports_its_capabilities_and_always_ends_its_turn(name, tmp_path):
    agent = providers.adapters(dev=True)[name]
    assert agent.name == name and agent.label and isinstance(agent.can, Capabilities)
    for kind in agent.kinds:
        assert all(kind[k] for k in ("kind", "label", "help", "name"))
    account = Account(1, name, "Test", "api_key" if agent.kinds else "none", str(tmp_path), "unused")
    env = agent.turn_env(account)
    assert all(isinstance(k, str) and isinstance(v, str) for k, v in env.items())
    if isinstance(agent, FakeAgent):
        agent.script = steps()
    # Empty PATH exercises the real adapters' missing-program path without using an account.
    turn = TurnSpec("Test", tmp_path, {**env, "PATH": str(tmp_path)}, account)

    async def run():
        events = [event async for event in agent.run_turn(turn)]
        await agent.stop("absent")
        return events

    events = asyncio.run(run())
    assert isinstance(events[-1], Ended) and events[-1].reason in ENDINGS
    assert sum(isinstance(event, Ended) for event in events) == 1


def test_only_development_can_use_the_stand_in_agent(store, tmp_path):
    assert "fake" not in Engine(store, tmp_path).adapters
    assert set(Engine(store, tmp_path, dev=True).adapters) == set(providers.AGENTS)


def _connection(store, kind):
    settings = {"slug": "factory", "app_id": 1, "installation_id": 42, "bot_id": 632}
    with store.write() as conn:
        connection = conn.execute(
            "INSERT INTO connections (kind, role, label, settings, created_at) VALUES (?, 'code_host', ?, ?, ?)",
            (kind, kind, json.dumps(settings), now()),
        ).lastrowid
        conn.execute(
            "INSERT INTO secrets (name, value, updated_at) VALUES (?, 'test', ?)", (f"github:{connection}:pem", now())
        )
    return connection


@pytest.mark.parametrize("name", providers.CODE_HOSTS)
def test_each_code_host_offers_git_changes_and_checks(name, store, tmp_path, monkeypatch):
    engine = Engine(store, tmp_path)
    connection = _connection(store, name)
    host = engine.code_host(connection)
    assert host is engine.code_host(connection)
    repo = Repo(1, "garden", "main")
    monkeypatch.setattr(GitHubApp, "token", AsyncMock(return_value="temporary"))
    run = {"name": "build", "status": "completed", "conclusion": "success", "html_url": "https://example.org/run"}
    made = httpx.Response(201, json={"number": 17, "html_url": "https://example.org/pr"})
    answers = [made, httpx.Response(200), httpx.Response(200, json={"check_runs": [run]})]
    monkeypatch.setattr(GitHubApp, "installed", AsyncMock(side_effect=answers))
    if host is engine.local_host:
        tmp_path.joinpath("local-host").mkdir()
        host.report_run(repo.host_ref, "head", "build", "passed")

    async def check():
        access = await host.git_access(repo)
        assert isinstance(access, GitAccess) and access.url and access.author_name and access.author_email
        change = await host.open_change(repo, "branch", "main", "A change", Doc("The body"))
        assert isinstance(change, Change)
        await host.update_change(repo, change, "A change", Doc("Updated"))
        [check] = await host.checks(repo, "head")
        assert check == {"name": "build", "status": "completed", "conclusion": "success", "url": check["url"]}

    asyncio.run(check())


def test_github_says_when_each_check_ran_and_what_it_ran_on(store, tmp_path, monkeypatch):
    engine = Engine(store, tmp_path)
    host = engine.code_host(_connection(store, "github"))
    times = {"started_at": "2026-12-25T12:00:00Z", "completed_at": "2026-12-25T12:09:00Z"}
    actions = {"id": 41, "name": "tests", "conclusion": "success", "app": {"slug": "github-actions"}} | times
    other = {"id": 42, "name": "scan", "conclusion": "neutral", "app": {"slug": "scanner", "name": "Scanner"}} | times
    gone = {"id": 43, "name": "lint", "conclusion": "success", "app": {"slug": "github-actions"}} | times
    job = {"labels": ["ubuntu-latest"], "runner_name": "GitHub Actions 7", "run_id": 900, "run_attempt": 2}
    answers = [
        httpx.Response(200, json={"check_runs": [actions | {"head_sha": "abc123"}, other, gone]}),
        httpx.Response(200, json=job),
        httpx.Response(200, json={"event": "pull_request"}),
    ]
    installed = AsyncMock(side_effect=[*answers, httpx.HTTPError("unreachable")])
    monkeypatch.setattr(GitHubApp, "installed", installed)

    ran = asyncio.run(host.checks_ran(Repo(1, "sam/demo", "main"), "head"))

    assert [(r["name"], r["ran_on"]) for r in ran] == [
        ("tests", "GitHub Actions: ubuntu-latest (runner GitHub Actions 7)"),
        ("scan", "Scanner"),
        ("lint", ""),  # the job could not be read: what it ran on is not said
    ]
    assert ran[0]["started_at"] == times["started_at"] and ran[0]["completed_at"] == times["completed_at"]
    assert installed.await_args_list[1].args[1:3] == ("GET", "/repos/sam/demo/actions/jobs/41")
    assert installed.await_args_list[2].args[1:3] == ("GET", "/repos/sam/demo/actions/runs/900")
    # The commit each check ran for, and what started its pipeline: a pipeline that is not read is left unsaid.
    assert [(r["commit"], r["trigger"], r["pipeline"]) for r in ran] == [
        ("abc123", "pull_request", "900"),
        ("head", "", ""),
        ("head", "", ""),
    ]
    assert [r["attempt"] for r in ran] == [2, 0, 0]  # the first was its pipeline run again


def test_github_says_a_check_was_given_no_runner_and_why_it_was_not_started(store, tmp_path, monkeypatch):
    engine = Engine(store, tmp_path)
    host = engine.code_host(_connection(store, "github"))
    # Recorded as GitHub answers for a job it would not start: 6 seconds, no runner, and the reason in
    # an annotation on the check run.
    times = {"started_at": "2026-12-26T19:44:02Z", "completed_at": "2026-12-26T19:44:08Z"}
    stuck = {"id": 51, "name": "Engine tests", "conclusion": "failure", "app": {"slug": "github-actions"},
             "output": {"title": None, "summary": None, "annotations_count": 1}} | times  # fmt: skip
    passed = {"id": 52, "name": "lint", "conclusion": "success", "app": {"slug": "github-actions"}} | times
    unread = {"id": 53, "name": "docs", "conclusion": "failure", "app": {"slug": "github-actions"}} | times
    reason = "The job was not started because your account is locked due to a billing issue."
    answers = [
        httpx.Response(200, json={"check_runs": [stuck, passed, unread]}),
        httpx.Response(200, json={"labels": ["ubuntu-latest"], "runner_name": None, "run_id": 900}),
        httpx.Response(200, json={"event": "pull_request"}),
        httpx.Response(200, json=[{"annotation_level": "failure", "message": reason}]),
        httpx.Response(200, json={"labels": ["ubuntu-latest"], "runner_name": "GitHub Actions 7", "run_id": 900}),
        httpx.HTTPError("unreachable"),
    ]
    installed = AsyncMock(side_effect=answers)
    monkeypatch.setattr(GitHubApp, "installed", installed)

    ran = asyncio.run(host.checks_ran(Repo(1, "sam/demo", "main"), "head"))

    assert [(r["name"], r["runner"], r["said"]) for r in ran] == [
        ("Engine tests", "", reason),
        ("lint", "GitHub Actions 7", ""),  # given a runner: nothing more is asked of it
        ("docs", None, ""),  # its job could not be read: whether it was given a runner is not known
    ]
    assert installed.await_args_list[3].args[1:3] == ("GET", "/repos/sam/demo/check-runs/51/annotations")
    assert len(installed.await_args_list) == len(answers)


def test_github_gives_a_failed_checks_log_from_the_address_it_answers_with_and_sends_no_token_there(
    store, tmp_path, monkeypatch
):
    from factory.modules.github import api as github

    engine = Engine(store, tmp_path)
    host = engine.code_host(_connection(store, "github"))
    job = {"id": 41, "name": "Engine tests", "conclusion": "failure", "app": {"slug": "github-actions"}}
    passed = {"id": 40, "name": "Engine tests", "conclusion": "success", "app": {"slug": "github-actions"}}
    scan = {"id": 42, "name": "scan", "conclusion": "failure", "app": {"slug": "scanner"},
            "output": {"title": "2 findings", "summary": "Found a key.", "text": None}}  # fmt: skip
    signed = "https://logs.example.org/job/41?sig=short-lived"
    installed = AsyncMock(
        side_effect=[
            httpx.Response(200, json={"check_runs": [passed, job, scan]}),
            httpx.Response(302, headers={"location": signed}),
            httpx.Response(200, json={"check_runs": [passed, job, scan]}),
            httpx.Response(200, json={"check_runs": [passed]}),
        ]
    )
    monkeypatch.setattr(GitHubApp, "installed", installed)
    fetched = []

    def logs(request: httpx.Request) -> httpx.Response:
        fetched.append(request)
        return httpx.Response(200, text="FAILED tests/test_x.py::test_y - AssertionError\n")

    monkeypatch.setattr(github, "TRANSPORT", httpx.MockTransport(logs))
    repo = Repo(1, "sam/demo", "main")

    printed = asyncio.run(host.check_log(repo, "head", "Engine tests"))
    assert printed == "FAILED tests/test_x.py::test_y - AssertionError\n"
    assert installed.await_args_list[1].args[1:3] == ("GET", "/repos/sam/demo/actions/jobs/41/logs")
    [request] = fetched
    assert str(request.url) == signed and "authorization" not in request.headers
    # Another app's check run: what it reported for the run.
    assert asyncio.run(host.check_log(repo, "head", "scan")) == "2 findings\n\nFound a key."
    # No failed run of that name: nothing to read.
    assert asyncio.run(host.check_log(repo, "head", "Engine tests")) == ""


def test_a_stand_in_run_gives_what_it_was_said_to_print(tmp_path):
    host = LocalCodeHost(tmp_path)
    repo = Repo(1, "demo", "main")
    host.report_run("demo", "head", "build", "failed", output="not ok 1 - the build")
    assert asyncio.run(host.check_log(repo, "head", "build")) == "not ok 1 - the build"
    assert asyncio.run(host.check_log(repo, "head", "lint")) == ""


def test_a_stand_in_run_says_when_it_started_and_ended_and_nothing_of_what_it_ran_on(tmp_path):
    host = LocalCodeHost(tmp_path)
    host.report_run("demo", "head", "build", "running")
    [running] = asyncio.run(host.checks_ran(Repo(1, "demo", "main"), "head"))
    assert running["started_at"] and running["completed_at"] == "" and running["ran_on"] == ""
    host.report_run("demo", "head", "build", "passed")
    [passed] = asyncio.run(host.checks_ran(Repo(1, "demo", "main"), "head"))
    assert (passed["started_at"], passed["conclusion"]) == (running["started_at"], "success")
    assert passed["completed_at"] >= passed["started_at"]
    assert (passed["commit"], passed["trigger"]) == ("head", "")


@pytest.mark.parametrize("name", providers.TICKET_SOURCES)
def test_ticket_sources_use_the_connection_the_project_chose(name, store, tmp_path):
    engine = Engine(store, tmp_path)
    connection = _connection(store, name)

    with store.read() as conn:
        settings = json.loads(
            conn.execute("SELECT settings FROM connections WHERE id = ?", (connection,)).fetchone()[0]
        )
    source = providers.TICKET_SOURCES[name](engine, connection, "sam/demo", settings)
    assert not engine._hosts
    assert isinstance(source, TicketSource) and source.kind == name


def test_github_source_reads_only_issues_and_advances_past_pull_requests(store, tmp_path, monkeypatch):
    engine = Engine(store, tmp_path)
    connection = _connection(store, "github")
    monkeypatch.setattr(engine, "code_host", lambda *_: pytest.fail("Issue intake asked for a code host"))
    issue = {"number": 4, "updated_at": "2026-12-22T01:00:00Z", "state": "open", "labels": [{"name": "ready"}]}
    pull = {"number": 5, "updated_at": "2026-12-22T02:00:00Z", "pull_request": {}}
    request = AsyncMock(return_value=httpx.Response(200, json=[issue, pull]))
    monkeypatch.setattr(GitHubApp, "installed", request)
    source = providers.TICKET_SOURCES["github"](
        engine, connection, "sam/demo", {"installation_id": 42, "slug": "a", "app_id": 1}
    )
    issues, newest = asyncio.run(source.changes(None))
    assert newest == pull["updated_at"]
    assert [(i.key, i.labels) for i in issues] == [("#4", ["ready"])]
    assert request.await_args.args[:2] == (42, "GET")
    assert request.await_args.args[2].startswith("/repos/sam/demo/issues?state=open")


@pytest.mark.parametrize("name", providers.CHANNELS)
def test_a_channel_reports_no_delivery_when_it_has_no_destination(name, store):
    channel = providers.CHANNELS[name]
    item = Notification("question", "An agent asked", "Which?", "/tickets/1")
    assert asyncio.run(channel.send(store, item)) == Outcome()


def test_web_push_reports_failures_and_forgets_only_expired_devices(owner_client, store, monkeypatch):
    import pywebpush

    def send(**kwargs):
        endpoint = kwargs["subscription_info"]["endpoint"]
        assert json.loads(kwargs["data"]) == {"title": "Title", "body": "Body", "link": "/tickets/42"}
        if endpoint != "good":
            raise pywebpush.WebPushException("Rejected", response=httpx.Response(int(endpoint)))

    monkeypatch.setattr(pywebpush, "webpush", send)
    with store.write() as conn:
        for endpoint in ("good", "503", "410", "404"):
            web_push.add_device(conn, 1, {"endpoint": endpoint, "keys": {}}, "test")
    report = asyncio.run(
        providers.CHANNELS["web_push"].send(store, Notification("choice", "Title", "Body", "/tickets/42"))
    )
    assert report == Outcome(sent=1, failed=1, expired=2)
    with store.read() as conn:
        assert [device["endpoint"] for device in web_push.devices(conn)] == ["good", "503"]


def test_a_test_push_goes_to_every_device_and_is_not_listed_as_a_notification(owner_client, store, monkeypatch):
    import pywebpush

    sent = []

    def send(**kwargs):
        sent.append(json.loads(kwargs["data"]))

    monkeypatch.setattr(pywebpush, "webpush", send)
    refused = owner_client.post("/api/push/test")
    assert refused.status_code == 400
    assert "No device is told yet" in refused.json()["error"]["message"]
    with store.write() as conn:
        for endpoint in ("one", "two"):
            web_push.add_device(conn, 1, {"endpoint": endpoint, "keys": {}}, "test")
        muted = json.dumps({"muted_kinds": ["merged"]})
        conn.execute("INSERT OR REPLACE INTO meta (key, value) VALUES ('settings', ?)", (muted,))
    answer = owner_client.post("/api/push/test")
    assert answer.status_code == 200
    assert answer.json() == {"sent": 2, "failed": 0, "expired": 0}
    assert [item["title"] for item in sent] == ["Test notification"] * 2
    with store.read() as conn:
        assert conn.execute("SELECT COUNT(*) FROM notifications").fetchone()[0] == 0


def test_a_test_push_needs_an_owner(client):
    assert client.post("/api/push/test").status_code in (401, 403)


def test_every_channel_gets_unmuted_notifications_even_if_another_fails(desk, monkeypatch):
    broken, working = AsyncMock(), AsyncMock()
    broken.send.side_effect = OSError("Unavailable")
    working.send.return_value = Outcome(sent=1)
    monkeypatch.setattr(providers, "CHANNELS", {"broken": broken, "working": working})
    with desk.store.write() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO meta (key, value) VALUES ('settings', ?)", (json.dumps({"muted_kinds": ["image"]}),)
        )
        notify.add(conn, "image", None, "Muted")
        notify.add(conn, "merged", None, "Merged", "Succeeded")

    reports = asyncio.run(notify.push_new(desk.engine))
    assert reports == {"broken": [Outcome(failed=1)], "working": [Outcome(sent=1)]}
    assert asyncio.run(notify.push_new(desk.engine)) == {}
    for channel in (broken, working):
        channel.send.assert_awaited_once_with(desk.store, Notification("merged", "Merged", "Succeeded", "/"))


@pytest.mark.parametrize("state", ["open", "closed", "merged"])
def test_github_reads_the_pull_request_before_accepting_a_merge(state, store, tmp_path, monkeypatch):
    host = Engine(store, tmp_path).code_host(_connection(store, "github"))
    pull = {
        "state": "open" if state == "open" else "closed",
        "head": {"sha": "123"},
        "base": {"ref": "main"},
        "merged": state == "merged",
        "merge_commit_sha": "456",
        "merged_by": {"login": "github-actions[bot]"} if state == "merged" else None,
        "merged_at": "2026-12-22T00:00:00Z" if state == "merged" else None,
    }
    request = AsyncMock(
        side_effect=[httpx.Response(200, json=pull), httpx.Response(200, json={"closed_by": {"login": "sam"}})]
    )
    monkeypatch.setattr(host, "_call", request)
    status = asyncio.run(host.change_status(Repo(1, "sam/demo", "main"), Change("252", "")))
    assert request.await_args_list[0].args == ("GET", "/repos/sam/demo/pulls/252")
    assert status.state == state and status.head_commit == "123" and status.base == "main"
    assert status.actor == {"open": "", "closed": "sam", "merged": "github-actions[bot]"}[state]
    assert status.merge_commit == ("456" if state == "merged" else "")
    assert status.merged_at == pull["merged_at"]


def test_github_does_not_treat_a_refused_merge_as_a_success(store, tmp_path, monkeypatch):
    host = Engine(store, tmp_path).code_host(_connection(store, "github"))
    reply = httpx.Response(200, json={"merged": False, "message": "Already merged"})
    monkeypatch.setattr(host, "_call", AsyncMock(return_value=reply))
    assert asyncio.run(host.merge_if_at(Repo(1, "sam/demo", "main"), Change("252", ""), "123")) is None


def test_a_closed_pull_request_is_recognized_even_when_the_closer_is_unavailable(store, tmp_path, monkeypatch):
    from factory.modules.github.api import GitHubError

    host = Engine(store, tmp_path).code_host(_connection(store, "github"))
    pull = {"state": "closed", "merged": False, "head": {"sha": "123"}, "base": {"ref": "main"}}
    request = AsyncMock(side_effect=[httpx.Response(200, json=pull), GitHubError(403, "no issues permission")])
    monkeypatch.setattr(host, "_call", request)
    status = asyncio.run(host.change_status(Repo(1, "sam/demo", "main"), Change("252", "")))
    assert status.state == "closed" and status.actor == ""


def test_recovering_an_existing_pr_adds_the_issue_without_overwriting_edits(monkeypatch, store, tmp_path):
    from factory.modules.github.api import GitHubError

    engine = Engine(store, tmp_path)
    host = engine.code_host(_connection(store, "github"))
    pull = {"number": 17, "html_url": "https://example.org/pr", "body": "Newer owner edits"}
    answers = [GitHubError(422, "already open"), httpx.Response(200, json=[pull]), httpx.Response(200)]
    call = AsyncMock(side_effect=answers)
    monkeypatch.setattr(host, "_call", call)
    repo = Repo(1, "sam/shop", "main")
    body = Doc("Older agent edits", closes=("sam/shop", 251))
    assert asyncio.run(host.open_change(repo, "feature", "main", "A change", body)).number == "17"
    assert call.await_args.args == ("PATCH", "/repos/sam/shop/pulls/17", {"body": "Closes #251\n\nNewer owner edits"})


def test_github_roles_share_only_the_selected_app_and_forget_it_together(store, tmp_path):
    from factory.modules import github

    engine = Engine(store, tmp_path)
    connection = _connection(store, "github")
    settings = {"installation_id": 42, "slug": "factory", "app_id": 1, "account": "sam"}
    host = engine.code_host(connection)
    make = providers.TICKET_SOURCES["github"]
    feed = make(engine, connection, "sam/demo", settings)
    assert feed._app is host.app
    assert feed.has_owners
    other = make(engine, connection, "sam/other", settings | {"account_type": "Organization"})
    assert other._app is host.app and not other.has_owners
    github.forget(engine, connection)
    new_feed = make(engine, connection, "sam/demo", settings)
    assert new_feed._app is not host.app and new_feed._app is engine.code_host(connection).app


def test_code_host_and_notifications_come_from_the_github_package(store, tmp_path):
    from factory import hooks, modules

    module = modules.CATALOG["github"]
    assert providers.CODE_HOSTS["github"] is module.code_host
    assert hooks.NOTIFIERS["github"] is module.notifier
    assert modules.route_module("/api/connections/github/start") == module.name
    engine = Engine(store, tmp_path)
    assert engine.screens["connections"] == module.connection.screen()
    assert type(engine.code_host(_connection(store, "github"))).__module__.startswith("factory.modules.github.")


def test_discovery_uses_the_registered_host_and_preserves_project_metadata(store, tmp_path, monkeypatch):
    from factory import connections, work

    engine = Engine(store, tmp_path)
    connection = _connection(store, "github")
    with store.write() as conn:
        project, _ = work.project_for_repo(conn, connection, "sam/demo", "trunk")
    repos = AsyncMock(return_value=[{"full_name": "sam/demo", "default_branch": "trunk", "private": True}])
    monkeypatch.setattr(GitHubApp, "repos", repos)
    [found] = asyncio.run(connections.reachable(engine))
    assert found["project_id"] == project and found["private"] and found["main_branch"] == "trunk"
    repos.assert_awaited_once_with(42)
    monkeypatch.delitem(providers.CODE_HOSTS, "github")
    assert asyncio.run(connections.reachable(engine)) == []
    assert connections.one(engine, connection)["roles"] == ["ticket_source"]


def test_github_merge_requests_are_bound_to_the_approved_commit(store, tmp_path, monkeypatch):
    host = Engine(store, tmp_path).code_host(_connection(store, "github"))
    request = AsyncMock(return_value=httpx.Response(200, json={"merged": True, "sha": "merged"}))
    monkeypatch.setattr(host, "_call", request)
    assert asyncio.run(host.merge_if_at(Repo(1, "sam/demo", "main"), Change("17", ""), "approved")) == "merged"
    request.assert_awaited_once_with(
        "PUT", "/repos/sam/demo/pulls/17/merge", {"sha": "approved", "merge_method": "squash"}
    )


def test_only_github_recognises_its_workflow_permission_error(store, tmp_path):
    engine = Engine(store, tmp_path)
    host = engine.code_host(_connection(store, "github"))
    assert host.push_permission.matches("refusing to allow a GitHub App to create or update workflow")
    assert not host.push_permission.matches("could not reach the remote")
    assert engine.local_host.push_permission is None


def test_app_callback_refresh_and_removal_preserve_connection_contract(desk, monkeypatch):
    from factory.modules.github import api, runtime

    start = desk.http.post("/api/connections/github/start", json={"origin": "https://console.example"}).json()
    assert json.loads(start["manifest"])["redirect_url"] == "https://console.example/api/connections/github/callback"
    state = start["action"].split("?state=")[1]
    made = {"id": 1, "slug": "factory", "name": "Factory", "pem": "secret-key", "webhook_secret": "signed"}
    exchange = AsyncMock(return_value=made)
    monkeypatch.setattr(api, "exchange", exchange)
    installs = [{"id": 17, "account": {"login": "sam", "type": "User"}}]
    monkeypatch.setattr(GitHubApp, "as_app", AsyncMock(return_value=installs))
    monkeypatch.setattr(GitHubApp, "installed", AsyncMock(return_value=httpx.Response(200, json={"id": 42})))
    callback = "/api/connections/github/callback?code=123&state="
    bad = desk.http.get(callback + "invalid", follow_redirects=False)
    assert bad.status_code == 303 and "?error=" in bad.headers["location"]
    exchange.assert_not_awaited()
    good = desk.http.get(callback + state, follow_redirects=False)
    assert good.status_code == 303 and good.headers["location"] == "/setup/connections?created=1"
    response = desk.http.get("/api/connections")
    assert "secret-key" not in response.text and "signed" not in response.text
    link = next(item for item in response.json()["connections"] if item["kind"] == "github")
    assert link["details"]["account"] == "sam" and link["roles"] == ["code_host", "ticket_source"]
    key = link["id"]
    host = desk.engine.code_host(key)
    assert host.bot_email == "42+factory[bot]@users.noreply.github.com"
    assert desk.http.post(f"/api/connections/{key}/check").is_success
    assert desk.engine.code_host(key) is not host
    assert desk.http.delete(f"/api/connections/{key}").is_success
    assert key not in runtime(desk.engine).apps and key not in desk.engine._hosts
    with desk.store.read() as conn:
        assert not conn.execute("SELECT 1 FROM secrets WHERE name LIKE ?", (f"github:{key}:%",)).fetchone()


def test_github_uses_one_observation_for_outcomes_and_details(store, tmp_path, monkeypatch):
    host = Engine(store, tmp_path).code_host(_connection(store, "github"))
    run = {
        "name": "Build", "status": "completed", "conclusion": "success",
        "started_at": "2026-12-28T04:30:19Z", "completed_at": "2026-12-28T04:31:19Z",
        "id": 42, "app": {"slug": "github-actions"},
    }
    answers = [
        httpx.Response(200, json={"check_runs": [run]}),
        httpx.Response(200, json={"runner_name": "worker", "run_id": 80}),
        httpx.Response(200, json={"event": "push"}),
    ]
    request = AsyncMock(side_effect=answers)
    monkeypatch.setattr(host, "_call", request)
    [outcome], [detail] = asyncio.run(host.check_snapshot(Repo(1, "demo", "main"), "abc"))
    assert outcome["name"] == detail["name"] == "Build" and outcome["conclusion"] == detail["conclusion"]
    assert detail["started_at"] == run["started_at"] and detail["completed_at"] == run["completed_at"]
    assert detail["runner"] == "worker" and detail["commit"] == "abc" and detail["trigger"] == "push"
    assert sum("check-runs" in call.args[1] for call in request.await_args_list) == 1


def test_a_large_github_log_keeps_the_first_error_outside_the_rolling_tail(monkeypatch):
    from factory import check_failures
    from factory.modules.github import api as github

    text = "RuntimeError: Event loop is closed\n" + "progress\n" * 100 + "749 passed\ncleanup"
    monkeypatch.setattr(github, "LOG_KEPT", 250)
    monkeypatch.setattr(github, "TRANSPORT", httpx.MockTransport(lambda req: httpx.Response(200, text=text)))
    streamed = asyncio.run(github._log("https://logs.example.org/job/41"))
    for log in (streamed, github._bounded_log(text)):
        excerpt = check_failures.read(log)["output"]
        assert excerpt.startswith("RuntimeError: Event loop is closed") and excerpt.endswith("749 passed\ncleanup")


def test_github_verifies_branch_requirements_and_both_revisions_before_declaring_absence(store, tmp_path):
    host = Engine(store, tmp_path).code_host(_connection(store, "github"))
    repo = Repo(1, "sam/demo", "main")
    branch = {"commit": {"sha": "base"}, "protected": False}
    empty = {"total_count": 0, "check_suites": []}

    def replies(*data):
        host._call = AsyncMock(side_effect=[httpx.Response(200, json=item) for item in data])

    replies(branch, empty, empty)
    assert not asyncio.run(host.checks_expected(repo, "head", "base"))
    assert [call.args[1] for call in host._call.await_args_list] == [
        "/repos/sam/demo/branches/main",
        "/repos/sam/demo/commits/head/check-suites?per_page=1",
        "/repos/sam/demo/commits/base/check-suites?per_page=1",
    ]
    replies(branch, empty, {"total_count": 1, "check_suites": [{"status": "queued"}]})
    assert asyncio.run(host.checks_expected(repo, "head", "base"))
    replies(dict(branch, protected=True))
    assert asyncio.run(host.checks_expected(repo, "head", "base"))
    replies(dict(branch, protection={"required_status_checks": {"contexts": ["Lint", "Build"]}}))
    assert asyncio.run(host.missing_checks(repo, "base", {"Build"}))
    replies(branch)
    with pytest.raises(ValueError):
        asyncio.run(host.checks_expected(repo, "head", "newer"))
    replies(branch, {})
    with pytest.raises(KeyError):
        asyncio.run(host.checks_expected(repo, "head", "base"))


def test_github_does_not_pass_an_incomplete_list_of_checks(store, tmp_path):
    host = Engine(store, tmp_path).code_host(_connection(store, "github"))
    host._call = AsyncMock(return_value=httpx.Response(200, json={"total_count": 1, "check_runs": []}))
    with pytest.raises(ValueError, match="incomplete"):
        asyncio.run(host.check_snapshot(Repo(1, "sam/demo", "main"), "head"))
