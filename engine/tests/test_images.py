"""A repository's setup script and the image built from it: the fingerprint, use-or-build when a
session starts, the fallback when a build fails, the trial build of a change, the script's place
on the safety floor, and "Prepare this repository" with the choice its merge makes.

Nothing here needs Docker: a stand-in keeps the images and writes down what it was asked."""

import subprocess
from pathlib import Path

import pytest
from fake_docker import WORKBENCH, docker_for, on_main, until

from factory import delivery, floor, images, work
from factory.agents.fake import steps
from factory.auth import Refused
from factory.workbench import Containers, Docker

SCRIPT = "#!/bin/sh\nset -eu\napt-get update\napt-get install -y --no-install-recommends a-tool\n"
PASSED = [{"name": "tests", "status": "completed", "conclusion": "success", "url": ""}]


def error(response) -> str:
    return response.json()["error"]["code"]


def setup_of(live, project: dict) -> dict:
    listed = live.http.get("/api/projects").json()["projects"]
    return next(one for one in listed if one["id"] == project["id"])["repos"][0]["setup"]


def has_script(live, project: dict, path: str = ".factory/setup.sh") -> None:
    """Say in the store that this is the repository's script, so that nothing is built until a session starts."""
    with live.store.write() as conn:
        conn.execute("UPDATE repos SET setup_script = ? WHERE id = ?", (path, project["repos"][0]["id"]))


class Merging:
    """A stand-in code host whose checks pass and whose merge really moves the main branch."""

    def __init__(self, live) -> None:
        self.merged: list[str] = []
        host = live.engine.local_host
        host.merges = True

        async def checks(repo, commit):
            return PASSED

        async def merge_if_at(repo, change, commit):
            moved = ["git", "update-ref", "refs/heads/main", commit]
            subprocess.run(moved, cwd=host.path(repo.host_ref), check=True)
            self.merged.append(commit)
            return commit

        host.checks, host.merge_if_at = checks, merge_if_at


# --- the fingerprint, the name and the recipe -------------------------------------------------------


def test_the_fingerprint_follows_the_script_the_workbench_and_the_rebuild_count_and_nothing_else():
    same = images.fingerprint(b"apt-get install -y a-tool\n", "sha256:workbench", 0)
    assert same == images.fingerprint(b"apt-get install -y a-tool\n", "sha256:workbench", 0) and len(same) == 16
    others = {
        images.fingerprint(b"apt-get install -y another-tool\n", "sha256:workbench", 0),  # the script changed
        images.fingerprint(b"apt-get install -y a-tool\n", "sha256:a-newer-workbench", 0),  # an update of the factory
        images.fingerprint(b"apt-get install -y a-tool\n", "sha256:workbench", 1),  # the owner pressed Rebuild
    }
    assert len(others) == 3 and same not in others

    assert images.name_of("factory", 3) == "factory-repository-3"
    assert images.name_of("My_Factory", 3) == "my-factory-repository-3"  # an image's name takes no capitals

    # The image is the workbench, the script run once as root in a folder of its own, and then the
    # workbench's own user and folder again: a session's container starts from it as from the workbench.
    lines = images.recipe(WORKBENCH, "agent", "/home/agent").splitlines()
    assert lines[:2] == [f"FROM {WORKBENCH}", "USER root"] and lines[-2:] == ["WORKDIR /home/agent", "USER agent"]
    assert [line for line in lines if line.startswith("COPY")] == ["COPY setup.sh ./setup.sh"]  # nothing else is copied
    assert "ARG" not in " ".join(lines) and "--mount" not in " ".join(lines) and "secret" not in " ".join(lines)


def test_a_path_stays_inside_the_repository_and_a_scan_offers_likely_scripts():
    assert images.checked_path(" scripts/setup.sh ") == "scripts/setup.sh"
    for bad in ("", "/etc/passwd", "../outside.sh", "a/../b.sh", "a//b.sh", "a\\b.sh", "-rf", "a/", "x" * 301, None, 3):
        with pytest.raises(Refused) as refused:
            images.checked_path(bad)
        assert refused.value.code == "bad_path"

    there = ["README.md", "src/setup.py", "scripts/setup.sh", ".factory/setup.sh", ".factory/other.sh", "bin/setup",
             "deep/down/scripts/setup.sh", ".factory/notes.md", "bootstrap.sh", "tools/provision.sh"]  # fmt: skip
    assert images.offered(there) == [
        ".factory/setup.sh",  # where an agent that prepares a repository writes one: first
        ".factory/other.sh",
        "bin/setup",
        "bootstrap.sh",
        "scripts/setup.sh",
        "tools/provision.sh",
    ]


def test_a_container_from_a_repositorys_image_is_made_exactly_as_one_from_the_workbench():
    data = Path("/data")
    way = Containers(Docker(WORKBENCH, "factory", data, 8080, volume="factory-data", engine="factory"))
    way.problem, way.user, way.image_id = None, "1000:1000", "sha256:workbench"
    folders = (data / "work/s12", data / "accounts/3")
    plain = way.create("factory-s12", "session", 12, folders)
    own = way.create("factory-s12", "session", 12, folders, "factory-repository-3:9f2c4e1ab07d5c33")

    def but(argv: list[str]) -> list[str]:
        """The arguments, less the two things that may differ: the image, and the label made from it."""
        return [word for word in argv[:-2] if not word.startswith("foreman.spec=")]

    assert plain[-2:] == [WORKBENCH, "infinity"] and own[-2:] == ["factory-repository-3:9f2c4e1ab07d5c33", "infinity"]
    assert but(plain) == but(own) and "--user" in own and "ALL" in own  # never root, no privileges, the same folders
    assert plain != own  # another image makes another container, at the session's next turn


# --- when a session starts --------------------------------------------------------------------------


def test_a_session_starts_from_its_repositorys_image_which_is_built_first_when_it_is_not_there(live):
    docker = docker_for(live)
    project = live.project()
    repo = project["repos"][0]
    on_main(live, project, {".factory/setup.sh": SCRIPT, "src/app.py": "print('the repository itself')\n"})
    has_script(live, project)

    first = live.wait(live.ticket(project["id"])["id"], "done")

    [build] = docker.builds
    print_ = images.fingerprint(SCRIPT.encode(), docker.find(WORKBENCH)["Id"], 0)
    assert build["tag"] == f"factory-repository-{repo['id']}:{print_}"
    # The build sees the script and nothing else of the repository, and holds no secret.
    assert build["files"] == {"setup.sh": SCRIPT, "Dockerfile": images.recipe(WORKBENCH, "agent", "/home/agent")}
    assert build["labels"] == {
        "foreman.factory": "factory",
        "foreman.kind": "repository",
        "foreman.id": str(repo["id"]),
        "foreman.fingerprint": print_,
        "foreman.workbench": docker.find(WORKBENCH)["Id"],
    }
    assert "--no-cache" not in build["args"] and "--build-arg" not in build["args"] and "--secret" not in build["args"]
    assert build["within"] == 20 * 60  # the setting `image_build_minutes`
    session = first["sessions"][0]
    assert (session["image_kind"], session["image"], session["image_note"]) == ("repository", build["tag"], "")
    assert session["build_wait_since"] is None  # it waited, holding no slot, and the wait is over
    told = live.fake.turns[0].message
    assert "what this repository's setup script (.factory/setup.sh) installed." in told

    # The next session of the repository uses the image that is there.
    second = live.wait(live.ticket(project["id"], title="Another line")["id"], "done")
    assert len(docker.builds) == 1 and second["sessions"][0]["image"] == build["tag"]
    shown = setup_of(live, project)
    assert (shown["state"], shown["uses"], shown["image"]) == ("ready", "repository", build["tag"])
    assert shown["last_build"]["why"] == "session" and shown["last_build"]["state"] == "built"

    # Rebuild: the count goes up, which makes another image, built without Docker's cache.
    rebuilt = live.http.post(f"/api/repos/{repo['id']}/rebuild")
    assert rebuilt.status_code == 202
    going = rebuilt.json()["project"]["repos"][0]["setup"]  # the answer says at once that it is being built
    assert (going["state"], going["building"], going["rebuilds"]) == ("building", True, 1)
    until(lambda: len(docker.builds) == 2)
    again = docker.builds[1]
    assert "--no-cache" in again["args"] and again["tag"] != build["tag"]
    assert again["tag"].endswith(images.fingerprint(SCRIPT.encode(), docker.find(WORKBENCH)["Id"], 1))
    until(lambda: setup_of(live, project)["image"] == again["tag"])
    assert setup_of(live, project)["rebuilds"] == 1

    # An update of the factory brought another workbench image: the next session's image is built on it.
    docker.find(WORKBENCH)["Id"] = "sha256:the-workbench-of-a-newer-version"
    third = live.wait(live.ticket(project["id"], title="A third line")["id"], "done")
    assert len(docker.builds) == 3 and third["sessions"][0]["image"] == docker.builds[2]["tag"]
    assert docker.builds[2]["labels"]["foreman.workbench"] == "sha256:the-workbench-of-a-newer-version"


def test_when_a_build_fails_sessions_keep_the_last_image_that_built_and_the_owner_is_told_once(live):
    docker = docker_for(live)
    project = live.project()
    on_main(live, project, {".factory/setup.sh": SCRIPT})
    has_script(live, project)
    built = live.wait(live.ticket(project["id"])["id"], "done")["sessions"][0]["image"]

    # The script on the main branch changes, and no longer builds.
    on_main(live, project, {".factory/setup.sh": SCRIPT + "apt-get install -y no-such-tool\n"})
    docker.fails = True
    second = live.wait(live.ticket(project["id"], title="Another line")["id"], "done")

    session = second["sessions"][0]
    assert (session["image_kind"], session["image"]) == ("earlier", built)  # the last image that built
    assert "from an earlier version of its setup script" in session["image_note"]
    assert any(c["who"] == "factory" and c["body"] == session["image_note"] for c in second["comments"])
    assert len(docker.builds) == 2

    def told() -> list[dict]:
        listed = live.http.get("/api/notifications").json()["notifications"]
        return [one for one in listed if one["kind"] == "image"]

    assert len(told()) == 1 and told()[0]["link"] == f"/setup/projects/{project['id']}"
    assert told()[0]["body"] == "The build of .factory/setup.sh failed. A command in the script did not succeed."
    shown = setup_of(live, project)
    assert (shown["state"], shown["uses"], shown["image"]) == ("failed", "earlier", built)
    assert "no-such-tool" in shown["last_build"]["output"] and shown["problem"]  # the last lines of the build

    # The same script on the same workbench is not built again for every session, and the owner is not told again.
    third = live.wait(live.ticket(project["id"], title="A third line")["id"], "done")
    assert len(docker.builds) == 2 and third["sessions"][0]["image"] == built and len(told()) == 1

    # A repository whose image never built: its sessions run on the workbench, and the ticket says so plainly.
    other = live.project("Other")
    on_main(live, other, {".factory/setup.sh": SCRIPT})
    has_script(live, other)
    plain = live.wait(live.ticket(other["id"])["id"], "done")
    session = plain["sessions"][0]
    assert (session["image_kind"], session["image"]) == ("workbench", None)
    assert "runs on the workbench, without the tools the setup script" in session["image_note"]
    assert any(c["body"] == session["image_note"] for c in plain["comments"])
    assert "git, Node and Python only." in live.fake.turns[-1].message


# --- a change that touches the script ---------------------------------------------------------------


def test_the_chosen_script_is_on_its_repositorys_floor_wherever_it_is_kept():
    change = [("M", "scripts/tools.sh"), ("M", "src/app.py")]
    assert floor.touched(change) == []  # no built-in rule holds this path
    assert floor.touched(change, script="scripts/tools.sh") == [floor.SETUP_SCRIPT]
    assert floor.touched([("D", "scripts/tools.sh")], script="scripts/tools.sh") == [floor.SETUP_SCRIPT]
    assert floor.touched([("M", "src/app.py")], script="scripts/tools.sh") == []
    # A path is taken as it is written, never as a pattern.
    assert floor.touched([("M", "scripts/tools.sh")], script="scripts/*.sh") == []


def test_list_only_reports_trials_for_the_current_commit(desk):
    ticket = desk.ticket(desk.project()["id"])
    with desk.store.write() as conn:
        work.set_state(conn, ticket["id"], "checks")
        conn.execute(
            "INSERT INTO changes (ticket_id, repo_id, branch, title, body, head_commit, created_at) "
            "SELECT id, repo_id, key, title, wanted, '123', created_at FROM tickets"
        )
        conn.execute(
            "INSERT INTO image_builds (repo_id, kind, why, ticket_id, change_id, head_commit, path, state, created_at) "
            "SELECT repo_id, 'trial', 'trial', ticket_id, id, head_commit, 'setup.sh', 'waiting', created_at "
            "FROM changes"
        )
        assert work.tickets(conn)[0]["check_activity"] == "queued"
        conn.execute("UPDATE image_builds SET state = 'building'")
        assert work.tickets(conn)[0]["check_activity"] == "running"
        conn.execute("UPDATE changes SET head_commit = '456'")
        assert work.tickets(conn)[0]["check_activity"] == "unknown"


def test_a_change_to_the_script_is_built_once_as_a_trial_and_shown_before_the_owner_approves(live, monkeypatch):
    monkeypatch.setattr(delivery, "LOOK_EVERY", 0)
    docker = docker_for(live)
    host = Merging(live)
    project = live.project()
    repo = project["repos"][0]
    on_main(live, project, {"scripts/tools.sh": SCRIPT})

    chosen = live.http.post(f"/api/repos/{repo['id']}/setup-script", json={"path": "scripts/tools.sh"})
    assert chosen.status_code == 200, chosen.text
    shown = chosen.json()["project"]["repos"][0]["setup"]
    assert (shown["script"], shown["chosen_by"]) == ("scripts/tools.sh", "Sam")
    until(lambda: setup_of(live, project)["state"] == "ready")  # built beside the loop: the next session need not wait
    current = setup_of(live, project)["image"]

    docker.fails = True
    live.fake.script = steps(
        "echo 'apt-get install -y no-such-tool' >> scripts/tools.sh",
        "git add -A && git commit -q -m 'Install one more tool' && git push -q origin HEAD",
        "factory change open --title 'Install one more tool' --body 'What changed.'",
        "factory report --done 'Opened it.'",
    )
    waiting = live.wait(live.ticket(project["id"], title="One more tool")["id"], "approval")

    assert waiting["approval"] is False and host.merged == []  # nobody marked it: the script's path holds it
    assert waiting["floor"] == [floor.SETUP_SCRIPT]
    tried = waiting["trial_build"]
    assert (tried["state"], tried["path"], tried["current"]) == ("failed", "scripts/tools.sh", True)
    assert tried["commit"] == waiting["change"]["head_commit"] and "no-such-tool" in tried["output"]
    said = waiting["comments"][-1]["body"]
    assert "A trial build of scripts/tools.sh, as this change leaves it, failed." in said
    assert "A command in the script did not succeed. The last lines of its output are on the ticket." in said
    assert said.endswith("It waits for your approval.")
    trial = docker.builds[-1]
    assert trial["labels"]["foreman.kind"] == "trial" and ":trial-" in trial["tag"]
    assert trial["files"]["setup.sh"] == SCRIPT + "apt-get install -y no-such-tool\n"  # as the change's branch has it
    # The trial's image is removed when the build ends, and the session that made the change ran on main's.
    assert ("image", "rm", trial["tag"]) in docker.asked and trial["tag"] not in docker.names()
    assert waiting["sessions"][0]["image"] == current and setup_of(live, project)["image"] == current
    assert len([one for one in docker.builds if one["labels"]["foreman.kind"] == "trial"]) == 1  # once for a commit


# --- "Prepare this repository" ----------------------------------------------------------------------


def test_preparing_a_repository_makes_a_ticket_and_its_script_is_chosen_when_the_owner_approves(live, monkeypatch):
    monkeypatch.setattr(delivery, "LOOK_EVERY", 0)
    docker = docker_for(live)
    host = Merging(live)
    project = live.project()
    repo = project["repos"][0]
    assert setup_of(live, project)["can_prepare"] is True
    live.fake.script = steps(
        "mkdir -p .factory && printf '#!/bin/sh\\nset -eu\\n' > .factory/setup.sh",
        "echo 'Run make check.' > AGENTS.md",
        "git add -A && git commit -q -m 'Add a setup script' && git push -q origin HEAD",
        "factory change open --title 'Add a setup script' --body 'What changed.'",
        "factory report --done 'Opened it.'",
    )

    made = live.http.post(f"/api/repos/{repo['id']}/prepare")
    assert made.status_code == 200, made.text
    ticket = made.json()["ticket"]
    assert ticket["prepare"] is True and ticket["kind"] == "ship" and ticket["repo_id"] == repo["id"]
    for words in (".factory/setup.sh", "It stands alone", "It installs tools only", "not root", "agents file"):
        assert words in ticket["wanted"], words
    again = live.http.post(f"/api/repos/{repo['id']}/prepare")
    assert again.status_code == 409 and error(again) == "already_preparing" and ticket["key"] in again.text
    going = setup_of(live, project)
    assert going["can_prepare"] is False and going["prepare_ticket"]["id"] == ticket["id"]

    waiting = live.wait(ticket["id"], "approval")
    assert host.merged == []  # the change touches the floor: it waits for the owner
    assert "Files a repository keeps for the factory" in waiting["floor"]
    assert (waiting["trial_build"]["state"], waiting["trial_build"]["path"]) == ("built", ".factory/setup.sh")
    assert "A trial build of .factory/setup.sh, as this change leaves it, built." in waiting["comments"][-1]["body"]
    [trial] = docker.builds
    assert trial["labels"]["foreman.kind"] == "trial" and trial["tag"] not in docker.names()
    assert setup_of(live, project)["script"] is None  # nothing is chosen before the owner approves

    approved = live.http.post(f"/api/tickets/{ticket['id']}/approve", json={"commit": waiting["change"]["head_commit"]})
    assert approved.status_code == 200 and approved.json()["ticket"]["state"] == "done"
    shown = until(lambda: (now := setup_of(live, project))["state"] == "ready" and now)
    assert shown["script"] == ".factory/setup.sh" and "by approving" in shown["chosen_by"]
    assert shown["last_build"]["why"] == "merge" and docker.builds[-1]["labels"]["foreman.kind"] == "repository"
    assert shown["image"] in docker.names() and shown["can_prepare"] is False
    said = [c["body"] for c in live.view(ticket["id"])["comments"]]
    assert any(".factory/setup.sh is now the setup script" in body for body in said)
    refused = live.http.post(f"/api/repos/{repo['id']}/prepare")
    assert refused.status_code == 409 and error(refused) == "has_setup_script"


# --- without Docker ---------------------------------------------------------------------------------


def test_without_docker_the_choice_is_saved_nothing_is_built_and_the_status_says_why(live):
    project = live.project()
    repo = project["repos"][0]
    files = {".factory/setup.sh": SCRIPT, "scripts/bootstrap.sh": SCRIPT, "bin/setup": "#!/usr/bin/env bash\n"}
    on_main(live, project, files | {"bin/provision": "notes, not a script\n", "src/setup.py": "x = 1\n"})

    scan = live.http.get(f"/api/repos/{repo['id']}/setup-scripts").json()
    assert [one["path"] for one in scan["offered"]] == [".factory/setup.sh", "bin/setup", "scripts/bootstrap.sh"]
    assert scan["offered"][0]["first"] is True and scan["chosen"] is None and scan["problem"] == ""

    def choose(path):
        return live.http.post(f"/api/repos/{repo['id']}/setup-script", json={"path": path})

    assert choose("../outside.sh").status_code == 400 and error(choose("../outside.sh")) == "bad_path"
    missing = choose("scripts/not-there.sh")
    assert missing.status_code == 409 and error(missing) == "no_such_file" and "main branch" in missing.text
    shown = choose("scripts/bootstrap.sh").json()["project"]["repos"][0]["setup"]  # typed or picked: any file there
    assert (shown["script"], shown["state"], shown["uses"]) == ("scripts/bootstrap.sh", "off", "workbench")
    assert "sessions run as processes" in shown["words"] and shown["can_rebuild"] is False
    rebuild = live.http.post(f"/api/repos/{repo['id']}/rebuild")
    assert rebuild.status_code == 409 and error(rebuild) == "no_image_built"

    done = live.wait(live.ticket(project["id"])["id"], "done")  # a session works exactly as before
    assert done["sessions"][0]["image_kind"] is None and done["sessions"][0]["image_note"] == ""
    assert done["trial_build"] is None

    cleared = choose(None).json()["project"]["repos"][0]["setup"]
    assert (cleared["script"], cleared["state"], cleared["can_prepare"]) == (None, "none", True)
