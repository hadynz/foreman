"""A script has exactly the ticket permissions the owner gave its bearer token."""

import hashlib

import pytest
from fastapi.testclient import TestClient

from factory import work
from factory.api import COOKIE


def issue(client, scope="read"):
    given = client.post("/api/tokens", json={"name": "  My  dashboard ", "scope": scope})
    assert given.status_code == 200, given.text
    assert given.headers["cache-control"] == "no-store"
    return given.json()["token"]


def bearer(token):
    return {"Authorization": f"Bearer {token}"}


def test_only_the_hash_is_saved_and_removal_stops_the_next_call(owner_client, store):
    token = issue(owner_client)
    with store.read() as conn:
        saved = dict(conn.execute("SELECT * FROM api_tokens").fetchone())
        assert saved["digest"] == hashlib.sha256(token.encode()).hexdigest()
        assert token not in str(saved)
    listed = owner_client.get("/api/tokens")
    [item] = listed.json()["tokens"]
    assert item == {
        "id": saved["id"],
        "name": "My dashboard",
        "scope": "read",
        "created_at": saved["created_at"],
        "last_used_at": None,
    }
    script = TestClient(owner_client.app, headers=bearer(token))
    assert script.get("/api/tickets").status_code == 200
    assert owner_client.get("/api/tokens").json()["tokens"][0]["last_used_at"]
    assert owner_client.delete(f"/api/tokens/{item['id']}").status_code == 200
    assert owner_client.get("/api/tokens").json() == {"tokens": []}
    assert script.get("/api/tickets").status_code == 401


@pytest.mark.parametrize("name,scope", [(" ", "read"), ("n" * 81, "write"), ("admin", "admin")])
def test_issue_requires_a_name_and_one_of_two_scopes(owner_client, name, scope):
    assert owner_client.post("/api/tokens", json={"name": name, "scope": scope}).status_code == 400
    assert not owner_client.get("/api/tokens").json()["tokens"]


def test_read_token_reads_tickets_projects_and_record_but_cannot_change_a_ticket(desk):
    project = desk.project()
    ticket = desk.ticket(project["id"], start=False)
    path = f"/api/tickets/{ticket['id']}"
    script = TestClient(desk.http.app, headers=bearer(issue(desk.http)))
    for url in (
        "/api/projects",
        "/api/overview",
        "/api/tickets",
        path,
        "/api/cost",
        "/api/activity",
        "/api/after-merge",
    ):
        assert script.get(url).status_code == 200, url
    for url in ("/api/tickets", f"{path}/comments", f"{path}/start", f"{path}/close", "/api/choices/1"):
        assert script.post(url, json={}).status_code == 403, url
    assert desk.view(ticket["id"])["state"] == "draft"


def test_write_token_can_file_edit_comment_answer_start_and_stop_without_a_cookie(desk):
    project = desk.project()
    script = TestClient(desk.http.app, headers=bearer(issue(desk.http, "write")))
    ticket = {"project_id": project["id"], "title": "Add a line", "wanted": "More words."}
    made = script.post("/api/tickets", json=ticket)
    assert made.status_code == 200, made.text
    created = made.json()["ticket"]
    assert created["created_by"] == "API token (My dashboard)"
    path = f"/api/tickets/{created['id']}"
    edited = script.post(f"{path}/edit", json=ticket | {"title": "A new title"})
    assert edited.json()["ticket"]["title"] == "A new title"
    assert script.post(f"{path}/start").json()["ticket"]["state"] == "ready"
    said = script.post(f"{path}/comments", json={"body": "Please use blue."})
    assert said.json()["ticket"]["comments"][-1]["author"] == created["created_by"]
    with desk.store.write() as conn:
        choice = work.add_choice(conn, created["id"], "Underline?", ["Yes", "No"])
    answered = script.post(f"/api/choices/{choice}", json={"answer": "Yes"})
    assert answered.json()["ticket"]["choices"][-1]["answer"] == "Yes"
    assert script.post(f"{path}/close").json()["ticket"]["state"] == "closed"


@pytest.mark.parametrize("scope", ["read", "write"])
def test_even_with_an_owner_cookie_a_token_cannot_approve_or_administer(owner_client, scope):
    headers = bearer(issue(owner_client, scope))
    for url in (
        "me",
        "tokens",
        "accounts",
        "connections",
        "machines",
        "settings",
        "version",
        "sessions",
        "status",
        "stream",
        "readiness",
        "cleanup",
        "public-address",
        "push/key",
    ):
        assert owner_client.get(f"/api/{url}", headers=headers).status_code == 403, url
    for url in (
        "tokens",
        "accounts",
        "projects",
        "machines",
        "settings",
        "version/update",
        "connections/github/start",
        "tickets/1/approve",
        "tickets/1/settings",
        "tickets/1/build",
        "tickets/1/start-plan",
        "repos/1/prepare",
        "sign-out",
        "setup/claim",
        "sign-in",
    ):
        assert owner_client.post(f"/api/{url}", headers=headers, json={}).status_code == 403, url
    assert owner_client.delete("/api/tokens/1", headers=headers).status_code == 403
    assert owner_client.get("/api/me").status_code == 200


def test_wrong_credentials_never_fall_back_to_the_other_identity(owner_client):
    cookie = owner_client.cookies[COOKIE]
    token = issue(owner_client, "write")
    for auth in ("Bearer bad", "Basic bad", f"Bearer {cookie}", "Bearer", ""):
        assert owner_client.get("/api/tickets", headers={"Authorization": auth}).status_code == 401
    assert owner_client.get("/session-api/ticket", headers=bearer(token)).status_code == 401
    script = TestClient(owner_client.app, cookies={COOKIE: token})
    assert script.get("/api/me").status_code == 401
    assert script.get("/api/tickets", headers={"Authorization": f"beARer {token}"}).status_code == 200
    headers = bearer(token) | {"Origin": "https://elsewhere.test"}
    assert script.post("/api/tickets", headers=headers, json={}).status_code == 403


def test_write_token_cannot_remove_an_approval_requirement_or_merge(desk):
    project = desk.project()
    draft = {"project_id": project["id"], "title": "Fix", "wanted": "Fix the bug.", "approval": True}
    ticket = desk.http.post("/api/tickets", json=draft).json()["ticket"]
    path = f"/api/tickets/{ticket['id']}"
    script = TestClient(desk.http.app, headers=bearer(issue(desk.http, "write")))
    edited = script.post(f"{path}/edit", json=draft | {"approval": False})
    assert edited.json()["ticket"]["approval"]
    assert script.post(f"{path}/settings", json={"approval": False}).status_code == 403
    with desk.store.write() as conn:
        work.set_state(conn, ticket["id"], "approval")
    assert script.post(f"{path}/approve", json={"commit": "a" * 40}).status_code == 403
    assert desk.view(ticket["id"])["state"] == "approval"
    assert desk.view(ticket["id"])["approval"]


def test_duplicate_credentials_are_refused_even_when_both_are_valid(owner_client):
    first = issue(owner_client)
    second = issue(owner_client, "write")
    headers = [("Authorization", f"Bearer {token}") for token in [first, second]]
    assert owner_client.get("/api/tickets", headers=headers).status_code == 401


def test_script_tokens_cannot_browse_or_import_external_issues(owner_client):
    script = TestClient(owner_client.app, headers=bearer(issue(owner_client, "write")))
    assert script.get("/api/repos/1/inbox").status_code == 403
    assert script.post("/api/repos/1/import", json={"numbers": [1]}).status_code == 403
