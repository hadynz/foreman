"""Each session in a container of its own: what the Engine asks of Docker, and when.

Most of this needs no Docker: it reads the command lines the Engine builds, with a stand-in for
the `docker` program that writes down what it was asked. The last test runs a ticket through a
real container, and is skipped where there is no Docker daemon or no workbench image.
"""

import ast
import asyncio
import functools
import os
import secrets
import shutil
import stat
import subprocess
import sys
import time
from pathlib import Path

import pytest
from conftest import Live, bound, real_docker, serving

from factory import accounts, workbench
from factory.agents.fake import demo
from factory.api import create_app
from factory.engine import Engine
from factory.procs import Process
from factory.readiness import Facts, readiness, ready_to_ship
from factory.store import Store
from factory.workbench import Agents, Containers, Docker, Kept, Once, Unavailable

DATA = Path("/data")
INSTALL = Docker("foreman-workbench:local", "factory", DATA, 8080, volume="factory-data", engine="factory")
KEY = "a-session-key-that-must-not-be-on-a-command-line"


def way(docker: Docker = INSTALL, **limits) -> Containers:
    made = Containers(docker, lambda: limits)
    made.problem, made.user, made.image_id = None, "1000:1000", "sha256:abc"
    return made


def after(argv: list[str], flag: str) -> list[str]:
    """Every value given with a flag."""
    return [argv[i + 1] for i, word in enumerate(argv) if word == flag]


# --- the command lines ---------------------------------------------------------------------------


def test_a_sessions_container_holds_its_own_two_folders_and_no_privileges():
    argv = way().create("factory-s12", "session", 12, (DATA / "work/s12", DATA / "accounts/3"))

    assert argv[:2] == ["run", "--detach"]
    assert argv[-4:] == ["--entrypoint", "sleep", "foreman-workbench:local", "infinity"]
    # Only that session's working copy and that account's folder, each one sub-folder of the data volume.
    assert after(argv, "--mount") == [
        "type=volume,source=factory-data,target=/data/work/s12,volume-subpath=work/s12",
        "type=volume,source=factory-data,target=/data/accounts/3,volume-subpath=accounts/3",
    ]
    assert not {"-v", "--volume", "--volumes-from", "--privileged", "--cap-add", "--pid", "--device"} & set(argv)
    assert "docker.sock" not in " ".join(argv) and "DOCKER" not in " ".join(argv)  # the socket, in no form
    # Never root, nothing to gain, and a limit on processes.
    assert after(argv, "--user") == ["1000:1000"] and after(argv, "--cap-drop") == ["ALL"]
    assert after(argv, "--security-opt") == ["no-new-privileges"] and after(argv, "--pids-limit") == ["4096"]
    assert "--init" in argv and "--memory" not in argv and "--cpus" not in argv  # no limit unless the owner sets one
    # Named and labelled as this factory's, on a network of its own.
    assert after(argv, "--name") == ["factory-s12"] == after(argv, "--network")
    labels = after(argv, "--label")
    assert labels[:3] == ["foreman.factory=factory", "foreman.kind=session", "foreman.id=12"]
    assert after(argv, "--workdir") == ["/data/work/s12"] and "--add-host" not in argv


def test_the_owners_limits_are_what_a_container_is_made_with():
    limited = way(session_memory_mb=2048, session_cpus=1.5, session_processes=512)
    argv = limited.create("factory-s1", "session", 1, (DATA / "work/s1", DATA / "accounts/1"))

    assert after(argv, "--memory") == ["2048m"] == after(argv, "--memory-swap")  # no swap beyond the limit
    assert after(argv, "--cpus") == ["1.5"] and after(argv, "--pids-limit") == ["512"]
    # Other limits make another container: the one made before is replaced at the session's next turn.
    plain = way().create("factory-s1", "session", 1, (DATA / "work/s1", DATA / "accounts/1"))
    assert after(argv, "--label")[3] != after(plain, "--label")[3]


def test_a_folder_outside_the_factorys_data_or_the_whole_of_it_is_never_mounted():
    for folder in (Path("/etc"), DATA, DATA / "work/../store", Path("/var/run/docker.sock")):
        with pytest.raises(ValueError):
            INSTALL.mount(folder)
    on_the_host = Docker("workbench", "factory-dev", Path("/srv/data"), 8080)  # an Engine run from a checkout
    assert on_the_host.mount(Path("/srv/data/work/s1")) == "type=bind,source=/srv/data/work/s1,target=/srv/data/work/s1"
    assert on_the_host.url == "http://host.docker.internal:8080" and INSTALL.url == "http://factory-engine:8080"
    argv = way(on_the_host).create("factory-dev-s1", "session", 1, (Path("/srv/data/work/s1"),))
    assert after(argv, "--add-host") == ["host.docker.internal:host-gateway"]
    # An install whose data is a folder of the server, not a named volume: that sub-folder itself.
    in_a_folder = Docker("workbench", "factory", DATA, 8080, volume="/srv/factory", engine="factory")
    assert in_a_folder.mount(DATA / "work/s1") == "type=bind,source=/srv/factory/work/s1,target=/data/work/s1"
    assert in_a_folder.url == "http://factory-engine:8080"


def test_a_turns_environment_is_passed_by_name_and_never_on_a_command_line():
    place = Kept(way(), "session", 12, (DATA / "work/s12", DATA / "accounts/3"), engine=True)
    env = {"PATH": "/opt/factory/bin:/usr/bin", "FACTORY_SESSION_KEY": KEY, "ANTHROPIC_API_KEY": "sk-secret"}

    argv, client_env, cwd = place.command(["claude", "-p", "Go."], env, DATA / "work/s12")

    assert argv[1:] == [
        "exec", "--interactive", "--user", "1000:1000", "--workdir", "/data/work/s12",
        "--env", "PATH", "--env", "FACTORY_SESSION_KEY", "--env", "ANTHROPIC_API_KEY",
        "factory-s12", "claude", "-p", "Go.",
    ]  # fmt: skip
    assert KEY not in " ".join(argv) and "sk-secret" not in " ".join(argv)
    assert client_env["FACTORY_SESSION_KEY"] == KEY and client_env["ANTHROPIC_API_KEY"] == "sk-secret"
    assert cwd is None  # the folder is the container's, not the Engine's
    assert place.url == "http://factory-engine:8080" and place.env()["PATH"].startswith("/opt/factory/bin:")
    with pytest.raises(ValueError):  # the Docker client would read it itself
        place.command(["true"], {"DOCKER_HOST": "tcp://elsewhere"})


def test_checking_an_account_gets_a_container_for_one_command_with_that_accounts_folder_alone():
    place = Once(way(), 3, (DATA / "accounts/3",))

    argv, client_env, _ = place.command(["claude", "-p", "ok"], {"ANTHROPIC_API_KEY": "sk-secret"}, place.scratch)

    assert argv[1:4] == ["run", "--rm", "--interactive"] and argv[-5:] == [
        "--entrypoint", "claude", "foreman-workbench:local", "-p", "ok",
    ]  # fmt: skip
    mount = "type=volume,source=factory-data,target=/data/accounts/3,volume-subpath=accounts/3"
    assert after(argv, "--mount") == [mount]
    assert after(argv, "--env") == ["ANTHROPIC_API_KEY"] and "sk-secret" not in " ".join(argv)
    assert after(argv, "--user") == ["1000:1000"] and after(argv, "--cap-drop") == ["ALL"]
    assert after(argv, "--label")[1] == "foreman.kind=account" and after(argv, "--workdir") == ["/tmp"]
    assert after(argv, "--name")[0].startswith("factory-a3-") and "docker.sock" not in " ".join(argv)


# --- what Docker is asked, in order: a stand-in program that writes it down ------------------------

STAND_IN = """#!/bin/sh
printf '%s\\n' "$*" >> "$(dirname "$0")/asked"
case "$1 $2" in
  "version --format") cat "$(dirname "$0")/version" 2> /dev/null || echo "1.45 26.0.0" ;;
  "context inspect") echo "unix:///var/run/docker.sock" ;;
  "image inspect") echo "sha256:abc" ;;
  "container inspect") if [ -f "$(dirname "$0")/there" ]; then cat "$(dirname "$0")/there"; else exit 1; fi ;;
  "ps --all") cat "$(dirname "$0")/containers" 2> /dev/null ;;
esac
exit 0
"""


@pytest.fixture
def stand_in(tmp_path) -> Path:
    program = tmp_path / "bin" / "docker"
    program.parent.mkdir()
    program.write_text(STAND_IN)
    program.chmod(program.stat().st_mode | stat.S_IXUSR)
    return program


def asked(program: Path) -> list[str]:
    log = program.parent / "asked"
    lines = log.read_text().splitlines() if log.exists() else []
    log.unlink(missing_ok=True)
    return lines


def in_a_volume(program: Path, data: Path) -> Containers:
    made = way(Docker("workbench", "factory", data, 8080, "factory-data", "factory", str(program)))
    made.program = str(program)
    return made


def test_a_session_gets_one_container_for_its_life_and_it_goes_when_the_session_is_over(stand_in, tmp_path):
    containers = in_a_volume(stand_in, tmp_path)
    place = Kept(containers, "session", 7, (tmp_path / "work/s7", tmp_path / "accounts/2"), engine=True)

    asyncio.run(place.ready())  # the first turn: there is no container yet

    inspect, network, run, join = asked(stand_in)
    assert inspect.startswith("container inspect --format") and inspect.endswith(" factory-s7")
    labels = "--label foreman.factory=factory --label foreman.kind=session --label foreman.id=7"
    assert network == f"network create {labels} factory-s7"
    assert run.split()[:2] == ["run", "--detach"] and "--name factory-s7 --network factory-s7" in run
    assert join == "network connect --alias factory-engine factory-s7 factory"  # the Engine, by the name sessions use
    assert (tmp_path / "work/s7").is_dir() and (tmp_path / "accounts/2").is_dir()  # made by the Engine, first

    spec = next(word for word in run.split() if word.startswith("foreman.spec=")).partition("=")[2]
    (stand_in.parent / "there").write_text(f"true|factory|{spec}\n")
    asyncio.run(place.ready())  # a later turn: the same container, and the Engine joined to it again
    assert [line.split()[0] for line in asked(stand_in)] == ["container", "network"]

    (stand_in.parent / "there").write_text(f"false|factory|{spec}\n")
    asyncio.run(place.ready())  # the server was restarted: the container is started, not made again
    assert asked(stand_in)[1] == "start factory-s7"

    (stand_in.parent / "there").write_text("true|factory|made-from-an-older-image\n")
    asyncio.run(place.ready())  # the workbench image changed: made afresh
    assert [line.split()[0] for line in asked(stand_in)] == ["container", "rm", "network", "run", "network"]

    (stand_in.parent / "there").write_text("true|somebody-else|x\n")
    with pytest.raises(RuntimeError, match="did not make it"):  # never touched: it is not this factory's
        asyncio.run(place.ready())
    assert len(asked(stand_in)) == 1

    asyncio.run(place.stop())  # a turn was cut off: everything in the container is stopped, and it stays
    assert asked(stand_in)[-1] == "restart --time 0 factory-s7"

    asyncio.run(place.remove())
    assert asked(stand_in) == [
        "rm --force factory-s7",
        "network disconnect --force factory-s7 factory",
        "network rm factory-s7",
    ]


def test_only_this_factorys_containers_whose_session_is_over_are_swept(stand_in, tmp_path):
    containers = in_a_volume(stand_in, tmp_path)
    listed = ["factory-s1 session 1", "factory-s2 session 2", "factory-m4 machine 4", "factory-a3-ab12 account 3"]
    listed.append("factory-update update ")  # an update's helper, at work while the new Engine starts: never swept
    (stand_in.parent / "containers").write_text("\n".join(listed) + "\n")

    asyncio.run(containers.sweep({1}, set()))  # while the Engine runs: session 2 is over, machine 4 is gone

    lines = asked(stand_in)
    assert lines[0].startswith("ps --all --filter label=foreman.factory=factory ")  # only what it labelled
    removed = [line for line in lines if line.startswith("rm ")]
    assert removed == ["rm --force factory-m4", "rm --force factory-s2"]  # a check that is running is left alone

    asyncio.run(containers.sweep({1}, set(), everything_else=True))  # when the Engine starts
    removed = [line for line in asked(stand_in) if line.startswith("rm ")]
    assert removed == ["rm --force factory-a3-ab12", "rm --force factory-m4", "rm --force factory-s2"]


# --- which way --------------------------------------------------------------------------------------


def test_the_seam_picks_the_way_and_a_caller_never_does(tmp_path):
    session = (5, tmp_path / "work/s5")
    folder = tmp_path / "accounts/1"

    plain = Agents(tmp_path, "http://127.0.0.1:1")  # the tests, a checkout: no workbench image was named
    assert isinstance(plain.session(*session, "claude", folder), Process)
    assert isinstance(plain.account(1, "claude", folder), Process) and plain.refusal("claude") is None
    assert plain.session(*session, "claude", folder).url == "http://127.0.0.1:1"

    install = Agents(tmp_path, "http://127.0.0.1:1", containers=way())  # a real install, with the socket
    for agent in ("claude", "codex", "fake"):  # development mode's fake agent too
        assert isinstance(install.session(*session, agent, folder), Kept)
        assert isinstance(install.account(1, agent, folder), Once)
    assert isinstance(install.machine(2, tmp_path / "work/machine-2"), Kept)
    assert install.session(*session, "claude", folder).url == "http://factory-engine:8080"

    without = way()
    without.problem = workbench.NO_DOCKER.format(why="permission denied")  # a real install, without it
    refused = Agents(tmp_path, "http://127.0.0.1:1", containers=without)
    for agent in ("claude", "codex"):  # never the shared way, in silence
        assert "Docker socket" in refused.refusal(agent)
        with pytest.raises(Unavailable, match="deploy/install.sh"):
            refused.session(*session, agent, folder)
        with pytest.raises(Unavailable):
            refused.account(1, agent, folder)
    # Development mode's fake agent, and its stand-in machine, still run: in the Engine's own container.
    assert refused.refusal("fake") is None
    assert isinstance(refused.session(*session, "fake", folder), Process)
    assert isinstance(refused.machine(2, tmp_path / "work/machine-2"), Process)


def test_the_engine_says_plainly_why_docker_cannot_be_used(stand_in, tmp_path, monkeypatch):
    monkeypatch.delenv("DOCKER_HOST", raising=False)

    def problem(docker: Docker) -> str | None:
        looked = Containers(docker)
        asyncio.run(looked.check())
        return looked.problem

    volume = Docker("workbench", "factory", tmp_path, 8080, "factory-data", "factory", str(stand_in))
    assert problem(volume) is None

    missing = Docker("workbench", "factory", tmp_path, 8080, "factory-data", "factory", "no-such-docker-program")
    assert problem(missing) == workbench.NO_CLIENT

    (stand_in.parent / "version").write_text("1.44 25.0.2\n")  # it cannot mount one folder of a volume
    assert problem(volume) == workbench.TOO_OLD.format(version="25.0.2")
    (stand_in.parent / "version").unlink()

    half_told = Docker("workbench", "factory", tmp_path, 8080, None, "factory", str(stand_in))
    assert problem(half_told) == workbench.NOT_TOLD

    refused = "permission denied while trying to connect to the Docker daemon socket"
    stand_in.write_text(f"#!/bin/sh\necho '{refused}' >&2\nexit 1\n")
    assert problem(volume) == workbench.NOT_ALLOWED.format(why="permission denied")
    refused = "Cannot connect to the Docker daemon at unix:///x. Is it running?"
    stand_in.write_text(f"#!/bin/sh\necho '{refused}' >&2\nexit 1\n")
    said = problem(volume)
    assert said.startswith("The Engine cannot reach Docker (Cannot connect to the Docker daemon at unix:///x), and")
    assert "deploy/install.sh" in said and said.endswith(".") and "\n" not in said


def test_readiness_says_in_one_sentence_that_sessions_cannot_run_and_what_to_do():
    ready = Facts(owner_claimed=True, accounts_answering=1, projects_on_a_code_host=1)
    assert "sessions" not in [item.key for item in readiness(ready)]  # nothing to say while they can

    why = workbench.NO_DOCKER.format(why="no such file")
    there = {"owner_claimed": True, "accounts_answering": 1, "projects_on_a_code_host": 1}
    install = readiness(Facts(**there, sessions_cannot_run=why))
    item = next(item for item in install if item.key == "sessions")
    assert not item.ok and item.blocks and item.fix == why and not ready_to_ship(install)

    dev = Facts(**there, sessions_cannot_run=why, fake_agent=True)
    assert ready_to_ship(readiness(dev))  # the fake agent can take a ticket all the same


def test_without_docker_a_real_agents_ticket_waits_and_says_why_and_the_fake_agent_still_works(live):
    cannot = Containers(Docker("workbench", "factory", live.engine.data_dir, 8080, "factory-data", "factory"))
    cannot.problem = workbench.NO_DOCKER.format(why="no such file or directory")
    cannot.tended = float("inf")  # and it is not looked for again while this runs
    live.engine.agents.containers = cannot
    project = live.project()
    account_id = accounts.add(live.engine, "claude", "A key", "api_key", "sk-not-a-real-key")
    with live.store.write() as conn:
        conn.execute("UPDATE accounts SET last_check_ok = 1 WHERE id = ?", (account_id,))

    body = {"project_id": project["id"], "title": "For a real agent", "wanted": "Add one line.", "start": True}
    waiting = live.http.post("/api/tickets", json=body | {"pick": {"agent": "claude"}}).json()["ticket"]
    shipped = live.wait(live.ticket(project["id"])["id"], "done")  # the fake agent, as a process, as before

    assert shipped["state"] == "done"
    stuck = live.view(waiting["id"])
    assert stuck["state"] == "ready" and not stuck["sessions"]
    said = [c["body"] for c in stuck["comments"] if c["who"] == "factory"]
    assert said == [f"This ticket waits: {cannot.problem}"]  # once, however often the Engine looks
    items = {item["key"]: item for item in live.http.get("/api/readiness").json()["items"]}
    assert items["sessions"]["fix"] == cannot.problem and not items["sessions"]["blocks"]  # development mode
    asyncio.run(accounts.check(live.engine, account_id))  # and no agent program is started outside a container
    assert live.http.get("/api/accounts").json()["accounts"][-1]["message"] == cannot.problem


# --- settings ---------------------------------------------------------------------------------------


def test_a_sessions_limits_are_settings_with_their_defaults_and_their_history(desk):
    read = desk.http.get("/api/settings").json()["settings"]
    assert (read["session_memory_mb"], read["session_cpus"], read["session_processes"]) == (0, 0, 4096)

    changed = desk.http.post("/api/settings", json={"session_memory_mb": 4096, "session_cpus": 1.5}).json()
    assert (changed["settings"]["session_memory_mb"], changed["settings"]["session_cpus"]) == (4096, 1.5)
    assert {entry["name"] for entry in changed["history"]} >= {"session_memory_mb", "session_cpus"}
    limits = {"session_memory_mb": 4096, "session_cpus": 1.5, "session_processes": 4096}
    assert desk.engine._limits() == limits | {"browser_memory_mb": 1024}  # the evidence browser's own

    for bad in ({"session_memory_mb": 100}, {"session_cpus": -1}, {"session_processes": 0}, {"session_cpus": "2"}):
        refused = desk.http.post("/api/settings", json=bad)
        assert refused.status_code == 400 and refused.json()["error"]["code"] == "bad_setting"


# --- the `factory` command is one file ----------------------------------------------------------------


def test_the_factory_command_needs_nothing_but_pythons_own_library():
    """The workbench image holds `cli.py` alone, and so will a project's own image."""
    tree = ast.parse((Path(workbench.__file__).parent / "cli.py").read_text())
    imported = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported |= {alias.name.split(".")[0] for alias in node.names}
        elif isinstance(node, ast.ImportFrom):
            assert node.level == 0
            imported.add(node.module.split(".")[0])
    assert imported <= sys.stdlib_module_names | {"__future__"}


# --- through a real container -------------------------------------------------------------------------

IMAGE = os.environ.get("FACTORY_TEST_WORKBENCH", "foreman-workbench:local")


def _docker_has(image: str) -> bool:
    program = shutil.which("docker")
    if not program:
        return False
    try:
        found = subprocess.run([program, "image", "inspect", image], capture_output=True, timeout=20)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return found.returncode == 0


@real_docker
@pytest.mark.skipif(not _docker_has(IMAGE), reason=f"needs a Docker daemon and the workbench image {IMAGE}")
def test_a_ticket_becomes_a_change_in_a_container_of_its_own(tmp_path):
    """The Engine runs here, on the Docker host; the session runs in a container from the
    workbench image, with its two folders and nothing else, and reaches the Engine over the network."""
    listening = bound("0.0.0.0")  # a container reaches the Engine over the network
    port = listening.getsockname()[1]
    (tmp_path / "store").mkdir()
    store = Store(tmp_path / "store" / "factory.db")
    store.migrate()
    prefix = f"foreman-test-{secrets.token_hex(4)}"
    engine = Engine(store, tmp_path, f"http://127.0.0.1:{port}", dev=True, docker=Docker(IMAGE, prefix, tmp_path, port))
    engine.prepare()
    containers = engine.agents.containers
    assert containers.problem is None, containers.problem
    engine.adapters["fake"].script = functools.partial(demo, pause=0)
    try:
        with serving(create_app(store, engine=engine), listening):
            live = Live(engine, f"http://127.0.0.1:{port}")
            project = live.project()
            asking = live.ticket(project["id"], title="Ask first", wanted="Ask me a question first.")
            asked = live.wait(asking["id"], "needs_owner", timeout=120)
            assert asked["sessions"][0]["state"] == "needs_owner", asked["sessions"][0]["end_reason"]

            def listed() -> str:
                return asyncio.run(containers.call("ps", "--all", "--filter", f"label=foreman.factory={prefix}",
                                                   "--format", "{{.Names}}")).out  # fmt: skip

            session_id = live.view(asking["id"])["sessions"][0]["id"]
            name = f"{prefix}-s{session_id}"
            assert name in listed()  # it waits on the owner, and its container waits with it

            def inside(command: str) -> str:
                return asyncio.run(containers.call("exec", name, "sh", "-c", command, check=False)).text

            assert inside("id -u") == str(os.getuid()) != "0"
            assert inside("ls /var/run/docker.sock 2>&1; command -v docker; echo end") == (
                "ls: cannot access '/var/run/docker.sock': No such file or directory\nend"
            )
            assert inside(f"ls {tmp_path}") == "accounts\nwork" and inside(f"ls {tmp_path}/work") == f"s{session_id}"
            assert inside("factory --help | head -n 1").startswith("usage: factory")
            assert "CapEff:\t0000000000000000" in inside("cat /proc/self/status") and "NoNewPrivs:\t1" in inside(
                "cat /proc/self/status"
            )

            live.http.post(f"/api/tickets/{asking['id']}/comments", json={"body": "Go ahead."})
            done = live.wait(asking["id"], "done", timeout=120)  # the second turn ran in the same container
            assert done["change"] and done["sessions"][0]["state"] == "done"
            deadline = time.monotonic() + 30
            while name in listed() and time.monotonic() < deadline:
                time.sleep(0.2)
            assert name not in listed()  # the session is over: its container is gone
            assert (tmp_path / "work" / f"s{session_id}" / "FACTORY-DEMO.md").is_file()  # its working copy stays
    finally:  # the server has stopped by now
        asyncio.run(containers.sweep(set(), set(), everything_else=True))  # only what carries this test's label
