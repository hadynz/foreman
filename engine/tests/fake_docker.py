"""A stand-in for the Engine's way to Docker, for the tests of repositories' images and of the
cleanup: it keeps images in a list, builds none, and writes down everything it was asked."""

import hashlib
import json
import os
import subprocess
import tempfile
import time
from pathlib import Path

from factory.procs import Result
from factory.workbench import Docker

WORKBENCH, BROWSER, ENGINE = "foreman-workbench:local", "foreman-browser:local", "foreman:local"


def image(name: str | None, labels: dict | None = None, size: int = 1000, image_id: str | None = None) -> dict:
    """One image as Docker describes it. With no name it has no tag: it is dangling."""
    made = image_id or "sha256:" + hashlib.sha256((name or "none").encode()).hexdigest()
    config = {"Labels": labels or {}, "User": "agent", "WorkingDir": "/home/agent"}
    return {"Id": made, "RepoTags": [name] if name else [], "Config": config, "Size": size}


class FakeDocker:
    def __init__(self, data_dir: Path, prefix: str = "factory") -> None:
        self.docker = Docker(WORKBENCH, prefix, Path(data_dir), 8080, "factory-data", prefix, browser=BROWSER)
        self.problem: str | None = None
        self.images = [image(WORKBENCH, size=900), image(BROWSER, size=800), image(ENGINE, size=700)]
        self.used: set[str] = set()  # the ids of images a container was made from
        self.asked: list[tuple[str, ...]] = []
        self.builds: list[dict] = []  # every build: its arguments, and what its folder held
        self.fails = False  # whether the next builds fail
        self.cache = "2.5GB"

    def find(self, name: str) -> dict | None:
        return next((one for one in self.images if name in one["RepoTags"] or name == one["Id"]), None)

    def names(self) -> set[str]:
        return {tag for one in self.images for tag in one["RepoTags"]}

    async def call(self, *args: str, check: bool = True) -> Result:
        self.asked.append(args)
        if args[:2] == ("image", "inspect"):
            found = self.find(args[-1])
            return Result(0, json.dumps(found) + "\n", "") if found else Result(1, "", "No such image")
        if args[:2] == ("image", "ls"):
            wanted = dict([args[-1].removeprefix("label=").split("=", 1)])
            ids = [one["Id"] for one in self.images if wanted.items() <= one["Config"]["Labels"].items()]
            return Result(0, "\n".join(ids) + "\n", "")
        if args[:2] == ("image", "rm"):
            found = self.find(args[-1])
            if found is None:
                return Result(1, "", f"Error response from daemon: No such image: {args[-1]}")
            if found["Id"] in self.used:
                return Result(1, "", "Error response from daemon: conflict: unable to remove, a container uses it")
            found["RepoTags"] = [tag for tag in found["RepoTags"] if tag != args[-1]]
            if not found["RepoTags"]:
                self.images.remove(found)
            return Result(0, f"Untagged: {args[-1]}\n", "")
        if args[0] == "ps":
            return Result(0, "abc123\n" if args[-1].removeprefix("ancestor=") in self.used else "", "")
        if args[:2] == ("container", "inspect"):
            return Result(0, f"{self.find(ENGINE)['Id']}|{ENGINE}\n", "")
        if args[:2] == ("system", "df"):
            rows = [{"Type": "Images", "Size": "9GB"}, {"Type": "Build Cache", "Size": self.cache}]
            return Result(0, "\n".join(json.dumps(row) for row in rows) + "\n", "")
        raise AssertionError(f"the stand-in for Docker was asked something it does not know: {args}")

    async def build(self, args: list[str], within: float) -> tuple[int | None, str]:
        folder = Path(args[-1])
        tag = args[args.index("--tag") + 1]
        labels = dict(args[i + 1].split("=", 1) for i, word in enumerate(args) if word == "--label")
        held = {file.name: file.read_text() for file in folder.iterdir()}
        self.builds.append({"args": args, "tag": tag, "labels": labels, "files": held, "within": within})
        if self.fails:
            return 100, "Reading package lists...\nE: Unable to locate package no-such-tool\nexit code: 100\n"
        self.images.append(image(tag, labels, size=1200))
        return 0, "Setting up a-tool (1.2.3) ...\ndone\n"


def docker_for(live, prefix: str = "factory") -> FakeDocker:
    """Give a running factory the stand-in in place of Docker. Its look at every repository's
    image, made once when an Engine starts, counts as made: a test says itself what is built."""
    docker = live.engine.images.way = FakeDocker(live.engine.data_dir, prefix)
    live.engine.images.started = True
    return docker


def on_main(live, project: dict, files: dict[str, str]) -> None:
    """Commit files to the main branch of a project's repository, on the stand-in code host."""
    env = os.environ | {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull}
    who = ["-c", "user.name=Test", "-c", "user.email=test@example.com", "-c", "commit.gpgsign=false"]
    with tempfile.TemporaryDirectory() as folder:

        def git(*args: str) -> None:
            subprocess.run(["git", *who, *args], cwd=folder, env=env, capture_output=True, check=True)

        git("clone", "--quiet", str(live.host_repo(project)), ".")
        for path, text in files.items():
            file = Path(folder) / path
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_text(text)
        git("add", "-A")
        git("commit", "--quiet", "-m", "Change the main branch")
        git("push", "--quiet", "origin", "HEAD:main")


def until(what, timeout: float = 30):
    """What `what` gives, once it gives something."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        found = what()
        if found:
            return found
        time.sleep(0.05)
    raise AssertionError("it never came")
