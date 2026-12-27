"""A project of more than one repository: moving a repository into another project, and a ticket
that works in the one repository it names."""

import subprocess

from factory.store import now


def error(response) -> str:
    return response.json()["error"]["code"]


def add(live, *names: str) -> list[dict]:
    made = live.http.post("/api/projects", json={"repos": list(names)})
    assert made.status_code == 200, made.text
    return made.json()["projects"]


def move(live, repo: dict, project: dict):
    return live.http.post(f"/api/repos/{repo['id']}/move", json={"project_id": project["id"]})


def test_a_ticket_in_a_project_of_two_repositories_works_in_the_one_it_names(live):
    shop, site = add(live, "shop", "site")
    site_repo = site["repos"][0]
    live.http.post("/api/settings", json={"paused": True})
    project = move(live, site_repo, shop).json()["project"]
    assert [repo["host_ref"] for repo in project["repos"]] == ["shop", "site"]

    # With two repositories, a ticket must say which one it works in.
    asked = {"project_id": shop["id"], "title": "Add a line", "wanted": "Add one line.", "start": True}
    which = live.http.post("/api/tickets", json=asked)
    assert which.status_code == 400 and error(which) == "which_repository"
    assert "shop, site" in which.json()["error"]["message"]
    assert error(live.http.post("/api/tickets", json=asked | {"repo_id": 999})) == "no_such_repo"

    ticket = live.http.post("/api/tickets", json=asked | {"repo_id": site_repo["id"]}).json()["ticket"]
    assert (ticket["project"], ticket["repo"], ticket["repo_id"]) == ("shop", "site", site_repo["id"])
    listed = live.http.get("/api/tickets").json()["tickets"][0]
    assert (listed["project_id"], listed["repo"], listed["repo_id"]) == (shop["id"], "site", site_repo["id"])
    live.http.post("/api/settings", json={"paused": False})
    live.wait(ticket["id"], "done")

    # Its session, its working copy, its push and its change are of that repository, and of no other.
    with live.store.read() as conn:
        session = conn.execute("SELECT repo_id, branch FROM sessions WHERE ticket_id = ?", (ticket["id"],)).fetchone()
        change = conn.execute("SELECT repo_id FROM changes WHERE ticket_id = ?", (ticket["id"],)).fetchone()
    assert session["repo_id"] == change["repo_id"] == site_repo["id"]

    def branches(name: str) -> str:
        listed = ["git", "branch", "--list", "factory/*"]
        return subprocess.run(listed, cwd=live.engine.local_host.path(name), capture_output=True, text=True).stdout

    assert session["branch"] in branches("site") and branches("shop").strip() == ""
    told = live.fake.turns[0].message
    assert "in the project shop, in its repository site, on your branch" in told
    assert "- **The project's other repositories:** shop. Your working copy, your branch and your change" in told
    shown = (live.fake.turns[0].workdir / "README.md").read_text()
    assert shown.startswith("# site")  # the working copy is the one repository's


def test_moving_a_repository_takes_what_is_its_own_and_keeps_every_guard(desk):
    desk.http.post("/api/settings", json={"paused": True})
    shop, site, blog = add(desk, "shop", "site", "blog")
    site_repo = site["repos"][0]
    for project, patterns in ((shop, "billing/**"), (site, "billing/**\nsecrets.txt")):
        desk.http.post(f"/api/projects/{project['id']}/settings", json={"floor": patterns})
    for name, projects in (("mac", [site["id"]]), ("box", [shop["id"], site["id"]])):
        machine = {"name": name, "kind": "local", "os": "linux", "projects": projects}
        assert desk.http.post("/api/machines", json=machine).status_code == 200
    theirs = desk.ticket(site["id"], title="In the site", start=False)
    ours = desk.ticket(shop["id"], title="In the shop", start=False)
    with desk.store.write() as conn:  # the site's ticket has a change that merged, and what ran after it
        conn.execute(
            "INSERT INTO changes (ticket_id, repo_id, branch, title, body, head_commit, created_at, merged_at) "
            "VALUES (?, ?, 'factory/b', 'A change', 'x', 'abc', ?, ?)",
            (theirs["id"], site_repo["id"], now(), now()),
        )
        conn.execute(
            "INSERT INTO after_merges (change_id, repo_id, head_commit, state, merged_at, watch_since) "
            "VALUES (1, ?, 'c0ffee', 'passed', ?, ?)",
            (site_repo["id"], now(), now()),
        )
        conn.execute(  # and a session that is working on it right now
            "INSERT INTO sessions (ticket_id, repo_id, account_id, agent, state, branch, started_at) "
            "VALUES (?, ?, 1, 'fake', 'working', 'factory/b', ?)",
            (theirs["id"], site_repo["id"], now()),
        )

    # What a move is refused for, each said in words.
    assert error(move(desk, site_repo, site)) == "same_project"
    assert error(move(desk, site_repo, {"id": 999})) == "no_such_project"
    assert error(move(desk, {"id": 999}, shop)) == "no_such_repo"
    busy = move(desk, site_repo, shop)
    assert busy.status_code == 409 and error(busy) == "session_working"
    assert theirs["key"] in busy.json()["error"]["message"]
    with desk.store.write() as conn:
        conn.execute("UPDATE sessions SET state = 'needs_owner'")  # waiting is not working: it may move

    done = move(desk, site_repo, shop)
    assert done.status_code == 200, done.text
    assert done.json()["moved"] == {
        "project_id": shop["id"],
        "left": {"id": site["id"], "name": "site", "removed": True, "kept_because": ""},  # it had no other repository
        "tickets_moved": 1,
        "floor_added": ["secrets.txt"],  # nothing becomes less guarded; what both had is not said twice
        "machines_lost": ["mac"],  # never opened by a move: the owner opens it to the project, if they want
    }
    joined = done.json()["project"]
    assert joined["floor"] == "billing/**\n# From site:\nsecrets.txt"
    assert [repo["host_ref"] for repo in joined["repos"]] == ["shop", "site"]
    assert [p["name"] for p in desk.http.get("/api/projects").json()["projects"]] == ["blog", "shop"]

    # Its ticket went with it, under the key it had; the other project's ticket is where it was.
    moved = desk.view(theirs["id"])
    assert (moved["key"], moved["project"], moved["project_id"]) == (theirs["key"], "shop", shop["id"])
    assert moved["repo"] == "site"
    assert moved["after_merge"]["state"] == "passed" and desk.view(ours["id"])["repo"] == "shop"
    records = desk.http.get(f"/api/after-merge?project_id={shop['id']}").json()["records"]
    assert [(r["ticket_key"], r["repo"], r["project"]) for r in records] == [(theirs["key"], "site", "shop")]
    machines = {m["name"]: m["projects"] for m in desk.http.get("/api/machines").json()["machines"]}
    assert machines == {"mac": [], "box": [shop["id"]]}

    # A project that still has a repository stays, and says so.
    onward = move(desk, site_repo, blog).json()["moved"]
    stays = {"id": shop["id"], "name": "shop", "removed": False, "kept_because": "It still has a repository."}
    assert onward["left"] == stays
    assert onward["floor_added"] == ["billing/**", "secrets.txt"] and onward["machines_lost"] == ["box"]
    assert desk.view(theirs["id"])["project"] == "blog" and desk.view(ours["id"])["project"] == "shop"


def test_removing_a_project_keeps_its_history_and_repository_and_releases_its_machines(desk):
    shop, site = add(desk, "shop", "site")
    project_id = shop["id"]
    repo = shop["repos"][0]
    path = f"/api/projects/{project_id}"
    desk.http.post(path + "/settings", json={"floor": "billing/**"})
    machine = {"name": "mac", "kind": "local", "os": "macos", "projects": [project_id, site["id"]]}
    assert desk.http.post("/api/machines", json=machine).status_code == 200
    ticket = desk.ticket(project_id)
    refused = desk.http.delete(path)
    assert refused.status_code == 409 and error(refused) == "project_busy"
    assert ticket["key"] in refused.json()["error"]["message"]
    assert desk.http.post(f"/api/tickets/{ticket['id']}/close").status_code == 200
    assert desk.http.delete(path).status_code == 200
    assert desk.http.delete(path).status_code == 404
    assert desk.host_repo(shop).is_dir()
    assert desk.view(ticket["id"])["project"] == "shop"
    assert desk.http.get("/api/projects").json()["projects"] == [site]
    assert desk.http.get("/api/machines").json()["machines"][0]["projects"] == [site["id"]]
    assert desk.http.post(path + "/rename", json={"name": "renamed"}).status_code == 404
    assert move(desk, repo, site).status_code == 404
    assert move(desk, site["repos"][0], shop).status_code == 404
    request = {"project_id": project_id, "title": "x", "wanted": "x"}
    assert desk.http.post("/api/tickets", json=request).status_code == 404
    assert desk.http.post(f"/api/tickets/{ticket['id']}/start").status_code == 409
    assert desk.http.post("/api/machines", json=machine | {"name": "other"}).status_code == 400

    listed = desk.http.get(f"/api/connections/{repo['connection_id']}/repos").json()["repos"]
    restored_repo = next(r for r in listed if r["name"] == "shop")
    assert not restored_repo["added"] and not restored_repo["is_project"]
    assert restored_repo["project_id"] is None and restored_repo["project"] is None
    choices = desk.http.get("/api/ideas-repository").json()["choices"]
    assert not any(r["name"] == "shop" for r in choices)
    [restored] = add(desk, "shop")
    assert restored["floor"] == "billing/**"
    assert restored["repos"][0]["id"] == repo["id"]
    assert desk.view(ticket["id"])["project_id"] == restored["id"]
    assert desk.http.get("/api/machines").json()["machines"][0]["projects"] == [site["id"]]


def test_removal_waits_for_image_builds_and_only_readds_selected_repositories(desk):
    shop, site = add(desk, "shop", "site")
    assert move(desk, site["repos"][0], shop).status_code == 200
    path = f"/api/projects/{shop['id']}"
    with desk.store.write() as conn:
        conn.execute(
            "INSERT INTO image_builds (repo_id, kind, why, path, state, created_at) "
            "VALUES (?, 'main', 'chosen', 'setup.sh', 'building', ?)",
            (site["repos"][0]["id"], now()),
        )
    assert desk.http.delete(path).status_code == 409
    with desk.store.write() as conn:
        conn.execute("UPDATE image_builds SET state = 'built'")
    assert desk.http.delete(path).status_code == 200
    [restored] = add(desk, "site")
    assert [r["host_ref"] for r in restored["repos"]] == ["site"]
    assert desk.http.get("/api/projects").json()["projects"] == [restored]


def test_project_machine_access_changes_only_that_pair(desk):
    shop, site = add(desk, "shop", "site")
    machine = {"name": "mac", "kind": "local", "os": "macos", "projects": [site["id"]]}
    added = desk.http.post("/api/machines", json=machine).json()["machine"]
    path = f"/api/machines/{added['id']}/projects/{shop['id']}"
    for allowed in [True, True, False]:
        changed = desk.http.post(path, json={"allowed": allowed})
        assert changed.status_code == 200, changed.text
        expected = [shop["id"], site["id"]] if allowed else [site["id"]]
        assert changed.json()["machine"]["projects"] == expected
    assert desk.http.post("/api/machines/999/projects/1", json={"allowed": True}).status_code == 404
    assert desk.http.post("/api/machines/1/projects/999", json={"allowed": True}).status_code == 404


def test_removal_waits_for_outstanding_code_host_writes_only_in_this_project(desk):
    from factory import outbox

    shop, site = add(desk, "shop", "site")
    repo = shop["repos"][0]
    with desk.store.write() as conn:
        push = outbox.enqueue(conn, "forward_branch", {"repo_id": repo["id"]}, "waiting")
    path = f"/api/projects/{shop['id']}"
    assert desk.http.delete(path).status_code == 409
    assert desk.http.delete(f"/api/projects/{site['id']}").status_code == 200
    with desk.store.write() as conn:
        conn.execute("UPDATE outbox SET state = 'sent' WHERE id = ?", (push,))
    assert desk.http.delete(path).status_code == 200
