"""Evidence on the change: what the Engine writes into a change's text, and how a picture gets to
GitHub. Nothing here reaches GitHub: the App is a stand-in that answers from memory, and every
request to GitHub's own addresses goes to a stand-in transport."""

import asyncio
import base64
import json
import secrets
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from factory import auth, cli, connections, evidence, outbox, sessions, stream, work
from factory.api import REQUEST_HEADER, create_app
from factory.auth import Refused
from factory.engine import Engine
from factory.modules.github import api as github
from factory.modules.github import connection
from factory.modules.github.api import GitHubCodeHost
from factory.store import Store, now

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


ROUTE = "/session-api/evidence"
PHONE = {"name": "phone.png", "caption": "Progress", "data": base64.b64encode(b"phone picture").decode()}
MAIN, A, B = "1" * 40, "a" * 40, "b" * 40


def turn(factory, ticket_id=None, branch="factory/1-settings"):
    """A new running session, with no access to the owner's cookie."""
    key = secrets.token_hex()
    with factory.store.write() as conn:
        account = conn.execute(
            "INSERT INTO accounts (agent, label, kind, created_at) VALUES ('fake', ?, 'none', ?)", ("Test", now())
        ).lastrowid
        conn.execute(
            "INSERT INTO sessions (ticket_id, repo_id, account_id, agent, state, branch, key_hash, started_at) "
            "VALUES (?, ?, ?, 'fake', 'working', ?, ?, ?)",
            (ticket_id or factory.ticket_id, factory.repo_id, account, branch, sessions.key_hash(key), now()),
        )
    return TestClient(factory.web.app, headers={"Authorization": f"Bearer {key}"})


def attach(client, file=PHONE, **details):
    file = file | details
    response = client.post(ROUTE, json=file)
    assert response.status_code == 200, response.text
    assert response.json()["message"] == f"Attached {file['name']} to the ticket as evidence."
    return response.json()["id"]


@pytest.mark.parametrize("upload", [False, True])
def test_reading_list_after_restart_keeps_the_baseline_and_capture_separate_from_the_push(factory, upload):
    if upload:
        asyncio.run(connections.set_upload_token(factory.engine, factory.connection_id, TOKEN))
    client = turn(factory)
    with factory.store.write() as conn:
        for rev in (1, 2):
            conn.execute(
                "INSERT INTO previews (id, ticket_id, rev, path, created_at, has_thumbnail) VALUES (?, ?, ?, ?, ?, 1)",
                (rev + 10, factory.ticket_id, rev, f"private-design-{rev}", now()),
            )
    old = attach(client)
    phone = dict(scenario="Private phone layout", source="browser", state="clean")
    before = attach(client, **phone, role="before", commit_id=MAIN, preview_id=11)
    after = attach(client, **phone, role="after", before_id=before, commit_id=A, preview_id=12)
    movie = attach(client, **phone, role="after", name="refresh.webm", commit_id=A)
    factory.open()
    with factory.store.write() as conn:
        conn.execute("UPDATE changes SET head_commit = ?", (B,))
        conn.execute("UPDATE sessions SET state = 'done', key_hash = NULL")
    assert client.get(ROUTE).status_code == 401
    # Replace the session and restart the Engine with the same on-disk data.
    resumed = turn(factory)
    store = Store(factory.store.path)
    store.migrate()
    new = TestClient(create_app(store, engine=Engine(store, factory.engine.data_dir)), headers=resumed.headers)
    assert [i["id"] for i in new.get(ROUTE).json()["evidence"]] == [old, before, after, movie]
    stamp = "2026-01-01T14:30:45+01:00"
    dirty = attach(new, role="after", scenario=phone["scenario"], before_id=before, source="machine",
                   machine="tablet", state="changed", base_commit=A, captured_at=stamp)
    latest = attach(new, **phone, role="after", before_id=before, commit_id=B, preview_id=12)
    output = attach(new, role="verification", name="order.txt", state="clean", commit_id=B,
                    data=base64.b64encode(b"Seabird, Moonrise, The Orchard").decode())
    external = attach(new, source="external", external="Private field run", state="unknown")
    kept = new.get(ROUTE).json()
    assert kept["ticket_round"] == 1
    assert [i["id"] for i in kept["evidence"]] == [old, before, after, movie, dirty, latest, output, external]
    facts = {i["id"]: i["review"] for i in kept["evidence"]}
    assert facts[old] == {"ticket_round": 1, "change_id": 1}
    assert facts[before]["commit_id"] == MAIN and facts[before]["preview_rev"] == 1
    assert facts[after]["preview_id"] == 12 and facts[after]["preview_rev"] == 2
    assert facts[after]["commit_id"] == facts[movie]["commit_id"] == A
    assert facts[latest]["commit_id"] == facts[output]["commit_id"] == B
    assert all(facts[i]["before_id"] == before for i in (after, dirty, latest))
    assert facts[dirty] == dict(ticket_round=1, change_id=1, role="after", scenario=phone["scenario"],
                                reported_by="agent", source="machine", machine="tablet", captured_at=stamp,
                                state="changed", base_commit=A, before_id=before)
    assert facts[external]["state"] == "unknown" and "commit_id" not in facts[external]
    assert all(set(i) == {"id", "name", "caption", "media_type", "review"} for i in kept["evidence"])
    assert "private-design" not in json.dumps(kept)
    assert factory.web.get(ROUTE).status_code == 401
    factory.send()
    path = f"/api/tickets/{factory.ticket_id}"
    listed = factory.web.get(path).json()["ticket"]["evidence"]
    assert [i["review"] for i in listed] == list(facts.values())
    assert all(i["on_change"] == (upload and i["id"] != output) for i in listed)
    assert factory.web.get(listed[0]["url"]).content == b"phone picture"
    assert factory.web.get(listed[-2]["url"]).content == b"Seabird, Moonrise, The Orchard"
    token = factory.web.post("/api/tokens", json={"name": "reader", "scope": "write"}).json()["token"]
    script = TestClient(factory.web.app, headers={"Authorization": f"Bearer {token}"})
    for result in (script.get(path), script.post(path + "/comments", json={"body": "Keep the order."})):
        assert all("review" not in i for i in result.json()["ticket"]["evidence"])
    assert script.get(ROUTE).status_code == 401
    assert factory.taken == (7 if upload else 0)
    for request in factory.uploads:
        assert request.content == b"phone picture"
    for text in factory.app.texts():
        assert "Progress" in text
        for private in ("Private", "private-design", "/api/", "/previews/", stamp, MAIN, A, B, "tablet"):
            assert private not in text
    assert (PICTURE in factory.app.texts()[-1]) == upload


def test_bad_claims_and_foreign_or_missing_links_leave_no_files_rows_or_writes(factory):
    client = turn(factory)
    factory.open()
    with factory.store.write() as conn:
        project = conn.execute("SELECT project_id FROM tickets WHERE id = ?", (factory.ticket_id,)).fetchone()[0]
        other = work.add_ticket(conn, project, "Other", "Other work", "", "Tester", True)
        conn.execute(
            "INSERT INTO previews (ticket_id, rev, path, created_at) VALUES (?, 1, 'hidden', ?)", (other, now())
        )
    foreign = turn(factory, other, "elsewhere")
    other_id = attach(foreign, role="before", name="hidden.png")
    plain = attach(client)
    before = attach(client, role="before", scenario="phone")
    assert "hidden" not in client.get(ROUTE).text
    assert "phone.png" not in foreign.get(ROUTE).text

    def snapshot():
        with factory.store.read() as conn:
            return ([tuple(r) for table in ("evidence", "evidence_work", "evidence_details", "outbox")
                     for r in conn.execute(f"SELECT * FROM {table}")],
                    sorted((factory.engine.data_dir / "evidence").rglob("*")))

    wrong_branch = turn(factory, branch="different")
    initial = snapshot()
    pair = PHONE | dict(role="after", before_id=before, scenario="phone")
    assert wrong_branch.post(ROUTE, json=pair).status_code == 409
    for bad in (
        dict(role="proof"), dict(source="file"), dict(state="pushed"), dict(state="clean"),
        dict(state="clean", commit_id="0" * 40), dict(state="clean", commit_id="abcd"),
        dict(state="clean", commit_id="z" * 40),
        dict(state="clean", commit_id=A, base_commit=B), dict(state="unknown", commit_id=A),
        dict(state="changed", commit_id=A), dict(state="changed", base_commit="abc"), dict(base_commit=A),
        dict(source="external"), dict(source="browser", machine="box"), dict(source="machine"),
        dict(source="machine", machine="box", external="elsewhere"), dict(external="test"),
        dict(scenario="  "), dict(captured_at="yesterday"), dict(captured_at="2026-01-01"),
        dict(role="before", before_id=before), dict(role="after", before_id=plain),
        dict(role="after", before_id=before, scenario="desktop"), dict(role="after", before_id=before),
        dict(role="after", before_id=True), dict(role="after", before_id=2**63),
        dict(preview_id=1), dict(preview_id=False), dict(preview_id=2**64), dict(ticket_id=other),
        dict(ticket_round=2), dict(change_id=10), dict(reported_by="owner"),
    ):
        refused = client.post(ROUTE, json=PHONE | bad)
        assert refused.status_code == 400, (bad, refused.text)
        assert "hidden" not in refused.text
    errors = [client.post(ROUTE, json=PHONE | dict(role="after", before_id=i)) for i in (other_id, 9876)]
    assert errors[0].status_code == errors[1].status_code == 400 and errors[0].json() == errors[1].json()
    assert snapshot() == initial
    assert not factory.uploads
    with factory.store.read() as conn:
        path = evidence.file(conn, before)["path"]
    Path(path).unlink()
    initial = snapshot()
    missing = client.post(ROUTE, json=pair)
    assert missing.status_code == 400 and snapshot() == initial


def test_another_round_cannot_claim_an_earlier_before_and_modules_can_be_off(factory):
    client = turn(factory)
    with factory.store.write() as conn:
        conn.execute("INSERT INTO previews (ticket_id, rev, path, created_at) VALUES (?, 2, 'old', ?)",
                     (factory.ticket_id, now()))
    before = attach(client, role="before", preview_id=1)
    factory.open()
    with factory.store.write() as conn:
        conn.execute("UPDATE changes SET merged_at = ?", (now(),))
        conn.execute("UPDATE sessions SET state = 'done', key_hash = NULL")
        conn.execute("UPDATE tickets SET state = 'done'")
        work.follow_up(conn, factory.ticket_id, "Tester", "Keep percentages")
        for module in ("ideas", "browser", "machines"):
            conn.execute("INSERT OR REPLACE INTO module_switches VALUES (?, 0)", (module,))
    new = turn(factory, branch="factory/1-settings-2")
    assert "factory evidence list" in new.get("/session-api/help").json()["text"]
    assert new.post(ROUTE, json=PHONE | dict(role="after", before_id=before)).status_code == 400
    assert new.post(ROUTE, json=PHONE | dict(preview_id=1)).status_code == 409
    attach(new, state="unknown", role="after")
    first, second = new.get(ROUTE).json()["evidence"]
    assert first["review"] == dict(ticket_round=1, change_id=1, role="before", reported_by="agent")
    assert second["review"] == dict(ticket_round=2, role="after", state="unknown", reported_by="agent")


def test_cli_keeps_the_capture_across_a_push_and_pairs_identical_text_names(factory, monkeypatch, tmp_path, capsys):
    client = turn(factory)
    monkeypatch.chdir(tmp_path)

    def request(method, path, body=None):
        if path == "/session-api/browser/screenshot":
            return dict(data=PHONE["data"], note="", **body)
        return client.request(method, path, json=body).raise_for_status().json()

    monkeypatch.setattr(cli, "_call", request)
    cli.main(["evidence", "list"])
    assert "No evidence attached." in capsys.readouterr().out
    cli.main(["screenshot", "http://localhost:3000", "--to", "phone.png", "--capture", "phone.json", "--changed", A])
    capture = json.loads((tmp_path / "phone.json").read_text())
    factory.open()
    with factory.store.write() as conn:
        conn.execute("UPDATE changes SET head_commit = ?", (B,))
    cli.main(["evidence", "add", "phone.png", "--capture", "phone.json", "--role", "after"])
    assert "Attached phone.png to the ticket as evidence.\nEvidence ID: 1" in capsys.readouterr().out
    with pytest.raises(SystemExit, match="conflicts"):
        cli.main(["evidence", "add", "phone.png", "--capture", "phone.json", "--source", "unknown"])
    (tmp_path / "phone.png").write_bytes(b"a different file")
    with pytest.raises(SystemExit, match="does not match"):
        cli.main(["evidence", "add", "phone.png", "--capture", "phone.json"])
    for words, args in (("Z, X, Y", ["before"]), ("X, Y, Z", ["after", "--before", "2"])):
        (tmp_path / "order.txt").write_text(words)
        cli.main(["evidence", "add", "order.txt", "--scenario", "order", "--role", *args])
    cli.main(["evidence", "list"])
    shown = capsys.readouterr().out
    assert "ID 2  order.txt" in shown and "ID 3  order.txt" in shown and '"before_id": 2' in shown
    assert A in shown and B not in shown and capture["captured_at"] in shown
    first, before, after = client.get(ROUTE).json()["evidence"]
    assert first["review"]["state"] == "changed" and first["review"]["source"] == "browser"
    assert before["review"]["role"] == "before" and after["review"]["before_id"] == before["id"]


def test_capture_records_are_optional_and_only_send_matching_facts(monkeypatch, tmp_path):
    import io

    monkeypatch.chdir(tmp_path)
    sent = []

    def request(method, path, body):
        if path == "/session-api/browser/record":
            return {"data": PHONE["data"], "failed": None, "size": "phone", "note": ""}
        assert path == ROUTE
        sent.append(body)
        return {"message": "Attached."}  # an older server has no ID

    def desktop(*args):
        result = io.BytesIO(b"desktop")
        result.headers = {"X-Factory-Machine": "book-reader"}
        return result

    monkeypatch.setattr(cli, "_call", request)
    monkeypatch.setattr(cli, "_open", desktop)
    with pytest.raises(SystemExit, match="full Git commit"):
        cli.main(["record", "--capture", "bad.json", "--clean", "abc"])
    cli.main(["record", "--step", "open http://localhost:3000", "--capture", "flow.json", "--clean", A])
    cli.main(["desktop", "screenshot", "--on", "book-reader", "--capture", "desk.json", "--changed"])
    cli.main(["evidence", "add", "recording.webm", "--capture", "flow.json"])
    cli.main(["evidence", "add", "desktop-book-reader.png", "--capture", "desk.json"])
    cli.main(["evidence", "add", "recording.webm"])
    flow, desk, plain = sent
    assert flow["source"] == "browser" and flow["commit_id"] == A and flow["state"] == "clean"
    assert desk["source"] == "machine" and desk["machine"] == "book-reader" and desk["state"] == "changed"
    assert "base_commit" not in desk and "commit_id" not in desk
    assert flow["captured_at"] and desk["captured_at"]
    assert all("sha256" not in body for body in sent)
    assert set(plain) == {"name", "caption", "data"}


def test_freshness_tracks_the_round_and_keeps_reuse_private(factory, monkeypatch, capsys):
    client = turn(factory)
    path = f"/api/tickets/{factory.ticket_id}"

    def view():
        return factory.web.get(path).json()["ticket"]

    def request(method, path, body=None):
        return client.request(method, path, json=body).raise_for_status().json()

    monkeypatch.setattr(cli, "_call", request)
    with factory.store.write() as conn:
        work.set_state(conn, factory.ticket_id, "working")
        for module in ("ideas", "browser", "machines"):
            conn.execute("INSERT OR REPLACE INTO module_switches VALUES (?, 0)", (module,))
    old = attach(client, caption="After on B")
    design = attach(client, role="prototype")
    before = attach(client, role="before", state="clean", commit_id=MAIN)
    movie = attach(client, role="after", name="refresh.webm", state="clean", commit_id=A)
    dirty = attach(client, role="after", state="changed", base_commit=B)
    unknown = attach(client, role="verification", name="order.txt")
    items = view()["evidence"]
    assert all("freshness" not in i for i in items[:3])
    assert [i["id"] for i in items[:3]] == [old, design, before]
    assert [i["freshness"]["status"] for i in items[3:]] == ["no_target"] * 3
    assert items[3]["freshness"]["source"] == A and items[4]["review"]["base_commit"] == B
    reason = "Only the test setup changed. Refresh still uses the same book order."
    reuse = dict(evidence_id=movie, target_commit=B, reason=reason)
    route = ROUTE + "/reuse"
    assert client.post(route, json=reuse).status_code == 409
    factory.open()
    with factory.store.write() as conn:
        conn.execute("UPDATE changes SET head_commit = ?", (B,))
    output = attach(client, role="verification", name="order.txt", state="clean", commit_id=B)
    assert [i["freshness"]["status"] for i in view()["evidence"][3:]] == [
        "different", "changed", "unknown", "match",
    ]
    assert factory.web.post(route, json=reuse).status_code == 401
    for invalid in (old, design, before, dirty, unknown, output, 999, 2**63):
        assert client.post(route, json=dict(reuse, evidence_id=invalid)).status_code == 400
    for invalid in (dict(reason=" "), dict(evidence_id=True), dict(agent="owner"), dict(ticket_round=2)):
        assert client.post(route, json=reuse | invalid).status_code == 400
    assert turn(factory, branch="other").post(route, json=reuse).status_code == 409
    factory.send()
    requests = list(factory.app.calls)
    uploads = len(factory.uploads)
    assert "factory evidence reuse" in client.get("/session-api/help").json()["text"]
    hints = []
    monkeypatch.setattr(factory.store, "on_write", lambda tables, ids: hints.extend(stream.hints_of(tables, ids)))
    cli.main(["evidence", "reuse", str(movie), "--target", B, "--reason", reason])
    assert hints == [("ticket", factory.ticket_id)]
    cli.main(["evidence", "list", "--review"])
    shown = capsys.readouterr().out
    assert reason in shown and A in shown and B in shown and '"status": "reused"' in shown
    assert client.post(route, json=reuse).status_code == 200
    assert client.post(route, json=dict(reuse, reason="Changed")).status_code == 409
    factory.send()
    assert factory.app.calls == requests and len(factory.uploads) == uploads
    confirmed = view()["evidence"][3]
    assert confirmed["freshness"] == dict(status="reused", reason=reason, source=A, target=B)
    [record] = confirmed["reuse"]
    assert record["created_at"] and record["target_commit"] == B and record["agent"] == "fake"
    assert record["evidence_id"] == movie and record["reason"] == reason
    assert client.get(ROUTE + "?review=true").json()["evidence"][3]["reuse"] == [record]
    token = factory.web.post("/api/tokens", json={"name": "reader", "scope": "read"}).json()["token"]
    script = TestClient(factory.web.app, headers={"Authorization": f"Bearer {token}"})
    assert not any("freshness" in i or "reuse" in i for i in script.get(path).json()["ticket"]["evidence"])
    assert script.post(route, json=reuse).status_code == 401
    factory.attach("notes.txt", "An unrelated caption")
    factory.send()
    assert all(reason not in text for text in factory.app.texts())
    assert view()["evidence"][3] == confirmed
    with factory.store.write() as conn:
        conn.execute("UPDATE changes SET merged_at = ?", (now(),))
        conn.execute("UPDATE sessions SET state = 'done', key_hash = NULL")
        work.set_state(conn, factory.ticket_id, "done")
    assert view()["evidence"][3] == confirmed
    with factory.store.write() as conn:
        project = conn.execute("SELECT project_id FROM tickets WHERE id = ?", (factory.ticket_id,)).fetchone()[0]
        linked = work.add_ticket(conn, project, "New list", "Keep the order", "", "Tester", True,
                                 follow_up_from=factory.ticket_id)
        work.follow_up(conn, factory.ticket_id, "Tester", "Make it larger")
    assert factory.web.get(f"/api/tickets/{linked}").json()["ticket"]["evidence"] == []
    assert view()["change"]["head_commit"] == B
    earlier = view()["evidence"][3]
    assert earlier["freshness"]["status"] == "earlier_round" and earlier["freshness"]["target"] is None
    assert earlier["reuse"] == [record]
    for ticket_id, branch in ((factory.ticket_id, "second"), (linked, "linked")):
        new = turn(factory, ticket_id, branch)
        attach(new, role="after", state="clean", commit_id=B)
        assert new.get(ROUTE + "?review=true").json()["evidence"][-1]["freshness"]["status"] == "no_target"
        with factory.store.write() as conn:
            work.set_state(conn, ticket_id, "working")
        asyncio.run(factory.engine._open_change(dict(ticket_id=ticket_id, repo_id=factory.repo_id, branch=branch,
                                                     title="Larger", body=BODY, commit=B)))
        assert new.post(route, json=reuse).status_code == 400
        assert new.get(ROUTE + "?review=true").json()["evidence"][-1]["freshness"]["status"] == "match"
    assert view()["evidence"][3]["freshness"]["status"] == "earlier_round"


def test_reuse_refuses_a_delayed_request_after_a_push_or_turn_end(factory):
    client = turn(factory)
    movie = attach(client, role="verification", state="clean", commit_id=A)
    factory.open()
    with factory.store.write() as conn:
        work.set_state(conn, factory.ticket_id, "working")
        conn.execute("UPDATE changes SET head_commit = ?", (B,))
    session = sessions.for_key(factory.store, client.headers["authorization"].split()[1])
    for update, params in (("UPDATE changes SET head_commit = ?", ("c" * 40,)),
                           ("UPDATE sessions SET key_hash = NULL", ())):
        with factory.store.write() as conn:
            conn.execute("UPDATE changes SET head_commit = ?", (B,))
            conn.execute(update, params)
        with pytest.raises(Refused, match="current change"), factory.store.write() as conn:
            evidence.reuse(conn, session, movie, B, "Same order")
    with factory.store.read() as conn:
        assert not conn.execute("SELECT * FROM evidence_reuse").fetchall()


CRITERIA = "/session-api/criteria"
PROPOSE, REPORT = CRITERIA + "/propose", CRITERIA + "/report"
WORDS = dict(wording="Private item", source_ref="wanted", source_words="Make it so.")
EARLY = dict(ticket_round=1, target_commit=None)


def post(client, path, **body):
    reply = client.post(path, json=body)
    assert reply.status_code == 200, reply.text
    return reply.json()


def test_criteria_reading_list_survives_replacement_and_keeps_report_target_separate(factory, monkeypatch, capsys):
    owner = f"/api/tickets/{factory.ticket_id}/criteria"
    client = turn(factory)
    done = "Keep the same book order.\nKeep titles readable with large text."
    design = "Choose revision 2 with percentages instead of page numbers."
    with factory.store.write() as conn:
        work.edit_ticket(conn, factory.ticket_id, "Reading list", "Refresh on phone.", done)
        conn.execute("UPDATE tickets SET approval = 1")
        for rev in (1, 2):
            conn.execute("INSERT INTO previews (id, ticket_id, rev, path, created_at) VALUES (?, ?, ?, ?, ?)",
                         (rev, factory.ticket_id, rev, f"private-{rev}", now()))
        work.comment(conn, factory.ticket_id, "owner", "Sam", "Is this revision 2?", preview_id=2)
        chosen = work.comment(conn, factory.ticket_id, "owner", "Sam", design, preview_id=2)
    source = f"comment:{chosen}"

    def request(method, path, body=None):
        return client.request(method, path, json=body).raise_for_status().json()

    monkeypatch.setattr(cli, "_call", request)
    cli.main(["criteria", "list", "--json"])
    initial = json.loads(capsys.readouterr().out)
    assert initial["sources"][source] == design and initial["structure"] == "missing"
    cli.main(["criteria", "propose", "--round", "1", "--target", "none", "--source", source,
              "--quote", design, "--wording", "Show revision 2 on phones"])
    assert capsys.readouterr().out == "Criterion ID 1 v1\n"
    for line in done.splitlines():
        post(factory.web, owner, wording=line, source_ref="done_when", source_words=line)
    phone = dict(state="clean", scenario="Phone")
    before = attach(client, **phone, role="before", commit_id=MAIN, preview_id=1)
    pic = attach(client, **phone, role="after", commit_id=A, before_id=before, preview_id=2)
    movie = attach(client, **phone, role="after", commit_id=A, name="refresh.webm")
    factory.open()
    with factory.store.write() as conn:
        conn.execute("UPDATE changes SET head_commit = ?", (A,))
    first = dict(criterion_id=1, version=1, ticket_round=1, target_commit=A, result="partly_demonstrated",
                 explanation="Private phone picture", gaps="Recheck the test setup.", file_ids=[pic, movie])
    post(client, REPORT, **first)
    view = factory.web.get(owner).json()
    item, order, large = view["criteria"]
    assert item["authority"] == "proposed" and item["assessment"]["gaps"] == first["gaps"]
    assert order["assessment"] is large["assessment"] is None
    post(factory.web, owner + "/confirm", criterion_id=1, version=1)
    assert factory.web.get(owner).json()["criteria"][0]["assessment"] == item["assessment"]
    with factory.store.write() as conn:
        conn.execute("UPDATE changes SET head_commit = ?", (B,))
        conn.execute("UPDATE sessions SET state = 'done', key_hash = NULL")
    assert client.get(CRITERIA).status_code == 401
    resumed = turn(factory)
    store = Store(factory.store.path)
    store.migrate()
    client = TestClient(create_app(store, engine=Engine(store, factory.engine.data_dir)), headers=resumed.headers)
    assert client.post(REPORT, json=first).status_code == 409
    view = client.get(CRITERIA).json()
    assert view["criteria"][0]["assessment"] is None and view["target_commit"] == B
    assert view["history"] == [item["assessment"] | {"reason": "earlier_revision"}]
    latest = attach(client, **phone, role="after", before_id=before, commit_id=B, preview_id=2)
    output = attach(client, role="verification", name="order.txt", state="clean", commit_id=B,
                    data=base64.b64encode(b"Seabird, Moonrise, The Orchard").decode())
    args = ["criteria", "report", "--round", "1", "--target", B, "--version", "1"]
    cli.main([*args, "--id", "1", "--result", "demonstrated", "--explanation", "Progress in percent",
              "--file", str(latest), "--file", str(movie)])
    reason = "Only test setup changed since A. All three positions match."
    for ids in ((movie, output), (output, movie)):
        cli.main([*args, "--id", "2", "--result", "demonstrated", "--explanation", reason,
                  "--file", str(ids[0]), "--file", str(ids[1])])
    cli.main([*args, "--id", "3", "--result", "unverified", "--explanation", "No device", "--gaps", "Large text"])
    cli.main(["criteria", "list"])
    shown = capsys.readouterr().out
    assert shown.count("Assessment ID 3\n") == 2 and "unverified: No device" in shown and A in shown and B in shown
    assert f"Evidence ID {movie}  Captured on: {A}" in shown
    view = factory.web.get(owner).json()
    assert view == client.get(CRITERIA).json() and len(view["history"]) == 1
    assert [i["authority"] for i in view["criteria"]] == ["confirmed", "owner", "owner"]
    assert [i["assessment"]["file_ids"] for i in view["criteria"]] == [[movie, latest], [movie, output], []]
    assert all(i["assessment"]["target_commit"] == B for i in view["criteria"])
    assert view["criteria"][1]["assessment"]["explanation"] == reason
    with store.read() as conn:
        assert not conn.execute("SELECT * FROM evidence_reuse").fetchall()
        assert conn.execute("SELECT count(*) FROM criterion_reports").fetchone()[0] == 4
        assert not conn.execute("PRAGMA foreign_key_check").fetchall()
    facts = {item["id"]: item["review"] for item in client.get(ROUTE).json()["evidence"]}
    assert facts[movie]["commit_id"] == A and facts[latest]["before_id"] == facts[pic]["before_id"] == before
    factory.send()
    assert all("Private" not in text and design not in text and reason not in text for text in factory.app.texts())
    ticket = factory.web.get(f"/api/tickets/{factory.ticket_id}").json()["ticket"]
    assert ticket["approval"] and ticket["done_when"] == done and len(ticket["comments"]) == 2
    assert ticket["criteria_review"] == {
        key: view[key] for key in ("criteria", "history", "earlier_versions", "ticket_round", "target_commit")
    }


def test_empty_text_exception_owner_order_changes_and_retirement_keep_history(factory):
    client = turn(factory)
    owner = f"/api/tickets/{factory.ticket_id}/criteria"
    empty = client.get(CRITERIA).json()
    assert not empty["has_done_when"] and empty["done_when"] == "" and empty["structure"] == "missing"
    assert post(client, PROPOSE, **EARLY, **WORDS) == post(client, PROPOSE, **EARLY, **WORDS)
    post(factory.web, owner, wording="Fix the spelling", source_ref="clarification", source_words="Text only")
    post(factory.web, owner + "/order", ids=[2, 1])
    assert factory.web.post(owner + "/order", json={"ids": [1, 1]}).status_code == 409
    ref = dict(criterion_id=1, version=1)
    report = EARLY | ref | dict(result="demonstrated", explanation="Corrected spelling.",
                                not_applicable_reason="Text only, no behaviour changed.")
    post(client, REPORT, **report)
    post(client, REPORT, **(report | {"explanation": "Updated the example too."}))
    post(client, REPORT, **report)  # a delayed retry must not replace the latest report
    view = factory.web.get(owner).json()
    assert [r["id"] for r in view["criteria"]] == [2, 1]
    assert view["criteria"][1]["assessment"]["explanation"] == "Updated the example too."
    assert view["history"][0]["reason"] == "superseded"
    corrected = WORDS | ref | {"source_words": "Make it"}
    assert post(factory.web, owner + "/correct", **corrected) == {"id": 1, "version": 2}
    assert factory.web.post(owner + "/correct", json=corrected).status_code == 409
    assert client.post(REPORT, json=report).status_code == 409
    view = client.get(CRITERIA).json()
    assert view["criteria"][1]["authority"] == "owner" and view["criteria"][1]["assessment"] is None
    assert view["earlier_versions"][0]["source_words"] == WORDS["source_words"]
    assert len(view["history"]) == 2 and all(r["reason"] == "earlier_wording" for r in view["history"])
    post(client, REPORT, **(report | {"version": 2}))
    with factory.store.write() as conn:
        work.edit_ticket(conn, factory.ticket_id, "New title", "Make it so.", "Other text")
        assert len(conn.execute("SELECT * FROM criteria WHERE retired_at IS NULL").fetchall()) == 2
        work.edit_ticket(conn, factory.ticket_id, "New title", "Replace that text.", "Other text")
        work.edit_ticket(conn, factory.ticket_id, "New title", "Make it so.", "Other text")
    view = client.get(CRITERIA).json()
    assert [r["id"] for r in view["criteria"]] == [2]
    assert view["history"][0]["not_applicable_reason"] == report["not_applicable_reason"]
    post(factory.web, owner + "/retire", criterion_id=2, version=1)
    assert client.get(CRITERIA).json()["structure"] == "missing"


def test_private_criteria_reject_foreign_items_files_and_claims_of_authority(factory):
    owner = f"/api/tickets/{factory.ticket_id}/criteria"
    client = turn(factory)
    with factory.store.write() as conn:
        project = conn.execute("SELECT project_id FROM tickets").fetchone()[0]
        other = work.add_ticket(conn, project, "Hidden", "Hidden words", "", "Sam", True)
        work.comment(conn, other, "owner", "Sam", "Hidden words")
        work.comment(conn, factory.ticket_id, "agent", "Fake", "Made up")
    foreign = turn(factory, other, "different")
    secret = post(foreign, PROPOSE, **EARLY, wording="Hidden", source_ref="wanted", source_words="Hidden words")
    file_id = attach(foreign, name="hidden.txt")
    own = post(client, PROPOSE, **EARLY, **WORDS)
    report = EARLY | dict(criterion_id=own["id"], version=1, result="unverified", explanation="No device")
    assert "Hidden" not in client.get(CRITERIA).text
    assert client.post(owner + "/confirm", json={"criterion_id": own["id"], "version": 1}).status_code == 401
    assert factory.web.get(CRITERIA).status_code == 401
    token = post(factory.web, "/api/tokens", name="script", scope="write")["token"]
    script = TestClient(factory.web.app, headers={"Authorization": f"Bearer {token}"})
    assert script.get(owner).status_code == script.post(owner, json=WORDS).status_code == 403
    assert "Private item" not in script.get(f"/api/tickets/{factory.ticket_id}").text
    assert "criteria_review" not in script.get(f"/api/tickets/{factory.ticket_id}").json()["ticket"]
    for bad in (dict(authority="confirmed"), dict(author="Sam"), dict(source_ref="clarification"),
                dict(source_ref="comment:1", source_words="Hidden words"),
                dict(source_ref="comment:2", source_words="Made up"), dict(source_words="invented"),
                dict(ticket_id=other)):
        assert client.post(PROPOSE, json=WORDS | EARLY | bad).status_code == 400
    for bad in (dict(version=True), dict(file_ids=[2**63]), dict(criterion_id=False), dict(authority="owner"),
                dict(result="passed"), dict(explanation=" "), dict(not_applicable_reason=" ")):
        assert client.post(REPORT, json=report | bad).status_code == 400
    for field, value in (("file_ids", [file_id]), ("criterion_id", secret["id"])):
        unknown = [999] if field == "file_ids" else 999
        errors = [client.post(REPORT, json=report | {field: i}) for i in (value, unknown)]
        assert errors[0].is_error and errors[0].json() == errors[1].json() and "Hidden" not in errors[0].text
    for target in (dict(ticket_round=2), dict(target_commit=B)):
        assert client.post(REPORT, json=report | target).status_code == 409
        assert client.post(PROPOSE, json=WORDS | EARLY | target).status_code == 409
    available = attach(client)
    missing = attach(client)
    with factory.store.read() as conn:
        Path(evidence.file(conn, missing)["path"]).unlink()
    for bad in (dict(file_ids=[available, missing]), dict(file_ids=[available], not_applicable_reason="No files")):
        assert client.post(REPORT, json=report | bad).status_code == 400
    factory.open()
    wrong = turn(factory, branch="wrong")
    assert wrong.post(REPORT, json=report | dict(target_commit="abc")).status_code == 409
    with factory.store.read() as conn:
        assert not conn.execute("SELECT * FROM criterion_reports").fetchall()
        assert not conn.execute("SELECT * FROM criterion_files").fetchall()
        assert conn.execute("SELECT count(*) FROM criteria").fetchone()[0] == 2


def test_criteria_follow_ups_and_unlabelled_legacy_files_with_modules_off(factory):
    client = turn(factory)
    with factory.store.write() as conn:
        project = conn.execute("SELECT project_id FROM tickets").fetchone()[0]
        for module in ("ideas", "browser", "machines", "reviews"):
            conn.execute("INSERT OR REPLACE INTO module_switches VALUES (?, 0)", (module,))
        path = factory.engine.data_dir / "old.txt"
        path.write_text("old")
        legacy = conn.execute(
            "INSERT INTO evidence (ticket_id, name, caption, media_type, size, path, created_at) "
            "VALUES (?, 'old.txt', '', 'text/plain', 3, ?, ?)", (factory.ticket_id, str(path), now()),
        ).lastrowid
    assert "factory criteria report" in client.get("/session-api/help").json()["text"]
    assert "review" not in client.get(ROUTE).json()["evidence"][0]
    item = post(client, PROPOSE, **EARLY, **WORDS)
    report = EARLY | dict(criterion_id=item["id"], version=1, result="demonstrated", explanation="Checked")
    assert client.post(REPORT, json=report | dict(file_ids=[legacy])).status_code == 400
    file_id = attach(client)
    post(client, REPORT, **report, file_ids=[file_id])
    post(client, "/session-api/report", words="Ready.", scope="non-visual", explanation="First round")
    factory.open()
    assert client.post(REPORT, json=report).status_code == 409
    opened = client.get(CRITERIA).json()
    assert opened["history"][0]["target_commit"] is None and opened["criteria"][0]["assessment"] is None
    with factory.store.write() as conn:
        conn.execute("UPDATE changes SET merged_at = ?", (now(),))
        conn.execute("UPDATE sessions SET state = 'done', key_hash = NULL")
        conn.execute("UPDATE tickets SET state = 'done'")
        linked = work.add_ticket(conn, project, "Linked", "Work.", "", "Sam", True, follow_up_from=factory.ticket_id)
        work.follow_up(conn, factory.ticket_id, "Sam", "One more change")
    separate = turn(factory, linked, "new")
    assert separate.get(ROUTE).json()["evidence"] == []
    assert separate.get(CRITERIA).json()["criteria"] == [] and separate.get(CRITERIA).json()["history"] == []
    assert separate.post(REPORT, json=report).status_code == 409
    reopened = turn(factory, branch="second")
    view = reopened.get(CRITERIA).json()
    assert view["change_id"] is view["target_commit"] is view["criteria"][0]["assessment"] is None
    assert view["ticket_round"] == 2 and view["history"][0]["reason"] == "earlier_round"
    summary = factory.web.get(f"/api/tickets/{factory.ticket_id}").json()["ticket"]["evidence_summary"]
    assert summary["scope"] == "unknown" and not summary["explanation"]
    assert [gap["reason"] for gap in summary["gaps"]] == ["no_target", "unassessed"]
    assert reopened.post(REPORT, json=report).status_code == 409
    report["ticket_round"] = 2
    assert reopened.post(REPORT, json=report | dict(file_ids=[file_id])).status_code == 400
    post(reopened, REPORT, **report)
    assert reopened.get(CRITERIA).json()["criteria"][0]["assessment"]["ticket_round"] == 2


def test_only_the_owner_agrees_and_the_agent_maps_a_private_snapshot(factory, monkeypatch, capsys):
    client = turn(factory)
    path = f"/api/tickets/{factory.ticket_id}"
    owner = factory.web
    image = _design_image(factory)
    with factory.store.write() as conn:
        work.set_state(conn, factory.ticket_id, "working")
        project = conn.execute("SELECT project_id FROM tickets WHERE id=?", (factory.ticket_id,)).fetchone()[0]
        other = work.add_ticket(conn, project, "Other", "Other", "", "Sam", False)
        for n, ticket in [(1, factory.ticket_id), (2, factory.ticket_id), (4, other)]:
            conn.execute(
                "INSERT INTO previews(id,ticket_id,rev,path,created_at,folder,has_thumbnail) "
                "VALUES (?,?,?,?,?,'list',?)", (n, ticket, n, f"opaque-{n}", now(), n != 1),
            )
        work.comment(conn, factory.ticket_id, "agent", "Agent", "Choose this?", preview_id=1)
        work.comment(conn, factory.ticket_id, "owner", "Sam", "Reject it", preview_id=1)
    assert owner.post("/api/prototypes/1/selection").is_success
    assert owner.get(path).json()["ticket"]["designs"] == []
    after = attach(client, role="after", state="clean", commit_id=B, caption="Built")
    before = attach(client, role="before")
    output = attach(client, role="verification", name="order.txt")
    route = ROUTE + "/design"
    pair = dict(evidence_id=after, preview_id=2)
    assert client.post(route, json=pair).is_success
    assert owner.get(path).json()["ticket"]["designs"] == []
    assert client.get(ROUTE + "?review=true").json()["evidence"][0]["design"]["decision_id"] is None
    for bad in [dict(evidence_id=before), dict(evidence_id=output), dict(evidence_id=999), dict(preview_id=1),
                dict(preview_id=4), dict(preview_id=999), dict(agreed=True)]:
        assert client.post(route, json=pair | bad).status_code == 400
    foreign = turn(factory, other)
    assert foreign.post(route, json=dict(evidence_id=after, preview_id=4)).status_code == 400
    choice = dict(preview_id=2, adjustments={"Progress": "Percentages"}, expected=None)
    assert client.post(path + "/design", json=choice).status_code in (401, 403)
    assert owner.post(path + "/design", json=choice | {"preview_id": 4}).status_code == 400
    [decision] = owner.post(path + "/design", json=choice).json()["ticket"]["designs"]
    assert owner.post(path + "/design", json=choice).status_code == 409
    with factory.store.write() as conn:
        conn.execute("INSERT INTO previews(ticket_id,rev,path,created_at) VALUES (?,3,'opaque-3',?)",
                     (factory.ticket_id, now()))
    factory.open()
    assert turn(factory, branch="elsewhere").post(route, json=pair).status_code == 400
    monkeypatch.setattr(cli, "_call", lambda method, path, body=None:
                        client.request(method, path, json=body).raise_for_status().json())
    cli.main(["evidence", "design", str(after), "--preview", "2"])
    cli.main(["evidence", "list", "--review"])
    text = capsys.readouterr().out
    assert "Agreed design" in text and "Percentages" in text and "Prototype only" in text
    assert "opaque-" not in text and "Reject it" not in text
    ticket = owner.get(path).json()["ticket"]
    assert ticket["designs"] == [decision] and ticket["previews"][0]["selected"]
    assert ticket["evidence"][0]["design"]["decision_id"] == decision["id"]
    with factory.store.read() as conn:
        public = work.ticket_view(conn, factory.ticket_id, private_evidence=False)
        assert "designs" not in public and "design" not in public["evidence"][0]
    factory.send()
    assert all("Percentages" not in body and "opaque-" not in body and "thumbnail" not in body
               for body in factory.app.texts())
    assert [request.content for request in factory.uploads] == [b"phone picture"]
    image.unlink()
    assert client.post(route, json=pair).status_code == 400
    assert owner.get("/api/prototypes/2/thumbnail").status_code == 404
    assert owner.get(path).json()["ticket"]["evidence"][0]["id"] == after
    replace = dict(preview_id=1, expected=decision["id"])
    replacement, original = owner.post(path + "/design", json=replace).json()["ticket"]["designs"]
    clear = dict(preview_id=None, expected=replacement["id"])
    cleared = owner.post(path + "/design", json=clear).json()["ticket"]["designs"]
    assert [d["preview_id"] for d in cleared] == [None, 1, 2] and original == decision
    with factory.store.write() as conn:
        conn.execute("INSERT OR REPLACE INTO module_switches VALUES ('ideas',0)")
    assert "designs" not in owner.get(path).json()["ticket"]
    assert "design" not in client.get(ROUTE + "?review=true").json()["evidence"][0]
    assert client.post(route, json=pair).status_code == 409
    assert owner.post(path + "/design", json=choice).status_code == 404
    assert "factory evidence design" not in client.get("/session-api/help").json()["text"]


def _design_image(factory):
    from factory.modules.ideas import runtime

    root = runtime(factory.engine).prototypes_dir / "list"
    root.mkdir(parents=True)
    image = root / "thumbnail.png"
    image.write_bytes(base64.b64decode(
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
    ))
    return image


def test_mapping_uses_the_handover_and_rechecks_access_when_read(factory):
    from factory import designs
    from factory.modules.ideas import discovery

    _design_image(factory)
    with factory.store.write() as conn:
        project = conn.execute("SELECT project_id FROM tickets WHERE id=?", (factory.ticket_id,)).fetchone()[0]
        idea = work.add_ticket(conn, project, "Books", "Reading list", "", "Sam", False, kind="idea")
        finding = json.dumps({"kind": "finding", "brief": "List", "summary": "Three books"})
        conn.execute("INSERT INTO rounds(ticket_id,n,kind,data,created_at) VALUES (?,1,'finding',?,?)",
                     (idea, finding, now()))
        conn.execute("INSERT INTO previews(ticket_id,rev,path,created_at,folder,has_thumbnail) "
                     "VALUES (?,2,'opaque',?,'list',1)", (idea, now()))
        designs.decide(conn, idea, 1, {"Progress": "Percentages"}, None)
        child = discovery.one_ticket(conn, idea, "", "Sam")
        work.set_state(conn, child, "working")
        designs.decide(conn, idea, None, {}, designs.decisions(conn, idea)[0]["id"])

    client = turn(factory, child)
    file = attach(client, role="after", preview_id=1)
    link = dict(evidence_id=file, preview_id=1)
    assert client.post(ROUTE + "/design", json=link).is_success
    result = client.get(ROUTE + "?review=true").json()
    [ref] = result["references"]
    assert ref["adjustments"] == {"Progress": "Percentages"}
    assert result["evidence"][0]["design"]["decision_id"] == ref["id"]
    with factory.store.write() as conn:
        conn.execute("UPDATE tickets SET parent_id=? WHERE id=?", (factory.ticket_id, child))
    assert client.post(ROUTE + "/design", json=link).status_code == 400
    result = client.get(ROUTE + "?review=true").json()
    assert "references" not in result
    [item] = result["evidence"]
    assert item["id"] == file and "design" not in item and "preview_id" not in item["review"]


def result(i, status="match", role="after", media="image/png", **details):
    return dict(id=i, media_type=media, review=dict(ticket_round=1, role=role, **details),
                freshness=dict(status=status))


def claim(i, *files, outcome="demonstrated", gaps="", exception=None):
    return dict(id=i, assessment=dict(result=outcome, file_ids=files, explanation="No device", gaps=gaps,
                                      not_applicable_reason=exception))


@pytest.mark.parametrize(("scope", "files", "rows", "expected"), [
    ("existing-visual", [], [], ["missing_visual", "missing_before"]),
    ("existing-visual", [result(1, role="verification")], [], ["missing_visual", "missing_before"]),
    ("existing-visual", [result(1, media="text/plain")], [], ["missing_visual", "missing_before"]),
    ("existing-visual", [result(1, media="video/webm")], [], ["missing_before"]),
    ("existing-visual", [result(1, before_id=2), result(3, scenario="Tablet")], [], ["missing_before"]),
    ("new-visual", [], [], ["missing_visual"]),
    ("new-visual", [result(1, media="video/webm")], [], []),
    ("non-visual", [], [claim(1, outcome="partly_demonstrated")], ["partly_demonstrated"]),
    ("not-applicable", [], [claim(1), claim(2, outcome="unverified")], ["unverified"]),
    ("unknown", [], [], []),
    ("existing-visual", [result(1, "different", scenario="Phone"), result(2, before_id=3, scenario="Tablet")],
     [], ["different", "missing_before"]),
    ("unknown", [result(1)], [claim(1)], ["unsupported"]),
    ("unknown", [dict(id=1, review=dict(role="before")), dict(id=2, review=dict(role="prototype"))],
     [claim(1, 1, 2)], ["unsupported"]),
    ("unknown", [], [claim(1, exception="Only a spelling correction")], []),
    ("unknown", [result(1, "different"), result(2, "changed"), result(3, "unknown")],
     [claim(1, 1, 2, 3)], ["different", "changed", "unknown"]),
    ("unknown", [result(1, "earlier_round")], [], ["earlier_round"]),
    ("unknown", [result(1, "different"), result(2)], [claim(1, 1, 2)], []),
    ("unknown", [result(1, "different"), result(2)], [claim(1, 1)], ["different"]),
    ("unknown", [result(1, "reused")], [claim(1, 1, gaps="Still needs a phone")], ["reported_gap"]),
    ("new-visual", [result(1, "changed"), result(2, role="verification")], [claim(1, 2)], ["changed"]),
    ("existing-visual", [result(1, "changed")], [claim(1, 1, outcome="partly_demonstrated")],
     ["changed", "missing_before", "partly_demonstrated"]),
])
def test_evidence_rules(scope, files, rows, expected):
    review = dict(target_commit=B, ticket_round=1, criteria=rows)
    summary = evidence.findings(review, files, scope, "Wording only")
    assert [g["reason"] for g in summary["gaps"]] == expected
    assert summary["scope"] == scope and summary["explanation"] == "Wording only"


def test_repeated_gaps_keep_all_links_and_clear_independently():
    files = [result(1, "changed"), result(2, "changed")]
    rows = [claim(3, 1, 2, outcome="unverified"), claim(4, 2, outcome="unverified")]
    review = dict(target_commit=B, ticket_round=1, criteria=rows)
    assert evidence.findings(review, files, "unknown", "")["gaps"] == [
        dict(reason="changed", criteria=[3, 4], files=[1, 2], detail=""),
        dict(reason="unverified", criteria=[3, 4], files=[], detail="No device"),
    ]
    files.append(result(5))
    rows[0] = claim(3, 5)
    assert evidence.findings(review, files, "unknown", "")["gaps"] == [
        dict(reason="unverified", criteria=[4], files=[], detail="No device"),
        dict(reason="changed", criteria=[4], files=[2], detail=""),
    ]


def test_scope_is_private_and_follows_the_report_round_and_revision(factory, monkeypatch, capsys):
    client = turn(factory)
    path = f"/api/tickets/{factory.ticket_id}"
    route = "/session-api/report"

    def view():
        return factory.web.get(path).json()["ticket"]

    monkeypatch.setattr(cli, "_call", lambda method, url, body: client.request(method, url, json=body)
                        .raise_for_status().json())
    for body in (dict(scope="not-applicable", explanation="  "), dict(scope="guessed")):
        assert client.post(route, json=dict(words="Rejected") | body).status_code == 400
    assert not view()["comments"]
    post(client, route, words="Changed the screen. Before and after attached.")
    summary = view()["evidence_summary"]
    assert summary["scope"] == "unknown" and [g["reason"] for g in summary["gaps"]] == ["no_target"]
    cli.main(["report", "--scope", "non-visual", "--explanation", "Private output only", "Ready."])
    assert capsys.readouterr().out == "Reported.\n"
    assert view()["evidence_summary"]["explanation"] == "Private output only"
    factory.open()
    assert view()["evidence_summary"]["scope"] == "unknown"
    cli.main(["report", "--scope", "not-applicable", "--explanation", "Private glossary correction", "Done."])
    assert view()["evidence_summary"] == dict(scope="not-applicable", explanation="Private glossary correction",
                                               gaps=[], reused=[])
    assert [c["body"] for c in view()["comments"]] == [
        "Changed the screen. Before and after attached.", "Ready.", "Done."]
    token = post(factory.web, "/api/tokens", name="script", scope="read")["token"]
    public = TestClient(factory.web.app, headers={"Authorization": f"Bearer {token}"}).get(path)
    assert public.status_code == 200 and "evidence_summary" not in public.text and "Private" not in public.text
    factory.send()
    assert all("Private" not in text for text in factory.app.texts())
    with factory.store.write() as conn:
        conn.execute("UPDATE changes SET head_commit = ?", (B,))
    assert view()["evidence_summary"]["scope"] == "unknown"
    post(client, route, words="New screen", scope="new-visual")
    assert [g["reason"] for g in view()["evidence_summary"]["gaps"]] == ["missing_visual"]
    post(client, route, words="Older client")
    assert view()["evidence_summary"]["scope"] == "unknown"
    with factory.store.write() as conn:
        assert conn.execute("SELECT count(*) FROM evidence_scopes").fetchone()[0] == 5
        assert not conn.execute("PRAGMA foreign_key_check").fetchall()


def test_advisory_review_recovers_on_file_reuse_and_assessment_without_starting_work(factory):
    client = turn(factory)
    with factory.store.write() as conn:
        for module in ("ideas", "browser", "machines", "reviews"):
            conn.execute("INSERT OR REPLACE INTO module_switches VALUES (?, 0)", (module,))
        conn.execute("UPDATE tickets SET state = 'working'")
    factory.open()
    with factory.store.write() as conn:
        conn.execute("UPDATE changes SET head_commit = ?", (B,))

    def summary():
        return factory.web.get(f"/api/tickets/{factory.ticket_id}").json()["ticket"]["evidence_summary"]

    def activity():
        with factory.store.read() as conn:
            return [list(conn.execute(f"SELECT * FROM {table}")) for table in
                    ("tickets", "sessions", "turns", "changes", "outbox", "notifications", "ticket_comments")]

    post(client, "/session-api/report", words="Updated.", scope="existing-visual")
    post(client, PROPOSE, ticket_round=1, target_commit=B, **WORDS)
    assert [g["reason"] for g in summary()["gaps"]] == ["missing_visual", "missing_before", "unassessed"]
    before = attach(client, role="before", state="clean", commit_id=MAIN)
    old = attach(client, role="after", state="clean", commit_id=A, before_id=before)
    video = attach(client, role="after", state="clean", commit_id=A, name="refresh.webm")
    assert summary()["gaps"] == [
        dict(reason="different", files=[old, video], criteria=[], detail=""),
        dict(reason="unassessed", files=[], criteria=[1], detail=""),
    ]
    current = attach(client, role="after", state="clean", commit_id=B, before_id=before)
    report = dict(ticket_round=1, target_commit=B, criterion_id=1, version=1, result="demonstrated",
                  explanation="Checked the screen.")
    post(client, REPORT, **report, file_ids=[video])
    assert summary()["gaps"] == [dict(reason="different", files=[video], criteria=[1], detail="")]
    post(client, ROUTE + "/reuse", evidence_id=video, target_commit=B, reason="Only the tests changed.")
    assert summary()["gaps"] == [] and summary()["reused"] == [video]
    initial = activity()
    post(client, REPORT, **report)
    assert summary()["gaps"] == [dict(reason="unsupported", files=[], criteria=[1], detail="")]
    post(client, REPORT, **report, file_ids=[current])
    assert not summary()["gaps"] and activity() == initial
    with factory.store.write() as conn:
        conn.execute("UPDATE changes SET head_commit = ?", (MAIN,))
    assert summary()["scope"] == "unknown" and summary()["reused"] == []
    assert [g["reason"] for g in summary()["gaps"]] == ["different", "unassessed"]


def test_historical_ticket_with_unclassified_file_has_no_new_warning(factory):
    factory.attach("after.png", "A visual result on main.")
    with factory.store.write() as conn:
        conn.execute("DELETE FROM evidence_details")
        conn.execute("UPDATE tickets SET state = 'done'")
    ticket = factory.web.get(f"/api/tickets/{factory.ticket_id}").json()["ticket"]
    assert "review" not in ticket["evidence"][0] and ticket["evidence_summary"] is None
