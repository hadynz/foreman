"""A ticket written in the Console becomes a change, with a real Engine and the fake agent.

The fake agent calls no model, but everything else is real: the session's working copy is cloned
through the push gate, it runs git and the `factory` command, and the Engine forwards its branch.
"""

import asyncio
import subprocess
import threading
import time

import pytest

from factory import drafts, sessions, work
from factory.agents.base import Ended, Message, Usage, Used
from factory.agents.fake import USAGE, steps
from factory.auth import Refused
from factory.engine import MOST_CUT_OFF_IN_A_ROW, RESTARTED_AGAIN, Engine
from factory.modules.reviews import reviews
from factory.sessions import NOTHING_REPORTED

OPEN = "factory change open --title 'A change' --body 'What changed.'"
WORK = ("echo hello > hello.txt", "git add -A", "git commit -q -m hello", "git push -q origin HEAD")


def host_git(live, project: dict, *args: str) -> str:
    done = subprocess.run(["git", *args], cwd=live.host_repo(project), capture_output=True, text=True)
    return done.stdout.strip()


def test_a_ticket_becomes_a_change(live):
    project = live.project()

    ticket = live.wait(live.ticket(project["id"])["id"], "done", "needs_owner")

    assert ticket["state"] == "done", ticket["comments"]
    session = ticket["sessions"][0]
    assert session["state"] == "done" and session["branch"] == f"factory/{ticket['id']}-add-a-line"
    # The branch reached the code host, with the agent's commit on it, made as the factory.
    assert "FACTORY-DEMO.md" in host_git(live, project, "ls-tree", "--name-only", session["branch"])
    assert host_git(live, project, "log", "-1", "--format=%an", session["branch"]) == "Factory"
    assert "FACTORY-DEMO.md" not in host_git(live, project, "ls-tree", "--name-only", "main")
    # The change is recorded, at the commit that was pushed.
    change = ticket["change"]
    assert change["branch"] == session["branch"] and "## Evidence" in change["body"]
    assert change["head_commit"] == host_git(live, project, "rev-parse", session["branch"])
    # The agent's report is on the ticket, and its turn is recorded as typed events.
    assert [c["who"] for c in ticket["comments"]] == ["agent"]
    kinds = [e["type"] for e in live.events(session["id"])]
    assert kinds[0] == "started" and kinds[-1] == "ended" and "tool" in kinds and "message" in kinds
    assert live.events(session["id"])[-1]["reason"] == "completed"


def test_the_agent_asks_and_the_owners_answer_resumes_the_same_session(live):
    project = live.project()
    ticket = live.ticket(project["id"], wanted="Add one line, but first ask me a question.")

    waiting = live.wait(ticket["id"], "needs_owner", "done")

    assert waiting["state"] == "needs_owner"
    assert waiting["sessions"][0]["state"] == "needs_owner" and "shall I go ahead" in waiting["sessions"][0]["question"]
    assert waiting["comments"][-1]["who"] == "agent"

    answered = live.http.post(f"/api/tickets/{ticket['id']}/comments", json={"body": "Yes, go ahead."})
    assert answered.status_code == 200
    done = live.wait(ticket["id"], "done")

    assert len(done["sessions"]) == 1  # the same session carried on; no second one was made
    assert [c["who"] for c in done["comments"]] == ["agent", "owner", "agent"]
    second_turn = live.fake.turns[-1]
    assert second_turn.agent_session_id is not None and "Yes, go ahead." in second_turn.message


def test_a_turn_that_reports_nothing_fails_and_start_tries_again_on_the_same_branch(live):
    project = live.project()
    live.fake.script = steps(*WORK)  # pushes, but opens no change and reports nothing

    stopped = live.wait(live.ticket(project["id"])["id"], "needs_owner")

    assert stopped["sessions"][0]["state"] == "failed" and stopped["sessions"][0]["end_reason"] == NOTHING_REPORTED
    assert stopped["comments"][-1]["who"] == "factory" and "Press Start to try again" in stopped["comments"][-1]["body"]

    live.fake.script = steps("test -f hello.txt", OPEN, "factory report --done 'Opened it.'")
    assert live.http.post(f"/api/tickets/{stopped['id']}/start").status_code == 200
    done = live.wait(stopped["id"], "done")

    first, second = done["sessions"]
    assert second["state"] == "done" and second["branch"] == first["branch"]  # it found the earlier work


def test_a_turn_that_reports_nothing_is_reminded_once_and_the_same_session_carries_on(live):
    project = live.project()
    live.fake.script = steps(*WORK)  # pushes, but opens no change and reports nothing

    async def reminded(turn, sh):
        await sh(OPEN)
        await sh("factory report --done 'Opened it.'")
        return
        yield

    live.fake.reminded = reminded
    done = live.wait(live.ticket(project["id"])["id"], "done")

    assert len(done["sessions"]) == 1 and done["sessions"][0]["state"] == "done"
    first, second = live.fake.turns
    assert second.message == sessions.REMIND and second.agent_session_id is not None  # the same conversation
    assert [c["who"] for c in done["comments"]] == ["agent"]  # a reminder is not put to the owner


def test_after_two_sessions_stop_without_a_report_the_ticket_waits_on_the_owner_and_no_third_starts(live):
    project = live.project()

    async def says_why(turn, sh):
        yield Message("The owner only asked a question, so I answered it here.")

    live.fake.script = says_why  # each turn says something, and never reports or asks; nor does the reminded one
    ticket = live.ticket(project["id"])

    # The first session is reminded once, then stops, and its last words are on the ticket.
    stopped = live.wait(ticket["id"], "needs_owner")
    assert [s["state"] for s in stopped["sessions"]] == ["failed"] and len(live.fake.turns) == 2
    assert stopped["sessions"][0]["end_reason"] == NOTHING_REPORTED
    comment = stopped["comments"][-1]
    assert comment["who"] == "factory" and "Press Start to try again" in comment["body"]
    assert "reminded it once" in comment["body"]
    assert "> The owner only asked a question, so I answered it here." in comment["body"]

    # The second, started by the owner, is reminded too, and then waits on the owner.
    assert live.http.post(f"/api/tickets/{ticket['id']}/start").status_code == 200
    waiting = live.wait(ticket["id"], "needs_owner", timeout=30)
    until = time.monotonic() + 30
    while time.monotonic() < until and waiting["sessions"][-1]["state"] != "needs_owner":
        waiting = live.view(ticket["id"])
    assert [s["state"] for s in waiting["sessions"]] == ["failed", "needs_owner"] and len(live.fake.turns) == 4
    asked = waiting["sessions"][-1]["question"]
    assert asked.startswith(sessions.STOPPED_AGAIN) and "> The owner only asked a question" in asked
    assert waiting["comments"][-1] == waiting["comments"][-1] | {"who": "factory", "body": asked}

    # Start makes no third session; the owner's reply carries the second on.
    refused = live.http.post(f"/api/tickets/{ticket['id']}/start")
    assert refused.json()["error"]["code"] == "waiting_for_answer"
    live.fake.script = steps("factory report 'Here is why.'", "factory ask 'Shall I close it?'")
    live.http.post(f"/api/tickets/{ticket['id']}/comments", json={"body": "Ask me before you stop."})
    answered = live.wait(ticket["id"], "needs_owner")
    while time.monotonic() < until and answered["sessions"][-1]["question"] != "Shall I close it?":
        answered = live.view(ticket["id"])
    assert len(answered["sessions"]) == 2 and answered["sessions"][-1]["question"] == "Shall I close it?"
    assert "Ask me before you stop." in live.fake.turns[-1].message

    # The run review counts the turns that ended this way, and quotes what was said.
    from factory.modules.reviews import reviews  # noqa: PLC0415

    with live.engine.store.read() as conn:
        report = reviews.report(conn)
    assert "- Turns that ended without asking a question or reporting the work done: 4 " in report
    # Each first turn said why; each reminded turn said nothing.
    assert report.count("Its last message: The owner only asked a question, so I answered it here.") == 2
    assert report.count("Its last message: nothing") == 2


def test_what_a_stopped_session_last_said_is_quoted_from_before_and_after_its_reminder():
    assert sessions._quoted("Why it moved.", "Understood.") == (
        "Its last message before the reminder:\n\n> Why it moved.\n\nAnd after it:\n\n> Understood."
    )
    assert sessions._quoted("Two\n\nlines.", "") == "Its last message:\n\n> Two\n>\n> lines."
    assert sessions._quoted("", "") == "It said nothing in this session."
    assert sessions._quoted("x" * 3000, "").endswith("x …") and len(sessions._quoted("x" * 3000, "")) < 2100


def test_the_factory_command_refuses_with_what_would_pass(live):
    project = live.project()

    def refusal(*commands: str) -> str:
        live.fake.script = steps(*commands)
        stopped = live.wait(live.ticket(project["id"])["id"], "needs_owner")
        return next(e["text"] for e in live.events(stopped["sessions"][-1]["id"]) if e["type"] == "message")

    assert "has not been pushed" in refusal(OPEN)
    assert "git push origin HEAD" in refusal(OPEN)
    assert "no commit beyond main" in refusal("git push -q origin HEAD", OPEN)
    assert "before its change is open" in refusal(*WORK, "factory report --done 'Done.'")
    assert "needs words" in refusal("factory ask ''")


def test_a_session_cannot_push_to_main(live):
    project = live.project()
    before = host_git(live, project, "rev-parse", "main")
    live.fake.script = steps(*WORK[:3], "git push -q origin HEAD:main")

    stopped = live.wait(live.ticket(project["id"])["id"], "needs_owner")

    said = " ".join(e.get("text", "") for e in live.events(stopped["sessions"][0]["id"]))
    assert "refused refs/heads/main" in said
    assert host_git(live, project, "rev-parse", "main") == before


def test_a_session_gets_a_clean_environment_and_no_code_host_credential(live):
    project = live.project()
    live.fake.script = steps("env > env.txt", "git remote -v > remotes.txt", "cat .git/config > config.txt")

    stopped = live.wait(live.ticket(project["id"])["id"], "needs_owner")

    turn = live.fake.turns[0]
    names = {line.split("=", 1)[0] for line in (turn.workdir / "env.txt").read_text().splitlines()}
    assert names - {"PWD", "SHLVL", "_", "OLDPWD"} == set(turn.env)
    assert "A_SECRET_OF_THE_ENGINE" not in names
    # The only remote is the push gate, and the code host's own address appears nowhere.
    remotes = (turn.workdir / "remotes.txt").read_text()
    assert f"{live.base}/gate/" in remotes and str(live.host_repo(project)) not in remotes
    assert str(live.host_repo(project)) not in (turn.workdir / "config.txt").read_text()
    assert stopped["sessions"][0]["state"] == "failed"


def test_a_turns_key_stops_working_when_the_turn_ends(live):
    project = live.project()
    live.wait(live.ticket(project["id"])["id"], "done")
    key = live.fake.turns[0].env["FACTORY_SESSION_KEY"]

    answer = live.http.get("/session-api/ticket", headers={"Authorization": f"Bearer {key}"})

    assert answer.status_code == 401
    assert sessions.for_key(live.store, key) is None


def test_one_slot_means_one_session_works_at_a_time(live):
    project = live.project()

    seen = threading.Event()  # the test has seen what it came for: a turn may end

    async def slow(turn, sh):
        yield Message("Working slowly.")
        while not seen.is_set():
            await asyncio.sleep(0.02)
        yield Ended("failed", "stopped by the test")

    live.fake.script = slow
    first, second = live.ticket(project["id"], title="First"), live.ticket(project["id"], title="Second")

    live.wait(first["id"], "working")  # it works until told to stop, so the other is looked at while it does
    time.sleep(0.3)  # long enough for the scheduler to have started the other one too, if it were going to
    assert (live.view(first["id"])["state"], live.view(second["id"])["state"]) == ("working", "ready")

    seen.set()
    live.wait(second["id"], "needs_owner")
    assert live.view(first["id"])["state"] == "needs_owner"


def test_an_agent_program_that_breaks_is_reported_on_the_ticket(live):
    project = live.project()

    async def breaks(turn, sh):
        yield Message("About to break.")
        raise RuntimeError("the program crashed")

    live.fake.script = breaks

    stopped = live.wait(live.ticket(project["id"])["id"], "needs_owner")

    assert "the program crashed" in stopped["sessions"][0]["end_reason"]
    assert "the program crashed" in stopped["comments"][-1]["body"]


def _working(desk, ticket_id: int, project: dict, **more) -> int:
    """A session the Engine was running when it stopped: what a restart finds."""
    with desk.store.write() as conn:
        account = conn.execute("SELECT id FROM accounts WHERE agent = 'fake'").fetchone()["id"]
        conn.execute("UPDATE tickets SET state = 'working' WHERE id = ?", (ticket_id,))
        fields = {"ticket_id": ticket_id, "repo_id": project["repos"][0]["id"], "account_id": account,
                  "agent": "fake", "state": "working", "branch": "factory/x", "key_hash": "a-hash",
                  "started_at": "2026-01-01T00:00:00Z", **more}  # fmt: skip
        names, marks = ", ".join(fields), ", ".join("?" * len(fields))
        return conn.execute(f"INSERT INTO sessions ({names}) VALUES ({marks})", tuple(fields.values())).lastrowid


def _turns(desk, session_id: int, *ends: str | None) -> None:
    with desk.store.write() as conn:
        for n, end in enumerate(ends, 1):
            conn.execute(
                "INSERT INTO turns (session_id, n, message, started_at, ended_at, end_reason) "
                "VALUES (?, ?, 'Go.', ?, ?, ?)",
                (session_id, n, "2026-01-01T00:00:00Z", end and "2026-01-01T00:01:00Z", end or ""),
            )


def test_a_restart_carries_on_every_session_that_was_working(desk):
    project = desk.project()
    titles = ("Cut twice", "Not begun", "Asked")
    tickets = [desk.ticket(project["id"], title=title, start=False)["id"] for title in titles]
    # Cut off once already, and now again: before, a second restart stopped it and waited for Start.
    twice = _working(desk, tickets[0], project, agent_session_id="agent-1", workdir="/w/s1", restarts=1)
    _turns(desk, twice, "restart", None)
    # Cut off before its first turn began: no working copy, and no thread of the agent's to pick up.
    not_begun = _working(desk, tickets[1], project)
    # Cut off as it was about to give the agent the owner's answer.
    answered = _working(desk, tickets[2], project, agent_session_id="agent-3", workdir="/w/s3", pending_message="Blue.")
    _turns(desk, answered, "needs_owner")

    Engine(desk.store, desk.engine.data_dir, desk.engine.url, dev=True).prepare()  # what a restart does first

    with desk.store.read() as conn:
        rows = {r["id"]: r for r in conn.execute("SELECT * FROM sessions")}
        cut = conn.execute("SELECT end_reason, ended_at FROM turns WHERE session_id = ? AND n = 2", (twice,)).fetchone()
    assert [rows[s]["state"] for s in (twice, not_begun, answered)] == ["queued"] * 3
    assert [rows[s]["restarts"] for s in (twice, not_begun, answered)] == [2, 1, 1]
    assert rows[twice]["pending_message"] == sessions.RESTARTED and rows[twice]["key_hash"] is None
    assert rows[answered]["pending_message"] == "Blue."  # the answer still reaches the agent
    assert cut["end_reason"] == "restart" and cut["ended_at"]
    for ticket in tickets:
        after = desk.view(ticket)
        assert after["state"] == "working"
        assert not any("Press Start" in c["body"] for c in after["comments"])


def test_a_session_cut_off_by_restart_after_restart_with_nothing_between_is_stopped(desk):
    project = desk.project()
    ticket = desk.ticket(project["id"], start=False)
    session = _working(desk, ticket["id"], project, agent_session_id="agent-1", workdir="/w/s1")
    _turns(desk, session, "completed", *["restart"] * (MOST_CUT_OFF_IN_A_ROW - 1), None)

    Engine(desk.store, desk.engine.data_dir, desk.engine.url, dev=True).prepare()

    after = desk.view(ticket["id"])
    assert after["state"] == "needs_owner"
    assert after["sessions"][0]["state"] == "failed" and after["sessions"][0]["end_reason"] == RESTARTED_AGAIN
    assert RESTARTED_AGAIN in after["comments"][-1]["body"]


def test_a_session_the_engine_stops_twice_carries_on_by_itself_and_keeps_what_its_cut_off_turns_used(live):
    """What happened to T-49: the Engine restarted twice under one session. It carries on each time,
    with no Start pressed, and the turns cut off keep the tokens they had used."""
    project = live.project()
    used = Usage(input_tokens=5000, output_tokens=40, cached_tokens=4000)

    async def cut_off_twice(turn, sh):
        if len(live.fake.turns) <= 2:  # the Engine stops in the middle of each of the first two turns
            yield Message("Working.")
            yield Used(used)
            await asyncio.Event().wait()
        async for event in steps(*WORK, OPEN, "factory report --done 'Opened it.'")(turn, sh):
            yield event

    live.fake.script = cut_off_twice
    ticket = live.ticket(project["id"])
    for n in (1, 2):
        session = _restart_in_turn(live, ticket["id"], n)

    done = live.wait(ticket["id"], "done")

    assert [s["id"] for s in done["sessions"]] == [session]
    assert not any("Press Start" in c["body"] for c in done["comments"])
    assert sessions.RESTARTED in live.fake.turns[1].message and sessions.RESTARTED in live.fake.turns[2].message
    with live.store.read() as conn:
        turns = conn.execute(
            "SELECT end_reason, input_tokens, output_tokens, cached_tokens, cost_usd FROM turns ORDER BY n"
        ).fetchall()
        restarts = conn.execute("SELECT restarts FROM sessions").fetchone()[0]
        report = reviews.report(conn)
    cut = (used.input_tokens, used.output_tokens, used.cached_tokens, None)
    assert [tuple(t) for t in turns] == [
        ("restart", *cut),
        ("restart", *cut),
        ("done", USAGE.input_tokens, USAGE.output_tokens, USAGE.cached_tokens, USAGE.cost_usd),
    ]
    assert restarts == 2
    assert "Turns cut off by a restart of the factory: 2" in report
    assert (
        "cost reported: $0.01, for 1 of its 3 turns; cut off by a restart of the factory before a cost came: 2, "
        "its tokens up to then counted"
    ) in report
    assert "not reported for the rest" not in report


def _restart_in_turn(live, ticket_id: int, n: int) -> int:
    """Wait for turn `n` of the ticket's session to have reported what it used, then do to it what a
    restart of the Engine does: the running turn is ended where it stands, and the Engine starts again."""
    deadline = time.monotonic() + 30
    while True:
        with live.store.read() as conn:
            row = conn.execute(
                "SELECT s.id FROM turns u JOIN sessions s ON s.id = u.session_id "
                "WHERE s.ticket_id = ? AND u.n = ? AND u.input_tokens IS NOT NULL",
                (ticket_id, n),
            ).fetchone()
        if row:
            break
        assert time.monotonic() < deadline, live.view(ticket_id)
        time.sleep(0.02)
    task = live.engine.tasks[row["id"]]
    task.get_loop().call_soon_threadsafe(task.cancel)  # as the Engine's own shutdown does
    while not task.done():
        time.sleep(0.02)
    live.engine.prepare()  # what the Engine does first when it starts again
    task.get_loop().call_soon_threadsafe(live.engine.poke)
    return row["id"]


# --- after the merge: other work, choices, and a follow-up that needs no change ---------------------


def draft(title: str, *more: str) -> tuple[str, ...]:
    file = f"factory ticket draft --title '{title}' --wanted-file ../wanted.txt"
    return ("echo 'Say what is wanted.' > ../wanted.txt", file, *more)


def shipped(live, project: dict) -> dict:
    """A ticket that is done, its change open on the stand-in host, which is as far as a change goes there."""
    live.fake.script = steps(*WORK, OPEN, "factory report --done 'Opened it.'")
    return live.wait(live.ticket(project["id"])["id"], "done")


def leave(live, ticket_id: int, *options: str) -> int:
    with live.store.write() as conn:
        return work.add_choice(conn, ticket_id, "The checks need a tool. Make it a ticket?", list(options))


def test_an_agent_files_other_work_as_a_draft_of_the_same_project(live):
    project = live.project()
    live.fake.script = steps(
        *draft("Install the missing tool", "factory ticket show > ../shown.txt"),
        *WORK, OPEN, "factory report --done 'Opened it, and filed another ticket.'",
    )  # fmt: skip

    done = live.wait(live.ticket(project["id"])["id"], "done", "needs_owner")

    assert done["state"] == "done", live.events(done["sessions"][0]["id"])
    [child] = done["children"]
    filed = live.view(child["id"])
    assert (filed["title"], filed["state"], filed["project"]) == ("Install the missing tool", "draft", "Demo")
    assert filed["parent"]["id"] == done["id"] and filed["sessions"] == []  # nothing starts it but the owner
    # The agent sees what is open already, so that it does not file it again.
    shown = (live.fake.turns[0].workdir.parent / "shown.txt").read_text()
    assert f"- {filed['key']} (draft): Install the missing tool" in shown and f"- {done['key']} " not in shown


@pytest.mark.module(name="reviews")
def test_a_draft_a_session_filed_says_which_session_and_ticket_filed_it(live):
    project = live.project()
    live.fake.script = steps(
        *draft("Install the missing tool", "true"),
        *WORK, OPEN, "factory report --done 'Opened it, and filed another ticket.'",
    )  # fmt: skip
    done = live.wait(live.ticket(project["id"])["id"], "done", "needs_owner")
    [child] = done["children"]
    by = f"session {done['sessions'][0]['id']} of {done['key']}"
    with live.store.read() as conn:
        [move] = conn.execute("SELECT state, by FROM ticket_phases WHERE ticket_id = ?", (child["id"],)).fetchall()
        report = reviews.report(conn)
    assert (move["state"], move["by"]) == ("draft", by)
    assert f"- Filed from {done['key']}, by {by}" in report
    assert f"(moved by {by})" in report


def test_one_ticket_files_at_most_ten_drafts(live):
    ticket = shipped(live, live.project())
    with live.store.read() as conn:
        session = conn.execute("SELECT * FROM sessions WHERE ticket_id = ?", (ticket["id"],)).fetchone()
    for n in range(drafts.MOST_SUGGESTIONS):
        sessions.draft_ticket(live.store, session, f"Work {n}", "Wanted.", "", [])
    with pytest.raises(Refused) as refused:
        sessions.draft_ticket(live.store, session, "One more", "Wanted.", "", [])
    assert refused.value.code == "too_many"


def test_a_follow_up_that_needs_no_change_files_its_ticket_and_is_done_again(live):
    ticket = shipped(live, live.project())
    choice = leave(live, ticket["id"], "Make it a ticket", "Leave it")
    live.fake.script = steps(*draft("Install the missing tool"), "factory report --done 'Filed it.'")

    assert live.http.post(f"/api/choices/{choice}", json={"answer": "Make it a ticket"}).status_code == 200
    deadline = time.monotonic() + 30
    while len((after := live.view(ticket["id"]))["sessions"]) < 2 or after["state"] not in ("done", "needs_owner"):
        assert time.monotonic() < deadline, after
        time.sleep(0.05)

    assert after["state"] == "done" and after["sessions"][-1]["state"] == "done", after["comments"]
    assert [child["title"] for child in after["children"]] == ["Install the missing tool"]
    assert after["change"]["branch"] == ticket["change"]["branch"]  # no second change was made
    assert after["comments"][-1]["body"] == "Filed it."


def test_a_follow_up_with_pushed_work_is_not_done_before_its_change_is_open(live):
    ticket = shipped(live, live.project())
    again = ("echo more > more.txt", "git add -A", "git commit -q -m more", "git push -q origin HEAD")
    live.fake.script = steps(*again, "factory report --done 'Done.'")

    live.http.post(f"/api/tickets/{ticket['id']}/follow-up", json={"body": "Add more."})
    stopped = live.wait(ticket["id"], "needs_owner")

    said = [event["text"] for event in live.events(stopped["sessions"][-1]["id"]) if event["type"] == "message"]
    assert "before its change is open" in said[0]


def test_leaving_a_choice_as_it_is_starts_no_agent(live):
    ticket = shipped(live, live.project())
    turns = len(live.fake.turns)
    choice = leave(live, ticket["id"], "Make it a ticket", "Leave it")

    settled = live.http.post(f"/api/choices/{choice}", json={"answer": "Leave it"}).json()["ticket"]

    assert (settled["state"], settled["round"]) == ("done", 1)
    assert settled["comments"][-1]["body"].endswith("I choose: Leave it")
    time.sleep(0.5)  # the Engine has looked for work since
    assert live.view(ticket["id"])["state"] == "done" and len(live.fake.turns) == turns
