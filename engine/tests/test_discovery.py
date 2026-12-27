"""An idea explored in rounds, then built: a plan, its draft tickets, and their order.

One pass through the whole path with the fake agent, which runs the real `factory` command.
"""

import functools
import json
import subprocess
import time

from factory.agents.base import Message
from factory.agents.fake import demo
from factory.modules.ideas import runtime

DECISION = {
    "kind": "decision",
    "summary": "Two ways to show opening hours.",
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
    "kind": "finding",
    "summary": "The footer works.",
    "brief": "Settled: hours go in the footer.",
    "ready": True,
}


def publish(round_: dict) -> str:
    return f"cat > round.json <<'JSON'\n{json.dumps(round_)}\nJSON\nfactory round publish --file round.json"


async def explore(turn, sh):
    """First turn: a decision. After the owner's answer: a prototype and a finding."""
    if turn.agent_session_id is None:
        await sh(publish(DECISION))
    else:
        await sh("mkdir -p proto && echo '<h1>Hours</h1>' > proto/index.html")
        await sh("factory preview publish proto --title 'Hours in the footer'")
        await sh(publish(FINDING))
    yield Message("Published a round.")


async def plan(turn, sh):
    """File two drafts, the second building on the first, then open the spec's change."""
    await sh("echo 'Add the hours to the footer.' > wanted.txt")
    first = await sh("factory ticket draft --title 'Show hours in the footer' --wanted-file wanted.txt")
    key = first.out.strip().split()[-1].rstrip(".")
    await sh(f"factory ticket draft --title 'Style the hours' --wanted-file wanted.txt --depends-on {key}")
    await sh("mkdir -p docs && echo '# Hours' > docs/hours.md && git add -A && git commit -q -m spec")
    await sh("git push -q origin HEAD")
    await sh("factory change open --title 'Spec: hours' --body 'The plan.'")
    await sh("factory report --done 'The spec is open.'")
    yield Message("Planned.")


def new_idea(live, title: str = "An idea", wanted: str = "x") -> dict:
    """A new idea, started. It names no project."""
    made = live.http.post("/api/tickets", json={"kind": "idea", "title": title, "wanted": wanted, "start": True})
    assert made.status_code == 200, made.text
    return made.json()["ticket"]


def test_an_idea_is_explored_then_built_as_a_plan_whose_tickets_run_in_order(live):
    project = live.project()
    live.fake.script = explore
    idea = live.http.post(
        "/api/tickets",
        # Sent with no project, an idea belongs to the ideas repository (`test_project_ideas` has the other kind).
        json={"kind": "idea", "title": "Opening hours", "wanted": "Show when we open.", "start": True},
    ).json()["ticket"]

    # Round 1 is a decision, and the idea waits on the owner. It belongs to no project, wherever it is shown.
    asked = live.wait(idea["id"], "needs_owner")
    decision = asked["rounds"][0]
    assert asked["kind"] == "idea" and decision["kind"] == "decision" and decision["recommend"] == "footer"
    assert asked["brief"] == "Open: where the hours go." and asked["change"] is None
    assert (asked["project"], asked["project_id"], asked["in_project"]) == (None, None, None)
    item = live.http.get("/api/overview").json()["needs_you"][0]
    assert (item["kind"], item["ticket_kind"], item["project"], item["project_id"]) == ("question", "idea", None, None)
    [listed] = live.http.get("/api/tickets", params={"kind": "idea"}).json()["tickets"]
    assert (listed["id"], listed["project"], listed["project_id"]) == (idea["id"], None, None)
    # It was explored in a copy of the ideas repository, not of the project's.
    assert (live.fake.turns[0].workdir / "README.md").read_text() == "# Ideas\n"

    # The owner answers; the same session publishes a prototype and a finding.
    answer = {"option": "footer", "words": "Keep it small."}
    answered = live.http.post(f"/api/rounds/{decision['id']}/answer", json=answer)
    assert answered.status_code == 200
    again = live.http.post(f"/api/rounds/{decision['id']}/answer", json={"option": "page"})
    assert again.json()["error"]["code"] == "stale_round"
    found = live.wait(idea["id"], "needs_owner")
    assert [r["kind"] for r in found["rounds"]] == ["decision", "finding"] and found["rounds"][1]["ready"] is True
    assert found["rounds"][0]["answer"]["label"] == "In the footer" and len(found["sessions"]) == 1
    assert found["brief"] == "Settled: hours go in the footer."
    assert "In the footer" in live.fake.turns[-1].message and "Keep it small." in live.fake.turns[-1].message

    # The prototype is served in a sandbox of its own, to anyone holding its address.
    preview = found["previews"][0]
    page = live.http.get(preview["path"], headers={"Cookie": ""})
    assert page.status_code == 200 and "<h1>Hours</h1>" in page.text and preview["title"] == "Hours in the footer"
    assert page.headers["content-security-policy"].startswith("sandbox allow-scripts")
    assert live.http.get("/previews/not-a-real-token/").status_code == 404
    # It was saved as a folder of its own on the `prototypes` branch, and that reached the ideas repository.
    ideas_repo = live.engine.local_host.path("ideas")
    with live.store.read() as conn:
        folder = conn.execute("SELECT folder FROM previews WHERE ticket_id = ?", (idea["id"],)).fetchone()["folder"]
    assert folder.startswith(f"ideas/{idea['key'].lower()}-opening-hours-") and folder.endswith("/r1/site")

    def in_ideas_repo() -> str:
        show = ["git", "-C", str(ideas_repo), "show", f"prototypes:{folder}/index.html"]
        return subprocess.run(show, capture_output=True, text=True).stdout

    deadline = time.monotonic() + 10
    while "<h1>Hours</h1>" not in in_ideas_repo() and time.monotonic() < deadline:
        time.sleep(0.05)
    assert "<h1>Hours</h1>" in in_ideas_repo()
    assert (runtime(live.engine).prototypes_dir / folder / "index.html").is_file()

    # Build it needs to be told where. The plan ticket is made in that project and carries what the
    # idea settled, and the idea is done.
    live.fake.script = plan
    nowhere = live.http.post(f"/api/tickets/{idea['id']}/build", json={"note": "Before the summer."})
    assert nowhere.status_code == 400 and nowhere.json()["error"]["code"] == "no_target"
    assert live.http.get("/api/build-targets").json()["targets"] == [
        {
            "project_id": project["id"],
            "repo_id": project["repos"][0]["id"],
            "name": "Demo",
            "connection_id": project["repos"][0]["connection_id"],
            "repo": project["repos"][0]["host_ref"],
            "is_project": True,
        }
    ]
    target = {"note": "Before the summer.", "project_id": project["id"]}
    built = live.http.post(f"/api/tickets/{idea['id']}/build", json=target).json()["ticket"]
    assert built["kind"] == "plan" and built["parent"]["id"] == idea["id"] and built["approval"] is True
    assert (built["project"], built["project_id"]) == ("Demo", project["id"])
    assert "Where do the hours go? → In the footer (Keep it small.)" in built["wanted"]
    assert "Before the summer." in built["wanted"]
    assert live.view(idea["id"])["state"] == "done"
    again = live.http.post(f"/api/tickets/{idea['id']}/build", json={"project_id": project["id"]})
    assert again.json()["error"]["code"] == "already_built"

    # The plan's session files two drafts, the second waiting for the first.
    planned = live.wait(built["id"], "done", "needs_owner")
    assert planned["state"] == "done", planned["comments"]
    first, second = planned["children"]
    assert (first["state"], second["state"]) == ("draft", "draft") and second["depends_on"] == [first["key"]]

    # Starting the plan queues both; the second is not started until the first is done.
    live.fake.script = functools.partial(demo, pause=0)
    assert live.http.post(f"/api/tickets/{built['id']}/start-plan").status_code == 200
    live.wait(second["id"], "done")
    one, two = live.view(first["id"]), live.view(second["id"])
    assert one["state"] == "done" and one["sessions"][0]["ended_at"] <= two["sessions"][0]["started_at"]
    assert two["depends_on"][0]["key"] == first["key"] and two["parent"]["id"] == built["id"]


def test_a_round_in_the_wrong_shape_is_refused_with_everything_to_fix(live):
    options = [{"id": "A"}, {"id": "fine", "label": "Fine", "tradeoff": "None."}]
    bad = {"kind": "decision", "summary": "", "question": "Which?", "options": options, "recommend": "z", "why": "x"}

    async def clumsy(turn, sh):
        await sh(publish(bad))
        yield Message("unreachable")

    live.fake.script = clumsy

    stopped = live.wait(new_idea(live)["id"], "needs_owner")

    said = " ".join(e.get("text", "") for e in live.events(stopped["sessions"][0]["id"]))
    faults = ("`summary` must be", "option 1: `id` must be a short lower-case name", "option 1: `label`", "`recommend`")
    for fault in faults:
        assert fault in said, fault
    assert stopped["rounds"] == []


def test_a_shelved_idea_starts_nothing_until_it_is_resumed(live):
    live.fake.script = explore
    later = new_idea(live, "Later")
    live.wait(later["id"], "needs_owner")

    assert live.http.post(f"/api/tickets/{later['id']}/shelve").json()["ticket"]["state"] == "shelved"
    assert live.http.get("/api/overview").json()["needs_you"] == []

    resumed = live.http.post(f"/api/tickets/{later['id']}/resume", json={"words": "Footer, please."})
    assert resumed.status_code == 200
    assert live.wait(later["id"], "needs_owner")["rounds"][-1]["kind"] == "finding"


def test_a_question_and_its_answer_follow_the_selected_revision(live):
    published = []

    async def ask(turn, sh):
        if not turn.agent_session_id:
            await sh("mkdir proto && echo 'Hours' > proto/index.html")
            for title in ("Header", "Footer"):
                published.append((await sh(f"factory preview publish proto --title {title}")).out)
            await sh('factory ask --preview 1 "Keep the header?"')
        else:
            await sh('factory ask "When do you open?"')
        yield Message("Asked.")

    live.fake.script = ask
    ticket = live.ticket(live.project()["id"])
    waiting = live.wait(ticket["id"], "needs_owner")
    first, second = waiting["previews"]
    assert all("/previews/" not in msg and "revision" in msg for msg in published)
    assert waiting["comments"][-1]["preview_id"] == first["id"]
    assert waiting["sessions"][-1]["question_preview_id"] == first["id"]
    path = f"/api/tickets/{ticket['id']}/comments"
    response = live.http.post(path, json={"body": "Yes", "adjustments": {"columns": 2}})
    assert response.status_code == 200, response.text
    again = live.wait(ticket["id"], "needs_owner")
    assert again["comments"][-2]["preview_id"] == first["id"]
    assert "Prototype revision 1" in live.fake.turns[-1].message
    assert again["comments"][-1]["preview_id"] is None
    assert again["sessions"][-1]["question_preview_id"] is None
    assert first["id"] != second["id"]


def test_settings_for_two_revisions_do_not_collide_or_cross_tickets(desk):
    project = desk.project()["id"]
    ticket = desk.ticket(project, start=False)["id"]
    other = desk.ticket(project, start=False)["id"]
    with desk.store.write() as conn:
        for rev in (1, 2):
            conn.execute(
                "INSERT INTO previews (ticket_id, rev, path, created_at) VALUES (?, ?, ?, 'then')",
                (ticket, rev, f"private-{rev}"),
            )
    for preview in desk.view(ticket)["previews"]:
        body = {"preview_id": preview["id"], "adjustments": {"columns": preview["rev"]}}
        refused = desk.http.post(f"/api/tickets/{other}/comments", json=body)
        assert refused.status_code == 400 and refused.json()["error"]["code"] == "bad_preview"
        assert desk.http.post(f"/api/tickets/{ticket}/comments", json=body).status_code == 200
    assert not desk.view(other)["comments"]
    assert desk.http.post(f"/api/tickets/{ticket}/comments", json={"body": "Unrelated"}).status_code == 200
    comments = desk.view(ticket)["comments"]
    assert [(c["preview_id"], c["adjustments"]) for c in comments] == [
        (1, {"columns": 1}), (2, {"columns": 2}), (None, None)
    ]


def test_a_round_uses_the_publication_of_its_turn_and_keeps_the_answer(live):
    async def explore_with_preview(turn, sh):
        if turn.agent_session_id is None:
            await sh("mkdir proto && echo 'Hours' > proto/index.html")
            await sh("factory preview publish proto --title Footer")
            await sh(publish(DECISION))
        else:
            await sh(publish(FINDING))
        yield Message("Published.")

    live.fake.script = explore_with_preview
    idea = new_idea(live)
    waiting = live.wait(idea["id"], "needs_owner")
    [preview] = waiting["previews"]
    [decision] = waiting["rounds"]
    assert decision["preview_id"] == waiting["comments"][-1]["preview_id"] == preview["id"]
    path = f"/api/rounds/{decision['id']}/answer"
    assert live.http.post(path, json={"option": "footer", "preview_id": 999}).status_code == 400
    answered = live.http.post(path, json={"option": "footer", "adjustments": {"size": 2}}).json()["ticket"]
    assert answered["rounds"][0]["answer"]["preview_id"] == preview["id"]
    assert answered["comments"][-1]["preview_id"] == preview["id"]
    assert answered["rounds"][0]["comment_id"] == waiting["comments"][-1]["id"]
    assert answered["rounds"][0]["answer_comment_id"] == answered["comments"][-1]["id"]
    assert live.wait(idea["id"], "needs_owner")["rounds"][-1]["preview_id"] is None
