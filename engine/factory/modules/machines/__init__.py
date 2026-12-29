import asyncio
from pathlib import Path
from typing import TYPE_CHECKING, cast

from factory.auth import Attempts
from factory.modules import Module, Runtime, Setting

if TYPE_CHECKING:
    from .connect import Verification
    from .join import Join


class State(Runtime):
    def __init__(self, data: Path):
        super().__init__(data)
        self.jobs_dir = data / "jobs"
        self.ssh_dir = data / "ssh"
        self.shots_dir = data / "machines"
        self.key_lock = asyncio.Lock()
        self.machine_locks: dict[int, asyncio.Lock] = {}
        self.verifications: dict[tuple[int, int], Verification] = {}
        self.joins: dict[int, Join] = {}
        self.join_attempts = Attempts()
        self.job_cancels: dict[int, str] = {}

    def prepare(self):
        for folder in (self.jobs_dir, self.ssh_dir):
            folder.mkdir(parents=True, exist_ok=True, mode=0o700)
            folder.chmod(0o700)


def runtime(engine) -> State:
    return cast(State, engine.module_state["machines"])


def needs(engine, conn):
    if not conn.execute("SELECT 1 FROM machines").fetchone():
        return ["Add a machine under Settings, Machines to run jobs there."]
    return []


def busy(conn):
    if conn.execute("SELECT 1 FROM builds WHERE kind = 'job' AND state IN ('waiting', 'running')").fetchone():
        return "Wait for queued and running jobs to finish, or cancel them first."
    return None


def restart(engine, conn):
    from . import jobs

    runtime(engine).prepare()
    jobs.restarted(conn)


def before_switch(engine, on):
    if on:
        runtime(engine).prepare()


async def switched(engine, on):
    if not on:
        runtime(engine).joins.clear()


async def tick(engine):
    from . import jobs

    await jobs.tick(engine)


async def remove_folder(engine, write):
    from factory import modules, outbox

    from . import jobs

    with engine.store.read() as conn:
        if not modules.enabled(conn, "machines"):
            raise outbox.Paused
    await jobs.remove_folder(engine, write)


def listing(conn, session):
    from . import machines

    if session is None:
        return machines.listing(conn)
    return machines.listing_for(conn, machines.project_of(conn, session))


MODULE = Module(
    "machines",
    "Connected machines",
    "Run jobs and take desktop pictures on machines you connect.",
    routes=(
        "/api/machines",
        "/join",
        "/api/builds",
        "/api/jobs",
        "/session-api/machines",
        "/session-api/jobs",
        "/session-api/desktop",
    ),
    commands=("machines", "run", "job wait", "job show", "job get", "job cancel", "desktop screenshot"),
    settings={
        "job_minutes": Setting(
            60, "minutes", "How long one job on a connected machine may run before it is stopped.", "Settings, Limits"
        ),
    },
    runtime=State,
    needs=needs,
    busy=busy,
    before_switch=before_switch,
    switched=switched,
    restart=restart,
    tick=tick,
    writes={"remove_folder": remove_folder},
    machine_list=listing,
    count=lambda conn: conn.execute("SELECT COUNT(*) FROM machines").fetchone()[0],
    counted="machines",
)
