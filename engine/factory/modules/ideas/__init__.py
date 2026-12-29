import asyncio
from pathlib import Path
from typing import cast

from factory.modules import Module, Runtime

LOCAL_IDEAS = "ideas"
SCRIPT_PATH = "/previews/factory.js"


class State(Runtime):
    def __init__(self, data: Path):
        super().__init__(data)
        self.prototypes_dir = data / "prototypes"
        self.prototypes_lock = asyncio.Lock()
        self.sending_snapshots: set[int] = set()


def runtime(engine) -> State:
    return cast(State, engine.module_state["ideas"])


def needs(engine, conn):
    from factory import work

    return [] if work.ideas_repo(conn) else [
        "Choose an ideas repository under Settings → Modules → Ideas and prototypes."
    ]


def restart(engine, conn):
    from factory import work
    from factory.connectors.local import MAIN

    if engine.dev and work.ideas_repo(conn) is None:
        local = conn.execute("SELECT id FROM connections WHERE kind = 'local'").fetchone()
        work.choose_ideas_repo(conn, local["id"], LOCAL_IDEAS, MAIN)


def prepare(engine):
    from . import previews

    if engine.dev and not engine.local_host.path(LOCAL_IDEAS).exists():
        asyncio.run(engine.local_host.create_repo(LOCAL_IDEAS, "Ideas"))
    with engine.store.read() as conn:
        loose = conn.execute("SELECT 1 FROM previews WHERE folder IS NULL LIMIT 1").fetchone()
    if loose:
        asyncio.run(previews.adopt(engine))


def ticket(conn, row):
    from . import discovery

    return discovery.view(conn, row)


async def push_prototypes(engine, write: dict) -> None:
    """Send the prototypes on to the ideas repository, with the Engine's own credential."""
    from factory import modules, outbox, work

    from . import previews

    with engine.store.read() as conn:
        if not modules.enabled(conn, "ideas"):
            raise outbox.Paused
        chosen = work.ideas_repo(conn)
    if chosen is None or chosen["repo_id"] != write["repo_id"]:
        raise outbox.Drop("The ideas repository is no longer the one this was for.")
    repo, host = engine.repo_and_host(chosen["repo_id"])
    access = await host.git_access(repo)
    async with runtime(engine).prototypes_lock:
        with engine.store.read() as conn:
            if not modules.enabled(conn, "ideas"):
                raise outbox.Paused
        await previews.push(runtime(engine).prototypes_dir, access)


def private_link(conn, preview_id):
    from . import sharing

    return sharing.private_link(conn, preview_id)


MODULE = Module(
    "ideas",
    "Ideas and prototypes",
    "Explore ideas, publish prototypes and turn an idea into a plan.",
    routes=(
        "/api/ideas-repository",
        "/api/build-targets",
        "/api/rounds",
        "/previews",
        "/api/prototypes",
        "/session-api/evidence/design",
        "/api/tickets/{ticket_id}/design",
        "/session-api/preview",
        "/session-api/round",
        *(
            f"/api/tickets/{{ticket_id}}/{action}"
            for action in ("shelve", "resume", "build", "plan-now", "one-ticket", "start-plan")
        ),
    ),
    tickets=("idea", "plan"),
    commands=("preview publish", "round publish", "evidence design"),
    runtime=State,
    needs=needs,
    restart=restart,
    prepare=prepare,
    writes={"push_prototypes": push_prototypes},
    ticket=ticket,
    private_link=private_link,
    meta={"prototype_script": SCRIPT_PATH},
)
