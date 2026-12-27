"""An idea that belongs to a project: explored against the project's real code, then planned, made
into one ticket, or closed. An idea with no project is `test_discovery`'s."""

import asyncio
import json
import subprocess
from pathlib import Path

from factory import gate, guide, sessions
from factory.agents.base import Message

DECISION = {
    "kind": "decision",
    "summary": "Two places for the hours.",
    "question": "Where do the hours go?",
    "options": [
        {"id": "footer", "label": "In the footer", "tradeoff": "Always visible, but small."},
        {"id": "page", "label": "On their own page", "tradeoff": "Room for detail, one more click."},
    ],
    "recommend": "footer",
    "why": "Most visitors only want today's hours.",
    "brief": "Open: where the hours go.",
}
FINDING = {
    "kind": "finding", "summary": "The footer works.", "brief": "Settled: hours go in the footer.", "ready": True
}


def publish(round_: dict) -> str:
    return f"cat > .git/round.json <<'JSON'\n{json.dumps(round_)}\nJSON\nfactory round publish --file .git/round.json"


def git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, check=True).stdout.strip()


def land_on_main(host_repo: Path, tmp: Path, name: str) -> str:
    """A commit someone else lands on the repository's main branch: a new file. Returns the commit."""
    copy = tmp / f"landing-{name}"
    git(tmp, "clone", "--quiet", str(host_repo), str(copy))
    (copy / name).write_text("landed\n")
    who = ["-c", "user.name=Someone", "-c", "user.email=someone@example.invalid"]
    git(copy, "add", name)
    git(copy, *who, "commit", "--quiet", "-m", f"Add {name}")
    git(copy, "push", "--quiet", "origin", "HEAD:main")
    return git(copy, "rev-parse", "HEAD")


def project_idea(factory, project: dict, start: bool = True, **more) -> dict:
    body = {"kind": "idea", "title": "Opening hours", "wanted": "Show when we open.", "start": start}
    made = factory.http.post("/api/tickets", json=body | {"project_id": project["id"]} | more)
    assert made.status_code == 200, made.text
    return made.json()["ticket"]


def explored(live, project: dict) -> dict:
    """An idea of the project, explored: a decision answered, then a ready finding."""

    async def explore(turn, sh):
        await sh(publish(FINDING if turn.agent_session_id else DECISION))
        yield Message("Published.")

    live.fake.script = explore
    idea = project_idea(live, project)
    decision = live.wait(idea["id"], "needs_owner")["rounds"][0]
    answer = {"option": "footer", "words": "Keep it small."}
    assert live.http.post(f"/api/rounds/{decision['id']}/answer", json=answer).status_code == 200
    return live.wait(idea["id"], "needs_owner")


def test_an_idea_of_a_project_reads_the_newest_code_pushes_nothing_and_keeps_what_is_settled(live, tmp_path):
    project = live.project()
    seen: list[dict] = []

    async def explore(turn, sh):
        """Each round: what `factory ticket show` says, what the working copy holds, and a push tried."""
        seen.append({
            "shown": (await sh("factory ticket show")).out,
            "files": (await sh("git ls-files")).out.split(),
            "head": (await sh("git rev-parse HEAD")).out.strip(),
            "scratch": (await sh("test -e scratch.txt && echo yes || echo no")).out.strip(),
        })
        await sh("echo tried > scratch.txt && git add scratch.txt && git -c user.name=a -c user.email=a@b.c "
                 "commit -q -m try")
        seen[-1]["push"] = (await sh("git push origin HEAD 2>&1 || true")).out
        await sh(publish(FINDING if len(seen) > 1 else DECISION))
        yield Message("Published.")

    live.fake.script = explore
    idea = project_idea(live, project)
    repo = project["repos"][0]
    # The project stays with the idea, apart from the project's own tickets.
    place = {"project_id": project["id"], "project": "Demo", "repo_id": repo["id"], "repo": repo["host_ref"]}
    assert idea["in_project"] == place and (idea["project"], idea["project_id"]) == (None, None)

    asked = live.wait(idea["id"], "needs_owner")
    first = seen[0]
    # It is explored in a copy of the project's repository, told so in words of its own.
    assert first["files"] == ["README.md"]
    assert f"An idea of the project Demo, explored in its repository {repo['host_ref']}" in first["shown"]
    assert live.fake.turns[0].message.startswith(sessions.EXPLORE_PROJECT.split("{ticket}")[0])
    assert "the ideas repository" not in live.fake.turns[0].message.split("## The `factory` command")[0]
    assert "Rounds: none yet." in first["shown"]
    # Its push is refused, and says why. Nothing of it reaches the gate or the code host.
    assert "explores an idea: it reads the code and pushes nothing" in first["push"]
    assert git(live.host_repo(project), "for-each-ref", "--format=%(refname)") == "refs/heads/main"
    branch = live.view(idea["id"])["sessions"][0]["branch"]
    assert asyncio.run(gate.head(gate.path(live.engine.gate_dir, repo["id"]), branch)) is None

    # A commit lands on main while the owner thinks. The agent is switched before the next round.
    landed = land_on_main(live.host_repo(project), tmp_path, "HOURS.md")
    with live.store.write() as conn:  # what switching to another agent does: its conversation is not resumed
        conn.execute("UPDATE sessions SET agent_session_id = NULL WHERE ticket_id = ?", (idea["id"],))
    decision = asked["rounds"][0]
    answer = {"option": "footer", "words": "Keep it small."}
    assert live.http.post(f"/api/rounds/{decision['id']}/answer", json=answer).status_code == 200
    found = live.wait(idea["id"], "needs_owner")
    assert [r["kind"] for r in found["rounds"]] == ["decision", "finding"]
    second = seen[1]
    # The next round sees the new commit, and what the agent tried before is gone.
    assert second["head"] == landed and "HOURS.md" in second["files"] and second["scratch"] == "no"
    assert sessions.FROM_MAIN.split("{main}")[0] in live.fake.turns[1].message
    # Whoever takes over reads the newest brief and each decision with the owner's answer.
    assert "The newest brief:\nOpen: where the hours go." in second["shown"]
    assert "- Round 1: Where do the hours go? → In the footer. They said: Keep it small." in second["shown"]
    assert live.fake.turns[1].message.startswith(sessions.EXPLORE_PROJECT.split("{ticket}")[0])


def test_the_stand_in_agent_names_the_files_it_read_in_its_first_round(live):
    project = live.project()
    idea = project_idea(live, project)  # the stand-in's own script, as in development mode
    [round_] = live.wait(idea["id"], "needs_owner")["rounds"]
    assert round_["kind"] == "finding" and "## How it works today" in round_["body"]
    assert "- `README.md`" in round_["body"] and "read 1 files at commit" in round_["summary"]


def test_an_idea_of_a_project_is_planned_where_it_was_explored(live):
    project = live.project()
    idea = explored(live, project)
    live.fake.script = lambda turn, sh: _quiet()
    built = live.http.post(f"/api/tickets/{idea['id']}/build", json={"note": "Before the summer."})
    assert built.status_code == 200, built.text
    plan = built.json()["ticket"]
    assert plan["kind"] == "plan" and plan["parent"]["id"] == idea["id"] and plan["state"] in ("ready", "working")
    assert (plan["project_id"], plan["repo_id"]) == (project["id"], project["repos"][0]["id"])
    assert "Where do the hours go? → In the footer (Keep it small.)" in plan["wanted"]
    assert live.view(idea["id"])["state"] == "done"


async def _quiet():
    yield Message("Nothing to do.")


def test_make_one_ticket_files_one_draft_linked_to_the_idea_and_starts_nothing(live):
    project = live.project()
    idea = explored(live, project)
    made = live.http.post(f"/api/tickets/{idea['id']}/one-ticket", json={"note": "Small, please."})
    assert made.status_code == 200, made.text
    ticket = made.json()["ticket"]
    assert (ticket["kind"], ticket["state"], ticket["parent"]["id"]) == ("ship", "draft", idea["id"])
    assert (ticket["project_id"], ticket["repo_id"]) == (project["id"], project["repos"][0]["id"])
    assert ticket["title"] == "Opening hours"
    for words in ("Settled: hours go in the footer.", "Where do the hours go? → In the footer (Keep it small.)",
                  "Show when we open.", "Small, please."):
        assert words in ticket["wanted"], words
    assert ticket["sessions"] == []
    after = live.view(idea["id"])
    assert after["state"] == "done" and [c["id"] for c in after["children"]] == [ticket["id"]]
    again = live.http.post(f"/api/tickets/{idea['id']}/one-ticket", json={})
    assert again.status_code == 409 and again.json()["error"]["code"] == "already_built"
    plan = live.http.post(f"/api/tickets/{idea['id']}/build", json={})
    assert plan.json()["error"]["code"] == "already_built"
    assert live.view(ticket["id"])["state"] == "draft"  # still: nothing starts it


def test_close_ends_an_idea_and_its_rounds_and_brief_stay_readable(live):
    idea = explored(live, live.project())
    assert live.http.post(f"/api/tickets/{idea['id']}/close").status_code == 200
    closed = live.view(idea["id"])
    assert closed["state"] == "closed" and len(closed["rounds"]) == 2
    assert closed["brief"] == "Settled: hours go in the footer."
    assert live.http.post(f"/api/tickets/{idea['id']}/one-ticket", json={}).json()["error"]["code"] == "already_closed"


def test_plan_now_starts_a_plan_without_a_round_from_a_new_idea_and_from_a_saved_one(desk):
    project = desk.project()
    for start in (True, False):  # Plan now beside Explore on a new idea, and on a saved one
        idea = project_idea(desk, project, start=start)
        planned = desk.http.post(f"/api/tickets/{idea['id']}/plan-now", json={"note": "Keep it simple."})
        assert planned.status_code == 200, planned.text
        plan = planned.json()["ticket"]
        assert (plan["kind"], plan["state"], plan["parent"]["id"]) == ("plan", "ready", idea["id"])
        assert (plan["project_id"], plan["repo_id"]) == (project["id"], project["repos"][0]["id"])
        assert "It was not explored" in plan["wanted"] and "interview the owner" in plan["wanted"]
        assert "Show when we open." in plan["wanted"] and "Keep it simple." in plan["wanted"]
        after = desk.view(idea["id"])
        assert after["state"] == "done" and after["rounds"] == [] and after["sessions"] == []

    # Only for an idea of a project, and only before it is explored.
    plain = desk.http.post("/api/tickets", json={"kind": "idea", "title": "Loose", "wanted": "x"}).json()["ticket"]
    refused = desk.http.post(f"/api/tickets/{plain['id']}/plan-now", json={})
    assert refused.status_code == 409 and refused.json()["error"]["code"] == "no_project"
    idea = project_idea(desk, project, start=False)
    with desk.store.write() as conn:
        conn.execute(
            "INSERT INTO rounds (ticket_id, n, kind, data, created_at) VALUES (?, 1, 'finding', ?, 'then')",
            (idea["id"], json.dumps(FINDING | {"body": "", "question": "", "options": [], "recommend": "", "why": ""})),
        )
    explored_already = desk.http.post(f"/api/tickets/{idea['id']}/plan-now", json={})
    assert explored_already.json()["error"]["code"] == "explored"


def test_a_project_with_two_repositories_is_asked_which_and_one_with_one_is_not(desk):
    one = desk.project("One")
    assert project_idea(desk, one, start=False)["in_project"]["repo_id"] == one["repos"][0]["id"]
    two, other = desk.project("Two"), desk.project("Other")
    moved = desk.http.post(f"/api/repos/{other['repos'][0]['id']}/move", json={"project_id": two["id"]})
    assert moved.status_code == 200, moved.text
    body = {"kind": "idea", "title": "Hours", "wanted": "x", "project_id": two["id"]}
    which = desk.http.post("/api/tickets", json=body)
    assert which.status_code == 400 and which.json()["error"]["code"] == "which_repository"
    chosen = desk.http.post("/api/tickets", json=body | {"repo_id": other["repos"][0]["id"]}).json()["ticket"]
    assert chosen["in_project"]["repo"] == other["repos"][0]["host_ref"]


def test_an_idea_of_a_project_needs_no_ideas_repository(desk):
    project = desk.project()
    with desk.store.write() as conn:  # development mode chose one by itself: forget it
        conn.execute("DELETE FROM repos WHERE project_id IN (SELECT id FROM projects WHERE ideas != 0)")
        conn.execute("DELETE FROM projects WHERE ideas != 0")
    assert desk.http.get("/api/ideas-repository").json()["repository"] is None
    assert project_idea(desk, project, start=False)["in_project"]["project_id"] == project["id"]
    loose = desk.http.post("/api/tickets", json={"kind": "idea", "title": "Loose", "wanted": "x"})
    assert loose.status_code == 409 and loose.json()["error"]["code"] == "no_ideas_repository"


def test_an_idea_of_a_project_is_not_among_the_projects_tickets(desk):
    project = desk.project()
    desk.ticket(project["id"], start=False)
    idea = project_idea(desk, project, start=False)
    listed = desk.http.get("/api/tickets").json()["tickets"]
    of_project = [t for t in listed if t["project_id"] == project["id"]]
    assert [t["kind"] for t in of_project] == ["ship"]
    [as_idea] = desk.http.get("/api/tickets", params={"kind": "idea"}).json()["tickets"]
    assert as_idea["id"] == idea["id"] and as_idea["in_project"]["project"] == "Demo"
    assert all(t["in_project"] is None for t in of_project)


def test_a_session_of_an_idea_of_a_project_is_told_where_it_is_and_that_it_pushes_nothing(desk):
    project = desk.project()
    idea = project_idea(desk, project, start=False)
    with desk.store.write() as conn:
        conn.execute(
            "INSERT INTO sessions (ticket_id, repo_id, account_id, agent, state, branch, started_at) "
            "VALUES (?, ?, 1, 'fake', 'working', 'factory/x', 'then')",
            (idea["id"], project["repos"][0]["id"]),
        )
        session = conn.execute("SELECT * FROM sessions WHERE ticket_id = ?", (idea["id"],)).fetchone()
        told = guide.facts(conn, session)
    repo = project["repos"][0]["host_ref"]
    assert f"an idea to explore, of the project Demo, explored in a copy of its repository {repo}" in told
    assert "**Pushing:** none" in told and guide.NO_MACHINES not in told


def test_an_idea_with_no_project_cannot_push_either(live):
    pushed: list[str] = []

    async def explore(turn, sh):
        await sh("echo tried > scratch.txt && git add scratch.txt && git -c user.name=a -c user.email=a@b.c "
                 "commit -q -m try")
        pushed.append((await sh("git push origin HEAD 2>&1 || true")).out)
        await sh(publish(FINDING))
        yield Message("Published.")

    live.fake.script = explore
    made = live.http.post("/api/tickets", json={"kind": "idea", "title": "Loose", "wanted": "x", "start": True})
    idea = live.wait(made.json()["ticket"]["id"], "needs_owner")
    assert idea["in_project"] is None and len(idea["rounds"]) == 1
    assert "factory: refused. This session explores an idea" in pushed[0]
    assert "refs/heads/factory/" not in git(live.engine.local_host.path("ideas"), "for-each-ref", "--format=%(refname)")
