"""The four optional built-ins can be put away without losing data or the core shipping path."""

import asyncio

import pytest

from factory.modules.machines import jobs, runtime
from factory.modules.reviews import reviews

OPTIONAL = ("machines", "browser", "ideas", "reviews")


def switch(http, name, enabled):
    result = http.post(f"/api/modules/{name}", json={"enabled": enabled})
    assert result.status_code == 200, result.text
    assert next(m for m in result.json()["modules"] if m["name"] == name)["enabled"] is enabled


def test_catalog_is_owner_only_and_keeps_required_providers(owner_client):
    http = owner_client
    r = http.get("/api/modules")
    assert r.status_code == 200
    catalog = {m["name"]: m for m in r.json()["modules"]}
    for name in OPTIONAL:
        assert catalog[name]["enabled"] and catalog[name]["description"] and not catalog[name]["locked"]
        assert not catalog[name]["permanent"]
    assert catalog["github"]["locked"] and catalog["github"]["permanent"]
    assert catalog["github"]["provides"] == ["code_host", "ticket_source"]
    assert catalog["web_push"]["provides"] == ["channel"]
    # What is set up inside a module is counted for the number beside its settings.
    assert (catalog["machines"]["count"], catalog["machines"]["counted"]) == (0, "machines")
    assert (catalog["github"]["count"], catalog["web_push"]["count"]) == (0, 0)
    assert catalog["reviews"]["count"] is None and catalog["reviews"]["counted"] == ""
    agents = {a["name"]: a["accounts"] for a in http.get("/api/meta").json()["agents"]}
    assert agents
    for name, n in agents.items():
        assert (catalog[name]["count"], catalog[name]["counted"]) == (n, "accounts")
    assert agents == {a["name"]: a["accounts"] for a in http.get("/api/settings").json()["agents"]}
    assert http.post("/api/modules/github", json={"enabled": False}).status_code == 409
    assert http.post("/api/modules/made-up", json={"enabled": False}).status_code == 404
    token = http.post("/api/tokens", json={"name": "bot", "scope": "write"}).json()["token"]
    auth = {"Authorization": f"Bearer {token}"}
    assert http.get("/api/modules", headers=auth).status_code == 403
    assert http.post("/api/modules/browser", json={"enabled": False}, headers=auth).status_code == 403


def test_switches_keep_the_data_and_freeze_queued_work(desk):
    http = desk.http
    idea = http.post("/api/tickets", json={"title": "Garden", "wanted": "Explore", "kind": "idea", "start": True})
    key = idea.json()["ticket"]["id"]
    switch(http, "ideas", False)
    assert not http.get("/api/meta").json()["modules"]["ideas"]
    assert http.get("/api/tickets").json()["tickets"] == []
    assert not http.get("/api/overview").json()["up_next"]
    assert http.get(f"/api/tickets/{key}").status_code == 404
    assert http.post(f"/api/tickets/{key}/close").status_code == 404
    assert desk.engine._next_session() is None
    assert http.post("/api/tickets", json={"kind": "idea", "title": "X", "wanted": "Y"}).status_code == 409
    assert http.get("/previews/factory.js").status_code == 404
    switch(http, "ideas", True)
    assert desk.view(key)["state"] == "ready"
    assert desk.engine._next_session() is not None
    assert http.post("/api/modules/ideas", json={"enabled": False}).status_code == 409


def test_no_timer_or_route_when_off(desk, monkeypatch):
    for name in OPTIONAL:
        switch(desk.http, name, False)
    for path in ("machines", "machines/key", "builds", "reviews", "ideas-repository", "build-targets"):
        assert desk.http.get(f"/api/{path}").status_code == 404
    for route in ("browser/address", "jobs/check", "preview", "round"):
        refusal = desk.http.post(f"/session-api/{route}", json={})
        assert refusal.status_code == 409 and "off" in refusal.json()["error"]["message"]
    assert desk.http.post("/api/settings", json={"review_on": True}).status_code == 409
    assert desk.http.post("/api/settings", json={"paused": True}).is_success
    calls = []

    async def timer(engine):
        calls.append(engine)

    async def tick():
        await desk.engine.tick()
        await asyncio.gather(*desk.engine.beside)

    monkeypatch.setattr(jobs, "tick", timer)
    monkeypatch.setattr(reviews, "due", timer)
    asyncio.run(tick())
    assert not calls


@pytest.mark.whole_factory
def test_ship_with_all_four_modules_off(live):
    for name in OPTIONAL:
        switch(live.http, name, False)
    ticket = live.ticket(live.project()["id"])
    done = live.wait(ticket["id"], "done", "needs_owner")
    assert done["state"] == "done" and done["change"]["head_commit"]


def test_disabled_ticket_cannot_be_detected_without_signing_in(desk):
    from fastapi.testclient import TestClient

    ticket = desk.http.post("/api/tickets", json={"title": "Garden", "wanted": "Explore", "kind": "idea"})
    switch(desk.http, "ideas", False)
    anon = TestClient(desk.http.app)
    assert anon.get(f"/api/tickets/{ticket.json()['ticket']['id']}").status_code == 401
    assert anon.get("/api/ideas-repository").status_code == 401


def test_prototype_first_cannot_be_bypassed_and_other_work_can_still_start(desk):
    project = desk.project()
    asked = {"project_id": project["id"], "title": "Try this", "wanted": "Add it", "prototype_first": True}
    first = desk.http.post("/api/tickets", json=asked | {"start": True}).json()["ticket"]
    switch(desk.http, "ideas", False)
    assert desk.http.post("/api/tickets", json=asked).status_code == 409
    second = desk.ticket(project["id"])
    session = desk.engine._next_session()
    assert desk.view(first["id"])["state"] == "ready"
    assert desk.view(second["id"])["sessions"][0]["id"] == session


def test_every_listed_locked_provider_refuses_changes(desk):
    for item in desk.http.get("/api/modules").json()["modules"]:
        if item["locked"]:
            result = desk.http.post(f"/api/modules/{item['name']}", json={"enabled": False})
            assert result.status_code == 409
            assert result.json()["error"]["message"] == item["locked"]


def test_off_commands_are_not_offered_in_session_help(desk):
    from factory import guide

    for name in OPTIONAL:
        switch(desk.http, name, False)
    desk.ticket(desk.project()["id"])
    session_id = desk.engine._next_session()
    with desk.store.read() as conn:
        session = conn.execute("SELECT * FROM sessions WHERE id = ?", (session_id,)).fetchone()
        help_text = guide.help_text(conn, session, browser="ready")
    offered = help_text.split("## This session")[0]
    for command in ("run", "browser", "record", "machines", "screenshot", "preview publish"):
        assert f"`factory {command}" not in offered
    assert "`factory evidence add" in offered


def test_the_clone_build_uses_the_saved_browser_switch(tmp_path):
    import subprocess
    from pathlib import Path

    from factory import modules
    from factory.config import store_file
    from factory.store import Store

    assert modules.browser_enabled(tmp_path)
    path = store_file(tmp_path)
    path.parent.mkdir()
    store = Store(path)
    store.migrate()
    for on in (True, False):
        with store.write() as conn:
            modules.change(conn, "browser", on)
        assert modules.browser_enabled(tmp_path) is on
        # Exercise the actual clone build script, substituting a Docker command that logs builds.
        script = """
        set -eu
        . deploy/lib.sh
        say() { :; }
        docker() {
          if [ "$1" = run ]; then
            echo "$SWITCH"
          else
            echo "$*"
          fi
        }
        build_images engine workbench browser registry volume
        """
        logs = subprocess.check_output(
            ["sh", "-c", script],
            cwd=Path(__file__).resolve().parents[2],
            env={"SWITCH": "on" if on else "off"},
            text=True,
        )
        assert "workbench.Dockerfile" in logs
        assert ("browser.Dockerfile" in logs) is on


def test_a_job_cannot_be_queued_after_a_switch_during_upload(desk, monkeypatch):
    from factory import modules
    from factory.auth import Refused

    async def body():
        yield b"{}\narchive"

    async def check(engine, session, params):
        with engine.store.write() as conn:
            modules.change(conn, "machines", False)
        return {"id": 1, "name": "desk"}, "echo hello", [], ""

    monkeypatch.setattr(jobs, "check", check)
    with pytest.raises(Refused, match="off"):
        asyncio.run(jobs.submit(desk.engine, {"id": 1, "ticket_id": 1}, body()))
    with desk.store.read() as conn:
        assert not conn.execute("SELECT 1 FROM builds").fetchone()
    assert not list(runtime(desk.engine).jobs_dir.glob("*.tar"))


def test_cannot_turn_off_browser_while_it_is_starting(desk):
    from types import SimpleNamespace

    lock = asyncio.Lock()
    asyncio.run(lock.acquire())
    desk.engine.agents.containers = SimpleNamespace(
        browser_locks={"starting": lock}, browsers={}, problem=None, browser_problem=None
    )
    response = desk.http.post("/api/modules/browser", json={"enabled": False})
    assert response.status_code == 409
    assert desk.http.get("/api/meta").json()["modules"]["browser"]
    lock.release()
    switch(desk.http, "browser", False)


def test_review_delivery_says_done(desk):
    import json

    from factory import outbound, sessions
    from factory.agents.base import Ended

    ticket = desk.ticket(desk.project()["id"])
    session = desk.engine._next_session()
    with desk.store.write() as conn:
        outbound.add(conn, "https://example.org", ["review"])
        conn.execute("UPDATE tickets SET kind = 'review' WHERE id = ?", (ticket["id"],))
        conn.execute("UPDATE sessions SET reported_done = 1 WHERE id = ?", (session,))
    sessions._finish(desk.store, session, Ended("completed"))
    with desk.store.read() as conn:
        [row] = conn.execute("SELECT payload FROM outbox WHERE kind = 'event'")
        assert json.loads(row["payload"])["body"]["state"] == "done"
    assert outbound.previews()["review"]["state"] == "done"


def test_turning_off_mid_tick_preserves_queued_writes(desk, monkeypatch):
    from factory import modules, outbox

    async def earlier(write):
        with desk.store.write() as conn:
            modules.change(conn, "machines", False)
            modules.change(conn, "ideas", False)

    calls = []

    async def machine_work(*args):
        calls.append(args)

    async def run():
        await desk.engine.tick()
        await asyncio.gather(*desk.engine.beside)

    monkeypatch.setattr(jobs, "tick", machine_work)
    monkeypatch.setattr(jobs, "remove_folder", machine_work)
    desk.engine.handlers["earlier"] = earlier
    with desk.store.write() as conn:
        for kind in ("earlier", "remove_folder", "push_prototypes"):
            outbox.enqueue(conn, kind, {"repo_id": -1}, kind)
    asyncio.run(run())
    assert calls == []
    with desk.store.read() as conn:
        queued = conn.execute("SELECT state, attempts FROM outbox WHERE kind != 'earlier'")
        assert [tuple(r) for r in queued] == [("pending", 0), ("pending", 0)]


def test_history_can_identify_unavailable_ticket_links(desk):
    from factory import notify

    body = {"title": "Look", "wanted": "Explore", "kind": "idea"}
    ticket = desk.http.post("/api/tickets", json=body).json()["ticket"]
    with desk.store.write() as conn:
        notify.about(conn, "question", ticket["id"])
    switch(desk.http, "ideas", False)
    [notice] = desk.http.get("/api/notifications").json()["notifications"]
    assert notice["ticket_kind"] == "idea"
    events = desk.http.get("/api/activity").json()["items"]
    assert any(e["ticket_id"] == ticket["id"] and e["ticket_kind"] == "idea" for e in events)


def test_module_settings_own_their_defaults_and_documentation():
    from factory import docs, modules, settings

    for item in modules.PACKAGES:
        for key, field in item.settings.items():
            assert field.description and field.page
            assert docs.SETTINGS[key] == (field.description, field.page)
            assert settings.DEFAULTS[key] == field.default
            assert settings._checked(key, field.default, {}, set()) == field.default
