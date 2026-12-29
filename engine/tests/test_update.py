"""Updating the factory: the helper's steps against a stand-in for Docker, the look for a newer
version against a stand-in for the registry, and the owner's routes.

Nothing here needs Docker, and nothing reaches a registry: the look leaves through
`httpx.MockTransport`.
"""

import asyncio
import json
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from factory import __version__, notify, update, version
from factory.api import REQUEST_HEADER, create_app
from factory.config import store_file
from factory.engine import Engine
from factory.procs import Result
from factory.version import Versions

PASSWORD = "a long enough password"
REGISTRY = "ghcr.io/example/foreman"
OLD, NEW = "336ad9c", "abc1234"
COMMIT = NEW + "0" * 33  # the new version's commit, in full
SECRET = "a-value-that-must-not-be-on-a-command-line"


def after(argv: list[str], flag: str) -> list[str]:
    return [argv[i + 1] for i, word in enumerate(argv) if word == flag]


class FakeDocker:
    """A stand-in for Docker's client: it writes down what it is asked and answers as Docker would
    for one Engine container, started as `deploy/install.sh` starts it."""

    def __init__(self, data: Path, published: bool = True) -> None:
        baked = ["PATH=/app/.venv/bin:/usr/bin", f"FACTORY_DATA={data}", "FACTORY_PORT=8080",
                 "FACTORY_WORKBENCH_IMAGE=foreman-workbench:local", "FACTORY_BROWSER_IMAGE=foreman-browser:local",
                 f"FACTORY_REGISTRY={REGISTRY}"]  # fmt: skip
        baked += ["FACTORY_PUBLISHED=1"] if published else []
        self.images = {
            "sha256:old": {"Id": "sha256:old", "Config": {"Env": [*baked, f"FACTORY_BUILD={OLD}"], "User": "engine"}},
            "sha256:new": {
                "Id": "sha256:new",
                "Config": {
                    "Env": [*baked, f"FACTORY_BUILD={NEW}"],
                    "User": "engine",
                    "Labels": {update.REVISION: COMMIT} if published else None,
                },
            },
        }
        self.images[f"{REGISTRY}:main"] = self.images["sha256:new"]
        started = ["FACTORY_DEV=", "FACTORY_CONTAINER=factory", "FACTORY_DATA_VOLUME=factory-data",
                   f"FACTORY_WORKBENCH_IMAGE={REGISTRY}-workbench:old", f"FACTORY_BROWSER_IMAGE={REGISTRY}-browser:old",
                   f"A_SETTING_OF_THE_OWNERS={SECRET}"]  # fmt: skip
        own = f"FACTORY_BUILD={OLD}"
        self.containers = {
            "factory": {
                "Image": "sha256:old",
                "Config": {"Image": f"{REGISTRY}:main", "User": "engine", "Env": [*baked, own, *started]},
                "HostConfig": {
                    "Binds": [f"factory-data:{data}", "/var/run/docker.sock:/var/run/docker.sock"],
                    "PortBindings": {"8080/tcp": [{"HostIp": "", "HostPort": "9000"}]},
                    "GroupAdd": ["999"],
                    "RestartPolicy": {"Name": "unless-stopped", "MaximumRetryCount": 0},
                    "Init": True,
                    "NetworkMode": "default",
                },
            }
        }
        self.asked: list[list[str]] = []
        self.passed: list[dict | None] = []
        self.healthy, self.fail, self.on_run = True, set(), lambda: None
        self.states: dict[str, str] = {}  # a container's state, where it is not `exited`

    def words(self) -> list[str]:
        return [" ".join(args[:2] if args[0] in ("container", "image") else args[:1]) for args in self.asked]

    def __call__(self, *args: str, env: dict | None = None) -> Result:
        self.asked.append(list(args))
        self.passed.append(env)
        if args[0] in self.fail:
            return Result(1, "", f"{args[0]} failed")
        if args[:2] in (("container", "inspect"), ("image", "inspect")):
            found = (self.containers if args[0] == "container" else self.images).get(args[-1])
            if found is None:
                return Result(1, "", "No such object")
            return Result(0, "running\n" if "--format" in args else json.dumps([found]), "")
        if args[0] == "ps":
            names = [name for name in self.containers if name != "factory"]
            return Result(0, "".join(f"{name} {self.states.get(name, 'exited')}\n" for name in names), "")
        if args[0] == "rename":
            self.containers[args[2]] = self.containers.pop(args[1])
        if args[0] == "rm":
            self.containers.pop(args[-1], None)
        if args[0] == "run":
            self.containers[after(list(args), "--name")[0]] = {"made": list(args)}
            self.on_run()
        if args[0] == "exec":
            return Result(0 if self.healthy else 1, "", "")
        if args[0] == "logs":
            return Result(0, "factory: starting\nfactory: This store is at schema 99\n", "")
        return Result(0, "", "")


@pytest.fixture
def data(tmp_path, monkeypatch) -> Path:
    # This fixture uses plain text to check byte-for-byte restoration of the store and its log.
    monkeypatch.setattr(update.modules, "browser_enabled", lambda _: True)
    store = store_file(tmp_path)
    store.parent.mkdir()
    store.write_text("the store as it was")
    store.with_name(store.name + "-wal").write_text("its log")
    return tmp_path


# --- what is carried over ---------------------------------------------------------------------------


def test_only_what_the_container_was_started_with_is_carried_over():
    image = ["PATH=/usr/bin", "FACTORY_BUILD=336ad9c", "FACTORY_PORT=8080", "FACTORY_WORKBENCH_IMAGE=workbench:local"]
    container = [*image[:3], "FACTORY_WORKBENCH_IMAGE=mine:1", "FACTORY_DEV=", "FACTORY_CONTAINER=factory", "X=a=b"]

    carried = update.started_with(container, image)

    # The build the old image baked in is not there, so the new image's own holds. What the start
    # named is, also an empty value, one with `=` in it, and one that overrode the image's.
    kept = {"FACTORY_WORKBENCH_IMAGE": "mine:1", "FACTORY_DEV": "", "FACTORY_CONTAINER": "factory", "X": "a=b"}
    assert carried == kept
    assert update.started_with(None, None) == {}


def test_the_helper_gets_the_socket_the_data_and_the_engines_group_and_nothing_else(data):
    docker = FakeDocker(data)

    name = update.launch(docker, "factory", "sha256:new")

    argv = docker.asked[-1]
    assert name == "factory-update" and argv[:2] == ["run", "--detach"] and after(argv, "--name") == ["factory-update"]
    assert after(argv, "--volume") == ["/var/run/docker.sock:/var/run/docker.sock", f"factory-data:{data}"]
    assert after(argv, "--group-add") == ["999"] and after(argv, "--network") == ["none"]
    assert after(argv, "--label") == ["foreman.factory=factory", "foreman.kind=update"]
    assert "--user" not in argv and "--privileged" not in argv  # the new image's own user, which is the Engine's
    assert argv[argv.index("--entrypoint") :] == [
        "--entrypoint", "python", "sha256:new", "-m", "factory.update", "run", "--container", "factory",
        "--image", "sha256:new",
    ]  # fmt: skip
    assert SECRET not in " ".join(argv)  # none of the Engine's environment

    docker.states["factory-update"] = "running"
    with pytest.raises(update.Stopped, match="already running"):
        update.launch(docker, "factory", "sha256:new")
    docker.containers.pop("factory-update")
    docker.containers["factory-previous"] = {}
    with pytest.raises(update.Stopped, match="factory-previous"):  # reported, and never removed
        update.launch(docker, "factory", "sha256:new")
    assert "factory-previous" in docker.containers


# --- the routine ------------------------------------------------------------------------------------


def test_an_update_replaces_the_container_as_it_was_started_and_keeps_a_copy_of_the_store(data):
    docker, said = FakeDocker(data), []

    ok = update.run(docker, "factory", "sha256:new", said.append, lambda _: None)

    assert ok and said[-1] == f"The factory was updated from {OLD} to {NEW}."
    assert docker.words() == [
        "container inspect", "image inspect", "image inspect",  # the running container, its image, the new image
        "pull", "pull",  # the two images published from the new version's commit
        "ps", "stop", "rename", "run", "exec", "rm",
    ]  # fmt: skip
    pulled = [args[-1] for args in docker.asked[3:5]]
    assert pulled == [f"{REGISTRY}-workbench:{COMMIT}", f"{REGISTRY}-browser:{COMMIT}"]
    assert docker.asked[6] == ["stop", "--time", "30", "factory"]
    assert docker.asked[7] == ["rename", "factory", "factory-previous"] and docker.asked[-1][-1] == "factory-previous"

    run, passed = docker.asked[8], docker.passed[8]
    assert run[-1] == "sha256:new" and after(run, "--name") == ["factory"] and "--init" in run
    assert after(run, "--publish") == ["9000:8080/tcp"] and after(run, "--restart") == ["unless-stopped"]
    assert after(run, "--volume") == [f"factory-data:{data}", "/var/run/docker.sock:/var/run/docker.sock"]
    assert after(run, "--group-add") == ["999"]
    # What it was started with, by name; the two images are the new version's; nothing the old image baked in.
    assert sorted(after(run, "--env")) == sorted(passed) and "FACTORY_BUILD" not in passed and "PATH" not in passed
    assert passed["FACTORY_WORKBENCH_IMAGE"] == f"{REGISTRY}-workbench:{COMMIT}"
    assert passed["FACTORY_BROWSER_IMAGE"] == f"{REGISTRY}-browser:{COMMIT}"
    assert passed["FACTORY_DATA_VOLUME"] == "factory-data" and passed["FACTORY_DEV"] == ""
    assert passed["A_SETTING_OF_THE_OWNERS"] == SECRET and SECRET not in " ".join(run)  # never on a command line

    (copy,) = (data / "updates").glob("store-*")
    assert copy.name.endswith(f"-{OLD}") and (copy / "factory.db").read_text() == "the store as it was"
    assert (copy / "factory.db-wal").read_text() == "its log" and not (copy / "factory.db-shm").exists()
    assert oct(copy.stat().st_mode & 0o777) == "0o700"
    state = update.state(data)
    assert not state["running"] and state["last"]["ok"] and (state["last"]["from"], state["last"]["to"]) == (OLD, NEW)


def test_a_version_that_does_not_answer_is_removed_and_the_old_one_comes_back_with_its_store(data):
    docker, said = FakeDocker(data), []
    docker.healthy = False
    store = store_file(data)

    def the_new_version_changes_the_store() -> None:
        store.write_text("brought up to date by the new version")
        store.with_name(store.name + "-shm").write_text("left by the new version")

    docker.on_run = the_new_version_changes_the_store

    ok = update.run(docker, "factory", "sha256:new", said.append, lambda _: None)

    assert not ok
    assert docker.words()[-5:] == ["container inspect", "logs", "rm", "rename", "start"]
    assert docker.asked[-3] == ["rm", "--force", "factory"]  # the new one
    assert docker.asked[-2:] == [["rename", "factory-previous", "factory"], ["start", "factory"]]
    assert docker.containers["factory"]["Image"] == "sha256:old" and "factory-previous" not in docker.containers
    assert store.read_text() == "the store as it was" and not store.with_name(store.name + "-shm").exists()
    last = update.state(data)["last"]
    assert not last["ok"] and f"went back to {OLD}" in last["message"]
    assert "did not answer within a minute" in last["message"]
    assert "schema 99" in last["log"] and "schema 99" in last["message"]  # why, from the new version's own log
    assert not update.state(data)["running"]


def test_a_version_built_from_a_clone_keeps_its_image_names_and_a_failed_pull_changes_nothing(data):
    built = FakeDocker(data, published=False)
    assert update.run(built, "factory", "sha256:new", lambda _: None, lambda _: None)
    assert "pull" not in built.words()
    assert built.passed[built.words().index("run")]["FACTORY_WORKBENCH_IMAGE"] == f"{REGISTRY}-workbench:old"

    docker = FakeDocker(data)
    docker.fail = {"pull"}
    assert not update.run(docker, "factory", "sha256:new", lambda _: None, lambda _: None)
    assert "stop" not in docker.words() and "factory" in docker.containers
    assert "Nothing was changed" in update.state(data)["last"]["message"]


def test_the_newest_three_copies_of_the_store_are_kept(data):
    for stamp in ("2026-12-01T000000Z-a", "2026-12-02T000000Z-b", "2026-12-03T000000Z-c", "2026-12-04T000000Z-d"):
        update.copy_store(data, stamp)

    assert update.rotate(data) == ["store-2026-12-01T000000Z-a"]
    assert sorted(path.name for path in (data / "updates").glob("store-*")) == [
        "store-2026-12-02T000000Z-b", "store-2026-12-03T000000Z-c", "store-2026-12-04T000000Z-d",
    ]  # fmt: skip


def test_an_update_that_never_finished_is_a_failed_one_after_ten_minutes(data):
    assert update.state(data) == {"running": False, "last": None}
    update.begin(data, OLD, NEW)
    assert update.state(data)["running"]

    marker = data / "updates" / update.MARKER
    marker.write_text(json.dumps({"at": "2026-12-01T00:00:00Z", "from": OLD, "to": NEW}))
    state = update.state(data)
    assert not state["running"] and not state["last"]["ok"] and "never finished" in state["last"]["message"]

    update.end(data, OLD, NEW, True, "Done.")
    assert update.state(data)["last"]["message"] == "Done." and not marker.exists()


# --- looking for a newer version ----------------------------------------------------------------------

CHANGES = f"{NEW} Add the thing\nbbb2222 Fix the other thing\n{OLD} Start\nccc3333 Before that"
LABELS = {update.REVISION: COMMIT, version.CREATED: "2026-12-21T02:00:00Z", version.CHANGES: CHANGES}


def registry(monkeypatch, labels: dict | None = LABELS, index: bool = False, status: int = 0, down: bool = False):
    """A stand-in for the registry, and every request it was sent."""
    seen: list[httpx.Request] = []

    def answer(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        path = request.url.path
        if down:
            raise httpx.ConnectError("no route", request=request)
        if path == "/token":
            return httpx.Response(200, json={"token": "anybody"})
        if status:
            return httpx.Response(status, json={"errors": [{"code": "UNAUTHORIZED"}]})
        if path.endswith("/manifests/main") and index:
            listed = [("sha256:note", "unknown"), ("sha256:arm", "arm64"), ("sha256:amd", "amd64")]
            manifests = [
                {"digest": digest, "platform": {"os": "linux" if made != "unknown" else made, "architecture": made}}
                for digest, made in listed
            ]
            return httpx.Response(200, json={"manifests": manifests})
        if path.endswith(("/manifests/main", "/manifests/sha256:amd")):
            return httpx.Response(200, json={"config": {"digest": "sha256:cfg"}})
        if path.endswith("/blobs/sha256:cfg"):
            return httpx.Response(200, json={"config": {"Labels": labels}})
        return httpx.Response(404)

    monkeypatch.setattr(version, "TRANSPORT", httpx.MockTransport(answer))
    return seen


def test_the_look_reads_the_published_images_labels_and_says_nothing_about_this_install(monkeypatch):
    seen = registry(monkeypatch)

    said = asyncio.run(version.published(REGISTRY))

    assert said["revision"] == COMMIT and said["created"] == "2026-12-21T02:00:00Z"
    assert said["changes"][0] == {"build": NEW, "subject": "Add the thing"} and len(said["changes"]) == 4
    assert [request.url.path for request in seen] == [
        "/token", "/v2/example/foreman/manifests/main", "/v2/example/foreman/blobs/sha256:cfg",
    ]  # fmt: skip
    assert seen[0].url.params["scope"] == "repository:example/foreman:pull" and "authorization" not in seen[0].headers
    for request in seen:  # a general client name, and nothing else of the install: no build, no address
        assert request.headers["user-agent"] == "foreman" and OLD not in str(request.url) + str(request.headers)
        assert request.method == "GET" and not request.content

    seen = registry(monkeypatch, index=True)  # a tag that is an index: the image for linux/amd64 is one step further
    assert asyncio.run(version.published(REGISTRY))["revision"] == COMMIT
    assert [request.url.path.rsplit("/", 1)[-1] for request in seen] == ["token", "main", "sha256:amd", "sha256:cfg"]


def test_each_way_the_look_can_fail_is_said_in_a_sentence(monkeypatch):
    for status in (401, 403, 404):
        registry(monkeypatch, status=status)
        with pytest.raises(version.Unreadable, match=f"{REGISTRY}:main.*{status}") as problem:
            asyncio.run(version.published(REGISTRY))
        assert ("not found" if status == 404 else "anonymous") in str(problem.value)
    registry(monkeypatch, down=True)
    with pytest.raises(version.Unreadable, match="could not be reached"):
        asyncio.run(version.published(REGISTRY))
    registry(monkeypatch, status=500)
    with pytest.raises(version.Unreadable, match="answered 500"):
        asyncio.run(version.published(REGISTRY))
    registry(monkeypatch, labels=None)
    with pytest.raises(version.Unreadable, match="no revision label"):
        asyncio.run(version.published(REGISTRY))


def test_what_changed_is_the_commits_listed_before_this_engines_own():
    said = {"revision": COMMIT, "created": "2026-12-21T02:00:00Z", "changes": version._changes(CHANGES)}

    found = version.newer(Versions(OLD), said)
    assert found["build"] == NEW and found["behind"] == 2 and not found["more"]
    assert found["built_at"] == "2026-12-21T02:00:00Z"
    assert [change["build"] for change in found["changes"]] == [NEW, "bbb2222"]

    assert version.newer(Versions(NEW), said) is None  # the same version, by its short form
    assert version.newer(Versions("dev"), said) is None and version.newer(Versions(OLD), None) is None
    lost = version.newer(Versions("fff9999", "2026-12-01T00:00:00Z"), said)  # not among those listed
    assert lost["behind"] is None and lost["more"] and len(lost["changes"]) == 4
    assert version.newer(Versions("fff9999", "2026-12-22T00:00:00Z"), said) is None  # made later: ahead of it


# --- the owner's routes -------------------------------------------------------------------------------


def console(store, tmp_path, versions: Versions | None = None) -> tuple[TestClient, Engine]:
    engine = Engine(store, tmp_path, versions=versions)
    engine.prepare()
    client = TestClient(create_app(store, engine=engine), headers={REQUEST_HEADER: "1"})
    return client, engine


def signed_in(client: TestClient, code: str) -> TestClient:
    claimed = client.post("/api/setup/claim", json={"code": code, "name": "Sam", "password": PASSWORD})
    assert claimed.status_code == 200, claimed.text
    return client


def test_the_version_is_shown_to_an_owner_and_a_development_build_compares_with_nothing(store, tmp_path, code):
    client, _ = console(store, tmp_path)
    for method, path in (("GET", "/api/version"), ("POST", "/api/version/check"), ("POST", "/api/version/update")):
        assert client.request(method, path).status_code == 401  # an owner's, each of them
    signed_in(client, code)

    shown = client.get("/api/version").json()
    assert shown == {
        "build": "dev",
        "built_at": None,
        "installed": "built",
        "check": {"enabled": True, "at": None, "successful_at": None, "ok": None, "message": ""},
        "newer": None,
        "update": {
            "automatic": False, "supported": False, "can": False, "why_not": version.BUILT,
            "running": False, "working_sessions": 0, "last": None,
        },
    }
    looked = client.post("/api/version/check").json()["check"]  # nothing is asked of any registry
    assert looked["ok"] is False and looked["message"] == version.DEV_BUILD and looked["at"]

    off = client.put("/api/version/check", json={"enabled": False}).json()
    assert off["check"]["enabled"] is False and client.get("/api/settings").json()["settings"]["version_check"] is False
    assert client.put("/api/version/check", json={}).status_code == 400


def test_the_button_is_refused_with_a_sentence_when_it_cannot_be_used(store, tmp_path, code, monkeypatch):
    def refused(client: TestClient) -> tuple[int, str]:
        answer = client.post("/api/version/update")
        return answer.status_code, answer.json()["error"]["code"]

    client, engine = console(store, tmp_path, Versions(OLD))  # built from a clone
    signed_in(client, code)
    assert refused(client) == (409, "built_from_clone")
    assert "deploy/update.sh" in client.get("/api/version").json()["update"]["why_not"]

    engine.versions = Versions(OLD, published=True, registry=REGISTRY)  # published, and no Docker socket
    assert refused(client) == (409, "no_docker")

    monkeypatch.setattr(version, "_docker", lambda engine: FakeDocker(tmp_path))
    seen = registry(monkeypatch, labels=LABELS | {update.REVISION: OLD + "0" * 33})
    assert refused(client) == (409, "nothing_newer") and seen  # it asked the registry before saying so
    assert client.get("/api/version").json()["update"]["why_not"] == version.NEWEST

    registry(monkeypatch)
    shown = client.post("/api/version/check").json()
    assert shown["newer"]["build"] == NEW and shown["newer"]["behind"] == 2 and shown["update"]["can"]
    assert shown["installed"] == "published" and shown["check"]["ok"] is True

    engine.versions.left = ("factory-previous",)  # what an update that did not finish left behind
    assert refused(client) == (409, "left_over")
    engine.versions.left = ()
    update.begin(tmp_path, OLD, NEW)
    assert refused(client) == (409, "already_running") and client.get("/api/version").json()["update"]["running"]


def test_the_button_pulls_the_new_image_and_starts_the_helper_from_it_by_its_id(store, tmp_path, monkeypatch):
    engine = Engine(store, tmp_path, versions=Versions(OLD, published=True, registry=REGISTRY))
    docker = FakeDocker(tmp_path)
    engine.agents.containers = type("Way", (), {"docker": type("Told", (), {"engine": "factory"})()})()
    monkeypatch.setattr(version, "_docker", lambda engine: docker)
    registry(monkeypatch)

    async def press() -> dict:
        await version.look(engine)
        await version.start(engine)
        shown = version.view(engine)
        await asyncio.gather(*engine.beside)
        return shown

    shown = asyncio.run(press())

    assert shown["update"]["running"] and not shown["update"]["can"]  # answered before anything was pulled
    assert docker.asked[0] == ["pull", "--quiet", f"{REGISTRY}:main"]
    helper = docker.asked[-1]
    assert after(helper, "--name") == ["factory-update"] and helper[-1] == "sha256:new"  # by its id, not the tag
    assert update.state(tmp_path)["running"] and not engine.versions.starting  # the helper takes it from here

    docker.fail = {"pull"}  # the image cannot be pulled: said, and nothing is left running
    docker.containers.pop("factory-update")
    (tmp_path / "updates" / update.MARKER).unlink()
    asyncio.run(press())
    last = update.state(tmp_path)
    assert not last["running"] and not last["last"]["ok"] and "could not be pulled" in last["last"]["message"]


def test_what_an_update_left_behind_is_reported_and_a_helper_that_is_over_is_removed(store, tmp_path, monkeypatch):
    engine = Engine(store, tmp_path, versions=Versions(OLD, published=True, registry=REGISTRY))
    docker = FakeDocker(tmp_path)
    engine.agents.containers = type("Way", (), {"docker": type("Told", (), {"engine": "factory"})()})()
    monkeypatch.setattr(version, "_docker", lambda engine: docker)

    docker.containers["factory-update"] = {}  # it ended, and left nothing else: it is over
    asyncio.run(version._left(engine))
    assert "factory-update" not in docker.containers and engine.versions.left == ()

    docker.containers |= {"factory-update": {}, "factory-previous": {}}  # it stopped half-way
    asyncio.run(version._left(engine))
    assert engine.versions.left == ("factory-previous", "factory-update")
    assert {"factory-update", "factory-previous"} <= set(docker.containers)  # reported, never removed


def test_automatic_checks_wait_fifteen_minutes_after_a_success_or_failure(store, tmp_path, monkeypatch):
    engine = Engine(store, tmp_path, versions=Versions(OLD, published=True, registry=REGISTRY))
    seen = registry(monkeypatch)

    asyncio.run(version.due(engine))  # first pass, no previous check
    assert len(seen) == 3 and version.view(engine)["newer"]["build"] == NEW

    def after(seconds):
        monkeypatch.setattr(version, "seconds", lambda at: seconds)
        engine.versions.passed = None
        asyncio.run(version.due(engine))

    seen = registry(monkeypatch, down=True)
    after(899)
    assert not seen
    after(900)
    assert len(seen) == 1 and version.view(engine)["check"]["ok"] is False
    assert "day" not in version.view(engine)["check"]["message"]

    seen = registry(monkeypatch)
    after(899)
    assert not seen
    after(900)
    assert len(seen) == 3 and version.view(engine)["check"]["ok"] is True


def test_disabling_automatic_checks_still_allows_an_immediate_manual_check(store, tmp_path, monkeypatch):
    engine = Engine(store, tmp_path, versions=Versions(OLD, published=True, registry=REGISTRY))
    seen = registry(monkeypatch)
    with store.write() as conn:
        conn.execute("INSERT INTO meta (key, value) VALUES ('settings', ?)", (json.dumps({"version_check": False}),))
    asyncio.run(version.due(engine))
    assert not seen
    assert asyncio.run(version.look(engine))["ok"] and len(seen) == 3
    assert version.view(engine)["check"]["enabled"] is False


def test_an_update_skips_the_disabled_browser_image(tmp_path):
    from factory.store import Store

    path = store_file(tmp_path)
    path.parent.mkdir()
    store = Store(path)
    store.migrate()
    with store.write() as conn:
        conn.execute("INSERT INTO module_switches (name, enabled) VALUES ('browser', 0)")
    docker = FakeDocker(tmp_path)
    assert update.run(docker, "factory", "sha256:new", sleep=lambda _: None)
    assert [args[-1] for args in docker.asked if args[0] == "pull"] == [f"{REGISTRY}-workbench:{COMMIT}"]


def test_manual_check_can_retry_after_denial_and_keeps_last_success(store, tmp_path, monkeypatch):
    engine = Engine(store, tmp_path, versions=Versions(OLD, published=True, registry=REGISTRY))
    seen = registry(monkeypatch)
    first = asyncio.run(version.look(engine))
    assert len(seen) == 3
    monkeypatch.setattr(version, "TRANSPORT", httpx.MockTransport(lambda _: httpx.Response(401)))
    asyncio.run(version.look(engine))
    view = version.view(engine)
    assert view["newer"]["build"] == NEW
    assert view["check"]["successful_at"] == first["at"]
    assert f"{REGISTRY}:main" in view["check"]["message"] and "401" in view["check"]["message"]
    seen = registry(monkeypatch)
    assert asyncio.run(version.look(engine))["ok"] and len(seen) == 3


def test_automatic_installs_require_an_owner_and_automatic_checks(store, tmp_path, code):
    client, engine = console(store, tmp_path, Versions(OLD, published=True, registry=REGISTRY))
    change = {"version_auto_update": True}
    assert client.post("/api/settings", json=change).status_code == 401
    signed_in(client, code)
    # A saved settings document from before automatic installs existed.
    assert client.put("/api/version/check", json={"enabled": False}).status_code == 200
    assert not version.view(engine)["update"]["automatic"]
    assert client.post("/api/settings", json=change).status_code == 400
    assert client.put("/api/version/check", json={"enabled": True}).status_code == 200
    assert client.post("/api/settings", json={"version_auto_update": "true"}).status_code == 400
    assert client.post("/api/settings", json=change).status_code == 200
    assert client.put("/api/version/check", json={"enabled": False}).status_code == 400
    assert version.view(engine)["check"]["enabled"]
    assert client.get("/api/settings").json()["history"][0]["name"] == "version_auto_update"
    again = Engine(store, tmp_path, versions=engine.versions)
    assert version.view(again)["update"]["automatic"]
    assert client.post("/api/settings", json={"version_auto_update": False}).status_code == 200
    assert not version.view(again)["update"]["automatic"]


def published_factory(desk, monkeypatch):
    engine = desk.engine
    engine.versions = Versions(OLD, published=True, registry=REGISTRY)
    docker = FakeDocker(engine.data_dir)
    engine.agents.containers = type("Way", (), {"problem": None, "docker": type("Told", (), {"engine": "factory"})()})()
    monkeypatch.setattr(version, "_docker", lambda engine: docker)
    registry(monkeypatch)
    return docker


@pytest.mark.parametrize("automatic", [False, True], ids=["manual", "automatic"])
def test_successful_install_pushes_once_even_across_restarts(desk, monkeypatch, automatic):
    import pywebpush

    engine = desk.engine
    docker = published_factory(desk, monkeypatch)
    sent = []
    monkeypatch.setattr(pywebpush, "webpush", lambda **kwargs: sent.append(json.loads(kwargs["data"])))
    device = {"subscription": {"endpoint": "https://device.invalid", "keys": {}}}
    assert desk.http.post("/api/push/devices", json=device).is_success
    if automatic:
        assert desk.http.post("/api/settings", json={"version_auto_update": True}).is_success

    async def install():
        await version.due(engine)
        assert version.view(engine)["newer"]["build"] == NEW
        if automatic:
            assert engine._next_session() is None
        else:
            await version.start(engine)
        await asyncio.gather(*engine.beside)
        assert update.state(engine.data_dir)["running"]
        assert await notify.push_new(engine) == {}

    asyncio.run(install())
    assert update.run(docker, "factory", "sha256:new", sleep=lambda _: None)
    monkeypatch.setattr(version, "_docker", lambda _: None)
    for _ in range(2):
        restarted = Engine(desk.store, engine.data_dir, versions=Versions(NEW))
        asyncio.run(version.due(restarted))
        asyncio.run(notify.push_new(restarted))
    assert len(sent) == 1
    assert sent[0]["title"] == f"Foreman updated to v{__version__} · {NEW}"
    assert sent[0]["link"] == "/setup/about"


def test_update_switch_mutes_success_without_replaying_it_when_enabled(desk):
    kinds = desk.http.get("/api/settings").json()["kinds"]
    assert {"kind": "update", "label": "Foreman updated"} in kinds
    assert desk.http.post("/api/settings", json={"muted_kinds": ["update"]}).is_success
    data = desk.engine.data_dir
    update.end(data, OLD, NEW, True, "Updated.")
    asyncio.run(version.due(Engine(desk.store, data, versions=Versions(NEW))))
    assert desk.http.post("/api/settings", json={"muted_kinds": []}).is_success
    asyncio.run(version.due(Engine(desk.store, data, versions=Versions(NEW))))
    assert asyncio.run(notify.push_new(desk.engine)) == {}
    update.end(data, NEW, "def4567", True, "Updated again.")
    asyncio.run(version.due(Engine(desk.store, data, versions=Versions("def4567"))))
    with desk.store.read() as conn:
        [waiting] = conn.execute("SELECT * FROM notifications WHERE pushed_at IS NULL")
        assert "def4567" in waiting["title"]


def test_no_update_notification_for_rollback_or_an_unrelated_build(store, tmp_path):
    update.end(tmp_path, OLD, NEW, False, "Rolled back.")
    asyncio.run(version.due(Engine(store, tmp_path, versions=Versions(OLD))))
    update.end(tmp_path, OLD, NEW, True, "A previous install.")
    asyncio.run(version.due(Engine(store, tmp_path, versions=Versions("def4567"))))
    with store.read() as conn:
        assert not notify.listing(conn)["notifications"]


def test_automatic_install_waits_for_idle_then_holds_the_queue_until_restart(desk, monkeypatch):
    engine = desk.engine
    assert desk.http.post("/api/settings", json={"classify_tickets": False}).is_success
    desk.ticket(desk.project()["id"])
    docker = published_factory(desk, monkeypatch)

    async def schedule():
        await version.due(engine)
        assert version.view(engine)["newer"]["build"] == NEW
        assert not version.view(engine)["update"]["automatic"]
        session = engine._next_session()  # off by default, so the queued ticket starts
        assert session and not engine.beside
        assert desk.http.post("/api/settings", json={"version_auto_update": True}).is_success
        assert engine._next_session() is None
        assert not engine.beside and "pull" not in docker.words()
        with desk.store.write() as conn:
            conn.execute("UPDATE sessions SET state = 'queued' WHERE id = ?", (session,))
        assert engine._next_session() is None  # the install takes the idle gap before the next turn
        assert version.view(engine)["update"]["running"]
        assert engine._next_session() is None
        await asyncio.gather(*engine.beside)
        assert docker.words().count("pull") == 1 and docker.words().count("run") == 1
        assert docker.asked[-1][-1] == "sha256:new"
        assert engine._next_session() is None  # the helper owns the restart now
        update.end(engine.data_dir, OLD, NEW, False, "Rolled back.")
        assert engine._next_session() == session  # no restart loop after rollback

    asyncio.run(schedule())


def test_automatic_install_skips_failed_checks_and_blocked_updates(desk, monkeypatch):
    engine = desk.engine
    docker = published_factory(desk, monkeypatch)
    assert desk.http.post("/api/settings", json={"version_auto_update": True}).is_success

    async def schedule():
        await version.due(engine)
        registry(monkeypatch, down=True)
        await version.look(engine)
        assert version.view(engine)["newer"]  # only the last successful answer
        assert engine._next_session() is None and not engine.beside
        registry(monkeypatch)
        await version.look(engine)
        engine.versions.left = ("factory-previous",)
        assert engine._next_session() is None and not engine.beside
        engine.versions.left = ()
        engine.versions.published = False
        assert engine._next_session() is None and not engine.beside
        engine.versions.published = True
        with monkeypatch.context() as patch:
            patch.setattr(version, "_docker", lambda _: None)
            assert engine._next_session() is None and not engine.beside
        with monkeypatch.context() as patch:
            patch.setattr(version, "seconds", lambda _: version.CHECK_EVERY)
            assert engine._next_session() is None and not engine.beside
        docker.fail = {"pull"}
        assert engine._next_session() is None
        await asyncio.gather(*engine.beside)
        assert "could not be pulled" in version.view(engine)["update"]["last"]["message"]
        assert engine._next_session() is None and not engine.beside
        assert docker.words().count("pull") == 1 and "run" not in docker.words()

    asyncio.run(schedule())


def test_turning_off_automatic_installs_cancels_the_wait_and_a_moved_tag_is_not_installed(desk, monkeypatch):
    engine = desk.engine
    docker = published_factory(desk, monkeypatch)
    assert desk.http.post("/api/settings", json={"version_auto_update": True}).is_success

    async def schedule():
        await version.due(engine)
        assert desk.http.post("/api/settings", json={"version_auto_update": False}).is_success
        assert engine._next_session() is None and not engine.beside
        assert desk.http.post("/api/settings", json={"version_auto_update": True}).is_success
        docker.images["sha256:new"]["Config"]["Labels"][update.REVISION] = "def4567" + "0" * 33
        assert engine._next_session() is None
        await asyncio.gather(*engine.beside)
        assert "changed during the download" in version.view(engine)["update"]["last"]["message"]
        assert "run" not in docker.words()

    asyncio.run(schedule())
