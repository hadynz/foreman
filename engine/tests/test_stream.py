"""Hints: the Engine telling open pages that something changed, as server-sent events."""

import asyncio
import json
import sqlite3
import time

import pytest
from fastapi.testclient import TestClient

from factory import auth, stream, work
from factory.api import COOKIE, REQUEST_HEADER, create_app
from factory.engine import Engine
from factory.store import now

PASSWORD = "a long enough password"


class Page:
    """A browser page with the stream open: it reads the Engine's own answer, as a server would pass it on."""

    def __init__(self, web, cookie: str, last: int | None = None) -> None:
        self.sent: list[dict] = []
        self.asked, self.gone = False, asyncio.Event()
        headers = [(b"host", b"testserver"), (b"cookie", f"{COOKIE}={cookie}".encode())]
        if last is not None:
            headers.append((b"last-event-id", str(last).encode()))
        scope = {
            "type": "http",
            "asgi": {"version": "3.0", "spec_version": "2.3"},
            "http_version": "1.1",
            "method": "GET",
            "scheme": "http",
            "path": "/api/stream",
            "raw_path": b"/api/stream",
            "query_string": b"",
            "root_path": "",
            "headers": headers,
            "client": ("127.0.0.1", 50000),
            "server": ("testserver", 80),
        }
        self.task = asyncio.create_task(web(scope, self._receive, self._send))

    async def _receive(self) -> dict:
        if not self.asked:
            self.asked = True
            return {"type": "http.request", "body": b"", "more_body": False}
        await self.gone.wait()  # as a server does: nothing more until the browser goes away
        return {"type": "http.disconnect"}

    async def _send(self, message: dict) -> None:
        self.sent.append(message)

    @property
    def text(self) -> str:
        return b"".join(m.get("body", b"") for m in self.sent if m["type"] == "http.response.body").decode()

    @property
    def hints(self) -> list[dict]:
        lines = [line for line in self.text.splitlines() if line.startswith("data: ")]
        return [json.loads(line.removeprefix("data: ")) for line in lines]

    async def until(self, enough) -> list[dict]:
        for _ in range(200):
            if enough(self.hints):
                return self.hints
            await asyncio.sleep(0.01)
        raise AssertionError(f"the stream never sent what was waited for: {self.text!r}")

    async def close(self) -> None:
        """The browser goes away."""
        self.gone.set()
        await asyncio.wait_for(self.task, 2)


def _factory(store, tmp_path):
    """An Engine, its routes, and the cookie of a signed-in owner."""
    engine = Engine(store, tmp_path)
    web = create_app(store, engine=engine)
    client = TestClient(web, headers={REQUEST_HEADER: "1"})
    code = auth.issue_setup_code(store)
    assert client.post("/api/setup/claim", json={"code": code, "name": "Sam", "password": PASSWORD}).status_code == 200
    with store.write() as conn:
        link = conn.execute(
            "INSERT INTO connections (kind, role, label, created_at) VALUES ('local', 'code_host', 'Here', ?)", (now(),)
        ).lastrowid
        [project_id] = work.add_repos(conn, link, [{"name": "demo", "main_branch": "main"}])
        ticket_id = work.add_ticket(conn, project_id, "Add a line", "Add one line.", "", "Sam", False)
    return engine, web, client.cookies[COOKIE], ticket_id


def _named(hints: list[dict]) -> list[tuple[str, int | None]]:
    return [(hint["topic"], hint["id"]) for hint in hints]


def test_every_table_of_the_store_says_which_topics_it_is_shown_from(store):
    with store.read() as conn:
        tables = {row["name"] for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    tables = {name for name in tables if not name.startswith("sqlite_")}

    assert tables - set(stream.TOPICS) == set(), "a new table must say which topics it is shown from"
    assert {topic for topics in stream.TOPICS.values() for topic in topics} == set(stream.MEANING)


@pytest.mark.parametrize("table", ["changes", "builds", "image_builds"])
def test_check_activity_hint(table):
    hints = stream.hints_of(frozenset({table}), frozenset())
    assert {("tickets", None), ("ticket", None)} <= hints
    named = stream.hints_of(frozenset({table}), frozenset({("ticket", 7)}))
    assert {("tickets", None), ("ticket", 7)} <= named
    assert ("ticket", None) not in named


def test_the_stream_needs_a_signed_in_owner(client):
    assert client.get("/api/stream").status_code == 401


def test_a_ticket_moving_sends_a_hint_and_a_reconnect_gets_what_it_missed(store, tmp_path, monkeypatch):
    monkeypatch.setattr(stream, "GAP", 0.0)
    engine, web, cookie, ticket_id = _factory(store, tmp_path)

    async def scenario() -> None:
        page = Page(web, cookie)
        assert _named(await page.until(lambda hints: hints)) == [("hello", None)]  # nothing to load yet
        start = page.sent[0]
        assert start["status"] == 200 and (b"cache-control", b"no-cache") in start["headers"]
        assert (b"x-accel-buffering", b"no") in start["headers"] and page.text.startswith("retry: ")

        with store.write() as conn:
            work.set_state(conn, ticket_id, "ready", "Sam")
        hints = await page.until(lambda hints: len(hints) >= 4)
        assert set(_named(hints[1:])) == {("ticket", ticket_id), ("tickets", None), ("overview", None)}
        numbers = [hint["n"] for hint in hints]
        assert numbers == sorted(numbers) and len(set(numbers[1:])) == 3  # every hint's number only grows
        assert f"id: {numbers[-1]}\n" in page.text  # the number is the event's id, which a browser sends back

        with pytest.raises(sqlite3.OperationalError), store.write() as conn:  # one that fails sends nothing
            work.set_state(conn, ticket_id, "working")
            conn.execute("INSERT INTO no_such_table VALUES (1)")
        await asyncio.sleep(0.05)
        assert len(page.hints) == 4

        await page.close()  # the browser went away: its place is freed at once
        assert engine.hints.listeners == []

        with store.write() as conn:  # ...and something happens while it is away
            work.comment(conn, ticket_id, "owner", "Sam", "Hello")
        await asyncio.sleep(0.05)
        back = Page(web, cookie, last=numbers[-1])
        missed = await back.until(lambda hints: hints)
        assert _named(missed) == [("ticket", ticket_id)] or set(_named(missed)) == {
            ("ticket", ticket_id), ("tickets", None), ("overview", None),
        }
        assert all(hint["n"] > numbers[-1] for hint in missed)
        await back.close()

        # A number from before this Engine started, or too far back to know: load everything again.
        for last in (5, numbers[0] - 1):
            old = Page(web, cookie, last=last)
            assert _named(await old.until(lambda hints: hints)) == [("all", None)]
            await old.close()

    asyncio.run(scenario())


def test_a_busy_session_sends_one_hint_at_once_and_one_more_a_moment_later(monkeypatch):
    monkeypatch.setattr(stream, "GAP", 0.2)
    hub = stream.Hub()

    async def scenario() -> None:
        hub.join(1)  # a page is listening
        for _ in range(50):
            hub.wrote(frozenset({"session_events"}), frozenset({("session", 7)}))
        await asyncio.sleep(0.05)
        assert [kept[1:] for kept in hub.kept] == [("session", 7)]
        await asyncio.sleep(0.3)
        assert [kept[1:] for kept in hub.kept] == [("session", 7), ("session", 7)]

    asyncio.run(scenario())
    assert stream.hints_of(frozenset({"session_events"}), frozenset()) == {("session", None)}  # nobody said which


def test_a_quiet_stream_is_kept_open_and_shutting_down_ends_it(store, tmp_path, monkeypatch):
    monkeypatch.setattr(stream, "HEARTBEAT", 0.05)
    monkeypatch.setattr(stream, "MOST_PER_OWNER", 2)
    engine, web, cookie, _ = _factory(store, tmp_path)

    async def scenario() -> None:
        pages = [Page(web, cookie) for _ in range(2)]
        for page in pages:
            await page.until(lambda hints: hints)
        await asyncio.sleep(0.15)
        assert ": still here\n\n" in pages[0].text  # a comment, so nothing between closes a quiet stream

        third = Page(web, cookie)  # one owner's oldest stream gives way to a new one
        await third.until(lambda hints: hints)
        ended, open_still = await asyncio.wait([page.task for page in pages], timeout=2, return_when="FIRST_COMPLETED")
        assert len(ended) == 1 and len(engine.hints.listeners) == 2

        engine.hints.close()  # the Engine is shutting down: nothing waits on an open stream
        await asyncio.wait_for(asyncio.gather(*open_still, third.task), 2)
        assert third.sent[-1] == {"type": "http.response.body", "body": b"", "more_body": False}
        assert engine.hints.listeners == []

    asyncio.run(scenario())


def test_a_real_server_sends_hints_and_notices_a_closed_browser(live):
    """Over a real connection, behind the rule every request passes through: the browser going
    away is noticed without waiting for the next thing to send."""
    with live.http.stream("GET", "/api/stream") as answer:
        assert answer.status_code == 200 and answer.headers["content-type"].startswith("text/event-stream")
        lines = answer.iter_lines()
        assert '"topic":"hello"' in next(line for line in lines if line.startswith("data: "))
        assert len(live.engine.hints.listeners) == 1

        live.project("Demo")  # something changes while the page is open

        assert '"topic":"projects"' in next(line for line in lines if "projects" in line)
    deadline = time.monotonic() + 3
    while live.engine.hints.listeners and time.monotonic() < deadline:
        time.sleep(0.02)
    assert live.engine.hints.listeners == []
