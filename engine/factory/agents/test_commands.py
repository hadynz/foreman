"""Identify common local test invocations before the activity label is shortened.

Only a runner name is added to the event, never its arguments or its output.
"""

import re
import shlex
from pathlib import PurePath

_RUNNER = re.compile(
    r"pytest|py\.test|tox|nox|jest|vitest|mocha|rspec|phpunit|ctest|"
    r"unittest|nosetests|bats|mix_test|test\.sh|run_tests\.sh"
)
_SUBCOMMANDS = {
    "npm",
    "pnpm",
    "yarn",
    "bun",
    "deno",
    "playwright",
    "go",
    "cargo",
    "dotnet",
    "make",
    "mvn",
    "mvnw",
    "gradle",
    "gradlew",
    "swift",
    "xcodebuild",
    "mix",
    "flutter",
    "rake",
    "rails",
    "manage.py",
    "just",
}


def runner(command: str) -> str | None:
    """Recognize command positions, including shell wrappers, without executing any text."""
    try:
        lexer = shlex.shlex(command[:16384], posix=True, punctuation_chars=";&|()\n")
        lexer.whitespace = " \t\r"
        lexer.whitespace_split = True
        parts = []
        for word in lexer:
            if word and all(c in ";&|()\n" for c in word):
                if found := _invocation(parts):
                    return found
                parts = []
            else:
                parts.append(word)
        return _invocation(parts)
    except (ValueError, RecursionError):
        return None  # a truncated activity label or unmatched quote


def _invocation(parts: list[str]) -> str | None:
    while parts:
        name = PurePath(parts[0]).name
        args = parts[1:]
        if name in ("sh", "bash", "zsh", "dash") and len(args) >= 2 and args[0] in ("-c", "-lc"):
            return runner(args[1])
        if name in ("env", "time", "npx", "exec", "command", "uvx") or re.match(r"^\w+=", parts[0]):
            parts = args
        elif name in ("uv", "poetry", "pipenv", "bundle", "pnpm", "yarn", "bun") and args[:1] in (["run"], ["exec"]):
            if name in ("pnpm", "yarn", "bun") and len(args) > 1 and re.fullmatch(r"tests?(?:[:_-][\w-]+)?", args[1]):
                return f"{name} {args[1]}"
            parts = args[1:]
            while parts and parts[0].startswith("-"):
                parts = parts[2:] if parts[0] in ("--project", "--directory", "--with") else parts[1:]
        elif re.fullmatch(r"python[.\d]*", name) and args[:1] == ["-m"]:
            parts = args[1:]
        elif _RUNNER.fullmatch(name):
            return name
        elif name == "node" and "--test" in args:
            return "node --test"
        elif name in _SUBCOMMANDS:
            if name in ("npm", "pnpm", "yarn", "bun") and args[:1] in (["install"], ["add"], ["remove"]):
                return None
            if any(re.fullmatch(r"tests?(?:[:_-][\w-]+)?|t", a) for a in args):
                return f"{name} test"
            return None
        else:
            break
    return None
