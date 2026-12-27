"""Desktop jobs, jobs on Windows, and the lines of a check.

On macOS we build the app in a temporary home without launching it. For remote machines
these tests check what the Engine composes
(the scripts, and the command lines they travel in) and what it decides, against a stand-in for
a machine that answers each script as a real one would. Whether the scripts do on a real machine
what they are written to do is not tested here.
"""

import asyncio
import base64
import io
import os
import plistlib
import shlex
import string
import subprocess
import sys
import tarfile
from dataclasses import dataclass, field
from pathlib import Path

import pytest

from factory.auth import Refused
from factory.modules.machines import desktop, jobs, mac_capture, machines, reach
from factory.sessions import NOTHING_REPORTED

SCRIPTS = {
    value: name
    for module in (desktop, reach)
    for name, value in vars(module).items()
    if name.isupper() and isinstance(value, str)
}
PICTURE = desktop.placeholder(4, 4)


@dataclass(frozen=True)
class There(reach.Reach):
    """A stand-in for a machine reached over SSH. It runs nothing: it answers each script with
    what the test gave it, and remembers what it was asked."""

    answers: dict = field(default_factory=dict)  # a script's name -> (exit code, what it said), or a list of them
    ran: list = field(default_factory=list)  # the name of each script run, in order
    values: list = field(default_factory=list)  # what was filled into each
    sent: dict = field(default_factory=dict)  # the files put on it: name -> bytes

    def _answer(self, name: str, default: tuple) -> tuple:
        answer = self.answers.get(name, default)
        if isinstance(answer, list):  # one a time it is asked; the last one from then on
            answer = answer.pop(0) if len(answer) > 1 else answer[0]
        return answer

    def _last(self, ending: str) -> bytes:
        """The small script last put on it to run once inside the desktop session."""
        found = [data for file, data in self.sent.items() if "once" in file and file.endswith(ending)]
        return found[-1] if found else b""

    async def ask(self, command):
        self.ran.append("CHECK")
        return self._answer("CHECK", (0, "factory-ok"))

    async def say(self, script, folder=None, *, stdin=None, on_output=None, apart=False, **values):
        name = SCRIPTS[script]
        self.ran.append(name)
        self.values.append(values)
        if isinstance(stdin, bytes) and stdin[257:262] == b"ustar":  # a tar archive of small files
            with tarfile.open(fileobj=io.BytesIO(stdin)) as tar:
                self.sent.update({member.name: tar.extractfile(member).read() for member in tar})
        code, said = self._answer(name, (0, ""))
        if name == "AGENT_ONCE" and "AGENT_ONCE" not in self.answers:  # what the small script made
            said = PICTURE if b"Foreman Desktop.app" in self._last(".sh") else b"Aqua\n"
        if on_output is None:
            return code, said
        if apart and code:
            return code, said
        on_output(said if isinstance(said, bytes) else said.encode())
        return code, ""

    async def send(self, files, folder):
        self.ran.append("send")
        self.sent.update({name: Path(local).read_bytes() for local, name in files})
        return self._answer("send", (0, ""))

    async def bring(self, name, folder, into, remove):
        self.ran.append("bring")
        made = PICTURE if b"CopyFromScreen" in self._last(".ps1") else b"session 2 interactive True\r\n"
        Path(into).write_bytes(made)
        return self._answer("bring", (0, ""))


def windows(tmp_path, **answers) -> There:
    where = ("win.invalid", 22, "builder", Path("/k"), Path("/kh"))
    more = {"system": "windows", "scratch": tmp_path, "answers": answers}
    return There("win", "ssh", "factory-work", "sh -l", False, *where, **more)


def mac(**answers) -> There:
    where = ("mac.invalid", 22, "builder", Path("/k"), Path("/kh"))
    return There("mac", "ssh", "factory-work", "sh -l", False, *where, system="macos", answers=answers)


def decoded(remote: str) -> str:
    """The PowerShell script inside the one line handed to a Windows machine."""
    assert remote.startswith(reach.POWERSHELL)
    return base64.b64decode(remote.removeprefix(reach.POWERSHELL)).decode("utf-16-le")


ABOUT = {"ticket": "T-7", "project": "Sam's \"project\"; rm -rf /"}  # a project's name is whatever the owner typed


# --- what is composed ----------------------------------------------------------------------------


def test_a_powershell_script_travels_encoded_whatever_the_machines_default_shell_is(tmp_path):
    there = windows(tmp_path)
    argv, env = there.powershell(reach.PS_PUT, "factory-work/t7")

    remote = argv[-1]
    # PowerShell is named outright, and what follows holds nothing `cmd` or PowerShell would read as its own.
    assert remote.startswith("powershell.exe -NoProfile -NonInteractive ") and " -EncodedCommand " in remote
    assert set(remote.removeprefix(reach.POWERSHELL)) <= set(string.ascii_letters + string.digits + "+/=")
    script = decoded(remote)
    assert "$d = 'factory-work/t7'" in script and "Join-Path $env:USERPROFILE $d" in script  # inside the home folder
    assert "System32\\tar.exe" in script and "{folder}" not in script  # the `tar` Windows ships
    assert env == {"PATH": env["PATH"]}
    # Every script fits the one command line a `cmd` takes, with the longest values there can be.
    longest = {"task": "factory-job-999999999", "file": ".factory-once-0123456789ab.ps1", "after": 2**40}
    longest |= {"name": ".factory-once-0123456789ab", "wait": 25, "keep": ",".join(["factory-job-99999999"] * 20)}
    longest |= {"token": "0" * 12, "ticket": reach.encoded("T" * 200), "project": reach.encoded("A" * 200)}
    for name, script in [*vars(reach).items(), *vars(desktop).items()]:
        files = ("PS_WRAPPER", "PS_RUNNER", "PS_HOLD", "PS_CAPTURE", "PS_ONCE_WRAPPER", "PS_PROOF", "PS_PICTURE")
        if name.startswith("PS_") and name not in files:  # those travel as files, and may be any length
            filled = reach.fill(script, folder="C:/" + "a" * 80 + "/t999999999", **longest)
            assert len(reach.powershell_command(filled)) < 8100, name
    with pytest.raises(ValueError):
        reach.powershell_command("x" * 3000)
    # Only names the Engine made are ever written into a script.
    for bad in ("x'; Remove-Item C:\\ -Recurse; '", "$(x)", "a`b", 'a"b'):
        with pytest.raises(ValueError):
            reach.fill(reach.PS_GET, token=bad)
    with pytest.raises(ValueError):
        there.powershell(reach.PS_PUT, "t7'; x")


def test_files_reach_a_windows_machine_over_sftp_with_the_same_key_and_pinned_host_key():
    key, pinned = Path("/data/ssh/id_ed25519"), Path("/data/ssh/kh-3")
    argv = reach.sftp_argv("win.invalid", 2222, "builder", key, pinned)

    assert argv[0] == "sftp" and argv[-3:] == ["-b", "-", "win.invalid"]  # told what to do on standard input
    options = {argv[i + 1] for i, word in enumerate(argv) if word == "-o"}
    assert {"BatchMode=yes", "StrictHostKeyChecking=yes", "IdentitiesOnly=yes", "IdentityAgent=none"} <= options
    assert {'UserKnownHostsFile="/data/ssh/kh-3"', "GlobalKnownHostsFile=/dev/null", "User=builder"} <= options
    flags = dict(zip(argv[1:], argv[2:], strict=False))
    assert (flags["-F"], flags["-i"], flags["-P"]) == ("/dev/null", "/data/ssh/id_ed25519", "2222")
    assert reach.sftp_argv("fe80::1", 22, "u", key, pinned)[-1] == "[fe80::1]"
    # Inside the home folder, each part of the folder is made first; a full path keeps its drive.
    assert reach.sftp_put([(Path("/x/a b.tar"), ".factory-copy.tar")], "factory-work/t7") == (
        '-mkdir "factory-work"\n-mkdir "factory-work/t7"\nput "/x/a b.tar" "factory-work/t7/.factory-copy.tar"\n'
    )
    told = reach.sftp_put([(Path("/x/c.tar"), "c.tar")], "C:/work/t7")
    assert told == '-mkdir "/C:/work"\n-mkdir "/C:/work/t7"\nput "/x/c.tar" "/C:/work/t7/c.tar"\n'
    assert reach.sftp_get("r.tar", "C:/work/t7", Path("/x/r.tar"), ["r.tar"]) == (
        'get "/C:/work/t7/r.tar" "/x/r.tar"\n-rm "/C:/work/t7/r.tar"\n'
    )
    with pytest.raises(ValueError):
        reach.sftp_put([], 'x" "y')


def test_a_plain_job_on_windows_takes_the_same_five_steps(tmp_path):
    there, folder, got = windows(tmp_path, PS_RUN=(4, "built\n"), PS_GET=(0, "factory-size 12")), "factory-work/t7", []
    archive = tmp_path / "copy.tar"
    archive.write_bytes(b"a working copy")

    async def steps() -> int:
        await reach.put(there, folder, archive)
        code = await reach.start(there, folder, "msbuild\nexit $LASTEXITCODE", ABOUT, got.append)
        await reach.stop(there, folder)
        await reach.fetch(there, folder, ["out/report.txt"], tmp_path / "result.tar", 100)
        await reach.remove(there, folder)
        return code

    assert asyncio.run(steps()) == 4 and got == [b"built\n"]  # the script's exit code and its output
    # Copy: the archive over SFTP, then unpacked. Run: the command as a script file, then run. Fetch: the
    # names as a file, the archive made there and its size said, then brought back.
    assert there.ran == ["send", "PS_PUT", "send", "PS_RUN", "PS_STOP", "send", "PS_GET", "bring", "PS_REMOVE"]
    assert there.sent[".factory-copy.tar"] == b"a working copy"
    # The command is a PowerShell script, marked so that it is read as UTF-8. It never reaches a command line.
    assert there.sent[".factory-job.ps1"] == b"\xef\xbb\xbfmsbuild\nexit $LASTEXITCODE\r\n"
    told = next(values for values in there.values if "project" in values)
    assert base64.b64decode(told["project"]).decode() == ABOUT["project"] and base64.b64decode(told["ticket"]) == b"T-7"
    assert "$env:FACTORY_TICKET = " in reach.PS_RUN and "$env:FACTORY_PROJECT = " in reach.PS_RUN
    assert next(data for name, data in there.sent.items() if name.startswith(".factory-get-")) == b"out/report.txt\n"
    # Stopping ends the whole tree under the PowerShell that ran the job.
    assert "taskkill /PID $p /T /F" in reach.PS_STOP

    async def too_much() -> None:
        await reach.fetch(there, folder, ["out"], tmp_path / "result.tar", 11)

    with pytest.raises(reach.TooLarge):  # said before anything is fetched
        asyncio.run(too_much())
    assert there.ran[-2:] == ["PS_GET", "PS_REMOVE"]


def test_a_desktop_job_on_windows_is_a_scheduled_task_made_for_that_job(tmp_path, monkeypatch):
    monkeypatch.setattr(desktop, "PAUSE", 0)
    there = windows(tmp_path, PS_TASK_START=(0, "factory-started"), PS_FOLLOW=(0, b"\xef\xbb\xbftesting\n"))
    there.answers["PS_FINISH"] = (0, "factory-exit 3")
    got: list[bytes] = []

    code = asyncio.run(desktop.run(there, "factory-work/t7", 12, "Start-Process program", ABOUT, got.append))

    assert code == 3 and got == [b"testing\n"]  # the mark some PowerShells start their output with is left out
    assert there.ran == ["send", "PS_TASK_START", "PS_FOLLOW", "PS_FINISH"]
    assert {"task": "factory-job-12", "file": ".factory-desktop.ps1", "keep": ""} in there.values
    # The task runs as the signed-in user, in their own session, and is started at once. A task that an
    # earlier job left behind is told by its name, and cleared first.
    start = desktop.PS_TASK_START
    assert "-LogonType Interactive" in start and "Start-ScheduledTask -TaskName '{task}'" in start
    assert "Get-ScheduledTask -TaskName 'factory-job-*'" in start and "Unregister-ScheduledTask" in start
    assert start.index("Unregister-ScheduledTask") < start.index("Register-ScheduledTask -TaskName")
    # The wrapper sends all output to a log file and writes the exit code to another. It asks the script
    # nothing, and holds what the script starts so that it ends when the job does.
    wrapper = there.sent[".factory-desktop.ps1"].decode("utf-8-sig")
    assert "-File .factory-desktop-run.ps1 > .factory-desktop.log 2>&1 < NUL" in wrapper
    assert "Set-Content -LiteralPath .factory-desktop.exit -Value $code" in wrapper
    assert "JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE" in wrapper and wrapper.index("Hold()") < wrapper.index("cmd.exe")
    # What runs the command gives it `desktop_screenshot <path>`, and ends with the script's exit code.
    runner = there.sent[".factory-desktop-run.ps1"].decode("utf-8-sig")
    assert "function desktop_screenshot([string]$Path)" in runner and "CopyFromScreen" in runner
    assert runner.endswith('& (Join-Path $PSScriptRoot ".factory-job.ps1")\nexit $LASTEXITCODE\n\r\n')
    # A task still waiting to start counts as running, however long the job then says nothing.
    assert "$t.State -eq 'Queued'" in desktop.PS_FOLLOW and "$t.State -eq 'Queued'" in desktop.PS_FINISH
    assert reach.encoded(ABOUT["project"]) in wrapper and "rm -rf" not in wrapper  # a name is data, never code
    assert there.sent[".factory-job.ps1"].endswith(b"Start-Process program\r\n")
    # On the exit code the task is removed. Stopping ends the script's whole tree, and then the task.
    assert "Unregister-ScheduledTask -TaskName '{task}'" in desktop.PS_FINISH
    assert "taskkill /PID $p /T /F" in desktop.PS_TASK_STOP and "Stop-ScheduledTask" in desktop.PS_TASK_STOP
    asyncio.run(desktop.stop(there, "factory-work/t7", 12))
    assert there.ran[-1] == "PS_TASK_STOP" and there.values[-1] == {"task": "factory-job-12"}


def test_a_desktop_job_on_a_mac_is_a_launch_agent_in_the_users_gui_session(monkeypatch):
    monkeypatch.setattr(desktop, "PAUSE", 0)
    there = mac(AGENT_START=(0, "factory-started"), AGENT_FOLLOW=(0, "testing\n"), AGENT_FINISH=(0, "factory-exit 0"))
    got: list[bytes] = []

    code = asyncio.run(desktop.run(there, "factory-work/t7", 12, "open -a Program", ABOUT, got.append))

    assert code == 0 and got == [b"testing\n"] and there.ran == ["AGENT_START", "AGENT_FOLLOW", "AGENT_FINISH"]
    assert there.values[0] == {"label": "factory.job.12"} and there.values[1] == {"after": 1}  # from the first byte
    # The agent's definition: a label of the job's own, the wrapper as its program, the desktop session only.
    agent = plistlib.loads(there.sent[".factory-desktop.plist"])
    assert agent["Label"] == "factory.job.12" and agent["ProgramArguments"] == ["/bin/sh", ".factory-desktop.sh"]
    assert agent["LimitLoadToSessionType"] == "Aqua" and agent["RunAtLoad"] is False
    # It is bootstrapped into the user's GUI domain, kicked off, and booted out when the job is over.
    start = desktop.AGENT_START
    assert 'launchctl bootstrap gui/$U "$PWD/.factory-desktop.plist"' in start
    assert "launchctl kickstart gui/$U/{label}" in start and 'plutil -replace WorkingDirectory -string "$PWD"' in start
    assert "launchctl bootout gui/$U/{label}" in desktop.AGENT_FINISH and "launchctl bootout" in desktop.AGENT_STOP
    wrapper = there.sent[".factory-desktop.sh"].decode()
    assert "sh -l .factory-desktop-run.sh > .factory-desktop.log 2>&1 < /dev/null" in wrapper
    assert "> .factory-desktop.exit" in wrapper
    # What runs the command gives it `desktop_screenshot <path>`, under the same name as on Windows.
    runner = there.sent[".factory-desktop-run.sh"].decode()
    assert runner.startswith("desktop_screenshot() {") and runner.endswith(". ./.factory-job.sh\n")
    assert "Foreman Desktop.app" in runner and "osacompile" not in runner and "screencapture" not in runner
    told = shlex.split(wrapper.splitlines()[0])  # the ticket's key and the project's name, quoted whole
    assert told == ["export", "FACTORY_TICKET=T-7", f"FACTORY_PROJECT={ABOUT['project']}"]
    assert there.sent[".factory-job.sh"] == b"open -a Program\n"
    for name, script in vars(desktop).items():  # each travels whole through whatever shell the user has
        if name.startswith("AGENT_"):
            assert "'" not in script and "\n" not in script, name


# --- what is decided -----------------------------------------------------------------------------


def test_a_machine_that_restarts_under_a_desktop_job_fails_it_and_a_cut_connection_does_not(tmp_path, monkeypatch):
    monkeypatch.setattr(desktop, "PAUSE", 0)
    started = {"PS_TASK_START": (0, "factory-started")}

    def run(there: There) -> tuple[int, bytes]:
        got: list[bytes] = []
        code = asyncio.run(desktop.run(there, "factory-work/t7", 12, "x", ABOUT, got.append))
        return code, b"".join(got)

    # The connection is cut while the job runs on: it is found still running, and its log is picked up
    # from the byte it had reached.
    cut = windows(tmp_path, **started, PS_FOLLOW=[(255, "one\n"), (0, "two\n")])
    cut.answers["PS_FINISH"] = [(0, "factory-running"), (0, "factory-exit 0")]
    assert run(cut) == (0, b"one\ntwo\n")
    assert [v["after"] for v in cut.values if "after" in v] == [0, 4]
    # A job that says nothing for a long time is only followed: nothing gives up on it.
    quiet = windows(tmp_path, **started, PS_FOLLOW=[(255, "")] * 30 + [(0, "done\n")])
    quiet.answers["PS_FINISH"] = [(0, "factory-running")] * 30 + [(0, "factory-exit 0")]
    assert run(quiet) == (0, b"done\n")

    # The machine restarted: the task is not running, and it left no exit code.
    gone = windows(tmp_path, **started, PS_FINISH=(0, "factory-gone"))
    with pytest.raises(reach.Trouble) as trouble:
        run(gone)
    assert "left no exit code. The machine restarted" in str(trouble.value) and not trouble.value.lost

    # It never answers again: given up, and the machine's health is told.
    silent = windows(tmp_path, **started, PS_FOLLOW=(255, ""), PS_FINISH=(255, "Connection timed out"))
    with pytest.raises(reach.Trouble) as trouble:
        run(silent)
    assert "did not answer again" in str(trouble.value) and trouble.value.lost
    assert silent.ran.count("PS_FINISH") == desktop.TRIES

    # A job that could not be started says why.
    with pytest.raises(reach.Trouble) as trouble:
        run(windows(tmp_path, PS_TASK_START=(1, "Register-ScheduledTask : Access is denied.")))
    assert "not be started on the desktop of win: Register-ScheduledTask : Access is denied." in str(trouble.value)


def test_whether_somebody_is_signed_in_is_asked_of_the_machine(tmp_path):
    def asked(there: There) -> tuple[str, str]:
        return asyncio.run(desktop.signed_in(there))

    assert asked(windows(tmp_path, PS_SIGNED_IN=(0, "factory-desktop-ok")))[0] == "ok"
    state, words = asked(windows(tmp_path, PS_SIGNED_IN=(0, "factory-desktop-none")))
    assert state == "none" and "Nobody is signed in to a desktop as builder on win" in words
    state, words = asked(mac(AGENT_SIGNED_IN=(0, "factory-desktop-locked")))
    assert state == "locked" and "The desktop of builder on mac is locked" in words
    state, words = asked(mac(AGENT_SIGNED_IN=(255, "ssh: connect to host mac.invalid port 22: Operation timed out")))
    assert state == "silent" and "Operation timed out" in words
    # Asked by what each system itself knows: a GUI domain and the screen's lock; an Explorer and a lock screen.
    assert "launchctl print gui/$U" in desktop.AGENT_SIGNED_IN and "ScreenIsLocked" in desktop.AGENT_SIGNED_IN
    assert "explorer.exe" in desktop.PS_SIGNED_IN and "LogonUI.exe" in desktop.PS_SIGNED_IN
    linux = There("box", "ssh", "factory-work", "sh -l", False, "h", 22, "u", Path("/k"), Path("/kh"))
    assert asked(linux) == ("none", desktop.NO_DESKTOP.format(name="box")) and linux.ran == []


def remote(live, monkeypatch, there: There, *projects: dict) -> dict:
    """A machine registered as one reached over SSH, with a stand-in where the Engine would reach it."""
    fields = {"name": there.name, "os": there.system, "host": there.host, "user": there.user}
    made = live.http.post("/api/machines", json=fields | {"projects": [project["id"] for project in projects]})
    assert made.status_code == 200, made.text
    machine = made.json()["machine"]
    with live.store.write() as conn:  # as if its host key had been pinned at an earlier check
        conn.execute("UPDATE machines SET host_key = 'pinned' WHERE id = ?", (machine["id"],))

    async def reached(engine, row):
        return there

    monkeypatch.setattr(machines, "reach", reached)
    return machine


def test_a_desktop_job_is_refused_at_once_when_nobody_is_signed_in(live, monkeypatch, tmp_path):
    project = live.project()
    there = windows(tmp_path, PS_TOOLS=(0, "factory-ok PowerShell 5.1"), PS_SIGNED_IN=(0, "factory-desktop-none"))
    remote(live, monkeypatch, there, project)
    ticket = live.wait(live.ticket(project["id"])["id"], "done")
    with live.store.read() as conn:
        session = conn.execute("SELECT * FROM sessions WHERE ticket_id = ?", (ticket["id"],)).fetchone()
    asked = {"command": "Start-Process program", "on": "win", "desktop": True}

    with pytest.raises(Refused) as refused:
        asyncio.run(jobs.check(live.engine, session, asked))

    # Refused before anything is packed or sent, with the reason, and told to ask the owner.
    said = refused.value.message
    assert refused.value.code == "no_desktop" and "Nobody is signed in to a desktop as builder on win" in said
    assert "Say so to the owner with `factory ask`" in said
    assert there.ran == ["CHECK", "PS_TOOLS", "PS_SIGNED_IN"]  # it answers, and nobody is signed in: nothing more
    with pytest.raises(Refused) as refused:  # a picture of the desktop is refused the same way
        asyncio.run(jobs.picture(live.engine, session, {"on": "win"}))
    assert refused.value.code == "no_desktop"
    # A plain job needs nobody signed in.
    assert asyncio.run(jobs.check(live.engine, session, asked | {"desktop": False}))[0]["name"] == "win"
    # Once somebody is signed in, it is taken.
    there.answers["PS_SIGNED_IN"] = (0, "factory-desktop-ok")
    assert asyncio.run(jobs.check(live.engine, session, asked))[3] == ""


def lines(machine: dict) -> list[tuple[str, bool | None]]:
    return [(line["key"], line["ok"]) for line in machine["checks"]]


def test_a_check_does_each_thing_in_order_and_leaves_out_what_depends_on_a_failed_line(desk, monkeypatch, tmp_path):
    there = windows(tmp_path, PS_TOOLS=(0, "factory-ok PowerShell 5.1.19041.1"), PS_ONCE=(0, "factory-once-ok"))
    there.answers["PS_SIGNED_IN"] = (0, "factory-desktop-ok")
    machine = remote(desk, monkeypatch, there)
    assert machine["desktop"] == {"supported": True, "ok": None, "message": None}  # never checked
    assert desk.http.get(f"/api/machines/{machine['id']}/screenshot").status_code == 404

    def check() -> dict:
        del there.ran[:]
        return desk.http.post(f"/api/machines/{machine['id']}/check").json()["machine"]

    checked = check()
    # Five lines, in order, each done for real: the last two start something in the desktop session.
    assert [key for key, _ in lines(checked)] == ["ssh", "tools", "signed_in", "desktop_job", "screenshot"]
    assert [ok for _, ok in lines(checked)] == [True] * 5
    assert [line["label"] for line in checked["checks"]][:2] == ["SSH answers", "Tools and folder"]
    assert there.ran == [
        "CHECK", "PS_TOOLS", "PS_SIGNED_IN", "PS_SWEEP", "send", "PS_ONCE", "bring", "send", "PS_ONCE", "bring"
    ]  # fmt: skip
    assert "PowerShell 5.1.19041.1 and `tar` are there" in checked["checks"][1]["message"]
    assert "session 2" in checked["checks"][3]["message"]  # where the tiny job ran, as the machine said it
    # "It answers" is the first two, "desktop ready" the next two, and the picture is kept for the machine's page.
    assert (checked["ok"], checked["message"]) == (True, "It answers.")
    assert checked["desktop"]["ok"] is True and checked["screenshot_at"]
    shown = desk.http.get(f"/api/machines/{machine['id']}/screenshot")
    assert shown.headers["content-type"] == "image/png" and shown.content == PICTURE
    # Tasks left behind are cleared at a check, but for a desktop job that is running there now.
    assert "'factory-job-*','factory-once-*'" in desktop.PS_SWEEP and {"keep": ""} in there.values

    # Nobody is signed in: the machine still answers, no desktop job is tried, and no picture is kept.
    there.answers["PS_SIGNED_IN"] = (0, "factory-desktop-locked")
    checked = check()
    assert [ok for _, ok in lines(checked)] == [True, True, False, None, None]
    assert there.ran == ["CHECK", "PS_TOOLS", "PS_SIGNED_IN"]
    assert checked["ok"] is True and checked["desktop"]["ok"] is False and "is locked" in checked["desktop"]["message"]
    assert checked["screenshot_at"] is None
    assert desk.http.get(f"/api/machines/{machine['id']}/screenshot").status_code == 404

    # The tiny job did not run inside the desktop session: said, and no picture is tried.
    there.answers["PS_SIGNED_IN"] = (0, "factory-desktop-ok")
    there.answers["PS_ONCE"] = (0, "factory-once-timeout")
    checked = check()
    assert lines(checked)[3:] == [("desktop_job", False), ("screenshot", None)]
    assert "did not finish within" in checked["desktop"]["message"]
    assert "may register scheduled tasks" in checked["desktop"]["message"]  # a line that fails says what to do

    # No `tar`: it does not answer as a machine that can take jobs, though its desktop is asked after.
    there.answers["PS_TOOLS"] = (3, "factory-no-tar")
    checked = check()
    assert lines(checked)[:4] == [("ssh", True), ("tools", False), ("signed_in", True), ("desktop_job", None)]
    assert checked["ok"] is False and "has no `tar` of its own" in checked["message"]

    # SSH itself fails: nothing else is run.
    there.answers["CHECK"] = (255, "builder@win.invalid: Permission denied (publickey).")
    checked = check()
    assert lines(checked) == [("ssh", False)] + [(key, None) for key in ("tools", *machines.DESKTOP_LINES)]
    assert there.ran == ["CHECK"] and checked["ok"] is False and checked["desktop"]["ok"] is None
    assert "administrators_authorized_keys" in checked["message"]  # where a Windows machine reads the key
    there.answers["CHECK"] = (255, "ssh: connect to host win.invalid port 22: Connection refused")
    assert "its SSH server is running, and that it can be reached at win.invalid port 22" in check()["message"]


def test_a_mac_is_checked_the_same_way_and_says_what_a_picture_may_need(desk, monkeypatch):
    there = mac(TOOLS=(0, "factory-ok"), AGENT_SIGNED_IN=(0, "factory-desktop-ok"))
    machine = remote(desk, monkeypatch, there)

    checked = desk.http.post(f"/api/machines/{machine['id']}/check").json()["machine"]

    assert [ok for _, ok in lines(checked)] == [True] * 5
    assert there.ran == ["CHECK", "TOOLS", "AGENT_SIGNED_IN", "AGENT_SWEEP", "AGENT_ONCE", "AGENT_ONCE"]
    assert "Foreman Desktop" in checked["checks"][4]["message"]
    assert desk.http.get(f"/api/machines/{machine['id']}/screenshot").content == PICTURE
    # The proof is what only a desktop session answers, and the picture is taken there too.
    assert desktop.SH_PROOF.startswith("launchctl managername")
    script = there._last(".sh")
    assert b"osacompile" in script and b"CGRequestScreenCaptureAccess" in script
    assert b"CGPreflightScreenCaptureAccess" in script and b"Foreman Desktop.app" in script
    agent = plistlib.loads(next(data for name, data in there.sent.items() if name.endswith(".plist")))
    assert agent["Label"].startswith("factory.once.") and agent["LimitLoadToSessionType"] == "Aqua"


# --- the stand-in machine, where the flow can be tried ---------------------------------------------


def test_a_stand_in_machine_runs_a_desktop_job_as_a_plain_one_and_says_so(live):
    from factory.agents.fake import steps

    project = live.project()
    desk = {"name": "desk", "kind": "local", "os": "macos", "projects": [project["id"]], "jobs_at_once": 2}
    machine = live.http.post("/api/machines", json=desk).json()["machine"]
    live.fake.script = steps(
        "factory run --desktop --on desk --get out/inside.png -- "
        "'echo on-the-desktop && desktop_screenshot out/inside.png' > out.txt 2> said.txt",
        "factory desktop screenshot --on desk --to shot.png > shot.txt",
    )

    stopped = live.wait(live.ticket(project["id"])["id"], "needs_owner")

    assert stopped["sessions"][0]["end_reason"] == NOTHING_REPORTED, live.events(stopped["sessions"][0]["id"])
    workdir = live.fake.turns[0].workdir
    assert (workdir / "out.txt").read_text() == "on-the-desktop\n"
    assert "desk is a stand-in machine with no desktop: a desktop job runs on it as a plain one" in (
        workdir / "said.txt"
    ).read_text()
    (build,) = stopped["builds"]
    assert (build["state"], build["desktop"], build["machine"]) == ("done", True, "desk")
    # A picture taken inside the job, by the function its script is given, comes back with `--get`.
    assert (workdir / "out" / "inside.png").read_bytes() == desktop.placeholder()
    # A picture taken outside any job is saved into the working copy, and says what it is.
    assert (workdir / "shot.png").read_bytes().startswith(desktop.PNG)
    assert "Saved a picture of the desktop of desk as shot.png" in (workdir / "shot.txt").read_text()
    # Its check has all five lines, so that the machine's page can be tried too.
    checked = live.http.post(f"/api/machines/{machine['id']}/check").json()["machine"]
    assert [ok for _, ok in lines(checked)] == [True] * 5 and checked["desktop"]["ok"] is True
    assert checked["jobs_at_once"] == 2 and "stand-in" in checked["checks"][4]["message"]
    assert live.http.get(f"/api/machines/{machine['id']}/screenshot").content.startswith(desktop.PNG)


def test_mac_checks_can_retry_permission_without_confusing_it_with_a_missing_display(desk, monkeypatch):
    there = mac(TOOLS=(0, "factory-ok"), AGENT_SIGNED_IN=(0, "factory-desktop-ok"))
    machine = remote(desk, monkeypatch, there)
    url = f"/api/machines/{machine['id']}"
    for why in (
        "Foreman Desktop needs Screen Recording permission on this Mac.",
        "No display is available on this Mac.",
    ):
        there.answers["AGENT_ONCE"] = [(0, b"Aqua"), (3, why)]
        checked = desk.http.post(url + "/check").json()["machine"]
        assert checked["checks"][-1]["ok"] is False and checked["ok"]
        message = checked["checks"][-1]["message"]
        if "permission" in why:
            assert "Foreman Desktop" in message and "Privacy & Security" in message
        else:
            assert "display" in message and "Privacy & Security" not in message
        assert desk.http.get(url + "/screenshot").status_code == 404
    del there.answers["AGENT_ONCE"]
    assert desk.http.post(url + "/check").json()["machine"]["checks"][-1]["ok"] is True
    assert desk.http.get(url + "/screenshot").content == PICTURE


def test_mac_session_picture_uses_existing_app_without_installing_or_prompting():
    there = mac()
    assert asyncio.run(desktop.screenshot(there))[0] == PICTURE
    script = there._last(".sh")
    assert b"Foreman Desktop.app" in script and b"osacompile" not in script
    assert b"CGRequestScreenCaptureAccess" not in script and b"capture" in script


@pytest.mark.skipif(sys.platform != "darwin", reason="uses the Mac's own app compiler and code signing tools")
def test_mac_install_preserves_the_signed_app_and_refuses_a_different_app(tmp_path):
    app = tmp_path / "Applications" / "Foreman Desktop.app"

    def install():
        return subprocess.run(
            ["/bin/sh", "-c", mac_capture.INSTALL], env={**os.environ, "HOME": str(tmp_path)}, capture_output=True
        )

    install().check_returncode()
    info = plistlib.loads((app / "Contents/Info.plist").read_bytes())
    assert info["CFBundleIdentifier"] == "io.foreman.desktop"
    inode = app.stat().st_ino
    install().check_returncode()
    assert app.stat().st_ino == inode
    marker = app / "Contents/Resources/foreman-version"
    marker.write_text("different")
    assert install().returncode != 0 and marker.read_text() == "different"


def test_mac_capture_scripts_parse_and_keep_job_output_separate(tmp_path):
    for check in (True, False):
        body = mac_capture.picture(check)
        wrapper = reach.fill(desktop.SH_ONCE_WRAPPER.replace("{body}", body), name="test")
        subprocess.run(["/bin/sh", "-n"], input=wrapper, text=True, check=True)
    # A job can run before the owner checks the Mac. It must not silently install or request permission.
    (tmp_path / ".factory-job.sh").write_text('desktop_screenshot "screen shot.png"')
    result = subprocess.run(
        ["/bin/sh"],
        input=desktop.SH_RUNNER,
        text=True,
        cwd=tmp_path,
        env={**os.environ, "HOME": str(tmp_path)},
        capture_output=True,
    )
    assert result.returncode != 0 and "Run Check" in result.stderr
    assert not (tmp_path / "Applications").exists()
