"""Evidence on the change: what the Engine writes into a change's text, and how a picture gets to
GitHub. Nothing here reaches GitHub: the App is a stand-in that answers from memory, and every
request to GitHub's own addresses goes to a stand-in transport."""

import asyncio
import base64
import json

import httpx
import pytest
from fastapi.testclient import TestClient

from factory import auth, connections, evidence, outbox, sessions, work
from factory.api import REQUEST_HEADER, create_app
from factory.auth import Refused
from factory.engine import Engine
from factory.modules.github import api as github
from factory.modules.github import connection
from factory.modules.github.api import GitHubCodeHost
from factory.store import now

TOKEN = "ghp_" + "t" * 36  # the owner's personal access token, for uploads only
BODY = "Adds a settings page.\n\n## Evidence\n\n**Done.** The page saves.\n\n## Notes\n\nNothing else changed."
PICTURE = "https://github.com/user-attachments/assets/"


class Reply:
    def __init__(self, data) -> None:
        self.data = data

    def json(self):
        return self.data


class App:
    """The factory's GitHub App, standing in: its token, and what it was asked through GitHub's API."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, str, dict | None]] = []

    async def token(self, installation_id: int) -> str:
        return "ghs_the_apps_own"

    async def installed(self, installation_id: int, method: str, path: str, body: dict | None = None) -> Reply:
        self.calls.append((method, path, body))
        if (method, path) == ("GET", "/repos/sam/demo"):
            return Reply({"id": 4242})
        if (method, path) == ("POST", "/repos/sam/demo/pulls"):
            return Reply({"number": 7, "html_url": "https://github.com/sam/demo/pull/7"})
        if (method, path) == ("PATCH", "/repos/sam/demo/pulls/7"):
            return Reply({})
        raise AssertionError(f"not a call the factory should make: {method} {path}")

    def texts(self) -> list[str]:
        """Each text a change was opened or updated with, in order."""
        return [body["body"] for method, path, body in self.calls if "/pulls" in path and method != "GET"]


class Factory:
    """An Engine with one GitHub connection, one repository on it and one ticket, and the Console's routes."""

    def __init__(self, store, tmp_path, monkeypatch) -> None:
        self.store, self.engine, self.app = store, Engine(store, tmp_path), App()
        self.uploads: list[httpx.Request] = []
        self.taken = 0  # how many uploads GitHub took: each gets the next address
        self.takes = {TOKEN}  # the tokens GitHub takes an upload from: never an App's, today
        self.down = False
        with store.write() as conn:
            self.connection_id = conn.execute(
                "INSERT INTO connections (kind, role, label, settings, created_at) "
                "VALUES ('github', 'code_host', 'GitHub', ?, ?)",
                (json.dumps({"account": "sam", "slug": "factory-abc123"}), now()),
            ).lastrowid
            project_id = work.add_project(conn, "Demo")
            self.repo_id = work.add_repo(conn, project_id, self.connection_id, "sam/demo", "main")
            self.ticket_id = work.add_ticket(conn, project_id, "A settings page", "Make it so.", "", "sam", True)
            self.key = conn.execute("SELECT key FROM tickets WHERE id = ?", (self.ticket_id,)).fetchone()["key"]
        self.engine._hosts[self.connection_id] = GitHubCodeHost(self.app, 99, "factory[bot]", "bot@example.invalid")
        monkeypatch.setattr(github, "TRANSPORT", httpx.MockTransport(self._github))
        self.web = TestClient(create_app(store, engine=self.engine), headers={REQUEST_HEADER: "1"})
        claim = {"code": auth.issue_setup_code(store), "name": "Sam", "password": "a long enough password"}
        assert self.web.post("/api/setup/claim", json=claim).status_code == 200

    def _github(self, request: httpx.Request) -> httpx.Response:
        if self.down:
            raise httpx.ConnectError("no route to GitHub")
        if request.url.host == "uploads.github.com" and request.url.path == "/user-attachments/assets":
            self.uploads.append(request)
            if request.headers["authorization"].removeprefix("token ") not in self.takes:
                return httpx.Response(404, json={"message": "Not Found"})  # what GitHub answers an App
            self.taken += 1
            return httpx.Response(201, json={"url": f"{PICTURE}{self.taken}"})
        if request.url.host == "api.github.com" and request.url.path == "/user":
            if request.headers["authorization"] == f"Bearer {TOKEN}":
                return httpx.Response(200, json={"login": "sam"})
            return httpx.Response(401, json={"message": "Bad credentials"})
        raise AssertionError(f"not a request the factory should make: {request.method} {request.url}")

    def attach(self, name: str, caption: str, data: bytes = b"\x89PNG a picture") -> None:
        session = {"ticket_id": self.ticket_id, "id": None}
        sessions.add_evidence(self.engine, session, name, caption, base64.b64encode(data).decode())

    def open(self) -> None:
        write = {"ticket_id": self.ticket_id, "repo_id": self.repo_id, "branch": "factory/1-settings"}
        asyncio.run(self.engine._open_change(write | {"title": "A settings page", "body": BODY, "commit": "abc"}))

    def send(self) -> None:
        asyncio.run(outbox.send_due(self.store, self.engine.handlers))

    def upload(self) -> dict:
        return connections.one(self.engine, self.connection_id)["evidence_upload"]

    def by(self) -> list[str]:
        """Which sign-in each upload was tried with, in order, since last asked."""
        tried = ["app" if "ghs_" in request.headers["authorization"] else "token" for request in self.uploads]
        self.uploads.clear()
        return tried


@pytest.fixture
def factory(store, tmp_path, monkeypatch) -> Factory:
    return Factory(store, tmp_path, monkeypatch)


def item(name: str, caption: str, media_type: str = "image/png", host_url: str | None = None) -> dict:
    return {"name": name, "caption": caption, "media_type": media_type, "host_url": host_url}


# --- the text ---------------------------------------------------------------------------------------


def test_the_evidence_section_lists_each_piece_with_its_caption_and_the_picture_where_there_is_one():
    shown = evidence.listed(
        [
            item("after.png", "The page,\nsaved.", host_url=f"{PICTURE}1"),
            item("flow.webm", "Saving.", "video/webm", f"{PICTURE}2"),
        ]
    )
    assert shown.splitlines() == [
        evidence.START,
        "### Attached to the ticket",
        "",
        "**1. `after.png`** The page, saved.",
        "",
        f"![after.png]({PICTURE}1)",
        "",
        "**2. `flow.webm`** Saving.",
        "",
        f"{PICTURE}2",  # a recording: its address alone in a paragraph is what GitHub shows as a player
        evidence.END,
    ]

    # Nothing uploaded: every piece is still listed, and the reader is told where the pictures are.
    kept = evidence.listed([item("after.png", "The page."), item("tests.txt", "", "text/plain")])
    assert "**1. `after.png`** The page." in kept and "**2. `tests.txt`** No caption." in kept
    assert "*These are not shown here: they are on the ticket in the Console.*" in kept and "![" not in kept
    # ...by the ticket's key, and never by a link: where the Console is, is the install's own.
    named = evidence.listed([item("after.png", "The page.")], "T-12")
    assert "*These are not shown here: they are on ticket T-12 in the Console.*" in named
    assert "http" not in named and "](" not in named
    # Some shown and some not, such as a text file of output, which a code host is never sent.
    some = evidence.listed([item("after.png", "", host_url=f"{PICTURE}1"), item("tests.txt", "Output.", "text/plain")])
    assert f"![after.png]({PICTURE}1)" in some and "*What is not shown here is on the ticket in the Console.*" in some
    assert evidence.listed([]) == ""
    assert evidence.listed([item("a]b[c.png", "", host_url="u")]).count("![a\\]b\\[c.png](u)") == 1


def test_the_rest_of_a_changes_text_is_kept_as_it_is():
    part = evidence.listed([item("after.png", "The page.")])

    placed = evidence.placed(BODY, part)
    # Inside the section the agent wrote, at its end, before whatever follows it.
    assert placed.startswith("Adds a settings page.\n\n## Evidence\n\n**Done.** The page saves.\n\n" + evidence.START)
    assert placed.endswith(evidence.END + "\n\n## Notes\n\nNothing else changed.") and placed.count("## Evidence") == 1
    assert placed.replace("\n\n" + part, "") == BODY  # nothing else moved
    assert evidence.placed(placed, part) == placed  # written again, it is the same text
    assert evidence.placed(placed, "") == BODY  # the evidence is gone: so is the part
    # A text with no such heading gets one, at its end.
    assert evidence.placed("Fixes the header.", part) == f"Fixes the header.\n\n## Evidence\n\n{part}"
    assert evidence.placed("Fixes the header.", "") == "Fixes the header."


# --- the uploads --------------------------------------------------------------------------------------


def test_a_picture_is_uploaded_with_the_github_apps_sign_in_first_and_the_upload_token_second(factory):
    asyncio.run(connections.set_upload_token(factory.engine, factory.connection_id, TOKEN))
    factory.attach("after.png", "The page, saved.", b"\x89PNG the page")
    factory.attach("flow.webm", "Saving.", b"\x1a\x45 a recording")
    factory.attach("tests.txt", "The checks' output.", b"12 passed")

    factory.open()

    first = factory.uploads[0]
    asked = dict(first.url.params)
    assert asked == {"name": "after.png", "content_type": "image/png", "repository_id": "4242"}
    assert first.method == "POST" and first.content == b"\x89PNG the page"
    assert first.headers["content-type"] == "application/octet-stream" and first.headers["content-length"] == "13"
    assert first.headers["accept"] == "application/vnd.github+json"
    # The App's own sign-in first, then the token. Refused once, the App is not asked again in that pass.
    assert factory.by() == ["app", "token", "token"]
    [text] = factory.app.texts()
    assert f"**1. `after.png`** The page, saved.\n\n![after.png]({PICTURE}1)" in text
    assert f"**2. `flow.webm`** Saving.\n\n{PICTURE}2\n" in text
    assert "**3. `tests.txt`** The checks' output." in text  # a text file is listed, and never uploaded
    assert f"*What is not shown here is on ticket {factory.key} in the Console.*" in text
    assert text.startswith("Adds a settings page.") and text.endswith("## Notes\n\nNothing else changed.")
    with factory.store.read() as conn:  # the store keeps the agent's own words, without the factory's part
        assert conn.execute("SELECT body FROM changes").fetchone()["body"] == BODY
    said = factory.upload()
    assert said["ok"] is True and said["message"] == "The last picture was uploaded with the upload token."
    assert said["token_set"] is True and said["at"]

    factory.attach("later.png", "After the owner's comment.")  # evidence added once the change is open
    factory.send()
    assert factory.by() == ["app", "token"]  # only the new one is uploaded, and the App is asked first again
    assert len(factory.app.texts()) == 2 and factory.app.calls[-1][:2] == ("PATCH", "/repos/sam/demo/pulls/7")
    again = factory.app.texts()[1]
    assert f"**4. `later.png`** After the owner's comment.\n\n![later.png]({PICTURE}3)" in again
    assert f"![after.png]({PICTURE}1)" in again and again.count("### Attached to the ticket") == 1

    factory.takes.add("ghs_the_apps_own")  # the day GitHub takes an App: nothing has to be set
    factory.attach("at-last.png", "With the App.")
    factory.send()
    assert factory.by() == ["app"] and factory.upload()["message"].endswith("with the App's own sign-in.")
    # Nothing was ever stored in the repository: its id was read, a change opened, and its text sent.
    assert {(method, path) for method, path, _ in factory.app.calls} == {
        ("GET", "/repos/sam/demo"),
        ("POST", "/repos/sam/demo/pulls"),
        ("PATCH", "/repos/sam/demo/pulls/7"),
    }


def test_with_no_upload_token_the_change_still_opens_and_says_where_the_pictures_are(factory):
    factory.attach("after.png", "The page, saved.")
    factory.attach("flow.webm", "Saving.")

    factory.open()  # GitHub refuses the App, and there is no token: the change is opened all the same

    assert factory.by() == ["app"]  # what refused the first would refuse the second: left for the next pass
    [text] = factory.app.texts()
    assert "**1. `after.png`** The page, saved." in text and "**2. `flow.webm`** Saving." in text
    assert f"*These are not shown here: they are on ticket {factory.key} in the Console.*" in text
    assert PICTURE not in text
    with factory.store.read() as conn:
        assert conn.execute("SELECT host_number, url FROM changes").fetchone()["host_number"] == "7"
    said = factory.upload()
    assert said["token_set"] is False and said["ok"] is False and said["at"]
    assert "GitHub answered 404" in said["message"] and "no upload token is set" in said["message"]

    # The owner uses the Console. Where they look at it from is never kept, and never reaches a change's text.
    wrote: list[frozenset[str]] = []
    inner = factory.store.on_write
    factory.store.on_write = lambda tables, named: (wrote.append(tables), inner(tables, named))
    there = {"Origin": "http://testserver"}
    changed = factory.web.post("/api/settings", json={"browser_memory_mb": 2048}, headers=there)
    assert changed.status_code == 200
    with factory.store.read() as conn:
        assert not conn.execute("SELECT 1 FROM meta WHERE value LIKE '%testserver%'").fetchone()

    # The owner gives the connection a token. A wrong one is refused, and nothing is kept.
    route = f"/api/connections/{factory.connection_id}/evidence-token"
    wrong = factory.web.post(route, json={"token": "ghp_" + "w" * 36})
    assert wrong.status_code == 400 and wrong.json()["error"]["code"] == "bad_token"
    assert factory.upload()["token_set"] is False
    wrote.clear()
    given = factory.web.post(route, json={"token": TOKEN})
    assert given.status_code == 200 and TOKEN not in given.text  # never shown back
    kept = given.json()["connection"]["evidence_upload"]
    assert kept["token_set"] is True and kept["ok"] is None  # none tried with it yet
    assert kept["message"] == given.json()["message"] == f"GitHub accepts the token, as sam. {connection.NOT_CHECKED}"
    assert any("connections" in tables for tables in wrote)  # a page showing the connection is told
    assert TOKEN not in factory.web.get("/api/connections").text

    factory.send()  # the change that waited for a token gets its pictures by itself
    assert factory.by() == ["app", "token", "token"]
    text = factory.app.texts()[-1]
    assert f"![after.png]({PICTURE}1)" in text and f"\n{PICTURE}2\n" in text and "not shown here" not in text
    assert factory.upload()["ok"] is True

    gone = factory.web.delete(route).json()["connection"]["evidence_upload"]
    assert gone == {"token_set": False, "ok": None, "message": None, "at": None}
    with factory.store.read() as conn:
        assert conn.execute("SELECT count(*) FROM secrets WHERE name LIKE '%evidence_token'").fetchone()[0] == 0
    factory.attach("later.png", "Later.")
    factory.send()
    text = factory.app.texts()[-1]  # no token again: the new one is listed, and the ticket named by its key
    assert f"![after.png]({PICTURE}1)" in text and "**3. `later.png`** Later." in text
    assert f"*What is not shown here is on ticket {factory.key} in the Console.*" in text
    for sent in factory.app.texts():  # nothing of the install is in any text GitHub was sent
        assert "testserver" not in sent and "/tickets/" not in sent


def test_an_upload_that_fails_never_holds_a_change_up(factory):
    asyncio.run(connections.set_upload_token(factory.engine, factory.connection_id, TOKEN))
    factory.attach("after.png", "The page, saved.")
    factory.takes.clear()  # the token's account may not push to the repository: GitHub says 404 to it too

    factory.open()

    assert factory.by() == ["app", "token"] and len(factory.app.texts()) == 1
    said = factory.upload()
    assert said["ok"] is False and said["message"].startswith("GitHub refused the App's own sign-in (GitHub answered")
    assert "the upload token (GitHub answered 404" in said["message"]
    assert "needs push access to sam/demo" in said["message"]

    factory.down = True  # GitHub's upload address cannot be reached at all
    factory.attach("later.png", "Later.")
    factory.send()
    assert len(factory.app.texts()) == 2 and "**2. `later.png`** Later." in factory.app.texts()[1]
    with factory.store.read() as conn:
        assert conn.execute("SELECT state FROM outbox WHERE kind = 'change_text'").fetchone()["state"] == "sent"
        assert conn.execute("SELECT count(*) FROM evidence WHERE host_url IS NOT NULL").fetchone()[0] == 0

    with factory.store.write() as conn:  # only a GitHub connection has an upload token
        other = conn.execute(
            "INSERT INTO connections (kind, role, label, created_at) VALUES ('local', 'code_host', 'Here', ?)",
            (now(),),
        ).lastrowid
    for refused in (
        lambda: connections.clear_upload_token(factory.engine, other),
        lambda: asyncio.run(connections.set_upload_token(factory.engine, other, TOKEN)),
    ):
        with pytest.raises(Refused) as said:
            refused()
        assert said.value.code == "not_github"
    assert "evidence_upload" not in connections.one(factory.engine, other)


@pytest.mark.parametrize("cross_repo", [False, True])
def test_github_links_the_tickets_issue_on_open_and_on_evidence_updates(factory, cross_repo):
    with factory.store.write() as conn:
        issue_repo = factory.repo_id
        if cross_repo:
            project = work.add_project(conn, "Tracker")
            issue_repo = work.add_repo(conn, project, factory.connection_id, "sam/tracker", "main")
        conn.execute("UPDATE tickets SET repo_id = ?, issue = 251 WHERE id = ?", (issue_repo, factory.ticket_id))

    factory.open()
    factory.attach("proof.txt", "The checks passed.", b"passed")
    factory.send()

    first, updated = factory.app.texts()
    line = "Closes sam/tracker#251" if cross_repo else "Closes #251"
    assert first.splitlines().count(line) == updated.splitlines().count(line) == 1
    assert "proof.txt" in updated and BODY in first
    with factory.store.read() as conn:
        assert conn.execute("SELECT body FROM changes").fetchone()["body"] == BODY


def test_the_issue_number_can_arrive_while_the_pull_request_is_opening(factory, monkeypatch):
    host = factory.engine.code_host(factory.connection_id)
    open_change = host.open_change

    async def opening(*args):
        with factory.store.write() as conn:
            conn.execute("UPDATE tickets SET issue = 251 WHERE id = ?", (factory.ticket_id,))
        return await open_change(*args)

    monkeypatch.setattr(host, "open_change", opening)
    factory.open()
    factory.send()
    first, updated = factory.app.texts()
    assert first == BODY and updated == f"Closes #251\n\n{BODY}"
