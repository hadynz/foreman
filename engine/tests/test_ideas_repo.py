"""Where ideas live: one ideas repository, kept apart from the projects, and what Build it can target."""

import asyncio
import base64
import io
import json
import subprocess
import tarfile
from pathlib import Path

import pytest

from factory import connections, work
from factory.auth import Refused
from factory.modules.ideas import previews, runtime
from factory.store import now

REPOS = [
    {"name": "acme/ideas", "main_branch": "main", "private": True},
    {"name": "acme/shop", "main_branch": "trunk", "private": True},
    {"name": "acme/site", "main_branch": "main", "private": False},
]


def github(store) -> int:
    """A GitHub connection as the store keeps one. Nothing here reaches GitHub."""
    with store.write() as conn:
        cur = conn.execute(
            "INSERT INTO connections (kind, role, label, created_at) "
            "VALUES ('github', 'code_host', 'GitHub (acme)', ?)",
            (now(),),
        )
        return int(cur.lastrowid)


def rows(store, sql: str, *args) -> list[dict]:
    with store.read() as conn:
        return [dict(r) for r in conn.execute(sql, args)]


def refusal(call) -> str:
    with pytest.raises(Refused) as refused:
        call()
    return refused.value.code


@pytest.fixture
def reaches(monkeypatch):
    """Make the GitHub connection reach REPOS, marked with what the store says each already is."""

    real = connections.repos

    async def repos(engine, connection_id: int) -> list[dict]:
        if connections.one(engine, connection_id)["kind"] != "github":
            return await real(engine, connection_id)  # the stand-in code host lists its own
        with engine.store.read() as conn:
            used = {
                r["host_ref"]: r["ideas"]
                for r in conn.execute(
                    "SELECT r.host_ref, a.ideas FROM repos r JOIN projects a ON a.id = r.project_id "
                    "WHERE r.connection_id = ?",
                    (connection_id,),
                )
            }
        return [
            r | {"added": r["name"] in used, "is_project": used.get(r["name"]) == 0, "ideas": used.get(r["name"]) == 1}
            for r in REPOS
        ]

    monkeypatch.setattr(connections, "repos", repos)


def test_the_ideas_repository_is_never_a_project_and_a_projects_repository_is_never_the_ideas_repository(store):
    hub = github(store)
    with store.write() as conn:
        shop, shop_repo = work.project_for_repo(conn, hub, "acme/shop", "trunk")
        assert work.ideas_repo(conn) is None
        work.choose_ideas_repo(conn, hub, "acme/ideas", "main")
        chosen = work.ideas_repo(conn)

        assert (chosen["connection_id"], chosen["host_ref"], chosen["label"]) == (hub, "acme/ideas", "GitHub (acme)")
        assert [(a["id"], a["name"]) for a in work.projects(conn)] == [(shop, "shop")]  # named after its repository
        assert refusal(lambda: work.choose_ideas_repo(conn, hub, "acme/shop", "trunk")) == "is_a_project"
        assert refusal(lambda: work.project_for_repo(conn, hub, "acme/ideas", "main")) == "is_ideas_repository"
        assert refusal(lambda: work.choose_ideas_repo(conn, hub, "acme/unknown", None)) == "no_such_repo"
        assert work.project_for_repo(conn, hub, "acme/shop", "trunk") == (shop, shop_repo)  # in a project: that one
        # Neither a project's settings, nor a move, nor a ticket to ship can be put on the ideas repository.
        assert refusal(lambda: work.project_settings(conn, chosen["project_id"], {"floor": "x"})) == "no_such_project"
        assert refusal(lambda: work.rename_project(conn, chosen["project_id"], "Mine")) == "no_such_project"
        assert refusal(lambda: work.repo_settings(conn, chosen["repo_id"], {"issues": False})) == "not_in_a_project"
        assert refusal(lambda: work.move_repo(conn, chosen["repo_id"], shop)) == "not_in_a_project"
        assert refusal(lambda: work.move_repo(conn, shop_repo, chosen["project_id"])) == "no_such_project"
        ship = (chosen["project_id"], "Ship it", "Something.", "", "Sam", False)
        assert refusal(lambda: work.add_ticket(conn, *ship)) == "no_such_project"
        # A project may be called Ideas, and a second repository of the same short name gets its whole name.
        work.add_project(conn, "Ideas")
        work.add_project(conn, "site")
        assert work.project_for_repo(conn, hub, "acme/site", "main")[0] != shop
        assert [a["name"] for a in work.projects(conn)] == ["acme/site", "Ideas", "shop", "site"]


def test_an_idea_goes_to_the_ideas_repository_chosen_when_it_is_recorded(store):
    hub = github(store)
    idea = (None, "An idea", "Something.", "", "Sam", False)
    with store.write() as conn:
        assert refusal(lambda: work.add_ticket(conn, *idea, kind="idea")) == "no_ideas_repository"

        # One chosen by mistake, with no idea in it, is forgotten: it can still become a project.
        work.choose_ideas_repo(conn, hub, "acme/shop", "trunk")
        work.choose_ideas_repo(conn, hub, "acme/ideas", "main")
        assert [r["host_ref"] for r in conn.execute("SELECT host_ref FROM repos")] == ["acme/ideas"]
        first = work.add_ticket(conn, *idea, kind="idea")

        # One that ideas were explored in is kept when another is chosen, and its ideas stay in it.
        work.choose_ideas_repo(conn, hub, "acme/site", "main")
        second = work.add_ticket(conn, *idea, kind="idea")
        assert work.ideas_repo(conn)["host_ref"] == "acme/site"
        assert [r["host_ref"] for r in work.former_ideas_repos(conn)] == ["acme/ideas"]

        # Choosing the first again brings it back; nothing is made twice.
        work.choose_ideas_repo(conn, hub, "acme/ideas", None)
        assert work.ideas_repo(conn)["host_ref"] == "acme/ideas"
        assert [r["host_ref"] for r in work.former_ideas_repos(conn)] == ["acme/site"]
        assert work.projects(conn) == []

    where = {
        r["id"]: r["host_ref"]
        for r in rows(store, "SELECT t.id, r.host_ref FROM tickets t JOIN repos r ON r.project_id = t.project_id")
    }
    assert where == {first: "acme/ideas", second: "acme/site"}


def test_without_an_ideas_repository_an_idea_is_refused_and_told_where_to_choose_one(owner_client):
    assert owner_client.get("/api/ideas-repository").json() == {"repository": None, "choices": []}

    refused = owner_client.post("/api/tickets", json={"kind": "idea", "title": "An idea", "wanted": "Something."})

    assert refused.status_code == 409 and refused.json()["error"]["code"] == "no_ideas_repository"
    assert "under Settings → Modules → Ideas and prototypes" in refused.json()["error"]["message"]
    assert owner_client.post("/api/tickets", json={"title": "Ship", "wanted": "x"}).json()["error"]["code"] == (
        "bad_request"
    )


def test_development_mode_has_a_stand_in_ideas_repository_from_the_start(desk):
    local = desk.http.get("/api/connections").json()["connections"][0]

    stand_in = {"connection_id": local["id"], "name": "ideas", "label": "This server"}
    assert desk.http.get("/api/ideas-repository").json() == {
        "repository": stand_in | {"issues": False, "can_take_issues": False},  # it has no issues to read
        "choices": [],
    }
    on = desk.http.post("/api/ideas-repository/settings", json={"issues": True})
    assert on.status_code == 409 and on.json()["error"]["code"] == "no_issues_there"
    assert desk.engine.local_host.path("ideas").is_dir()
    assert desk.http.get("/api/projects").json() == {"projects": []}  # it is not a project
    ready = {item["key"]: item["ok"] for item in desk.http.get("/api/readiness").json()["items"]}
    assert ready["project"] is False  # and it does not count as one


def test_choosing_the_ideas_repository_and_building_an_idea_in_a_repository_that_is_in_no_project_yet(desk, reaches):
    hub = github(desk.store)
    local = desk.http.get("/api/connections").json()["connections"][0]["id"]
    project = desk.project("Shop")
    desk.http.post("/api/settings", json={"paused": True})  # nothing here needs a session to run
    pick = {"agent": "fake", "model": "fake", "level": None}
    idea = desk.http.post("/api/tickets", json={"kind": "idea", "title": "An idea", "wanted": "x", "pick": pick})
    idea = idea.json()["ticket"]
    with desk.store.write() as conn:  # as if it had been explored for one round
        conn.execute(
            "INSERT INTO rounds (ticket_id, n, kind, data, created_at) VALUES (?, 1, 'finding', ?, ?)",
            (idea["id"], '{"kind": "finding", "summary": "Fine.", "brief": "Settled."}', now()),
        )

    def choose(connection_id: int, repo: str):
        return desk.http.post("/api/ideas-repository", json={"connection_id": connection_id, "repo": repo})

    # What can be chosen: what the code host reaches that is not a project.
    hub_choices = [{"connection_id": hub, "name": r["name"], "connection_label": "GitHub (acme)"} for r in REPOS]
    assert desk.http.get("/api/ideas-repository").json()["choices"] == hub_choices
    assert choose(hub, "acme/nope").json()["error"]["code"] == "no_such_repo"
    assert choose(local, project["repos"][0]["host_ref"]).json()["error"]["code"] == "is_a_project"
    chosen = choose(hub, "acme/ideas")
    assert chosen.status_code == 200
    on_hub = {"connection_id": hub, "name": "acme/ideas", "label": "GitHub (acme)", "can_take_issues": True}
    assert chosen.json()["repository"] == on_hub | {"issues": True}  # ideas come from its issues too, by default
    off = desk.http.post("/api/ideas-repository/settings", json={"issues": False})
    assert off.status_code == 200 and off.json()["repository"] == on_hub | {"issues": False}
    # The stand-in it replaced can be chosen again, and the idea recorded there is still there.
    stand_in = {"connection_id": local, "name": "ideas", "connection_label": "This server"}
    assert chosen.json()["choices"] == [stand_in, *hub_choices[1:]]

    # Build it: every repository of a project, then every reachable one that is in no project and is not the
    # ideas repository.
    targets = desk.http.get("/api/build-targets").json()["targets"]
    assert [(t["project_id"], t["repo_id"], t["name"], t["repo"], t["is_project"]) for t in targets] == [
        (project["id"], project["repos"][0]["id"], "Shop", project["repos"][0]["host_ref"], True),
        (None, None, "acme/shop", "acme/shop", False),
        (None, None, "acme/site", "acme/site", False),
    ]
    in_ideas = desk.http.post(f"/api/tickets/{idea['id']}/build", json={"connection_id": hub, "repo": "acme/ideas"})
    assert in_ideas.json()["error"]["code"] == "is_ideas_repository"
    built = desk.http.post(f"/api/tickets/{idea['id']}/build", json={"connection_id": hub, "repo": "acme/site"})
    assert built.status_code == 200, built.text
    plan = built.json()["ticket"]

    # The repository became a project at that moment, named after it, and the plan ticket is in it.
    projects = {a["name"]: a for a in desk.http.get("/api/projects").json()["projects"]}
    assert set(projects) == {"Shop", "site"} and projects["site"]["repos"][0]["host_ref"] == "acme/site"
    # Its issues are taken, as for any repository added now where the code host has issues.
    assert projects["site"]["repos"][0]["issues"] is True and projects["Shop"]["repos"][0]["issues"] is False
    assert (plan["kind"], plan["project"], plan["project_id"]) == ("plan", "site", projects["site"]["id"])
    assert plan["pick"] == pick
    assert (plan["repo"], plan["repo_id"]) == ("acme/site", projects["site"]["repos"][0]["id"])
    assert desk.view(idea["id"])["state"] == "done" and desk.view(idea["id"])["project"] is None


def test_a_new_repository_has_its_issues_taken_unless_told_not_to_where_its_code_host_has_issues(desk, reaches):
    hub = github(desk.store)

    def add(repo: str, **more) -> dict:
        made = desk.http.post("/api/projects", json={"connection_id": hub, "repos": [repo]} | more)
        assert made.status_code == 200, made.text
        [project] = made.json()["projects"]
        return project["repos"][0]

    assert add("acme/shop")["issues"] is True  # not said: on
    assert add("acme/site", issues=False)["issues"] is False  # said no: honoured
    [local] = desk.project("Local")["repos"]
    assert (local["issues"], local["can_take_issues"]) == (False, False)  # a stand-in repository has no issues

    # It is a repository's own setting, changed for that repository.
    shop = desk.http.get("/api/projects").json()["projects"][-1]["repos"][0]
    off = desk.http.post(f"/api/repos/{shop['id']}/settings", json={"issues": False})
    assert off.status_code == 200 and off.json()["project"]["repos"][0]["issues"] is False
    none = desk.http.post(f"/api/repos/{local['id']}/settings", json={"issues": True})
    assert none.status_code == 409 and none.json()["error"]["code"] == "no_issues_there"


def test_old_previews_need_no_description_or_screenshot(desk):
    ticket = desk.ticket(desk.project()["id"], start=False)
    with desk.store.write() as conn:
        conn.execute(
            "INSERT INTO previews (ticket_id, rev, path, folder, created_at) VALUES (?, 1, 'legacy', 'T-1/r1', ?)",
            (ticket["id"], now()),
        )
    assert rows(desk.store, "SELECT description, has_thumbnail FROM previews") == [
        {"description": "", "has_thumbnail": 0}
    ]


def prototype(**files: bytes) -> str:
    packed = io.BytesIO()
    with tarfile.open(fileobj=packed, mode="w:gz") as tar:
        for name, contents in {"index.html": b"First", **files}.items():
            member = tarfile.TarInfo(name)
            member.size = len(contents)
            tar.addfile(member, io.BytesIO(contents))
    return base64.b64encode(packed.getvalue()).decode()


def test_publishing_saves_portable_metadata_outside_the_site_and_keeps_the_original_folder(desk):
    hub = github(desk.store)
    with desk.store.write() as conn:
        project, repo = work.project_for_repo(conn, hub, "acme/shop", "main")
        ticket = work.add_ticket(
            conn,
            project,
            "Show hours!",
            "Private details",
            "",
            "Sam",
            False,
            source="github",
            key="#94",
            issue=94,
            url="https://example.com/issue?token=secret",
        )
        session_id = conn.execute(
            "INSERT INTO sessions (ticket_id, repo_id, account_id, agent, state, branch, started_at) "
            "VALUES (?, ?, (SELECT id FROM accounts LIMIT 1), 'fake', 'working', 'example', ?)",
            (ticket, repo, now()),
        ).lastrowid
        session = conn.execute("SELECT * FROM sessions WHERE id = ?", (session_id,)).fetchone()

    png = base64.b64decode(
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
    )
    contents = prototype(**{"description.txt": b"  Winter hours\n", "thumbnail.png": png})
    result = asyncio.run(previews.publish(desk.engine, session, "First try", contents))
    [first] = rows(desk.store, "SELECT * FROM previews")
    assert result == (first["id"], 1)
    assert rows(desk.store, "SELECT pending_preview_id FROM sessions") == [{"pending_preview_id": first["id"]}]
    assert (first["description"], first["has_thumbnail"]) == ("Winter hours", 1)
    folder = Path(first["folder"])
    assert folder.parts[0] == "acme-shop" and folder.parts[1].startswith("94-show-hours-")
    assert folder.parts[2:] == ("r1", "site")
    root = runtime(desk.engine).prototypes_dir
    manifest = folder.parent / "manifest.json"
    saved = subprocess.check_output(["git", "-C", str(root), "show", f"HEAD:{manifest}"], text=True)
    assert json.loads(saved) == {
        "version": 1,
        "repository": "acme/shop",
        "host": "github",
        "ticket": {"key": "#94", "source": "github", "issue": 94, "title": "Show hours!", "kind": "ship"},
        "revision": 1,
        "title": "First try",
        "description": "Winter hours",
        "created_at": first["created_at"],
        "entrypoint": "site/index.html",
        "thumbnail": "site/thumbnail.png",
    }
    assert first["path"] not in saved and first["path"] not in str(folder)
    with desk.store.write() as conn:
        assert previews.file(conn, root, first["path"], "../manifest.json") is None
        conn.execute("UPDATE tickets SET title = 'Renamed' WHERE id = ?", (ticket,))

    second = prototype(**{"index.html": b"Second"})
    asyncio.run(previews.publish(desk.engine, session, "", second))
    [latest] = rows(desk.store, "SELECT * FROM previews WHERE rev = 2")
    assert Path(latest["folder"]) == folder.parents[1] / "r2/site"
    assert (latest["description"], latest["has_thumbnail"]) == ("", 0)
    assert (root / manifest).read_text() == saved
    assert desk.http.get(f"/previews/{first['path']}/").text == "First"


def test_new_revisions_leave_the_old_layout_and_address_intact_and_reject_symlinked_storage(desk, tmp_path):
    project = desk.project()
    ticket = desk.ticket(project["id"], title="../../.git", start=False)
    session = {"ticket_id": ticket["id"]}
    root = asyncio.run(previews.ensure(runtime(desk.engine).prototypes_dir))
    old = root / "T-1/r1"
    old.mkdir(parents=True)
    (old / "index.html").write_text("Original")
    with desk.store.write() as conn:
        conn.execute(
            "INSERT INTO previews (ticket_id, rev, path, folder, created_at) VALUES (?, 1, 'legacy', 'T-1/r1', ?)",
            (ticket["id"], now()),
        )
    asyncio.run(previews.publish(desk.engine, session, "", prototype()))
    [second] = rows(desk.store, "SELECT folder FROM previews WHERE rev = 2")
    folder = Path(second["folder"])
    assert folder.parts[1].startswith(f"{ticket['key'].lower()}-git-") and folder.parts[2:] == ("r2", "site")
    assert desk.http.get("/previews/legacy/").text == "Original"
    outside = tmp_path / "outside"
    outside.mkdir()
    (root / folder.parents[1] / "r3").symlink_to(outside)
    with pytest.raises(Refused):
        asyncio.run(previews.publish(desk.engine, session, "", prototype()))
    assert not list(outside.iterdir())
    (old / "index.html").unlink()
    (outside / "private").write_text("Do not serve")
    (old / "index.html").symlink_to(outside / "private")
    assert desk.http.get("/previews/legacy/").status_code == 404


def test_a_prototype_cannot_include_links_even_to_another_file_in_the_archive(tmp_path):
    packed = io.BytesIO()
    with tarfile.open(fileobj=packed, mode="w") as tar:
        tar.addfile(tarfile.TarInfo("index.html"))
        link = tarfile.TarInfo("description.txt")
        link.type = tarfile.SYMTYPE
        link.linkname = "index.html"
        tar.addfile(link)
    with pytest.raises(Refused):
        previews._unpack(base64.b64encode(packed.getvalue()).decode(), tmp_path / "site")


def test_credentialed_repository_urls_never_become_directory_names_or_portable_metadata(desk):
    hub = github(desk.store)
    with desk.store.write() as conn:
        project, repo = work.project_for_repo(conn, hub, "acme/shop", "main")
        ticket = work.add_ticket(conn, project, "Try this", "Details", "", "Sam", False)
        conn.execute("UPDATE repos SET host_ref = 'https://name:password@host/shop?secret' WHERE id = ?", (repo,))
    asyncio.run(previews.publish(desk.engine, {"ticket_id": ticket}, "Try this", prototype()))
    [saved] = rows(desk.store, "SELECT folder FROM previews")
    assert "password" not in saved["folder"]
    manifest = runtime(desk.engine).prototypes_dir / Path(saved["folder"]).parent / "manifest.json"
    assert "password" not in manifest.read_text() and "secret" not in manifest.read_text()


def test_publications_for_the_same_issue_in_two_factories_survive_a_push(desk, tmp_path):
    from conftest import _engine

    from factory.connectors.base import GitAccess

    other = tmp_path / "second"
    other.mkdir()
    remote = desk.engine.local_host.path("ideas")
    for engine, content in [(desk.engine, b"First"), (_engine(other, "http://127.0.0.1:8080"), b"Second")]:
        with engine.store.write() as conn:
            ticket = work.add_ticket(
                conn, None, "Identical", "Details", "", "Sam", False, kind="idea", source="github", key="#1", issue=1
            )
        asyncio.run(previews.publish(engine, {"ticket_id": ticket}, "", prototype(**{"index.html": content})))
        asyncio.run(previews.push(runtime(engine).prototypes_dir, GitAccess(url=str(remote))))
    listing = subprocess.check_output(
        ["git", "-C", str(remote), "ls-tree", "-r", "--name-only", "prototypes"], text=True
    )
    sites = [p for p in listing.splitlines() if p.endswith("site/index.html")]
    assert len(sites) == 2
    assert {subprocess.check_output(["git", "-C", str(remote), "show", f"prototypes:{p}"]) for p in sites} == {
        b"First",
        b"Second",
    }


def test_storage_never_initializes_git_through_a_link(tmp_path):
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    repo = tmp_path / "prototypes"
    repo.symlink_to(elsewhere)
    with pytest.raises(Refused):
        asyncio.run(previews.ensure(repo))
    assert not list(elsewhere.iterdir())
