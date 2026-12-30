"""The Engine's working parts: what it knows how to drive, and the loop that decides what runs.

The loop wakes when something happens (a ticket is started, an owner answers, a turn ends) and at
least every few seconds. Each time it sends any outgoing writes that are due, then starts sessions
while a slot is free: sessions an owner has just answered first, then the oldest ready ticket.
"""

from __future__ import annotations

import asyncio
import functools
import json
import pwd
import sys
import traceback
from pathlib import Path

from factory import (
    allowance,
    check_starts,
    classification,
    cleanup,
    delivery,
    evidence,
    gate,
    hooks,
    images,
    intake,
    modules,
    notify,
    outbound,
    outbox,
    providers,
    queue_waits,
    routing,
    screens,
    sessions,
    settings,
    version,
    work,
    workbench,
)
from factory.agents.base import Account
from factory.connectors.base import Change, CodeHost, Doc, Repo
from factory.connectors.local import LocalCodeHost
from factory.procs import CommandFailed, Place
from factory.store import Store, now, seconds
from factory.stream import Hub

WAKE_EVERY = 5.0  # seconds
# A session whose turns the Engine's restarts cut off this many times in a row, with no turn ending
# any other way between, is stopped instead: something about it may be what stops the Engine.
MOST_CUT_OFF_IN_A_ROW = 5
RESTARTED_AGAIN = (
    f"The Engine restarted while this session was working, {MOST_CUT_OFF_IN_A_ROW} turns in a row, so it was "
    "not carried on again."
)


def _cut_off_in_a_row(conn, session_id: int) -> int:
    """How many of a session's last turns a restart of the Engine cut off, one after the other."""
    ends = conn.execute("SELECT end_reason FROM turns WHERE session_id = ? ORDER BY n DESC", (session_id,))
    count = 0
    for end in ends:
        if end["end_reason"] != "restart":
            break
        count += 1
    return count


class Engine:
    def __init__(
        self,
        store: Store,
        data_dir: Path,
        url: str = "http://127.0.0.1:8080",
        dev: bool = False,
        agent_user: str | None = None,
        docker: workbench.Docker | None = None,
        versions: version.Versions | None = None,
    ) -> None:
        self.store, self.data_dir, self.url = store, Path(data_dir), url
        self.dev, self.agent_user = dev, agent_user
        # Which version this Engine is. Not told: a development build, which compares with nothing.
        self.versions = versions or version.Versions()
        self.gate_dir = self.data_dir / "gate"
        self.work_dir = self.data_dir / "work"
        self.bin_dir = self.data_dir / "bin"
        self.accounts_dir = self.data_dir / "accounts"
        self.local_host = LocalCodeHost(self.data_dir / "local-host")
        self.adapters = providers.adapters(dev)
        self.screens = screens.descriptions(self)
        self.modules = modules.catalog(self)
        self.module_state = {item.name: item.runtime(self.data_dir) for item in modules.PACKAGES if item.runtime}
        # How anything runs as the agent. `docker` is what a real install was told about running
        # each session in a container of its own; without it everything runs as a process here.
        containers = workbench.Containers(docker, self._limits) if docker else None
        self.agents = workbench.Agents(self.data_dir, url, agent_user, lambda: self.agent_home, containers)
        self.images = images.Images(self)  # repositories' own images: one build at a time, and those in flight
        self.cleanup = cleanup.State()  # the daily cleanup: whether one is running
        self._hosts: dict[int, CodeHost] = {}  # one per connection, made when first needed
        self.handlers = {
            outbound.WRITE: functools.partial(outbound.send, self.store),
            "forward_branch": self._forward_branch,
            "open_change": self._open_change,
            "change_text": self._change_text,
            "set_hook": self._set_hook,
            "redeliver": self._redeliver,
        }
        for kind in work.ISSUE_WRITES:  # what a ticket's issue is told: sent beside the loop, by `intake.show`
            self.handlers[kind] = functools.partial(self._to_issue, kind)
        for item in modules.PACKAGES:
            for kind, handler in item.writes.items():
                if kind in self.handlers:
                    raise ValueError(f"Duplicate outbox handler {kind}")
                self.handlers[kind] = functools.partial(handler, self)
        self.tasks: dict[int, asyncio.Task] = {}
        self.variable_names: dict[int, tuple[str, ...]] = {}  # names available to each running turn
        self.clocks: dict[int, asyncio.Timeout] = {}  # the time limit of each running turn
        self._waits: dict[int, int] = {}  # sessions waiting for a machine, and how many times over
        # What held each ticket in Up next on this pass of the loop, and why the pass started nothing,
        # if it did not (`factory.queue_waits`); and whether the periods left going by the last run are ended.
        self._held: dict[int, tuple[str, str]] = {}
        self._blocked: str | None = None
        self._queue_resumed = False
        self.running_since = now()  # when this Engine began: what entered Up next since, it saw enter
        self._time_left: dict[int, float] = {}  # what was left of a turn's limit when its wait began
        self.classifying: set[asyncio.Task] = set()
        self.beside: set[asyncio.Task] = set()  # work that runs beside the loop: ticket sources, pushes
        self._wake: asyncio.Event | None = None
        self.started_at = now()  # running since
        self.ticked_at: str | None = None  # when the loop last ran
        # What ran after each merge (`factory.after_merge`): when each record that is watched is read
        # next, and the repositories a notification said to read now.
        self.looked: dict[int, float] = {}
        self.after_merge_due: set[int] = set()
        self.busy: set[str] = set()  # passes beside the loop that are still running, by name
        # Hints for the Console's open pages. They come from the store's write path: every saved
        # transaction says which tables it wrote, so no writer has to remember to publish.
        self.hints = Hub()
        self.allowance = allowance.Allowance(self.hints)
        store.on_write = self.hints.wrote
        self.hooks = hooks.State()  # incoming notifications: what is only remembered, never kept
        self.transport = None  # how the Engine calls its own public address; tests put a stand-in here

    # --- setting up ---------------------------------------------------------------------------

    @property
    def agent_home(self) -> Path:
        if self.agent_user:
            return Path(pwd.getpwnam(self.agent_user).pw_dir)
        return self.data_dir / "home"

    def prepare(self) -> None:
        """Make the folders and rows the Engine needs, and tidy up after a restart."""
        for folder in (self.gate_dir, self.bin_dir):
            folder.mkdir(parents=True, exist_ok=True)
        self.gate_dir.chmod(0o700)
        if not self.agent_user:  # an agent user (the process way only) owns these, and they are there already
            for folder in (self.work_dir, self.agent_home, self.accounts_dir):
                folder.mkdir(parents=True, exist_ok=True)
        self.refresh_models()
        self._write_factory_command()
        containers = self.agents.containers
        if containers:
            with self.store.read() as conn:
                browser_on = modules.enabled(conn, "browser")
            asyncio.run(containers.check(browser=browser_on))
            if containers.problem:
                print(f"factory: agent sessions cannot run. {containers.problem}", flush=True)
            else:
                print(f"factory: each session runs in its own container, from {containers.docker.image}", flush=True)
                if containers.browser_problem:
                    print(f"factory: no evidence browser can be started. {containers.browser_problem}", flush=True)
        if self.dev:  # the stand-in code host is the Engine's alone, as a real one's credential would be
            self.local_host.root.mkdir(parents=True, exist_ok=True)
            self.local_host.root.chmod(0o700)
        with self.store.write() as conn:
            if self.dev:
                if not conn.execute("SELECT 1 FROM connections WHERE kind = 'local'").fetchone():
                    conn.execute(
                        "INSERT INTO connections (kind, role, label, created_at) "
                        "VALUES ('local', 'code_host', 'This server', ?)",
                        (now(),),
                    )
                providers.development_account(conn)
            settings.seed_routing(conn, self.adapters)
            classification.restarted(conn)
            routing.upgrade_conversations(conn, settings.read(conn))
            for item in modules.PACKAGES:
                if item.restart and modules.enabled(conn, item.name):
                    item.restart(self, conn)
            # Waits belong to this process. A resumed turn must count toward the slot limit
            # even if this build no longer includes the module that suspended it.
            conn.execute("UPDATE sessions SET job_wait_since = NULL WHERE job_wait_since IS NOT NULL")
            images.restarted(conn)  # a build of an image that was going is asked for again when next needed
            interrupted = conn.execute("SELECT id, ticket_id FROM sessions WHERE state = 'working'").fetchall()
            for row in interrupted:
                # The turn that was running is cut off. It keeps what it had used up to now
                # (`sessions._used`): the program's figures for the whole turn never came.
                conn.execute(
                    "UPDATE turns SET ended_at = ?, end_reason = 'restart' WHERE session_id = ? AND ended_at IS NULL",
                    (now(), row["id"]),
                )
                conn.execute("UPDATE sessions SET restarts = restarts + 1 WHERE id = ?", (row["id"],))
                if _cut_off_in_a_row(conn, row["id"]) >= MOST_CUT_OFF_IN_A_ROW:
                    sessions.close(conn, row["id"], row["ticket_id"], "failed", RESTARTED_AGAIN)
                    continue
                # Every session carries on by itself, in its own working copy. Its agent picks the thread
                # back up where it can (`sessions.run_turn`), and is told what happened. One whose first
                # turn had not begun yet starts it from the beginning. Words not yet given to the agent,
                # such as the owner's answer, are kept for it.
                conn.execute(
                    "UPDATE sessions SET state = 'queued', key_hash = NULL, "
                    "pending_message = COALESCE(pending_message, ?) WHERE id = ?",
                    (sessions.RESTARTED, row["id"]),
                )
        if containers and containers.problem is None:
            # A turn that was running when the Engine stopped may still be running in its container,
            # and so may a stand-in machine's job. Those containers go, with every one whose session
            # is over; a session that is picked up again gets a fresh one.
            sessions_in_use, _ = self.places_in_use()
            cut_off = {row["id"] for row in interrupted}
            asyncio.run(containers.sweep(sessions_in_use - cut_off, set(), everything_else=True))
        with self.store.read() as conn:
            active = modules.switches(conn)
        for item in modules.PACKAGES:
            if item.prepare and active[item.name]:
                item.prepare(self)

    def _write_factory_command(self) -> None:
        """The `factory` command sessions use: a small script on their path that calls the Engine."""
        package_parent = Path(__file__).resolve().parent.parent
        script = self.bin_dir / "factory"
        script.write_text(f'#!/bin/sh\nPYTHONPATH="{package_parent}" exec "{sys.executable}" -m factory.cli "$@"\n')
        script.chmod(0o755)

    # --- what the Engine can drive ------------------------------------------------------------

    def code_host(self, connection_id: int) -> CodeHost:
        """The code host behind a connection."""
        if connection_id in self._hosts:
            return self._hosts[connection_id]
        with self.store.read() as conn:
            row = conn.execute("SELECT id, kind, settings FROM connections WHERE id = ?", (connection_id,)).fetchone()
            if row is None:
                raise LookupError("The connection is gone.")
            make = providers.CODE_HOSTS.get(row["kind"])
            if make is None:
                raise LookupError(f"no code host of kind {row['kind']!r} is built yet")
            host = make(self, conn, row)
        self._hosts[connection_id] = host
        return host

    def forget_host(self, connection_id: int) -> None:
        """A connection changed: build its code host afresh next time."""
        self._hosts.pop(connection_id, None)

    def repo_and_host(self, repo_id: int) -> tuple[Repo, CodeHost]:
        with self.store.read() as conn:
            row = conn.execute(
                "SELECT id, host_ref, main_branch, connection_id FROM repos WHERE id = ?", (repo_id,)
            ).fetchone()
        return Repo(row["id"], row["host_ref"], row["main_branch"]), self.code_host(row["connection_id"])

    def refresh_models(self) -> None:
        """Use only the checked accounts on this installation, never the server user's CLI home."""
        with self.store.read() as conn:
            rows = conn.execute(
                "SELECT id, agent FROM accounts WHERE last_check_ok = 1 ORDER BY last_check_at DESC, id"
            ).fetchall()
        for name, adapter in self.adapters.items():
            catalogue = getattr(adapter, "catalogue", None)
            if catalogue:
                catalogue.refresh(self.accounts_dir, [r["id"] for r in rows if r["agent"] == name], adapter.models)

    def account(self, account_id: int) -> Account:
        """An account with its credential, for the turn that is about to use it."""
        with self.store.read() as conn:
            row = conn.execute(
                "SELECT a.*, s.value AS secret FROM accounts a LEFT JOIN secrets s ON s.name = a.secret_name "
                "WHERE a.id = ?",
                (account_id,),
            ).fetchone()
        folder = str(self.accounts_dir / str(account_id))
        return Account(row["id"], row["agent"], row["label"], row["kind"], folder, row["secret"])

    def _limits(self) -> dict:
        """The limits a session's container is made with, as the owner set them."""
        with self.store.read() as conn:
            config = settings.read(conn)
        return {name: config[name] for name in (*workbench.DEFAULT_LIMITS, *workbench.BROWSER_LIMITS) if name in config}

    def places_in_use(self) -> tuple[set[int], set[int]]:
        """The sessions that are not over, and the stand-in machines there are: what may still
        have a container of its own."""
        with self.store.read() as conn:
            marks = ",".join("?" * len(work.LIVE))
            live = conn.execute(f"SELECT id FROM sessions WHERE state IN ({marks})", work.LIVE).fetchall()
            local = conn.execute("SELECT id FROM machines WHERE kind = 'local'").fetchall()
        return {row["id"] for row in live}, {row["id"] for row in local}

    def session_place(self, session_id: int, workdir: Path, account: Account, image: str | None = None) -> Place:
        """Where a session's turns, and everything else the Engine runs for it, run. `image` is
        its repository's own image, where it has one (`factory.images`)."""
        return self.agents.session(session_id, workdir, account.agent, Path(account.folder), image)

    def account_place(self, account: Account) -> Place:
        """Where an agent program runs for an account outside any session."""
        return self.agents.account(account.id, account.agent, Path(account.folder))

    async def ensure_account_folder(self, account: Account, place: Place) -> None:
        """What the account's own folder must hold before a turn. The folder itself is made with the place."""
        adapter = self.adapters.get(account.agent)
        for name, content in (adapter.files(account) if hasattr(adapter, "files") else {}).items():
            # A credential file some agent programs read from the account's folder. Written there
            # as the agent, readable by that user alone, and passed on standard input, never as an argument.
            write = 'umask 077 && mkdir -p "$(dirname "$1")" && cat > "$1"'
            target = str(Path(account.folder) / name)
            await place.run(["sh", "-c", write, "sh", target], place.env(), stdin=content.encode())

    # --- the loop -----------------------------------------------------------------------------

    def poke(self) -> None:
        """Something happened: look for work now, not at the next timed wake."""
        if self._wake is not None:
            self._wake.set()

    async def run_forever(self) -> None:
        self._wake = asyncio.Event()
        while True:
            try:
                await self.tick()
            except Exception:  # noqa: BLE001 - one bad pass must not stop the loop
                traceback.print_exc()
            try:
                await asyncio.wait_for(self._wake.wait(), timeout=WAKE_EVERY)
            except TimeoutError:
                pass
            self._wake.clear()

    async def tick(self) -> None:
        self.ticked_at = now()
        # Issues and event addresses can be slow. Their writes go beside the loop below.
        with self.store.read() as conn:
            active = modules.switches(conn)
        # A smaller build leaves writes owned by absent modules pending for their return.
        paused = {key for item in modules.PACKAGES if not active[item.name] for key in item.writes}
        separate = {*work.ISSUE_WRITES, outbound.WRITE}
        await outbox.send_due(self.store, self.handlers, only=tuple(self.handlers.keys() - paused - separate))
        await delivery.watch(self)
        # A slow write or checks run can span a change to the switches.
        with self.store.read() as conn:
            active = modules.switches(conn)
        for item in modules.PACKAGES:
            if item.tick and active[item.name]:
                await item.tick(self)
        from factory import after_merge  # noqa: PLC0415 - here, not at the top: they use this module

        # Reading ticket sources and code hosts and pushing notifications wait on outside systems,
        # so they run beside the loop, never in it: a slow one must not hold up starting sessions.
        # So do building a repository's image and the daily cleanup, which wait on Docker.
        steps = (intake.poll, intake.show, notify.push_new, after_merge.watch, hooks.due, version.due, allowance.due)
        steps += tuple(m.background for m in modules.PACKAGES if active[m.name] and m.background)
        for step in (*steps, outbound.due, workbench.tend, images.due, cleanup.due):
            task = asyncio.create_task(self._beside(step))
            self.beside.add(task)
            task.add_done_callback(self.beside.discard)
        self._held, self._blocked = {}, None
        while (session_id := self._next_session()) is not None:
            task = asyncio.create_task(sessions.run_turn(self, session_id))
            self.tasks[session_id] = task
            task.add_done_callback(lambda done, sid=session_id: self._turn_over(sid, done))
        self._note_queue()

    def _note_queue(self) -> None:
        """Keep what held each ticket still in Up next after this pass (`factory.queue_waits`)."""
        with self.store.write() as conn:
            if not self._queue_resumed:
                queue_waits.resume(conn)
                self._queue_resumed = True
            config = settings.read(conn)
            active = modules.switches(conn)
            reasons = {}
            for ticket in conn.execute(
                "SELECT id, kind, prototype_first, repo_id FROM tickets WHERE state = 'ready'"
            ).fetchall():
                reasons[ticket["id"]] = (
                    queue_waits.holding(conn, ticket, active, self._blocked, config["slots"])
                    or self._held.get(ticket["id"])
                    or ("ready", "")
                )
            queue_waits.observe(conn, reasons, now(), self.running_since)

    async def _beside(self, step) -> None:
        try:
            await step(self)
        except Exception:  # noqa: BLE001 - a ticket source or a push that fails must not stop anything else
            traceback.print_exc()

    def _turn_over(self, session_id: int, task: asyncio.Task) -> None:
        self.tasks.pop(session_id, None)
        if not task.cancelled() and task.exception():
            traceback.print_exception(task.exception())
        self.poke()

    def _next_session(self) -> int | None:
        """Give a free slot to the next session, and return its id; None if there is nothing to start.

        A session that was already going comes first: one the owner answered, one whose checks
        failed, one whose account's usage limit has reset. Then tickets: priority ones, then the
        oldest. A ticket whose agent has no account free right now is passed over, not waited on."""
        with self.store.write() as conn:
            config = settings.read(conn)
            self._blocked = None
            if version.hold_for_update(self, conn, config):
                self._blocked = "update"
                return None
            # A session waiting for a connected machine's lock holds no slot, and neither does one
            # waiting for its repository's image to be built.
            working = conn.execute(
                "SELECT count(*) FROM sessions WHERE state = 'working' AND job_wait_since IS NULL "
                "AND build_wait_since IS NULL"
            ).fetchone()[0]
            if working >= config["slots"]:
                self._blocked = "slots"
                return None
            at = now()
            active = modules.switches(conn)
            queued = None
            for row in conn.execute(
                "SELECT s.id, s.ticket_id, s.agent, s.model, s.level, s.account_id, s.not_before, s.routing_request "
                "FROM sessions s WHERE s.state = 'queued' ORDER BY s.id"
            ).fetchall():
                ticket = conn.execute("SELECT * FROM tickets WHERE id = ?", (row["ticket_id"],)).fetchone()
                if modules.held(active, ticket):
                    continue
                decision = routing.resolve(self, conn, ticket, config, at, session=row)
                if decision.account_id is None:
                    self._waiting(conn, row["ticket_id"], decision.public["waiting"])
                    continue
                if not intake.can_dispatch(self, conn, row["ticket_id"]):
                    continue
                pick = decision.public["pick"]
                switching = pick["agent"] != row["agent"]
                conn.execute(
                    "UPDATE sessions SET account_id = ?, agent = ?, model = ?, level = ?, model_seen = NULL, "
                    "agent_session_id = CASE WHEN ? THEN NULL ELSE agent_session_id END, "
                    "routing_request = ?, routing = ? WHERE id = ?",
                    (decision.account_id, pick["agent"], pick["model"], pick["level"], switching,
                     decision.request, json.dumps(decision.public), row["id"]),
                )
                queued = row
                break
            if queued:
                session_id, ticket_id = queued["id"], queued["ticket_id"]
            elif config["paused"]:
                self._blocked = "paused"
                return None
            else:
                started = self._start_a_ticket(conn, config, at)
                if started is None:
                    return None
                session_id, ticket_id = started
            conn.execute("UPDATE sessions SET state = 'working', not_before = NULL WHERE id = ?", (session_id,))
            work.set_state(conn, ticket_id, "working")
            return session_id

    @staticmethod
    def _waiting(conn, ticket_id: int, why: str) -> None:
        words = f"This ticket waits: {why}"
        last = conn.execute(
            "SELECT body FROM ticket_comments WHERE ticket_id = ? AND who = 'factory' ORDER BY id DESC LIMIT 1",
            (ticket_id,),
        ).fetchone()
        if last is None or last["body"] != words:
            work.comment(conn, ticket_id, "factory", "Factory", words)

    # --- waiting for a connected machine --------------------------------------------------------
    # While a session's `factory` command waits for a machine's lock, the session is not working:
    # it holds no slot, so another session may start, and its turn's clock is stopped, so the wait
    # is not counted toward the turn's time limit. When the wait ends the session is working again
    # at once. It does not queue for a slot, so for a while more sessions may be working than there
    # are slots; no new one starts until that has passed.

    def wait_began(self, session_id: int) -> None:
        self._waits[session_id] = self._waits.get(session_id, 0) + 1
        if self._waits[session_id] > 1:
            return
        with self.store.write() as conn:
            conn.execute("UPDATE sessions SET job_wait_since = ? WHERE id = ?", (now(), session_id))
        clock = self.clocks.get(session_id)
        if clock is not None and clock.when() is not None and not clock.expired():
            self._time_left[session_id] = clock.when() - asyncio.get_running_loop().time()
            self._reschedule(clock, None)
        self.poke()  # a slot is free

    def wait_over(self, session_id: int) -> None:
        self._waits[session_id] = self._waits.get(session_id, 1) - 1
        if self._waits[session_id] > 0:
            return
        del self._waits[session_id]
        with self.store.write() as conn:
            since = conn.execute("SELECT job_wait_since FROM sessions WHERE id = ?", (session_id,)).fetchone()
            conn.execute(  # the wait is kept with the turn, in seconds: it is not working time
                "UPDATE turns SET waited_seconds = waited_seconds + ? WHERE session_id = ? AND ended_at IS NULL",
                (seconds(since["job_wait_since"]) if since else 0, session_id),
            )
            conn.execute("UPDATE sessions SET job_wait_since = NULL WHERE id = ?", (session_id,))
        left = self._time_left.pop(session_id, None)
        clock = self.clocks.get(session_id)
        if clock is not None and left is not None:
            self._reschedule(clock, asyncio.get_running_loop().time() + left)

    @staticmethod
    def _reschedule(clock: asyncio.Timeout, when: float | None) -> None:
        try:
            clock.reschedule(when)
        except RuntimeError:  # the turn is already over
            pass

    def _start_a_ticket(self, conn, config: dict, at: str) -> tuple[int, int] | None:
        """Make a session for the first ready ticket that an account is free to work on."""
        tickets = conn.execute(
            "SELECT id, project_id, parent_id, repo_id, kind, title, agent, model, level, round, prototype_first, "
            "issue, difficulty, routing_agent, classification, state FROM tickets t "
            "WHERE state = 'ready' AND NOT EXISTS ("
            "SELECT 1 FROM ticket_deps d JOIN tickets p ON p.id = d.depends_on "
            "WHERE d.ticket_id = t.id AND p.state != 'done') ORDER BY priority DESC, id"
        ).fetchall()
        accounts = routing.available_accounts(conn, at)
        active = modules.switches(conn)
        for ticket in tickets:
            if modules.held(active, ticket):
                continue
            if ticket["repo_id"] is None:
                continue
            stuck = check_starts.held(conn, ticket["repo_id"])
            if stuck:  # its repository's checks cannot run: a session now would work toward nothing
                self._waiting(conn, ticket["id"], stuck)
                continue
            decision = routing.resolve(self, conn, ticket, config, at, accounts=accounts)
            assessment = decision.public.get("classification")
            if assessment and assessment["status"] == "assessing":
                self._held[ticket["id"]] = ("other", queue_waits.ROUTING)
                continue
            if decision.assessor_id is not None:
                if len(self.classifying) < config["slots"] and intake.can_dispatch(self, conn, ticket["id"]):
                    classification.start(self, conn, ticket["id"], decision)
                self._held[ticket["id"]] = ("other", queue_waits.ROUTING)
                continue
            verified = False
            if assessment and not ticket["classification"]:
                # No call is possible. Keep the fallback even if its implementation route waits.
                if not intake.can_dispatch(self, conn, ticket["id"]):
                    self._held[ticket["id"]] = ("other", queue_waits.CHECKING_ISSUE)
                    continue
                verified = True
                classification.save(conn, ticket["id"], assessment)
            if decision.account_id is None:
                self._waiting(conn, ticket["id"], decision.public["waiting"])
                self._held[ticket["id"]] = ("other", queue_waits.NO_ACCOUNT)
                continue
            pick = decision.public["pick"]
            if not verified and not intake.can_dispatch(self, conn, ticket["id"]):
                self._held[ticket["id"]] = ("other", queue_waits.CHECKING_ISSUE)
                continue
            again = f"-{ticket['round']}" if ticket["round"] > 1 else ""
            branch = f"factory/{ticket['id']}-{work.slug(ticket['title'])}{again}"
            if ticket["issue"] is not None:
                # Ticket numbers are local. A handoff must never push into the previous factory's PR.
                install = conn.execute("SELECT value FROM meta WHERE key = 'install_id'").fetchone()[0]
                branch += f"-{install[:12]}"
            cur = conn.execute(
                "INSERT INTO sessions (ticket_id, repo_id, account_id, agent, model, level, state, branch, "
                "started_at, routing_request, routing) VALUES (?, ?, ?, ?, ?, ?, 'queued', ?, ?, ?, ?)",
                (
                    ticket["id"],
                    ticket["repo_id"],  # the one repository the ticket works in
                    decision.account_id,
                    pick["agent"],
                    pick["model"],
                    pick["level"],
                    branch,
                    at,
                    decision.request,
                    json.dumps(decision.public),
                ),
            )
            return int(cur.lastrowid), ticket["id"]
        return None

    # --- outgoing writes ----------------------------------------------------------------------

    async def pushed(self, session_id: int) -> None:
        """A session pushed to the gate: send its branch on to the code host."""
        with self.store.read() as conn:
            row = conn.execute("SELECT repo_id, branch FROM sessions WHERE id = ?", (session_id,)).fetchone()
        await self.forward(row["repo_id"], row["branch"])
        commit = await gate.head(gate.path(self.gate_dir, row["repo_id"]), row["branch"])
        with self.store.write() as conn:  # an open change now stands at the new commit
            conn.execute(
                "UPDATE changes SET head_commit = ? WHERE repo_id = ? AND branch = ?",
                (commit, row["repo_id"], row["branch"]),
            )

    async def forward(self, repo_id: int, branch: str, *, retry: bool = False) -> str:
        """Send a branch's newest commit on to the code host. Returns the write's state."""
        commit = await gate.head(gate.path(self.gate_dir, repo_id), branch)
        if not commit:
            return "dropped"
        permission = self.repo_and_host(repo_id)[1].push_permission if retry else None
        with self.store.write() as conn:
            payload = {"repo_id": repo_id, "branch": branch, "commit": commit}
            write_id = outbox.enqueue(conn, "forward_branch", payload, f"forward:{repo_id}:{branch}:{commit}")
            if retry:
                outbox.retry_failed(conn, write_id, payload, reason=permission.message if permission else None)
        return await outbox.send(self.store, self.handlers, write_id)

    async def _forward_branch(self, write: dict) -> None:
        repo, host = self.repo_and_host(write["repo_id"])
        gate_path = gate.path(self.gate_dir, repo.id)
        if await gate.head(gate_path, write["branch"]) != write["commit"]:
            raise outbox.Drop("A newer push replaced this one.")
        access = await host.git_access(repo)
        try:
            await gate.forward(gate_path, access, write["branch"], write["commit"])
        except CommandFailed as problem:
            if host.push_permission and host.push_permission.matches(problem.result.err):
                raise outbox.Drop(host.push_permission.message) from None
            raise

    async def _change_body(self, ticket_id: int, repo: Repo, host: CodeHost, body: str) -> Doc:
        """Render the same issue link and evidence on every write. Keep the agent's own text in the store."""
        text = await evidence.described(self, ticket_id, repo, host, body)
        with self.store.read() as conn:
            issue = conn.execute(
                "SELECT r.host_ref, t.issue FROM tickets t JOIN repos r ON r.id = t.repo_id "
                "JOIN connections c ON c.id = r.connection_id WHERE t.id = ? AND t.issue > 0 AND c.kind = ?",
                (ticket_id, host.kind),
            ).fetchone()
        return Doc(text, closes=(issue["host_ref"], issue["issue"]) if issue else None)

    async def _open_change(self, write: dict) -> None:
        repo, host = self.repo_and_host(write["repo_id"])
        with self.store.read() as conn:
            if conn.execute(
                "SELECT 1 FROM changes WHERE repo_id = ? AND branch = ?", (repo.id, write["branch"])
            ).fetchone():
                raise outbox.Drop("The change is already open.")
        body = await self._change_body(write["ticket_id"], repo, host, write["body"])
        change = await host.open_change(repo, write["branch"], repo.main_branch, write["title"], body)
        with self.store.write() as conn:
            opened = conn.execute(
                "INSERT INTO changes (ticket_id, repo_id, branch, host_number, url, title, body, head_commit, "
                "created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    write["ticket_id"],
                    repo.id,
                    write["branch"],
                    change.number,
                    change.url,
                    write["title"],
                    write["body"],
                    write["commit"],
                    now(),
                ),
            )
            ticket_round = write.get("ticket_round")
            if ticket_round is None:  # also deliver an open queued before the upgrade
                ticket_round = conn.execute(
                    "SELECT round FROM tickets WHERE id = ?", (write["ticket_id"],)
                ).fetchone()[0]
            evidence.bind_change(conn, write["ticket_id"], ticket_round, opened.lastrowid)
            if not body.closes:  # the issue number may have arrived while the change was opening
                delivery.link_issue(conn, write["ticket_id"])

    async def _change_text(self, write: dict) -> None:
        """Send an open change's title and text again, as they stand now: the agent's last words,
        and the ticket's evidence listed in them. Sent twice, it changes nothing."""
        with self.store.read() as conn:
            change = conn.execute("SELECT * FROM changes WHERE id = ?", (write["change_id"],)).fetchone()
        if change is None or change["merged_at"]:
            raise outbox.Drop("The change is merged, or gone.")
        repo, host = self.repo_and_host(change["repo_id"])
        body = await self._change_body(change["ticket_id"], repo, host, change["body"])
        await host.update_change(repo, Change(change["host_number"], change["url"]), change["title"], body)

    async def _to_issue(self, kind: str, write: dict) -> None:
        from factory import intake  # noqa: PLC0415 - here, not at the top, as in `tick`

        await intake.write(self, kind, write)

    async def _set_hook(self, write: dict) -> None:
        await hooks.send_hook(self, write)

    async def _redeliver(self, write: dict) -> None:
        await hooks.send_redelivery(self, write)
