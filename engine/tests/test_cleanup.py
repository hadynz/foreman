"""The cleanup: which working copies go, which images go, and that nothing the factory cannot
prove is its own is ever removed. Nothing here needs Docker: a stand-in keeps the images."""

import asyncio

from fake_docker import BROWSER, ENGINE, WORKBENCH, docker_for, image, on_main, until

from factory import cleanup, images
from factory.agents.fake import steps
from factory.cleanup import Found

OLD = "2026-01-01T00:00:00Z"  # long before any `cleanup_days`


def ours(repo_id: int, version: str, kind: str = "repository", prefix: str = "factory") -> dict:
    """The labels of an image this factory built for a repository."""
    labels = {"foreman.factory": prefix, "foreman.kind": kind, "foreman.id": str(repo_id)}
    return labels | ({"foreman.fingerprint": version} if kind == "repository" else {})


def test_only_images_the_factory_can_prove_are_its_own_are_ever_chosen():
    name = "factory-repository-3"
    then = "registry.example/team/foreman"
    seen = [  # the images this Engine was started with: before its last update, and now
        {"images": {"engine": {"id": "sha256:engine-1", "name": f"{then}:main"},
                    "workbench": {"id": "sha256:workbench-1", "name": f"{then}-workbench:1111"},
                    "browser": {"id": "sha256:browser-1", "name": f"{then}-browser:1111"}}},
        {"images": {"engine": {"id": "sha256:engine-0", "name": "sha256:engine-0"},
                    "workbench": {"id": "sha256:workbench-0", "name": f"{then}-workbench:0000"},
                    "browser": {"id": "sha256:browser-0", "name": f"{then}-browser:0000"}}},
        {"images": {"engine": {"id": "sha256:engine-2", "name": "sha256:engine-2"},
                    "workbench": {"id": "sha256:workbench-2", "name": f"{then}-workbench:2222"},
                    "browser": {"id": "sha256:browser-1", "name": f"{then}-browser:1111"}}},
    ]  # fmt: skip
    found = [
        # Not the factory's, in any way: never chosen, never even named.
        Found("sha256:a-database", ("postgres:16",)),
        Found("sha256:dangling"),
        Found("sha256:same-words", ("foreman-workbench:latest",)),  # a name like the factory's, and no proof
        # Built by somebody on top of one of the factory's images: it inherits the labels, and has another name.
        Found("sha256:a-child", ("my-own/thing:latest",), ours(3, "cccc")),
        # Another factory's on the same server.
        Found("sha256:theirs", ("other-repository-3:bbbb",), ours(3, "bbbb", prefix="other")),
        # The factory's label and name, with a tag the factory did not give.
        Found("sha256:retagged", (f"{name}:keep-me",), ours(3, "ffff")),
        # The factory's own, for repository 3: the current one, the last that built, and three that nothing needs.
        Found("sha256:current", (f"{name}:cccc",), ours(3, "cccc")),
        Found("sha256:last-good", (f"{name}:dddd",), ours(3, "dddd")),
        Found("sha256:stale", (f"{name}:eeee",), ours(3, "eeee"), 500),
        Found("sha256:stale-in-use", (f"{name}:9999",), ours(3, "9999")),
        Found("sha256:trial", (f"{name}:trial-7-abcdef012345",), ours(3, "", "trial")),
        Found("sha256:trial-going", (f"{name}:trial-8-abcdef012345",), ours(3, "", "trial")),
        # For a repository whose script was cleared, and for one whose current image cannot be worked out.
        Found("sha256:no-script", ("factory-repository-4:1234",), ours(4, "1234")),
        Found("sha256:cannot-tell", ("factory-repository-5:5678",), ours(5, "5678")),
        # Earlier versions of the factory's three images, and the ones it runs with now.
        Found("sha256:engine-1"),  # its tag moved to the newer one: it has no name now
        Found("sha256:workbench-1", (f"{then}-workbench:1111",)),
        Found("sha256:browser-1", (f"{then}-browser:1111",)),  # still the browser image it runs with
        Found("sha256:engine-0", ("backup:keep",)),  # somebody gave it a name of their own
        Found("sha256:workbench-0", (f"{then}-workbench:0000",)),  # a container was made from it
        Found("sha256:engine-2"),
        Found("sha256:workbench-2", (f"{then}-workbench:2222",)),
    ]
    asked = {
        "prefix": "factory",
        "used": {"sha256:stale-in-use", "sha256:workbench-0", "sha256:a-database"},
        "current": {3: {f"{name}:cccc", f"{name}:dddd"}, 5: None},
        "going": {f"{name}:trial-8-abcdef012345"},
        "seen": seen,
        "runs_with": {"sha256:engine-2", "sha256:workbench-2", "sha256:browser-1"},
    }

    remove, kept = cleanup.plan_images(found, **asked, updating=False)

    assert sorted(one["ref"] for one in remove) == [
        "factory-repository-3:eeee",
        "factory-repository-3:trial-7-abcdef012345",
        "factory-repository-4:1234",
        f"{then}-workbench:1111",  # by the name the factory knew it by
        "sha256:engine-1",  # by its id: it has no name
    ]
    assert {one["name"]: one["why"] for one in kept} == {
        f"{name}:9999": cleanup.IN_USE,
        f"{name}:trial-8-abcdef012345": cleanup.BEING_BUILT,
        "factory-repository-5:5678": cleanup.CANNOT_TELL,
        "backup:keep": cleanup.OTHER_NAME.format(name="backup:keep"),
        f"{then}-workbench:0000": cleanup.IN_USE,
    }
    touched = {one["id"] for one in [*remove, *kept]}
    for never in ("a-database", "dangling", "same-words", "a-child", "theirs", "retagged", "current", "last-good",
                  "engine-2", "workbench-2", "browser-1"):  # fmt: skip
        assert f"sha256:{never}" not in touched, never

    # While an update is running, or left a container behind, its way back may need the earlier version.
    remove, kept = cleanup.plan_images(found, **asked, updating=True)
    assert sorted(one["ref"] for one in remove) == [
        "factory-repository-3:eeee",
        "factory-repository-3:trial-7-abcdef012345",
        "factory-repository-4:1234",
    ]
    held = {one["id"] for one in kept if one["why"] == cleanup.UPDATING}
    assert held == {"sha256:engine-1", "sha256:workbench-1", "sha256:engine-0", "sha256:workbench-0"}


def test_a_sweep_removes_each_image_by_its_own_name_without_force_and_never_prunes(live):
    docker = docker_for(live)
    project = live.project()
    repo = project["repos"][0]
    on_main(live, project, {".factory/setup.sh": "#!/bin/sh\necho tools\n"})
    with live.store.write() as conn:
        conn.execute("UPDATE repos SET setup_script = '.factory/setup.sh' WHERE id = ?", (repo["id"],))
    current = live.wait(live.ticket(project["id"])["id"], "done")["sessions"][0]["image"]
    asyncio.run(cleanup.remember(live.engine))  # what this Engine runs with, as it writes it down when it starts

    # An update of the factory: the three names now lead to newer images, and the old ones have no name.
    for name in (ENGINE, WORKBENCH, BROWSER):
        old = docker.find(name)
        old["RepoTags"] = []
        docker.images.append(image(name, image_id=old["Id"] + "-newer"))
    asyncio.run(cleanup.remember(live.engine))
    newer = live.wait(live.ticket(project["id"], title="Another line")["id"], "done")["sessions"][0]["image"]
    assert newer != current  # built on the newer workbench

    name = f"factory-repository-{repo['id']}"
    docker.images += [
        image("postgres:16", size=5000),
        image("somebody/else:latest", ours(repo["id"], "1111")),  # the factory's labels, inherited, under another name
        image(f"{name}:trial-9-abcdef012345", ours(repo["id"], "", "trial")),  # left by an Engine that stopped
        image(f"{name}:0123456789abcdef", ours(repo["id"], "0123456789abcdef")),  # a fingerprint of long ago, in use
    ]
    docker.used = {docker.find(f"{name}:0123456789abcdef")["Id"]}
    docker.asked.clear()

    report = asyncio.run(cleanup.sweep(live.engine, "Sam"))

    removals = [args for args in docker.asked if args[:2] == ("image", "rm")]
    assert sorted(args[2] for args in removals) == sorted(
        [current, f"{name}:trial-9-abcdef012345", *(docker_id for docker_id in report_ids(removals))]
    )
    assert all(len(args) == 3 for args in removals)  # a name or an id, and nothing else: no force
    words = " ".join(" ".join(args) for args in docker.asked)
    assert "prune" not in words and "--force" not in words and " -f" not in words and "builder" not in words
    assert {"postgres:16", "somebody/else:latest", newer, f"{name}:0123456789abcdef"} <= docker.names()
    assert {ENGINE, WORKBENCH, BROWSER} <= docker.names()  # what it runs with now
    assert current not in docker.names() and not [one for one in docker.images if not one["RepoTags"]]
    said = report["images"]
    assert said["removed_count"] == 5 and said["problem"] == ""
    assert [(one["name"], one["why"]) for one in said["kept"]] == [(f"{name}:0123456789abcdef", cleanup.IN_USE)]
    assert report["by"] == "Sam" and "5 images" in report["words"]

    shown = live.http.get("/api/cleanup").json()
    assert shown["last"]["at"] == report["at"] and shown["running"] is False
    assert shown["settings"] == {"cleanup_on": True, "cleanup_hour": 4, "cleanup_days": 7}
    sizes = shown["sizes"]
    assert sizes["build_cache"] == {"bytes": 2_500_000_000, "words": "2.5GB", "problem": ""}  # reported, never cleared
    listed = {one["name"]: one for one in sizes["images"]["listed"]}
    assert set(listed) == {ENGINE, WORKBENCH, BROWSER, newer, f"{name}:0123456789abcdef"}  # only its own
    assert listed[newer]["own_bytes"] == 1200 - 1000  # what its script added on top of the workbench it shares
    assert listed[newer]["needed"] and listed[WORKBENCH]["needed"] and not listed[f"{name}:0123456789abcdef"]["needed"]


def report_ids(removals: list[tuple]) -> list[str]:
    """The removals that named an image by its id: the three of the earlier version, which have no name."""
    by_id = [args[2] for args in removals if args[2].startswith("sha256:")]
    assert len(by_id) == 3
    return by_id


def test_a_working_copy_goes_only_when_its_ticket_is_finished_and_its_commits_are_on_the_code_host(live):
    project = live.project()

    def session_of(ticket: dict) -> int:
        return live.view(ticket["id"])["sessions"][0]["id"]

    def closed(title: str, *commands: str) -> dict:
        live.fake.script = steps(*commands, "factory ask 'Which way?'")
        ticket = live.wait(live.ticket(project["id"], title=title)["id"], "needs_owner")
        assert live.http.post(f"/api/tickets/{ticket['id']}/close").status_code == 200
        return ticket

    shipped = live.wait(live.ticket(project["id"])["id"], "done")
    recent = live.wait(live.ticket(project["id"], title="A recent one")["id"], "done")
    commit = "git add -A && git commit -q -m 'Some work'"
    unpushed = closed("Never pushed", f"echo work > kept.txt && {commit}")
    pushed = closed("Pushed", f"echo work > sent.txt && {commit} && git push -q origin HEAD", "echo x > scratch.txt")
    live.fake.script = steps("false")  # a session that stops: its ticket needs the owner, and may be started again
    stopped = live.wait(live.ticket(project["id"], title="It stopped")["id"], "needs_owner")
    made = {"shipped": shipped, "recent": recent, "unpushed": unpushed, "pushed": pushed, "stopped": stopped}
    ids = {name: session_of(ticket) for name, ticket in made.items()}
    folders = {name: live.engine.work_dir / f"s{session_id}" for name, session_id in ids.items()}
    assert all(folder.is_dir() for folder in folders.values())
    with live.store.write() as conn:  # every session but the recent one ended long ago
        conn.execute("UPDATE sessions SET ended_at = ? WHERE id != ?", (OLD, ids["recent"]))

    report = asyncio.run(cleanup.sweep(live.engine, "Sam"))

    copies = report["copies"]
    assert {one["session_id"] for one in copies["removed"]} == {ids["shipped"], ids["pushed"]}
    assert [(one["session_id"], one["why"]) for one in copies["kept"]] == [(ids["unpushed"], cleanup.NOT_PUSHED)]
    assert not folders["shipped"].exists() and not folders["pushed"].exists()
    for name in ("recent", "unpushed", "stopped"):  # too recent; work that is nowhere else; a ticket not finished
        assert folders[name].is_dir(), name
    assert copies["freed_bytes"] > 0 and "2 working copies" in report["words"]
    assert live.view(shipped["id"])["sessions"][0]["copy_removed_at"] is not None
    assert live.view(unpushed["id"])["sessions"][0]["copy_removed_at"] is None
    assert report["images"]["removed_count"] == 0 and "processes" in report["images"]["problem"]  # no Docker here

    again = asyncio.run(cleanup.sweep(live.engine))
    assert again["copies"]["removed_count"] == 0 and again["copies"]["kept_count"] == 1
    assert again["words"].startswith("Nothing was removed")

    # From the Console: the owner starts one, and reads what the last one did and the sizes.
    assert live.http.post("/api/cleanup").status_code == 202
    shown = until(lambda: (now := live.http.get("/api/cleanup").json())["last"]["by"] == "Sam" and now)
    until(lambda: live.http.get("/api/cleanup").json()["running"] is False)
    sizes = live.http.post("/api/cleanup/measure").json()["sizes"]
    assert sizes["copies"]["count"] == 3 and sizes["copies"]["bytes"] > 0
    assert sizes["store_copies"] == {"count": 0, "bytes": 0} and sizes["build_cache"]["bytes"] is None
    assert shown["images_off"] == images.off(live.engine) != ""


def test_sizes_are_read_as_docker_writes_them():
    assert cleanup.docker_bytes("2.5GB") == 2_500_000_000 and cleanup.docker_bytes("512MB (40%)") == 512_000_000
    assert cleanup.docker_bytes("0B") == 0 and cleanup.docker_bytes("12.3kB") == 12_300
    assert cleanup.docker_bytes("nothing") is None
    assert cleanup.in_words(999) == "999 bytes" and cleanup.in_words(1_200_000_000) == "1.2 GB"
