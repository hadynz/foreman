"""What a failed check printed about its failure: the failing tests by name, and their error output.

An agent sent back after a failed check is told this, so that it can tell a real failure from one
that has nothing to do with its change without asking the owner (`factory.delivery`), and the run
report names the failing tests of each failed run (`factory.modules.reviews`).

It is read from the check's own log, as the code host gives it (`CodeHost.check_log`): only what the
check itself printed, the same as the code host shows anyone who opens the check. Nothing is added
to it. The log is read for the shapes the common test runners print:

- pytest's short summary:          `FAILED tests/test_x.py::test_y - AssertionError: ...` (and `ERROR`)
- TAP, as `node --test` prints it: `not ok 3 - the name`
- the spec and list reporters:     `✖ the name (12ms)`, `✘ 1 [chromium] › a.spec.ts:3:1 › the name`

For named failures give pytest's sections or the output leading up to the failure.
Otherwise keep the first error and the actual end, including errors after the test summary.
"""

from __future__ import annotations

import re

MOST_TESTS = 20  # failing tests named for one check; more are counted, not named
MOST_OUTPUT = 4000  # characters of output kept for one check
TAIL_LINES = 20  # end of a job that named no test
NAME_LENGTH = 200

_STAMP = re.compile(r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?Z ?")  # GitHub Actions starts each line with one
_COLOUR = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")
_PYTEST = re.compile(r"^(?:FAILED|ERROR) (\S+)(?: - .*)?$")
_TAP = re.compile(r"^\s*not ok \d+ - (.+?)(?:\s+#.*)?$")
_MARKED = re.compile(r"^\s*[✖✘×]\s+(.+?)(?:\s+\(\d+(?:\.\d+)?m?s\))?$")
_SECTION = re.compile(r"^=+ (.+?) =+$")
_CLOSING = re.compile(r"^(?:=+ )?\d+ (?:failed|passed|errors?)\b.* in [\d.]+s")
_OUTPUT_SECTIONS =("FAILURES", "ERRORS", "short test summary info")
_FAILED_HERE = "##[error]"


def _lines(log: str) -> list[str]:
    out = []
    for line in log.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        line = _COLOUR.sub("", _STAMP.sub("", line)).rstrip()
        if line.startswith(("##[group]", "##[endgroup]")):
            continue
        out.append(line)
    return out


def tests(lines: list[str]) -> list[str]:
    """The failing tests a log names, each once, in the order it first names them."""
    found: list[str] = []
    for line in lines:
        match = _PYTEST.match(line) or _TAP.match(line) or _MARKED.match(line)
        if match:
            name = match.group(1).strip()[:NAME_LENGTH]
            if name and name not in found:
                found.append(name)
    return found


def _sections(lines: list[str]) -> list[str]:
    """pytest's sections of failures, errors and its short summary, in the order printed."""
    kept: list[str] = []
    keeping = False
    for line in lines:
        if kept and _CLOSING.match(line):
            kept.append(line)  # "1 failed, 1179 passed in 160.12s", framed in = or not
            break
        heading = _SECTION.match(line)
        if heading:
            keeping = heading.group(1) in _OUTPUT_SECTIONS
        if keeping:
            kept.append(line)
    return kept


def _tail(lines: list[str]) -> list[str]:
    """The end of a log, up to where the job said it failed."""
    end = next((n for n, line in enumerate(lines) if line.startswith(_FAILED_HERE)), len(lines))
    while end > 0 and not lines[end - 1].strip():
        end -= 1
    return lines[max(0, end - 60) : end + 1]


def cut(text: str, most: int = MOST_OUTPUT) -> str:
    """Text no longer than `most`: its start and its end, with a line between saying how much was left out."""
    if len(text) <= most:
        return text
    head = text[: most * 2 // 3].rsplit("\n", 1)[0]
    tail = text[-(most - len(head) - 60) :].split("\n", 1)[-1]
    left = len(text.split("\n")) - len(head.split("\n")) - len(tail.split("\n"))
    return f"{head}\n... ({max(left, 1)} lines left out) ...\n{tail}"


_ERROR = re.compile(r"##\[error\]|\b\w*error\b|\b(?:fatal|exception|traceback|panic|failed)\b", re.I)
# The host masks registered secrets. Also mask common credentials in unregistered output
# before any text is clipped, saved or handed to a session.
_SECRET = re.compile(
    r"""(?ix)
    (?:\b(?:[\w-]{0,100}(?:token|password|passwd|secret|api[_-]?key)|authorization|cookie|set-cookie)\b
    ["']?\s*[:=]\s*|--(?:token|password|secret|api-key)\s+).*
    |\b(?:bearer|basic)\s+\S+|\b(?:gh[pousr]_|github_pat_|sk-)[\w-]+
    |https?://[^/\s]+@|[?&](?:sig|signature|x-amz-signature)=[^\s&]+"""
)


def is_error(line: str) -> bool:
    return bool(_ERROR.search(line))


def _excerpt(lines: list[str]) -> list[str]:
    while lines and not lines[-1].strip():
        lines.pop()
    first = next((line for line in lines[:-TAIL_LINES] if is_error(line)), None)
    return ([first, "..."] if first else []) + lines[-TAIL_LINES:]


def read(log: str | None) -> dict:
    """`{"tests": [names], "more": count not named, "output": text}` for one failed check's log. An
    empty or missing log gives no tests and no output."""
    lines = [_SECRET.sub("***", line) for line in _lines(log or "")]
    if not any(line.strip() for line in lines):
        return {"tests": [], "more": 0, "output": ""}
    named = tests(lines)
    kept = (_sections(lines) or _tail(lines)) if named else _excerpt(lines)
    output = "\n".join(kept).strip("\n")
    return {"tests": named[:MOST_TESTS], "more": max(0, len(named) - MOST_TESTS), "output": cut(output)}
