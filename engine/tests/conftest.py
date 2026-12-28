import atexit
import functools
import secrets
import shutil
import socket
import tempfile
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import httpx
import pytest
import uvicorn
from fastapi.testclient import TestClient

from factory import auth, delivery, work
from factory.agents.fake import FakeAgent, demo
from factory.api import REQUEST_HEADER, create_app
from factory.engine import Engine
from factory.store import Store

PASSWORD = "a long enough password"


def pytest_collection_modifyitems(items):
    """A test that starts a whole factory (the `live` fixture, directly or through another
    fixture) is marked `whole_factory` by itself, so nobody has to remember to. Those tests take
    seconds each and nearly all of the suite's time. `pytest -m "not whole_factory"` runs the
    rest, in well under a minute. CONTRIBUTING.md says when to run which."""
    for item in items:
        if "live" in getattr(item, "fixturenames", ()):
            item.add_marker(pytest.mark.whole_factory)
        if item.get_closest_marker("whole_factory") and not item.get_closest_marker("module"):
            area = {
                "test_machines": "machines", "test_desktop": "machines", "test_browser": "browser",
                "test_discovery": "ideas", "test_previews": "ideas", "test_ideas_repo": "ideas",
            }.get(item.path.stem, "core")
            item.add_marker(pytest.mark.module(name=area))


def real_docker(test):
    """Marks a test that uses a real Docker daemon. Such tests share the daemon, so they never run
    two at a time: with `-n` they all go to one process (`--dist loadgroup` in pyproject.toml).
    They are of the slow kind too, though they start their factory without the `live` fixture."""
    return pytest.mark.xdist_group("docker")(pytest.mark.whole_factory(test))


@pytest.fixture(autouse=True, scope="session")
def _store_writes_stay_in_memory() -> Iterator[None]:
    """The stores of this test process never wait for the disk. Each read and each write the Engine
    makes opens and closes a connection, and closing the last one makes SQLite write its log back to
    the disk and wait until the disk says it has it. That wait is what keeps a store whole when the
    server loses power: no test needs it, and with several processes at once they queue for the same
    disk. What a store holds, and what each connection sees, is the same either way. The Engine
    started as a program of its own (tests/test_module_removal.py) still waits, as it does on a
    server."""
    connect = Store.connect

    def without_waiting(self: Store):
        conn = connect(self)
        conn.execute("PRAGMA synchronous = OFF")
        return conn

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(Store, "connect", without_waiting)
        yield


@functools.cache
def _migrated() -> Path:
    """A store with every migration applied, made once in each test process. Applying them all takes
    about a tenth of a second, and nearly every test needs a store: copying this one takes a
    millisecond. The migrations themselves are tested in tests/test_store.py, on stores of their own."""
    folder = Path(tempfile.mkdtemp(prefix="foreman-migrated-"))
    atexit.register(shutil.rmtree, folder, ignore_errors=True)
    Store(folder / "factory.db").migrate()  # its last connection closed, so the file holds everything
    return folder / "factory.db"


def migrated_store(path: Path) -> Store:
    """A new store at `path`, at the latest schema, as `Store(path).migrate()` would leave it."""
    shutil.copyfile(_migrated(), path)
    store = Store(path)
    store.migrate()  # nothing left to apply: this only checks the copy is at the latest schema
    return store


@pytest.fixture
def store(tmp_path) -> Store:
    return migrated_store(tmp_path / "factory.db")


@pytest.fixture
def code(store) -> str:
    """The setup code of a fresh, unclaimed install."""
    return auth.issue_setup_code(store)


@pytest.fixture
def announced() -> list[str]:
    """Setup codes the Engine printed after the first one."""
    return []


@pytest.fixture
def client(store, announced) -> TestClient:
    """A browser on the Console: it sends the header every changing request needs."""
    web = create_app(store, announce_code=announced.append)
    return TestClient(web, headers={REQUEST_HEADER: "1"})


@pytest.fixture
def owner_client(client, code) -> TestClient:
    """A browser whose owner has claimed the install and is signed in."""
    r = client.post("/api/setup/claim", json={"code": code, "name": "Sam", "password": PASSWORD})
    assert r.status_code == 200, r.text
    return client


# --- a factory in development mode ---------------------------------------------------------------
# Two ways to hold one. `desk` has nothing running: the Console's routes are called in this
# process, and the Engine's loop never runs, so no session starts. It is for a test that checks what
# a route answers, and it is fast. `live` is the whole factory: sessions run git and the `factory`
# command against the Engine over HTTP, so it starts a real server, with the loop, on a port of its
# own. Both have a fake agent and keep their repositories in a temp folder.


class Factory:
    """A factory in development mode, its owner signed in on `http`."""

    def __init__(self, engine: Engine, http: httpx.Client) -> None:
        self.engine, self.store, self.http = engine, engine.store, http
        code = auth.issue_setup_code(self.store)
        claimed = self.http.post("/api/setup/claim", json={"code": code, "name": "Sam", "password": PASSWORD})
        assert claimed.status_code == 200, claimed.text

    @property
    def fake(self) -> FakeAgent:
        return self.engine.adapters["fake"]

    def project(self, name: str = "Demo") -> dict:
        """A project with one repository, kept on the stand-in code host. Adding the repository
        makes the project, named after it; it is then given the name asked for."""
        repo = f"{work.slug(name)}-{secrets.token_hex(3)}"
        made = self.http.post("/api/projects", json={"repos": [repo]})
        assert made.status_code == 200, made.text
        [project] = made.json()["projects"]
        named = self.http.post(f"/api/projects/{project['id']}/rename", json={"name": name})
        assert named.status_code == 200, named.text
        return named.json()["project"]

    def ticket(
        self, project_id: int, title: str = "Add a line", wanted: str = "Add one line.", start: bool = True
    ) -> dict:
        asked = {"project_id": project_id, "title": title, "wanted": wanted, "start": start}
        made = self.http.post("/api/tickets", json=asked)
        assert made.status_code == 200, made.text
        return made.json()["ticket"]

    def view(self, ticket_id: int) -> dict:
        return self.http.get(f"/api/tickets/{ticket_id}").json()["ticket"]

    def events(self, session_id: int) -> list[dict]:
        return self.http.get(f"/api/sessions/{session_id}/events").json()["events"]

    def host_repo(self, project: dict) -> Path:
        """The project's repository on the stand-in code host."""
        return self.engine.local_host.path(project["repos"][0]["host_ref"])


class Live(Factory):
    """A factory that is really running, at `base`."""

    def __init__(self, engine: Engine, base: str) -> None:
        self.base = base
        # Plain HTTP on loopback, so no certificate bundle is loaded.
        super().__init__(engine, httpx.Client(base_url=base, headers={REQUEST_HEADER: "1"}, timeout=30, verify=False))

    def wait(self, ticket_id: int, *states: str, timeout: float = 30) -> dict:
        """The ticket, once it is in one of `states`."""
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            ticket = self.view(ticket_id)
            if ticket["state"] in states:
                return ticket
            time.sleep(0.05)
        raise AssertionError(f"ticket {ticket_id} is still {ticket['state']} after {timeout}s: {ticket}")


def bound(host: str = "127.0.0.1") -> socket.socket:
    """A socket bound to a free port, for `serving`. Tests run in several processes at once, so
    the port is never found, let go and bound again later: another process could take it in
    between. The socket that found it is the one the server listens on."""
    listening = socket.socket()
    listening.bind((host, 0))
    return listening


@contextmanager
def serving(web, listening: socket.socket) -> Iterator[None]:
    """A real server for `web` on a socket from `bound`, for as long as the block runs."""
    server = uvicorn.Server(uvicorn.Config(web, log_level="warning"))
    thread = threading.Thread(target=server.run, kwargs={"sockets": [listening]}, daemon=True)
    thread.start()
    deadline = time.monotonic() + 10
    while not server.started and time.monotonic() < deadline:
        time.sleep(0.02)
    try:
        assert server.started, "the Engine did not start"
        yield
    finally:
        server.should_exit = True
        thread.join(timeout=10)
        listening.close()


def _engine(data_dir: Path, base: str) -> Engine:
    (data_dir / "store").mkdir()
    store = migrated_store(data_dir / "store" / "factory.db")
    engine = Engine(store, data_dir, base, dev=True)
    engine.prepare()
    engine.adapters["fake"].script = functools.partial(demo, pause=0)  # no need to watch it work here
    return engine


@pytest.fixture
def desk(tmp_path) -> Factory:
    """A factory with nothing running: no server, no loop, so no session ever starts. A ticket
    made here stays as it was made. Use `live` for anything a session or the loop has to do."""
    engine = _engine(tmp_path, "http://127.0.0.1:8080")
    return Factory(engine, TestClient(create_app(engine.store, engine=engine), headers={REQUEST_HEADER: "1"}))


@pytest.fixture
def live(tmp_path, monkeypatch) -> Iterator[Live]:
    monkeypatch.setenv("A_SECRET_OF_THE_ENGINE", "must never reach a session")
    # The loop looks at the checks of waiting changes by its own clock, and that clock is the
    # module's: every factory a test process starts shares it. Left alone, whether the loop looks
    # during a test depends on the tests before it, and it may look before the test does or at the
    # same moment. So here the loop's next look is a year away. A test looks itself, with
    # `delivery.watch(engine, force=True)`, or sets `LOOK_EVERY` to let the loop look.
    monkeypatch.setattr(delivery, "LOOK_EVERY", 365 * 24 * 3600.0)
    monkeypatch.setattr(delivery, "_last_look", time.monotonic())
    listening = bound()
    base = f"http://127.0.0.1:{listening.getsockname()[1]}"
    engine = _engine(tmp_path, base)
    with serving(create_app(engine.store, engine=engine), listening):
        yield Live(engine, base)
