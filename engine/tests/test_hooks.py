"""Incoming notifications: the public address, its checks, a delivery, and the timers' pace."""

import asyncio
import hashlib
import hmac
import json
import time

import httpx
import pytest
from fastapi.testclient import TestClient

from factory import auth, connections, hooks, intake, notify, settings, work
from factory.api import REQUEST_HEADER, create_app
from factory.auth import Refused
from factory.engine import Engine
from factory.modules.github import api as github
from factory.modules.github import hooks as github_hooks
from factory.modules.github import runtime
from factory.store import now

SECRET = "the secret GitHub signs with"
ADDRESS = "https://factory.example.com"
PASSWORD = "a long enough password"


class Reply:
    def __init__(self, data) -> None:
        self.data = data

    def json(self):
        return self.data


class GitHub:
    """A stand-in that has no issues, and counts how often it is asked for them."""

    bot_name = "factory[bot]"

    def __init__(self) -> None:
        self.asked = 0

    async def installed(self, installation_id, method, path, body=None):
        assert installation_id == 42
        return await self._call(method, path, body)

    async def _call(self, method: str, path: str, body: dict | None = None) -> Reply:
        self.asked += 1
        return Reply([])


class Factory:
    """An Engine with one GitHub connection and one repository on it, and the Console's routes around it."""

    def __init__(self, store, tmp_path) -> None:
        self.store, self.engine, self.github = store, Engine(store, tmp_path), GitHub()
        self.poked = 0
        self.engine.poke = self._poke
        with store.write() as conn:
            self.connection_id = conn.execute(
                "INSERT INTO connections (kind, role, label, settings, created_at) "
                "VALUES ('github', 'code_host', 'GitHub', ?, ?)",
                (json.dumps({"account": "sam", "slug": "factory-abc123", "installation_id": 42}), now()),
            ).lastrowid
            conn.execute(
                "INSERT INTO secrets (name, value, updated_at) VALUES (?, ?, ?)",
                (f"github:{self.connection_id}:webhook_secret", SECRET, now()),
            )
            self.project_id = work.add_project(conn, "Demo")
            self.repo_id = work.add_repo(conn, self.project_id, self.connection_id, "sam/demo", "main", issues=True)
        self.engine._hosts[self.connection_id] = self.github
        runtime(self.engine).apps[self.connection_id] = self.github
        self.site = create_app(store, engine=self.engine)
        self.web = TestClient(self.site, headers={REQUEST_HEADER: "1"})  # no sign-in: as the outside world

    def _poke(self) -> None:
        self.poked += 1

    def owner(self) -> TestClient:
        code = auth.issue_setup_code(self.store)
        claimed = self.web.post("/api/setup/claim", json={"code": code, "name": "Sam", "password": PASSWORD})
        assert claimed.status_code == 200, claimed.text
        return self.web

    def address(self, where: str | None = ADDRESS) -> None:
        with self.store.write() as conn:
            settings.change(conn, {"public_address": where}, "Sam", self.engine.adapters, set(notify.KINDS))
        self.engine.hooks.notified = None

    def deliver(self, event: str = "issues", secret: str = SECRET, repo: str = "sam/demo", path: str | None = None):
        body = json.dumps({"action": "opened", "repository": {"full_name": repo}}).encode()
        signature = "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
        headers = {"X-GitHub-Event": event, "X-Hub-Signature-256": signature, "Content-Type": "application/json"}
        return self.web.post(path or f"/hooks/github/{self.connection_id}", content=body, headers=headers)

    def connection(self) -> dict:
        with self.store.read() as conn:
            return dict(conn.execute("SELECT * FROM connections WHERE id = ?", (self.connection_id,)).fetchone())

    def checks(self, front: bool | None, host: bool | None, set_at: str = "2020-01-01T00:00:00Z") -> None:
        """Say how checks a and b came out, as `hooks` keeps them."""
        with self.store.write() as conn:
            data = hooks._kept(conn)
            data["front_door"] = hooks._line(front, "", now())
            data["hosts"][str(self.connection_id)] = {"set_at": set_at, "line": hooks._line(host, "", now())}
            hooks._keep(conn, data)
        self.engine.hooks.notified = None


@pytest.fixture
def factory(store, tmp_path) -> Factory:
    intake.problems.clear()
    return Factory(store, tmp_path)


# --- the address ----------------------------------------------------------------------------------


def test_the_address_must_be_https_and_nothing_but_an_address(factory):
    owner = factory.owner()
    for bad in (
        "http://factory.example.com",
        "factory.example.com",
        "https://sam:hunter2@factory.example.com",
        "https://factory.example.com/?next=1",
        "https://factory.example.com/#top",
        "https://",
    ):
        refused = owner.post("/api/public-address", json={"address": bad})
        assert refused.status_code == 400 and refused.json()["error"]["code"] == "bad_address", bad
        assert "hunter2" not in refused.text  # a refusal never repeats what may hold a password
    assert owner.get("/api/public-address").json()["address"] is None

    assert settings.checked_address("https://Factory.Example.com:443/") == ADDRESS
    assert settings.checked_address("https://factory.example.com/behind/") == f"{ADDRESS}/behind"
    assert settings.checked_address("  ") is None


def test_saving_the_address_checks_it_and_clearing_it_turns_notifications_off(factory):
    owner = factory.owner()
    factory.engine.transport = httpx.ASGITransport(app=factory.site)  # the public address leads back here

    saved = owner.post("/api/public-address", json={"address": f"{ADDRESS}/"}).json()

    assert saved["address"] == ADDRESS and saved["path"] == "/hooks/" and saved["public_url"] == f"{ADDRESS}/hooks/"
    assert saved["check"]["ok"] is True and saved["check"]["at"]
    [link] = saved["connections"]
    assert link["hook_url"] == f"{ADDRESS}/hooks/github/{factory.connection_id}"
    assert [check["key"] for check in link["checks"]] == ["address", "host", "arriving"]
    assert [check["ok"] for check in link["checks"]] == [True, None, None]  # GitHub was not told yet
    assert link["notifying"] is False and "every minute" in link["pace"]
    history = owner.get("/api/settings").json()["history"]
    assert history[0]["name"] == "public_address" and history[0]["to"] == ADDRESS and history[0]["by"] == "Sam"

    cleared = owner.post("/api/public-address", json={"address": None}).json()
    assert cleared["address"] is None and cleared["check"]["ok"] is None
    assert [check["ok"] for check in cleared["connections"][0]["checks"]] == [None, None, None]
    refused = owner.post("/api/public-address/check")
    assert refused.status_code == 409 and refused.json()["error"]["code"] == "no_public_address"


def _answers(status: int = 200, **more):
    return lambda request: httpx.Response(status, **more)


def _fails(problem: Exception):
    def handler(request: httpx.Request) -> httpx.Response:
        raise problem

    return handler


def _echo(request: httpx.Request) -> httpx.Response:
    return httpx.Response(200, json=json.loads(request.content))  # what any server could send back


@pytest.mark.parametrize(
    ("handler", "words"),
    [
        (_fails(httpx.ConnectError("[Errno -2] Name or service not known")), "does not resolve"),
        (_fails(httpx.ConnectError("[SSL: CERTIFICATE_VERIFY_FAILED] certificate verify failed")), "certificate"),
        (_fails(httpx.ConnectTimeout("")), "timed out"),
        (_fails(httpx.ConnectError("All connection attempts failed")), "Nothing accepted the connection"),
        (_answers(302, headers={"location": "https://login.example.net/sign-in"}), "A login page answered instead"),
        (_answers(200, html="<html><body>Sign in</body></html>"), "A login page answered instead"),
        (_answers(502), "status 502"),
        (_answers(200, json={"proof": "made up"}), "a different server"),
        (_echo, "a different server"),
    ],
)
def test_the_self_test_names_each_failure(factory, handler, words):
    factory.address()
    factory.engine.transport = httpx.MockTransport(handler)

    line = asyncio.run(hooks.self_test(factory.engine))

    assert line["ok"] is False and words in line["message"], line
    assert hooks.view(factory.engine)["check"]["message"] == line["message"]
    assert factory.engine.hooks.expected == {}  # the one-time value is forgotten either way


def test_the_self_test_passes_only_when_the_request_comes_back_in_here(factory):
    factory.address()
    factory.engine.transport = httpx.ASGITransport(app=factory.site)

    assert asyncio.run(hooks.self_test(factory.engine))["ok"] is True
    # The path the Engine calls answers nobody else: a value it never sent out finds nothing.
    assert factory.web.post("/hooks/self-test", json={"value": "guessed"}).status_code == 404


# --- a delivery -----------------------------------------------------------------------------------


def test_a_delivery_with_a_wrong_signature_is_refused_and_causes_no_look(factory, monkeypatch):
    refused = factory.deliver(secret="not the secret")
    unknown = factory.deliver(path="/hooks/github/999")
    other = factory.deliver(path=f"/hooks/jira/{factory.connection_id}")

    for answer in (refused, unknown, other):
        assert answer.status_code == 401 and answer.json() == refused.json()  # none says why
    assert factory.engine.hooks.pending == {} and factory.poked == 0
    assert factory.connection()["notified_at"] is None and factory.connection()["heard_at"] is None

    # Nothing else is reachable under the public path, and a body is never read past its limit.
    for path in ("/hooks", "/hooks/", "/hooks/index.html", "/hooks/github", "/hooks/self-test"):
        assert factory.web.get(path).status_code == 404, path
    monkeypatch.setattr(hooks, "MOST_BODY", 10)
    assert factory.deliver().status_code == 413


def test_a_signed_delivery_is_recorded_and_makes_the_timers_look_due(factory, monkeypatch):
    # While the deliveries arrive, no look they ask for comes due, however slow this computer is:
    # one that did would make the timer due before this test says it should be.
    monkeypatch.setattr(hooks, "SETTLE", 3600.0)
    monkeypatch.setattr(hooks, "AT_MOST", 3600.0)
    asyncio.run(intake.poll(factory.engine))  # the timer's own read: the next is a minute away
    asked = factory.github.asked

    accepted = factory.deliver("issues")

    assert accepted.status_code == 202
    link = factory.connection()
    assert link["notified_at"] and link["heard_at"] == link["notified_at"]
    assert list(factory.engine.hooks.pending) == [("tickets", factory.repo_id)]

    for _ in range(100):  # a burst about one thing asks for one look
        assert factory.deliver("issue_comment").status_code == 202
    assert factory.deliver("star").status_code == 202  # an event the factory does not know is taken and ignored
    assert factory.deliver("issues", repo="someone/else").status_code == 202  # ...and so is another repository
    assert list(factory.engine.hooks.pending) == [("tickets", factory.repo_id)]
    assert factory.deliver("workflow_run").status_code == 202
    assert set(factory.engine.hooks.pending) == {
        ("tickets", factory.repo_id), ("changes", 0), ("after_merge", factory.repo_id),
    }

    async def look() -> None:
        assert factory.github.asked == asked  # nothing was asked of GitHub by the delivery itself
        await intake.poll(factory.engine)
        assert factory.github.asked == asked  # ...and the timer is not due
        monkeypatch.setattr(hooks, "SETTLE", 0.01)  # from here a look comes a moment after it is asked for
        hooks._ask(factory.engine, ("tickets", factory.repo_id))
        await asyncio.sleep(0.1)
        assert factory.poked >= 1  # the loop is woken, and its own read of the repository's issues is due now
        await intake.poll(factory.engine)

    asyncio.run(look())
    assert factory.github.asked > asked


def test_the_timers_slow_only_while_notifications_arrive_and_the_checks_pass(factory):
    engine, link = factory.engine, factory.connection_id

    def asked_two_minutes_ago() -> bool:
        """Whether the timer reads the repository's issues again, two minutes after it last did."""
        intake._memory(engine).asked[factory.repo_id] = time.monotonic() - 120
        before = factory.github.asked
        asyncio.run(intake.poll(engine))
        return factory.github.asked > before

    assert asked_two_minutes_ago()  # no public address: as it always was
    factory.address()
    factory.checks(front=True, host=True)
    assert not hooks.slow(engine, link) and asked_two_minutes_ago()  # the checks pass, but nothing has arrived

    assert factory.deliver().status_code == 202
    assert hooks.slow(engine, link) and not asked_two_minutes_ago()  # notified: the timer asks less often
    seen = connections.one(engine, link)
    assert seen["notifying"] is True and seen["notified_at"] and "issues every 10 minutes" in seen["pace"]
    with engine.store.read() as conn:
        assert hooks.reachable(conn)

    factory.checks(front=True, host=False)  # GitHub's newest delivery did not get through
    assert not hooks.slow(engine, link) and asked_two_minutes_ago()
    factory.checks(front=False, host=True)  # the address no longer leads here
    assert asked_two_minutes_ago()
    with engine.store.read() as conn:
        assert not hooks.reachable(conn)
    factory.checks(front=True, host=True)
    assert not asked_two_minutes_ago()
    factory.address(None)  # cleared: back to the usual pace
    assert asked_two_minutes_ago() and connections.one(engine, link)["notifying"] is False


# --- what GitHub got back -------------------------------------------------------------------------


def test_check_b_reads_githubs_own_record_and_says_what_to_tick(factory):
    want = f"{ADDRESS}/hooks/github/{factory.connection_id}"
    set_at = "2026-12-20T09:00:00Z"

    def line(events, deliveries) -> dict:
        found = [github_hooks.delivery(one, set_at) for one in deliveries]
        return github_hooks.judge({"url": want, "on_app": want, "events": events, "deliveries": found}, want)

    def sent(code: int, at: str = "2026-12-20T10:00:00Z", status: str = "OK") -> dict:
        return {"id": 7, "delivered_at": at, "event": "issues", "action": None, "status_code": code, "status": status}

    everything = list(github.EVENTS)
    assert github_hooks.judge({}, want)["ok"] is None  # the address is not on the App yet

    unticked = line(["issues"], [])
    assert unticked["ok"] is False and "tick Active under Webhook" in unticked["message"]
    assert "Issue comment, Pull request, Check run, Check suite, Workflow run and Push" in unticked["message"]

    assert line(everything, [])["ok"] is None  # nothing sent yet: the first real event will show
    assert line(everything, [sent(202, at="2026-12-20T08:00:00Z")])["ok"] is None  # sent before the address was set
    assert line(everything, [sent(202)])["ok"] is True
    walled = line(everything, [sent(403, status="Invalid HTTP Response: 403"), sent(202, at="2026-12-20T09:30:00Z")])
    assert walled["ok"] is False and "GitHub got 403 back" in walled["message"]
    silent = line(everything, [sent(0, status="timed out")])
    assert silent["ok"] is False and "timed out" in silent["message"]

    with pytest.raises(Refused) as refused:  # with no address there is nothing to set on the App
        asyncio.run(hooks.set_up(factory.engine, factory.connection_id))
    assert refused.value.code == "no_public_address"


def test_a_new_github_app_is_described_with_events_only_when_there_is_an_address_to_send_them_to():
    private = github.manifest("http://factory.internal:8080", "factory-abc123")
    assert private["default_events"] == [] and "hook_attributes" not in private  # the description known to work

    public = github.manifest("http://factory.internal:8080", "factory-abc123", f"{ADDRESS}/hooks/github/0")
    assert public["default_events"] == list(github.EVENTS)
    assert public["hook_attributes"] == {"url": f"{ADDRESS}/hooks/github/0", "active": True}

    plain = github.manifest("http://factory.internal:8080", "factory-abc123", events=False)
    assert plain["default_events"] == [] and "hook_attributes" not in plain
    # GitHub's own example of a signed delivery, from its documentation.
    signed = {"x-hub-signature-256": "sha256=757107ea0eb2509fc211221cce984b8a37570b6d7586c22c46f4379c8b043e17"}
    assert github.Notifications.verified(signed, b"Hello, World!", "It's a Secret to Everybody")
    assert not github.Notifications.verified(signed, b"Hello, World?", "It's a Secret to Everybody")


def test_hook_setup_and_redelivery_use_the_connections_app_and_saved_secret(factory, monkeypatch):
    from unittest.mock import AsyncMock

    owner = factory.owner()
    factory.address()
    key = factory.connection_id
    url = f"{ADDRESS}/hooks/github/{key}"
    app = github.GitHubApp(1, "unused")
    app.set_hook = AsyncMock()
    app.hook = AsyncMock(return_value={"url": url})
    app.about = AsyncMock(return_value={"events": list(github.EVENTS), "slug": "factory-abc123"})
    delivery = {"id": 9, "event": "push", "delivered_at": "2099-01-01T00:00:00Z", "status_code": 200}
    app.deliveries = AsyncMock(return_value=[delivery])
    app.redeliver = AsyncMock()
    monkeypatch.setattr(github_hooks.connection, "github_app", lambda engine, connection_id: (app, {}))
    route = f"/api/connections/{key}/notifications"
    response = owner.post(route)
    assert response.is_success and SECRET not in response.text
    app.set_hook.assert_awaited_once_with(url, SECRET)
    [link] = response.json()["connections"]
    assert link["events"]["missing"] == [] and link["checks"][1]["ok"] is True
    assert link["settings_url"] == "https://github.com/settings/apps/factory-abc123"
    assert owner.post(f"{route}/redeliver").is_success
    app.redeliver.assert_awaited_once_with(9)
    with factory.store.read() as conn:
        writes = conn.execute("SELECT state, payload FROM outbox WHERE kind IN ('set_hook', 'redeliver')").fetchall()
    assert len(writes) == 2 and all(row["state"] == "sent" and SECRET not in row["payload"] for row in writes)
