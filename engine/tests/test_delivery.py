"""From an open change to a merged one, on a stand-in code host that can merge."""

import asyncio
import json
import secrets
import subprocess
import time
from unittest.mock import AsyncMock

import pytest

from factory import builds, check_activity, delivery, evidence, images, modules, stream, verification, work
from factory.agents.fake import steps
from factory.auth import Refused
from factory.connectors.base import ChangeStatus
from factory.modules.github.api import GitHubError
from factory.modules.reviews import reviews
from factory.store import now

PASSED = [{"name": "tests", "status": "completed", "conclusion": "success", "url": ""}]
RUNNING = [{"name": "tests", "status": "in_progress", "conclusion": None, "url": ""}]
FAILED = [{"name": "tests", "status": "completed", "conclusion": "failure", "url": "http://ci.example/1"}]


class Host:
    """What the stand-in code host is told to answer, and what it was asked to merge."""

    def __init__(self, live) -> None:
        self.checks, self.merged, self.merge_works = PASSED, [], True
        host = live.engine.local_host
        host.merges = True

        async def checks(repo, commit):
            return self.checks

        async def merge_if_at(repo, change, commit):
            self.merged.append(commit)
            return "c0ffee" if self.merge_works else None  # the commit the merge made, or a refusal

        host.checks, host.merge_if_at = checks, merge_if_at


@pytest.fixture
def host(live) -> Host:
    return Host(live)


def look(live) -> None:
    asyncio.run(delivery.watch(live.engine, force=True))


def waiting_on_checks(live, approval: bool = True) -> dict:
    """A ticket whose change is open. Unless told otherwise, the ticket is marked for approval."""
    project = live.project()
    ticket = {"project_id": project["id"], "title": "Add a line", "wanted": "One line.", "start": True}
    ticket["approval"] = approval
    made = live.http.post("/api/tickets", json=ticket).json()["ticket"]
    return live.wait(made["id"], "checks", "needs_owner")


def test_list_reports_check_activity(live, host):
    host.checks = [dict(RUNNING[0], status="queued")]
    ticket = waiting_on_checks(live)

    def summary():
        rows = live.http.get("/api/tickets").json()["tickets"]
        return next(row for row in rows if row["id"] == ticket["id"])

    assert summary()["check_activity"] == "unknown"  # the watcher alone proves nothing
    look(live)
    assert summary()["check_activity"] == "queued"
    host.checks = RUNNING
    look(live)
    row = summary()
    assert row["state"] == "checks" and row["check_activity"] == "running"
    assert not {"checks", "observed_checks", "observed_trial", "issue_seen", "trial_build"} & row.keys()


def test_only_changed_observations_refresh_the_list(live, host, monkeypatch):
    host.checks = RUNNING
    waiting_on_checks(live)
    writes = []
    listener = live.store.on_write

    def record(tables, named):
        writes.append((tables, stream.hints_of(tables, named)))
        listener(tables, named)

    monkeypatch.setattr(live.store, "on_write", record)
    look(live)
    assert any("changes" in tables for tables, _ in writes)
    writes.clear()
    look(live)
    assert all("changes" not in tables and ("tickets", None) not in hints for tables, hints in writes)

    host.checks = [dict(RUNNING[0], status="queued")]
    look(live)
    assert any("changes" in tables and ("tickets", None) in hints for tables, hints in writes)
    [row] = live.http.get("/api/tickets").json()["tickets"]
    assert row["state"] == "checks" and row["check_activity"] == "queued"

    # The same response on a new commit must still replace the watcher.
    with live.store.write() as conn:
        conn.execute("UPDATE changes SET head_commit = '456'")
        assert conn.execute("SELECT checks FROM changes").fetchone()[0] == "[]"
    writes.clear()
    look(live)
    assert any("builds" in tables and ("tickets", None) in hints for tables, hints in writes)
    assert any("changes" in tables for tables, _ in writes)
    assert live.view(row["id"])["change"]["checks"] == host.checks  # read again for the new head
    [row] = live.http.get("/api/tickets").json()["tickets"]
    assert row["check_activity"] == "queued"


@pytest.mark.parametrize(("raw", "trial", "expected"), [
    (None, None, "unknown"),
    ("[]", "built", "unknown"),
    (json.dumps(PASSED), None, "unknown"),
    ("invalid", None, "unknown"),
    ('{"status":"running"}', None, "unknown"),
    ('[null,"running",{"status":[],"conclusion":{}}]', None, "unknown"),
    ('[null,{"status":"running"}]', "failed", "running"),
    (json.dumps(RUNNING + FAILED), None, "running"),
    (json.dumps(FAILED), "building", "running"),
    (json.dumps(FAILED), "waiting", "failed"),
    ('[{"status":"pending"}]', "failed", "failed"),
    ('[{"status":"waiting"}]', None, "queued"),
    ('[{"status":"requested"}]', None, "queued"),
    ('[{"status":"pending"}]', None, "queued"),
    ('[{"status":"queued"}]', None, "queued"),
])
def test_check_activity_precedence(raw, trial, expected):
    assert check_activity.classify(raw, trial) == expected


@pytest.mark.parametrize("conclusion", sorted(delivery.FAILED))
def test_check_activity_recognises_each_unsuccessful_conclusion(conclusion):
    raw = json.dumps([dict(PASSED[0], conclusion=conclusion), {"status": "queued"}])
    assert check_activity.classify(raw, None) == "failed"


def test_a_reported_change_waits_on_its_checks_and_holds_no_slot(live, host):
    host.checks = RUNNING

    ticket = waiting_on_checks(live)
    look(live)

    assert ticket["state"] == "checks" and ticket["sessions"][0]["state"] == "parked"
    assert live.view(ticket["id"])["state"] == "checks" and host.merged == []
    assert live.view(ticket["id"])["change"]["checks"] == RUNNING
    # The slot is free: another ticket can be worked on meanwhile.
    other = live.ticket(ticket["project_id"], title="Another")
    assert live.wait(other["id"], "checks")["sessions"][0]["state"] == "parked"


def test_a_ticket_marked_for_approval_waits_once_its_checks_pass(live, host):
    ticket = waiting_on_checks(live)

    look(live)

    waiting = live.view(ticket["id"])
    assert waiting["state"] == "approval" and host.merged == []
    assert "waits for your approval" in waiting["comments"][-1]["body"]
    assert [item["kind"] for item in live.http.get("/api/overview").json()["needs_you"]] == ["approval"]


def test_the_owner_approves_the_commit_they_saw_and_only_that_one(live, host):
    ticket = waiting_on_checks(live)
    look(live)
    seen = live.view(ticket["id"])["change"]["head_commit"]

    moved = live.http.post(f"/api/tickets/{ticket['id']}/approve", json={"commit": "0" * 40})
    assert moved.status_code == 409 and moved.json()["error"]["code"] == "change_moved" and host.merged == []

    approved = live.http.post(f"/api/tickets/{ticket['id']}/approve", json={"commit": seen})

    assert approved.status_code == 200 and host.merged == [seen]
    done = approved.json()["ticket"]
    assert done["state"] == "done" and done["sessions"][0]["state"] == "done" and done["change"]["merged_at"]
    assert done["phases"][-1] == {"at": done["phases"][-1]["at"], "state": "done", "by": "Sam"}
    again = live.http.post(f"/api/tickets/{ticket['id']}/approve", json={"commit": seen})
    assert again.json()["error"]["code"] == "not_waiting" and host.merged == [seen]


def test_a_ticket_not_marked_for_approval_merges_on_green_at_the_commit_that_was_checked(live, host):
    ticket = waiting_on_checks(live, approval=False)

    look(live)

    done = live.view(ticket["id"])
    assert done["state"] == "done" and host.merged == [done["change"]["head_commit"]]
    assert done["phases"][-1]["by"] == "Factory"


def test_marking_a_ticket_for_approval_later_still_makes_its_change_wait(live, host):
    project = live.project()
    draft = live.ticket(project["id"], start=False)
    marked = live.http.post(f"/api/tickets/{draft['id']}/settings", json={"approval": True}).json()["ticket"]
    assert marked["approval"] is True
    live.http.post(f"/api/tickets/{draft['id']}/start")
    live.wait(draft["id"], "checks")

    look(live)

    assert live.view(draft["id"])["state"] == "approval" and host.merged == []


def test_no_project_has_a_say_in_whether_a_change_merges_by_itself(live, host):
    project = live.project()
    assert "auto_merge" not in project

    # The old per-project switch is gone: sending it changes nothing, and the answer does not carry it.
    answer = live.http.post(f"/api/projects/{project['id']}/settings", json={"auto_merge": False})
    assert answer.status_code == 200 and "auto_merge" not in answer.json()["project"]
    ticket = live.wait(live.ticket(project["id"])["id"], "checks")
    look(live)

    assert live.view(ticket["id"])["state"] == "done" and len(host.merged) == 1


def test_the_rule_for_a_change_whose_checks_passed():
    floor = ["Pipelines and checks"]

    assert delivery.needs_approval(marked=False, touches=[]) is False  # merges by itself
    assert delivery.needs_approval(marked=True, touches=[]) is True  # the owner asked to approve it
    assert delivery.needs_approval(marked=False, touches=floor) is True  # the safety floor overrides the ticket
    assert delivery.needs_approval(marked=True, touches=floor) is True


def test_failed_checks_wake_the_session_with_what_failed(live, host):
    host.checks = FAILED
    ticket = waiting_on_checks(live)

    look(live)
    host.checks = PASSED  # the agent's next push passes
    live.wait(ticket["id"], "checks")

    woken = live.fake.turns[-1]
    assert "tests: failure http://ci.example/1" in woken.message and woken.agent_session_id
    assert len(live.view(ticket["id"])["sessions"]) == 1  # the same session carried on
    with live.store.write() as conn:
        modules.change(conn, "machines", False)
    view = live.view(ticket["id"])
    assert not view["builds"]
    first = next(p for p in view["phases"] if p["state"] == "checks")
    assert first["check_outcome"] == "failed"


def test_an_agent_sent_back_after_a_failed_check_sees_the_failing_tests_and_their_error_output(live, host):
    log = (
        "2026-12-26T14:03:42.5Z ============ FAILURES ============\n"
        "2026-12-26T14:03:42.5Z ____________ test_a_follow_up ____________\n"
        "2026-12-26T14:03:42.5Z E       TimeoutError: ticket 3 never reached working within 10s\n"
        "2026-12-26T14:03:42.6Z ===== short test summary info =====\n"
        "2026-12-26T14:03:42.6Z FAILED tests/test_classification.py::test_a_follow_up - TimeoutError\n"
        "2026-12-26T14:03:42.6Z 1 failed, 1179 passed in 160.12s\n"
        "2026-12-26T14:03:42.9Z ##[error]Process completed with exit code 1.\n"
    )
    asked = []

    async def check_log(repo, commit, name):
        asked.append((commit, name))
        return log

    live.engine.local_host.check_log = check_log
    host.checks = FAILED
    ticket = waiting_on_checks(live)

    look(live)
    host.checks = PASSED
    live.wait(ticket["id"], "checks")

    told = live.fake.turns[-1].message
    named = "- tests: failure http://ci.example/1\n  Failing tests: tests/test_classification.py::test_a_follow_up"
    assert named in told
    assert "factory evidence list --review" in told and "factory criteria list" in told
    assert "What tests printed about its failure, trimmed:\n```\n============ FAILURES" in told
    assert "E       TimeoutError: ticket 3 never reached working within 10s" in told
    assert "2026-12-26T" not in told  # GitHub's stamps on each line are left out
    [(commit, name)] = asked
    assert name == "tests" and commit == ticket["change"]["head_commit"]  # the commit whose checks failed
    # The failing tests are kept with the failed run, for the run report; the output is not.
    with live.store.read() as conn:
        [failed] = json.loads(conn.execute("SELECT failed FROM builds WHERE state = 'failed'").fetchone()["failed"])
    assert failed["tests"] == ["tests/test_classification.py::test_a_follow_up"] and "output" not in failed

    look(live)
    live.wait(ticket["id"], "approval")
    with live.store.read() as conn:
        report = reviews.report(conn)
    assert "What failed: tests ×1 (tests/test_classification.py::test_a_follow_up)" in report
    assert ": failed, " in report and ". Failing tests: tests: tests/test_classification.py::test_a_follow_up" in report


def test_a_failed_check_whose_log_cannot_be_read_still_sends_the_agent_back(live, host):
    async def check_log(repo, commit, name):
        raise RuntimeError("the log is gone")

    live.engine.local_host.check_log = check_log
    host.checks = FAILED
    ticket = waiting_on_checks(live)

    look(live)
    host.checks = PASSED
    live.wait(ticket["id"], "checks")

    told = live.fake.turns[-1].message
    assert "- tests: failure http://ci.example/1\n\nThe code host did not say what the failing checks printed." in told
    with live.store.read() as conn:
        report = reviews.report(conn)
    assert ". Failing tests: tests: failing tests not recorded" in report


def test_after_three_failed_rounds_the_owner_is_asked(live, host):
    host.checks = FAILED
    ticket = waiting_on_checks(live)
    for _ in range(delivery.MAX_ROUNDS):
        look(live)
        live.wait(ticket["id"], "checks")

    look(live)

    stopped = live.view(ticket["id"])
    assert stopped["state"] == "needs_owner" and stopped["sessions"][0]["state"] == "failed"
    assert "failed 3 times" in stopped["comments"][-1]["body"]


# --- checks that never started -----------------------------------------------------------------------

# A recorded check result like those of T-54 to T-57: four checks, each failed 6 seconds after it
# started, and none was given a runner. GitHub said why on each.
BILLING = (
    "The job was not started because recent account payments have failed or your spending limit needs to be "
    "increased. Please check the 'Billing & plans' section in your settings"
)
NEVER_STARTED = [
    {"name": name, "status": "completed", "conclusion": "failure", "url": f"https://github.example/job/{n}"}
    for n, name in enumerate(("Engine tests", "Console build", "Lint and docs", "Images"))
]


def ran(runs: list[dict], commit: str, runner: str | None, said: str = "") -> list[dict]:
    """Each check as `CodeHost.checks_ran` reports it: 6 seconds, on `runner` ("" for none given)."""
    return [
        {
            "name": run["name"],
            "conclusion": run["conclusion"],
            "started_at": "2026-12-26T19:44:02Z",
            "completed_at": "2026-12-26T19:44:08Z",
            "ran_on": "GitHub Actions: ubuntu-latest" + (f" (runner {runner})" if runner else ""),
            "commit": commit,
            "trigger": "pull_request",
            "pipeline": "900",
            "runner": runner,
            "said": said,
        }
        for run in runs
    ]


def never_started(live, host: Host, said: str = BILLING) -> None:
    """Every check of every commit fails at once, given no runner."""
    host.checks = NEVER_STARTED

    async def checks_ran(repo, commit):
        return ran(NEVER_STARTED, commit, "", said)

    live.engine.local_host.checks_ran = checks_ran


def said_once(live, ticket_id: int, words: str, timeout: float = 30) -> dict:
    """The ticket, once the factory has said `words` on it."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        ticket = live.view(ticket_id)
        if any(words in c["body"] for c in ticket["comments"]):
            return ticket
        time.sleep(0.05)
    raise AssertionError(f"the factory never said {words!r} on ticket {ticket_id}: {ticket['comments']}")


def test_checks_that_never_started_hold_the_ticket_for_the_owner_without_sending_it_back(live, host):
    never_started(live, host)
    ticket = waiting_on_checks(live)
    turns = len(live.fake.turns)

    look(live)

    held = live.view(ticket["id"])
    assert held["state"] == "needs_owner" and held["sessions"][0]["state"] == "failed"
    assert len(live.fake.turns) == turns  # the agent was not sent back
    words = (
        f'The checks on this change did not start. The code host gave this reason: "{BILLING}". '
        "Nothing in the change is at fault. Press Start once the checks can run again."
    )
    assert held["comments"][-1]["body"] == words
    with live.store.read() as conn:
        assert conn.execute("SELECT check_rounds FROM changes").fetchone()[0] == 0  # no round counted
        run = conn.execute("SELECT state, not_started FROM builds WHERE kind = 'checks'").fetchone()
        told = conn.execute("SELECT kind, body FROM notifications WHERE ticket_id = ?", (ticket["id"],)).fetchall()
    assert (run["state"], run["not_started"]) == ("cancelled", BILLING)
    assert [(n["kind"], n["body"]) for n in told] == [("stopped", words)]  # the owner is told once
    look(live)
    assert live.view(ticket["id"])["comments"] == held["comments"]  # and only once

    # The run report says the checks could not run, with the reason, apart from what failed.
    with live.store.read() as conn:
        report = reviews.report(conn)
    assert "0 rounds failed and sent back to the agent. What failed: nothing" in report
    assert f'- Checks could not run: 1 runs, none sent back to the agent. Reason given: "{BILLING}"' in report
    assert ": checks could not run, " in report
    assert "Engine tests (failure) 6s on GitHub Actions: ubuntu-latest, " in report  # no runner named
    assert "- Runs of checks that could not run (never given a runner; not failures of the change): 1" in report


def test_checks_that_never_started_and_gave_no_reason_still_hold_the_ticket(live, host):
    never_started(live, host, said="")
    ticket = waiting_on_checks(live)

    look(live)

    held = live.view(ticket["id"])
    assert held["state"] == "needs_owner"
    no_reason = "The checks on this change did not start. The code host gave no reason. Nothing in the change"
    assert held["comments"][-1]["body"].startswith(no_reason)
    with live.store.read() as conn:
        report = reviews.report(conn)
    assert "- Checks could not run: 1 runs, none sent back to the agent. No reason given" in report


def test_the_same_failed_run_is_never_sent_to_the_agent_twice(live, host):
    host.checks = FAILED
    ticket = waiting_on_checks(live)
    live.fake.script = steps("factory report --done 'Nothing to change: the failure is not mine.'")

    look(live)
    live.wait(ticket["id"], "checks")  # sent back once, and reported done again with no new commit
    look(live)

    stopped = live.wait(ticket["id"], "needs_owner")
    sent = [turn for turn in live.fake.turns if "The checks on your change failed" in turn.message]
    assert len(sent) == 1
    assert "does not send the same failed run back to the agent twice" in stopped["comments"][-1]["body"]
    with live.store.read() as conn:
        assert conn.execute("SELECT check_rounds FROM changes").fetchone()[0] == 1


def test_while_a_repositorys_checks_cannot_run_its_next_ticket_waits_until_the_owner_presses_start(live, host):
    never_started(live, host)
    first = waiting_on_checks(live)
    look(live)
    live.wait(first["id"], "needs_owner")

    after = live.ticket(first["project_id"], title="Another")
    waits = said_once(live, after["id"], "This ticket waits: the checks of this repository did not start on")
    assert waits["state"] == "ready" and not waits["sessions"]
    assert f'The reason given: "{BILLING}"' in waits["comments"][-1]["body"]

    host.checks = PASSED  # the owner raised the spending limit, and presses Start on the stuck ticket
    assert live.http.post(f"/api/tickets/{first['id']}/start").status_code == 200

    assert live.wait(after["id"], "checks")["sessions"]
    assert live.wait(first["id"], "checks")


def test_a_check_given_a_runner_again_lets_the_repositorys_next_ticket_start(live, host):
    stand_in, stuck = live.engine.local_host, set()
    # Each ticket's change is its own commit. The built-in script adds the same line to every branch,
    # and two such commits made in the same second are one commit: the other change would be stuck too.
    body = "printf 'Adds a line.\\n\\n## Evidence\\n\\nNot applicable: a test.' > .git/factory-change.md"
    live.fake.script = steps(
        "date +%s%N >> FACTORY-DEMO.md",
        "git add -A && git commit -q -m 'Add a line'",
        "git push -q origin HEAD",
        body,
        "factory change open --title 'Add a line' --body-file .git/factory-change.md",
        "factory report --done 'Opened the change.'",
    )

    async def checks(repo, commit):
        return NEVER_STARTED if commit in stuck else host.checks

    async def checks_ran(repo, commit):
        if commit in stuck:
            return ran(NEVER_STARTED, commit, "", BILLING)
        return ran(host.checks, commit, "GitHub Actions 7")

    stand_in.checks, stand_in.checks_ran = checks, checks_ran
    host.checks = RUNNING
    first = waiting_on_checks(live)
    other = live.wait(live.ticket(first["project_id"], title="Another")["id"], "checks")
    assert other["change"]["head_commit"] != first["change"]["head_commit"]
    stuck.add(first["change"]["head_commit"])
    look(live)
    live.wait(first["id"], "needs_owner")
    third = live.ticket(first["project_id"], title="A third")
    said_once(live, third["id"], "This ticket waits: the checks of this repository did not start on")

    host.checks = PASSED  # the other change's checks are given a runner, and pass
    look(live)

    live.wait(other["id"], "approval", "done")
    assert live.wait(third["id"], "checks")["sessions"]
    assert live.view(first["id"])["state"] == "needs_owner"  # still waiting on the owner's Start


def test_a_change_that_cannot_be_merged_asks_the_owner(live, host):
    host.merge_works = False
    ticket = waiting_on_checks(live)
    look(live)

    seen = live.view(ticket["id"])["change"]["head_commit"]
    live.http.post(f"/api/tickets/{ticket['id']}/approve", json={"commit": seen})

    stopped = live.view(ticket["id"])
    assert stopped["state"] == "needs_owner" and "could not be merged" in stopped["comments"][-1]["body"]
    # The run report says so on the ticket, with the reason, and counts it in all, though no conflict was counted.
    with live.store.read() as conn:
        report = reviews.report(conn)
    assert (
        "- Waiting to merge: 0 times the main branch moved on and the factory brought it up to date; 0 times it "
        "conflicted with the main branch and went back to the agent; 1 time it could not be merged and the factory "
        "stopped and asked the owner\n"
    ) in report
    assert ": The change could not be merged: the code host refused it, though it is up to date" in report
    assert "1 time it could not be merged and the factory stopped and asked the owner (stopped on 1 ticket)" in report


def test_the_owners_comment_on_a_waiting_change_sends_the_agent_back_to_it(live, host):
    ticket = waiting_on_checks(live)
    look(live)

    live.http.post(f"/api/tickets/{ticket['id']}/comments", json={"body": "Make the line shorter."})
    live.wait(ticket["id"], "checks")

    assert "Make the line shorter." in live.fake.turns[-1].message
    assert len(live.view(ticket["id"])["sessions"]) == 1


def test_a_change_that_touches_the_safety_floor_waits_though_its_ticket_was_not_marked(live, host):
    project = live.project()
    plain = live.wait(live.ticket(project["id"])["id"], "checks")
    look(live)
    assert live.view(plain["id"])["state"] == "done" and len(host.merged) == 1

    live.fake.script = steps(
        "mkdir -p .github/workflows && echo 'on: push' > .github/workflows/ci.yml && echo x > project.py",
        "git add -A && git commit -q -m pipeline && git push -q origin HEAD",
        "factory change open --title 'Change the pipeline' --body 'What changed.'",
        "factory report --done 'Opened it.'",
    )
    floor = live.wait(live.ticket(project["id"], title="Change the pipeline")["id"], "checks")
    look(live)

    waiting = live.view(floor["id"])
    assert waiting["approval"] is False  # nobody marked it: the floor alone holds it
    assert waiting["state"] == "approval" and len(host.merged) == 1  # not merged
    assert waiting["floor"] == ["Pipelines and checks"]
    assert "touches the safety floor (Pipelines and checks)" in waiting["comments"][-1]["body"]


@pytest.mark.parametrize("action", ["watch", "approve"])
def test_a_merge_elsewhere_ends_the_wait_without_counting_as_owner_approval(live, host, monkeypatch, action):
    ticket = waiting_on_checks(live)
    look(live)
    assert live.view(ticket["id"])["state"] == "approval"
    status = ChangeStatus(
        state="merged",
        actor="github-actions[bot]",
        merge_commit="deadc0de",
        merged_at="2026-12-22T00:01:00Z",
        head_commit=ticket["change"]["head_commit"],
        base="main",
    )
    live.engine.local_host.change_status = AsyncMock(return_value=status)
    merged = AsyncMock()
    monkeypatch.setattr(images, "merged", merged)
    if action == "approve":
        answer = live.http.post(f"/api/tickets/{ticket['id']}/approve", json={"commit": status.head_commit})
        assert answer.status_code == 409
    else:
        look(live)
    done = live.view(ticket["id"])
    assert done["state"] == "done" and done["sessions"][0]["state"] == "done"
    assert done["change"]["merged_at"] == status.merged_at and done["after_merge"]["commit"] == "deadc0de"
    assert status.actor in done["phases"][-1]["by"]
    warning = done["comments"][-1]["body"]
    assert "approval" in warning and status.actor in warning and "outside" in warning
    look(live)
    assert live.view(ticket["id"])["comments"] == done["comments"] and host.merged == []
    merged.assert_awaited_once_with(live.engine, ticket["id"], ticket["repo_id"], "Factory")


def test_a_closed_change_stops_checks_and_asks_the_owner(live, host):
    ticket = waiting_on_checks(live, approval=False)
    status = ChangeStatus(state="closed", actor="sam", head_commit=ticket["change"]["head_commit"], base="main")
    live.engine.local_host.change_status = AsyncMock(return_value=status)
    look(live)
    stopped = live.view(ticket["id"])
    assert stopped["state"] == "needs_owner" and stopped["sessions"][0]["state"] == "failed"
    assert "closed" in stopped["comments"][-1]["body"] and "sam" in stopped["comments"][-1]["body"]
    assert stopped["after_merge"] is None and host.merged == []
    assert stopped["builds"][0]["state"] == "cancelled"
    [project] = live.http.get("/api/projects").json()["projects"]
    assert on_host(live, project, ticket["change"]["branch"]) == status.head_commit


@pytest.fixture
def approving(desk, monkeypatch):
    # A synthetic commit with no Git repository. Supply both fresh checks and a clean comparison.
    desk.engine.local_host.checks = AsyncMock(return_value=PASSED)
    monkeypatch.setattr(verification, "compare", AsyncMock(return_value=("base", None)))
    ticket = desk.ticket(desk.project()["id"])
    with desk.store.write() as conn:
        conn.execute(
            "INSERT INTO changes(ticket_id, repo_id, branch, title, body, head_commit, created_at) "
            "VALUES (?, ?, 'feature', 'Title', 'Body', '123', ?)",
            (ticket["id"], ticket["repo_id"], now()),
        )
        work.set_state(conn, ticket["id"], "approval")
        change = conn.execute("SELECT * FROM changes").fetchone()
        verification.record(conn, change, "base", verification.PASSED, "approval")
    return ticket["id"]


def test_list_uses_only_the_latest_open_change_and_current_observation(desk, approving):
    with desk.store.write() as conn:
        def row():
            [ticket] = work.tickets(conn)
            return ticket

        assert row()["check_activity"] is None
        work.set_state(conn, approving, "checks")
        conn.execute("UPDATE changes SET checks = ?", (json.dumps(RUNNING),))
        assert row()["check_activity"] == "unknown"  # no open watcher
        change = conn.execute("SELECT * FROM changes").fetchone()
        builds.watching(conn, change)
        assert row()["check_activity"] == "running"
        conn.execute("UPDATE changes SET head_commit = '456'")
        assert row()["check_activity"] == "unknown"
        conn.execute("UPDATE changes SET head_commit = '123', merged_at = ?", (now(),))
        assert row()["check_activity"] == "unknown"
        conn.execute(
            "INSERT INTO after_merges (change_id, repo_id, state, runs, merged_at, watch_since) "
            "SELECT id, repo_id, 'watching', checks, merged_at, merged_at FROM changes"
        )
        conn.execute(
            "INSERT INTO changes (ticket_id, repo_id, branch, title, body, head_commit, created_at) "
            "SELECT ticket_id, repo_id, 'follow-up', title, body, head_commit, created_at FROM changes"
        )
        assert row()["after_merge_state"] == "watching"
        assert row()["check_activity"] == "unknown"


def test_list_statement_count_is_independent_of_checks_tickets(desk, approving):
    with desk.store.write() as conn:
        def reads(count):
            statements = []
            conn.set_trace_callback(statements.append)
            rows = work.tickets(conn)
            conn.set_trace_callback(None)
            assert len(rows) == count
            assert all(row["check_activity"] == "unknown" for row in rows)
            return len(statements)

        work.set_state(conn, approving, "checks")
        one = reads(1)
        project = conn.execute("SELECT project_id FROM tickets WHERE id = ?", (approving,)).fetchone()[0]
        for i in range(29):
            ticket = work.add_ticket(conn, project, f"Another {i}", "Add a line", "", "Sam", False)
            work.set_state(conn, ticket, "checks")
            conn.execute(
                "INSERT INTO changes (ticket_id, repo_id, branch, title, body, head_commit, created_at) "
                "SELECT id, repo_id, key, title, wanted, '123', created_at FROM tickets WHERE id = ?", (ticket,)
            )
        assert reads(30) == one


def test_a_change_moved_on_the_host_never_merges_at_a_stale_approval(desk, approving):
    host = desk.engine.local_host
    host.change_status = AsyncMock(return_value=ChangeStatus(state="open", head_commit="456", base="main"))
    host.merge_if_at = AsyncMock(return_value="unexpected")
    answer = desk.http.post(f"/api/tickets/{approving}/approve", json={"commit": "123"})
    assert answer.status_code == 409 and desk.view(approving)["state"] == "needs_owner"
    host.merge_if_at.assert_not_awaited()


def test_a_stale_host_read_cannot_merge_or_revive_a_ticket_the_owner_closed(desk, approving):
    async def close(repo, change):
        with desk.store.write() as conn:
            work.close_ticket(conn, approving, "Sam")
        return ChangeStatus(state="open", head_commit="123", base="main")

    host = desk.engine.local_host
    host.change_status = close
    host.merge_if_at = AsyncMock(return_value="unexpected")
    answer = desk.http.post(f"/api/tickets/{approving}/approve", json={"commit": "123"})
    assert answer.status_code == 409 and desk.view(approving)["state"] == "closed"
    host.merge_if_at.assert_not_awaited()


def test_a_lost_merge_race_is_recorded_as_external(desk, approving):
    host = desk.engine.local_host
    host.change_status = AsyncMock(
        side_effect=[
            ChangeStatus("open", "123", "main"),
            ChangeStatus("open", "123", "main"),
            ChangeStatus("merged", "123", "main", "other", "abc"),
        ]
    )
    host.merge_if_at = AsyncMock(return_value=None)

    answer = desk.http.post(f"/api/tickets/{approving}/approve", json={"commit": "123"})

    assert answer.status_code == 409
    done = desk.view(approving)
    assert done["state"] == "done" and done["phases"][-1]["by"] == "other"
    assert done["after_merge"]["commit"] == "abc"
    host.merge_if_at.assert_awaited_once()


def test_approval_checks_and_issue_closure_cannot_double_record_a_merge_in_flight(desk, approving):
    host = desk.engine.local_host
    host.change_status = AsyncMock(return_value=ChangeStatus("open", "123", "main"))

    async def merging(repo, change, commit):
        await delivery.watch(desk.engine, force=True)
        assert not await delivery.before_issue_close(desk.engine, approving)
        with pytest.raises(Refused) as again:
            await delivery.approve(desk.engine, approving, "123", "Another owner")
        assert again.value.status == 409
        return "abc"

    host.merge_if_at = AsyncMock(side_effect=merging)
    answer = desk.http.post(f"/api/tickets/{approving}/approve", json={"commit": "123"})
    assert answer.status_code == 200 and answer.json()["ticket"]["phases"][-1]["by"] == "Sam"
    host.merge_if_at.assert_awaited_once()


def test_approval_refuses_when_the_host_cannot_verify_the_change(desk, approving):
    host = desk.engine.local_host
    host.change_status = AsyncMock(side_effect=GitHubError(503, "service unavailable"))
    host.merge_if_at = AsyncMock()
    answer = desk.http.post(f"/api/tickets/{approving}/approve", json={"commit": "123"})
    assert answer.status_code == 503 and desk.view(approving)["state"] == "checks"
    assert verification.HOST in desk.view(approving)["change"]["verification"]
    host.merge_if_at.assert_not_awaited()


def test_a_merge_during_checks_still_warns_when_the_change_touched_the_floor(desk, approving, monkeypatch):
    with desk.store.write() as conn:
        work.set_state(conn, approving, "checks")
    host = desk.engine.local_host
    host.change_status = AsyncMock(return_value=ChangeStatus("merged", "123", "main", "someone", "abc"))
    host.merge_if_at = AsyncMock()
    monkeypatch.setattr(delivery, "_floor", AsyncMock(return_value=["Pipelines and checks"]))
    look(desk)

    done = desk.view(approving)
    assert done["state"] == "done"
    assert "bypassed" in done["comments"][-1]["body"]
    assert "Pipelines and checks" in done["comments"][-1]["body"]
    host.merge_if_at.assert_not_awaited()


def test_a_merge_while_foreman_reads_checks_never_asks_for_approval(live, host):
    ticket = waiting_on_checks(live)
    commit = ticket["change"]["head_commit"]
    live.engine.local_host.change_status = AsyncMock(
        side_effect=[
            ChangeStatus("open", commit, "main"),
            ChangeStatus("merged", commit, "main", "other", "abc"),
        ]
    )
    look(live)
    done = live.view(ticket["id"])
    assert done["state"] == "done" and "approval" not in [phase["state"] for phase in done["phases"]]
    assert done["after_merge"]["commit"] == "abc" and host.merged == []


def test_new_floor_during_final_host_check_defers_automatic_merge(desk, approving):
    with desk.store.write() as conn:
        work.set_state(conn, approving, "checks")
        change = conn.execute(delivery._WAITING + " AND t.id = ?", (approving,)).fetchone()

    async def stricter(repo, ref):
        with desk.store.write() as conn:
            conn.execute(
                "UPDATE projects SET floor = 'billing/**' WHERE id = (SELECT project_id FROM repos WHERE id = ?)",
                (repo.id,),
            )
        return ChangeStatus("open", "123", "main")

    host = desk.engine.local_host
    host.change_status = stricter
    host.merge_if_at = AsyncMock(return_value="unexpected")
    assert not asyncio.run(delivery._merge(desk.engine, change, "Factory"))
    host.merge_if_at.assert_not_awaited()
    assert desk.view(approving)["state"] == "checks"


# --- when the main branch moved while a change waited -----------------------------------------------


def strict(live, host: Host) -> None:
    """The stand-in host refuses to merge a change that is behind its main branch, as a code host
    does when it asks for changes to be up to date before they merge (or when they conflict)."""
    stand_in = live.engine.local_host

    async def merge_if_at(repo, change, commit):
        host.merged.append(commit)
        behind = subprocess.run(
            ["git", "merge-base", "--is-ancestor", "main", commit], cwd=stand_in.path(repo.host_ref), check=False
        )
        return "c0ffee" if behind.returncode == 0 and host.merge_works else None

    stand_in.merge_if_at = merge_if_at


def to_main(live, project: dict, name: str, text: str, tmp_path) -> None:
    """Another change merges first: a file lands on the main branch of the repository on the code host."""
    clone = tmp_path / f"clone-{secrets.token_hex(3)}"
    who = ["-c", "user.name=Owner", "-c", "user.email=owner@localhost.invalid"]
    subprocess.run(["git", "clone", "-q", str(live.host_repo(project)), str(clone)], check=True)
    (clone / name).write_text(text)
    subprocess.run(["git", "add", "-A"], cwd=clone, check=True)
    subprocess.run(["git", *who, "commit", "-q", "-m", f"Change {name}"], cwd=clone, check=True)
    subprocess.run(["git", "push", "-q", "origin", "HEAD:main"], cwd=clone, check=True)


def on_host(live, project: dict, ref: str) -> str:
    found = subprocess.run(["git", "rev-parse", ref], cwd=live.host_repo(project), capture_output=True, text=True)
    return found.stdout.strip()


def test_a_change_that_only_fell_behind_is_brought_up_to_date_checked_again_and_merged(live, host, tmp_path):
    strict(live, host)
    project = live.project()
    ticket = live.wait(live.ticket(project["id"])["id"], "checks")
    checked = live.view(ticket["id"])["change"]["head_commit"]
    to_main(live, project, "OTHER.md", "Another change merged first.\n", tmp_path)
    main = on_host(live, project, "main")

    look(live)  # the checks passed; the merge is refused, because the change is behind

    updated = live.view(ticket["id"])
    head = updated["change"]["head_commit"]
    assert updated["state"] == "checks" and head != checked and host.merged == [checked]
    assert updated["sessions"][0]["state"] == "parked"  # the session was not ended
    assert on_host(live, project, updated["change"]["branch"]) == head  # sent to the code host
    parents = on_host(live, project, f"{head}^1"), on_host(live, project, f"{head}^2")
    assert parents == (checked, main)  # the agent's commit, with the main branch merged into it
    assert "brought the change up to date" in updated["comments"][-1]["body"]

    look(live)  # its checks are read again, for the new commit, and pass

    done = live.view(ticket["id"])
    assert done["state"] == "done" and host.merged == [checked, head]
    assert [s["state"] for s in done["sessions"]] == ["done"]  # one session, from start to merge
    with live.store.read() as conn:
        row = conn.execute("SELECT main_updates, main_conflicts FROM changes").fetchone()
        assert (row["main_updates"], row["main_conflicts"]) == (1, 0)
        report = reviews.report(conn)
    assert "1 time the main branch moved on and the factory brought it up to date" in report


def test_a_real_conflict_goes_back_to_the_same_session_with_the_files_named(live, host, tmp_path):
    strict(live, host)
    project = live.project()
    ticket = live.wait(live.ticket(project["id"])["id"], "checks")
    checked = live.view(ticket["id"])["change"]["head_commit"]
    to_main(live, project, "FACTORY-DEMO.md", "Another change wrote this file first.\n", tmp_path)
    live.fake.script = steps(  # the agent settles the conflict, keeping its own side, and reports done again
        "git fetch -q origin && git -c user.name=A -c user.email=a@localhost.invalid merge -q -X ours "
        "-m 'Merge main' origin/main && git push -q origin HEAD",
        "factory report --done 'Settled the conflict.'",
    )

    look(live)

    back = live.wait(ticket["id"], "checks")
    woken = live.fake.turns[-1]
    assert "conflicts with it, in:\n- FACTORY-DEMO.md\n" in woken.message and woken.agent_session_id
    assert len(back["sessions"]) == 1  # the same session settled it
    assert any("FACTORY-DEMO.md" in c["body"] and "conflicts" in c["body"] for c in back["comments"])
    assert back["change"]["head_commit"] != checked

    look(live)

    done = live.view(ticket["id"])
    assert done["state"] == "done" and [s["state"] for s in done["sessions"]] == ["done"]
    with live.store.read() as conn:
        row = conn.execute("SELECT main_updates, main_conflicts FROM changes").fetchone()
        assert (row["main_updates"], row["main_conflicts"]) == (0, 1)
        report = reviews.report(conn)
    assert "1 time it conflicted with the main branch and went back to the agent" in report


def approved_then_behind(live, host, tmp_path) -> tuple[dict, str]:
    """A ticket marked for approval, which the owner approves just after another change merged first."""
    strict(live, host)
    project = live.project()
    asked = {"project_id": project["id"], "title": "Add a line", "wanted": "One line.", "start": True, "approval": True}
    ticket = live.wait(live.http.post("/api/tickets", json=asked).json()["ticket"]["id"], "checks")
    look(live)
    seen = live.view(ticket["id"])["change"]["head_commit"]
    to_main(live, project, "OTHER.md", "Another change merged first.\n", tmp_path)
    approved = live.http.post(f"/api/tickets/{ticket['id']}/approve", json={"commit": seen})
    assert approved.status_code == 409 and approved.json()["error"]["code"] == "change_updated"
    assert "approve the new revision" in approved.json()["error"]["message"]
    return ticket, seen


def test_a_clean_update_requires_approval_of_the_new_revision(live, host, tmp_path):
    ticket, seen = approved_then_behind(live, host, tmp_path)
    updated = live.view(ticket["id"])
    head = updated["change"]["head_commit"]
    assert updated["state"] == "checks" and head != seen
    assert "approve the new revision" in updated["comments"][-1]["body"]

    look(live)  # the checks on the commit the factory made pass

    waiting = live.view(ticket["id"])
    assert waiting["state"] == "approval" and host.merged == [seen]
    assert [phase["state"] for phase in waiting["phases"]].count("approval") == 2
    path = f"/api/tickets/{ticket['id']}/approve"
    assert live.http.post(path, json={"commit": seen}).status_code == 409
    assert live.http.post(path, json={"commit": head}).status_code == 200
    done = live.view(ticket["id"])
    assert done["state"] == "done" and host.merged == [seen, head] and len(done["sessions"]) == 1
    assert done["phases"][-1]["by"] not in (None, work.FACTORY)  # merged as the owner's approval


def test_an_approved_change_the_agent_then_pushed_to_needs_approval_again(live, host, tmp_path):
    ticket, seen = approved_then_behind(live, host, tmp_path)
    host.checks = FAILED
    live.fake.script = steps(
        'git pull -q --no-rebase origin "$(git branch --show-current)"',
        "echo fixed >> FACTORY-DEMO.md && git add -A && git -c user.name=A -c user.email=a@localhost.invalid "
        "commit -q -m fix && git push -q origin HEAD",
        "factory report --done 'Fixed it.'",
    )

    look(live)  # the checks on the updated commit fail: the agent fixes them with a commit of its own

    back = live.wait(ticket["id"], "checks")
    host.checks = PASSED
    look(live)

    waiting = live.view(ticket["id"])
    assert waiting["state"] == "approval" and host.merged == [seen]  # the agent's new commit was never seen
    assert waiting["change"]["head_commit"] == back["change"]["head_commit"]


def test_an_approved_change_that_now_touches_more_of_the_floor_asks_again(live, host, tmp_path, monkeypatch):
    ticket, seen = approved_then_behind(live, host, tmp_path)
    monkeypatch.setattr(delivery, "_floor", AsyncMock(return_value=["Pipelines and checks"]))

    look(live)

    waiting = live.view(ticket["id"])
    assert waiting["state"] == "approval" and host.merged == [seen]
    assert "it asks again" in waiting["comments"][-1]["body"]
    assert "Pipelines and checks" in waiting["comments"][-1]["body"]


def test_a_refusal_that_is_neither_behind_nor_a_conflict_says_so(live, host):
    host.merge_works = False
    ticket = waiting_on_checks(live, approval=False)

    look(live)

    stopped = live.view(ticket["id"])
    assert stopped["state"] == "needs_owner"
    assert "up to date with the main branch and has no conflict" in stopped["comments"][-1]["body"]
    assert "up to date" in stopped["sessions"][0]["end_reason"]


def test_a_main_branch_that_keeps_moving_stops_after_three_updates(live, host, tmp_path):
    strict(live, host)
    project = live.project()
    ticket = live.wait(live.ticket(project["id"])["id"], "checks")
    for n in range(delivery.MAX_ROUNDS):
        to_main(live, project, f"OTHER-{n}.md", "Another change merged first.\n", tmp_path)
        look(live)
        assert live.view(ticket["id"])["state"] == "checks"
    to_main(live, project, "OTHER-last.md", "And another.\n", tmp_path)

    look(live)

    stopped = live.view(ticket["id"])
    assert stopped["state"] == "needs_owner" and "moved on 3 times" in stopped["comments"][-1]["body"]


def test_a_session_woken_after_the_factory_updated_its_branch_is_told_to_pull_first(live, host, tmp_path):
    strict(live, host)
    project = live.project()
    ticket = live.wait(live.ticket(project["id"])["id"], "checks")
    to_main(live, project, "OTHER.md", "Another change merged first.\n", tmp_path)
    look(live)  # brought up to date
    updated = live.view(ticket["id"])["change"]
    host.checks = FAILED
    live.fake.script = steps(
        'git pull -q --no-rebase origin "$(git branch --show-current)"',
        "test -f OTHER.md && echo fixed >> FACTORY-DEMO.md && git add -A && git -c user.name=A "
        "-c user.email=a@localhost.invalid commit -q -m fix && git push -q origin HEAD",
        "factory report --done 'Fixed it.'",
    )

    look(live)  # the checks on the new commit fail: the same session is woken

    back = live.wait(ticket["id"], "checks")
    woken = live.fake.turns[-1].message
    assert "tests: failure" in woken and f"git pull --no-rebase origin {updated['branch']}" in woken
    assert len(back["sessions"]) == 1
    assert on_host(live, project, f"{back['change']['head_commit']}^") == updated["head_commit"]


def test_no_named_test_sends_and_keeps_the_same_masked_excerpt(desk, approving, monkeypatch):
    host = desk.engine.local_host
    host.checks = AsyncMock(return_value=FAILED)
    host.checks_ran = AsyncMock(side_effect=GitHubError(503, "second request unavailable"))
    log = "RuntimeError: Event loop is closed\n" + "line\n" * 80 + "749 passed\npassword=example\ncleanup"
    host.check_log = AsyncMock(return_value=log)
    monkeypatch.setattr(images, "trial", AsyncMock(return_value=None))
    with desk.store.write() as conn:
        work.set_state(conn, approving, "checks")
        conn.execute(
            "INSERT INTO sessions (ticket_id, repo_id, account_id, agent, state, branch, started_at) "
            "SELECT id, repo_id, 1, 'fake', 'parked', 'feature', created_at FROM tickets WHERE id = ?", (approving,)
        )
    asyncio.run(delivery.watch(desk.engine, force=True))
    with desk.store.read() as conn:
        report = reviews.report(conn)
        message = conn.execute("SELECT pending_message FROM sessions").fetchone()[0]
    for text in (report, message):
        assert "RuntimeError: Event loop is closed" in text and "749 passed" in text and "cleanup" in text
        assert "password=example" not in text
    assert "tests (failure)" in report and "commit 123" in report


def test_github_close_keeps_the_branch_and_in_progress_checks(desk, approving, monkeypatch):
    host = desk.engine.local_host
    monkeypatch.setattr(host, "kind", "github")
    host.checks = AsyncMock(return_value=RUNNING)
    monkeypatch.setattr(images, "trial", AsyncMock(return_value=None))
    with desk.store.write() as conn:
        work.set_state(conn, approving, "checks")
    asyncio.run(delivery.watch(desk.engine, force=True))
    host.change_status = AsyncMock(return_value=ChangeStatus("closed", "123", "main", "garden[bot]"))
    asyncio.run(delivery.watch(desk.engine, force=True))
    asyncio.run(delivery.watch(desk.engine, force=True))
    words = "Your change was closed on GitHub without merging, by garden[bot]. The branch is kept."
    with desk.store.read() as conn:
        assert tuple(conn.execute("SELECT closed_by, branch, merged_at FROM changes").fetchone()) == (
            "garden[bot]", "feature", None
        )
        report = reviews.report(conn)
    assert [c["body"] for c in desk.view(approving)["comments"]].count(words) == 1
    assert words in report and "commit 123" in report and "tests (no conclusion)" in report


def test_a_closed_pull_request_is_noticed_while_waiting_for_the_owner(desk, approving, monkeypatch):
    host = desk.engine.local_host
    monkeypatch.setattr(host, "kind", "github")
    host.change_status = AsyncMock(return_value=ChangeStatus("closed", "123", "main", "sam"))
    with desk.store.write() as conn:
        work.set_state(conn, approving, "needs_owner")
        conn.execute("UPDATE changes SET host_number = '22'")
    asyncio.run(delivery.watch(desk.engine, force=True))
    asyncio.run(delivery.watch(desk.engine, force=True))
    host.change_status.assert_awaited_once()
    stopped = desk.view(approving)
    assert stopped["state"] == "needs_owner"
    words = "Your change was closed on GitHub without merging, by sam. The branch is kept."
    assert stopped["comments"][-1]["body"] == words


@pytest.fixture
def checking(desk, approving, monkeypatch):
    with desk.store.write() as conn:
        work.set_state(conn, approving, "checks")
        conn.execute("UPDATE tickets SET approval = 1")
        conn.execute("UPDATE changes SET checks_since = '2026-01-01T00:00:00Z'")
    monkeypatch.setattr(delivery, "_floor", AsyncMock(return_value=[]))
    monkeypatch.setattr(images, "trial", AsyncMock(return_value=None))
    monkeypatch.setattr(delivery.gate, "has_workflows", AsyncMock(return_value=False))
    desk.engine.local_host.merge_if_at = AsyncMock(return_value="merged")
    return approving


def test_delayed_checks_cannot_time_out_into_approval(desk, checking):
    host = desk.engine.local_host
    host.checks = AsyncMock(side_effect=[[], [], PASSED, []])
    host.checks_expected = AsyncMock(return_value=True)
    for _ in range(2):
        look(desk)
        ticket = desk.view(checking)
        assert ticket["state"] == "checks" and verification.PENDING in ticket["change"]["verification"]
        assert ticket["builds"][0]["state"] == "running"
    look(desk)
    assert desk.view(checking)["state"] == "approval"
    # Even if the host now reports no configuration, the actual observations rule out absence.
    host.checks_expected.return_value = False
    assert desk.http.post(f"/api/tickets/{checking}/approve", json={"commit": "123"}).status_code == 409
    assert desk.view(checking)["state"] == "checks"
    host.merge_if_at.assert_not_awaited()


def test_empty_with_a_workflow_on_main_never_merges(desk, checking, monkeypatch):
    with desk.store.write() as conn:
        conn.execute("UPDATE tickets SET approval = 0")
    host = desk.engine.local_host
    host.checks = AsyncMock(return_value=[])
    monkeypatch.setattr(delivery.gate, "has_workflows", AsyncMock(side_effect=[False, True]))
    look(desk)
    assert desk.view(checking)["state"] == "checks"
    host.merge_if_at.assert_not_awaited()


@pytest.mark.parametrize("fault", ["unreadable", "old", "invalid", "unknown merge", "missing checks"])
def test_unknown_evidence_retries_then_holds_once_without_host_output(desk, checking, fault, monkeypatch):
    host = desk.engine.local_host
    reason = verification.UNAVAILABLE
    if fault == "unreadable":
        host.checks = AsyncMock(side_effect=GitHubError(503, "raw host output"))
    elif fault == "old":
        host.checks_ran = AsyncMock(return_value=ran(PASSED, "old", "runner"))
        reason = verification.OLD
    elif fault == "invalid":
        host.checks = AsyncMock(return_value=[dict(PASSED[0], conclusion=None)])
    elif fault == "missing checks":
        host.checks = AsyncMock(return_value=[])
        host.checks_expected = AsyncMock(return_value=True)
        reason = verification.PENDING
    else:
        monkeypatch.setattr(verification, "compare", AsyncMock(side_effect=RuntimeError("raw host output")))
        reason = verification.MAIN
    for _ in range(verification.LIMIT - 1):
        look(desk)
        assert desk.view(checking)["state"] == "checks"
    look(desk)
    look(desk)
    ticket = desk.view(checking)
    assert ticket["state"] == "checks" and "Retry verification" in ticket["comments"][-1]["body"]
    assert "Press Start" not in ticket["comments"][-1]["body"]
    assert ticket["change"]["recovery"]["hold"] and not ticket["change"]["can_approve"]
    assert len([c for c in ticket["comments"] if reason in c["body"]]) == 1
    assert ticket["builds"][0]["state"] == "cancelled"
    with desk.store.read() as conn:
        report = reviews.report(conn)
        assert "raw host output" not in report and reason in report
        assert "Unsupported no-check approvals: 0 in 1 check round" in report
        assert conn.execute("SELECT count(*) FROM verifications WHERE attempt > 0").fetchone()[0] == verification.LIMIT
    host.merge_if_at.assert_not_awaited()


def test_verified_absence_is_immediate_and_still_requires_sign_off(desk, checking):
    host = desk.engine.local_host
    host.checks = AsyncMock(return_value=[])
    with desk.store.write() as conn:
        conn.execute("UPDATE changes SET checks_since = ?", (now(),))
    look(desk)
    ticket = desk.view(checking)
    assert ticket["state"] == "approval" and ticket["change"]["verification"] == verification.ABSENT
    host.merge_if_at.assert_not_awaited()
    with desk.store.read() as conn:
        report = reviews.report(conn)
    assert "Unsupported no-check approvals: 0" in report and "3 in 47 rounds" in report
    assert "change 123, main base" in report


def test_conflict_while_approval_waits_is_repaired_and_approved_once(live, host, tmp_path):
    ticket = waiting_on_checks(live)
    key, seen = ticket["id"], ticket["change"]["head_commit"]
    look(live)
    assert live.view(key)["state"] == "approval"
    [project] = live.http.get("/api/projects").json()["projects"]
    to_main(live, project, "FACTORY-DEMO.md", "A competing change.\n", tmp_path)
    live.fake.script = steps(
        "git fetch -q origin && git -c user.name=A -c user.email=a@localhost.invalid merge -q -X ours "
        "-m 'Merge main' origin/main && git push -q origin HEAD",
        "factory report --done 'Resolved.'",
    )
    look(live)
    back = live.wait(key, "checks")
    fresh = back["change"]["head_commit"]
    assert fresh != seen and not back["change"]["checks"] and not back["change"]["verification"]
    assert len(live.fake.turns) == 2 and not host.merged
    host.checks = RUNNING
    look(live)
    assert live.view(key)["state"] == "checks"
    host.checks = PASSED
    look(live)
    look(live)
    assert live.view(key)["state"] == "approval"
    path = f"/api/tickets/{key}/approve"
    assert live.http.post(path, json={"commit": seen}).status_code == 409
    assert live.http.post(path, json={"commit": fresh}).status_code == 200
    assert host.merged == [fresh]
    with live.store.read() as conn:
        report = reviews.report(conn)
        assert "Approvals withdrawn for conflict: 1" in report and "Decision: repair." in report
        assert conn.execute("SELECT main_conflicts FROM changes").fetchone()[0] == 1


def test_a_changed_main_during_the_final_read_defers_approval(desk, checking):
    host = desk.engine.local_host
    host.change_status = AsyncMock(side_effect=[
        ChangeStatus("open", "123", "main", base_commit="base"),
        ChangeStatus("open", "123", "main", base_commit="new"),
    ])
    look(desk)
    ticket = desk.view(checking)
    assert ticket["state"] == "checks" and verification.MAIN in ticket["change"]["verification"]
    host.merge_if_at.assert_not_awaited()


def test_the_report_separates_a_withdrawn_approval_from_real_owner_wait(desk, checking):
    with desk.store.write() as conn:
        work.comment(conn, checking, "factory", "Factory", "This repository has no checks. It waits for your approval.")
        work.set_state(conn, checking, "approval")
        work.set_state(conn, checking, "working", why=verification.CONFLICT)
        change = conn.execute("SELECT * FROM changes").fetchone()
        verification.record(conn, change, "base", verification.CONFLICT, "repair")
        conn.execute("UPDATE changes SET main_conflicts = 1")
        # The fixture has an earlier approval phase. Give that wait 30s and the withdrawn one 120s.
        conn.execute("UPDATE ticket_phases SET at = '2026-12-20T00:00:00Z'")
        conn.execute("UPDATE ticket_phases SET at = '2026-12-20T00:00:30Z' WHERE state = 'checks'")
        conn.execute(
            "UPDATE ticket_phases SET at = '2026-12-20T00:01:00Z' "
            "WHERE id = (SELECT max(id) FROM ticket_phases WHERE state = 'approval')"
        )
        conn.execute("UPDATE ticket_phases SET at = '2026-12-20T00:03:00Z' WHERE state = 'working'")
        work.set_state(conn, checking, "done")
        report = reviews.report(conn)
    assert "Unsupported no-check approvals: 1" in report
    assert "Approvals withdrawn for conflict: 1 (2m excluded from owner wait)" in report
    assert "Time tickets waited on the owner: 30s" in report


def test_a_replaced_revision_cannot_inherit_the_open_request(desk, approving):
    host = desk.engine.local_host
    host.merge_if_at = AsyncMock()
    with desk.store.write() as conn:
        conn.execute("UPDATE changes SET head_commit = 'new'")
    assert not desk.view(approving)["change"]["can_approve"]
    assert desk.http.post(f"/api/tickets/{approving}/approve", json={"commit": "new"}).status_code == 409
    assert desk.view(approving)["state"] == "checks"
    host.merge_if_at.assert_not_awaited()


def test_evidence_follows_agent_push_then_clean_main_update_without_approving_either(live, host, tmp_path):
    strict(live, host)
    project = live.project()
    live.fake.script = steps(
        "echo percentages > list.txt && git add list.txt && git commit -qm 'Progress'",
        "git push -q origin HEAD",
        'factory evidence add list.txt --role verification --state clean --commit "$(git rev-parse HEAD)"',
        "factory change open --title 'Reading list' --body 'Show progress.'",
        "factory report --done 'Progress shown.'",
    )
    asked = dict(project_id=project["id"], title="Reading list", wanted="Show progress", start=True, approval=True)
    key = live.http.post("/api/tickets", json=asked).json()["ticket"]["id"]
    first = live.wait(key, "checks")
    a = first["change"]["head_commit"]
    assert first["evidence"][0]["freshness"]["status"] == "match"
    assert first["evidence"][0]["freshness"]["source"] == a
    host.checks = FAILED
    live.fake.script = steps(
        "echo setup > tests.txt && git add tests.txt && git commit -qm 'Test setup' && git push -q origin HEAD",
        "factory evidence list --review > .git/after-push",
        'factory evidence reuse 1 --target "$(git rev-parse HEAD)" --reason "Only test setup changed."',
        'factory evidence add list.txt --role verification --state clean --commit "$(git rev-parse HEAD)"',
        "factory report --done 'Test setup fixed.'",
    )
    look(live)
    second = live.wait(key, "checks")
    b = second["change"]["head_commit"]
    assert b != a and not second["change"]["can_approve"]
    after_push = (live.fake.turns[-1].workdir / ".git/after-push").read_text()
    assert a in after_push and b in after_push and '"status": "different"' in after_push
    assert [i["freshness"]["status"] for i in second["evidence"]] == ["reused", "match"]
    host.checks = PASSED
    look(live)
    waiting = live.view(key)
    assert waiting["change"]["can_approve"]
    # An attachment arriving during review cannot decide the approval or wake the parked session.
    with live.store.write() as conn:
        evidence.add(conn, tmp_path, {"ticket_id": key, "id": None}, "extra.txt", "Approved", b"Notes")
    still_waiting = live.view(key)
    assert still_waiting["change"] == waiting["change"]
    assert still_waiting["state"] == "approval" and still_waiting["sessions"] == waiting["sessions"]
    assert "freshness" not in still_waiting["evidence"][-1]
    to_main(live, project, "OTHER.md", "An unrelated change.\n", tmp_path)
    approve = f"/api/tickets/{key}/approve"
    assert live.http.post(approve, json={"commit": b}).status_code == 409
    updated = live.view(key)
    c = updated["change"]["head_commit"]
    assert c != b and not updated["change"]["can_approve"]
    assert [i["freshness"]["status"] for i in updated["evidence"][:2]] == ["different", "different"]
    assert all(i["freshness"]["target"] == c for i in updated["evidence"][:2])
    assert updated["evidence"][0]["reuse"][0]["target_commit"] == b
    look(live)
    assert live.http.post(approve, json={"commit": b}).status_code == 409
    assert live.http.post(approve, json={"commit": c}).status_code == 200
    done = live.view(key)
    assert done["state"] == "done" and done["evidence"] == updated["evidence"]
    assert len(live.fake.turns) == 2


@pytest.mark.parametrize("approval", [False, True])
@pytest.mark.parametrize("gap", [False, True])
def test_evidence_does_not_change_delivery_when_checks_change(desk, checking, approval, gap, monkeypatch):
    monkeypatch.setattr(delivery, "_size", AsyncMock(return_value=None))
    with desk.store.write() as conn:
        conn.execute("UPDATE tickets SET approval = ?", (approval,))
        conn.execute("UPDATE changes SET checks_since = ?", (now(),))
        change = conn.execute("SELECT id FROM changes WHERE ticket_id = ?", (checking,)).fetchone()
        evidence.bind_change(conn, checking, 1, change["id"])
        comment = work.comment(conn, checking, "agent", "fake", "Updated.")
        scope = "new-visual" if gap else "non-visual"
        conn.execute("INSERT INTO evidence_scopes VALUES (?, ?, 1, '123', ?, '')", (comment, checking, scope))
    host = desk.engine.local_host
    host.checks_expected = AsyncMock(return_value=True)
    for checks in ([], RUNNING, PASSED):
        host.checks = AsyncMock(return_value=checks)
        look(desk)
        ticket = desk.view(checking)
        assert bool(ticket["evidence_summary"]["gaps"]) == gap
        if checks != PASSED:
            assert ticket["state"] == "checks" and not ticket["change"]["can_approve"]
            host.merge_if_at.assert_not_awaited()
    if approval:
        assert ticket["state"] == "approval" and ticket["change"]["can_approve"]
        host.merge_if_at.assert_not_awaited()
        host.checks = AsyncMock(return_value=[])
        assert desk.http.post(f"/api/tickets/{checking}/approve", json={"commit": "123"}).status_code == 409
        assert desk.view(checking)["state"] == "checks"
        host.merge_if_at.assert_not_awaited()
    else:
        assert ticket["state"] == "done" and not ticket["change"]["can_approve"]
        host.merge_if_at.assert_awaited_once()


def hold(factory, key):
    """An unreachable host through the full automatic retry window."""
    host = factory.engine.local_host
    original = host.change_status
    host.change_status = AsyncMock(side_effect=GitHubError(503, "unavailable"))
    try:
        for _ in range(verification.LIMIT):
            look(factory)
        ticket = factory.view(key)
        assert ticket["state"] == "checks" and not ticket["change"]["can_approve"]
        return {"commit": ticket["change"]["head_commit"], "hold": ticket["change"]["recovery"]["hold"]}
    finally:
        host.change_status = original


def test_retry_after_main_moves_checks_same_head_without_an_agent_then_requires_approval(live, host, tmp_path):
    ticket = waiting_on_checks(live)
    key = ticket["id"]
    look(live)
    change = live.view(key)["change"]
    assert change["can_approve"]
    [project] = live.http.get("/api/projects").json()["projects"]
    to_main(live, project, "another.txt", "A separate change.\n", tmp_path)
    main = on_host(live, project, "main")
    body = hold(live, key)
    assert live.http.post(f"/api/tickets/{key}/approve", json=body).status_code == 409
    assert live.http.post(f"/api/tickets/{key}/start").status_code == 409
    assert live.view(key)["sessions"][0]["state"] == "parked"
    assert [r["kind"] for r in live.http.get("/api/overview").json()["needs_you"]] == ["verification"]
    response = live.http.post(f"/api/tickets/{key}/retry-verification", json=body)
    assert response.status_code == 200
    checked = response.json()["ticket"]
    assert checked["state"] == "approval" and checked["change"]["can_approve"]
    recovery = checked["change"]["recovery"]
    assert recovery["main"] == main and recovery["previous_main"] != main and not recovery["hold"]
    assert change["head_commit"] == checked["change"]["head_commit"] == on_host(live, project, change["branch"])
    assert len(checked["sessions"]) == len(live.fake.turns) == 1 and not host.merged
    assert live.http.post(f"/api/tickets/{key}/approve", json=body).status_code == 200
    assert host.merged == [body["commit"]]


def test_repeated_unknown_stays_held_and_a_delayed_retry_cannot_consume_the_next_hold(desk, checking):
    host = desk.engine.local_host
    body = hold(desk, checking)
    path = f"/api/tickets/{checking}/retry-verification"
    host.checks = AsyncMock(side_effect=GitHubError(503, "unavailable"))
    assert desk.http.post(path, json=body).status_code == 200
    assert desk.http.post(path, json=body).status_code == 409
    for _ in range(verification.LIMIT + 2):
        look(desk)
    assert host.checks.await_count == verification.LIMIT
    again = desk.view(checking)["change"]
    assert not again["can_approve"] and again["recovery"]["hold"] != body["hold"]
    assert desk.http.post(path, json=body).status_code == 409
    assert desk.http.post(path, json=body | {"hold": again["recovery"]["hold"], "commit": "other"}).status_code == 409
    assert desk.http.post(f"/api/tickets/{checking}/approve", json=body).status_code == 409
    with desk.store.read() as conn:
        assert "Holds: 2. Retries requested: 1." in reviews.report(conn)
    host.merge_if_at.assert_not_awaited()


def test_simultaneous_retries_and_poll_share_one_fresh_read_and_still_apply_the_floor(desk, checking, monkeypatch):
    host = desk.engine.local_host
    body = hold(desk, checking)
    with desk.store.write() as conn:
        conn.execute("UPDATE tickets SET approval = 0")
    monkeypatch.setattr(delivery, "_floor", AsyncMock(return_value=["Pipelines and checks"]))

    async def during_read(repo, commit):
        with pytest.raises(Refused) as duplicate:
            await delivery.retry_verification(desk.engine, checking, **body)
        assert duplicate.value.status == 409
        await delivery.watch(desk.engine, force=True)
        return PASSED

    host.checks = AsyncMock(side_effect=during_read)
    asyncio.run(delivery.retry_verification(desk.engine, checking, **body))
    host.checks.assert_awaited_once()
    host.merge_if_at.assert_not_awaited()
    result = desk.view(checking)
    assert result["state"] == "approval" and result["floor"] == ["Pipelines and checks"]


@pytest.mark.parametrize("when", ["before", "during"])
def test_retry_does_not_transfer_an_earlier_pass_to_a_replaced_head(desk, checking, when):
    host = desk.engine.local_host
    body = hold(desk, checking)
    moved = ChangeStatus("open", "new", "main", base_commit="base")
    replies = [moved] if when == "before" else [ChangeStatus("open", "123", "main"), moved]
    host.change_status = AsyncMock(side_effect=replies)
    answer = desk.http.post(f"/api/tickets/{checking}/retry-verification", json=body).json()["ticket"]
    assert answer["state"] == "needs_owner" and not answer["change"]["can_approve"]
    assert answer["change"]["checks"] == [] and "new commit" in answer["change"]["verification"]
    assert not answer["change"]["recovery"]
    host.merge_if_at.assert_not_awaited()


def test_retry_finds_real_conflict_and_returns_to_the_parked_agent(live, host, tmp_path):
    ticket = waiting_on_checks(live)
    key = ticket["id"]
    look(live)
    body = hold(live, key)
    [project] = live.http.get("/api/projects").json()["projects"]
    to_main(live, project, "FACTORY-DEMO.md", "Competing change.\n", tmp_path)
    live.fake.script = steps(
        "git fetch -q origin && git -c user.name=A -c user.email=a@localhost.invalid merge -q -X ours "
        "-m 'Merge main' origin/main && git push -q origin HEAD",
        "factory report --done 'Resolved.'",
    )
    assert live.http.post(f"/api/tickets/{key}/retry-verification", json=body).status_code == 200
    back = live.wait(key, "checks")
    assert len(live.fake.turns) == 2 and len(back["sessions"]) == 1
    assert "FACTORY-DEMO.md" in live.fake.turns[-1].message
    assert back["change"]["head_commit"] != body["commit"] and not back["change"]["can_approve"]
    look(live)
    assert live.view(key)["state"] == "approval" and not host.merged
    with live.store.read() as conn:
        assert "conflict sent for repair" in reviews.report(conn)


def test_run_report_counts_time_across_retries_once_and_identifies_outside_merge(desk, checking):
    body = hold(desk, checking)
    host = desk.engine.local_host
    host.change_status = AsyncMock(return_value=ChangeStatus("merged", "123", "main", "someone", "abc"))
    look(desk)
    assert desk.view(checking)["state"] == "done"
    assert desk.http.post(f"/api/tickets/{checking}/retry-verification", json=body).status_code == 409
    host.merge_if_at.assert_not_awaited()
    with desk.store.write() as conn:
        conn.execute("UPDATE ticket_phases SET at = '2026-12-20T00:00:00Z' WHERE state = 'checks'")
        conn.execute("UPDATE ticket_phases SET at = '2026-12-20T00:05:04Z' WHERE state = 'done'")
        report = reviews.report(conn)
    assert "Outside merges: 1 (approval bypasses: 1)" in report
    assert "Total held: 5m 4s" in report and "Forced starts: 0" in report and "verified 0" in report


def test_run_report_includes_earlier_verification_stop_and_start_wait(desk, checking):
    with desk.store.write() as conn:
        change = conn.execute("SELECT * FROM changes").fetchone()
        verification.record(conn, change, "", verification.MAIN, "stop", verification.LIMIT)
        work.set_state(conn, checking, "needs_owner")
        work.start(conn, checking)
        conn.execute("UPDATE ticket_phases SET at = '2026-12-20T00:00:00Z' WHERE state = 'checks'")
        conn.execute("UPDATE ticket_phases SET at = '2026-12-20T00:04:01Z' WHERE state = 'needs_owner'")
        conn.execute("UPDATE ticket_phases SET at = '2026-12-20T00:16:04Z' WHERE state = 'ready'")
        report = reviews.report(conn)
    assert "Waiting for Start: 12m 3s. Total held: 16m 4s. Forced starts: 1" in report
    assert "1h 57m 47s total held" in report and "New session: queued" in report


def test_retry_stays_bounded_if_main_moves_at_each_final_merge_read(desk, checking):
    host = desk.engine.local_host
    with desk.store.write() as conn:
        conn.execute("UPDATE tickets SET approval = 0")
    body = hold(desk, checking)
    stable = ChangeStatus("open", "123", "main", base_commit="base")
    moved = ChangeStatus("open", "123", "main", base_commit="new")
    host.change_status = AsyncMock(side_effect=[stable, stable, moved] * verification.LIMIT)
    asyncio.run(delivery.retry_verification(desk.engine, checking, **body))
    for _ in range(verification.LIMIT - 1):
        look(desk)
    change = desk.view(checking)["change"]
    assert change["recovery"]["hold"] and change["recovery"]["main"] == "new"
    assert change["checks"] == [] and not change["can_approve"]
    host.merge_if_at.assert_not_awaited()


def test_retry_waits_for_required_checks_before_automatic_merge(desk, checking, monkeypatch):
    host = desk.engine.local_host
    with desk.store.write() as conn:
        conn.execute("UPDATE tickets SET approval = 0")
    monkeypatch.setattr(delivery, "_size", AsyncMock(return_value=None))
    body = hold(desk, checking)
    host.missing_checks = AsyncMock(side_effect=[True, False])
    asyncio.run(delivery.retry_verification(desk.engine, checking, **body))
    assert "Required checks are missing" in desk.view(checking)["change"]["verification"]
    host.merge_if_at.assert_not_awaited()
    look(desk)
    assert desk.view(checking)["state"] == "done"
    host.merge_if_at.assert_awaited_once()


def test_run_report_splits_wait_for_retry_from_checks_without_double_counting(desk, checking):
    body = hold(desk, checking)
    asyncio.run(delivery.retry_verification(desk.engine, checking, **body))
    assert desk.view(checking)["state"] == "approval"
    with desk.store.write() as conn:
        conn.execute("UPDATE ticket_phases SET at = '2026-12-20T10:10:00Z' WHERE state = 'checks'")
        conn.execute("UPDATE verifications SET at = '2026-12-20T10:14:00Z' WHERE decision = 'hold'")
        conn.execute("UPDATE verifications SET at = '2026-12-20T10:15:00Z' WHERE decision = 'resume'")
        conn.execute(
            "UPDATE ticket_phases SET at = '2026-12-20T10:16:00Z' WHERE id = (SELECT max(id) FROM ticket_phases)"
        )
        report = reviews.report(conn)
    assert "Time in Checks: 6m (including 1m waiting for retry)" in report
    assert "Waiting for Start: 0s. Total held: 6m. Forced starts: 0" in report
    assert "verified 1, unresolved 0" in report and "New session: no" in report
