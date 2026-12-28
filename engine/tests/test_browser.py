"""The evidence browser: a picture or a recording of the web pages a session is serving.

Most of this needs no Docker: it reads the command line the Engine builds, asks a stand-in for
the `docker` program that writes down what it was asked, and takes a ticket through the whole
flow where sessions are processes and a plain grey picture stands in. The last two tests take real
pictures in real containers, and are skipped where there is no Docker daemon or no browser image:
one of the browser alone, and one from a session's own container, through the `factory` command.
"""

import asyncio
import base64
import json
import os
import secrets
import shutil
import stat
import subprocess
import time
from pathlib import Path

import pytest
from conftest import Live, bound, real_docker, serving

from factory import workbench
from factory.api import create_app
from factory.auth import Refused
from factory.engine import Engine
from factory.modules.browser import browser
from factory.readiness import Facts, readiness, ready_to_ship
from factory.store import Store
from factory.workbench import Agents, Browser, BrowserTrouble, Containers, Docker, Kept, Unavailable

DATA = Path("/data")
PNG = b"\x89PNG\r\n\x1a\n"


def way(docker: Docker | None = None, **limits) -> Containers:
    docker = docker or Docker("workbench", "factory", DATA, 8080, "factory-data", "factory", browser="browser:local")
    made = Containers(docker, lambda: limits)
    made.problem, made.user, made.browser_id = None, "1000:1000", "sha256:browser"
    return made


def after(argv: list[str], flag: str) -> list[str]:
    return [argv[i + 1] for i, word in enumerate(argv) if word == flag]


# --- the command line ---------------------------------------------------------------------------------


def test_a_browser_shares_its_sessions_network_and_holds_nothing_and_no_privileges():
    argv = way().browser("factory-s12-browser", "factory-s12", 12, "2026-12-21T10:00:00Z")

    assert argv[:2] == ["run", "--detach"] and argv[-1] == "browser:local"  # the image's own command: it idles
    # On the session's container's own network and no other: `localhost` there is the session's.
    assert after(argv, "--network") == ["container:factory-s12"] and after(argv, "--name") == ["factory-s12-browser"]
    # No working copy, no account folder, no socket, no environment: nothing is given to it at all.
    given = {"--mount", "-v", "--volume", "--volumes-from", "--env", "-e", "--env-file", "--privileged", "--cap-add"}
    assert not given & set(argv) and "docker.sock" not in " ".join(argv) and "/data" not in " ".join(argv)
    # Hardened as a session's container is, with a memory limit of its own and no swap beyond it.
    assert after(argv, "--user") == ["1000:1000"] and after(argv, "--cap-drop") == ["ALL"]
    assert after(argv, "--security-opt") == ["no-new-privileges"] and after(argv, "--pids-limit") == ["1024"]
    assert after(argv, "--memory") == ["1024m"] == after(argv, "--memory-swap") and "--init" in argv
    labels = after(argv, "--label")
    assert labels[:3] == ["foreman.factory=factory", "foreman.kind=browser", "foreman.id=12"]

    roomy = way(browser_memory_mb=4096).browser("factory-s12-browser", "factory-s12", 12, "2026-12-21T10:00:00Z")
    # Another limit makes another browser: the one made before is replaced the next time it is asked for.
    assert after(roomy, "--memory") == ["4096m"] and after(roomy, "--label")[3] != labels[3]
    unlimited = way(browser_memory_mb=0).browser("factory-s12-browser", "factory-s12", 12)
    assert "--memory" not in unlimited
    # The session's container started again since: its network is another one, so the browser is made afresh.
    later = way().browser("factory-s12-browser", "factory-s12", 12, "2026-12-21T11:00:00Z")
    assert after(later, "--label")[3] != labels[3]


# --- what Docker is asked, in order: a stand-in program that writes it down ------------------------

STAND_IN = """#!/bin/sh
dir="$(dirname "$0")"
printf '%s\\n' "$*" >> "$dir/asked"
case "$1 $2" in
  "image inspect") if [ -f "$dir/no-image" ]; then exit 1; fi; echo "sha256:browser" ;;
  "container inspect")
    case "$4" in
      *OOMKilled*) cat "$dir/oom" 2> /dev/null || echo false ;;
      *StartedAt*) echo "true|2026-12-21T10:00:00Z" ;;
      *) if [ -f "$dir/there" ]; then cat "$dir/there"; else exit 1; fi ;;
    esac ;;
  "exec --interactive") cat > "$dir/sent"; cat "$dir/answer" ;;
  "ps --all") cat "$dir/containers" 2> /dev/null ;;
esac
exit 0
"""


@pytest.fixture
def stand_in(tmp_path) -> Path:
    program = tmp_path / "bin" / "docker"
    program.parent.mkdir()
    program.write_text(STAND_IN)
    program.chmod(program.stat().st_mode | stat.S_IXUSR)
    (program.parent / "answer").write_text(json.dumps({"ok": True, "data": "AAAA", "note": ""}) + "\n")
    return program


def asked(program: Path) -> list[str]:
    log = program.parent / "asked"
    lines = log.read_text().splitlines() if log.exists() else []
    log.unlink(missing_ok=True)
    return lines


def on(program: Path, data: Path, **limits) -> Containers:
    made = way(Docker("workbench", "factory", data, 8080, "factory-data", "factory", str(program), "browser:local"))
    made.limits, made.program, made.browser_id = (lambda: limits), str(program), ""
    return made


def test_a_browser_starts_when_first_asked_and_goes_when_idle_or_with_its_session(stand_in, tmp_path):
    containers = on(stand_in, tmp_path)
    shown = Browser(containers, 7)
    request = {"do": "screenshot", "address": "http://localhost:3000/"}

    assert asyncio.run(shown.ask(request, 30))["ok"] is True  # the first ask: there is no browser yet

    image, session, there, run, sent = asked(stand_in)
    assert image.startswith("image inspect") and image.endswith(" browser:local")
    # The session's own container is looked at first, then its browser.
    assert session.endswith(" factory-s7") and there.endswith(" factory-s7-browser")
    assert run.startswith("run --detach --init --name factory-s7-browser --network container:factory-s7 ")
    assert sent == "exec --interactive --user 1000:1000 factory-s7-browser python /opt/browser/capture.py"
    assert json.loads((stand_in.parent / "sent").read_text()) == request  # on standard input, never as an argument

    spec = next(word for word in run.split() if word.startswith("foreman.spec=")).partition("=")[2]
    (stand_in.parent / "there").write_text(f"true|factory|{spec}\n")
    asyncio.run(shown.ask(request, 30))  # asked again: the same browser, and the image is not looked for again
    assert [line.split()[0] for line in asked(stand_in)] == ["container", "container", "exec"]

    (stand_in.parent / "there").write_text("true|factory|made-with-another-memory-limit\n")
    asyncio.run(shown.ask(request, 30))  # the limit changed in Settings: made afresh
    assert [line.split()[0] for line in asked(stand_in)] == ["container", "container", "rm", "run", "exec"]

    asyncio.run(containers.idle_browsers())  # asked a moment ago: it stays
    assert asked(stand_in) == []
    containers.browsers["factory-s7-browser"] -= workbench.BROWSER_IDLE + 1
    asyncio.run(containers.idle_browsers())  # nothing has asked for a while: it goes
    assert asked(stand_in) == ["rm --force factory-s7-browser"] and not containers.browsers

    place = Kept(containers, "session", 7, (tmp_path / "work/s7", tmp_path / "accounts/2"), engine=True)
    asyncio.run(place.remove())  # a session that never had a browser: nothing is asked of Docker for one
    assert asked(stand_in)[0] == "rm --force factory-s7"
    (stand_in.parent / "there").write_text(f"true|factory|{spec}\n")
    asyncio.run(shown.ask(request, 30))
    asked(stand_in)
    asyncio.run(place.stop())  # a turn was cut off: the browser shared the network of a container that starts afresh
    assert asked(stand_in)[-2:] == ["rm --force factory-s7-browser", "restart --time 0 factory-s7"]
    asyncio.run(shown.ask(request, 30))
    asked(stand_in)
    asyncio.run(place.remove())  # the session is over: its browser goes first
    assert asked(stand_in)[:2] == ["rm --force factory-s7-browser", "rm --force factory-s7"]


def test_a_browser_nobody_remembers_or_whose_session_is_over_is_swept(stand_in, tmp_path):
    containers = on(stand_in, tmp_path)
    containers.browsers["factory-s1-browser"] = time.monotonic()
    listed = ["factory-s1 session 1", "factory-s1-browser browser 1", "factory-s2 session 2",
              "factory-s2-browser browser 2", "factory-s3-browser browser 3", "other-s1-browser browser 1"]  # fmt: skip
    (stand_in.parent / "containers").write_text("\n".join(listed) + "\n")

    asyncio.run(containers.sweep({1, 2}, set()))

    removed = [line for line in asked(stand_in) if line.startswith("rm ")]
    # Session 2 lives, and this Engine never started its browser (an Engine before it did); session 3 is over.
    assert removed == ["rm --force factory-s2-browser", "rm --force factory-s3-browser"]


def test_a_browser_out_of_memory_fails_the_picture_with_a_clear_message(stand_in, tmp_path):
    containers = on(stand_in, tmp_path, browser_memory_mb=512)
    closed = {"ok": False, "error": "Target page, context or browser has been closed"}
    (stand_in.parent / "answer").write_text(json.dumps(closed) + "\n")
    (stand_in.parent / "oom").write_text("true\n")

    with pytest.raises(BrowserTrouble) as trouble:
        asyncio.run(Browser(containers, 7).ask({"do": "screenshot"}, 30))

    said = str(trouble.value)
    assert said.startswith("The evidence browser ran out of memory (its limit is 512 MB)")
    assert "Your turn carries on" in said and "browser_memory_mb" in said
    assert asked(stand_in)[-1] == "rm --force factory-s7-browser"  # the next ask starts a fresh one

    (stand_in.parent / "oom").write_text("false\n")  # a page that would not open is an answer, not trouble
    answer = asyncio.run(Browser(containers, 7).ask({"do": "screenshot"}, 30))
    assert answer == closed

    (stand_in.parent / "answer").write_text("")  # the script said nothing at all
    with pytest.raises(BrowserTrouble, match="failed to answer"):
        asyncio.run(Browser(containers, 7).ask({"do": "screenshot"}, 30))


def test_a_missing_browser_image_is_refused_with_how_to_build_it(stand_in, tmp_path):
    containers = on(stand_in, tmp_path)
    (stand_in.parent / "no-image").write_text("")

    with pytest.raises(Unavailable) as refused:
        asyncio.run(Browser(containers, 7).ask({"do": "screenshot"}, 30))
    said = str(refused.value)
    assert said == workbench.NO_BROWSER_IMAGE.format(image="browser:local")
    assert "docker build -f deploy/browser.Dockerfile -t browser:local ." in said and "deploy/install.sh" in said
    assert not any(line.startswith("run ") for line in asked(stand_in))
    # The agent that asked is told that only the owner can put it right, and nothing of the install:
    # not the image's name, nor a command for a server it has no way into.
    with pytest.raises(Refused) as told:
        asyncio.run(browser._ask(Browser(containers, 7), {"do": "screenshot"}, 30))
    assert told.value.message == browser.NOT_THERE and "browser:local" not in told.value.message
    assert "docker" not in told.value.message and "factory ask" in told.value.message

    agents = Agents(tmp_path, "http://127.0.0.1:1", containers=containers)
    assert agents.browser_refusal() == said  # readiness says the same
    (stand_in.parent / "no-image").unlink()
    asyncio.run(containers.check_browser())  # built since: nothing needs restarting
    assert agents.browser_refusal() == ""

    unnamed = Containers(Docker("workbench", "factory", tmp_path, 8080, "factory-data", "factory", str(stand_in)))
    unnamed.problem = None
    asyncio.run(unnamed.check_browser())
    assert unnamed.browser_problem == workbench.NO_BROWSER_NAMED and "FACTORY_BROWSER_IMAGE" in unnamed.browser_problem
    # Where sessions are processes there is no browser to miss, and where sessions cannot run that says it all.
    assert Agents(tmp_path, "http://127.0.0.1:1").browser_refusal() == ""
    assert Agents(tmp_path, "http://127.0.0.1:1").browser(7, "claude") is None


def test_readiness_lists_a_missing_browser_and_it_never_blocks_a_ticket():
    ready = Facts(owner_claimed=True, accounts_answering=1, projects_on_a_code_host=1)
    assert "browser" not in [item.key for item in readiness(ready)]
    why = workbench.NO_BROWSER_IMAGE.format(image="foreman-browser:local")
    facts = Facts(owner_claimed=True, accounts_answering=1, projects_on_a_code_host=1, browser_cannot_run=why)
    items = readiness(facts)
    item = next(item for item in items if item.key == "browser")
    assert (item.ok, item.blocks, item.fix) == (False, False, why) and ready_to_ship(items)


# --- what is asked for ----------------------------------------------------------------------------------


def test_a_size_an_address_and_the_steps_are_checked_before_any_browser_is_asked():
    desktop = {"width": 1440, "height": 900, "scale": 1, "mobile": False}
    assert browser.checked_size(None) == ("desktop, 1440x900", desktop)
    assert browser.checked_size("Phone")[1] == {"width": 390, "height": 844, "scale": 2, "mobile": True}
    assert browser.checked_size("1280x720") == ("1280x720", {"width": 1280, "height": 720, "scale": 1, "mobile": False})
    for bad in ("huge", "10x10", "1280", "1280x99999"):
        with pytest.raises(Refused, match="phone, tablet, desktop"):
            browser.checked_size(bad)

    assert browser.checked_address("localhost:3000/settings") == "http://localhost:3000/settings"
    for bad in ("", "file:///etc/passwd", "javascript:alert(1)", "http://", "http://a b"):
        with pytest.raises(Refused) as refused:
            browser.checked_address(bad)
        assert refused.value.code == "bad_page"

    lines = ["open localhost:3000", 'type "#name input" "Sam Lee"', "click text=Save", "# no step", "wait 0.5"]
    with pytest.raises(Refused, match="is not a step"):
        browser.checked_steps(lines)
    steps = browser.checked_steps([line for line in lines if not line.startswith("#")])
    assert steps[0] == ["open", "http://localhost:3000"] and steps[1] == ["type", "#name input", "Sam Lee"]
    for bad in (["click #save"], ["open localhost:3000", "wait 600"], ["open localhost:3000", "type #name"], []):
        with pytest.raises(Refused) as refused:
            browser.checked_steps(bad)
        assert refused.value.code == "bad_step"


# --- the whole flow, where sessions are processes and a grey picture stands in ---------------------------


def test_without_docker_a_grey_picture_stands_in_so_the_flow_can_be_tried(live):
    async def script(turn, sh):
        await sh("factory help > help.txt")
        await sh("factory screenshot localhost:3000/settings --size phone --full-page --to before.png > shot.txt")
        await sh('factory record --step "open localhost:3000" --step "click #save" --to flow.webm > flow.txt')
        await sh("factory evidence add before.png --caption 'The settings page, on a phone.'")
        await sh("factory evidence add flow.webm --caption 'Saving.'")
        await sh("factory browser > address.txt 2>&1 || true")
        await sh("factory screenshot file:///etc/passwd > refused.txt 2>&1 || true")
        await sh("factory record --step 'click #save' > no-open.txt 2>&1 || true")
        return
        yield

    project = live.project()
    live.fake.script = script
    ticket = live.ticket(project["id"])
    stopped = live.wait(ticket["id"], "needs_owner")
    workdir = live.fake.turns[0].workdir

    def said(name: str) -> str:
        return (workdir / name).read_text()

    picture = (workdir / "before.png").read_bytes()
    assert picture.startswith(PNG) and int.from_bytes(picture[16:20]) == 390 and int.from_bytes(picture[20:24]) == 844
    saved = "Saved a picture of http://localhost:3000/settings (phone, 390x844) as before.png."
    assert said("shot.txt").startswith(saved)
    assert "plain grey picture in its place" in said("shot.txt")
    assert (workdir / "flow.webm").read_bytes().startswith(b"\x1a\x45\xdf\xa3")  # a real recording, of plain grey
    assert said("flow.txt").startswith("Saved a recording of 2 steps (desktop, 1440x900) as flow.webm.")
    assert browser.NO_ADDRESS in said("address.txt") and "bad_page" not in said("refused.txt")
    assert "Give the address of a page over http or https" in said("refused.txt")
    assert "A recording starts with `open <address>`" in said("no-open.txt")
    # It ends as any evidence does: on the ticket, where the owner sees it.
    assert [(e["name"], e["media_type"]) for e in stopped["evidence"]] == [
        ("before.png", "image/png"),
        ("flow.webm", "video/webm"),
    ]
    # The session was told how its browser stands, at the start and again by `factory help`.
    told = f"- **The evidence browser,** for `factory screenshot` and `factory record`: {browser.STANDS_IN}"
    assert told in live.fake.turns[0].message and told in said("help.txt")
    assert "- `factory screenshot [--size SIZE] [--full-page]" in said("help.txt")


def test_the_browsers_memory_limit_is_a_setting_like_a_sessions_limits(desk):
    read = desk.http.get("/api/settings").json()["settings"]
    assert read["browser_memory_mb"] == 1024
    changed = desk.http.post("/api/settings", json={"browser_memory_mb": 2048}).json()
    assert changed["settings"]["browser_memory_mb"] == 2048 and changed["history"][0]["name"] == "browser_memory_mb"
    assert desk.engine._limits()["browser_memory_mb"] == 2048
    assert desk.http.post("/api/settings", json={"browser_memory_mb": 0}).json()["settings"]["browser_memory_mb"] == 0
    for bad in (100, -1, "1024", 1.5):
        refused = desk.http.post("/api/settings", json={"browser_memory_mb": bad})
        assert refused.status_code == 400 and refused.json()["error"]["code"] == "bad_setting"


# --- one real picture, in a real container ------------------------------------------------------------

IMAGE = os.environ.get("FACTORY_TEST_BROWSER", "foreman-browser:local")
PAGE = '<html><body style="background:#246;color:#fff"><h1>Hello from the session</h1><button id=go>Go</button>'
SERVE = (
    f"mkdir -p /tmp/site && cd /tmp/site && echo '{PAGE}' > index.html && "
    "nohup python -m http.server 3000 --bind 127.0.0.1 > /dev/null 2>&1 &"
)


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
@pytest.mark.skipif(not _docker_has(IMAGE), reason=f"needs a Docker daemon and the browser image {IMAGE}")
def test_a_real_picture_of_a_page_served_in_the_sessions_container(tmp_path):
    """A container stands for a session's and serves a page on its own localhost. The browser,
    started the Engine's way beside it, takes a picture of that page and a recording of a click."""
    prefix = f"foreman-test-{secrets.token_hex(4)}"
    # The browser image has a Python, so it also stands for the workbench here: one image to have.
    containers = Containers(Docker(IMAGE, prefix, tmp_path, 8080, browser=IMAGE), lambda: {"browser_memory_mb": 768})
    asyncio.run(containers.check())
    assert containers.problem is None and containers.browser_problem is None, containers.problem
    place = Kept(containers, "session", 1, (tmp_path / "work/s1",), engine=False)
    shown = Browser(containers, 1)

    def docker(*args: str) -> str:
        return asyncio.run(containers.call(*args, check=False)).text

    try:
        asyncio.run(place.ready())
        asyncio.run(place.run(["sh", "-c", SERVE], place.env()))
        size = {"width": 390, "height": 844, "scale": 2, "mobile": True}
        deadline = time.monotonic() + 30
        while True:  # the page's server takes a moment to listen
            answer = asyncio.run(shown.ask({"do": "screenshot", "address": "http://localhost:3000/"} | size, 75))
            if answer["ok"] or time.monotonic() > deadline:
                break
            time.sleep(0.5)
        assert answer["ok"], answer
        picture = base64.b64decode(answer["data"])
        assert picture.startswith(PNG) and int.from_bytes(picture[16:20]) == 780  # 390 points, two dots to a point

        steps = [["open", "http://localhost:3000/"], ["click", "#go"], ["wait", "0.3"], ["click", "#not-there"]]
        recorded = asyncio.run(shown.ask({"do": "record", "steps": steps, "width": 640, "height": 360}, 105))
        assert recorded["ok"] is False and recorded["error"].startswith("Step 4 (`click #not-there`) failed")
        assert base64.b64decode(recorded["data"]).startswith(b"\x1a\x45\xdf\xa3")  # what was recorded up to there

        nothing = asyncio.run(shown.ask({"do": "screenshot", "address": "http://localhost:3999/"} | size, 75))
        assert nothing["ok"] is False and nothing["error"].startswith("Nothing answered at http://localhost:3999/")

        # Hardened as a session's container is, with its own memory limit, and nothing given to it.
        ask = "{{.HostConfig.Memory}} {{.HostConfig.MemorySwap}} {{.HostConfig.PidsLimit}} {{len .Mounts}}"
        assert docker("container", "inspect", "--format", ask, shown.name) == f"{768 * 2**20} {768 * 2**20} 1024 0"
        mode = docker("container", "inspect", "--format", "{{.HostConfig.NetworkMode}}", shown.name)
        assert mode.startswith("container:")
        inside = docker("exec", shown.name, "sh", "-c", "id -u; cat /proc/self/status; ls /var/run/docker.sock 2>&1")
        assert inside.splitlines()[0] == str(os.getuid()) != "0"
        assert "CapEff:\t0000000000000000" in inside and "NoNewPrivs:\t1" in inside and "No such file" in inside

        served = asyncio.run(shown.serve())  # a browser the session's own script can connect to
        assert served["ok"] and served["port"] == workbench.BROWSER_PORT, served
        reach = "import urllib.request as u; print(u.urlopen('http://127.0.0.1:9222/json/version').status)"
        reached = asyncio.run(place.run(["python", "-c", reach], place.env()))  # from the session's side
        assert reached.out.strip() == "200"
    finally:
        asyncio.run(place.remove())  # the browser goes with it
        left = docker("ps", "--all", "--filter", f"name={prefix}", "--format", "{{.Names}}")
        assert left == "", left


WORKBENCH = os.environ.get("FACTORY_TEST_WORKBENCH", "foreman-workbench:local")
WAIT = (
    "for n in 1 2 3 4 5 6 7 8 9 10 11 12 13 14 15 16 17 18 19 20; do "
    "python3 -c \"import urllib.request as u; u.urlopen('http://127.0.0.1:3000/')\" 2> /dev/null && break; "
    "sleep 0.5; done"
)
REACH = "import urllib.request as u; print(u.urlopen(open('address.txt').read().strip() + '/json/version').status)"


@real_docker
@pytest.mark.skipif(
    not (_docker_has(IMAGE) and _docker_has(WORKBENCH)),
    reason=f"needs a Docker daemon, the browser image {IMAGE} and the workbench image {WORKBENCH}",
)
def test_a_session_in_its_own_container_takes_a_picture_of_the_page_it_serves(tmp_path):
    """The Engine runs here, on the Docker host. The session runs in a container from the workbench
    image, starts a web server on its own localhost, and asks for a picture, a recording and an
    address through the `factory` command. The files land in its working copy."""
    knows = subprocess.run(["docker", "run", "--rm", WORKBENCH, "factory", "screenshot", "--help"], capture_output=True)
    if knows.returncode != 0:
        pytest.skip(f"the workbench image {WORKBENCH} is older than this code: build it again")
    listening = bound("0.0.0.0")  # a container reaches the Engine over the network
    port = listening.getsockname()[1]
    (tmp_path / "store").mkdir()
    store = Store(tmp_path / "store" / "factory.db")
    store.migrate()
    prefix = f"foreman-test-{secrets.token_hex(4)}"
    docker = Docker(WORKBENCH, prefix, tmp_path, port, browser=IMAGE)
    engine = Engine(store, tmp_path, f"http://127.0.0.1:{port}", dev=True, docker=docker)
    engine.prepare()
    containers = engine.agents.containers
    assert containers.problem is None and containers.browser_problem is None, containers.problem

    async def script(turn, sh):
        await sh("mkdir -p site && echo '<h1>Hello</h1><button id=go>Go</button>' > site/index.html")
        await sh("cd site && (nohup python3 -m http.server 3000 --bind 127.0.0.1 > /dev/null 2>&1 &)")
        await sh(WAIT)
        await sh("factory screenshot http://localhost:3000/ --size phone --to shot.png > shot.txt")
        await sh('factory record --step "open localhost:3000" --step "click #go" --to flow.webm > flow.txt')
        await sh("factory browser > address.txt")
        await sh(f'python3 -c "{REACH}" > reached.txt')
        await sh("factory evidence add shot.png --caption 'The page, on a phone.'")
        await sh("factory help > help.txt")
        return
        yield

    engine.adapters["fake"].script = script

    def listed() -> str:
        return asyncio.run(containers.call("ps", "--all", "--filter", f"label=foreman.factory={prefix}",
                                           "--format", "{{.Names}}")).out  # fmt: skip

    try:
        with serving(create_app(store, engine=engine), listening):
            live = Live(engine, f"http://127.0.0.1:{port}")
            ticket = live.ticket(live.project()["id"])
            stopped = live.wait(ticket["id"], "needs_owner", timeout=240)
            workdir = live.fake.turns[0].workdir
            events = live.events(stopped["sessions"][0]["id"])

            picture = (workdir / "shot.png").read_bytes()
            assert picture.startswith(PNG) and int.from_bytes(picture[16:20]) == 780, events
            saved = "Saved a picture of http://localhost:3000/ (phone, 390x844) as shot.png."
            assert (workdir / "shot.txt").read_text().strip() == saved
            assert (workdir / "flow.webm").read_bytes().startswith(b"\x1a\x45\xdf\xa3")
            assert (workdir / "address.txt").read_text().strip() == "http://127.0.0.1:9222"
            assert (workdir / "reached.txt").read_text().strip() == "200"  # the session's own script can connect there
            helped = (workdir / "help.txt").read_text()
            assert f"for `factory screenshot` and `factory record`: {browser.READY}" in helped
            assert [e["name"] for e in stopped["evidence"]] == ["shot.png"]
            deadline = time.monotonic() + 30  # the session is over: its browser went with its container
            while listed().strip() and time.monotonic() < deadline:
                time.sleep(0.5)
            assert listed().strip() == ""
    finally:  # the server has stopped by now
        asyncio.run(containers.sweep(set(), set(), everything_else=True))
