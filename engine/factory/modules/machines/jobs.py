"""Jobs: single steps run on a connected machine for a ticket, through `factory run`.

A session stays on the server. When it needs a step run elsewhere, its `factory` command packs
its working copy and sends it here with the command to run. From then on:

1. the job waits its turn. A machine runs as many jobs at once as the owner set for it, one
   unless they chose more, in the order the jobs arrived. Desktop jobs run one at a time on a
   machine whatever that number: there is one desktop. Two jobs of one ticket never run together
   on one machine, since they share a folder there;
2. when its turn comes, the working copy is put in the ticket's own folder on the machine. Files
   the copy before put there are replaced; anything else in the folder, such as build output the
   repository ignores, is kept, so a second build is quicker than the first;
3. the command runs in that folder: over SSH for a plain job, and inside the signed-in user's
   desktop session for a desktop job (`factory.modules.machines`). Its output is kept as the job's log,
   and its exit code decides whether the job is `done` or `failed`;
4. optional diagnostics run in a fresh script in the same folder, regardless of the command's
   exit code. The command and diagnostics share one time limit and one place in the queue;
5. files the session names are fetched back from the folder, into its working copy.

The copy is made when the job's turn has come, not before it, so a ticket's folder never changes
under a job that is running in it.

A job reaches only a machine that is open to its ticket's project (`factory.modules.machines`).

A session whose job is waiting holds no slot, and the wait is not counted toward its turn's time
limit: see `Engine.wait_began`. Once the job runs, both count again.

When a ticket is done or closed, its waiting jobs are cancelled and its folder is removed from
every machine it used, as an outgoing write, so a machine that cannot be reached is tried again.
"""

from __future__ import annotations

import asyncio
import json
import secrets
import sqlite3
import time
import traceback
from collections import Counter
from collections.abc import AsyncIterator
from pathlib import Path
from typing import TYPE_CHECKING

from factory import builds, modules, outbox, settings
from factory.auth import Refused
from factory.modules.machines import runtime
from factory.refusals import NO_EXPLORING
from factory.store import now

from . import desktop, machines
from . import reach as steps

if TYPE_CHECKING:
    from factory.engine import Engine

LARGEST_COPY = 2 * 1024**3  # bytes of working copy one job may send
LARGEST_RESULT = 200 * 1024**2  # bytes of result files one fetch may bring back
LOG_HEAD = 1024**2  # the first bytes of a job's output, kept as they arrive
LOG_TAIL = 1024**2  # and the last; what lies between is left out
TAIL_SHOWN = 4000  # bytes of the log's end that `factory job show` prints
PIECE = 65536  # bytes of log handed over at a time
LOOK_EVERY = 0.2  # seconds between looks while a request follows a job
HOLD = 15.0  # the longest one request follows a job before it answers; the `factory` command asks again
MOST_PATHS = 50
RESTARTED = "The Engine restarted while this job was running."
STOPPED = "The Engine stopped while this job was running."
NOT_A_JOB = "A job is sent as one line of JSON, then a tar archive."
ASK_OWNER = "Until then no desktop job can run there. Say so to the owner with `factory ask`, and try no other way."
NOT_OPEN = "{name} is no longer open to this ticket's project."


def key_of(job_id: int) -> str:
    return f"J-{job_id}"


def log_path(engine: Engine, job_id: int) -> Path:
    return runtime(engine).jobs_dir / f"{job_id}.log"


def _archive(engine: Engine, job_id: int) -> Path:
    return runtime(engine).jobs_dir / f"{job_id}.tar"


class Log:
    """A job's output, kept as a file. The first megabyte is written as it arrives. Past that only
    the last megabyte is kept, and the file says how much was left out between the two."""

    def __init__(self, path: Path) -> None:
        self.file = open(path, "ab")  # noqa: SIM115 - held open while the job runs
        self.written, self.tail, self.cut = path.stat().st_size, bytearray(), 0

    def write(self, chunk: bytes) -> None:
        room = max(0, LOG_HEAD - self.written)
        if room:
            self.file.write(chunk[:room])
            self.file.flush()
            self.written += len(chunk[:room])
        self.tail += chunk[room:]
        over = len(self.tail) - LOG_TAIL
        if over > 0:
            del self.tail[:over]
            self.cut += over

    def close(self) -> int:
        """Write what was held back, and return how many bytes were left out."""
        if self.cut:
            self.file.write(f"\n[factory: {self.cut} bytes of output were cut here]\n".encode())
        self.file.write(self.tail)
        self.file.close()
        return self.cut


# --- asking for a job ----------------------------------------------------------------------------


def checked_paths(paths: list[str]) -> list[str]:
    """Names of result files, each a path inside the ticket's folder."""
    out = []
    for path in paths:
        if not isinstance(path, str):
            raise Refused("bad_path", "A result file is named by its path, in quotes.")
        plain = path.strip().replace("\\", "/")
        while plain.startswith("./"):
            plain = plain[2:]
        parts = plain.rstrip("/").split("/")
        inside = plain and not plain.startswith(("/", "~", "-")) and ":" not in parts[0]
        if not inside or ".." in parts or "" in parts or any(c in plain for c in "\n\r\0"):
            raise Refused(
                "bad_path",
                f"A result file is named by its path inside the ticket's folder, such as build/report.txt. "
                f"Got {path!r}: it may not start with / or ~, hold `..`, or reach outside the folder.",
            )
        out.append(plain.rstrip("/"))
    if len(out) > MOST_PATHS:
        raise Refused("bad_path", f"At most {MOST_PATHS} result files can be named at once. Got {len(out)}.")
    return out


async def choose(engine: Engine, session: sqlite3.Row, on: str | None, needs: list[str] | None) -> sqlite3.Row:
    """The machine a session's job will run on, among those open to its project. Refused, saying
    exactly why and what machines are open to the project, when none fits or none answers."""
    with engine.store.read() as conn:
        kind = conn.execute("SELECT kind FROM tickets WHERE id = ?", (session["ticket_id"],)).fetchone()["kind"]
        if kind == "idea":  # an idea of a project too: exploring sessions are given no connected machine
            raise Refused("no_project", NO_EXPLORING, 409)
        project_id = machines.project_of(conn, session)
        fits = machines.candidates(conn, project_id, on, needs)
        there = f"The machines open to this project are: {machines.in_words(machines.open_to(conn, project_id))}."
    silent = []
    for machine in fits:
        if await machines.answers(engine, machine):
            return machine
        why = machines.row(engine.store, machine["id"])["last_check_message"]
        silent.append(f"{machine['name']} cannot be reached: {why}")
    raise Refused("machine_unreachable", f"{' '.join(silent)} {there} If this does not pass, ask the owner.", 503)


async def on_desktop(engine: Engine, machine: sqlite3.Row) -> str:
    """Whether a desktop job can run on a machine right now, asked of the machine itself. Refused
    at once, with the reason, when it has no desktop or nobody is signed in to it. Returns
    something to tell the agent, or nothing."""
    there = await machines.reach(engine, machine)
    state, words = await desktop.signed_in(there)
    if there.desktop is None:
        raise Refused("no_desktop", words, 409)
    if state == "silent":
        machines.record(engine.store, machine["id"], words)
        raise Refused("machine_unreachable", f"{words} If this does not pass, ask the owner.", 503)
    if state != "ok":
        raise Refused("no_desktop", f"{words} {ASK_OWNER}", 409)
    return words if there.desktop == "plain" else ""


async def check(engine: Engine, session: sqlite3.Row, params: dict) -> tuple[sqlite3.Row, str, list[str], str]:
    """Everything about a job that can be refused before its working copy is sent. Returns its
    machine, its command, the files it brings back, and something to tell the agent, or nothing."""
    command = params.get("command")
    if not isinstance(command, str) or not command.strip() or len(command) > 100_000:
        message = "Give the command to run after `--`. For example: factory run --on mac -- make test"
        raise Refused("bad_command", message)
    diagnostics = params.get("diagnostics")
    if diagnostics is not None and (
        not isinstance(diagnostics, str) or not diagnostics.strip() or len(diagnostics) > 100_000
    ):
        raise Refused("bad_command", "Give --diagnostics a script of 1 to 100,000 characters.")
    gets = params.get("get") or []
    needs = params.get("needs") or None
    if not isinstance(gets, list) or not (needs is None or isinstance(needs, list)):
        raise Refused("bad_request", "The request is missing or has a wrong type for: get, needs.")
    paths = checked_paths(gets)
    machine = await choose(engine, session, params.get("on") or None, needs)
    note = await on_desktop(engine, machine) if params.get("desktop") else ""
    return machine, command.strip(), paths, note


async def picture(engine: Engine, session: sqlite3.Row, params: dict) -> tuple[sqlite3.Row, bytes, str]:
    """A picture of a machine's desktop as it is now, for a session whose project the machine is open
    to. It waits for no job: an agent may need to see the very window that holds its own job up."""
    needs = params.get("needs") or None
    if not (needs is None or isinstance(needs, list)):
        raise Refused("bad_request", "The request has a wrong type for: needs.")
    machine = await choose(engine, session, params.get("on") or None, needs)
    await on_desktop(engine, machine)
    there = await machines.reach(engine, machine)
    try:
        async with machines.lock(engine, machine["id"]):
            taken, words = await asyncio.wait_for(desktop.screenshot(there), desktop.ONCE_WAIT * 3)
    except TimeoutError:
        raise Refused("no_picture", f"{machine['name']} did not send a picture in time. Try again.", 503) from None
    except steps.Trouble as trouble:
        raise Refused("no_picture", f"{trouble} If this does not pass, ask the owner.", 503) from None
    return machine, taken, words


async def submit(engine: Engine, session: sqlite3.Row, body: AsyncIterator[bytes]) -> dict:
    """Take a job from a session: one line of JSON saying what to run, then its working copy as a
    tar archive, streamed. The job is queued for its machine."""
    runtime(engine).jobs_dir.mkdir(parents=True, exist_ok=True)
    incoming = runtime(engine).jobs_dir / f"incoming-{secrets.token_hex(8)}.tar"
    head, params, size, refusal = b"", None, 0, None
    try:
        with open(incoming, "wb") as file:
            async for chunk in body:
                if refusal is not None:
                    continue  # the rest is read and dropped, so the refusal reaches the sender
                if params is None:
                    head += chunk
                    if b"\n" not in head:
                        if len(head) > 200_000:
                            refusal = Refused("bad_request", "The job's first line is too long.")
                        continue
                    line, _, chunk = head.partition(b"\n")
                    try:
                        params = json.loads(line)
                    except ValueError:
                        params = None
                    if not isinstance(params, dict):
                        params, refusal = {}, Refused("bad_request", NOT_A_JOB)
                        continue
                size += len(chunk)
                if size > LARGEST_COPY:
                    refusal = Refused(
                        "too_large", f"A working copy must be under {LARGEST_COPY // 1024**3} GB packed.", 413
                    )
                    continue
                file.write(chunk)
        if refusal is not None:
            raise refusal
        if params is None or size == 0:
            raise Refused("bad_request", NOT_A_JOB)
        machine, command, paths, _ = await check(engine, session, params)
        with engine.store.write() as conn:
            # Uploading and checking may have yielded while the owner turned machines off.
            modules.require(conn, "machines")
            job_id = int(
                conn.execute(
                    "INSERT INTO builds (kind, ticket_id, session_id, state, queued_at, machine_id, machine_name, "
                    "command, gets, desktop, diagnostics) VALUES ('job', ?, ?, 'waiting', ?, ?, ?, ?, ?, ?, ?)",
                    (
                        session["ticket_id"],
                        session["id"],
                        now(),
                        machine["id"],
                        machine["name"],
                        command,
                        json.dumps(paths),
                        int(bool(params.get("desktop"))),
                        params.get("diagnostics"),
                    ),
                ).lastrowid
            )
        incoming.rename(_archive(engine, job_id))
    finally:
        incoming.unlink(missing_ok=True)
    pump(engine)
    return view(engine, job_id)


# --- the queue -----------------------------------------------------------------------------------


def pump(engine: Engine) -> None:
    """Start every waiting job whose turn has come: first come, first served, on each machine.

    A job starts when its machine runs fewer jobs than it takes at once, no other job is using
    its ticket's folder there, and, for a desktop job, no other desktop job runs there. A job
    that cannot start holds what it waits for, so that nothing behind it takes it first."""
    started = []
    with engine.store.write() as conn:
        if not modules.enabled(conn, "machines"):
            return
        waiting = conn.execute(
            "SELECT b.id, b.machine_id, b.ticket_id, b.desktop, m.jobs_at_once FROM builds b "
            "LEFT JOIN machines m ON m.id = b.machine_id WHERE b.kind = 'job' AND b.state = 'waiting' ORDER BY b.id"
        ).fetchall()
        if not waiting:
            return
        running = conn.execute(
            "SELECT machine_id, ticket_id, desktop FROM builds WHERE kind = 'job' AND state = 'running'"
        ).fetchall()
        count = Counter(r["machine_id"] for r in running)  # jobs running on each machine
        in_use = {(r["machine_id"], r["ticket_id"]) for r in running}  # a ticket's folder on a machine
        desktops = {r["machine_id"] for r in running if r["desktop"]}  # machines whose desktop is taken
        for job in waiting:
            machine_id, folder = job["machine_id"], (job["machine_id"], job["ticket_id"])
            if machine_id is None:
                _end(conn, job["id"], "failed", "The machine was removed before this job's turn came.")
                continue
            free = folder not in in_use and not (job["desktop"] and machine_id in desktops)
            if free and count[machine_id] < job["jobs_at_once"]:
                conn.execute("UPDATE builds SET state = 'running', started_at = ? WHERE id = ?", (now(), job["id"]))
                count[machine_id] += 1
                started.append(job["id"])
            in_use.add(folder)  # taken by this job, or kept for it
            if job["desktop"]:
                desktops.add(machine_id)
    for job_id in started:
        task = asyncio.create_task(_run(engine, job_id))
        runtime(engine).tasks[job_id] = task
        task.add_done_callback(lambda done, jid=job_id: _over(engine, jid, done))


def _over(engine: Engine, job_id: int, task: asyncio.Task) -> None:
    runtime(engine).tasks.pop(job_id, None)
    if not task.cancelled() and task.exception():
        traceback.print_exception(task.exception())
    # Whatever happened to what was running it, a job that nothing is running is over: left as
    # running, it would hold its machine's lock for good. This changes nothing for a job that ended.
    reason = runtime(engine).job_cancels.pop(job_id, None)
    with engine.store.write() as conn:
        # The task may have been interrupted while stopping diagnostics or closing the log.
        unfinished = conn.execute("SELECT exit_code FROM builds WHERE id=? AND ended_at IS NULL", (job_id,)).fetchone()
        if unfinished is None:
            return
        code = unfinished["exit_code"]
        if code is not None:
            conn.execute("UPDATE builds SET diagnostics_error=? WHERE id=?", (reason or STOPPED, job_id))
        if reason:
            _end(conn, job_id, "cancelled", reason, code)
        elif code is not None:
            _end(conn, job_id, *_outcome(code), code)
        else:
            _end(conn, job_id, "failed", STOPPED)


def _end(conn: sqlite3.Connection, job_id: int, state: str, reason: str = "", exit_code: int | None = None) -> None:
    conn.execute(
        "UPDATE builds SET state = ?, reason = ?, exit_code = ?, ended_at = ? WHERE id = ? AND ended_at IS NULL",
        (state, reason, exit_code, now(), job_id),
    )


class _Problem(RuntimeError):
    """Why a job could not run. The message is the job's stated reason."""


def _outcome(code: int) -> tuple[str, str]:
    return ("done", "") if code == 0 else ("failed", f"The command exited {code}.")


def _script(there: steps.Reach, command: str) -> str:
    """Fail fast on Unix. Some versions of sh have no pipefail. Re-run the script under Bash
    in that case, retaining the login environment and desktop helpers. $0 names the outer
    script even when the desktop runner sources .factory-job.sh."""
    if there.windows:
        return command
    options = "set -e\n"
    if "|" in command:
        options += 'if (set -o pipefail) 2>/dev/null; then set -o pipefail\nelse exec bash "$0"; fi\n'
    return options + command


async def _run(engine: Engine, job_id: int) -> None:
    """Run one job whose turn has come: put the working copy on the machine, then run the command."""
    store = engine.store
    with store.read() as conn:
        job = conn.execute("SELECT * FROM builds WHERE id = ?", (job_id,)).fetchone()
        machine = conn.execute("SELECT * FROM machines WHERE id = ?", (job["machine_id"],)).fetchone()
        minutes = settings.read(conn)["job_minutes"]
        ticket = conn.execute(
            "SELECT t.key, t.project_id, a.name AS project FROM tickets t LEFT JOIN projects a ON a.id = t.project_id "
            "WHERE t.id = ?",
            (job["ticket_id"],),
        ).fetchone()
        open_to = [found["id"] for found in machines.open_to(conn, ticket["project_id"])]
        allowed = machine is not None and machine["id"] in open_to
    about = {"ticket": ticket["key"], "project": ticket["project"] or ""}  # what the job is told it runs for
    log = Log(log_path(engine, job_id))
    archive = _archive(engine, job_id)
    state, reason, code, there, folder, ran, stopping = "failed", "", None, None, "", False, False
    diagnostics_code = diagnostics_error = None
    try:
        if machine is None:
            raise _Problem("The machine was removed.")
        if not allowed:
            raise _Problem(NOT_OPEN.format(name=machine["name"]))
        there = await machines.reach(engine, machine)
        folder = there.folder(job["ticket_id"])
        on_desktop = bool(job["desktop"]) and there.desktop in ("task", "agent")  # a stand-in runs it as a plain job
        async with asyncio.timeout(minutes * 60):
            if not archive.is_file():
                raise _Problem("The working copy sent with this job is no longer here.")
            if on_desktop:  # asked again now that its turn has come: the wait may have been long
                signed_in, words = await desktop.signed_in(there)
                if signed_in != "ok":
                    raise _Problem(f"{words} Ask the owner.")
            await steps.put(there, folder, archive)

            async def run(command: str) -> int:
                command = _script(there, command)
                if on_desktop:
                    return await desktop.run(there, folder, job_id, command, about, log.write)
                if job["desktop"] and there.desktop == "plain":
                    command = desktop.stand_in_command(command)
                return await steps.start(there, folder, command, about, log.write)

            ran = True
            code = await run(job["command"])
            if job["diagnostics"]:
                # Persist the outcome before another remote call can fail or a restart can lose it.
                with store.write() as conn:
                    conn.execute("UPDATE builds SET exit_code = ? WHERE id = ?", (code, job_id))
                log.write(f"\n[factory: command exited {code}. Running diagnostics.]\n".encode())
                diagnostics_code = await run(job["diagnostics"])
            ran = False
    except TimeoutError:
        reason = f"The job ran for more than {minutes} minutes and was stopped."
    except _Problem as problem:
        reason = str(problem)
    except steps.Trouble as trouble:
        reason = str(trouble)
        if trouble.lost:  # the machine itself could not be reached: its health says so
            machines.record(store, machine["id"], reason)
    except asyncio.CancelledError:
        state, reason = "cancelled", runtime(engine).job_cancels.get(job_id) or ""
        if not reason:  # nobody cancelled it: the Engine is stopping
            state, reason, stopping = "failed", STOPPED, True
    except Exception as problem:  # noqa: BLE001 - whatever went wrong becomes the job's stated reason
        reason = f"{type(problem).__name__}: {problem}"
    if job_id in runtime(engine).job_cancels:  # cancelled, even if the command ended by itself in the meantime
        state, reason = "cancelled", runtime(engine).job_cancels.pop(job_id)
    if code is not None:
        if job["diagnostics"] and diagnostics_code is None:
            diagnostics_error = reason
        if state != "cancelled":
            state, reason = _outcome(code)
    if ran and not stopping:  # the command or diagnostics may still be running there
        await _stop_there(there, folder, job)
    cut = log.close()
    archive.unlink(missing_ok=True)
    with store.write() as conn:
        conn.execute(
            "UPDATE builds SET log_cut = ?, diagnostics_exit_code = ?, diagnostics_error = ? WHERE id = ?",
            (cut, diagnostics_code, diagnostics_error, job_id),
        )
        _end(conn, job_id, state, reason, code)
    if not stopping:
        pump(engine)
        engine.poke()


async def _stop_there(there: steps.Reach, folder: str, job: sqlite3.Row) -> None:
    """Stop a job's command on its machine, and everything it started. Best effort: the
    connection to it has already gone."""
    try:
        if job["desktop"] and there.desktop in ("task", "agent"):
            await asyncio.wait_for(desktop.stop(there, folder, job["id"]), 30)
        else:
            await asyncio.wait_for(steps.stop(there, folder), 20)
    except Exception:  # noqa: BLE001 - nothing more can be done from here
        traceback.print_exc()


async def cancel(engine: Engine, job_id: int, by: str) -> None:
    """Cancel a job that is waiting or running."""
    reason = f"Cancelled by {by}."
    with engine.store.write() as conn:
        job = conn.execute("SELECT * FROM builds WHERE id = ? AND kind = 'job'", (job_id,)).fetchone()
        if job is None:
            raise Refused("no_such_job", "There is no such job.", 404)
        if job["state"] in builds.ENDED:
            raise Refused("job_over", f"{key_of(job_id)} is already {job['state']}.", 409)
        if job["state"] == "waiting":
            _end(conn, job_id, "cancelled", reason)
    task = runtime(engine).tasks.get(job_id)
    if job["state"] == "running" and task:
        runtime(engine).job_cancels[job_id] = reason
        task.cancel()
        await asyncio.wait({task}, timeout=30)
    elif job["state"] == "running":  # marked running with nothing running it
        with engine.store.write() as conn:
            _end(conn, job_id, "cancelled", reason)
    pump(engine)


async def tick(engine: Engine) -> None:
    """Each time the Engine looks for work: start jobs whose turn has come, stop jobs whose
    ticket is over, and drop working copies that no job is waiting to use."""
    pump(engine)
    with engine.store.read() as conn:
        leftover = conn.execute(
            "SELECT b.id FROM builds b JOIN tickets t ON t.id = b.ticket_id "
            "WHERE b.kind = 'job' AND b.state = 'running' AND t.state IN ('done', 'closed')"
        ).fetchall()
        live = {
            r["id"]
            for r in conn.execute("SELECT id FROM builds WHERE kind = 'job' AND state IN ('waiting', 'running')")
        }
    for job in leftover:
        await cancel(engine, job["id"], "the factory: its ticket is over")
    if runtime(engine).jobs_dir.is_dir():
        for packed in runtime(engine).jobs_dir.glob("[0-9]*.tar"):
            if int(packed.stem) not in live:
                packed.unlink(missing_ok=True)


def restarted(conn: sqlite3.Connection) -> None:
    """A restart fails a running command but preserves a result already recorded before diagnostics.
    Waiting jobs keep their place. What a
    desktop job left on its machine is cleared before the next desktop job there, and at its
    machine's next check."""
    for job in conn.execute(
        "SELECT id, exit_code FROM builds WHERE kind = 'job' AND state = 'running' AND exit_code IS NOT NULL"
    ).fetchall():
        conn.execute("UPDATE builds SET diagnostics_error = ? WHERE id = ?", (RESTARTED, job["id"]))
        _end(conn, job["id"], *_outcome(job["exit_code"]), job["exit_code"])
    conn.execute(
        "UPDATE builds SET state = 'failed', reason = ?, ended_at = ? WHERE kind = 'job' AND state = 'running'",
        (RESTARTED, now()),
    )


# --- when a ticket is over -----------------------------------------------------------------------


async def remove_folder(engine: Engine, write: dict) -> None:
    """Remove a ticket's folder from a machine. An outgoing write: failing is tried again."""
    with engine.store.read() as conn:
        machine = conn.execute("SELECT * FROM machines WHERE id = ?", (write["machine_id"],)).fetchone()
        ticket = conn.execute("SELECT state FROM tickets WHERE id = ?", (write["ticket_id"],)).fetchone()
        live = conn.execute(
            "SELECT 1 FROM builds WHERE kind = 'job' AND ticket_id = ? AND machine_id = ? "
            "AND state IN ('waiting', 'running')",
            (write["ticket_id"], write["machine_id"]),
        ).fetchone()
    if machine is None:
        raise outbox.Drop("The machine was removed.")
    if ticket is None or ticket["state"] not in ("done", "closed"):
        raise outbox.Drop("The ticket is being worked on again.")
    if live:
        raise RuntimeError("A job of this ticket is still running there.")
    there = await machines.reach(engine, machine)
    code, said = await asyncio.wait_for(steps.remove(there, there.folder(write["ticket_id"])), 120)
    if code != 0:
        raise RuntimeError(f"The folder could not be removed from {machine['name']}: {steps.last_line(said, code)}")


# --- what a session sees of its jobs -------------------------------------------------------------


def of_session(store, session: sqlite3.Row, key: str) -> sqlite3.Row:
    """A job of the session's own ticket, by its key."""
    number = key.strip().upper().removeprefix("J-")
    with store.read() as conn:
        job = (
            conn.execute(
                "SELECT * FROM builds WHERE id = ? AND kind = 'job' AND ticket_id = ?",
                (int(number), session["ticket_id"]),
            ).fetchone()
            if number.isdigit()
            else None
        )
    if job is None:
        raise Refused("no_such_job", f"This ticket has no job called {key}. A job's key looks like J-12.", 404)
    return job


def view(engine: Engine, job_id: int, tail: bool = False) -> dict:
    """A job as its session sees it: its state, what holds the machine and how many are ahead."""
    with engine.store.read() as conn:
        job = conn.execute("SELECT * FROM builds WHERE id = ?", (job_id,)).fetchone()
        holding, ahead = [], 0
        if job["state"] == "waiting":
            holding = [
                {"key": key_of(r["id"]), "ticket": r["key"], "started_at": r["started_at"]}
                for r in conn.execute(
                    "SELECT b.id, b.started_at, t.key FROM builds b JOIN tickets t ON t.id = b.ticket_id "
                    "WHERE b.kind = 'job' AND b.machine_id = ? AND b.state = 'running' ORDER BY b.id",
                    (job["machine_id"],),
                )
            ]
            ahead = conn.execute(
                "SELECT count(*) FROM builds WHERE kind = 'job' AND machine_id = ? AND state = 'waiting' AND id < ?",
                (job["machine_id"], job_id),
            ).fetchone()[0]
    path = log_path(engine, job_id)
    size = path.stat().st_size if path.is_file() else 0
    out = {
        "key": key_of(job_id),
        "state": job["state"],
        "machine": job["machine_name"],
        "command": job["command"],
        "desktop": bool(job["desktop"]),
        "gets": json.loads(job["gets"]),
        "queued_at": job["queued_at"],
        "started_at": job["started_at"],
        "ended_at": job["ended_at"],
        "exit_code": job["exit_code"],
        "diagnostics": job["diagnostics"],
        "diagnostics_exit_code": job["diagnostics_exit_code"],
        "diagnostics_error": job["diagnostics_error"],
        "reason": job["reason"],
        "log_cut": bool(job["log_cut"]),
        "log_size": size,
        "holding": holding,
        "ahead": ahead,
    }
    if tail:
        out["tail"] = _piece(path, max(0, size - TAIL_SHOWN), TAIL_SHOWN, whole=False)[0]
    return out


def _piece(path: Path, after: int, most: int = PIECE, whole: bool = True) -> tuple[str, int]:
    """Some of a log from a byte offset, as text, and the offset after it. Unless told otherwise,
    it ends at the end of a character, so that no character is ever split between two pieces."""
    if not path.is_file():
        return "", after
    with open(path, "rb") as file:
        file.seek(after)
        chunk = file.read(most)
    if whole:
        for back in range(1, min(4, len(chunk)) + 1):
            byte = chunk[-back]
            if byte & 0xC0 != 0x80:  # where a character starts
                length = 1 if byte < 0x80 else 2 if byte < 0xE0 else 3 if byte < 0xF0 else 4
                chunk = chunk if length <= back else chunk[:-back]
                break
    return chunk.decode(errors="replace"), after + len(chunk)


def log_text(engine: Engine, job_id: int) -> str:
    path = log_path(engine, job_id)
    return path.read_text(errors="replace") if path.is_file() else ""


async def follow(
    engine: Engine,
    session: sqlite3.Row,
    job_id: int,
    after: int,
    seen: str | None,
    wait: float,
) -> dict:
    """Answer once the job has more output or a state the caller has not seen, or when `wait`
    seconds have passed. While the job is waiting for its machine, the session is not counted as
    working: it holds no slot, and its turn's clock is stopped.

    One request is held for a quarter of a minute at most, and the `factory` command asks again.
    So a command that was cut off stops counting as waiting within that time: the Engine has no
    other way to learn that nobody is listening any more."""
    until = time.monotonic() + max(0.0, min(wait, HOLD))
    path = log_path(engine, job_id)
    held = False
    try:
        while True:
            with engine.store.read() as conn:
                state = conn.execute("SELECT state FROM builds WHERE id = ?", (job_id,)).fetchone()["state"]
            over = state in builds.ENDED
            output, following = _piece(path, after, whole=not over)
            if output or state != seen or over or time.monotonic() >= until:
                size = path.stat().st_size if path.is_file() else 0
                return {"job": view(engine, job_id), "output": output, "next": following, "more": following < size}
            if state == "waiting" and not held:
                engine.wait_began(session["id"])
                held = True
            await asyncio.sleep(LOOK_EVERY)
    finally:
        if held:
            engine.wait_over(session["id"])


async def files(engine: Engine, job: sqlite3.Row, paths: list[str]) -> Path:
    """Fetch named files from the ticket's folder on the job's machine, as a tar archive kept in
    a file here. The caller removes the file once it has been sent."""
    wanted = checked_paths(paths) or json.loads(job["gets"])
    key = key_of(job["id"])
    if not wanted:
        raise Refused("bad_path", f"Name the files to fetch. For example: factory job get {key} build/report.txt")
    if job["state"] == "waiting":
        message = f"{key} has not run yet, so it has made no files. Wait for it: factory job wait {key}"
        raise Refused("not_yet", message, 409)
    with engine.store.read() as conn:
        machine = conn.execute("SELECT * FROM machines WHERE id = ?", (job["machine_id"],)).fetchone()
    if machine is None:
        raise Refused("no_machine", f"The machine {key} ran on was removed, so its files cannot be fetched.", 409)
    there = await machines.reach(engine, machine)
    packed = runtime(engine).jobs_dir / f"result-{secrets.token_hex(8)}.tar"
    try:
        async with asyncio.timeout(600):
            await steps.fetch(there, there.folder(job["ticket_id"]), wanted, packed, LARGEST_RESULT)
    except steps.TooLarge:
        packed.unlink(missing_ok=True)
        most = LARGEST_RESULT // 1024**2
        message = f"The files named are more than {most} MB together. Fetch fewer, or smaller ones."
        raise Refused("too_large", message, 413) from None
    except steps.Trouble as trouble:
        packed.unlink(missing_ok=True)
        message = f"The files could not be fetched from {machine['name']}: {trouble}"
        raise Refused("no_such_file", message, 404) from None
    except BaseException:
        packed.unlink(missing_ok=True)
        raise
    return packed
