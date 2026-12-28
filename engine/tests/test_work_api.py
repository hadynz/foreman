"""Projects, tickets and sessions as the Console sees them."""

import base64
import json
import subprocess
import sys

from factory import accounts, work
from factory.agents.fake import steps


def error(response) -> str:
    return response.json()["error"]["code"]


def test_these_routes_need_a_signed_in_owner(client):
    for path in ("/api/meta", "/api/projects", "/api/tickets", "/api/tickets/1", "/api/sessions/1/events"):
        assert client.get(path).status_code == 401, path
    for path in ("/api/projects", "/api/tickets", "/api/tickets/1/start", "/api/tickets/1/comments"):
        assert client.post(path, json={}).status_code == 401, path


def test_without_development_mode_a_repository_is_added_only_from_a_connected_code_host(owner_client):
    assert owner_client.get("/api/meta").json()["dev"] is False

    refused = owner_client.post("/api/projects", json={"repos": ["demo"]})

    assert refused.status_code == 409 and error(refused) == "no_code_host"
    assert "FACTORY_DEV=1" in refused.json()["error"]["message"]
    assert owner_client.get("/api/projects").json() == {"projects": []}


def test_development_mode_adds_a_fake_agent_and_a_local_code_host(desk):
    meta = desk.http.get("/api/meta").json()
    assert meta["dev"] is True
    assert [agent["name"] for agent in meta["agents"]] == ["claude", "codex", "fake"]

    project = desk.project("My project")

    assert project["name"] == "My project"
    assert project["repos"][0]["kind"] == "local" and project["repos"][0]["main_branch"] == "main"
    assert desk.host_repo(project).is_dir()
    assert desk.engine.local_host.root.stat().st_mode & 0o777 == 0o700  # the Engine's alone
    assert desk.http.get("/api/projects").json()["projects"] == [project]


def test_an_account_added_with_no_label_is_named_by_the_engine(desk, monkeypatch):
    async def no_check(engine, account_id) -> None:  # the check runs a real turn: never here
        return None

    monkeypatch.setattr(accounts, "check", no_check)

    def add(**body) -> dict:
        made = desk.http.post("/api/accounts", json=body)
        assert made.status_code == 200, made.text
        return made.json()["account"]

    # A Claude subscription's token carries no name: the account is named by its kind, then numbered.
    token = {"agent": "claude", "kind": "subscription", "secret": "a-made-up-token"}
    first, second = add(**token), add(**token, label="  ")
    assert (first["label"], second["label"]) == ("Claude subscription", "Claude subscription 2")
    assert add(agent="claude", kind="api_key", secret="a-made-up-key")["label"] == "Claude API key"
    assert add(agent="codex", kind="api_key", secret="a-made-up-key", label=None)["label"] == "Codex API key"
    # A label of the owner's is kept as they wrote it.
    assert add(agent="claude", kind="api_key", secret="a-made-up-key", label=" Mine ")["label"] == "Mine"

    # A Codex subscription is named by the email in the sign-in that was pasted; one with none, by its kind.
    claims = base64.urlsafe_b64encode(json.dumps({"email": "sam@example.com"}).encode()).decode().rstrip("=")
    pasted = json.dumps({"tokens": {"id_token": f"e30.{claims}.made-up", "access_token": "x", "refresh_token": "y"}})
    plain = json.dumps({"tokens": {"id_token": "a.b.c", "access_token": "x", "refresh_token": "y"}})
    codex = {"agent": "codex", "kind": "subscription"}
    assert [add(**codex, secret=pasted)["label"], add(**codex, secret=pasted)["label"]] == [
        "sam@example.com", "sam@example.com 2",
    ]  # fmt: skip
    assert add(**codex, secret=plain)["label"] == "Codex subscription"

    refused = desk.http.post("/api/accounts", json=token | {"label": "x" * 61})
    assert refused.status_code == 400 and "60 characters at most, or left out" in refused.json()["error"]["message"]
    # What an account of each kind is called by default is told with the kinds, for the form to show.
    agents = {agent["name"]: agent for agent in desk.http.get("/api/accounts").json()["agents"]}
    assert [kind["name"] for kind in agents["claude"]["kinds"]] == ["Claude API key", "Claude subscription"]
    said = agents["claude"]["kinds"][1]["help"]
    assert "claude setup-token" in said and "one long OAuth token" in said and "not an API key" in said


def test_adding_repositories_makes_a_project_for_each_named_after_it(desk):
    made = desk.http.post("/api/projects", json={"repos": ["shop", "site", "shop"]})  # one named twice counts once
    assert made.status_code == 200, made.text
    projects = made.json()["projects"]
    named = [(p["name"], [r["host_ref"] for r in p["repos"]]) for p in projects]
    assert named == [("shop", ["shop"]), ("site", ["site"])]
    assert all(set(p) == {"id", "name", "floor", "repos"} for p in projects)
    assert all(desk.engine.local_host.path(name).is_dir() for name in ("shop", "site"))  # made on the stand-in host
    listed = desk.http.get("/api/connections/1/repos").json()["repos"]
    assert {r["name"]: (r["added"], r["project"]) for r in listed if r["is_project"]} == {
        "shop": (True, "shop"),
        "site": (True, "site"),
    }

    # All of them are added, or none: one that is in a project already is named, and nothing is made.
    again = desk.http.post("/api/projects", json={"repos": ["blog", "shop"]})
    assert again.status_code == 409 and error(again) == "repo_added" and "shop" in again.json()["error"]["message"]
    assert error(desk.http.post("/api/projects", json={"repos": []})) == "bad_request"
    assert error(desk.http.post("/api/projects", json={"repos": ["Not A Slug"]})) == "bad_name"
    assert error(desk.http.post("/api/projects", json={"repos": ["ideas"]})) == "is_ideas_repository"
    assert [p["name"] for p in desk.http.get("/api/projects").json()["projects"]] == ["shop", "site"]


def test_a_project_is_renamed_and_its_name_is_one_nobody_else_has(desk):
    shop, site = desk.http.post("/api/projects", json={"repos": ["shop", "site"]}).json()["projects"]

    def rename(project: dict, name: str):
        return desk.http.post(f"/api/projects/{project['id']}/rename", json={"name": name})

    renamed = rename(shop, "  The shop  ")
    assert renamed.status_code == 200 and renamed.json()["project"]["name"] == "The shop"
    assert renamed.json()["project"]["repos"][0]["host_ref"] == "shop"  # the repository is what it was
    assert rename(shop, "the SHOP").status_code == 200  # its own name, in other capitals
    assert error(rename(site, "The Shop")) == "project_exists"  # capitals are not told apart
    assert error(rename(site, "   ")) == "bad_text" and error(rename(site, "x" * 61)) == "bad_text"
    assert error(rename(site, "two\nlines")) == "bad_name"
    assert rename({"id": 999}, "Nowhere").status_code == 404
    # A repository added later whose name is taken gets a name that is free.
    [later] = desk.http.post("/api/projects", json={"repos": ["the-shop"]}).json()["projects"]
    assert later["name"] == "the-shop"
    rename(later, "site 2")
    with desk.store.write() as conn:
        assert work.name_for(conn, "acme/site") == "acme/site" and work.name_for(conn, "site", {"site 3"}) == "site 4"


def test_readiness_follows_the_facts(desk):
    def ready() -> dict:
        body = desk.http.get("/api/readiness").json()
        return {"ready": body["ready"]} | {item["key"]: item["ok"] for item in body["items"]}

    start = {"ready": False, "owner": True, "agent_account": True, "project": False}
    assert ready() == start | {"ticket_source": False, "reachable": False}

    desk.project()

    assert ready()["project"] is True and ready()["ready"] is True


def test_a_draft_ticket_starts_nothing_until_it_is_started(live):
    project = live.project()
    live.fake.script = steps("true")

    ticket = live.ticket(project["id"], title="  Tidy the footer  ", wanted="Make it shorter.", start=False)

    assert ticket["key"] == f"T-{ticket['id']}" and ticket["title"] == "Tidy the footer"
    assert ticket["state"] == "draft" and ticket["project"] == "Demo" and ticket["created_by"] == "Sam"
    assert ticket["sessions"] == [] and ticket["comments"] == [] and ticket["change"] is None
    assert [t["key"] for t in live.http.get("/api/tickets").json()["tickets"]] == [ticket["key"]]

    assert live.http.post(f"/api/tickets/{ticket['id']}/start").status_code == 200
    assert live.wait(ticket["id"], "needs_owner")["sessions"][0]["agent"] == "fake"


def test_a_ticket_needs_a_project_a_title_and_what_is_wanted(desk):
    project = desk.project()

    def refused(**changes) -> str:
        body = {"project_id": project["id"], "title": "A title", "wanted": "Something."} | changes
        return error(desk.http.post("/api/tickets", json=body))

    assert refused(title=" ") == "bad_text"
    assert refused(wanted="") == "bad_text"
    assert refused(title="x" * 201) == "bad_text"
    assert refused(project_id=999) == "no_such_project"
    assert desk.http.get("/api/tickets").json() == {"tickets": []}


def test_start_is_refused_when_it_makes_no_sense(live):
    project = live.project()
    done = live.wait(live.ticket(project["id"])["id"], "done")
    assert error(live.http.post(f"/api/tickets/{done['id']}/start")) == "already_done"

    waiting = live.wait(live.ticket(project["id"], wanted="Ask me a question first.")["id"], "needs_owner")
    assert error(live.http.post(f"/api/tickets/{waiting['id']}/start")) == "waiting_for_answer"

    assert error(live.http.post("/api/tickets/999/start")) == "no_such_ticket"


def test_a_comment_on_a_ticket_nobody_is_waiting_on_is_just_kept(desk):
    project = desk.project()
    ticket = desk.ticket(project["id"], start=False)

    said = desk.http.post(f"/api/tickets/{ticket['id']}/comments", json={"body": "One more thing."})

    assert said.status_code == 200 and said.json()["ticket"]["state"] == "draft"
    assert [(c["who"], c["author"], c["body"]) for c in said.json()["ticket"]["comments"]] == [
        ("owner", "Sam", "One more thing.")
    ]
    assert error(desk.http.post(f"/api/tickets/{ticket['id']}/comments", json={"body": " "})) == "bad_text"


def test_events_can_be_asked_for_from_where_the_console_left_off(live):
    project = live.project()
    ticket = live.wait(live.ticket(project["id"])["id"], "done")
    session_id = ticket["sessions"][0]["id"]

    every = live.http.get(f"/api/sessions/{session_id}/events").json()
    later = live.http.get(f"/api/sessions/{session_id}/events", params={"after": every["events"][2]["id"]}).json()

    assert every["state"] == "done" and len(every["events"]) > 4
    assert later["events"] == every["events"][3:]
    assert error(live.http.get("/api/sessions/999/events")) == "no_such_session"


def test_the_factory_command_outside_a_session_says_so():
    done = subprocess.run(
        [sys.executable, "-m", "factory.cli", "ticket", "show"], capture_output=True, text=True, env={"PATH": ""}
    )

    assert done.returncode == 1 and "only inside a factory session" in done.stderr


def test_the_factory_command_used_wrongly_exits_2_and_shows_help():
    done = subprocess.run(
        [sys.executable, "-m", "factory.cli", "change", "open"], capture_output=True, text=True, env={"PATH": ""}
    )

    assert done.returncode == 2 and "--title" in done.stderr


def test_ticket_source_readiness_follows_active_issue_sync(desk, monkeypatch):
    from factory import providers
    from factory.store import now

    def available():
        items = desk.http.get("/api/readiness").json()["items"]
        return next(item["ok"] for item in items if item["key"] == "ticket_source")

    with desk.store.write() as conn:
        connection = conn.execute(
            "INSERT INTO connections (kind, role, label, settings, created_at) "
            "VALUES ('github', 'code_host', 'GitHub', ?, ?)",
            (json.dumps({"installation_id": 42}), now()),
        ).lastrowid
        project = work.add_project(conn, "Demo")
        repo = work.add_repo(conn, project, connection, "sam/demo", "main", issues=False)
    assert not available()
    with desk.store.write() as conn:
        conn.execute("UPDATE repos SET issues = 1 WHERE id = ?", (repo,))
    assert available()
    monkeypatch.delitem(providers.TICKET_SOURCES, "github")
    assert not available()
