"""Exercise a distribution which really lacks the optional source, in a clean interpreter."""

import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ENGINE = Path(__file__).resolve().parents[1]
ROUTES = {
    "reviews": "/api/reviews",
    "browser": "/session-api/browser/address",
    "machines": "/api/machines",
    "ideas": "/api/ideas-repository",
    "web_push": "/api/push/key",
    "github": "/api/connections/github/callback",
}


@pytest.mark.whole_factory
@pytest.mark.parametrize("absent", [*((name,) for name in ROUTES), tuple(ROUTES)])
def test_without_packages(tmp_path, absent):
    target = tmp_path / "factory"
    shutil.copytree(ENGINE / "factory", target, ignore=shutil.ignore_patterns("__pycache__"))
    for name in absent:
        folder = target / "modules" / name
        assert folder.is_dir()
        shutil.rmtree(folder)
    shutil.copyfile(ENGINE / "tests/conftest.py", tmp_path / "conftest.py")
    (tmp_path / "test_distribution.py").write_text(f"missing = { {key: ROUTES[key] for key in absent}!r}\n" + CHECK)
    result = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "test_distribution.py"],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        timeout=80,
    )
    assert result.returncode == 0, result.stdout + result.stderr


CHECK = """
def test_shipping(live):
    http = live.http
    names = {item["name"] for item in http.get("/api/modules").json()["modules"]}
    enabled = http.get("/api/meta").json()["modules"]
    for name, route in missing.items():
        assert name not in names
        if name == "github":
            from factory import hooks, providers
            assert name not in enabled
            assert name not in providers.CODE_HOSTS and name not in providers.TICKET_SOURCES
            assert name not in providers.CONNECTIONS and name not in hooks.NOTIFIERS
        else:
            assert not enabled[name]
        call = http.post if route.startswith("/session-api/") else http.get
        assert call(route).status_code == 404
        assert http.post("/api/modules/" + name, json={"enabled": True}).status_code == 404
    for page in ("settings", "overview", "readiness", "tickets"):
        assert http.get("/api/" + page).is_success
    ticket = live.ticket(live.project()["id"])
    done = live.wait(ticket["id"], "done", "needs_owner")
    assert done["state"] == "done" and done["change"]["head_commit"]
"""


def test_smaller_build_preserves_an_existing_store(desk, tmp_path):
    from factory import notify, outbox, settings

    idea = desk.http.post("/api/tickets", json={"title": "Explore", "kind": "idea", "wanted": "Go", "start": True})
    assert idea.is_success
    session = desk.engine._next_session()
    with desk.store.write() as conn:
        conn.execute(
            "UPDATE sessions SET job_wait_since = 'x', state = 'queued', key_hash = NULL WHERE id = ?", (session,)
        )
    assert desk.http.post("/api/settings", json={"review_hour": 17, "muted_kinds": ["review"]}).is_success
    with desk.store.write() as conn:
        notify.add(conn, "choice", None, "Pending push")
        for kind in ("remove_folder", "push_prototypes"):
            outbox.enqueue(conn, kind, {"repo_id": -1}, kind)
    reduced = tmp_path / "reduced"
    shutil.copytree(ENGINE / "factory", reduced / "factory", ignore=shutil.ignore_patterns("__pycache__", *ROUTES))
    result = subprocess.run(
        [sys.executable, "-c", REOPEN, str(desk.engine.data_dir), str(desk.store.path)],
        cwd=reduced,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    with desk.store.read() as conn:
        assert settings.read(conn)["review_hour"] == 17
        assert settings.read(conn)["slots"] == 2
        assert settings.read(conn)["muted_kinds"] == ["choice", "review"]
        assert conn.execute("SELECT pushed_at FROM notifications WHERE title = 'Pending push'").fetchone()[0] is None
        writes = conn.execute("SELECT state, attempts FROM outbox WHERE kind IN ('remove_folder','push_prototypes')")
        assert [tuple(row) for row in writes] == [("pending", 0)] * 2
    assert desk.engine._next_session() is not None


REOPEN = """
import asyncio, sys
from pathlib import Path
from factory import modules, notify, settings
from factory.engine import Engine
from factory.store import Store

assert not modules.PACKAGES
engine = Engine(Store(Path(sys.argv[2])), Path(sys.argv[1]), dev=True)
engine.prepare()
assert engine._next_session() is None
with engine.store.read() as conn:
    assert conn.execute("SELECT job_wait_since FROM sessions").fetchone()[0] is None
from fastapi.testclient import TestClient
from factory.api import create_app
static = engine.data_dir / "static"
static.mkdir()
(static / "index.html").write_text("Console")
http = TestClient(create_app(engine.store, engine=engine, static_dir=static))
assert http.get("/tickets").text == "Console"
for path in ("/previews/old-link/", "/session-api/machines", "/session-api/jobs/J-1"):
    assert http.get(path).status_code == 404, path
assert http.post("/session-api/browser/address").status_code == 404
assert not engine.module_state
with engine.store.write() as conn:
    settings.change(conn, {"slots": 2, "muted_kinds": ["review", "choice"]}, "Sam", engine.adapters, set(notify.KINDS))

async def tick():
    await engine.tick()
    await asyncio.gather(*engine.beside)

asyncio.run(tick())
"""


def test_closing_a_ticket_still_ends_checks_and_records_cleanup_with_machines_off(desk):
    from factory import work
    from factory.store import now

    ticket = desk.ticket(desk.project()["id"])["id"]
    assert desk.http.post("/api/modules/machines", json={"enabled": False}).is_success
    with desk.store.write() as conn:
        machine = conn.execute(
            "INSERT INTO machines (name, kind, os, created_at) VALUES ('box', 'local', 'linux', ?)", (now(),)
        ).lastrowid
        conn.execute(
            "INSERT INTO builds (kind, ticket_id, state, queued_at, started_at, machine_id) "
            "VALUES ('job', ?, 'done', ?, ?, ?)",
            (ticket, now(), now(), machine),
        )
        conn.execute(
            "INSERT INTO builds (kind, ticket_id, state, queued_at) VALUES ('checks', ?, 'running', ?)", (ticket, now())
        )
        work.set_state(conn, ticket, "closed")
        assert conn.execute("SELECT state FROM builds WHERE kind = 'checks'").fetchone()[0] == "cancelled"
        assert conn.execute("SELECT state FROM outbox WHERE kind = 'remove_folder'").fetchone()[0] == "pending"


def test_disabling_ideas_during_a_repository_lookup_stops_the_write(desk, monkeypatch):
    from factory import modules
    from factory.modules.ideas import previews

    async def turn_off(_):
        with desk.store.write() as conn:
            modules.change(conn, "ideas", False)

    monkeypatch.setattr(previews, "head", turn_off)
    repo = desk.http.get("/api/ideas-repository").json()["repository"]
    response = desk.http.post(
        "/api/ideas-repository", json={"connection_id": repo["connection_id"], "repo": repo["name"]}
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "module_off"
