"""Connected machines, jobs, builds, and a `factory.toml` that a repository still has.

The whole path runs for real with the fake agent and development mode's stand-in machine, which is
a folder on this server: the `factory` command packs the working copy, the Engine puts it in the
ticket's folder, runs the command, and brings files back. What reaches a real machine over SSH is
the same scripts behind an `ssh` command line; only that command line is tested here, as
arguments. No connection is ever made.

A machine is used only by the projects the owner opened it to, so each test here says which.
Desktop jobs, the Windows scripts and the lines of a check are in `test_desktop.py`.
"""

import asyncio
import json
import os
import shlex
import shutil
import socket
import subprocess
import time
from pathlib import Path

import pytest

from factory import delivery
from factory.auth import Refused
from factory.engine import Engine
from factory.modules.machines import jobs, machines, reach, runtime
from factory.sessions import NOTHING_REPORTED, REMIND
from factory.store import Store
from factory.store.db import known_migrations

PASSED = [{"name": "tests", "status": "completed", "conclusion": "success", "url": ""}]
FAILED = [{"name": "tests", "status": "completed", "conclusion": "failure", "url": "http://ci.example/1"}]


def stand_in(live, *projects: dict, name: str = "box", **more) -> dict:
    """A stand-in machine: a folder on this server, open to the projects given."""
    machine = {"name": name, "kind": "local", "os": "linux", "offers": ["tool"]} | more
    made = live.http.post("/api/machines", json=machine | {"projects": [project["id"] for project in projects]})
    assert made.status_code == 200, made.text
    return made.json()["machine"]


def root(live, machine: dict) -> Path:
    return live.engine.work_dir / f"machine-{machine['id']}"


def until(what, timeout: float = 30):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        found = what()
        if found:
            return found
        time.sleep(0.05)
    raise AssertionError("it did not happen in time")


def said_in(file: Path) -> str:
    """What a file holds so far; nothing while it is not there yet."""
    return file.read_text() if file.is_file() else ""


def job_builds(live) -> list[dict]:
    return live.http.get("/api/builds?kind=job").json()["builds"]


def commit_to_main(live, project: dict, name: str, text: str, tmp_path: Path) -> None:
    """Put a file on the main branch of the project's repository on the stand-in code host."""
    clone = tmp_path / f"clone-{time.monotonic_ns()}"
    who = ["-c", "user.name=Owner", "-c", "user.email=owner@localhost.invalid"]
    subprocess.run(["git", "clone", "-q", str(live.host_repo(project)), str(clone)], check=True)
    (clone / name).write_text(text)
    subprocess.run(["git", "add", "-A"], cwd=clone, check=True)
    subprocess.run(["git", *who, "commit", "-q", "-m", f"Change {name}"], cwd=clone, check=True)
    subprocess.run(["git", "push", "-q", "origin", "HEAD:main"], cwd=clone, check=True)


def by_ticket(scripts: dict[str, str]):
    """A fake agent that runs one shell command, chosen by the ticket it was started for."""

    async def script(turn, sh):
        command = next(c for key, c in scripts.items() if f"ticket {key}." in turn.message)
        await sh(command)
        return
        yield  # an agent's script is a generator of events; this one has none of its own

    return script


# --- a step, through the whole path --------------------------------------------------------------


def test_a_step_runs_on_a_machine_and_its_output_and_a_result_file_come_back(live):
    from factory.agents.fake import steps

    project = live.project()
    box = stand_in(live, project)
    live.fake.script = steps(
        "echo from-the-copy > input.txt",  # new, and not ignored: it goes along
        "printf 'ignored.txt\\n' > .gitignore && echo no > ignored.txt",  # ignored: it stays behind
        "factory run --on box --get out/result.txt -- "
        "'mkdir -p out && cat input.txt > out/result.txt && echo hello-from-box && test ! -e ignored.txt "
        '&& test ! -e .git && echo "$FACTORY_TICKET of $FACTORY_PROJECT" > ../told.txt\' '
        "> run-output.txt 2> run-said.txt",
        "test \"$(cat out/result.txt)\" = from-the-copy",  # the result file came back into the working copy
        "factory machines > machines.txt",
    )

    stopped = live.wait(live.ticket(project["id"])["id"], "needs_owner")

    # Every step passed: the turn ended only because this script reports nothing.
    assert stopped["sessions"][0]["end_reason"] == NOTHING_REPORTED, live.events(stopped["sessions"][0]["id"])
    workdir = live.fake.turns[0].workdir
    assert (workdir / "run-output.txt").read_text() == "hello-from-box\n"  # the command's output, and only that
    said = (workdir / "run-said.txt").read_text()
    assert "is done" in said and "Brought back from" in said
    assert "box (linux; offers tool): answers; no desktop jobs; 1 job at once" in (workdir / "machines.txt").read_text()
    # The job was told which ticket and project it ran for, so a script kept on the machine can name things by them.
    assert (root(live, box) / "told.txt").read_text() == f"{stopped['key']} of Demo\n"
    # The job is in the ticket's view and in the list of builds, with its log.
    (build,) = stopped["builds"]
    assert (build["kind"], build["state"], build["exit_code"], build["machine"]) == ("job", "done", 0, "box")
    assert build["desktop"] is False
    assert build["key"] == f"J-{build['id']}" and build["gets"] == ["out/result.txt"] and build["seconds"] is not None
    assert [b["id"] for b in job_builds(live)] == [build["id"]]
    assert live.http.get(f"/api/builds/{build['id']}").json()["build"]["log"] == "hello-from-box\n"
    # The ticket has a folder of its own on the machine, made from its id.
    folder = root(live, box) / f"t{stopped['id']}"
    assert (folder / "input.txt").is_file() and not (folder / "ignored.txt").exists()

    # Closing the ticket removes its folder from the machine, as an outgoing write.
    assert live.http.post(f"/api/tickets/{stopped['id']}/close").status_code == 200
    until(lambda: not folder.exists())

    # A removed machine leaves its jobs in the list, with its name.
    assert live.http.delete(f"/api/machines/{box['id']}").status_code == 200
    kept = live.http.get(f"/api/builds/{build['id']}").json()["build"]
    assert (kept["machine"], kept["machine_id"]) == ("box", None)


def test_pipeline_failure_reaches_the_job_without_diagnostics(live):
    from factory.agents.fake import steps

    project = live.project()
    stand_in(live, project)
    live.fake.script = steps(
        "factory run --on box -- '(exit 65) | tail; echo masked' 2> said.txt; test $? -eq 3",
        "factory run --on box -- 'false || echo handled'",
    )
    stopped = live.wait(live.ticket(project["id"])["id"], "needs_owner")
    assert stopped["sessions"][0]["end_reason"] == NOTHING_REPORTED, said_in(live.fake.turns[0].workdir / "said.txt")
    assert [(b["state"], b["exit_code"]) for b in stopped["builds"]] == [("done", 0), ("failed", 65)]


def test_failed_pipeline_keeps_its_exit_and_files_when_diagnostics_pass_and_a_retry_succeeds(live):
    from factory.agents.fake import steps

    project = live.project()
    stand_in(live, project)
    live.fake.script = steps(
        # A stand-in for xcodebuild test | tail, followed by an attachment export.
        "factory run --on box --get evidence.txt --diagnostics 'cat result.txt > evidence.txt' -- "
        "'(echo attachment > result.txt; echo tests-failed; exit 65) | tail; echo misleading-success' "
        "> output.txt 2> said.txt; test $? -eq 3",
        "factory job show $(grep -o 'J-[0-9]*' said.txt | head -1) > show.txt",
        "factory run --on box --diagnostics 'exit 9' -- true 2> retry.txt",
    )
    stopped = live.wait(live.ticket(project["id"])["id"], "needs_owner")
    workdir = live.fake.turns[0].workdir
    assert stopped["sessions"][0]["end_reason"] == NOTHING_REPORTED, said_in(workdir / "said.txt")
    retry, first = stopped["builds"]
    assert (first["state"], first["exit_code"], first["diagnostics_exit_code"]) == ("failed", 65, 0)
    assert (retry["state"], retry["exit_code"], retry["diagnostics_exit_code"]) == ("done", 0, 9)
    assert first["diagnostics"] == "cat result.txt > evidence.txt"
    assert (workdir / "evidence.txt").read_text() == "attachment\n"
    assert "tests-failed" in said_in(workdir / "output.txt")
    assert "misleading-success" not in said_in(workdir / "output.txt")
    assert "Diagnostics exited 0" in said_in(workdir / "said.txt")
    assert "Diagnostics exited 9" in said_in(workdir / "retry.txt")
    shown = said_in(workdir / "show.txt")
    assert "Exit code: 65" in shown and "Diagnostics exited 0" in shown
    assert [b["key"] for b in job_builds(live)] == [retry["key"], first["key"]]


def test_a_second_job_replaces_the_copy_and_keeps_what_the_repository_ignores(live):
    from factory.agents.fake import steps

    project = live.project()
    box = stand_in(live, project)
    live.fake.script = steps(
        "printf 'build/\\n' > .gitignore && echo one > a.txt && echo gone-later > b.txt",
        "factory run --on box -- 'mkdir -p build && echo cached > build/cache.txt' 2> /dev/null",
        "rm b.txt && echo two > a.txt",
        "factory run --on box -- 'cat a.txt build/cache.txt; test ! -e b.txt' > second.txt 2> /dev/null",
    )

    stopped = live.wait(live.ticket(project["id"])["id"], "needs_owner")

    assert stopped["sessions"][0]["end_reason"] == NOTHING_REPORTED, live.events(stopped["sessions"][0]["id"])
    # The changed file was replaced, the deleted one is gone, and the ignored build output stayed.
    assert (live.fake.turns[0].workdir / "second.txt").read_text() == "two\ncached\n"
    assert [b["state"] for b in stopped["builds"]] == ["done", "done"]
    assert (root(live, box) / f"t{stopped['id']}" / "build" / "cache.txt").is_file()


def test_a_job_that_outlasts_one_call_carries_on_and_is_waited_for_by_its_key(live, tmp_path):
    from factory.agents.fake import steps

    project = live.project()
    stand_in(live, project)
    # The job carries on until it is told to end, however long the session's own commands take to start.
    end = tmp_path / "end-the-job"
    job = f"echo early; until [ -e {shlex.quote(str(end))} ]; do sleep 0.1; done; echo late > made.txt; echo late"
    live.fake.script = steps(
        # The call gives up after half a second and says so, with the job's key and its own exit code.
        f"factory run --on box --wait 0.5 -- {shlex.quote(job)} > first.txt 2> said.txt; test $? -eq 75",
        "grep -o 'J-[0-9]*' said.txt | head -1 > key.txt",
        "factory job show $(cat key.txt) > show.txt",
        "factory job wait $(cat key.txt) > rest.txt 2> waited.txt",  # the job carried on; this sees it end
        "factory job get $(cat key.txt) made.txt 2> got.txt && test \"$(cat made.txt)\" = late",
    )

    ticket = live.ticket(project["id"])
    # `factory job wait` prints what the job says from the moment it is called. Once it has said
    # that the job is running, it is following: only then is the job told to end.
    until(lambda: live.fake.turns and "is running on box" in said_in(live.fake.turns[0].workdir / "waited.txt"))
    end.touch()
    stopped = live.wait(ticket["id"], "needs_owner")

    assert stopped["sessions"][0]["end_reason"] == NOTHING_REPORTED, live.events(stopped["sessions"][0]["id"])
    workdir = live.fake.turns[0].workdir
    key = (workdir / "key.txt").read_text().strip()
    assert f"{key} is still running after 0 seconds" in (workdir / "said.txt").read_text()
    assert f"factory job wait {key}" in (workdir / "said.txt").read_text()
    assert (workdir / "first.txt").read_text() == "early\n"
    assert f"{key} is running on box." in (workdir / "show.txt").read_text()
    assert (workdir / "rest.txt").read_text() == "late\n"  # only what came after the first call
    assert f"{key} is done." in (workdir / "waited.txt").read_text()
    assert stopped["builds"][0]["state"] == "done"


def test_two_tickets_take_turns_on_a_locked_machine_and_the_one_waiting_holds_no_slot(live):
    project = live.project()
    box = stand_in(live, project)
    assert box["jobs_at_once"] == 1  # one at a time, unless the owner says more
    assert live.http.post("/api/settings", json={"slots": 2}).status_code == 200
    go = root(live, box) / "go"
    first = live.ticket(project["id"], title="First", start=False)
    second = live.ticket(project["id"], title="Second", start=False)
    third = live.ticket(project["id"], title="Third", start=False)
    live.fake.script = by_ticket(
        {
            first["key"]: "factory run --on box -- "
            "'echo start-1 >> ../order.txt; while [ ! -f ../go ]; do sleep 0.1; done; echo end-1 >> ../order.txt'",
            second["key"]: "factory run --on box -- 'echo start-2 >> ../order.txt; echo end-2 >> ../order.txt'",
            third["key"]: "true",
        }
    )

    def start(ticket: dict) -> None:
        assert live.http.post(f"/api/tickets/{ticket['id']}/start").status_code == 200

    start(first)
    until(lambda: [b["state"] for b in job_builds(live)] == ["running"])
    start(second)
    until(lambda: live.view(second["id"])["sessions"] and live.view(second["id"])["sessions"][0]["job_wait_since"])
    waiting, running = job_builds(live)
    assert (running["state"], waiting["state"]) == ("running", "waiting") and waiting["ticket_id"] == second["id"]

    # Both slots were taken. The second session is only waiting for the machine, so it holds none:
    # a third ticket starts and runs its whole turn while the first job still holds the lock.
    start(third)
    live.wait(third["id"], "needs_owner")
    assert [b["state"] for b in job_builds(live)] == ["waiting", "running"]
    assert live.view(second["id"])["state"] == "working"

    go.write_text("")
    live.wait(first["id"], "needs_owner")
    live.wait(second["id"], "needs_owner")

    # One after the other, in the order they came.
    assert (root(live, box) / "order.txt").read_text().split() == ["start-1", "end-1", "start-2", "end-2"]
    assert [b["state"] for b in job_builds(live)] == ["done", "done"]
    assert live.view(second["id"])["sessions"][0]["job_wait_since"] is None


def test_a_wait_for_a_machine_is_not_counted_toward_the_turns_time_limit(store, tmp_path):
    engine = Engine(store, tmp_path)

    async def turn() -> str:
        try:
            async with asyncio.timeout(0.3) as clock:
                engine.clocks[1] = clock
                engine.wait_began(1)
                await asyncio.sleep(0.6)  # longer than the limit, and the turn is still going
                engine.wait_over(1)
                assert not clock.expired()
                await asyncio.sleep(5)  # working again: what was left of the limit runs out
        except TimeoutError:
            return "stopped only once it was working again"
        return "never stopped"

    assert asyncio.run(turn()) == "stopped only once it was working again"


def test_cancelling_a_running_job_stops_its_command_and_what_it_started(live):
    project = live.project()
    box = stand_in(live, project)
    ticket = live.ticket(project["id"], start=False)
    live.fake.script = by_ticket({ticket["key"]: "factory run --on box -- 'sleep 300 & echo $! > ../pid; wait'"})
    live.http.post(f"/api/tickets/{ticket['id']}/start")
    pid = int(until(lambda: (root(live, box) / "pid").is_file() and (root(live, box) / "pid").read_text().strip()))
    (job,) = job_builds(live)

    cancelled = live.http.post(f"/api/jobs/{job['id']}/cancel")

    assert cancelled.status_code == 200 and cancelled.json()["build"]["state"] == "cancelled"
    assert "Cancelled by Sam" in cancelled.json()["build"]["reason"]

    def gone() -> bool:
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return True
        return False

    until(gone)  # the program the command started is gone too, not only the command
    live.wait(ticket["id"], "needs_owner")  # the agent's `factory run` came back, saying the job was cancelled
    again = live.http.post(f"/api/jobs/{job['id']}/cancel")
    assert again.status_code == 409 and again.json()["error"]["code"] == "job_over"


def test_cancelling_diagnostics_preserves_the_primary_exit(live):
    project = live.project()
    box = stand_in(live, project)
    ticket = live.ticket(project["id"], start=False)
    live.fake.script = by_ticket(
        {ticket["key"]: "factory run --on box --diagnostics 'touch ../collecting; sleep 300' -- 'exit 65'"}
    )
    live.http.post(f"/api/tickets/{ticket['id']}/start")
    until(lambda: (root(live, box) / "collecting").exists())
    (job,) = job_builds(live)
    assert (job["state"], job["exit_code"]) == ("running", 65)
    cancelled = live.http.post(f"/api/jobs/{job['id']}/cancel").json()["build"]
    assert (cancelled["state"], cancelled["exit_code"]) == ("cancelled", 65)
    assert cancelled["diagnostics_exit_code"] is None and "Cancelled by Sam" in cancelled["diagnostics_error"]


# --- refusals ------------------------------------------------------------------------------------


def test_a_job_is_refused_with_exactly_why_and_what_machines_are_open_to_the_project(live):
    from factory.agents.fake import steps

    project = live.project()
    stand_in(live, project)
    stand_in(live, name="hidden", offers=["gpu"])  # there, and not open to this project

    def refusal(command: str) -> str:
        live.fake.script = steps(command)
        stopped = live.wait(live.ticket(project["id"])["id"], "needs_owner")
        return next(e["text"] for e in live.events(stopped["sessions"][-1]["id"]) if e["type"] == "message")

    # A result file must stay inside the ticket's folder. Refused before anything is packed or run.
    assert "inside the ticket's folder" in refusal("factory run --on box --get ../secret.txt -- true")
    assert "inside the ticket's folder" in refusal("factory run --on box --get /etc/hosts -- true")
    assert "Give --diagnostics" in refusal("factory run --on box --diagnostics ' ' -- true")
    there = "The machines open to it are: box (linux; offers tool)."
    assert f"No machine called nope is open to this project. {there}" in refusal("factory run --on nope -- true")
    # A machine that is there and not open to the project is refused in the very same words.
    assert f"No machine called hidden is open to this project. {there}" in refusal("factory run --on hidden -- true")
    said = refusal("factory run --needs gpu -- true")  # what only the hidden machine offers
    assert f"No machine open to this project offers all of: gpu. {there}" in said and "hidden" not in said
    assert "Say where to run it" in refusal("factory run -- true")
    assert "desktop jobs are built for Windows and macOS only" in refusal("factory run --desktop --on box -- true")
    assert job_builds(live) == []  # nothing was queued


def test_a_machine_is_used_and_seen_only_by_the_projects_the_owner_opened_it_to(live):
    from factory.agents.fake import steps

    ours, theirs = live.project("Ours"), live.project("Theirs")
    notes = "The desktop program is under /opt/program.\nLeave the folder shared/ alone."
    box = stand_in(live, ours, name="gamma", notes=notes)
    assert box["projects"] == [ours["id"]] and box["notes"].startswith("The desktop program")
    live.fake.script = steps(
        "factory machines > machines.txt",
        "factory help > help.txt",
        "factory run --on gamma -- true > run.txt 2>&1; echo $? > code.txt",
    )

    def tried(project: dict) -> tuple[str, str, str, str, str]:
        stopped = live.wait(live.ticket(project["id"])["id"], "needs_owner")
        assert stopped["sessions"][0]["end_reason"] == NOTHING_REPORTED, live.events(stopped["sessions"][0]["id"])
        turn = [t for t in live.fake.turns if t.message != REMIND][-1]  # the session's first turn, not its reminder
        read = [(turn.workdir / name).read_text() for name in ("machines.txt", "help.txt", "run.txt", "code.txt")]
        return (turn.message, *read)

    # A session of the project it is open to is told of it, with the owner's notes, and may use it.
    told, listed, helped, ran, code = tried(ours)
    for text in (told, helped):
        assert "- **Connected machines open to this project:**\n  - gamma (linux; offers tool): " in text
        assert "    > The desktop program is under /opt/program.\n    > Leave the folder shared/ alone." in text
    assert "gamma (linux; offers tool)" in listed and "    Leave the folder shared/ alone." in listed
    assert code.strip() == "0"

    # A session of another project is told nothing of it, anywhere, and is refused if it names it.
    told, listed, helped, ran, code = tried(theirs)
    for text in (told, listed, helped):
        assert "gamma" not in text and "/opt/program" not in text
    assert "- **Connected machines open to this project:** none." in told and "No connected machine is open" in listed
    assert code.strip() == "1"
    assert "No machine called gamma is open to this project. No connected machine is open" in ran

    # The owner opens it to both, from the machine's settings.
    opened = live.http.post(f"/api/machines/{box['id']}/settings", json={"projects": [ours["id"], theirs["id"]]})
    assert opened.json()["machine"]["projects"] == sorted([ours["id"], theirs["id"]])
    assert tried(theirs)[4].strip() == "0"
    # A project there is not is refused, and so is fewer than one job at once.
    for wrong in ({"projects": [999]}, {"jobs_at_once": 0}, {"jobs_at_once": 99}, {"notes": "x" * 5000}):
        assert live.http.post(f"/api/machines/{box['id']}/settings", json=wrong).status_code == 400, wrong


def test_a_job_says_where_it_runs_by_a_machines_name_or_by_what_it_offers(store):
    with store.write() as conn:
        conn.execute("INSERT INTO projects (name, created_at) VALUES ('Demo', '2026-01-01T00:00:00Z')")
        for name, system, offers in (("mini", "macos", '["xcode"]'), ("box", "linux", "[]")):
            made = conn.execute(
                "INSERT INTO machines (name, kind, os, offers, created_at) VALUES (?, 'local', ?, ?, ?)",
                (name, system, offers, "2026-01-01T00:00:00Z"),
            )
            conn.execute("INSERT INTO machine_projects (machine_id, project_id) VALUES (?, 1)", (made.lastrowid,))
        # A machine's operating system counts as something it offers.
        assert [m["name"] for m in machines.candidates(conn, 1, None, ["macos", "xcode"])] == ["mini"]
        assert [m["name"] for m in machines.candidates(conn, 1, None, ["linux"])] == ["box"]
        assert [m["name"] for m in machines.candidates(conn, 1, "MINI", None)] == ["mini"]
        with pytest.raises(Refused) as refused:  # neither: nothing says which, now that no file names a need
            machines.candidates(conn, 1, None, None)
        assert refused.value.code == "which_machine" and "mini (macos; offers xcode)" in refused.value.message
        with pytest.raises(Refused) as refused:  # a ticket that belongs to no project has no machine at all
            machines.candidates(conn, None, "mini", None)
        assert refused.value.message == machines.NO_PROJECT


# --- the queue -------------------------------------------------------------------------------------


def test_a_machine_runs_as_many_jobs_at_once_as_it_is_set_and_desktop_jobs_one_at_a_time(store, tmp_path, monkeypatch):
    engine, at = Engine(store, tmp_path), "2026-01-01T00:00:00Z"
    with store.write() as conn:
        conn.execute("INSERT INTO projects (name, created_at) VALUES ('Demo', ?)", (at,))
        conn.execute(
            "INSERT INTO machines (name, kind, os, jobs_at_once, created_at) VALUES ('desk', 'local', 'macos', 3, ?)",
            (at,),
        )
        for ticket in range(1, 7):
            conn.execute(
                "INSERT INTO tickets (id, project_id, key, title, wanted, state, created_by, created_at, updated_at) "
                "VALUES (?, 1, ?, 'A ticket', 'x', 'working', 'Sam', ?, ?)",
                (ticket, f"T-{ticket}", at, at),
            )
        # In the order they arrived: a plain job, two desktop jobs, two plain ones, and a second of ticket 1.
        for ticket, desk in ((1, 0), (2, 1), (3, 1), (4, 0), (5, 0), (1, 0)):
            conn.execute(
                "INSERT INTO builds (kind, ticket_id, state, queued_at, machine_id, machine_name, command, desktop) "
                "VALUES ('job', ?, 'waiting', ?, 1, 'desk', 'true', ?)",
                (ticket, at, desk),
            )

    async def held(engine, job_id) -> None:  # a job that runs until the test ends it
        await asyncio.Event().wait()

    monkeypatch.setattr(jobs, "_run", held)

    def states() -> list[str]:
        with store.read() as conn:
            return [row["state"] for row in conn.execute("SELECT state FROM builds ORDER BY id")]

    def ends(job_id: int) -> None:
        with store.write() as conn:
            jobs._end(conn, job_id, "done")
        jobs.pump(engine)

    async def queue() -> None:
        jobs.pump(engine)
        # Three at once. The second desktop job waits for the first, and a plain one goes ahead of it.
        assert states() == ["running", "running", "waiting", "running", "waiting", "waiting"]
        ends(4)  # a place is free: still not for the desktop job, whose desktop is taken
        assert states() == ["running", "running", "waiting", "done", "running", "waiting"]
        ends(2)  # the desktop is free
        assert states() == ["running", "done", "running", "done", "running", "waiting"]
        ends(5)  # a place is free, and the last job's own ticket still has one running in its folder
        assert states() == ["running", "done", "running", "done", "done", "waiting"]
        ends(1)
        assert states() == ["done", "done", "running", "done", "done", "running"]
        for task in list(runtime(engine).tasks.values()):
            task.cancel()
        await asyncio.sleep(0)

    asyncio.run(queue())


def test_a_result_path_may_not_leave_the_tickets_folder():
    assert jobs.checked_paths(["./out/a.png", "logs/"]) == ["out/a.png", "logs"]
    for path in ("../x", "a/../../x", "/etc/passwd", "~/x", "-rf", "C:\\x", "a\nb", ""):
        with pytest.raises(Refused) as refused:
            jobs.checked_paths([path])
        assert refused.value.code == "bad_path"


# --- the SSH command line (arguments only: no connection is made) -------------------------------


def test_the_ssh_command_uses_only_the_factorys_key_and_the_pinned_host_key():
    remote = reach.remote_command(reach.PUT, "factory-work/t7")
    key, pinned = Path("/data/ssh/id_ed25519"), Path("/data/ssh/kh-3")
    argv = reach.ssh_argv("mac.invalid", 2222, "builder", key, pinned, remote)

    assert argv[0] == "ssh" and argv[-2:] == ["mac.invalid", remote]
    options = {argv[i + 1] for i, word in enumerate(argv) if word == "-o"}
    assert {"BatchMode=yes", "StrictHostKeyChecking=yes", "ConnectTimeout=10"} <= options
    assert {'UserKnownHostsFile="/data/ssh/kh-3"', "GlobalKnownHostsFile=/dev/null", "UpdateHostKeys=no"} <= options
    assert {"IdentitiesOnly=yes", "IdentityAgent=none", "PasswordAuthentication=no"} <= options
    flags = dict(zip(argv[1:-2], argv[2:-1], strict=False))
    assert flags["-F"] == "/dev/null"  # nothing of the Engine user's own SSH setup is read
    assert (flags["-i"], flags["-p"], flags["-l"]) == ("/data/ssh/id_ed25519", "2222", "builder")


def test_what_runs_on_a_machine_is_a_fixed_script_and_a_folder_made_from_the_tickets_id():
    where = ("mac.invalid", 22, "builder", Path("/k"), Path("/kh"))
    there = reach.Reach("mac", "ssh", "factory-work", "sh -l", False, *where, system="macos")
    folder = there.folder(7)
    assert folder == "factory-work/t7"

    for script in (reach.PUT, reach.RUN, reach.STOP, reach.GET, reach.REMOVE):
        argv, env = there.call(script, folder)
        # The machine's shell is handed one line: sh, the script whole, and the folder as "$1".
        assert shlex.split(argv[-1]) == ["sh", "-c", script.replace("{sh}", "sh -l"), "sh", folder]
        assert env == {"PATH": env["PATH"]}  # no agent socket, nothing of the Engine's environment
    # A job's command and the names of result files never reach a command line: they go on standard input.
    assert "cat > .factory-job.sh" in reach.RUN and "-T -" in reach.GET
    # So do the ticket's key and the project's name, which the job finds in its environment.
    assert "read -r FACTORY_TICKET && IFS= read -r FACTORY_PROJECT && " in reach.RUN
    assert "export FACTORY_TICKET FACTORY_PROJECT" in reach.RUN
    # A check is a plain command that any shell takes, a Windows one included.
    assert there.call(reach.CHECK)[0][-1] == "echo factory-ok"
    for bad in ("t7; rm -rf /", "a b", "$(x)", "'x'"):
        with pytest.raises(ValueError):
            reach.remote_command(reach.REMOVE, bad)


def test_a_machine_registered_wrongly_is_refused_and_a_stand_in_can_be_checked(desk):
    def refused(**fields) -> str:
        answer = desk.http.post("/api/machines", json={"name": "mac", "os": "macos", "host": "h", "user": "u"} | fields)
        assert answer.status_code == 400, answer.text
        return answer.json()["error"]["message"]

    assert "`host`" in refused(host="-oProxyCommand=x")  # never an option to ssh
    assert "`user`" in refused(user="a b")
    assert "`folder`" in refused(folder="../elsewhere")
    # Wherever the folder is described, it is said where it lies.
    assert "inside the machine user's home folder, unless it starts with /" in refused(folder="a b")
    assert "On this machine's system a full path starts with /" in refused(folder="C:\\work")
    assert "a full path starts with a drive, such as C:/factory-work" in refused(os="windows", folder="/srv/work")
    windows = {"name": "win", "os": "windows", "host": "h", "user": "u", "folder": "C:\\factory\\work"}
    assert desk.http.post("/api/machines", json=windows).json()["machine"]["folder"] == "C:/factory/work"
    assert "`offers`" in refused(offers=["Xcode"])
    assert "`os`" in refused(os="beos")
    # A stand-in machine exists only in development mode, and this factory is in it.
    box = stand_in(desk)
    assert box["ok"] is None and box["checks"] == [] and box["projects"] == []  # never checked, and open to no project
    assert (box["desktop"]["supported"], box["desktop"]["ok"]) == (False, None) and "Windows and macOS only" in str(box)
    checked = desk.http.post(f"/api/machines/{box['id']}/check").json()["machine"]
    assert checked["ok"] is True and checked["checked_at"]
    # A Linux machine is checked for two things, and nothing about a desktop.
    assert [(line["key"], line["ok"]) for line in checked["checks"]] == [("ssh", True), ("tools", True)]


def test_the_factory_has_one_key_of_its_own_and_a_machine_that_does_not_answer_says_why(desk):
    shown = desk.http.get("/api/machines/key").json()

    assert shown["public_key"].startswith("ssh-ed25519 ") and shown["fingerprint"].startswith("SHA256:")
    assert shown["authorized_keys_line"] == f"restrict {shown['public_key']}"
    assert desk.http.get("/api/machines/key").json() == shown  # made once, then kept
    # What sets a Windows machine up: the snippet turns its OpenSSH server on, to start with Windows, and adds
    # the key where that server reads it; signing in by itself is left to the owner, and said beside it.
    snippet, manual = shown["windows_setup"]["snippet"], shown["windows_setup"]["manual"]
    assert f"$line = '{shown['authorized_keys_line']}'" in snippet
    assert "Set-Service -Name sshd -StartupType Automatic" in snippet and "Start-Service sshd" in snippet
    assert "ssh\\administrators_authorized_keys" in snippet and ".ssh\\authorized_keys" in snippet
    assert "/inheritance:r" in snippet and "sign that user in by itself" in manual[0] and len(manual) >= 3
    key = runtime(desk.engine).ssh_dir / "id_ed25519"
    assert key.stat().st_mode & 0o777 == 0o600 and runtime(desk.engine).ssh_dir.stat().st_mode & 0o777 == 0o700

    # Nothing listens on this port of this very computer, so no host key can be read and pinned.
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    nobody = {"name": "nobody", "os": "linux", "host": "127.0.0.1", "port": port, "user": "builder"}
    machine = desk.http.post("/api/machines", json=nobody).json()["machine"]
    checked = desk.http.post(f"/api/machines/{machine['id']}/check").json()["machine"]

    assert checked["ok"] is False and checked["checked_at"] and checked["host_key_fingerprints"] == []
    assert f"No host key could be read from 127.0.0.1 port {port}" in checked["message"]


# --- after a restart -----------------------------------------------------------------------------


@pytest.mark.parametrize("code", [None, 0, 65])
def test_after_a_restart_a_running_job_keeps_any_primary_result_and_a_waiting_one_keeps_its_place(desk, code):
    project = desk.project()
    box = stand_in(desk, project)
    ticket = desk.ticket(project["id"], start=False)
    with desk.store.write() as conn:
        for state in ("running", "waiting"):
            conn.execute(
                "INSERT INTO builds (kind, ticket_id, state, queued_at, machine_id, machine_name, command) "
                "VALUES ('job', ?, ?, '2026-01-01T00:00:00Z', ?, 'box', 'true')",
                (ticket["id"], state, box["id"]),
            )
        if code is not None:
            conn.execute("UPDATE builds SET exit_code = ?, diagnostics = 'collect' WHERE state = 'running'", (code,))
        jobs.restarted(conn)
        # No loop runs at this desk, so the waiting job's turn never comes: this is what a restart did.
        kept = [row["state"] for row in conn.execute("SELECT state FROM builds WHERE kind = 'job' ORDER BY id")]

    _, running = job_builds(desk)
    assert running["exit_code"] == code
    if code is None:
        assert running["reason"] == jobs.RESTARTED and running["diagnostics_error"] is None
    else:
        assert running["reason"] == ("" if code == 0 else "The command exited 65.")
        assert running["diagnostics_error"] == jobs.RESTARTED
    assert kept == ["done" if code == 0 else "failed", "waiting"]


def test_the_twelfth_migration_opens_each_machine_to_everything_and_turns_the_switch_into_a_number(tmp_path):
    earlier = tmp_path / "migrations"
    earlier.mkdir()
    for number, file in known_migrations():
        if number <= 11:
            shutil.copy(file, earlier / file.name)
    store = Store(tmp_path / "factory.db")
    assert store.migrate(earlier) == 11
    at = "2026-12-20T09:00:00Z"
    with store.write() as conn:
        for name, ideas in (("Shop", 0), ("Blog", 0), ("Ideas", 1)):
            conn.execute("INSERT INTO apps (name, ideas, created_at) VALUES (?, ?, ?)", (name, ideas, at))
        for name, one in (("locked", 1), ("open", 0)):
            conn.execute(
                "INSERT INTO machines (name, kind, os, one_at_a_time, created_at) VALUES (?, 'local', 'linux', ?, ?)",
                (name, one, at),
            )
        conn.execute(
            "INSERT INTO tickets (id, app_id, key, title, wanted, state, created_by, created_at, updated_at) "
            "VALUES (1, 1, 'T-1', 'A ticket', 'x', 'done', 'Sam', ?, ?)",
            (at, at),
        )
        conn.execute(
            "INSERT INTO builds (kind, ticket_id, state, queued_at, machine_id, machine_name) "
            "VALUES ('job', 1, 'done', ?, 1, 'locked')",
            (at,),
        )

    assert store.migrate() == known_migrations()[-1][0]

    with store.write() as conn:
        # Nothing changes for an install that had machines: each is open to everything it could be then,
        # which are the projects of today, and to nothing that is not one.
        opened = conn.execute(
            "SELECT machine_id, project_id FROM machine_projects ORDER BY machine_id, project_id"
        ).fetchall()
        assert [tuple(row) for row in opened] == [(1, 1), (1, 2), (2, 1), (2, 2)]
        kept = {row["name"]: dict(row) for row in conn.execute("SELECT * FROM machines")}
        assert "one_at_a_time" not in kept["locked"]
        assert (kept["locked"]["jobs_at_once"], kept["open"]["jobs_at_once"]) == (1, 4)  # one at a time, or no limit
        new = kept["open"]
        assert (new["notes"], json.loads(new["checks"]), new["screenshot_at"]) == ("", [], None)
        assert conn.execute("SELECT desktop FROM builds").fetchone()["desktop"] == 0
        # A machine added from now on is open to no project until the owner chooses.
        conn.execute("INSERT INTO machines (name, kind, os, created_at) VALUES ('new', 'local', 'linux', ?)", (at,))
        assert machines.open_to(conn, 1) == [row for row in machines.open_to(conn, 1) if row["name"] != "new"]
        assert [row["name"] for row in machines.open_to(conn, 2)] == ["locked", "open"]
        assert conn.execute("SELECT jobs_at_once FROM machines WHERE name = 'new'").fetchone()[0] == 1


# --- a `factory.toml` left in a repository ---------------------------------------------------------


def test_a_factory_toml_left_in_a_repository_is_ignored_and_the_projects_own_floor_holds(live, tmp_path):
    host = live.engine.local_host
    host.merges, merged = True, []

    async def checks(repo, commit):
        return PASSED

    async def merge_if_at(repo, change, commit):
        merged.append(commit)
        return "c0ffee"

    host.checks, host.merge_if_at = checks, merge_if_at
    project = live.project()
    assert set(project) == {"id", "name", "floor", "repos"}  # nothing of a file's settings, needs or faults
    # What the file once meant: a floor pattern, and a fault that held every change. Neither is read now.
    commit_to_main(live, project, "factory.toml", 'floor = ["FACTORY-DEMO.md"]\nsetup = 3\n', tmp_path)

    # The built-in script changes FACTORY-DEMO.md. The Engine's own loop may look at the checks before this
    # test does, or at the same moment: either way one commit is merged.
    ticket = live.wait(live.ticket(project["id"])["id"], "checks", "done")
    asyncio.run(delivery.watch(live.engine, force=True))

    done = live.wait(ticket["id"], "done")
    assert done["floor"] == [] and len(set(merged)) == 1
    assert "factory.toml" not in live.fake.turns[0].message  # and a session is told nothing of it

    # The patterns the owner adds for the project in the Console are the project's own floor.
    kept = live.http.post(f"/api/projects/{project['id']}/settings", json={"floor": "FACTORY-DEMO.md"})
    assert kept.json()["project"]["floor"] == "FACTORY-DEMO.md"
    other = live.wait(live.ticket(project["id"], title="Another")["id"], "checks", "approval")
    asyncio.run(delivery.watch(live.engine, force=True))

    held = live.wait(other["id"], "approval")
    assert held["floor"] == ["This project's own floor"] and len(set(merged)) == 1


# --- runs of a project's checks ----------------------------------------------------------------------


def test_each_commit_watched_is_a_checks_run_with_what_failed(live):
    host = live.engine.local_host
    host.merges, answers = True, {"checks": FAILED}

    async def checks(repo, commit):
        return answers["checks"]

    async def merge_if_at(repo, change, commit):
        return "c0ffee"

    host.checks, host.merge_if_at = checks, merge_if_at
    project = live.project()

    ticket = live.wait(live.ticket(project["id"])["id"], "checks")

    (run,) = live.view(ticket["id"])["builds"]  # recorded when the Engine started watching
    first_commit = live.view(ticket["id"])["change"]["head_commit"]
    assert (run["kind"], run["state"], run["head_commit"], run["key"]) == ("checks", "running", first_commit, None)

    asyncio.run(delivery.watch(live.engine, force=True))  # they failed: the agent is sent back
    answers["checks"] = PASSED
    until(lambda: len(live.view(ticket["id"])["builds"]) == 2)  # its new push is a new run
    live.wait(ticket["id"], "checks")
    asyncio.run(delivery.watch(live.engine, force=True))

    done = live.wait(ticket["id"], "done")
    second, first = done["builds"]
    assert (first["state"], first["head_commit"]) == ("failed", first_commit)
    assert first["failed"] == [{"name": "tests", "conclusion": "failure", "url": "http://ci.example/1"}]
    assert first["ended_at"] and first["seconds"] is not None
    assert (second["state"], second["head_commit"]) == ("done", done["change"]["head_commit"])
    assert second["head_commit"] != first_commit
    listed = live.http.get(f"/api/builds?kind=checks&project_id={project['id']}").json()
    assert [b["id"] for b in listed["builds"]] == [second["id"], first["id"]] and listed["next_before"] is None
    paged = live.http.get("/api/builds?limit=1").json()
    assert [b["id"] for b in paged["builds"]] == [second["id"]] and paged["next_before"] == second["id"]


@pytest.mark.parametrize("code,cancelled", [(65, True), (65, False), (0, False)])
def test_interrupted_cleanup_preserves_command_result(desk, code, cancelled):
    from unittest.mock import Mock

    ticket = desk.ticket(desk.project()["id"], start=False)
    with desk.store.write() as conn:
        job_id = conn.execute(
            "INSERT INTO builds (kind, state, queued_at, command, diagnostics, ticket_id, exit_code) "
            "VALUES ('job', 'running', 'then', 'test', 'collect', ?, ?)", (ticket["id"], code)
        ).lastrowid
    if cancelled:
        runtime(desk.engine).job_cancels[job_id] = "Stopped by owner"
    jobs._over(desk.engine, job_id, Mock(cancelled=lambda: True))
    with desk.store.read() as conn:
        row = conn.execute("SELECT * FROM builds WHERE id=?", (job_id,)).fetchone()
        assert row["exit_code"] == code
        assert row["state"] == ("cancelled" if cancelled else "failed" if code else "done")
        assert row["diagnostics_error"]
