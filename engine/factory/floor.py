"""The safety floor: the kinds of change that always need the owner's approval.

A change that touches any of these waits for the owner, whatever its ticket says, because it
could weaken the checks or the safety of what is live. The floor is decided from the
files a change touches, read from the push gate's own copy of the repository, so it works the
same on every code host and an agent cannot argue with it.

Each project can have patterns of its own, which the owner adds in the Console and which hold for
every repository of the project. A pattern is a path with `*` (anything but a slash), `**`
(anything, slashes included) and `?` (one character).

A repository's setup script (`factory.images`) is on that repository's floor by itself, wherever
the owner chose it: the factory runs it as root when it builds the repository's image.
"""

from __future__ import annotations

import re
from functools import cache
from pathlib import Path

from factory.procs import engine_env, run

RULES: list[tuple[str, list[str]]] = [
    (
        "Pipelines and checks",
        [".github/**", ".gitlab-ci.yml", "bitbucket-pipelines.yml", ".circleci/**", "**/Makefile", "**/justfile"],
    ),
    (
        "How the code is deployed",
        ["deploy/**", "infra/**", "**/Dockerfile*", "**/docker-compose*.y*ml", "**/compose*.y*ml", "**/*.tf"],
    ),
    (
        "Dependencies",
        [
            "**/package.json",
            "**/package-lock.json",
            "**/pnpm-lock.yaml",
            "**/yarn.lock",
            "**/pyproject.toml",
            "**/uv.lock",
            "**/requirements*.txt",
            "**/Pipfile*",
            "**/go.mod",
            "**/go.sum",
            "**/Cargo.toml",
            "**/Cargo.lock",
            "**/Gemfile*",
            "**/*.gradle*",
            "**/Package.swift",
            "**/Package.resolved",
        ],
    ),
    ("AI prompts and model settings", ["**/prompts/**", "**/*.prompt", "**/*.prompt.*"]),
    ("Secrets and config", ["**/.env*", "**/*.env", "**/secrets/**", "**/*.pem", "**/*.key"]),
    ("Instructions for agents", ["**/AGENTS.md", "**/CLAUDE.md", ".claude/**", ".codex/**"]),
    ("Files a repository keeps for the factory", [".factory/**"]),
]
TESTS = ["**/test_*.py", "**/*_test.*", "**/*.test.*", "**/*.spec.*", "tests/**", "**/tests/**", "**/__tests__/**"]
WEAKER_TESTS = "Weaker tests (a test file was deleted)"
OWN = "This project's own floor"
SETUP_SCRIPT = "This repository's setup script"


@cache
def _matcher(pattern: str) -> re.Pattern:
    out, i = "", 0
    while i < len(pattern):
        if pattern.startswith("**/", i):
            out, i = out + "(?:.*/)?", i + 3
        elif pattern.startswith("**", i):
            out, i = out + ".*", i + 2
        elif pattern[i] == "*":
            out, i = out + "[^/]*", i + 1
        elif pattern[i] == "?":
            out, i = out + "[^/]", i + 1
        else:
            out, i = out + re.escape(pattern[i]), i + 1
    return re.compile(out)


def matches(path: str, patterns: list[str]) -> bool:
    return any(_matcher(pattern).fullmatch(path) for pattern in patterns)


def own_patterns(text: str) -> list[str]:
    """A project's own patterns: one per line, blank lines and lines starting with # left out."""
    return [line.strip() for line in text.splitlines() if line.strip() and not line.strip().startswith("#")]


def touched(changed: list[tuple[str, str]], extra: str = "", script: str | None = None) -> list[str]:
    """The names of the floor rules a change touches. `changed` is (status letter, path) per file,
    `extra` the project's own patterns, and `script` the path of the repository's setup script,
    where it has one: a path, taken as it is written and never as a pattern."""
    names = [name for name, patterns in RULES if any(matches(path, patterns) for _, path in changed)]
    if any(status == "D" and matches(path, TESTS) for status, path in changed):
        names.append(WEAKER_TESTS)
    own = own_patterns(extra)
    if own and any(matches(path, own) for _, path in changed):
        names.append(OWN)
    if script and any(path == script for _, path in changed):
        names.append(SETUP_SCRIPT)
    return names


async def changed_files(gate: Path, main_branch: str, branch: str) -> list[tuple[str, str]]:
    """What a branch changes since it left the main branch, read from the gate's copy."""
    diff = await run(
        ["git", "diff", "--name-status", "--no-renames", f"refs/heads/{main_branch}...refs/heads/{branch}"],
        cwd=gate,
        env=engine_env(),
    )
    files = []
    for line in diff.out.splitlines():
        status, _, path = line.partition("\t")
        if path:
            files.append((status[:1], path))
    return files


async def changed_size(gate: Path, main_branch: str, branch: str) -> tuple[int, int, int]:
    """How big a branch's change is since it left the main branch, read from the gate's copy as
    `changed_files` reads it: files changed, lines added, lines removed. A binary file counts as
    a file, with no lines."""
    diff = await run(
        ["git", "diff", "--numstat", "--no-renames", f"refs/heads/{main_branch}...refs/heads/{branch}"],
        cwd=gate,
        env=engine_env(),
    )
    files = added = removed = 0
    for line in diff.out.splitlines():
        plus, minus, path = (line.split("\t", 2) + ["", ""])[:3]
        if not path:
            continue
        files += 1
        added += int(plus) if plus.isdigit() else 0
        removed += int(minus) if minus.isdigit() else 0
    return files, added, removed


def rules_view() -> list[dict]:
    built_in = [{"name": name, "patterns": patterns} for name, patterns in RULES]
    return [*built_in, {"name": WEAKER_TESTS, "patterns": TESTS}]
