import json
import shutil
import sqlite3

import pytest

from factory.store import Store, StoreTooNew
from factory.store.db import known_migrations


def tables(store: Store) -> set[str]:
    with store.read() as conn:
        return {r["name"] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}


def install_id(store: Store) -> str:
    with store.read() as conn:
        return conn.execute("SELECT value FROM meta WHERE key = 'install_id'").fetchone()["value"]


def test_a_fresh_start_creates_the_schema(tmp_path):
    store = Store(tmp_path / "factory.db")
    latest = known_migrations()[-1][0]

    assert store.migrate() == latest
    assert store.schema_version() == latest
    assert {"meta", "setup_code", "owners", "sign_ins", "events"} <= tables(store)
    assert len(install_id(store)) == 32


def test_a_second_start_changes_nothing(store):
    before = install_id(store), store.schema_version(), tables(store)

    store.migrate()

    assert (install_id(store), store.schema_version(), tables(store)) == before


def test_a_store_newer_than_the_code_refuses_to_start(store):
    latest = store.schema_version()
    with store.write() as conn:
        conn.execute("UPDATE meta SET value = '999' WHERE key = 'schema_version'")

    with pytest.raises(StoreTooNew) as refused:
        store.migrate()

    assert "999" in str(refused.value) and f"schema {latest}" in str(refused.value)
    assert store.schema_version() == 999  # nothing was changed


def test_a_failed_migration_leaves_the_store_as_it_was(tmp_path):
    folder = tmp_path / "migrations"
    folder.mkdir()
    (folder / "001_first.sql").write_text("CREATE TABLE one (id INTEGER PRIMARY KEY) STRICT;")
    (folder / "002_broken.sql").write_text(
        "CREATE TABLE two (id INTEGER PRIMARY KEY) STRICT;\nINSERT INTO no_such_table VALUES (1);"
    )
    store = Store(tmp_path / "factory.db")

    with pytest.raises(sqlite3.Error):
        store.migrate(folder)

    assert store.schema_version() == 1
    assert "one" in tables(store) and "two" not in tables(store)


def test_migration_numbers_must_have_no_gap(tmp_path):
    folder = tmp_path / "migrations"
    folder.mkdir()
    (folder / "001_first.sql").write_text("SELECT 1;")
    (folder / "003_third.sql").write_text("SELECT 1;")

    with pytest.raises(RuntimeError, match="no gap"):
        Store(tmp_path / "factory.db").migrate(folder)


def test_a_write_that_fails_saves_nothing(store):
    with pytest.raises(RuntimeError):
        with store.write() as conn:
            conn.execute("INSERT INTO events (at, kind) VALUES ('2026-01-01T00:00:00Z', 'test')")
            raise RuntimeError("stop")

    with store.read() as conn:
        assert conn.execute("SELECT count(*) FROM events").fetchone()[0] == 0


def test_the_seventh_migration_carries_over_what_a_store_already_holds(tmp_path):
    """What was kept for each repository loses its own "merge by itself", the default agent becomes
    the default pick, and a session keeps the model its ticket named. The store is filled as it
    was then, in the names of that time, and read as it is now."""
    earlier = tmp_path / "migrations"
    earlier.mkdir()
    for number, file in known_migrations():
        if number <= 6:
            shutil.copy(file, earlier / file.name)
    store = Store(tmp_path / "factory.db")
    assert store.migrate(earlier) == 6
    at = "2026-12-20T09:00:00Z"
    with store.write() as conn:
        for held in (
            "INSERT INTO apps (id, name, auto_merge, floor, issues, created_at) VALUES (1, 'Shop', 1, 'x/**', 1, ?)",
            "INSERT INTO connections (id, kind, role, label, created_at) VALUES (1, 'local', 'code_host', 'Here', ?)",
            "INSERT INTO repos (id, app_id, connection_id, host_ref, main_branch, created_at) "
            "VALUES (1, 1, 1, 'shop', 'main', ?)",
            "INSERT INTO accounts (id, agent, label, kind, created_at) VALUES (1, 'claude', 'Mine', 'none', ?)",
        ):
            conn.execute(held, (at,))
        for ticket_id, kind in ((1, "ship"), (2, "idea")):
            conn.execute(
                "INSERT INTO tickets (id, app_id, kind, key, title, wanted, state, agent, model, created_by, "
                "created_at, updated_at) "
                "VALUES (?, 1, ?, ?, 'A ticket', 'x', 'working', 'claude', 'opus', 'Sam', ?, ?)",
                (ticket_id, kind, f"T-{ticket_id}", at, at),
            )
        conn.execute(
            "INSERT INTO sessions (id, ticket_id, repo_id, account_id, agent, state, branch, started_at) "
            "VALUES (1, 1, 1, 1, 'claude', 'working', 'factory/1-a-ticket', ?)",
            (at,),
        )
        settings = {"slots": 2, "default_agent": "claude"}
        conn.execute("INSERT INTO meta (key, value) VALUES ('settings', ?)", (json.dumps(settings),))

    assert store.migrate() == known_migrations()[-1][0]

    with store.read() as conn:
        project = dict(conn.execute("SELECT * FROM projects").fetchone())
        ticket = conn.execute("SELECT agent, model, level FROM tickets WHERE id = 1").fetchone()
        session = conn.execute("SELECT model, level, model_seen FROM sessions").fetchone()
        kept = json.loads(conn.execute("SELECT value FROM meta WHERE key = 'settings'").fetchone()["value"])
        repo = conn.execute("SELECT issues, issues_cursor FROM repos WHERE id = 1").fetchone()
        idea = conn.execute("SELECT project_id FROM tickets WHERE kind = 'idea'").fetchone()
        # A row that is no project may share a project's name.
        conn.execute("INSERT INTO projects (name, ideas, created_at) VALUES ('shop', 1, ?)", (at,))
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute("INSERT INTO projects (name, created_at) VALUES ('SHOP', ?)", (at,))
    assert project == {
        "id": 1, "name": "Shop", "floor": "x/**", "ideas": 0, "created_at": at, "removed_at": None,
        "earlier_names": "[]",
    }
    assert tuple(repo) == (1, None)  # whether issues are taken is the repository's now
    assert tuple(ticket) == ("claude", "opus", None) and tuple(session) == ("opus", None, None)
    assert kept == {"slots": 2, "default_pick": {"agent": "claude", "model": None, "level": None}}
    assert idea["project_id"] == 1  # an idea that belonged to a project is left where it is


def _store_at(tmp_path, version: int) -> Store:
    """A store as a version of the factory left it: only the migrations up to `version` are run."""
    earlier = tmp_path / f"migrations-{version}"
    earlier.mkdir()
    for number, file in known_migrations():
        if number <= version:
            shutil.copy(file, earlier / file.name)
    store = Store(tmp_path / "factory.db")
    assert store.migrate(earlier) == version
    return store


def test_a_store_of_the_version_before_projects_keeps_what_it_holds(tmp_path):
    """A store made before projects, filled as that version filled it: two rows of what it called
    apps (one with two repositories), the ideas repository, tickets, a session, changes, machines,
    deployments, settings and writes that were still waiting. After the update everything is read
    through the code as it is now."""
    store = _store_at(tmp_path, 13)
    at, later = "2026-12-20T09:00:00Z", "2026-12-20T10:00:00Z"
    floor = json.dumps(["Dependencies", "This app's own floor"])
    with store.write() as conn:
        for held in (
            "INSERT INTO connections (id, kind, role, label, created_at) "
            "VALUES (1, 'github', 'code_host', 'GitHub', ?)",
            "INSERT INTO apps (id, name, floor, issues, issues_cursor, created_at) "
            "VALUES (1, 'Shop', 'billing/**', 1, '2026-12-20T08:00:00Z', ?)",
            "INSERT INTO apps (id, name, created_at) VALUES (2, 'Blog', ?)",
            "INSERT INTO apps (id, name, ideas, issues, created_at) VALUES (3, 'Ideas', 1, 1, ?)",
            "INSERT INTO repos (id, app_id, connection_id, host_ref, main_branch, config, created_at) "
            "VALUES (1, 1, 1, 'sam/shop', 'main', '{\"deploy\": \"Deploy\", \"floor\": [\"secrets/**\"]}', ?)",
            "INSERT INTO repos (id, app_id, connection_id, host_ref, main_branch, created_at) "
            "VALUES (2, 1, 1, 'sam/shop-site', 'main', ?)",
            "INSERT INTO repos (id, app_id, connection_id, host_ref, main_branch, created_at) "
            "VALUES (3, 2, 1, 'sam/blog', 'trunk', ?)",
            "INSERT INTO repos (id, app_id, connection_id, host_ref, main_branch, created_at) "
            "VALUES (4, 3, 1, 'sam/ideas', 'main', ?)",
            "INSERT INTO accounts (id, agent, label, kind, created_at) VALUES (1, 'claude', 'Mine', 'none', ?)",
            "INSERT INTO machines (id, name, kind, os, created_at) VALUES (1, 'mac', 'ssh', 'macos', ?)",
        ):
            conn.execute(held, (at,))
        conn.execute("INSERT INTO machine_apps (machine_id, app_id) VALUES (1, 1)")
        tickets = (
            (1, 1, "ship", "github", "#7", 7, "done", floor),
            (2, 1, "ship", "console", "T-2", None, "done", "[]"),
            (3, 2, "ship", "console", "T-3", None, "draft", "[]"),
            (4, 3, "idea", "github", "#2", 2, "needs_owner", "[]"),
        )
        for ticket_id, app_id, kind, source, key, issue, state, touched in tickets:
            conn.execute(
                "INSERT INTO tickets (id, app_id, kind, source, key, issue, title, wanted, state, floor, created_by, "
                "created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, 'A ticket', 'x', ?, ?, 'Sam', ?, ?)",
                (ticket_id, app_id, kind, source, key, issue, state, touched, at, at),
            )
            conn.execute(
                "INSERT INTO ticket_phases (ticket_id, at, state, by) VALUES (?, ?, ?, 'Sam')", (ticket_id, at, state)
            )
        conn.execute(
            "INSERT INTO sessions (id, ticket_id, repo_id, account_id, agent, state, branch, started_at) "
            "VALUES (1, 1, 1, 1, 'claude', 'done', 'factory/1-a-ticket', ?)",
            (at,),
        )
        conn.execute("UPDATE sessions SET model = 'opus', level = 'high' WHERE id = 1")
        for turn in (1, 2):
            conn.execute(
                "INSERT INTO turns (id, session_id, n, message, started_at, ended_at) VALUES (?, 1, ?, 'prompt', ?, ?)",
                (turn, turn, at, later),
            )
            conn.execute(
                "INSERT INTO session_events (session_id, turn_id, at, type, data) VALUES (1, ?, ?, 'started', ?)",
                (turn, at, json.dumps({"model": f"opus-version-{turn}"})),
            )
        for change_id, ticket_id, branch in ((1, 1, "factory/1-a-ticket"), (2, 2, "factory/2-a-ticket")):
            conn.execute(
                "INSERT INTO changes (id, ticket_id, repo_id, branch, host_number, url, title, body, head_commit, "
                "created_at, merged_at, merge_commit) VALUES (?, ?, 1, ?, '12', 'https://example.test/12', 'A change', "
                "'x', 'abc', ?, ?, 'c0ffee')",
                (change_id, ticket_id, branch, at, later),
            )
        runs = (
            (1, "101", "failed", "timed_out", "https://example.test/run/101"),  # the first try
            (2, "102", "done", "", "https://example.test/run/102"),  # run again: it went out
            (3, "103", "failed", "failure", "https://example.test/run/103"),  # the next one failed
            (4, "104", "running", "", ""),  # and one had not ended
        )
        for run_id, ref, state, reason, url in runs:
            conn.execute(
                "INSERT INTO deployments (id, app_id, repo_id, run_ref, pipeline, head_commit, state, reason, url, "
                "started_at, ended_at, seen_at) VALUES (?, 1, 1, ?, 'Deploy', 'c0ffee', ?, ?, ?, ?, ?, ?)",
                (run_id, ref, state, reason, url, later, None if state == "running" else later, later),
            )
        conn.executemany(
            "INSERT INTO deployment_changes (deployment_id, change_id) VALUES (?, ?)", [(1, 1), (2, 1), (3, 2), (4, 2)]
        )
        conn.execute(
            "INSERT INTO ticket_phases (ticket_id, at, state, by) VALUES (1, ?, 'deployed', 'Factory')", (later,)
        )
        settings = {"slots": 2, "deploy_minutes": 45, "muted_kinds": ["deploy", "merged"]}
        conn.execute("INSERT INTO meta (key, value) VALUES ('settings', ?)", (json.dumps(settings),))
        conn.execute(
            "INSERT INTO notifications (at, kind, title, link) VALUES (?, 'deploy', 'Shop: the deployment failed', "
            "'/deployments?app_id=1')",
            (later,),
        )
        for kind, payload, key in (
            ("issue_labels", {"app_id": 1}, "issue_labels:1:abc"),
            ("issue_state", {"ticket_id": 1, "names": []}, "issue_state:1:2"),
        ):
            conn.execute(
                "INSERT INTO outbox (kind, payload, idem_key, state, next_try_at, created_at) "
                "VALUES (?, ?, ?, 'pending', ?, ?)",
                (kind, json.dumps(payload), key, at, at),
            )

    assert store.migrate() == known_migrations()[-1][0]

    from factory import after_merge, work
    from factory import settings as kept_settings  # noqa: PLC0415
    from factory.modules.machines import machines  # noqa: PLC0415

    with store.read() as conn:
        history = work.turn_history(conn, 1)
        assert [(t["agent"], t["model"], t["level"], t["model_seen"]) for t in history] == [
            ("claude", "opus", "high", "opus-version-1"),
            ("claude", "opus", "high", "opus-version-2"),
        ]
        assert all(t["reply"] is None and "message" not in t for t in history)
        projects = work.projects(conn)
        # The floor patterns the repository's `factory.toml` held are the project's own now: nothing is less guarded.
        kept_floor = "billing/**\n# From factory.toml, as it was last read:\nsecrets/**"
        assert [(p["id"], p["name"], p["floor"]) for p in projects] == [(2, "Blog", ""), (1, "Shop", kept_floor)]
        shop = projects[1]["repos"]
        # The repository that was read keeps the choice and the place; its second starts with none taken.
        taken = [(r["id"], r["host_ref"], r["issues"]) for r in shop]
        assert taken == [(1, "sam/shop", True), (2, "sam/shop-site", False)]
        assert tuple(conn.execute("SELECT issues, issues_cursor FROM repos WHERE id = 1").fetchone()) == (
            1,
            "2026-12-20T08:00:00Z",
        )
        assert projects[0]["repos"][0]["main_branch"] == "trunk"
        chosen = work.ideas_repo(conn)
        assert (chosen["host_ref"], chosen["issues"]) == ("sam/ideas", 1)

        # Every ticket keeps its key and its issue, and names the repository it worked in.
        seen = {t["id"]: t for t in work.tickets(conn)}
        assert [(seen[n]["key"], seen[n]["project"], seen[n]["repo"], seen[n]["issue"]) for n in (1, 2, 3, 4)] == [
            ("#7", "Shop", "sam/shop", 7),
            ("T-2", "Shop", "sam/shop", None),
            ("T-3", "Blog", "sam/blog", None),
            ("#2", None, None, 2),  # an idea is shown with no project and no repository
        ]
        assert conn.execute("SELECT repo_id FROM tickets WHERE id = 4").fetchone()[0] == 4
        first = work.ticket_view(conn, 1)
        assert first["floor"] == ["Dependencies", "This project's own floor"]
        assert [phase["state"] for phase in first["phases"]] == ["done"]  # no `deployed` phase any more

        # Past deployments are what ran after each change's merge: the newest that ended, per change.
        assert first["after_merge"]["state"] == "passed" and first["after_merge"]["commit"] == "c0ffee"
        assert first["after_merge"]["runs"] == [
            {"name": "Deploy", "status": "completed", "conclusion": "success", "url": "https://example.test/run/102"}
        ]
        second = work.ticket_view(conn, 2)["after_merge"]
        assert second["state"] == "failed" and second["failed"][0]["conclusion"] == "failure"
        listed = after_merge.listing(conn, project_id=1)["records"]
        assert [(r["ticket_key"], r["state"], r["needs_you"]) for r in listed] == [
            ("T-2", "failed", True),
            ("#7", "passed", False),
        ]
        assert not conn.execute("SELECT 1 FROM after_merges WHERE notified = 0").fetchone()  # none is told of again
        tables = {row["name"] for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        assert not tables & {"apps", "machine_apps", "deployments", "deployment_changes"}

        assert machines.view(conn, conn.execute("SELECT * FROM machines").fetchone())["projects"] == [1]
        kept = kept_settings.read(conn)
        assert kept["slots"] == 2 and "deploy_minutes" not in kept and kept["after_merge_minutes"] == 60
        assert kept["muted_kinds"] == ["after_merge", "merged"]
        told = conn.execute("SELECT kind, link FROM notifications").fetchone()
        assert tuple(told) == ("after_merge", "/after-merge?project_id=1")
        waiting = {row["kind"]: json.loads(row["payload"]) for row in conn.execute("SELECT kind, payload FROM outbox")}
        assert waiting == {"issue_labels": {"repo_id": 1}, "issue_state": {"ticket_id": 1, "names": []}}


def test_old_comments_are_not_assigned_to_a_prototype_after_upgrade(tmp_path):
    earlier = tmp_path / "earlier"
    earlier.mkdir()
    for number, path in known_migrations():
        if number <= 22:
            shutil.copy(path, earlier)
    store = Store(tmp_path / "factory.db")
    store.migrate(earlier)
    with store.write() as conn:
        conn.execute("INSERT INTO projects (name, created_at) VALUES ('A', 'then')")
        conn.execute(
            "INSERT INTO tickets (project_id, key, title, wanted, done_when, state, source, created_by, "
            "created_at, updated_at) "
            "VALUES (1, 'A-1', 'Header', 'Header', '', 'draft', 'console', 'Pat', 'then', 'then')"
        )
        conn.execute("INSERT INTO previews (ticket_id, rev, path, created_at) VALUES (1, 1, 'private', 'then')")
        conn.execute(
            "INSERT INTO ticket_comments (ticket_id, who, author, body, created_at, adjustments) "
            """VALUES (1, 'owner', 'Pat', 'Keep it', 'then', '{"size":2}')"""
        )
    store.migrate()
    with store.read() as conn:
        [comment] = conn.execute("SELECT * FROM ticket_comments")
        assert comment["preview_id"] is None
        assert json.loads(comment["adjustments"]) == {"size": 2}


def test_evidence_upgrade_preserves_files_delivery_and_unclassified_history(tmp_path):
    from pathlib import Path

    from factory import evidence, outbox, work
    from factory.store import now

    store = _store_at(tmp_path, 37)
    with store.write() as conn:
        conn.execute("INSERT INTO connections (kind, role, label, created_at) VALUES ('local','code_host','Here',?)",
                     (now(),))
        project = work.add_project(conn, "Books")
        repo = work.add_repo(conn, project, 1, "books", "main")
        ticket = work.add_ticket(conn, project, "Order", "Keep the order", "", "Test", True)
        conn.execute(
            "INSERT INTO changes (ticket_id, repo_id, branch, title, body, head_commit, created_at) "
            "VALUES (?, ?, 'books', 'Order', 'Sorted', 'abc', ?)", (ticket, repo, now())
        )
        for number, host in ((7, "https://example.invalid/7"), (8, None)):
            path = tmp_path / f"{number}.png"
            path.write_bytes(bytes([number]))
            conn.execute(
                "INSERT INTO evidence (id, ticket_id, name, caption, media_type, path, size, created_at, host_url) "
                "VALUES (?, ?, 'before.png', ?, 'image/png', ?, 1, ?, ?)",
                (number, ticket, f"After {number}", str(path), now(), host),
            )
        pending = outbox.enqueue(conn, "change_text", {"change_id": 1}, "change_text:1:e8")
        conn.execute("UPDATE outbox SET attempts = 2, last_error = 'offline' WHERE id = ?", (pending,))
        waiting = dict(conn.execute("SELECT * FROM outbox WHERE id = ?", (pending,)).fetchone())
        original = [dict(row) for row in conn.execute("SELECT * FROM evidence ORDER BY id")]

    assert store.migrate() == known_migrations()[-1][0]
    with store.write() as conn:
        assert [dict(row) for row in conn.execute("SELECT * FROM evidence ORDER BY id")] == original
        assert dict(conn.execute("SELECT * FROM outbox WHERE id = ?", (pending,)).fetchone()) == waiting
        assert tuple(conn.execute("SELECT * FROM evidence_work").fetchone()) == (ticket, 1, 1)
        for table in ("evidence_details", "evidence_reuse", "criteria", "criterion_versions",
                      "criterion_reports", "criterion_files"):
            assert not conn.execute(f"SELECT 1 FROM {table}").fetchone()
        # The former client's arguments still work, even with another identical name.
        session = dict(ticket_id=ticket, id=None)
        assert evidence.add(conn, tmp_path, session, "before.png", "After 9", b"9") == 9
    with Store(store.path).read() as conn:
        items = evidence.listing(conn, ticket)
        assert [(i["id"], i["caption"], i["url"], i["on_change"]) for i in items] == [
            (7, "After 7", "/api/evidence/7", True), (8, "After 8", "/api/evidence/8", False),
            (9, "After 9", "/api/evidence/9", False),
        ]
        assert [Path(evidence.file(conn, i["id"])["path"]).read_bytes() for i in items] == [b"\x07", b"\x08", b"9"]
        assert all("review" not in item for item in items[:2])
        assert items[2]["review"] == {"ticket_round": 1, "change_id": 1}
        assert not conn.execute("PRAGMA foreign_key_check").fetchall()


def test_review_storage_constrains_links_to_the_work_and_wording_version(store):
    with store.write() as conn:
        conn.execute("INSERT INTO projects (name, created_at) VALUES ('Books', 'now')")
        conn.execute(
            "INSERT INTO tickets (project_id, key, title, wanted, state, created_by, created_at, updated_at) "
            "VALUES (1, 'T-1', 'Order', 'Sort', 'working', 'Test', 'now', 'now')"
        )
        conn.execute("INSERT INTO connections (kind, role, label, created_at) VALUES ('local','code_host','A','now')")
        conn.execute("INSERT INTO repos (project_id, connection_id, host_ref, main_branch, created_at) "
                     "VALUES (1, 1, 'books', 'main', 'now')")
        conn.execute("INSERT INTO accounts (agent, label, kind, created_at) VALUES ('fake', 'Test', 'none', 'now')")
        conn.execute("INSERT INTO sessions (ticket_id, repo_id, account_id, agent, state, branch, started_at) "
                     "VALUES (1, 1, 1, 'fake', 'working', 'books', 'now')")
        conn.execute("INSERT INTO evidence_work VALUES (1, 1, NULL), (1, 2, NULL)")
        for number in (1, 2):
            conn.execute("INSERT INTO evidence (ticket_id, name, media_type, path, size, created_at) "
                         "VALUES (1, 'books.txt', 'text/plain', 'sample', 1, 'now')")
            conn.execute("INSERT INTO evidence_details (evidence_id, ticket_id, ticket_round) VALUES (?, 1, ?)",
                         (number, number))
        reuse = "INSERT INTO evidence_reuse VALUES (NULL, 1, 1, ?, ?, 1, 'fake', 'same output', 'now')"
        conn.execute(reuse, (1, "b" * 40))
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(reuse, (1, "b" * 40))
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(reuse, (2, "b" * 40))
        conn.execute("INSERT INTO criteria VALUES (1, 1, 0, NULL)")
        conn.execute("INSERT INTO criterion_versions VALUES "
                     "(1, 1, 1, 'Keep order', 'done_when', 'Keep order', 'owner', 'Test', 'now')")
        report = ("INSERT INTO criterion_reports VALUES "
                  "(NULL, 1, 1, 1, ?, NULL, 1, 'fake', 'unverified', 'No device', '', NULL, 'now', ?)")
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(report, (2, "unknown version"))
        conn.execute(report, (1, "first"))
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(report, (1, "first"))
        conn.execute("INSERT INTO criterion_files VALUES (1, 1, 1, 1)")
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute("INSERT INTO criterion_files VALUES (1, 1, 1, 2)")
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute("INSERT INTO criterion_files VALUES (1, 2, 1, 2)")
