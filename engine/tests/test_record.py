"""The record and the run review: what turns used, what ran after a merge, activity, health, and a
review's drafts.

Each runs through the whole path with the fake agent and the stand-ins: the stand-in code host's
runs, and for merging, the same stand-in that the delivery tests use.
"""

import asyncio
import json
import subprocess
import time

import httpx
import pytest

from factory import after_merge, delivery, work
from factory.agents.base import Ended, Message, Usage
from factory.agents.fake import demo
from factory.engine import Engine
from factory.modules.reviews import reviews
from factory.store import now

PASSED = [{"name": "tests", "status": "completed", "conclusion": "success", "url": ""}]
USED = {"input_tokens": 1200, "output_tokens": 300, "cached_tokens": 900}  # what one turn of the fake agent reports


def merging(live) -> list[str]:
    """Make the stand-in code host one that can merge, with checks that pass. Returns what it merged."""
    merged: list[str] = []
    host = live.engine.local_host
    host.merges = True

    async def checks(repo, commit):
        return PASSED

    async def merge_if_at(repo, change, commit):
        merged.append(commit)
        return "c0ffee"  # the commit the merge made on the main branch

    host.checks, host.merge_if_at = checks, merge_if_at
    return merged


def merge(live, project: dict, title: str = "Add a line") -> dict:
    """A ticket whose change has merged."""
    # The Engine's own loop may look at the checks, and merge, before this does.
    ticket = live.wait(live.ticket(project["id"], title=title)["id"], "checks", "done")
    asyncio.run(delivery.watch(live.engine, force=True))
    return live.wait(ticket["id"], "done")


def needs_you(live, kind: str) -> list[dict]:
    return [item for item in live.http.get("/api/overview").json()["needs_you"] if item["kind"] == kind]


# --- cost, activity and health ----------------------------------------------------------------------


def test_what_each_turn_used_is_recorded_and_the_totals_add_up(live):
    project = live.project()
    one = live.wait(live.ticket(project["id"])["id"], "done")
    asked = live.ticket(project["id"], title="Ask first", wanted="A question, please.")
    live.wait(asked["id"], "needs_owner")
    live.http.post(f"/api/tickets/{asked['id']}/comments", json={"body": "Go ahead."})
    two = live.wait(asked["id"], "done")

    # The ticket's own totals: one turn, then two, each with what the agent program reported.
    assert {name: one["cost"][name] for name in USED} == USED
    assert (one["cost"]["turns"], one["cost"]["sessions"], one["cost"]["cost_usd"]) == (1, 1, 0.01)
    assert (two["cost"]["turns"], two["cost"]["input_tokens"], two["cost"]["cost_usd"]) == (2, 2400, 0.02)

    async def silent_about_money(turn, sh):  # a program that reports tokens and no cost
        await sh("factory ask 'Which line?'")  # it ends its turn as it should, so it is not reminded
        yield Ended("completed", usage=Usage(input_tokens=50, output_tokens=7))

    live.fake.script = silent_about_money
    three = live.wait(live.ticket(project["id"], title="No cost")["id"], "needs_owner")

    by_ticket = live.http.get("/api/cost").json()
    assert by_ticket["by"] == "ticket" and len(by_ticket["rows"]) == 3
    rows = {row["ticket_id"]: row for row in by_ticket["rows"]}
    assert rows[three["id"]]["cost_usd"] is None and rows[three["id"]]["turns_without_cost"] == 1
    assert rows[one["id"]]["label"] == f"{one['key']} Add a line" and rows[one["id"]]["project"] == "Demo"
    total = by_ticket["total"]
    assert (total["turns"], total["sessions"], total["tickets"]) == (4, 3, 3)
    assert (total["input_tokens"], total["output_tokens"], total["cached_tokens"]) == (3650, 907, 2700)
    assert (total["cost_usd"], total["turns_without_cost"], total["turns_without_usage"]) == (0.03, 1, 0)
    for name in ("turns", "input_tokens", "output_tokens", "cached_tokens", "working_seconds"):
        assert sum(row[name] for row in by_ticket["rows"]) == total[name]

    def grouped(by: str) -> list[dict]:
        return live.http.get(f"/api/cost?by={by}").json()["rows"]

    assert [(row["label"], row["turns"]) for row in grouped("project")] == [("Demo", 4)]
    assert [(row["key"], row["label"], row["turns"]) for row in grouped("agent")] == [("fake", "Fake agent", 4)]
    assert [(row["key"], row["turns"]) for row in grouped("kind")] == [("ship", 4)]
    days = grouped("day")
    assert len(days) == 30 and days[-1]["turns"] == 4 and all(day["turns"] == 0 for day in days[:-1])
    assert live.http.get("/api/cost?from=2026-01-01&to=2026-01-02").json()["total"]["turns"] == 0
    assert live.http.get("/api/cost?by=colour").json()["error"]["code"] == "bad_by"
    assert live.http.get("/api/cost?from=tomorrow").json()["error"]["code"] == "bad_day"

    # What happened today, newest first, each with a sentence and a page to open.
    activity = live.http.get("/api/activity").json()
    items = activity["items"]
    assert {"phase", "session", "change", "question", "answer"} <= {item["kind"] for item in items}
    assert [item["at"] for item in items] == sorted((item["at"] for item in items), reverse=True)
    assert all(item["text"] and item["link"] and item["project"] == "Demo" for item in items)
    assert f"Sam said on {two['key']}: Go ahead." in [item["text"] for item in items]
    assert live.http.get("/api/activity?day=2026-01-01").json()["items"] == []
    assert live.http.get(f"/api/activity?project_id={project['id'] + 99}").json()["items"] == []

    # Health: every line says whether it is well, in a sentence, and when it was last looked at.
    status = live.http.get("/api/status").json()
    lines = [status["engine"], *status["connections"], *status["accounts"], *status["server"].values()]
    assert all({"ok", "message", "looked_at"} <= set(line) and line["message"] for line in lines)
    assert status["engine"]["ok"] is True and status["engine"]["outbox"]["gave_up"] == 0
    assert status["accounts"][0]["ok"] is True and status["server"]["disk"]["total_bytes"] > 0
    assert httpx.get(f"{live.base}/api/status", verify=False).status_code == 401  # for a signed-in owner only


# --- what ran after a merge -------------------------------------------------------------------------


def run(name: str, status: str = "completed", conclusion: str | None = "success") -> dict:
    return {"name": name, "status": status, "conclusion": conclusion, "url": f"http://ci.example/{name}"}


def test_what_runs_after_a_merge_is_watched_and_a_failure_tells_the_owner_once(live, monkeypatch):
    merging(live)
    ran: list[dict] = []  # what the code host reports for the merge's commit

    async def checks(repo, commit):
        return ran if commit == "c0ffee" else PASSED

    live.engine.local_host.checks = checks
    project = live.project()

    def looked() -> dict:
        asyncio.run(after_merge.watch(live.engine, force=True))
        return live.view(first["id"])["after_merge"]

    def told() -> list[dict]:
        return [n for n in live.http.get("/api/notifications").json()["notifications"] if n["kind"] == "after_merge"]

    # The merge made a commit: what runs for it is watched, with nothing set up.
    first = merge(live, project)
    seen = looked()
    assert (seen["state"], seen["commit"], seen["runs"], seen["ended_at"]) == ("watching", "c0ffee", [], None)
    assert "Nothing has run" in seen["summary"] and first["phases"][-1]["state"] == "done"

    # Two pipelines start. One fails while the other still runs: the owner is told, once, and it is still watched.
    ran += [run("deploy", "in_progress", None), run("tests", conclusion="failure")]
    seen = looked()
    assert (seen["state"], seen["running"]) == ("watching", ["deploy"])
    assert seen["failed"] == [run("tests", conclusion="failure")] and "tests (failure) failed" in seen["summary"]
    [said] = told()
    assert said["link"] == f"/tickets/{first['id']}" and first["key"] in said["title"] and "tests" in said["body"]
    assert needs_you(live, "after_merge") == []  # not while it is still being watched

    # Everything is over. The outcome is taken only once nothing new has started for a while.
    ran[0] = run("deploy")
    assert looked()["state"] == "watching" and "in case more starts" in looked()["summary"]
    monkeypatch.setattr(after_merge, "SETTLE", 0)
    seen = looked()
    assert seen["state"] == "failed" and seen["ended_at"] and len(told()) == 1
    assert live.view(first["id"])["state"] == "done"  # the ticket stays done: the factory undoes no merge
    [item] = needs_you(live, "after_merge")
    assert item["ticket_id"] == first["id"] and item["project_id"] == project["id"]
    assert "undoes no merge" in item["next_step"]
    assert item["after_merge"]["failed"][0]["url"] == "http://ci.example/tests"
    listed = live.http.get(f"/api/after-merge?project_id={project['id']}").json()
    [record] = listed["records"]
    assert (record["ticket_key"], record["state"], record["needs_you"]) == (first["key"], "failed", True)
    assert record["repo"] == project["repos"][0]["host_ref"] and listed["problems"] == []
    assert any(i["kind"] == "after_merge" and "tests (failure)" in i["text"] for i in activity(live))
    assert [t["after_merge_state"] for t in live.http.get("/api/tickets").json()["tickets"]] == ["failed"]

    # The owner runs it again on the code host, and asks the factory to look: it passed, and nobody is told again.
    ran[1] = run("tests")
    again = live.http.post(f"/api/tickets/{first['id']}/after-merge/look").json()["ticket"]["after_merge"]
    assert again["state"] == "passed" and "passed: deploy, tests" in again["summary"]
    assert needs_you(live, "after_merge") == [] and len(told()) == 1

    # A ticket nothing of which has merged has nothing to look at.
    draft = live.ticket(project["id"], start=False)
    refused = live.http.post(f"/api/tickets/{draft['id']}/after-merge/look")
    assert refused.status_code == 409 and refused.json()["error"]["code"] == "not_merged"
    assert draft["after_merge"] is None


def read_until(live, ticket_id: int, done) -> dict:
    """The ticket's record of what ran after its merge, once `done(record)` holds. A read asked for
    while the Engine's own loop is reading returns at once, so it is asked again until it holds."""
    deadline = time.monotonic() + 30
    while True:
        asyncio.run(after_merge.watch(live.engine, force=True))
        seen = live.view(ticket_id)["after_merge"]
        if done(seen) or time.monotonic() > deadline:
            return seen
        time.sleep(0.05)


def land(live, project: dict, tmp_path, name: str) -> str:
    """A commit pushed to the main branch of the project's repository after a merge. Returns it."""
    copy = tmp_path / f"landing-{name}"
    subprocess.run(["git", "clone", "--quiet", str(live.host_repo(project)), str(copy)], check=True)
    (copy / name).write_text("landed\n")
    who = ["-c", "user.name=Someone", "-c", "user.email=someone@example.invalid"]
    for step in (["add", name], [*who, "commit", "-q", "-m", f"Add {name}"], ["push", "-q", "origin", "HEAD:main"]):
        subprocess.run(["git", *step], cwd=copy, check=True)
    return head(copy)


def head(repo) -> str:
    """The commit a repository's checked-out branch, or its main branch, is at."""
    found = subprocess.run(["git", "rev-parse", "HEAD"], cwd=repo, capture_output=True, text=True, check=True)
    return found.stdout.strip()


def test_a_run_cancelled_for_a_newer_push_is_superseded_not_failed(live, monkeypatch, tmp_path):
    """As on 2026-12-26, when one merge followed another two minutes later: the main branch's pipeline
    cancels its older run when a newer push arrives (`concurrency: cancel-in-progress`). What the
    newer run did for the same names is what the merged code got, and the record says so."""
    merging(live)
    project = live.project()
    ran: dict[str, list[dict]] = {}  # what the code host reports for each commit

    async def checks(repo, commit):
        return ran.get(commit, PASSED)

    async def merge_if_at(repo, change, commit):  # the merge makes a real commit on the main branch
        made = land(live, project, tmp_path, f"merged-{len(ran)}.txt")
        ran[made] = []
        return made

    live.engine.local_host.checks, live.engine.local_host.merge_if_at = checks, merge_if_at
    monkeypatch.setattr(after_merge, "SETTLE", 0)
    first = merge(live, project)
    merged = live.view(first["id"])["after_merge"]["commit"]

    def told() -> list[dict]:
        return [n for n in live.http.get("/api/notifications").json()["notifications"] if n["kind"] == "after_merge"]

    cancelled = [run("Engine tests", conclusion="cancelled"), run("Publish the images", conclusion="cancelled")]
    ran[merged] = [*cancelled, run("Console build")]
    # Two pushes follow. The next one's run was cancelled too; the one after is still running.
    second, third = land(live, project, tmp_path, "second.txt"), land(live, project, tmp_path, "third.txt")
    ran[second] = cancelled
    ran[third] = [run("Engine tests", "in_progress", None), run("Publish the images", "queued", None)]
    seen = read_until(live, first["id"], lambda seen: seen["runs"])
    assert seen["state"] == "watching" and seen["failed"] == [] and told() == []
    assert f"replaced by the run for a newer commit, {third[:7]}" in seen["summary"], seen["summary"]

    # The newer run passes: the merge's record passes, and says which run replaced the cancelled ones.
    ran[third] = [run("Engine tests"), run("Publish the images")]
    seen = read_until(live, first["id"], lambda seen: seen["state"] != "watching")
    assert seen["state"] == "passed" and seen["failed"] == [] and told() == []
    assert "Engine tests and Publish the images were cancelled" in seen["summary"], seen["summary"]
    assert f"newer commit, {third[:7]}, which passed" in seen["summary"]
    replaced = {r["name"]: r.get("replaced_by") for r in seen["runs"]}
    assert replaced["Console build"] is None
    assert replaced["Engine tests"] == {
        "commit": third, "status": "completed", "conclusion": "success", "url": "http://ci.example/Engine tests"
    }
    assert needs_you(live, "after_merge") == []
    with live.store.read() as conn:
        assert "superseded by the run for a newer commit" in after_merge.plain_state(conn, first["id"])

    # Had the newer run failed, the merge's record fails, and says where.
    ran[third] = [run("Engine tests", conclusion="failure"), run("Publish the images", conclusion="skipped")]
    seen = live.http.post(f"/api/tickets/{first['id']}/after-merge/look").json()["ticket"]["after_merge"]
    assert seen["state"] == "failed" and [r["name"] for r in seen["failed"]] == ["Engine tests"]
    said = f"Engine tests (cancelled, then failure on a newer commit, {third[:7]}) failed."
    assert seen["summary"] == f"After the merge, on the main branch: {said}"
    assert len(told()) == 1


def test_a_run_cancelled_with_nothing_newer_on_the_main_branch_is_still_a_failure(live, monkeypatch):
    """Cancelled by hand, by a time limit or a restart: nothing newer ran in its place, so it failed."""
    merging(live)
    project = live.project()
    ran = [run("Engine tests", conclusion="cancelled"), run("Console build")]
    made: list[str] = []

    async def checks(repo, commit):
        return ran if commit in made else PASSED

    async def merge_if_at(repo, change, commit):
        made.append(head(live.host_repo(project)))  # nothing newer reaches the main branch after it
        return made[-1]

    live.engine.local_host.checks, live.engine.local_host.merge_if_at = checks, merge_if_at
    monkeypatch.setattr(after_merge, "SETTLE", 0)
    first = merge(live, project)
    seen = read_until(live, first["id"], lambda seen: seen["state"] != "watching")
    assert seen["state"] == "failed" and [r["name"] for r in seen["failed"]] == ["Engine tests"]
    assert seen["summary"] == "After the merge, on the main branch: Engine tests (cancelled) failed."


def activity(live) -> list[dict]:
    return live.http.get("/api/activity").json()["items"]


def test_the_timing_of_a_watch_says_nothing_ran_and_gives_up_in_plain_words():
    over = [run("tests"), run("deploy")]
    going = [run("tests"), run("deploy", "in_progress", None)]
    # Nothing reported: a run can start late, so it is not said that nothing ran until a while after the merge.
    assert after_merge.outcome([], after_merge.NOTHING_AFTER - 1, None, 60)[0] == "watching"
    assert after_merge.outcome([], after_merge.NOTHING_AFTER, None, 60)[0] == "nothing"
    # Something still running is watched up to the limit, and then given up on, by name.
    assert after_merge.outcome(going, 3600, None, 60)[0] == "watching"
    state, reason = after_merge.outcome(going, 3601, None, 60)
    assert state == "gave_up" and "after 60 minutes" in reason and reason.endswith(": deploy.")
    # Everything over: the outcome waits for a quiet while, since one run may start another.
    assert after_merge.outcome(over, 100, after_merge.SETTLE - 1, 60)[0] == "watching"
    assert after_merge.outcome(over, 100, after_merge.SETTLE, 60)[0] == "passed"
    assert after_merge.outcome([*over, run("lint", conclusion="timed_out")], 100, after_merge.SETTLE, 60)[0] == "failed"
    assert after_merge.outcome([run("docs", conclusion="skipped")], 100, after_merge.SETTLE, 60)[0] == "passed"
    # A record that is only looked at again is taken as it stands.
    assert after_merge.outcome(over, 100, None, 60, at_once=True)[0] == "passed"
    assert after_merge.outcome([], 1, None, 60, at_once=True)[0] == "nothing"


def test_in_development_mode_a_done_ticket_is_watched_and_stand_in_runs_show_the_whole_path(live):
    project = live.project()
    ticket = live.wait(live.ticket(project["id"])["id"], "done")  # the stand-in code host cannot merge: done is it
    watched = ticket["after_merge"]
    assert watched["state"] == "watching" and watched["commit"] == ticket["change"]["head_commit"]

    def say(state: str, name: str = "Deploy") -> dict:
        said = live.http.post(f"/api/tickets/{ticket['id']}/stand-in-run", json={"name": name, "state": state})
        assert said.status_code == 200, said.text
        return said.json()["ticket"]["after_merge"]

    assert say("running")["running"] == ["Deploy"]
    failed = say("failed")
    assert failed["state"] == "failed" and [r["name"] for r in failed["failed"]] == ["Deploy"]
    assert [n["kind"] for n in live.http.get("/api/notifications").json()["notifications"]].count("after_merge") == 1
    assert say("passed")["state"] == "passed"
    wrong = live.http.post(f"/api/tickets/{ticket['id']}/stand-in-run", json={"state": "done"})
    assert wrong.status_code == 400 and wrong.json()["error"]["code"] == "bad_state"
    draft = live.ticket(project["id"], start=False)
    none = live.http.post(f"/api/tickets/{draft['id']}/stand-in-run", json={"state": "passed"})
    assert none.status_code == 409 and none.json()["error"]["code"] == "not_stand_in"


# --- the run review ---------------------------------------------------------------------------------


async def works_or_reviews(turn, sh):
    """The fake agent: a run review reads its report, says what it found and files one draft;
    any other ticket gets the usual small change."""
    if "run review" not in turn.message:
        async for event in demo(turn, sh, pause=0):
            yield event
        return
    await sh("grep -q '# Run report' run-report.md && grep -q 'Add a line' run-report.md")
    await sh("factory report 'The checks are slow: they took longer than the work.'")
    await sh("echo 'Make the checks quicker.' > wanted.txt")
    nowhere = "factory ticket draft --project Nowhere --title 'Quicker checks' --wanted-file wanted.txt"
    refused = await sh(f"{nowhere} || true")
    yield Message(refused.text)
    await sh("""echo '[{"measure":"Median check duration","unit":"min","baseline":9,"target":4,
                         "basis":"over 8 builds"}]' > measures.json""")
    await sh("factory ticket draft --project demo --title 'Quicker checks' --wanted-file wanted.txt "
             "--measures-file measures.json")
    await sh("factory report --done 'One suggestion.'")


@pytest.mark.module(name="reviews")
def test_a_run_review_files_drafts_that_stay_drafts_until_the_owner_starts_them(live):
    live.fake.script = works_or_reviews
    project = live.project()
    assert live.http.get("/api/reviews").json()["settings"]["review_on"] is False  # off unless turned on
    assert live.http.post("/api/reviews").json()["error"]["code"] == "nothing_to_review"
    live.wait(live.ticket(project["id"])["id"], "done")

    # One review at a time: while the first has not run, a second is refused.
    live.http.post("/api/settings", json={"paused": True})
    asked = live.http.post("/api/reviews")
    assert asked.status_code == 200, asked.text
    review = asked.json()["review"]
    assert review["key"] == f"R-{review['id']}" and review["title"].startswith("Run review, ") and review["going"]
    assert live.http.post("/api/reviews").json()["error"]["code"] == "review_going"
    live.http.post("/api/settings", json={"paused": False})
    done = live.wait(review["id"], "done")
    assert (done["kind"], done["project"], done["project_id"]) == ("review", None, None)

    [listed] = live.http.get("/api/reviews").json()["reviews"]
    assert [finding["body"] for finding in listed["findings"]] == [
        "The checks are slow: they took longer than the work.",
        "One suggestion.",
    ]
    [draft] = listed["suggested"]
    assert (draft["title"], draft["project"], draft["state"]) == ("Quicker checks", "Demo", "draft")
    assert draft["review_id"] == review["id"]
    assert "Median check duration" not in json.dumps(listed)
    said = [event["text"] for event in live.events(done["sessions"][0]["id"]) if event["type"] == "message"]
    assert "The projects are: Demo" in said[0]  # a suggestion must name a project there is

    # The suggestion is shown in the overview, and nothing starts it but the owner.
    assert [item["id"] for item in live.http.get("/api/overview").json()["suggested"]] == [draft["id"]]
    time.sleep(1)  # the Engine has looked for work several times by now
    untouched = live.view(draft["id"])
    assert untouched["state"] == "draft" and untouched["sessions"] == [] and untouched["parent"]["id"] == review["id"]
    listed = live.http.get("/api/projects").json()["projects"]
    assert [project["name"] for project in listed] == ["Demo"]  # a review's home is no project
    listed = live.http.get("/api/connections").json()["connections"]
    assert [connection["kind"] for connection in listed] == ["local"]  # nor is it a connection of the owner's

    live.http.post(f"/api/tickets/{draft['id']}/start")
    shipped = live.wait(draft["id"], "done")
    assert "Median check duration" not in json.dumps(shipped)
    with live.store.read() as conn:
        history = reviews.report(conn).split("## What earlier reviews suggested")[1]
        assert "Median check duration — baseline 9 min, target 4 min, over 8 builds" in history
        assert "1 of 1 new completed suggestions" in history
    assert live.http.get("/api/overview").json()["suggested"] == []


def test_the_daily_review_runs_once_a_day_when_it_is_on_and_never_beside_another(store, tmp_path):
    engine = Engine(store, tmp_path)
    asyncio.run(reviews.due(engine))
    with store.read() as conn:  # off: nothing is made, not even its home
        assert reviews.listing(conn)["reviews"] == []
        assert conn.execute("SELECT count(*) FROM projects").fetchone()[0] == 0

    with store.write() as conn:  # a session worked on something, an hour ago
        link = conn.execute(
            "INSERT INTO connections (kind, role, label, created_at) VALUES ('local', 'code_host', 'Here', ?)", (now(),)
        ).lastrowid
        project_id = work.add_project(conn, "Demo")
        repo = work.add_repo(conn, project_id, link, "demo", "main")
        ticket = work.add_ticket(conn, project_id, "Add a line", "One line.", "", "Sam", True)
        account = conn.execute(
            "INSERT INTO accounts (agent, label, kind, created_at) VALUES ('fake', 'Fake', 'none', ?)", (now(),)
        ).lastrowid
        session = conn.execute(
            "INSERT INTO sessions (ticket_id, repo_id, account_id, agent, state, branch, started_at) "
            "VALUES (?, ?, ?, 'fake', 'done', 'factory/1', ?)",
            (ticket, repo, account, now()),
        ).lastrowid
        conn.execute(
            "INSERT INTO turns (session_id, n, message, started_at, ended_at) VALUES (?, 1, 'Go.', ?, ?)",
            (session, now(), now()),
        )
        conn.execute(
            "INSERT INTO meta (key, value) VALUES ('settings', '{\"review_on\": true, \"review_hour\": 0}')"
        )

    def review_tickets() -> list[dict]:
        with store.read() as conn:
            return [dict(r) for r in conn.execute("SELECT id, state, created_by FROM tickets WHERE kind = 'review'")]

    asyncio.run(reviews.due(engine))
    asyncio.run(reviews.due(engine))  # the same day: once is enough
    assert [(r["state"], r["created_by"]) for r in review_tickets()] == [("ready", "Factory")]

    with store.write() as conn:  # the next day, with the first still going: it is passed over, and says why
        conn.execute("UPDATE meta SET value = '2026-01-01' WHERE key = 'review_day'")
    asyncio.run(reviews.due(engine))
    with store.read() as conn:
        assert len(review_tickets()) == 1
        assert "one review runs at a time" in reviews.listing(conn)["last_skipped"]["why"]
        # The report is facts from the store: the ticket, its phases, its turns.
        report = reviews.report(conn)
    assert "### T-" in report and "Add a line" in report and "- Turns: 1" in report and "Demo" in report


def _seed_two_sessions(store) -> int:
    """A ticket worked by a Codex session that reported no cost, then a Claude session that did, with
    a question the owner answered, a run of checks with each check's details, and a merged change."""
    with store.write() as conn:
        link = conn.execute(
            "INSERT INTO connections (kind, role, label, created_at) VALUES ('local', 'code_host', 'Here', ?)", (now(),)
        ).lastrowid
        project_id = work.add_project(conn, "Demo")
        repo = work.add_repo(conn, project_id, link, "demo", "main")
        ticket = work.add_ticket(conn, project_id, "Show the export", "A table.", "", "Sam", False)
        conn.execute("DELETE FROM ticket_phases WHERE ticket_id = ?", (ticket,))
        moves = [
            ("2026-12-25T10:00:00Z", "ready", "Sam"),
            ("2026-12-25T10:01:00Z", "working", "Factory"),
            ("2026-12-25T10:30:00Z", "needs_owner", "Factory"),
            ("2026-12-25T11:30:00Z", "working", "Factory"),
            ("2026-12-25T12:00:00Z", "checks", "Factory"),
            ("2026-12-25T12:13:00Z", "done", "Factory"),
        ]
        for at, state, by in moves:
            conn.execute(
                "INSERT INTO ticket_phases (ticket_id, at, state, by) VALUES (?, ?, ?, ?)", (ticket, at, state, by)
            )
        conn.execute("UPDATE tickets SET state = 'done' WHERE id = ?", (ticket,))
        account = conn.execute(
            "INSERT INTO accounts (agent, label, kind, created_at) VALUES ('fake', 'Fake', 'none', ?)", (now(),)
        ).lastrowid
        sessions = []
        for agent, model, began, ended in (
            ("codex", "gpt-6.3-astra", "2026-12-25T10:01:00Z", "2026-12-25T10:30:00Z"),
            ("claude", "claude-opus-5-5", "2026-12-25T11:30:00Z", "2026-12-25T12:13:00Z"),
        ):
            sessions.append(
                conn.execute(
                    "INSERT INTO sessions (ticket_id, repo_id, account_id, agent, model, state, branch, started_at, "
                    "ended_at) VALUES (?, ?, ?, ?, ?, 'done', 'factory/1', ?, ?)",
                    (ticket, repo, account, agent, model, began, ended),
                ).lastrowid
            )
        turn = (
            "INSERT INTO turns (session_id, n, message, started_at, ended_at, input_tokens, output_tokens, "
            "cached_tokens, cost_usd) VALUES (?, 1, 'Go.', ?, ?, ?, ?, ?, ?)"
        )
        conn.execute(turn, (sessions[0], "2026-12-25T10:01:00Z", "2026-12-25T10:29:00Z", 8000, 600, 7000, None))
        conn.execute(turn, (sessions[1], "2026-12-25T11:30:00Z", "2026-12-25T12:00:00Z", 2000, 100, 1500, 1.25))
        conn.execute(
            "INSERT INTO ticket_comments (ticket_id, who, author, body, created_at) VALUES "
            "(?, 'agent', 'codex', ?, '2026-12-25T10:29:30Z'), (?, 'owner', 'Sam', 'Paid.', '2026-12-25T11:20:00Z')",
            (ticket, "Sort by the date it was paid,\n or the date it was made?", ticket),
        )
        change = conn.execute(
            "INSERT INTO changes (ticket_id, repo_id, branch, title, body, head_commit, created_at, merged_at, "
            "files_changed, lines_added, lines_removed) VALUES (?, ?, 'factory/1', 'Show the export', '', 'abc', ?, "
            "'2026-12-25T12:13:00Z', 4, 120, 9)",
            (ticket, repo, now()),
        ).lastrowid
        ran = [
            {"name": "lint", "conclusion": "success", "started_at": "2026-12-25T12:00:00Z",
             "completed_at": "2026-12-25T12:01:00Z", "ran_on": "GitHub Actions: ubuntu-latest",
             "commit": "0123456789abcdef", "trigger": "push", "pipeline": "901"},
            {"name": "tests", "conclusion": "success", "started_at": "2026-12-25T12:00:00Z",
             "completed_at": "2026-12-25T12:12:00Z", "ran_on": "",
             "commit": "0123456789abcdef", "trigger": "pull_request", "pipeline": "902"},
        ]  # fmt: skip
        conn.execute(
            "INSERT INTO builds (kind, ticket_id, state, queued_at, started_at, ended_at, change_id, ran) "
            "VALUES ('checks', ?, 'done', ?, ?, ?, ?, ?)",
            (ticket, "2026-12-25T12:00:00Z", "2026-12-25T12:00:00Z", "2026-12-25T12:13:00Z", change, json.dumps(ran)),
        )
    return ticket


def test_the_run_report_gives_each_session_each_wait_on_the_owner_a_timeline_and_each_check(store, monkeypatch):
    monkeypatch.setattr(reviews, "_since", lambda: "2026-12-20T00:00:00Z")
    _seed_two_sessions(store)
    with store.read() as conn:
        report = reviews.report(conn)

    # Each session on its own: its times, turns, tokens, and its cost, or that it reported none.
    assert (
        "  - Session 1 (codex/gpt-6.3-astra), 2026-12-25T10:01:00Z to 2026-12-25T10:30:00Z: finished. "
        "Turns: 1, working for 28m; tokens 8000 in (7000 of them from cache), 600 out; cost not reported"
    ) in report
    assert "  - Session 2 (claude/claude-opus-5-5), 2026-12-25T11:30:00Z to 2026-12-25T12:13:00Z" in report
    assert "cost reported: $1.25, from sessions 2 only; not reported for sessions 1 (codex/gpt-6.3-astra)" in report
    assert "Sessions that reported no cost in money: 1, using 8000 tokens in (80% of all)" in report
    # The question that started the wait, shortened to one line, and how the wait ended.
    assert (
        '  - 2026-12-25T10:30:00Z, waiting on the owner. The agent asked: "Sort by the date it was paid, or the date '
        'it was made?"; how it ended: answered by the owner after 50m; then working after 1h 0m (moved by Factory)'
    ) in report
    # The phases as a timeline, the size of the change, and each check's time and what it ran on.
    assert "  - 2026-12-25T10:30:00Z waiting on the owner, 1h 0m (moved by Factory)" in report
    assert "  - 2026-12-25T12:13:00Z done (moved by Factory)" in report
    assert "- Size of the change as merged: 4 files changed, 120 lines added, 9 removed" in report
    assert (
        "  - Run 1, from 2026-12-25T12:00:00Z: done, 13m. lint (success) 1m on GitHub Actions: ubuntu-latest, "
        "commit 0123456789, started by a push; tests (success) 12m on not reported, commit 0123456789, "
        "started by the change being opened or updated"
    ) in report
    # What was kept and came to nothing is a 0, on every ticket.
    assert "its sessions waited 0s for a machine's turn" in report
    assert "- Usage-limit holds: 0, held for 0s in all." in report


def test_a_closed_wait_and_a_usage_limit_hold_are_told_apart_from_nothing_recorded(store, monkeypatch):
    monkeypatch.setattr(reviews, "_since", lambda: "2026-12-20T00:00:00Z")
    ticket = _seed_two_sessions(store)
    with store.write() as conn:
        conn.execute("UPDATE ticket_phases SET state = 'closed', by = 'Sam' WHERE ticket_id = ? AND state = 'working' "
                     "AND at = '2026-12-25T11:30:00Z'", (ticket,))  # fmt: skip
        conn.execute("DELETE FROM ticket_comments WHERE who = 'owner'")
        conn.execute("UPDATE turns SET end_reason = 'limit' WHERE session_id = 1")
        conn.execute("UPDATE builds SET ran = '[]'")
        conn.execute("UPDATE changes SET files_changed = NULL")
    with store.read() as conn:
        report = reviews.report(conn)
    assert "how it ended: no answer; closed by Sam after 1h 0m" in report
    assert "- Usage-limit holds: 1, held for 1m in all." in report  # to the end of its session
    assert "Each check's time, what it ran on, commit and trigger: not recorded" in report
    assert "- Size of the change as merged: not recorded" in report


def test_a_check_recorded_before_its_commit_was_kept_is_given_the_commit_its_run_watched(store, monkeypatch):
    monkeypatch.setattr(reviews, "_since", lambda: "2026-12-20T00:00:00Z")
    _seed_two_sessions(store)
    with store.write() as conn:
        ran = [{"name": "lint", "conclusion": "success", "started_at": "2026-12-25T12:00:00Z",
                "completed_at": "2026-12-25T12:01:00Z", "ran_on": "GitHub Actions: ubuntu-latest"}]  # fmt: skip
        conn.execute("UPDATE builds SET ran = ?, head_commit = 'fedcba9876543210'", (json.dumps(ran),))
    with store.read() as conn:
        report = reviews.report(conn)
    assert "lint (success) 1m on GitHub Actions: ubuntu-latest, commit fedcba9876, started by not recorded" in report


def test_a_check_run_again_says_which_attempt_it_was(store, monkeypatch):
    monkeypatch.setattr(reviews, "_since", lambda: "2026-12-20T00:00:00Z")
    _seed_two_sessions(store)
    with store.write() as conn:
        ran = [{"name": "lint", "conclusion": "success", "started_at": "2026-12-25T12:00:00Z",
                "completed_at": "2026-12-25T12:01:00Z", "ran_on": "", "commit": "0123456789abcdef",
                "trigger": "pull_request", "pipeline": "902", "attempt": 2}]  # fmt: skip
        conn.execute("UPDATE builds SET ran = ?", (json.dumps(ran),))
    with store.read() as conn:
        report = reviews.report(conn)
    assert "started by the change being opened or updated, run again (attempt 2)" in report


def test_a_ticket_closed_from_its_issue_says_what_happened_there(store, monkeypatch):
    monkeypatch.setattr(reviews, "_since", lambda: "2026-12-20T00:00:00Z")
    ticket = _seed_two_sessions(store)
    with store.write() as conn:
        conn.execute("DELETE FROM ticket_phases WHERE ticket_id = ? AND at >= '2026-12-25T11:30:00Z'", (ticket,))
        conn.execute("UPDATE tickets SET state = 'needs_owner' WHERE id = ?", (ticket,))
        work.close_ticket(conn, ticket, "GitHub", "its issue #54 was closed there by sam, as not planned")
        conn.execute("UPDATE ticket_phases SET at = '2026-12-25T11:30:00Z' WHERE state = 'closed'")
    with store.read() as conn:
        report = reviews.report(conn)
    because = "because its issue #54 was closed there by sam, as not planned"
    assert f"  - 2026-12-25T11:30:00Z closed (moved by GitHub, {because})" in report
    assert f"how it ended: answered by the owner after 50m; closed by GitHub, {because} after 1h 0m" in report


def test_a_turn_cut_off_by_a_restart_is_named_apart_from_a_cost_not_reported(store, monkeypatch):
    monkeypatch.setattr(reviews, "_since", lambda: "2026-12-20T00:00:00Z")
    _seed_two_sessions(store)
    with store.write() as conn:
        turn = (
            "INSERT INTO turns (session_id, n, message, started_at, ended_at, end_reason, input_tokens, output_tokens, "
            "cached_tokens, cost_usd) VALUES (2, ?, 'Go.', '2026-12-25T11:31:00Z', '2026-12-25T11:40:00Z', "
            "?, ?, ?, ?, NULL)"
        )
        conn.execute(turn, (2, "restart", 900, 20, 800))  # what it had used when the restart cut it off
    with store.read() as conn:
        report = reviews.report(conn)
    assert (
        "tokens 2900 in (2300 of them from cache), 120 out; cost reported: $1.25, for 1 of its 2 turns; "
        "cut off by a restart of the factory before a cost came: 1, its tokens up to then counted"
    ) in report
    assert "not reported for the rest" not in report

    with store.write() as conn:  # a turn whose program reported no cost, for no reason the factory knows
        conn.execute(turn, (3, "completed", 100, 10, 0))
    with store.read() as conn:
        report = reviews.report(conn)
    assert (
        "cost reported: $1.25, for 1 of its 3 turns; cut off by a restart of the factory before a cost came: 1, "
        "its tokens up to then counted; not reported for the rest"
    ) in report


def test_the_run_report_names_the_failing_tests_of_each_failed_run(store, monkeypatch):
    monkeypatch.setattr(reviews, "_since", lambda: "2026-12-20T00:00:00Z")
    ticket = _seed_two_sessions(store)
    flaky = "tests/test_classification.py::test_a_follow_up"
    failed = [
        [{"name": "Engine tests", "conclusion": "failure", "url": "", "tests": [flaky], "more": 0}],
        [{"name": "Engine tests", "conclusion": "failure", "url": "", "tests": [flaky, "tests/test_x.py::test_y"],
          "more": 3}],
        [{"name": "Engine tests", "conclusion": "failure", "url": ""}],  # recorded before the tests were read
        [{"name": "Console build", "conclusion": "failure", "url": "", "tests": [], "more": 0}],
    ]  # fmt: skip
    with store.write() as conn:
        change = conn.execute("SELECT id FROM changes").fetchone()["id"]
        for n, names in enumerate(failed):
            at = f"2026-12-25T11:{40 + n}:00Z"
            conn.execute(
                "INSERT INTO builds (kind, ticket_id, state, queued_at, started_at, ended_at, change_id, failed, ran) "
                "VALUES ('checks', ?, 'failed', ?, ?, ?, ?, ?, '[]')",
                (ticket, at, at, at, change, json.dumps(names)),
            )
    with store.read() as conn:
        report = reviews.report(conn)

    assert f"What failed: Engine tests ×3 ({flaky} ×2, tests/test_x.py::test_y); Console build ×1" in report
    assert f"failed, 0s. Failing tests: Engine tests: {flaky}. Each check's time" in report
    assert f"Failing tests: Engine tests: {flaky}, tests/test_x.py::test_y, and 3 more." in report
    assert "Failing tests: Engine tests: failing tests not recorded." in report
    assert "Failing tests: Console build: its log named no test." in report
    assert "from 2026-12-25T12:00:00Z: done, 13m. lint" in report  # a run that passed names none


def test_a_ticket_with_two_merged_changes_tells_each_size_once_and_says_which_is_which(store, monkeypatch):
    monkeypatch.setattr(reviews, "_since", lambda: "2026-12-20T00:00:00Z")
    ticket = _seed_two_sessions(store)
    with store.write() as conn:
        repo = conn.execute("SELECT repo_id FROM changes WHERE ticket_id = ?", (ticket,)).fetchone()[0]
        conn.execute(  # the follow-up: a second change of the same ticket, merged later
            "INSERT INTO changes (ticket_id, repo_id, branch, title, body, head_commit, created_at, merged_at) "
            "VALUES (?, ?, 'factory/1-follow-up', 'Follow-up', '', 'def', ?, '2026-12-26T09:00:00Z')",
            (ticket, repo, now()),
        )
    with store.read() as conn:
        report = reviews.report(conn)
    sizes = [line for line in report.splitlines() if line.startswith("- Size of the change")]
    assert sizes == [
        "- Size of the change as merged (change 1 of 2, merged 2026-12-25T12:13:00Z): "
        "4 files changed, 120 lines added, 9 removed",
        "- Size of the change as merged (change 2 of 2, merged 2026-12-26T09:00:00Z): not recorded",
    ]


def test_a_check_run_from_before_commit_and_trigger_were_kept_says_they_were_not_recorded(store, monkeypatch):
    monkeypatch.setattr(reviews, "_since", lambda: "2026-12-20T00:00:00Z")
    _seed_two_sessions(store)
    with store.write() as conn:
        old = [{"name": "lint", "conclusion": "success", "started_at": "2026-12-25T12:00:00Z",
                "completed_at": "2026-12-25T12:01:00Z", "ran_on": ""}]  # fmt: skip
        conn.execute("UPDATE builds SET ran = ?", (json.dumps(old),))
    with store.read() as conn:
        report = reviews.report(conn)
    assert "lint (success) 1m on not reported, commit not recorded, started by not recorded" in report


# --- a prototype first, and the owner's adjustments ----------------------------------------------------


@pytest.mark.module(name="ideas")
def test_a_prototype_first_ticket_is_told_so_and_the_owners_adjustments_reach_the_agent(live):
    project = live.project()
    asked = {"project_id": project["id"], "title": "A header", "wanted": "A question first.", "start": True}
    ticket = live.http.post("/api/tickets", json=asked | {"prototype_first": True}).json()["ticket"]
    assert ticket["prototype_first"] is True
    live.wait(ticket["id"], "needs_owner")
    told = live.fake.turns[0].message
    assert "asks for a prototype first" in told and "Write no code, commit nothing" in told
    assert "/previews/factory.js" in told

    def reply(body: str, adjustments: object) -> httpx.Response:
        return live.http.post(f"/api/tickets/{ticket['id']}/comments", json={"body": body, "adjustments": adjustments})

    for bad in ({"two\nlines": 1}, {"colour": ["a", "list"]}, {"colour": "x" * 5000}):
        assert reply("Go ahead.", bad).json()["error"]["code"] == "bad_adjustments"
    chosen = {"accent colour": "#0a7", "columns": 3, "dense": True}
    assert reply("Go ahead.", chosen).status_code == 200

    done = live.wait(ticket["id"], "done")
    heard = live.fake.turns[-1].message  # what the agent was given when it carried on
    assert "Go ahead." in heard and "Settings I changed while trying the prototype:" in heard
    assert "- accent colour: #0a7" in heard and "- columns: 3" in heard and "- dense: yes" in heard
    [said] = [comment for comment in done["comments"] if comment["who"] == "owner"]
    assert said["adjustments"] == chosen and said["body"].startswith("Go ahead.\n\nSettings I changed")

    # The script a prototype includes for this is served beside the prototypes, shut in the same sandbox.
    script = live.http.get("/previews/factory.js")
    assert script.status_code == 200 and "factory-prototype" in script.text and "onApply" in script.text
    assert "history.back()" in script.text  # the full-screen viewer's Back button
    assert script.headers["content-security-policy"].startswith("sandbox allow-scripts")
    assert live.http.get("/api/meta").json()["prototype_script"] == "/previews/factory.js"


def test_list_price_estimate_excludes_cache_hits_from_full_price_and_billing(store, monkeypatch):
    from factory import record, sessions

    monkeypatch.setattr(reviews, "_since", lambda: "2026-12-20T00:00:00Z")
    ticket = _seed_two_sessions(store)
    with store.write() as conn:
        conn.execute("UPDATE turns SET agent='codex', model='gpt-6-sol', model_seen='gpt-6.3-astra' WHERE id=1")
    sessions._finish(store, 1, Ended("completed", usage=Usage(1_000_000, 10_000, 900_000)), turn_id=1)
    with store.read() as conn:
        assert tuple(conn.execute("SELECT estimated_usd, cost_usd FROM turns WHERE id=1").fetchone()) == (1.56, None)
        assert record.ticket_cost(conn, ticket)["cost_usd"] == 1.25
        assert "estimated cost: $1.56 at API list price" in reviews.report(conn)
    with store.write() as conn:
        conn.execute("UPDATE turns SET model_seen='unknown' WHERE id=1")
    sessions._finish(store, 1, Ended("completed", usage=Usage(100, 10)), turn_id=1)
    with store.read() as conn:
        assert "estimate unavailable" in reviews.report(conn)


def test_cache_writes_and_reads_survive_both_partial_and_final_usage(store, monkeypatch):
    from factory import sessions

    monkeypatch.setattr(reviews, "_since", lambda: "2026-12-20T00:00:00Z")
    _seed_two_sessions(store)
    with store.write() as conn:
        conn.execute(
            "INSERT INTO turns (session_id, n, message, started_at, ended_at, end_reason, model) "
            "VALUES (2, 2, 'Go.', ?, ?, 'restart', 'claude-opus-5-5')", (now(), now())
        )
    sessions._used(store, 2, Usage(300, 2, 100, cache_write_tokens=75))
    sessions._finish(store, 2, Ended("completed", usage=Usage(1000, 20, 400, 1.25, 150)), turn_id=2)
    sessions._used(store, 3, Usage(500, 5, 200, cache_write_tokens=30))
    with store.read() as conn:
        report = reviews.report(conn)
    assert "Session cache reads: 600, cache writes: 180" in report
    assert "Turn 1 cache reads: 400, cache writes: 150" in report
    assert "Turn 2 cache reads: 200, cache writes: 30" in report
    assert "1500 in (600 of them from cache)" in report
    assert "Session cache reads: 7000, cache writes: not reported" in report


def test_the_report_keeps_earlier_project_names_and_follows_repository_moves(desk):
    from unittest.mock import AsyncMock

    from factory import connections
    from factory.connectors.base import Repository

    old, new = desk.project("First"), desk.project("Garden")
    repo = old["repos"][0]
    connection = repo["connection_id"]
    host = desk.engine.local_host
    host.repositories = AsyncMock(return_value=[Repository(repo["host_ref"], "main", host_id="42")])
    asyncio.run(connections.repos(desk.engine, connection))
    with desk.store.write() as conn:
        work.rename_project(conn, old["id"], "Second")
        work.rename_project(conn, new["id"], "Farm")
        assert work.move_repo(conn, repo["id"], new["id"])["left"]["removed"]
    host.repositories.return_value = [Repository("group/orchard", "main", host_id="42")]
    asyncio.run(connections.repos(desk.engine, connection))
    with desk.store.read() as conn:
        history = conn.execute("SELECT earlier_names FROM repos WHERE id = ?", (repo["id"],)).fetchone()[0]
        moved, renamed = json.loads(history)
        assert moved["project"] == "Second" and moved["names"][-1]["name"] == "First"
        assert renamed["project"] == "Farm" and renamed["repo"] == repo["host_ref"]
        report = reviews.report(conn)
    assert "Farm (" in report and "Garden" in report
    assert "First, Second" in report and f"group/orchard [formerly {repo['host_ref']}" in report


def test_local_test_time_matches_tools_and_counts_concurrent_commands_once(store, monkeypatch):
    from factory.agents import claude_code, codex
    from factory.agents.base import event_data

    monkeypatch.setattr(reviews, "_since", lambda: "2026-12-20T00:00:00Z")
    _seed_two_sessions(store)
    reader = codex.Reader()
    shell = {"type": "command_execution", "id": "a", "command": "/bin/sh -lc 'cd engine && uv run pytest'"}
    other = shell | {"id": "b", "command": "echo setup\ncd console && pnpm test"}
    info = shell | {"id": "c", "command": "echo pytest"}
    claude = claude_code.Reader()
    use = {"type": "tool_use", "id": "a", "name": "Bash", "input": {"command": "node --test scripts"}}
    result = {"type": "tool_result", "tool_use_id": "a", "is_error": True}
    with store.write() as conn:
        def log(second, session, events):
            for event in events:
                conn.execute(
                    "INSERT INTO session_events(session_id, turn_id, at, type, data) VALUES (?, ?, ?, 'tool', ?)",
                    (session, session, f"2026-12-25T10:01:{second:02d}Z", json.dumps(event_data(event))),
                )
        for offset, item in [(0, info), (10, shell), (20, other)]:
            log(offset, 1, reader.read(json.dumps({"type": "item.started", "item": item})))
        for offset, item in [(25, shell), (30, other), (40, info)]:
            log(offset, 1, reader.read(json.dumps({"type": "item.completed", "item": item | {"exit_code": 1}})))
        log(40, 2, claude.read(json.dumps({"type": "assistant", "message": {"content": [use]}})))
        log(55, 2, claude.read(json.dumps({"type": "user", "message": {"content": [result]}})))
        report = reviews.report(conn)
    assert "Time running tests in sessions: 35s" in report
    assert "Local tests: 20s (pytest 15s, pnpm test 10s)" in report
    assert "Local tests: 15s (node --test 15s)" in report


def test_review_history_gives_observations_and_only_later_starts_in_the_same_repo(store, monkeypatch):
    monkeypatch.setattr(reviews, "_since", lambda: "2026-12-23T00:00:00Z")
    monkeypatch.setattr(reviews, "now", lambda: "2026-12-26T00:00:00Z")
    earlier = _seed_two_sessions(store)  # started at 10:01, resumed at 11:30
    with store.write() as conn:
        project = conn.execute("SELECT project_id FROM tickets WHERE id = ?", (earlier,)).fetchone()[0]

        def make(title, wanted, parent=None):
            return work.add_ticket(
                conn, project, title, wanted, "Private acceptance text", "Factory", False, parent_id=parent
            )

        review = make("Review", "Private findings")
        conn.execute("UPDATE tickets SET kind = 'review', key = 'R-2' WHERE id = ?", (review,))
        bundle = make("Small fixes from the review", """## What we saw
- **Check retries:** 3 of 12 runs
- Local test time: 18m 40s across 8 tickets
Private notes: 2/5
```
Failures: 7/8
```
## Expected effect
Check retries: 0 of 12 runs
""", review)
        legacy = make("Older fix", "Private description", review)
        later = make("Later ticket", "Private description")
        equal = make("Same second", "Private description")
        other = make("Other repository", "Private description")
        repo = work.add_repo(conn, project, 1, "another", "main")
        conn.execute("UPDATE tickets SET repo_id = ? WHERE id = ?", (repo, other))
        conn.execute("UPDATE tickets SET created_at = '2026-12-21T09:00:00Z' WHERE id >= ?", (review,))
        conn.execute("UPDATE tickets SET state = 'done' WHERE id IN (?, ?)", (legacy, bundle))
        conn.execute("UPDATE tickets SET created_at = '2026-10-01T00:00:00Z' WHERE id = ?", (bundle,))
        conn.execute("DELETE FROM ticket_phases WHERE ticket_id >= ?", (review,))
        for ticket, state, when in (
            (bundle, "done", "09:00:00"), (bundle, "working", "09:30:00"), (bundle, "done", "11:00:00"),
            (later, "working", "11:00:01"), (equal, "working", "11:00:00"), (other, "working", "12:00:00"),
        ):
            conn.execute(
                "INSERT INTO ticket_phases (ticket_id, at, state, by) VALUES (?, ?, ?, 'Factory')",
                (ticket, f"2026-12-25T{when}Z", state),
            )
        history = reviews.report(conn).split("## What earlier reviews suggested")[1]
        current = reviews.report(conn, review).split("## What earlier reviews suggested")[1]
        assert "Small fixes from the review" not in current
    assert "from R-2, now done" in history
    assert "Completed 2026-12-25T11:00:00Z" in history
    assert f"Later starts in this report (same repository): T-{later}\n" in history
    assert "Check retries — baseline 3 of 12 runs" in history
    assert "Local test time — baseline 18m 40s across 8 tickets" in history
    assert "Older fix\n  - Completed at an unknown time\n  - Measure and baseline unknown" in history
    assert all(text not in history for text in ("Private", "0 of 12", "7/8", "2/5", "What we saw", "Expected effect"))


def test_working_coverage_uses_exact_intervals_and_keeps_untimed_turns_unknown(store, monkeypatch):
    monkeypatch.setattr(reviews, "_since", lambda: "2026-12-23T00:00:00Z")
    _seed_two_sessions(store)
    with store.write() as conn:
        # Two visits to Working. The first turn extends into the owner wait, the second overlaps a third.
        conn.execute("UPDATE turns SET ended_at = '2026-12-25T10:31:05Z', waited_seconds = 75 WHERE session_id = 1")
        conn.execute("UPDATE turns SET started_at = '2026-12-25T11:31:12Z' WHERE session_id = 2")
        conn.execute(
            "INSERT INTO turns(session_id, n, message, started_at, ended_at) "
            "VALUES (2, 2, 'Private turn', '2026-12-25T11:59:10Z', '2026-12-25T12:00:00Z')"
        )
        report = reviews.report(conn)
        assert "Working elapsed 59m = 57m 48s in recorded turns + 1m 12s uncovered" in report
        assert "Turns outside Working 1m 5s" in report
        assert "Overlap counted once for coverage 50s" in report
        assert "its sessions waited 1m 15s" in report
        assert "Turns: 3, working for 58m 28s" in report
        assert "Private turn" not in report

        conn.execute("UPDATE turns SET ended_at = NULL WHERE n = 2")
        report = reviews.report(conn)
        assert "Working elapsed 59m. Turn coverage and uncovered time unknown (incomplete turn timing)" in report
        assert report.count("working time unknown (") == 3  # report, ticket and affected session
        assert "57m 38s in 2 timed turns" in report
        assert "0s uncovered" not in report

        conn.execute("DELETE FROM turns")
        assert "uncovered time unknown (no turns recorded)" in reviews.report(conn)


def test_review_measures_keep_counts_separate_from_targets_and_private_text():
    from factory.modules.reviews import measures

    observed = """**What we saw:**
1. 3 retries in 12 runs (T-1, T-2)
2. 2 of 10 checks failed.
3. 24 later starts over 34h 31m
- Owner wait: 0s
- Private name: 8/12
**Expected effect:**
Measure: Retries: 0 of 12 runs
- Check time: 5m over 8 tickets"""
    labelled = "Measure: Test time\nBaseline: 7m 4s / 11 tickets\nMeasure: Restarts"
    assert measures.summary(observed, labelled) == [
        "Retries — baseline 3 in 12 runs",
        "Failed checks — baseline 2 of 10 checks",
        "Later starts — baseline 24 over 34h 31m",
        "Owner wait — baseline 0s (denominator unknown)",
        "Test time — baseline 7m 4s / 11 tickets",
        "Restarts — baseline unknown",
    ]
    assert measures.summary("Private ticket text", "Target: 0 of 12") == ["Measure and baseline unknown"]
