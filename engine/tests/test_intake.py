"""GitHub Issues as a ticket source, against a stand-in for GitHub that answers from memory."""

import asyncio
import json
import re
from urllib.parse import parse_qs, unquote, urlsplit

import pytest

from factory import connections, criteria, intake, outbox, sessions, settings, work
from factory.auth import Refused
from factory.engine import Engine
from factory.modules.github import runtime
from factory.modules.github.api import GitHubError
from factory.store import Store, now

BOT = "factory-abc123[bot]"


class Reply:
    def __init__(self, data) -> None:
        self.data = data

    def json(self):
        return self.data


class GitHub:
    """Issues, their comments, their events and their labels, kept in memory. Records every call it gets."""

    bot_name = BOT

    def __init__(self) -> None:
        self.issues: dict[str, dict[int, dict]] = {}  # repository -> number -> issue
        self.comments: dict[tuple[str, int], list[dict]] = {}
        self.events: dict[tuple[str, int], list[dict]] = {}
        self.labels: dict[str, dict[str, dict]] = {}  # repository -> lower-case name -> the label it has
        self.calls: list[tuple[str, str, dict | None]] = []
        self.broken: set[str] = set()  # repositories GitHub refuses to answer for
        self.down = False
        self.lose_answer = False  # make the next issue, then fail as if the answer never arrived
        self.next_id = 9000
        self.clock = 0  # seconds past noon: each thing the factory writes to an issue changes it a second later

    def tick(self) -> str:
        self.clock += 1
        return f"2026-12-20T12:{self.clock // 60:02d}:{self.clock % 60:02d}Z"

    def names(self, ref: str, number: int) -> list[str]:
        """The labels on an issue now, in order."""
        return sorted(label["name"] for label in self.issues[ref][number]["labels"])

    def relabel(self, ref: str, number: int, add=(), remove=(), by: str = "sam", kind: str = "User") -> None:
        """Someone changes an issue's labels, as its events record it."""
        issue = self.issues[ref][number]
        gone = {name.lower() for name in remove}
        issue["labels"] = [label for label in issue["labels"] if label["name"].lower() not in gone]
        issue["updated_at"] = at = self.tick()
        actor = {"login": by, "type": kind}
        for name in remove:
            took = {"event": "unlabeled", "label": {"name": name}, "created_at": at, "actor": actor}
            self.events.setdefault((ref, number), []).append(took)
        for name in add:
            if name.lower() not in {label["name"].lower() for label in issue["labels"]}:
                issue["labels"].append({"name": name})
                put = {"event": "labeled", "label": {"name": name}, "created_at": at, "actor": actor}
                self.events.setdefault((ref, number), []).append(put)

    def issue(
        self, ref: str, number: int, labels=("ready",), state="open", at="2026-12-20T10:00:00Z", ready_by="sam", **more
    ) -> dict:
        """An issue as it stands now. `ready_by` is who put its `ready` label on, as its events record it;
        None leaves no such event."""
        if "ready" in labels and ready_by:
            added = {"event": "labeled", "label": {"name": "ready"}, "created_at": at}
            self.events.setdefault((ref, number), []).append(added | {"actor": {"login": ready_by, "type": "User"}})
        made = {
            "number": number,
            "assignees": [{"login": "sam"}],
            "title": f"Issue {number}",
            "body": "Make it so.",
            "state": state,
            "labels": [{"name": name} for name in labels],
            "user": {"login": "sam", "type": "User"},
            "html_url": f"https://github.com/{ref}/issues/{number}",
            "updated_at": at,
        } | more
        self.issues.setdefault(ref, {})[number] = made
        return made

    def comment(self, ref: str, number: int, login: str, body: str, at: str, kind: str = "User") -> dict:
        self.next_id += 1
        made = {"id": self.next_id, "body": body, "created_at": at, "user": {"login": login, "type": kind}}
        self.comments.setdefault((ref, number), []).append(made)
        if number in self.issues.get(ref, {}):
            self.issues[ref][number]["updated_at"] = at
        return made

    def sent(self, method: str, containing: str = "") -> list[tuple[str, str, dict | None]]:
        return [call for call in self.calls if call[0] == method and containing in call[1]]

    async def installed(self, installation_id, method, path, body=None):
        assert installation_id == 42
        return await self._call(method, path, body)

    async def _call(self, method: str, path: str, body: dict | None = None) -> Reply:
        self.calls.append((method, path, body))
        url = urlsplit(path)
        asked = {name: values[0] for name, values in parse_qs(url.query).items()}
        found = re.fullmatch(
            r"/repos/([^/]+/[^/]+)/(issues|labels)(?:/(\d+)(?:/(comments|events|labels|assignees)(?:/([^/]+))?)?)?",
            url.path,
        )
        assert found, path
        ref, what, number, part = found[1], found[2], int(found[3]) if found[3] else None, found[4]
        if self.down:
            raise GitHubError(503, "Service unavailable")
        if ref in self.broken:
            raise GitHubError(404, "Not Found")
        if what == "labels":  # the repository's own labels
            have = self.labels.setdefault(ref, {})
            if method == "GET":
                return Reply(self._page(list(have.values()), asked))
            assert method == "POST", path
            if body["name"].lower() in have:
                raise GitHubError(422, "Validation Failed")
            have[body["name"].lower()] = dict(body)
            return Reply(body)
        if method == "GET" and number is None:
            issues = sorted(self.issues.get(ref, {}).values(), key=lambda i: i["updated_at"])
            if asked.get("since"):
                issues = [i for i in issues if i["updated_at"] >= asked["since"]]
            if asked.get("state") == "open":
                issues = [i for i in issues if i["state"] == "open"]
            if asked.get("creator"):
                issues = [i for i in issues if i["user"]["login"] == asked["creator"]]
            counted = [i | {"comments": len(self.comments.get((ref, i["number"]), []))} for i in issues]
            return Reply(self._page(counted, asked))
        if method == "POST" and number is None:  # the factory makes an issue, as its App
            number = max(self.issues.get(ref, {}), default=0) + 1
            made = self.issue(ref, number, labels=(), at=self.tick(), title=body["title"], body=body["body"])
            made["assignees"] = [{"login": name} for name in body.get("assignees", [])]
            made["user"] = {"login": BOT, "type": "Bot"}
            self.relabel(ref, number, add=body.get("labels") or (), by=BOT, kind="Bot")
            if self.lose_answer:
                self.lose_answer = False
                raise GitHubError(502, "Bad gateway")
            return Reply(made)
        if number not in self.issues.get(ref, {}) and part != "comments":
            raise GitHubError(404, "Not Found")
        if method == "GET" and part == "comments":
            return Reply(self._page(self.comments.get((ref, number), []), asked))
        if method == "GET" and part == "events":
            return Reply(self._page(self.events.get((ref, number), []), asked))
        if method == "GET" and part == "labels":
            return Reply(self._page(self.issues[ref][number]["labels"], asked))
        if method == "GET":
            return Reply(self.issues[ref][number])
        if method == "POST" and part == "assignees":
            issue = self.issues[ref][number]
            issue["assignees"].extend({"login": name} for name in body["assignees"])
            issue["updated_at"] = self.tick()
            return Reply(issue)
        if method == "POST" and part == "comments":
            return Reply(self.comment(ref, number, BOT, body["body"], "2026-12-20T12:00:00Z", kind="Bot"))
        if method == "POST" and part == "labels":
            self.relabel(ref, number, add=body["labels"], by=BOT, kind="Bot")
            return Reply(self.issues[ref][number]["labels"])
        if method == "DELETE" and part == "labels" and found[5]:
            name = unquote(found[5])
            if name.lower() not in {label["name"].lower() for label in self.issues[ref][number]["labels"]}:
                raise GitHubError(404, "Label does not exist")
            self.relabel(ref, number, remove=[name], by=BOT, kind="Bot")
            return Reply(self.issues[ref][number]["labels"])
        if method == "PATCH" and part is None:
            self.issues[ref][number] |= body | {"updated_at": self.tick()}
            return Reply(self.issues[ref][number])
        raise AssertionError(f"not a call the factory should make: {method} {path}")

    @staticmethod
    def _page(items: list, asked: dict) -> list:
        size, page = int(asked.get("per_page", 30)), int(asked.get("page", 1))
        return items[(page - 1) * size : page * size]


class Factory:
    """An Engine whose one connection to GitHub is the stand-in."""

    def __init__(self, store, tmp_path, settings: dict | None = None) -> None:
        self.store, self.github = store, GitHub()
        self.engine = Engine(store, tmp_path)
        self.poked = 0
        self.engine.poke = self._poke
        installation = {"installation_id": 42, "slug": "factory-abc123"}
        with store.write() as conn:
            self.connection_id = conn.execute(
                "INSERT INTO connections (kind, role, label, settings, created_at) "
                "VALUES ('github', 'code_host', 'GitHub', ?, ?)",
                (json.dumps(installation | (settings or {"account": "sam"})), now()),
            ).lastrowid
        self.engine._hosts[self.connection_id] = self.github
        runtime(self.engine).apps[self.connection_id] = self.github

    def _poke(self) -> None:
        self.poked += 1

    def project(self, name: str = "Demo", ref: str = "sam/demo", issues: bool = True) -> int:
        with self.store.write() as conn:
            project_id = work.add_project(conn, name)
            work.add_repo(conn, project_id, self.connection_id, ref, "main", issues=issues)
        return project_id

    def repo(self, project_id: int) -> int:
        """The one repository of a project made here: what its issues are read and written by."""
        [row] = self.rows("SELECT id FROM repos WHERE project_id = ?", project_id)
        return row["id"]

    def ticket(self, project_id: int, number: int, state: str = "working") -> int:
        """A ticket that was taken from an issue earlier."""
        [repo] = self.rows("SELECT host_ref FROM repos WHERE project_id = ?", project_id)
        if number not in self.github.issues.get(repo["host_ref"], {}):
            self.github.issue(repo["host_ref"], number)
        with self.store.write() as conn:
            ticket_id = work.add_ticket(
                conn, project_id, f"Issue {number}", "Make it so.", "", "sam", True, source="github", key=f"#{number}",
                issue=number,
            )  # fmt: skip
            work.set_state(conn, ticket_id, state)
        return ticket_id

    def poll(self) -> None:
        asyncio.run(intake.poll(self.engine))

    def show(self) -> None:
        asyncio.run(intake.show(self.engine))

    def rows(self, sql: str, *args) -> list[dict]:
        with self.store.read() as conn:
            return [dict(row) for row in conn.execute(sql, args)]

    def tickets(self) -> list[dict]:
        return self.rows("SELECT * FROM tickets ORDER BY id")

    def said(self, ticket_id: int) -> list[str]:
        """What the factory itself said on a ticket."""
        return [c["body"] for c in self.comments(ticket_id) if c["who"] == "factory"]

    def pick(self, ticket_id: int) -> tuple:
        [ticket] = self.rows("SELECT agent, model, level FROM tickets WHERE id = ?", ticket_id)
        return ticket["agent"], ticket["model"], ticket["level"]

    def comments(self, ticket_id: int) -> list[dict]:
        return self.rows("SELECT * FROM ticket_comments WHERE ticket_id = ? ORDER BY id", ticket_id)


@pytest.fixture
def factory(store, tmp_path, monkeypatch) -> Factory:
    monkeypatch.setattr(intake, "POLL_EVERY", 0.0)  # these tests read again straight away
    monkeypatch.setattr(intake, "RETRY_AFTER", 0.0)
    intake.problems.clear()
    return Factory(store, tmp_path)


# --- reading ------------------------------------------------------------------------------------


def test_a_ready_issue_becomes_a_queued_ticket_once(factory):
    project_id = factory.project()
    factory.github.issue("sam/demo", 12, labels=("ready", "approval", "priority"), title="Add a line")
    factory.poll()
    factory.poll()
    [ticket] = factory.tickets()
    assert (ticket["project_id"], ticket["source"], ticket["key"]) == (project_id, "github", "#12")
    assert ticket["state"] == "ready"
    assert (ticket["title"], ticket["wanted"], ticket["created_by"]) == ("Add a line", "Make it so.", "sam")
    assert ticket["url"] == "https://github.com/sam/demo/issues/12"
    assert (ticket["approval"], ticket["priority"]) == (1, 1)
    assert factory.poked == 1
    assert intake.problems == {}


def test_an_issue_with_no_body_wants_its_title_and_plain_labels_set_nothing(factory):
    factory.project()
    factory.github.issue("sam/demo", 3, title="Fix the header", body=None)
    factory.poll()
    [ticket] = factory.tickets()
    assert (ticket["wanted"], ticket["approval"], ticket["priority"]) == ("Fix the header", 0, 0)


def test_issues_that_are_not_ready_open_issues_make_no_ticket(factory):
    factory.project()
    factory.github.issue("sam/demo", 1, labels=("bug",))
    factory.github.issue("sam/demo", 2, state="closed")
    factory.github.issue("sam/demo", 3, pull_request={"url": "https://api.github.com/repos/sam/demo/pulls/3"})
    factory.poll()
    assert factory.tickets() == []
    assert factory.poked == 0


def test_a_repository_whose_issues_are_not_taken_is_not_asked(factory):
    factory.project(issues=False)
    factory.github.issue("sam/demo", 1)
    factory.poll()
    assert factory.tickets() == []
    assert factory.github.calls == []


def test_issues_are_asked_for_once_a_minute_and_from_the_cursor(factory, monkeypatch):
    project_id = factory.project()
    factory.github.issue("sam/demo", 1, at="2026-12-20T10:00:00Z")
    factory.poll()
    [first] = factory.github.sent("GET", "/issues?")
    assert "state=open" in first[1] and "since=" not in first[1] and "per_page=100" in first[1]
    [repo] = factory.rows("SELECT issues_cursor FROM repos WHERE project_id = ?", project_id)
    assert repo["issues_cursor"] == "2026-12-20T09:58:00Z"  # the newest change seen, less the overlap

    factory.poll()
    second = factory.github.sent("GET", "/issues?")[1]
    assert "state=all" in second[1] and "since=2026-12-20T09:58:00Z" in second[1]
    assert factory.github.sent("GET", "/comments") == []  # the issue came back unchanged: not looked at again

    monkeypatch.setattr(intake, "POLL_EVERY", 60.0)
    factory.poll()
    assert len(factory.github.sent("GET", "/issues?")) == 2


def test_an_owners_comment_is_taken_once_and_others_are_not(factory):
    project_id = factory.project()
    factory.github.issue("sam/demo", 12)
    factory.poll()
    [ticket] = factory.tickets()
    with factory.store.write() as conn:  # an agent asked the owner something and is waiting
        account = conn.execute(
            "INSERT INTO accounts (agent, label, kind, created_at) VALUES ('fake', 'Fake', 'none', ?)", (now(),)
        ).lastrowid
        repo = conn.execute("SELECT id FROM repos WHERE project_id = ?", (project_id,)).fetchone()["id"]
        conn.execute(
            "INSERT INTO sessions (ticket_id, repo_id, account_id, agent, state, branch, question, started_at) "
            "VALUES (?, ?, ?, 'fake', 'needs_owner', 'factory/1', 'Blue or green?', ?)",
            (ticket["id"], repo, account, now()),
        )
        work.set_state(conn, ticket["id"], "needs_owner")

    theirs = factory.github.comment("sam/demo", 12, "Sam", "Blue.", "2026-12-20T10:05:00Z")
    factory.github.comment("sam/demo", 12, "stranger", "Make it red!", "2026-12-20T10:06:00Z")
    factory.github.comment("sam/demo", 12, "sam", "I am a bot wearing the owner's name.", "2026-12-20T10:07:00Z", "Bot")
    factory.github.comment("sam/demo", 12, BOT, "Working on it.", "2026-12-20T10:08:00Z", "Bot")
    factory.poll()
    factory.github.issue("sam/demo", 12, at="2026-12-20T10:09:00Z")  # the issue changes again, with nothing new said
    factory.poll()

    [comment] = factory.comments(ticket["id"])
    assert (comment["who"], comment["author"], comment["body"]) == ("owner", "Sam", "Blue.")
    assert comment["source_ref"] == str(theirs["id"])
    [session] = factory.rows("SELECT state, pending_message FROM sessions")
    assert session["state"] == "queued" and "Blue." in session["pending_message"]
    assert factory.poked == 2  # the new ticket, then the answer

    factory.show()  # a comment that came from the issue is never posted back to it
    assert factory.github.sent("POST", "/comments") == []


def test_owners_can_be_listed_on_the_connection(store, tmp_path, monkeypatch):
    monkeypatch.setattr(intake, "POLL_EVERY", 0.0)
    factory = Factory(store, tmp_path, {"account": "acme", "owners": ["sam", "Alex"]})
    project_id = factory.project(ref="acme/demo")
    ticket_id = factory.ticket(project_id, 5)
    factory.github.issue("acme/demo", 5)
    factory.github.comment("acme/demo", 5, "alex", "Yes.", "2026-12-20T10:05:00Z")
    factory.github.comment("acme/demo", 5, "acme", "No.", "2026-12-20T10:06:00Z")
    factory.poll()
    assert [c["body"] for c in factory.comments(ticket_id)] == ["Yes."]


def test_a_reopened_issue_with_a_new_comment_is_a_follow_up(factory):
    project_id = factory.project()
    ticket_id = factory.ticket(project_id, 12, state="done")
    with factory.store.write() as conn:
        conn.execute("UPDATE ticket_phases SET at = '2026-12-20T09:00:00Z' WHERE ticket_id = ?", (ticket_id,))
        conn.execute("UPDATE repos SET issues_cursor = '2026-12-20T09:00:00Z' WHERE project_id = ?", (project_id,))
    factory.github.issue("sam/demo", 12, state="closed")
    factory.github.comment("sam/demo", 12, "sam", "Thanks!", "2026-12-20T10:01:00Z")
    factory.poll()
    assert factory.tickets()[0]["state"] == "done"  # a comment on a closed issue is only a comment

    factory.github.issues["sam/demo"][12]["state"] = "open"
    factory.github.events[("sam/demo", 12)] = [{"event": "reopened", "created_at": "2026-12-20T10:10:01Z"}]
    theirs = factory.github.comment("sam/demo", 12, "sam", "Make the line bold too.", "2026-12-20T10:10:00Z")
    factory.poll()
    factory.poll()

    [ticket] = factory.tickets()
    assert (ticket["state"], ticket["round"]) == ("ready", 2)
    said = factory.comments(ticket_id)
    assert [c["body"] for c in said] == ["Thanks!", "Make the line bold too."]
    assert said[1]["source_ref"] == str(theirs["id"])


def test_only_a_ticket_whose_change_merged_can_be_followed_up(factory):
    project_id = factory.project(issues=False)
    with factory.store.write() as conn:
        shipped = work.add_ticket(conn, project_id, "Add a line", "One line.", "", "Sam", True)
        review = work.add_ticket(conn, project_id, "A look back", "Look.", "", "Sam", True)
        conn.execute("UPDATE tickets SET kind = 'review' WHERE id = ?", (review,))  # done with no change of its own
        for ticket_id in (shipped, review):
            work.set_state(conn, ticket_id, "done")
        choice = work.add_choice(conn, review, "File it?", ["Yes", "No"])
        with pytest.raises(Refused) as refused:
            work.follow_up(conn, review, "Sam", "More.")
        assert refused.value.code == "no_change_to_follow"
        work.settle_choice(conn, choice, "Yes", "Sam")  # an answer there is kept as the owner's words
        work.follow_up(conn, shipped, "Sam", "Make it bold.")
    states = {ticket["id"]: (ticket["state"], ticket["round"]) for ticket in factory.tickets()}
    assert states == {shipped: ("ready", 2), review: ("done", 1)}
    assert [c["body"] for c in factory.comments(review)] == ['On your question "File it?" I choose: Yes']


def test_a_ready_label_queues_a_draft(factory):
    project_id = factory.project()
    ticket_id = factory.ticket(project_id, 7, state="draft")
    factory.github.issue("sam/demo", 7, labels=("ready",))
    factory.poll()
    assert factory.tickets()[0]["state"] == "ready"
    assert factory.comments(ticket_id) == []


def test_one_repositorys_github_error_does_not_stop_another(factory):
    broken = factory.project("Broken", "sam/gone")
    fine = factory.project("Fine", "sam/fine")
    factory.github.broken.add("sam/gone")
    factory.github.issue("sam/fine", 4)
    factory.poll()
    assert [(t["project_id"], t["key"]) for t in factory.tickets()] == [(fine, "#4")]
    assert list(intake.problems) == [factory.repo(broken)] and "404" in intake.problems[factory.repo(broken)]

    factory.github.broken.clear()
    factory.github.issue("sam/gone", 9)
    factory.poll()
    assert intake.problems == {}
    assert [t["key"] for t in factory.tickets()] == ["#4", "#9"]


def test_a_ready_label_from_someone_who_is_not_an_owner_queues_nothing_and_says_why(factory):
    factory.project()
    factory.github.issue("sam/demo", 12, ready_by="stranger")
    factory.github.issue("sam/demo", 13, ready_by=None)  # its events do not say who

    factory.poll()

    by_stranger, unknown = factory.tickets()
    assert (by_stranger["state"], unknown["state"]) == ("draft", "draft")
    [said] = factory.comments(by_stranger["id"])
    assert said["who"] == "factory" and "stranger added the label and is not an owner" in said["body"]
    assert "does not say who added the label" in factory.comments(unknown["id"])[0]["body"]

    # The issue changes again with the same label: nothing is queued, and nothing is said twice.
    factory.github.issue("sam/demo", 12, ready_by=None, at="2026-12-20T10:01:00Z")
    factory.poll()
    assert factory.tickets()[0]["state"] == "draft" and len(factory.comments(by_stranger["id"])) == 1

    # An owner puts the label on: now it is queued.
    factory.github.issue("sam/demo", 12, ready_by="Sam", at="2026-12-20T10:02:00Z")
    factory.poll()
    assert factory.tickets()[0]["state"] == "ready"


def test_a_github_app_installed_on_an_organisation_has_no_owner_until_some_are_listed(store, tmp_path, monkeypatch):
    monkeypatch.setattr(intake, "POLL_EVERY", 0.0)
    factory = Factory(store, tmp_path, {"account": "acme", "account_type": "Organization"})
    factory.project(ref="acme/demo")
    factory.github.issue("acme/demo", 5, ready_by="acme")
    factory.poll()
    assert factory.tickets()[0]["state"] == "draft"
    assert "No owner is listed for this connection" in factory.comments(factory.tickets()[0]["id"])[0]["body"]

    connections.set_owners(factory.engine, factory.connection_id, ["@Alex", "alex", "sam"], "sam")
    assert connections.one(factory.engine, factory.connection_id)["owners"] == ["Alex", "sam"]
    factory.github.issue("acme/demo", 5, ready_by="alex", at="2026-12-20T10:01:00Z")
    factory.poll()
    assert factory.tickets()[0]["state"] == "ready"
    with pytest.raises(Refused) as refused:
        connections.set_owners(factory.engine, factory.connection_id, ["not a name"])
    assert refused.value.code == "bad_owner"


def test_taking_ready_off_before_a_session_starts_takes_the_ticket_out_of_the_queue(factory):
    factory.project()
    factory.github.issue("sam/demo", 12)
    factory.poll()
    assert factory.tickets()[0]["state"] == "ready"

    factory.github.issue("sam/demo", 12, labels=(), at="2026-12-20T10:01:00Z")
    factory.poll()

    [ticket] = factory.tickets()
    assert ticket["state"] == "draft"
    phases = factory.rows("SELECT state, by FROM ticket_phases WHERE ticket_id = ? ORDER BY id", ticket["id"])
    assert phases == [
        {"state": "draft", "by": "sam"},
        {"state": "ready", "by": "GitHub"},
        {"state": "draft", "by": "GitHub"},
    ]

    # Queued from the Console, the label's absence takes nothing back: only its removal does.
    with factory.store.write() as conn:
        work.start(conn, ticket["id"], "Sam")
    factory.github.issue("sam/demo", 12, labels=("bug",), at="2026-12-20T10:02:00Z")
    factory.poll()
    assert factory.tickets()[0]["state"] == "ready"

    # And once a session has started, the label is no longer what holds the work.
    with factory.store.write() as conn:
        work.set_state(conn, ticket["id"], "working")
    factory.github.issue("sam/demo", 12, labels=(), at="2026-12-20T10:03:00Z")
    factory.poll()
    assert factory.tickets()[0]["state"] == "working"


def test_an_edited_issue_is_read_until_work_starts_and_a_closed_one_closes_its_ticket(factory):
    project_id = factory.project()
    factory.github.issue("sam/demo", 12, labels=())
    queued = factory.ticket(project_id, 12, state="ready")
    started = factory.ticket(project_id, 13, state="working")

    factory.github.issue("sam/demo", 12, labels=(), title="A better title", body="Make it better.")
    factory.github.issue("sam/demo", 13, labels=(), title="Too late", body="Changed my mind.")
    factory.poll()
    first, second = factory.tickets()
    assert (first["title"], first["wanted"]) == ("A better title", "Make it better.")
    assert (second["title"], second["wanted"]) == ("Issue 13", "Make it so.")  # an agent has started: comment instead

    with factory.store.write() as conn:  # a session is waiting on the second
        account = conn.execute(
            "INSERT INTO accounts (agent, label, kind, created_at) VALUES ('fake', 'Fake', 'none', ?)", (now(),)
        ).lastrowid
        repo = conn.execute("SELECT id FROM repos WHERE project_id = ?", (project_id,)).fetchone()["id"]
        conn.execute(
            "INSERT INTO sessions (ticket_id, repo_id, account_id, agent, state, branch, started_at) "
            "VALUES (?, ?, ?, 'fake', 'needs_owner', 'factory/2', ?)",
            (started, repo, account, now()),
        )
    factory.github.issue("sam/demo", 12, labels=(), state="closed", at="2026-12-20T10:05:00Z")
    factory.github.issue("sam/demo", 13, labels=(), state="closed", at="2026-12-20T10:05:00Z")
    factory.poll()

    assert [t["state"] for t in factory.tickets()] == ["closed", "closed"]
    [session] = factory.rows("SELECT state, end_reason FROM sessions")
    assert session["state"] == "failed" and "closed" in session["end_reason"]
    assert queued and factory.github.sent("PATCH") == []  # the factory closes no issue for a closed ticket


def test_a_ticket_closed_from_its_issue_keeps_who_closed_the_issue_and_how(factory):
    project_id = factory.project()
    factory.github.issue("sam/demo", 12, labels=())
    factory.github.issue("sam/demo", 13, labels=())
    factory.ticket(project_id, 12, state="ready")
    factory.ticket(project_id, 13, state="ready")
    factory.poll()
    closer = {"closed_by": {"login": "sam", "type": "User"}, "state_reason": "not_planned"}
    factory.github.issue("sam/demo", 12, labels=(), state="closed", at="2026-12-20T10:05:00Z", **closer)
    factory.github.issue("sam/demo", 13, labels=(), state="closed", at="2026-12-20T10:05:00Z")
    factory.poll()

    assert [t["state"] for t in factory.tickets()] == ["closed", "closed"]
    moves = factory.rows("SELECT by, why FROM ticket_phases WHERE state = 'closed' ORDER BY ticket_id")
    assert [(m["by"], m["why"]) for m in moves] == [
        ("GitHub", "its issue #12 was closed there by sam, as not planned"),
        ("GitHub", "its issue #13 was closed there by someone the issue does not name"),
    ]


# --- writing ------------------------------------------------------------------------------------


def test_the_agents_comment_is_posted_to_the_issue_once(factory):
    project_id = factory.project()
    ticket_id = factory.ticket(project_id, 12)
    apart = factory.project("Apart", "sam/apart", issues=False)
    with factory.store.write() as conn:  # a ticket of a project that takes no issues has no issue to post to
        other = work.add_ticket(conn, apart, "Console ticket", "Something.", "", "Sam", False)
        work.comment(conn, other, "agent", "fake", "Not for GitHub.")
        work.comment(conn, ticket_id, "agent", "fake", "I added the line.")
        work.comment(conn, ticket_id, "factory", "Factory", "The checks passed.")
    factory.show()
    factory.show()

    posts = factory.github.sent("POST", "/comments")
    assert [(path, body) for _, path, body in posts] == [
        ("/repos/sam/demo/issues/12/comments", {"body": "I added the line."}),
        ("/repos/sam/demo/issues/12/comments", {"body": "The checks passed."}),
    ]
    assert all(c["source_ref"] for c in factory.comments(ticket_id))
    assert factory.comments(other)[0]["source_ref"] is None

    factory.github.issue("sam/demo", 12, at="2026-12-20T12:00:00Z")
    factory.poll()  # the factory's own comments are never read back as the owner's
    assert len(factory.comments(ticket_id)) == 2


def test_a_console_comment_is_posted_with_the_owners_name(factory):
    project_id = factory.project()
    ticket_id = factory.ticket(project_id, 12)
    with factory.store.write() as conn:
        work.owner_said(conn, ticket_id, "Sam", "Use blue.")
    factory.show()
    factory.show()
    [(_, path, body)] = factory.github.sent("POST", "/comments")
    assert path == "/repos/sam/demo/issues/12/comments"
    assert body == {"body": "**Sam** said in the Console:\n\nUse blue."}


def test_a_done_ticket_closes_its_issue_once(factory):
    project_id = factory.project()
    factory.ticket(project_id, 12, state="done")
    factory.ticket(project_id, 13, state="working")
    factory.github.issue("sam/demo", 12)
    factory.github.issue("sam/demo", 13)
    factory.show()
    factory.show()
    [(_, path, body)] = factory.github.sent("PATCH")
    assert path == "/repos/sam/demo/issues/12" and body["state"] == "closed"
    assert factory.github.issues["sam/demo"][12]["state"] == "closed"
    assert factory.github.issues["sam/demo"][13]["state"] == "open"
    asked = [path for _, path, _ in factory.github.sent("GET", "/issues/12") if "/labels" not in path]
    assert len(asked) == 3  # assignment before publishing state, then issue and events before closing


def test_an_issue_the_owner_reopened_is_not_closed_again(factory):
    project_id = factory.project()
    ticket_id = factory.ticket(project_id, 12, state="done")
    with factory.store.write() as conn:
        conn.execute("UPDATE ticket_phases SET at = '2026-12-20T09:00:00Z' WHERE ticket_id = ?", (ticket_id,))
    factory.github.issue("sam/demo", 12)
    factory.github.events[("sam/demo", 12)] = [{"event": "reopened", "created_at": "2026-12-20T10:10:00Z"}]
    factory.show()
    assert factory.github.sent("PATCH") == []


def test_a_failed_post_is_tried_again_and_does_not_stop_another_repository(factory):
    one, two = factory.project("One", "sam/one"), factory.project("Two", "sam/two")
    first, second = factory.ticket(one, 1), factory.ticket(two, 2)
    with factory.store.write() as conn:
        work.comment(conn, first, "agent", "fake", "Done with one.")
        work.comment(conn, second, "agent", "fake", "Done with two.")
    factory.github.broken.add("sam/one")
    factory.show()
    assert [path for _, path, _ in factory.github.sent("POST", "/comments")] == [
        "/repos/sam/two/issues/2/comments",
    ]
    assert factory.comments(first)[0]["source_ref"] is None
    assert factory.comments(second)[0]["source_ref"]
    assert "404" in intake.problems[factory.repo(one)] and factory.repo(two) not in intake.problems

    factory.github.broken.clear()
    factory.show()
    factory.show()
    assert len(factory.github.sent("POST", "/comments")) == 2
    assert factory.comments(first)[0]["source_ref"]
    assert intake.problems == {}


def test_when_github_is_down_posting_waits_before_trying_again(factory, monkeypatch):
    monkeypatch.setattr(intake, "RETRY_AFTER", 60.0)
    project_id = factory.project()
    ticket_id = factory.ticket(project_id, 12)
    with factory.store.write() as conn:
        work.comment(conn, ticket_id, "agent", "fake", "One.")
        work.comment(conn, ticket_id, "agent", "fake", "Two.")
    factory.github.down = True
    factory.show()
    factory.show()
    assert not factory.github.sent("POST", "/comments")  # failed to verify assignment
    assert "503" in intake.problems[factory.repo(project_id)]


# --- the ideas repository -----------------------------------------------------------------------


def test_an_issue_in_the_ideas_repository_becomes_an_idea_and_ready_starts_exploring_it(factory):
    with factory.store.write() as conn:
        work.choose_ideas_repo(conn, factory.connection_id, "sam/ideas", "main")
        ideas = work.ideas_repo(conn)
    assert ideas["issues"] == 1  # on from the start, as GitHub has issues
    factory.github.issue("sam/ideas", 3, labels=(), title="Opening hours", body="Show when we open.")
    factory.github.issue("sam/ideas", 4, labels=(), state="closed")

    factory.poll()

    [idea] = factory.tickets()
    assert (idea["kind"], idea["state"], idea["project_id"]) == ("idea", "draft", ideas["project_id"])
    assert (idea["source"], idea["key"], idea["title"], idea["wanted"]) == (
        "github", "#3", "Opening hours", "Show when we open."
    )  # fmt: skip
    with factory.store.read() as conn:
        assert work.ticket_view(conn, idea["id"])["project"] is None and work.projects(conn) == []

    factory.github.issue("sam/ideas", 3, labels=("ready",), at="2026-12-20T10:01:00Z")
    factory.poll()
    assert [t["state"] for t in factory.tickets()] == ["ready"]

    # The owner's comment on the issue reaches the exploring session as their words.
    with factory.store.write() as conn:
        account = conn.execute(
            "INSERT INTO accounts (agent, label, kind, created_at) VALUES ('fake', 'Fake', 'none', ?)", (now(),)
        ).lastrowid
        conn.execute(
            "INSERT INTO sessions (ticket_id, repo_id, account_id, agent, state, branch, question, started_at) "
            "VALUES (?, ?, ?, 'fake', 'needs_owner', 'factory/1', 'Footer or page?', ?)",
            (idea["id"], ideas["repo_id"], account, now()),
        )
        work.set_state(conn, idea["id"], "needs_owner")
        work.comment(conn, idea["id"], "agent", "fake", "Round 1: Two ways to show them.\n\nFooter or page?")
    factory.github.comment("sam/ideas", 3, "sam", "The footer.", "2026-12-20T10:05:00Z")
    factory.poll()
    [session] = factory.rows("SELECT state, pending_message FROM sessions")
    assert session["state"] == "queued" and "The footer." in session["pending_message"]

    # And the round is shown on the issue, once. The owner's own comment is not posted back.
    factory.show()
    factory.show()
    [posted] = factory.github.sent("POST", "/comments")
    assert posted[1] == "/repos/sam/ideas/issues/3/comments" and posted[2]["body"].startswith("Round 1: Two ways")


def test_an_idea_of_a_project_is_never_an_issue_and_can_start(factory):
    project_id = factory.project()
    with factory.store.write() as conn:
        idea = work.add_ticket(conn, project_id, "An idea", "Sketch", "", "Sam", True, kind="idea")
        ship = work.add_ticket(conn, project_id, "A ticket", "Make it", "", "Sam", False)
        listed = {t["id"]: t for t in work.tickets(conn)}
        view = work.ticket_view(conn, idea)
    factory.show()
    made = factory.rows("SELECT json_extract(payload, '$.ticket_id') AS id FROM outbox WHERE kind = 'issue_create'")
    assert made == [{"id": ship}]
    assert len(factory.github.sent("POST", "/sam/demo/issues")) == 1  # the ticket's, and none for the idea
    assert "worker" not in listed[idea] and "worker" not in view and view["issue"] is None
    with factory.store.read() as conn:
        assert intake.can_dispatch(factory.engine, conn, idea)  # no issue is waited for before it starts


def test_ideas_are_not_taken_from_issues_once_that_is_turned_off(factory):
    with factory.store.write() as conn:
        work.choose_ideas_repo(conn, factory.connection_id, "sam/ideas", "main")
        work.ideas_settings(conn, {"issues": False})
    factory.github.issue("sam/ideas", 3, labels=("ready",))

    factory.poll()

    assert factory.tickets() == [] and factory.github.calls == []


# --- labels: the factory's state, and the owner's settings ---------------------------------------


def test_a_move_puts_one_state_label_on_the_issue_and_one_changed_by_hand_is_put_right(factory):
    factory.project()
    factory.github.issue("sam/demo", 12)
    factory.poll()
    factory.show()
    [ticket] = factory.tickets()
    assert factory.github.names("sam/demo", 12) == ["foreman", "ready", "state:up-next"]
    made = factory.github.labels["sam/demo"]["state:up-next"]  # made on the repository, to be told from the owner's
    assert made["color"] == intake.STATE_COLOUR and made["description"].startswith("Factory:")
    assert {"ready", "approval", "priority", "prototype", "agent:claude", "level:high"} <= set(
        factory.github.labels["sam/demo"]
    )

    with factory.store.write() as conn:
        work.set_state(conn, ticket["id"], "working")
    factory.show()
    factory.show()
    assert factory.github.names("sam/demo", 12) == [
        "foreman",
        "ready",
        "state:working",
    ]  # the old one is off, `ready` stays

    # Someone changes the state label by hand. The right one comes back, and nothing else happens.
    factory.github.relabel("sam/demo", 12, add=["state:done"], remove=["state:working"])
    factory.poll()
    assert factory.tickets()[0]["state"] == "working" and factory.comments(ticket["id"]) == []
    factory.show()
    assert factory.github.names("sam/demo", 12) == ["foreman", "ready", "state:working"]

    # A project that no longer takes its tickets from issues: the issue stays, and nothing more is written.
    with factory.store.write() as conn:
        conn.execute("UPDATE repos SET issues = 0")
        work.set_state(conn, ticket["id"], "needs_owner")
        work.comment(conn, ticket["id"], "agent", "fake", "Blue or green?")
    calls = len(factory.github.calls)
    factory.show()
    assert len(factory.github.calls) == calls


@pytest.fixture
def routed(factory):
    factory.project()
    routes = {
        difficulty: {
            "order": ["claude"],
            "mappings": {"claude": {"agent": "claude", "model": "opus", "level": "high"}},
        }
        for difficulty in ("simple", "normal", "hard", "premium")
    }
    with factory.store.write() as conn:
        settings.change(conn, {"model_routing": routes}, "Sam", factory.engine.adapters, set())
    return factory


@pytest.mark.parametrize(
    "before_reopen, added, actor, expected",
    [(False, [], "sam", None), (True, ["difficulty:hard"], "sam", "hard"), (True, [], "stranger", "premium")],
)
def test_follow_up_uses_verified_routing_edits_even_while_done(routed, before_reopen, added, actor, expected):
    gh = routed.github
    issue = gh.issue("sam/demo", 12, labels=["ready", "approval"])
    gh.relabel("sam/demo", 12, add=["difficulty:premium"])
    routed.poll()
    [ticket] = routed.tickets()
    assert ticket["difficulty"] == "premium"
    with routed.store.write() as conn:
        work.set_state(conn, ticket["id"], "done")
        conn.execute("UPDATE ticket_phases SET at = '2026-12-20T09:00:00Z' WHERE ticket_id = ?", (ticket["id"],))
    issue["state"] = "closed"
    gh.relabel("sam/demo", 12, add=added, remove=["difficulty:premium", "approval"], by=actor)
    if before_reopen:
        routed.poll()
        assert routed.tickets()[0]["state"] == "done"
    issue["state"] = "open"
    gh.events["sam/demo", 12].append({"event": "reopened", "created_at": gh.tick()})
    gh.comment("sam/demo", 12, "sam", "Make the line bold.", gh.tick())
    routed.poll()
    [follow] = routed.tickets()
    assert (follow["state"], follow["round"], follow["approval"]) == ("ready", 2, 1)
    assert follow["difficulty"] == expected
    if actor == "stranger":
        assert "owner" in routed.said(ticket["id"])[-1]


def test_issue_routing_labels_are_provisioned_and_conflicts_keep_an_exact_pick(factory):
    factory.project()
    gh = factory.github
    gh.issue("sam/demo", 12, labels=("ready", "agent:claude", "model:opus"))
    factory.poll()
    factory.show()
    assert {"difficulty:simple", "difficulty:normal", "difficulty:hard", "difficulty:premium"} <= set(
        gh.labels["sam/demo"]
    )
    gh.relabel("sam/demo", 12, add=["difficulty:premium"])
    factory.poll()
    [ticket] = factory.tickets()
    assert factory.pick(ticket["id"]) == ("claude", "opus", None)
    assert ticket["difficulty"] is None
    assert "model:" in factory.said(ticket["id"])[-1]


def test_a_stale_label_event_does_not_verify_a_later_request(factory):
    repo_id = factory.repo(factory.project())
    gh = factory.github
    gh.issue("sam/demo", 12)
    gh.relabel("sam/demo", 12, add=["difficulty:premium"])
    gh.relabel("sam/demo", 12, remove=["difficulty:premium"])
    gh.relabel("sam/demo", 12, add=["difficulty:premium"], by="stranger")
    events = gh.events["sam/demo", 12]
    for event in events:
        event["created_at"] = events[0]["created_at"]  # GitHub timestamps have only second precision
    client = intake._inbox_source(factory.engine, repo_id)
    assert not asyncio.run(client.label_actor(12, "difficulty:premium")).owner
    events.pop()  # no evidence of a fresh add after removal
    assert not asyncio.run(client.label_actor(12, "difficulty:premium")).owner


def test_only_an_owner_or_factory_can_request_issue_routing(routed):
    gh = routed.github
    for number, by, kind in [(1, "sam", "User"), (2, BOT, "Bot"), (3, "stranger", "User"), (4, "other", "Bot")]:
        gh.issue("sam/demo", number)
        gh.relabel("sam/demo", number, add=["Difficulty:Premium", "agent:claude"], by=by, kind=kind)
    gh.issue("sam/demo", 5, labels=("ready", "difficulty:premium"), at=gh.tick())  # no label event
    routed.poll()
    assert [(t["difficulty"], t["routing_agent"], t["agent"]) for t in routed.tickets()] == [
        ("premium", "claude", None), ("premium", "claude", None),
        (None, None, None), (None, None, None), (None, None, None),
    ]  # fmt: skip
    for ticket in routed.tickets()[2:]:
        assert ticket["state"] == "ready"
        assert "owner" in routed.said(ticket["id"])[-1]


def test_an_unrecognized_restriction_does_not_become_unrestricted_premium(routed):
    gh = routed.github
    gh.issue("sam/demo", 12)
    gh.relabel("sam/demo", 12, add=["difficulty:premium", "agent:cluade"])
    routed.poll()
    [ticket] = routed.tickets()
    assert ticket["difficulty"] is None
    assert "cluade" in routed.said(ticket["id"])[-1]
    gh.relabel("sam/demo", 12, remove=["agent:cluade"])
    routed.poll()
    assert routed.tickets()[0]["difficulty"] == "premium"


def test_owner_reapplying_a_rejected_label_between_polls_is_verified_again(routed):
    gh = routed.github
    gh.issue("sam/demo", 12)
    gh.relabel("sam/demo", 12, add=["difficulty:premium"], by="stranger")
    routed.poll()
    assert routed.tickets()[0]["difficulty"] is None
    gh.relabel("sam/demo", 12, remove=["difficulty:premium"])
    gh.relabel("sam/demo", 12, add=["difficulty:premium"])
    routed.poll()
    assert routed.tickets()[0]["difficulty"] == "premium"


def test_an_owner_can_confirm_an_unverified_label_in_the_console(routed):
    gh = routed.github
    gh.issue("sam/demo", 12)
    gh.relabel("sam/demo", 12, add=["difficulty:premium"], by="stranger")
    routed.poll()
    [ticket] = routed.tickets()
    assert ticket["difficulty"] is None
    with routed.store.write() as conn:
        work.ticket_settings(conn, ticket["id"], {"difficulty": "premium"}, routed.engine.adapters)
    routed.show()
    events = [e for e in gh.events["sam/demo", 12] if e["label"]["name"] == "difficulty:premium"]
    assert events[-1]["event"] == "labeled" and events[-1]["actor"]["login"] == BOT
    routed.poll()
    assert routed.tickets()[0]["difficulty"] == "premium"


def test_routing_checks_the_provider_even_if_it_was_already_on_the_issue(routed):
    gh = routed.github
    gh.issue("sam/demo", 12)
    gh.relabel("sam/demo", 12, add=["agent:claude"], by="stranger")
    routed.poll()
    gh.relabel("sam/demo", 12, add=["difficulty:premium"])
    routed.poll()
    [ticket] = routed.tickets()
    assert ticket["difficulty"] is None and ticket["agent"] == "claude"
    assert "agent:claude" in routed.said(ticket["id"])[-1]


@pytest.mark.parametrize("removed", ["agent:claude", "difficulty:normal"])
def test_untrusted_removal_cannot_turn_a_restricted_request_into_a_different_pick(routed, removed):
    gh = routed.github
    gh.issue("sam/demo", 12)
    gh.relabel("sam/demo", 12, add=["difficulty:normal", "agent:claude"])
    routed.poll()
    gh.relabel("sam/demo", 12, remove=[removed], by="stranger")
    routed.poll()
    [ticket] = routed.tickets()
    assert (ticket["difficulty"], ticket["routing_agent"], ticket["agent"]) == ("normal", "claude", None)
    assert removed in routed.said(ticket["id"])[-1]


@pytest.mark.parametrize(
    "extra, reason",
    [
        (["difficulty:premium"], "difficulty:"),
        (["agent:claude", "agent:codex"], "agent:"),
        (["level:high"], "level:"),
        (["agent:codex"], "codex"),
    ],
)
def test_conflicting_or_unmapped_labels_leave_the_previous_routing_intact(routed, extra, reason):
    gh = routed.github
    gh.issue("sam/demo", 12)
    gh.relabel("sam/demo", 12, add=["difficulty:normal"])
    routed.poll()
    gh.relabel("sam/demo", 12, add=extra)
    routed.poll()
    gh.comment("sam/demo", 12, "stranger", "Any news?", gh.tick())
    routed.poll()
    [ticket] = routed.tickets()
    assert (ticket["difficulty"], ticket["routing_agent"], ticket["agent"]) == ("normal", None, None)
    [said] = routed.said(ticket["id"])
    assert reason in said.lower()


def test_routing_round_trip_writes_only_explicit_choices_and_clears_both_kinds_of_pick(routed):
    gh = routed.github
    gh.issue("sam/demo", 12, labels=["foreman"])
    routed.poll()
    [ticket] = routed.tickets()
    with routed.store.write() as conn:
        work.ticket_settings(
            conn, ticket["id"], {"difficulty": "hard", "routing_agent": "claude"}, routed.engine.adapters
        )
    routed.show()
    routed.poll()
    assert gh.names("sam/demo", 12) == ["agent:claude", "difficulty:hard", "foreman"]
    gh.relabel("sam/demo", 12, remove=["difficulty:hard"])
    routed.poll()
    [ticket] = routed.tickets()
    assert (ticket["difficulty"], ticket["routing_agent"], ticket["agent"]) == (None, None, "claude")
    gh.relabel("sam/demo", 12, add=["difficulty:simple"], remove=["agent:claude"])
    routed.poll()
    [ticket] = routed.tickets()
    assert (ticket["difficulty"], ticket["routing_agent"], ticket["agent"]) == ("simple", None, None)
    with routed.store.write() as conn:
        work.ticket_settings(conn, ticket["id"], {"pick": None}, routed.engine.adapters)
    routed.show()
    routed.poll()
    assert gh.names("sam/demo", 12) == ["foreman"]
    assert routed.tickets()[0]["difficulty"] is None
    assert not routed.said(ticket["id"])


def test_pick_labels_on_an_issue_set_the_pick_and_a_pick_that_cannot_be_used_is_said_once(factory):
    factory.project()
    factory.github.issue("sam/demo", 12, labels=("ready", "agent:claude", "Model:Opus", "level:high"))
    factory.poll()
    [ticket] = factory.tickets()
    assert factory.pick(ticket["id"]) == ("claude", "opus", "high") and factory.said(ticket["id"]) == []

    # A level its agent does not offer: no pick, and the reason on the ticket, once.
    factory.github.relabel("sam/demo", 12, add=["level:minimal"], remove=["level:high"])
    factory.poll()
    factory.github.comment("sam/demo", 12, "stranger", "Any news?", factory.github.tick())  # another look
    factory.poll()
    assert factory.pick(ticket["id"]) == (None, None, None)
    [said] = factory.said(ticket["id"])
    assert (
        "`level` must be one of: low, medium, high, xhigh, max" in said
        and "Automatic" in said
        and "default pick" not in said
    )

    # Two agents is a fault said the same way. Put right, the labels are the pick again.
    factory.github.relabel("sam/demo", 12, add=["agent:codex"], remove=["level:minimal"])
    factory.poll()
    assert factory.pick(ticket["id"]) == (None, None, None)
    assert "2 `agent:` labels" in factory.said(ticket["id"])[-1] and len(factory.said(ticket["id"])) == 2
    factory.github.relabel("sam/demo", 12, remove=["agent:codex"])
    factory.poll()
    assert factory.pick(ticket["id"]) == ("claude", "opus", None) and len(factory.said(ticket["id"])) == 2


def test_a_label_that_only_starts_like_a_pick_label_is_another_systems_and_is_left_alone(factory):
    # Beside the owner's pick, two labels of some other system: one names no agent of this factory,
    # the other no level of any. They are not counted as a second agent, and nothing is said.
    factory.project()
    factory.github.issue("sam/demo", 12, labels=("ready", "agent:claude", "Agent:Working", "level:urgent"))
    factory.poll()
    [ticket] = factory.tickets()
    assert factory.pick(ticket["id"]) == ("claude", None, None) and factory.said(ticket["id"]) == []

    # With none of the factory's own pick labels left, the ticket has no pick, and still nothing is said.
    factory.github.relabel("sam/demo", 12, remove=["agent:claude"])
    factory.poll()
    assert factory.pick(ticket["id"]) == (None, None, None) and factory.said(ticket["id"]) == []

    # A pick set in the Console is written beside them: the other system's labels stay on the issue.
    codex = {"agent": "codex", "model": None, "level": "low"}
    with factory.store.write() as conn:
        work.ticket_settings(conn, ticket["id"], {"pick": codex}, factory.engine.adapters)
    factory.show()
    assert factory.github.names("sam/demo", 12) == [
        "Agent:Working", "agent:codex", "foreman", "level:low", "level:urgent", "ready", "state:up-next",
    ]  # fmt: skip
    factory.poll()
    assert factory.pick(ticket["id"]) == ("codex", None, "low") and factory.said(ticket["id"]) == []

    # A model its agent does not offer is still a mistake: a model's name is open-ended, so it is said.
    factory.github.relabel("sam/demo", 12, add=["agent:claude", "model:made-up"], remove=["agent:codex", "level:low"])
    factory.poll()
    assert factory.pick(ticket["id"]) == (None, None, None)
    [said] = factory.said(ticket["id"])
    assert "`model` must be one of: fable, opus, sonnet, haiku" in said


def test_which_labels_are_pick_labels(factory):
    adapters = factory.engine.adapters
    assert [intake._pick_part(name, adapters) for name in ("agent:claude", "Agent:Codex", "agent:working")] == [
        "agent", "agent", "",
    ]  # fmt: skip
    # A level is one that some agent offers, whichever: whether this ticket's agent does is `_pick_of`'s to say.
    assert [intake._pick_part(name, adapters) for name in ("level:minimal", "level:max", "level:1")] == [
        "level", "level", "",
    ]  # fmt: skip
    assert intake._pick_part("model:anything-at-all", adapters) == "model"
    assert intake._pick_part("agent:", adapters) == "" and intake._pick_part("priority", adapters) == ""
    assert intake._pick_of(["ready", "agent:claude", "agent:working"], adapters) == (
        {"agent": "claude", "model": None, "level": None}, "",
    )  # fmt: skip
    assert intake._pick_of(["agent:working", "level:urgent"], adapters) == (None, "")


def test_settings_changed_in_the_console_land_as_labels_and_the_next_look_does_not_undo_them(factory):
    factory.project()
    factory.github.issue("sam/demo", 12, labels=("ready", "agent:claude", "priority"))
    factory.poll()
    [ticket] = factory.tickets()
    assert factory.pick(ticket["id"]) == ("claude", None, None) and ticket["priority"] == 1

    codex = {"agent": "codex", "model": "gpt-5.5-codex", "level": "low"}
    with factory.store.write() as conn:
        work.ticket_settings(conn, ticket["id"], {"pick": codex, "approval": True}, factory.engine.adapters)
    # The issue is looked at again before the labels have reached it: what it still shows undoes nothing.
    factory.github.comment("sam/demo", 12, "stranger", "Any news?", factory.github.tick())
    factory.poll()
    assert factory.pick(ticket["id"]) == ("codex", "gpt-5.5-codex", "low") and factory.tickets()[0]["approval"] == 1

    factory.show()
    factory.show()
    assert factory.github.names("sam/demo", 12) == [
        "agent:codex", "approval", "foreman", "level:low", "model:gpt-5.5-codex", "priority", "ready", "state:up-next",
    ]  # fmt: skip
    factory.poll()  # the factory's own labels are read back as nothing new
    assert factory.pick(ticket["id"]) == ("codex", "gpt-5.5-codex", "low") and factory.tickets()[0]["approval"] == 1

    # Changed on the issue afterwards, the issue wins: the labels are the settings.
    factory.github.relabel("sam/demo", 12, remove=["level:low", "priority"])
    factory.poll()
    assert factory.pick(ticket["id"]) == ("codex", "gpt-5.5-codex", None) and factory.tickets()[0]["priority"] == 0

    # `approval` taken off by someone who is not an owner still holds, and is put back. An owner may take it off.
    factory.github.relabel("sam/demo", 12, remove=["approval"], by="stranger")
    factory.poll()
    assert factory.tickets()[0]["approval"] == 1 and "stranger, who is not an owner" in factory.said(ticket["id"])[-1]
    factory.show()
    assert "approval" in factory.github.names("sam/demo", 12)
    factory.github.relabel("sam/demo", 12, remove=["approval"], by="sam")
    factory.poll()
    assert factory.tickets()[0]["approval"] == 0 and len(factory.said(ticket["id"])) == 1


# --- a ticket written in the Console is an issue too ----------------------------------------------


def test_a_ticket_written_in_the_console_becomes_one_issue_and_a_fresh_store_finds_it_again(
    factory, tmp_path, monkeypatch
):
    monkeypatch.setattr(outbox, "RETRY_AFTER", [0])  # what failed is tried again straight away
    project_id = factory.project()
    pick = {"agent": "claude", "model": "opus", "level": None}
    with factory.store.write() as conn:
        written = work.add_ticket(
            conn, project_id, "Add a footer", "A footer with the year.", "The year shows.", "Sam", False, True,
            pick=pick, priority=True,
        )  # fmt: skip
        work.add_ticket(conn, project_id, "Later", "Not yet.", "", "Sam", False)
        assert work.ticket_view(conn, written)["issue_pending"] and work.ticket_view(conn, written)["issue"] is None

    # GitHub makes the first issue and its answer never arrives. Sent again, no second issue is made.
    factory.github.lose_answer = True
    factory.show()
    factory.show()
    factory.show()
    assert sorted(factory.github.issues["sam/demo"]) == [1, 2]
    issue = factory.github.issues["sam/demo"][1]
    assert issue["title"] == "Add a footer" and issue["body"] == (
        "A footer with the year.\n\n## Done when\n\nThe year shows.\n\n---\n*Written in the factory's Console by Sam.*"
    )
    assert factory.github.names("sam/demo", 1) == ["agent:claude", "approval", "foreman", "model:opus", "priority"]
    assert factory.github.names("sam/demo", 2) == ["foreman"]  # a draft: not queued, and no state to show

    # It keeps its own key, and is not taken a second time as a ticket from its issue.
    factory.poll()
    first, second = factory.tickets()
    assert (first["key"], first["source"], first["issue"], first["state"]) == ("T-1", "console", 1, "draft")
    assert first["url"] == "https://github.com/sam/demo/issues/1" and second["issue"] == 2
    assert (first["wanted"], first["done_when"]) == ("A footer with the year.", "The year shows.")
    with factory.store.read() as conn:
        view = work.ticket_view(conn, written)
        assert (view["issue"], view["issue_pending"], "issue_seen" in view) == (1, False, False)
        assert [t["issue"] for t in work.tickets(conn)] == [2, 1]

    # Start in the Console queues it, and puts `ready` on the issue for the owner. The label is the
    # factory's own App's, and the next look neither takes the ticket back out nor asks who added it.
    with factory.store.write() as conn:
        work.start(conn, written, "Sam")
    factory.show()
    assert factory.github.names("sam/demo", 1)[-2:] == ["ready", "state:up-next"]
    factory.poll()
    assert factory.tickets()[0]["state"] == "ready" and factory.said(written) == []

    # An edit in the Console is written to the issue; an edit on the issue is read, without the factory's line.
    with factory.store.write() as conn:
        work.edit_ticket(conn, written, "Add a footer", "A footer with the year and a link.", "")
    factory.show()
    assert issue["body"] == "A footer with the year and a link.\n\n---\n*Written in the factory's Console by Sam.*"
    factory.poll()
    assert factory.tickets()[0]["wanted"] == "A footer with the year and a link."
    issue |= {"body": issue["body"].replace("a link", "our address"), "updated_at": factory.github.tick()}
    factory.poll()
    assert factory.tickets()[0]["wanted"] == "A footer with the year and our address."

    # The store is lost. A fresh one, connected to the same repository, finds both again as issues,
    # with their settings: the one that was queued is queued, the other is a draft.
    lost = Store(tmp_path / "fresh.db")
    lost.migrate()
    fresh = Factory(lost, tmp_path / "fresh")
    fresh.github = fresh.engine._hosts[fresh.connection_id] = factory.github
    runtime(fresh.engine).apps[fresh.connection_id] = factory.github
    fresh.project()
    fresh.poll()
    found, draft = sorted(fresh.tickets(), key=lambda ticket: ticket["issue"])
    assert (found["key"], found["source"], found["issue"], found["state"]) == ("#1", "github", 1, "ready")
    assert found["title"] == "Add a footer" and found["wanted"].startswith("A footer with the year and our address.")
    assert (found["approval"], found["priority"]) == (1, 1) and fresh.pick(found["id"]) == ("claude", "opus", None)
    assert (draft["key"], draft["title"], draft["state"]) == ("#2", "Later", "draft")
    assert fresh.said(found["id"]) == [] and sorted(factory.github.issues["sam/demo"]) == [1, 2]


def test_closing_in_the_console_closes_the_issue_and_taking_a_done_ticket_up_again_opens_it(factory):
    project_id = factory.project()
    with factory.store.write() as conn:
        closed = work.add_ticket(conn, project_id, "Not after all", "Never mind.", "", "Sam", True)
        again = work.add_ticket(conn, project_id, "Add a line", "One line.", "", "Sam", True)
    factory.show()
    factory.poll()
    with factory.store.write() as conn:
        work.close_ticket(conn, closed, "Sam")
        work.set_state(conn, again, "done")
    factory.show()
    one, two = factory.github.issues["sam/demo"][1], factory.github.issues["sam/demo"][2]
    assert (one["state"], one["state_reason"]) == ("closed", "not_planned")
    assert factory.github.names("sam/demo", 1) == [
        "foreman",
        "ready",
    ]  # a closed ticket shows no state: its issue is closed
    assert (two["state"], factory.github.names("sam/demo", 2)) == ("closed", ["foreman", "ready", "state:done"])

    # A follow-up in the Console: the ticket is up next again, and a look at its closed issue before
    # the factory has opened it again does not close the ticket.
    with factory.store.write() as conn:
        work.follow_up(conn, again, "Sam", "Make the line bold too.")
    factory.poll()
    assert [t["state"] for t in factory.tickets()] == ["closed", "ready"]
    factory.show()
    assert (two["state"], factory.github.names("sam/demo", 2)) == ("open", ["foreman", "ready", "state:up-next"])
    # What the owner asked for is on the issue too, as their words from the Console, once.
    [posted] = [c["body"] for c in factory.github.comments[("sam/demo", 2)]]
    assert posted == "**Sam** said in the Console:\n\nMake the line bold too."
    factory.poll()
    factory.show()
    assert [t["state"] for t in factory.tickets()] == ["closed", "ready"]
    assert len(factory.github.comments[("sam/demo", 2)]) == 1 and len(factory.comments(again)) == 1

    # It needed no change, so no merge closes the issue: the ticket being done again does.
    with factory.store.write() as conn:
        work.set_state(conn, again, "done", work.AGENT)
        last = "(SELECT max(id) FROM ticket_phases)"  # later than the reopening, not in the same second
        conn.execute(f"UPDATE ticket_phases SET at = '2999-01-01T00:00:00Z' WHERE id = {last}")
    factory.show()
    assert (two["state"], factory.github.names("sam/demo", 2)) == ("closed", ["foreman", "ready", "state:done"])


def test_issue_reads_and_writes_resolve_the_ticket_source_separately(factory, monkeypatch):
    from factory import providers

    factory.project()
    factory.github.issue("sam/demo", 7)
    calls = []

    from factory.modules.github.issues import GitHubIssues

    def for_source(engine, connection_id, ref, settings):
        calls.append(connection_id)
        return GitHubIssues(factory.github, ref, settings)

    monkeypatch.setitem(providers.TICKET_SOURCES, "github", for_source)
    factory.engine._hosts.clear()
    factory.poll()
    assert calls == [factory.connection_id]
    factory.show()
    assert len(calls) > 1 and set(calls) == {factory.connection_id}


def test_ideas_off_pauses_issue_intake_and_preserves_pending_writes(factory):
    from factory import modules

    factory.project()
    with factory.store.write() as conn:
        work.choose_ideas_repo(conn, factory.connection_id, "sam/ideas", "main")
        project_id = work.ideas_repo(conn)["project_id"]
        work.add_ticket(conn, project_id, "An idea", "Sketch", "", "Sam", False, kind="idea")
    factory.github.issue("sam/ideas", 1)
    factory.github.issue("sam/demo", 9)
    with factory.store.write() as conn:
        modules.change(conn, "ideas", False)
    factory.poll()
    factory.show()
    assert all("/sam/ideas/" not in path for _, path, _ in factory.github.calls)
    assert any(row["issue"] == 9 for row in factory.tickets())
    assert factory.rows("SELECT id FROM outbox WHERE kind = 'issue_create' AND state = 'pending' AND attempts = 0")
    with factory.store.write() as conn:
        modules.change(conn, "ideas", True)
    factory.show()
    factory.poll()
    assert factory.github.sent("POST", "/sam/ideas/issues")
    assert any(row["issue"] == 1 and row["kind"] == "idea" for row in factory.tickets())


def test_ideas_disabled_while_reading_do_not_advance_the_cursor(factory, monkeypatch):
    from factory import modules

    with factory.store.write() as conn:
        work.choose_ideas_repo(conn, factory.connection_id, "sam/ideas", "main")
        repo = work.ideas_repo(conn)["repo_id"]
    factory.github.issue("sam/ideas", 1)
    call = factory.github._call

    async def switch_off(method, path, body=None):
        result = await call(method, path, body)
        with factory.store.write() as conn:
            modules.change(conn, "ideas", False)
        return result

    monkeypatch.setattr(factory.github, "_call", switch_off)
    factory.poll()
    assert not factory.tickets()
    assert not factory.rows("SELECT issues_cursor FROM repos WHERE id = ?", repo)[0]["issues_cursor"]
    monkeypatch.setattr(factory.github, "_call", call)
    with factory.store.write() as conn:
        modules.change(conn, "ideas", True)
    factory.poll()
    assert [t["issue"] for t in factory.tickets()] == [1]


def test_an_issue_created_after_the_pull_request_queues_a_refresh_to_link_it(factory):
    project_id = factory.project()
    repo = factory.repo(project_id)
    with factory.store.write() as conn:
        ticket = work.add_ticket(conn, project_id, "Title", "Body", "", "Sam", True)
        change = conn.execute(
            "INSERT INTO changes(ticket_id, repo_id, branch, title, body, head_commit, created_at) "
            "VALUES (?, ?, 'feature', 'Title', 'Body', '123', ?)",
            (ticket, repo, now()),
        ).lastrowid
    factory.show()
    factory.show()
    [refresh] = factory.rows("SELECT payload FROM outbox WHERE kind = 'change_text' AND state = 'pending'")
    assert json.loads(refresh["payload"]) == {"change_id": change}


def test_removing_a_project_during_issue_poll_preserves_the_cursor_for_readding(factory, monkeypatch):
    project = factory.project()
    factory.github.issue("sam/demo", 1)
    call = factory.github._call

    async def removing(method, path, body=None):
        response = await call(method, path, body)
        if "/issues?" in path:
            with factory.store.write() as conn:
                work.remove_project(conn, project)
        return response

    monkeypatch.setattr(factory.github, "_call", removing)
    factory.poll()
    assert factory.tickets() == []
    factory.github.calls.clear()
    factory.poll()
    factory.show()
    assert factory.github.calls == []
    monkeypatch.setattr(factory.github, "_call", call)
    with factory.store.write() as conn:
        work.add_repos(conn, factory.connection_id, [{"name": "sam/demo", "main_branch": "main"}])
    factory.poll()
    assert [ticket["issue"] for ticket in factory.tickets()] == [1]


def test_an_issue_closed_by_a_merge_is_done_even_when_the_issue_is_read_first(factory):
    from unittest.mock import AsyncMock

    from factory.connectors.base import ChangeStatus

    project = factory.project()
    repo = factory.repo(project)
    ticket = factory.ticket(project, 251, state="approval")
    with factory.store.write() as conn:
        conn.execute(
            "INSERT INTO changes(ticket_id, repo_id, branch, host_number, title, body, head_commit, created_at) "
            "VALUES (?, ?, 'feature', '252', 'Title', 'Body', '123', ?)",
            (ticket, repo, now()),
        )
    factory.github.change_status = AsyncMock(
        return_value=ChangeStatus("merged", "123", "main", "github-actions[bot]", "abc")
    )
    factory.github.issue("sam/demo", 251)
    factory.poll()
    factory.github.issue("sam/demo", 251, state="closed", at=factory.github.tick())
    factory.poll()

    with factory.store.read() as conn:
        done = work.ticket_view(conn, ticket)
    assert done["state"] == "done" and done["after_merge"]["commit"] == "abc"
    assert done["phases"][-1]["by"] == "github-actions[bot]"
    assert "bypassed" in factory.said(ticket)[-1]


def test_ticket_capability_is_independent_of_the_code_host(factory, monkeypatch):
    from factory import providers

    project = factory.project()
    assert connections.listing(factory.engine)[0]["roles"] == ["code_host", "ticket_source"]
    monkeypatch.delitem(providers.TICKET_SOURCES, "github")
    assert connections.listing(factory.engine)[0]["roles"] == ["code_host"]
    with factory.store.read() as conn:
        assert not work.has_issues(conn, factory.connection_id)
        assert not work._repos(conn, project)[0]["can_take_issues"]
    factory.poll()
    assert not factory.github.calls


def test_an_unavailable_source_preserves_queued_issue_writes(factory, monkeypatch):
    from factory import providers

    project = factory.project()
    with factory.store.write() as conn:
        work.add_ticket(conn, project, "Keep me", "Do the work", "", "Sam", False)
    with monkeypatch.context() as patch:
        patch.delitem(providers.TICKET_SOURCES, "github")
        factory.show()
    assert factory.rows("SELECT state, attempts FROM outbox WHERE kind = 'issue_create'") == [
        {"state": "pending", "attempts": 0}
    ]
    factory.show()
    assert factory.tickets()[0]["issue"] == 1


def test_inbox_imports_only_selected_drafts_and_keeps_source_settings(factory):
    repo = factory.repo(factory.project())
    gh = factory.github
    gh.issue("sam/demo", 1, labels=["approval", "prototype", "priority"], assignees=[])
    gh.issue("sam/demo", 2, labels=[], pull_request={})
    gh.issue("sam/demo", 3, labels=[], state="closed")
    gh.issue("sam/demo", 4, labels=["bug"])
    gh.issue("sam/demo", 5, labels=["foreman"])
    gh.issue("sam/demo", 6, labels=[], at=gh.tick())
    gh.comment("sam/demo", 1, "sam", "Keep the original.", "2026-12-20T10:01:00Z")
    factory.poll()
    assert [t["issue"] for t in factory.tickets()] == [5]
    assert {i["number"] for i in asyncio.run(intake.inbox(factory.engine, repo))} == {1, 4, 6}
    for _ in range(2):
        asyncio.run(intake.import_issues(factory.engine, repo, [1, 4, 4]))
    factory.show()
    assert [t["issue"] for t in factory.tickets()] == [5, 1, 4]
    ticket = factory.tickets()[1]
    assert (ticket["state"], ticket["approval"], ticket["priority"], ticket["prototype_first"]) == ("draft", 1, 1, 1)
    assert factory.comments(ticket["id"])[0]["body"] == "Keep the original."
    assert gh.names("sam/demo", 1) == ["approval", "foreman", "priority", "prototype"]
    assert gh.names("sam/demo", 6) == []
    assert [i["number"] for i in asyncio.run(intake.inbox(factory.engine, repo))] == [6]


def test_only_the_assignees_factory_queues_and_shows_state(factory, tmp_path):
    other = Store(tmp_path / "other.db")
    other.migrate()
    hady = Factory(other, tmp_path / "other", {"owners": ["sam", "hady"], "worker": "hady"})
    gh = runtime(hady.engine).apps[hady.connection_id] = factory.github
    factory.project()
    hady.project()
    issue = gh.issue("sam/demo", 7, assignees=[])
    for users, states in [
        ([], ["draft", "draft"]),
        (["SAM"], ["ready", "draft"]),
        (["hady"], ["draft", "ready"]),
        (["sam", "hady"], ["draft", "draft"]),
    ]:
        issue.update(assignees=[{"login": u} for u in users], updated_at=gh.tick())
        for f in (factory, hady):
            f.poll()
            f.show()
        assert [f.tickets()[0]["state"] for f in (factory, hady)] == states
        if len(users) == 1:
            assert "state:up-next" in gh.names("sam/demo", 7)
    assert "foreman" in gh.names("sam/demo", 7)
    assert not gh.sent("POST", "/assignees")
    with factory.store.write() as conn, pytest.raises(Refused, match="assigned"):
        work.start(conn, factory.tickets()[0]["id"], "Sam")


def test_start_assigns_an_unowned_issue_and_never_takes_another_users_work(factory):
    factory.project()
    gh = factory.github
    first = gh.issue("sam/demo", 1, labels=["foreman"], assignees=[])
    second = gh.issue("sam/demo", 2, labels=["foreman"], assignees=[])
    factory.poll()
    with factory.store.write() as conn:
        for ticket in factory.tickets():
            work.start(conn, ticket["id"], "Sam")
    second.update(assignees=[{"login": "hady"}], updated_at=gh.tick())
    factory.show()
    assert first["assignees"] == [{"login": "sam"}]
    assert "ready" in gh.names("sam/demo", 1)
    assert second["assignees"] == [{"login": "hady"}]
    assert "ready" not in gh.names("sam/demo", 2)
    assert [t["state"] for t in factory.tickets()] == ["ready", "draft"]


def test_queued_work_checks_source_again_before_dispatch(factory):
    from factory import providers

    factory.project()
    issue = factory.github.issue("sam/demo", 18)
    factory.poll()
    factory.engine.adapters = providers.adapters(dev=True)
    with factory.store.write() as conn:
        providers.development_account(conn)
        settings.seed_routing(conn, factory.engine.adapters)

    async def dispatch():
        engine = factory.engine
        assert engine._next_session() is None
        await asyncio.gather(*engine.beside)
        return engine._next_session()

    issue.update(assignees=[{"login": "hady"}], updated_at=factory.github.tick())
    assert asyncio.run(dispatch()) is None
    assert factory.tickets()[0]["state"] == "draft"
    assert not factory.rows("SELECT * FROM sessions")
    issue.update(assignees=[{"login": "sam"}], updated_at=factory.github.tick())
    factory.poll()
    assert asyncio.run(dispatch()) is not None


def test_inbox_rechecks_selection_and_requires_issue_sync(factory):
    repo = factory.repo(factory.project())
    gh = factory.github
    gh.issue("sam/demo", 1, labels=[], state="closed")
    gh.issue("sam/demo", 2, labels=[], pull_request={})
    gh.issue("sam/demo", 3, labels=["ready"])
    result = asyncio.run(intake.import_issues(factory.engine, repo, [1, 2, 3, 4]))
    assert result == {"imported": [], "skipped": [1, 2, 3, 4]}
    assert not factory.tickets()
    with factory.store.write() as conn:
        conn.execute("UPDATE repos SET issues = 0")
    with pytest.raises(Refused):
        asyncio.run(intake.inbox(factory.engine, repo))
    with pytest.raises(Refused):
        asyncio.run(intake.import_issues(factory.engine, repo, [1]))


def test_ambiguous_identity_waits_and_refreshes_old_issues_after_selection(factory):
    factory.project()
    connections.set_owners(factory.engine, factory.connection_id, ["sam", "hady"])
    factory.github.issue("sam/demo", 1)
    factory.github.issue("sam/demo", 2, labels=[], at=factory.github.tick())
    factory.poll()
    assert factory.tickets()[0]["state"] == "draft"
    with factory.store.write() as conn, pytest.raises(Refused, match="login"):
        work.start(conn, factory.tickets()[0]["id"], "Sam")
    connections.set_owners(factory.engine, factory.connection_id, ["sam", "hady"], "sam")
    factory.poll()
    assert factory.tickets()[0]["state"] == "ready"
    with factory.store.read() as conn:
        [ticket] = work.tickets(conn)
        assert ticket["mine"] and ticket["assignees"] == ["sam"]
        assert work.ticket_view(conn, ticket["id"])["worker"] == "sam"


def test_assignee_change_stops_an_active_session_without_closing_the_shared_issue(factory):
    from factory import providers

    factory.project()
    issue = factory.github.issue("sam/demo", 18)
    factory.poll()
    factory.engine.adapters = providers.adapters(dev=True)
    with factory.store.write() as conn:
        providers.development_account(conn)
        settings.seed_routing(conn, factory.engine.adapters)

    async def dispatch():
        engine = factory.engine
        assert engine._next_session() is None
        await asyncio.gather(*engine.beside)
        return engine._next_session()

    session = asyncio.run(dispatch())
    assert session
    issue.update(assignees=[{"login": "hady"}], updated_at=factory.github.tick())
    factory.poll()
    factory.show()
    assert factory.tickets()[0]["state"] == "draft"
    assert factory.rows("SELECT state FROM sessions WHERE id = ?", session) == [{"state": "failed"}]
    assert issue["state"] == "open"
    assert not factory.github.sent("POST", "/comments")


def test_owner_browses_and_imports_issues_over_http(factory, code):
    from fastapi.testclient import TestClient

    from factory.api import create_app

    repo = factory.repo(factory.project())
    factory.github.issue("sam/demo", 55, labels=["prototype"], assignees=[])
    http = TestClient(create_app(factory.store, engine=factory.engine), headers={"X-Factory-Request": "1"})
    url = f"/api/repos/{repo}"
    assert http.get(url + "/inbox").status_code == 401
    claimed = http.post("/api/setup/claim", json={"code": code, "name": "Sam", "password": "a long enough password"})
    assert claimed.status_code == 200
    factory.github.issue("sam/demo", 56, labels=[], user={"login": "visitor", "type": "User"})
    response = http.post(url + "/settings", json={"owner_issues": True})
    [settings] = response.json()["project"]["repos"]
    assert settings["owner_issues"] is True and settings["issues"] is True
    assert http.post(url + "/import", json={"numbers": [56]}).json() == {"imported": [], "skipped": [56]}
    [issue] = http.get(url + "/inbox").json()["issues"]
    assert issue["number"] == 55
    assert http.post(url + "/import", json={"numbers": [55]}).json() == {"imported": [55], "skipped": []}
    [ticket] = http.get("/api/tickets").json()["tickets"]
    assert ticket["state"] == "draft" and ticket["assignees"] == [] and ticket["prototype_first"]
    assert http.get(url + "/inbox").json()["issues"] == []


def test_refresh_recovers_old_drafts_and_keeps_recent_closures(factory):
    repo = factory.repo(factory.project())
    gh = factory.github
    issue = gh.issue("sam/demo", 1, at=gh.tick())
    factory.poll()
    gh.issue("sam/demo", 2, labels=["foreman"], at="2025-02-21T12:00:00Z")
    issue.update(state="closed", updated_at=gh.tick())
    with factory.store.write() as conn:
        conn.execute("UPDATE repos SET refresh_issues = 1 WHERE id = ?", (repo,))
    factory.poll()
    assert [(t["issue"], t["state"]) for t in factory.tickets()] == [(1, "closed"), (2, "draft")]
    assert factory.rows("SELECT refresh_issues FROM repos") == [{"refresh_issues": 0}]


def test_assignment_noise_does_not_publish_another_factorys_state_or_comments(factory):
    factory.project()
    gh = factory.github
    issue = gh.issue("sam/demo", 1, assignees=[], at=gh.tick())
    factory.poll()
    issue["assignees"] = [{"login": "sam"}]  # assignment in the same second
    factory.poll()
    [ticket] = factory.tickets()
    assert ticket["state"] == "ready"
    with factory.store.write() as conn:
        work.comment(conn, ticket["id"], "agent", "fake", "Old session.")
    issue.update(assignees=[{"login": "hady"}], updated_at=gh.tick())
    gh.relabel("sam/demo", 1, add=["state:working"])
    factory.show()
    assert not gh.sent("POST", "/comments")
    assert "state:working" in gh.names("sam/demo", 1)
    factory.poll()
    factory.show()
    assert factory.tickets()[0]["state"] == "draft"
    assert "state:working" in gh.names("sam/demo", 1)


def test_source_failure_keeps_an_import_retry_safe(factory, monkeypatch):
    repo = factory.repo(factory.project())
    gh = factory.github
    gh.issue("sam/demo", 11, labels=[])
    gh.issue("sam/demo", 12, labels=[])
    call = gh._call

    async def interrupted(method, path, body):
        if path.endswith("/issues/12"):
            raise GitHubError(503, "Service unavailable")
        return await call(method, path, body)

    monkeypatch.setattr(gh, "_call", interrupted)
    with pytest.raises(Refused, match="1 draft"):
        asyncio.run(intake.import_issues(factory.engine, repo, [11, 12]))
    monkeypatch.setattr(gh, "_call", call)
    result = asyncio.run(intake.import_issues(factory.engine, repo, [11, 12]))
    assert result == {"imported": [12], "skipped": [11]}
    assert len(factory.tickets()) == 2


def test_handoff_uses_distinct_branches_even_when_local_ticket_numbers_match(factory, tmp_path):
    from factory import providers

    other = Store(tmp_path / "handoff.db")
    other.migrate()
    hady = Factory(other, tmp_path / "handoff", {"owners": ["sam", "hady"], "worker": "hady"})
    gh = runtime(hady.engine).apps[hady.connection_id] = factory.github
    issue = gh.issue("sam/demo", 42)
    for f in (factory, hady):
        f.project()
        f.engine.adapters = providers.adapters(dev=True)
        with f.store.write() as conn:
            providers.development_account(conn)
            settings.seed_routing(conn, f.engine.adapters)

    async def branch(f):
        assert f.engine._next_session() is None
        await asyncio.gather(*f.engine.beside)
        session = f.engine._next_session()
        assert session
        return f.rows("SELECT branch FROM sessions WHERE id = ?", session)[0]["branch"]

    factory.poll()
    first = asyncio.run(branch(factory))
    issue.update(assignees=[{"login": "hady"}], updated_at=gh.tick())
    factory.poll()
    hady.poll()
    assert factory.tickets()[0]["id"] == hady.tickets()[0]["id"]
    assert asyncio.run(branch(hady)) != first


@pytest.mark.parametrize("state", ["checks", "approval"])
def test_merge_checks_for_a_handoff_before_the_next_poll(factory, state):
    from unittest.mock import AsyncMock

    from factory import delivery
    from factory.connectors.base import ChangeStatus

    project = factory.project()
    repo = factory.repo(project)
    ticket = factory.ticket(project, 42, state=state)
    with factory.store.write() as conn:
        conn.execute(
            "INSERT INTO changes(ticket_id, repo_id, branch, host_number, title, body, head_commit, created_at) "
            "VALUES (?, ?, 'feature', '43', 'Title', 'Body', '123', ?)",
            (ticket, repo, now()),
        )
        change = conn.execute(delivery._WAITING + " AND t.id = ?", (ticket,)).fetchone()
    gh = factory.github
    gh.change_status = AsyncMock(return_value=ChangeStatus("open", "123", "main"))
    gh.merge_if_at = AsyncMock(return_value="abc")
    gh.issues["sam/demo"][42]["assignees"] = [{"login": "hady"}]
    assert not asyncio.run(delivery._merge(factory.engine, change, "Sam" if state == "approval" else work.FACTORY))
    gh.merge_if_at.assert_not_awaited()
    gh.issues["sam/demo"][42]["assignees"] = [{"login": "sam"}]
    assert asyncio.run(delivery._merge(factory.engine, change, "Sam" if state == "approval" else work.FACTORY))
    gh.merge_if_at.assert_awaited_once()


def test_a_prototype_question_links_privately_and_only_its_reply_inherits_the_revision(factory, monkeypatch):
    from dataclasses import replace

    from factory import modules, sessions

    project = factory.project()
    ticket = factory.ticket(project, 12)
    repo = factory.repo(project)
    with factory.store.write() as conn:
        account = conn.execute(
            "INSERT INTO accounts (agent, label, kind, created_at) VALUES ('fake', 'Fake', 'none', ?)", (now(),)
        ).lastrowid
        preview = conn.execute(
            "INSERT INTO previews (ticket_id, rev, path, created_at) VALUES (?, 7, 'private-token', ?)", (ticket, now())
        ).lastrowid
        conn.execute(
            "INSERT INTO sessions (ticket_id, repo_id, account_id, agent, state, branch, "
            "pending_preview_id, started_at) "
            "VALUES (?, ?, ?, 'fake', 'needs_owner', 'factory/1', ?, ?)",
            (ticket, repo, account, preview, now()),
        )
        work.set_state(conn, ticket, "needs_owner")
    [session] = factory.rows("SELECT * FROM sessions")
    sessions.ask(factory.store, session, "Keep it?")
    link = f"https://console.example/tickets/{ticket}?prototype={preview}"
    ideas = replace(modules.CATALOG["ideas"], private_link=lambda conn, pid: link if pid == preview else None)
    monkeypatch.setitem(modules.CATALOG, "ideas", ideas)
    with factory.store.write() as conn:
        work.comment(conn, ticket, "factory", "Factory", "Just a note.", preview_id=preview)
        conn.execute(
            "INSERT INTO previews (ticket_id, rev, path, created_at) VALUES (?, 8, 'later', ?)", (ticket, now())
        )
    factory.show()
    factory.show()
    question, note = [body["body"] for _, _, body in factory.github.sent("POST", "/comments")]
    assert "Keep it?" in question and "Prototype revision 7" in question and link in question
    assert "private-token" not in question and "/previews/" not in question
    assert note == "Just a note."
    factory.github.comment("sam/demo", 12, "sam", "Keep it.", factory.github.tick())
    factory.github.comment("sam/demo", 12, "sam", "Also update docs.", factory.github.tick())
    factory.poll()
    assert [c["preview_id"] for c in factory.comments(ticket)] == [preview, preview, preview, None]
    [session] = factory.rows("SELECT pending_message FROM sessions")
    assert "Prototype revision 7" in session["pending_message"] and "Keep it." in session["pending_message"]


def test_queued_comments_hide_old_private_paths_even_with_ideas_off(factory):
    ticket = factory.ticket(factory.project(), 12)
    with factory.store.write() as conn:
        preview = conn.execute(
            "INSERT INTO previews (ticket_id, rev, path, created_at) VALUES (?, 1, 'private-token', ?)", (ticket, now())
        ).lastrowid
        text = "Try /previews/private-token/ and check /previews/factory.js and /previews/docs/."
        work.comment(conn, ticket, "agent", "fake", text)
        work.owner_said(conn, ticket, "Sam", "Keep it.", preview_id=preview)
        conn.execute("INSERT OR REPLACE INTO module_switches VALUES ('ideas', 0)")
    factory.show()
    old, feedback = [body["body"] for _, _, body in factory.github.sent("POST", "/comments")]
    assert "private-token" not in old and "/previews/factory.js" in old and "/previews/docs/" in old
    assert "Prototype revision 1" in feedback and "Keep it." in feedback and "http" not in feedback


@pytest.mark.parametrize("change", ["text", "choice", "assignment", "untrusted"])
def test_issue_changes_during_assessment_are_seen_before_dispatch(factory, monkeypatch, change):
    from factory import providers
    from factory.agents.base import Ended, Message

    factory.project()
    gh = factory.github
    issue = gh.issue("sam/demo", 18)
    factory.poll()
    engine = factory.engine
    engine.adapters = providers.adapters(dev=True)
    with factory.store.write() as conn:
        providers.development_account(conn)
        settings.seed_routing(conn, engine.adapters)
    calls = []

    async def classify(turn):
        calls.append(turn)
        if change == "choice":
            gh.relabel("sam/demo", 18, add=["difficulty:normal"])
        elif change == "untrusted":
            gh.relabel("sam/demo", 18, add=["difficulty:normal"], by="stranger")
        elif change == "assignment":
            issue.update(assignees=[{"login": "hady"}], updated_at=gh.tick())
        else:
            issue.update(body="Rework authentication.", updated_at=gh.tick())
        yield Message("complex" if "Rework authentication" in turn.message else "minor")
        yield Ended("completed")

    monkeypatch.setattr(engine.adapters["fake"], "classify", classify, raising=False)

    async def dispatch():
        for _ in range(10):
            if engine._next_session():
                return
            await asyncio.gather(*engine.beside)

    asyncio.run(dispatch())
    factory.show()
    assert "difficulty:simple" not in gh.names("sam/demo", 18)
    if change == "assignment":
        assert factory.tickets()[0]["state"] == "draft" and not factory.rows("SELECT * FROM sessions")
    else:
        [session] = factory.rows("SELECT routing FROM sessions")
        expected = {"text": "hard", "choice": "normal", "untrusted": "simple"}
        assert json.loads(session["routing"])["difficulty"] == expected[change]
    assert len(calls) == (2 if change == "text" else 1)


@pytest.mark.parametrize("verified", [False, True])
def test_routing_history_only_attributes_verified_issue_choices_to_the_owner(routed, verified):
    gh = routed.github
    gh.issue("sam/demo", 12, labels=["ready"])
    routed.poll()
    [ticket] = routed.tickets()
    with routed.store.write() as conn:
        conn.execute("INSERT INTO accounts (agent, label, kind, created_at, last_check_ok) "
                     "VALUES ('claude', 'Claude', 'subscription', ?, 1)", (now(),))
        assessment = {"status": "classified", "category": "minor"}
        conn.execute("UPDATE tickets SET classification=?", (json.dumps(assessment),))
    if verified:
        gh.relabel("sam/demo", 12, add=["difficulty:hard"])
        routed.poll()
        gh.relabel("sam/demo", 12, remove=["difficulty:hard"], add=["agent:claude"])
    else:
        gh.relabel("sam/demo", 12, add=["agent:claude"], by="stranger")
    routed.poll()
    with routed.store.read() as conn:
        route = work.ticket_view(conn, ticket["id"], routed.engine)["routing"]
    assert route["pick"]["agent"] == "claude"
    assert route["assessed_difficulty"] == "simple"
    assert route["owner_override"] is (True if verified else None)


def test_new_public_projects_require_owner_authors_even_when_sync_starts_off(factory):
    with factory.store.write() as conn:
        public, private = work.add_repos(conn, factory.connection_id, [
            {"name": "sam/open", "main_branch": "main", "private": False},
            {"name": "sam/team", "main_branch": "main", "private": True},
        ], issues=False)
        assert work._repos(conn, public)[0]["owner_issues"] is True
        assert work._repos(conn, private)[0]["owner_issues"] is False


def test_owner_only_checks_authors_before_import_or_queue(factory):
    repo = factory.repo(factory.project())
    with factory.store.write() as conn:
        work.repo_settings(conn, repo, {"owner_issues": True})
    gh = factory.github
    outside = {"login": "visitor", "type": "User"}
    gh.issue("sam/demo", 1, user=outside)
    gh.issue("sam/demo", 2, user=outside, labels=["foreman"])
    gh.issue("sam/demo", 3, user=outside, labels=[])
    gh.issue("sam/demo", 4, user=None)
    gh.issue("sam/demo", 5, user={"login": "other[bot]", "type": "Bot"})
    gh.issue("sam/demo", 6, user={"login": "SAM", "type": "User"})
    gh.issue("sam/demo", 7, user={"login": BOT, "type": "Bot"}, labels=["foreman"])
    gh.issue("sam/demo", 8, labels=[])
    gh.issue("sam/demo", 9, ready_by="visitor")
    factory.poll()
    assert {t["issue"]: t["state"] for t in factory.tickets()} == {6: "ready", 7: "draft", 9: "draft"}
    assert [i["number"] for i in asyncio.run(intake.inbox(factory.engine, repo))] == [8]
    assert asyncio.run(intake.import_issues(factory.engine, repo, [3, 8])) == {"imported": [8], "skipped": [3]}
    with factory.store.write() as conn:
        work.start(conn, next(t["id"] for t in factory.tickets() if t["issue"] == 8))


def test_tightening_policy_ignores_outside_edits_and_revokes_dispatch(factory):
    repo = factory.repo(factory.project())
    gh = factory.github
    outside = {"login": "visitor", "type": "User"}
    issue = gh.issue("sam/demo", 1, user=outside)
    gh.issue("sam/demo", 2, user=outside, labels=["foreman"])
    factory.poll()
    tickets = {t["issue"]: t["id"] for t in factory.tickets()}

    async def verify():
        with factory.store.read() as conn:
            assert not intake.can_dispatch(factory.engine, conn, tickets[1])
        await asyncio.gather(*factory.engine.beside)

    asyncio.run(verify())
    with factory.store.write() as conn:
        work.repo_settings(conn, repo, {"owner_issues": True})
    issue.update(body="An outsider edited this", updated_at=gh.tick())
    factory.poll()
    assert all(t["wanted"] == "Make it so." for t in factory.tickets())
    with factory.store.write() as conn, pytest.raises(Refused, match="verified"):
        work.start(conn, tickets[2])
    asyncio.run(verify())
    assert tickets[1] not in intake._memory(factory.engine).verified
    assert not asyncio.run(intake.may_merge(factory.engine, repo, tickets[1]))


def test_owner_policy_changes_refresh_previously_excluded_issues(factory):
    repo = factory.repo(factory.project())
    with factory.store.write() as conn:
        work.repo_settings(conn, repo, {"owner_issues": True})
    factory.github.issue("sam/demo", 1, user={"login": "visitor", "type": "User"})
    factory.poll()
    assert not factory.tickets()
    with factory.store.write() as conn:
        work.repo_settings(conn, repo, {"owner_issues": False})
    factory.poll()
    assert [t["issue"] for t in factory.tickets()] == [1]


def test_owner_policy_is_checked_again_after_network_reads(factory, monkeypatch):
    repo = factory.repo(factory.project())
    gh = factory.github
    gh.issue("sam/demo", 1, user={"login": "visitor", "type": "User"})
    call = gh._call

    async def restrict(method, path, body=None):
        response = await call(method, path, body)
        if "/events" in path:
            with factory.store.write() as conn:
                work.repo_settings(conn, repo, {"owner_issues": True})
        return response

    monkeypatch.setattr(gh, "_call", restrict)
    factory.poll()
    assert not factory.tickets()
    assert factory.rows("SELECT refresh_issues FROM repos") == [{"refresh_issues": 1}]


# --- pictures the owner pasted ------------------------------------------------------------------


class Uploads:
    """The code host's uploads, standing in: each picture gets an address, and a refusing host gets none."""

    def __init__(self, refuse: bool = False) -> None:
        self.sent: list[str] = []
        self.refuse = refuse

    def uploads(self, engine, connection_id, repo):
        outer = self

        class Batch:
            def accepts(self, media_type, size):
                return True

            async def send(self, name, media_type, path):
                if outer.refuse:
                    return None
                outer.sent.append(name)
                return f"https://github.com/user-attachments/assets/{len(outer.sent)}"

        return Batch()


def _pasted(factory, ticket_id: int | None = None, comment: str | None = None, name: str = "shot.png") -> int:
    from factory import owner_pictures

    data = b"\x89PNG\r\n\x1a\n" + b"\0" * 20
    with factory.store.write() as conn:
        picture = owner_pictures.add(conn, factory.engine.data_dir / "owner-pictures", name, data)
    return picture["id"]


def test_a_picture_pasted_in_a_console_ticket_is_in_the_issue_made_for_it(factory):
    host = Uploads()
    factory.github.uploads = host.uploads
    project_id = factory.project()
    picture = _pasted(factory)
    with factory.store.write() as conn:
        work.add_ticket(conn, project_id, "Match it", "Make it look like this:", "", "Sam", False, pictures=[picture])
    factory.show()
    body = factory.github.issues["sam/demo"][1]["body"]
    assert body.startswith("Make it look like this:\n\n![shot.png](https://github.com/user-attachments/assets/1)\n\n---")
    assert host.sent == ["shot.png"]
    factory.show()  # shown again, it is not uploaded again
    assert host.sent == ["shot.png"]
    factory.poll()  # and the issue's text with the picture in it is not read back as an edit by someone else
    assert factory.tickets()[0]["wanted"] == "Make it look like this:"


def test_a_picture_pasted_in_a_comment_goes_with_the_comment_to_the_issue(factory):
    host = Uploads()
    factory.github.uploads = host.uploads
    project_id = factory.project()
    ticket_id = factory.ticket(project_id, 12)
    picture = _pasted(factory)
    with factory.store.write() as conn:
        work.owner_said(conn, ticket_id, "Sam", "Use this blue.", pictures=[picture])
    factory.show()
    [(_, _, body)] = factory.github.sent("POST", "/comments")
    assert body == {
        "body": "**Sam** said in the Console:\n\nUse this blue.\n\n![shot.png](https://github.com/user-attachments/assets/1)"
    }


def test_a_refused_upload_still_posts_the_words_and_says_where_the_picture_is(factory):
    factory.github.uploads = Uploads(refuse=True).uploads
    project_id = factory.project()
    ticket_id = factory.ticket(project_id, 12)
    picture = _pasted(factory)
    with factory.store.write() as conn:
        work.owner_said(conn, ticket_id, "Sam", "Use this blue.", pictures=[picture])
    factory.show()
    [(_, _, body)] = factory.github.sent("POST", "/comments")
    assert body["body"].startswith("**Sam** said in the Console:\n\nUse this blue.\n\n*1 picture pasted in the Console")
    assert "![" not in body["body"]


def test_a_code_host_that_takes_no_uploads_still_gets_the_words(factory):
    project_id = factory.project()
    ticket_id = factory.ticket(project_id, 12)
    picture = _pasted(factory)
    with factory.store.write() as conn:
        work.owner_said(conn, ticket_id, "Sam", "Use this blue.", pictures=[picture])
    factory.show()
    [(_, _, body)] = factory.github.sent("POST", "/comments")
    assert "Use this blue." in body["body"] and "on the ticket in the Console" in body["body"]


def test_a_closed_issue_checks_who_closed_the_pull_request_after_checks_stopped(factory):
    from unittest.mock import AsyncMock

    from factory.connectors.base import ChangeStatus
    from factory.modules.reviews import reviews

    project = factory.project()
    ticket = factory.ticket(project, 251, state="needs_owner")
    with factory.store.write() as conn:
        conn.execute(
            "INSERT INTO changes(ticket_id, repo_id, branch, host_number, title, body, head_commit, created_at) "
            "VALUES (?, ?, 'feature', '252', 'Title', 'Body', '123', ?)",
            (ticket, factory.repo(project), now()),
        )
    factory.github.kind = "github"
    factory.github.change_status = AsyncMock(return_value=ChangeStatus("closed", "123", "main", "orchard[bot]"))
    factory.poll()  # the first scan includes only open issues
    factory.github.issue("sam/demo", 251, state="closed", at=factory.github.tick())
    factory.poll()
    words = "Your change was closed on GitHub without merging, by orchard[bot]. The branch is kept."
    with factory.store.read() as conn:
        assert words in reviews.report(conn)
        assert conn.execute("SELECT state FROM tickets WHERE id=?", (ticket,)).fetchone()[0] == "closed"
    assert factory.said(ticket).count(words) == 1


def test_private_criteria_leave_issue_text_and_approval_alone_and_track_incoming_edits(factory):
    project = factory.project()
    with factory.store.write() as conn:
        ticket = work.add_ticket(conn, project, "Reading", "Use percentages.", "Keep the order.", "Sam", False, True)
        words = criteria.Words(wording="Private phone design", source_ref="wanted", source_words="Use percentages.")
        criteria.write_words(conn, ticket, words, "Sam")
    factory.show()
    issue = factory.github.issues["sam/demo"][1]
    assert issue["body"] == (
        "Use percentages.\n\n## Done when\n\nKeep the order.\n\n---\n*Written in the factory's Console by Sam.*"
    )
    assert "approval" in factory.github.names("sam/demo", 1)
    factory.poll()
    with factory.store.read() as conn:
        assert len(criteria.listing(conn, ticket)["criteria"]) == 1
    issue.update(body="Use page numbers.", updated_at=factory.github.tick())
    factory.poll()
    with factory.store.read() as conn:
        view = criteria.listing(conn, ticket)
        assert view["structure"] == "missing" and view["earlier_versions"][0]["wording"] == words.wording
    assert not factory.comments(ticket) and factory.tickets()[0]["approval"]
    assert "Private phone design" not in str(factory.github.calls)


def test_report_sends_only_the_words_to_the_issue(factory):
    ticket = factory.ticket(factory.project(), 12)
    session = {"ticket_id": ticket, "ticket_round": 1, "agent": "fake"}
    sessions.report(factory.store, session, "Glossary updated.", False,
                    scope="not-applicable", explanation="Private wording change.")
    factory.show()
    assert [body for _, _, body in factory.github.sent("POST", "/comments")] == [{"body": "Glossary updated."}]
    assert "Private wording change" not in str(factory.github.calls)
    assert "not-applicable" not in str(factory.github.calls)
