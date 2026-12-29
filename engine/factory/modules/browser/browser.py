"""The evidence browser: a picture, or a short recording, of the web pages a session is serving.

An agent may want one at any time: to show the owner something, or as evidence of its work before
its change is opened. It asks through the `factory` command, and the Engine does the rest:

- `factory screenshot <address>`: one picture, at a named size or a given one.
- `factory record`: a recording of a short flow, given as a few steps (`STEPS`).
- `factory browser`: an address the session's own test script can connect to, for a flow too
  involved for a few steps.

**Where the browser is.** In a container of its own beside the session's, started from the browser
image the first time the session asks (`factory.workbench.Browser`). It shares the session's
container's network, so `localhost` in the browser is the dev server the agent started. It holds
no working copy, no account and no key: the Engine takes the picture out of it as the answer to a
command and hands it to the `factory` command, which writes the file where the agent said, inside
the session's own container. So the Engine never writes to a path an agent named.

**A failure here is the failure of one command.** A page that does not open, a step that fails,
a browser out of memory: each is said in words the agent can act on, and its turn carries on.

**Where sessions are processes** (a checkout, the tests, development mode with no Docker) there is
no browser. A picture is then a plain grey one of the size asked for, and a recording a second
of plain grey, each saying so, as the picture of a stand-in machine's desktop does: enough to try the
flow from the command to the ticket. `factory browser` is refused there.

Which kinds of session: every kind that works in a repository's code or makes something to look at
(ship, plan, and an idea being explored, which may make a prototype). A run review reads the
factory's record and runs nothing, so these are closed to it (`factory.guide.CLOSED`).

A picture of a desktop program is another thing: `factory desktop screenshot` (`factory.modules.machines`).
"""

from __future__ import annotations

import base64
import shlex
import sqlite3
from typing import TYPE_CHECKING
from urllib.parse import urlsplit

from factory.auth import Refused
from factory.pictures import placeholder
from factory.refusals import NO_REVIEW
from factory.workbench import BROWSER_PORT, BrowserTrouble, Unavailable

if TYPE_CHECKING:
    from factory.engine import Engine

# The named sizes: width, height, how many dots to a point, and whether the page is told it is on
# a phone or a tablet (a touch screen, and the page's own width for small screens).
SIZES: dict[str, tuple[int, int, int, bool]] = {
    "phone": (390, 844, 2, True),
    "tablet": (820, 1180, 2, True),
    "desktop": (1440, 900, 1, False),
}
DEFAULT_SIZE = "desktop"
SMALLEST, WIDEST = 200, 4000  # of a size given as numbers, each way
WAIT_UNTIL = ("load", "domcontentloaded", "networkidle", "commit")  # when a page counts as open
# The steps of a recording: each verb, and how many words follow it.
STEPS: dict[str, int] = {"open": 1, "click": 1, "type": 2, "press": 1, "hover": 1, "wait": 1, "wait-for": 1}
MOST_STEPS = 40
LONGEST_WAIT = 30.0  # seconds one `wait` step may take
SHOT_WITHIN = 75  # seconds the Engine waits for a picture: the page has 30 to open
RECORDING_WITHIN = 105  # ...and for a recording, whose steps have 80 between them
STAND_IN = (
    "Sessions here run as processes, with no evidence browser: this is a plain grey {what} in its place, "
    "so that the rest can be tried."
)
NO_ADDRESS = (
    "There is no evidence browser where sessions run as processes (a checkout, or development mode with no "
    "Docker), so there is nothing to connect to. `factory screenshot` and `factory record` give a plain grey "
    "stand-in there."
)
SIZE = (
    f"A size is one of {', '.join(SIZES)}, or a width and a height in points such as 1280x720, "
    f"each from {SMALLEST} to {WIDEST}."
)
ADDRESS = (
    "Give the address of a page over http or https, such as http://localhost:3000/settings. The browser shares "
    "your session's network, so `localhost` is the server you started."
)
STEP = (
    "A step is one of: `open <address>`, `click <selector>`, `type <selector> <text>`, `press <key>`, "
    "`hover <selector>`, `wait <seconds>`, `wait-for <selector>`. Put quotes round a selector or a text that "
    "holds a space."
)


READY = "ready. It starts the first time you ask, which takes a few seconds."
# What an agent is told when no browser can be started. It names nothing of the install: not the
# image, not how the server is set up. Those are for the owner, and readiness says them in Settings.
NOT_THERE = (
    "No picture can be taken here: the evidence browser cannot be started on this server. Only the owner "
    "can put that right, and the Settings page explains how. If the work cannot be shown without a "
    "picture, say so with `factory ask`; otherwise carry on without one."
)
STANDS_IN = (
    "a stand-in here. Sessions run as processes with no browser, so a picture is plain grey and "
    "`factory browser` is refused."
)


def state(engine: Engine, agent: str) -> str:
    """How the evidence browser stands for a session of this agent, in a few words: for the
    session's first message, and for `factory help`."""
    try:
        if engine.agents.browser(0, agent) is None:
            return STANDS_IN
    except Unavailable:
        return f"not there. {NOT_THERE}"
    return f"not there. {NOT_THERE}" if engine.agents.browser_refusal() else READY


def _open_to(engine: Engine, session: sqlite3.Row) -> None:
    with engine.store.read() as conn:
        kind = conn.execute("SELECT kind FROM tickets WHERE id = ?", (session["ticket_id"],)).fetchone()["kind"]
    if kind == "review":
        raise Refused("not_for_reviews", NO_REVIEW, 409)


def checked_address(value: object) -> str:
    """An address a browser may be sent to: http or https, with a server. One given without
    `http://` is taken as http, since that is how a dev server's address is usually said."""
    text = value.strip() if isinstance(value, str) else ""
    if text and "://" not in text:
        text = f"http://{text}"
    try:
        parts = urlsplit(text)
        named = bool(parts.hostname) and (parts.port or 1) > 0  # a port that is no number is refused here
    except ValueError:
        named = False
    if not named or parts.scheme not in ("http", "https") or len(text) > 2000 or any(c.isspace() for c in text):
        raise Refused("bad_page", f"{ADDRESS} Got {str(value)[:200]!r}.")
    return text


def checked_size(value: object) -> tuple[str, dict]:
    """A size as it is said back, and as the browser is asked for it."""
    text = (value.strip().lower() if isinstance(value, str) else "") or DEFAULT_SIZE
    if text in SIZES:
        width, height, scale, mobile = SIZES[text]
        return f"{text}, {width}x{height}", {"width": width, "height": height, "scale": scale, "mobile": mobile}
    wide, by, high = text.partition("x")
    if by and wide.isdigit() and high.isdigit() and all(SMALLEST <= int(n) <= WIDEST for n in (wide, high)):
        return f"{int(wide)}x{int(high)}", {"width": int(wide), "height": int(high), "scale": 1, "mobile": False}
    raise Refused("bad_size", f"{SIZE} Got {str(value)[:80]!r}.")


def checked_steps(lines: object) -> list[list[str]]:
    """The steps of a recording, each as its verb and the words after it."""
    if not isinstance(lines, list) or not all(isinstance(line, str) for line in lines):
        raise Refused("bad_request", "The request has a wrong type for: steps.")
    steps: list[list[str]] = []
    for line in lines:
        try:
            words = shlex.split(line)
        except ValueError as problem:
            raise Refused("bad_step", f"The step `{line[:200]}` could not be read ({problem}). {STEP}") from None
        if not words:
            continue
        verb, rest = words[0].lower(), words[1:]
        if verb not in STEPS or len(rest) != STEPS[verb]:
            raise Refused("bad_step", f"`{line[:200]}` is not a step. {STEP}")
        if verb == "open":
            rest = [checked_address(rest[0])]
        if verb == "wait":
            try:
                seconds = float(rest[0])
            except ValueError:
                seconds = -1.0
            if not 0 < seconds <= LONGEST_WAIT:
                said = f"a wait is a number of seconds, more than 0 and at most {LONGEST_WAIT:.0f}"
                raise Refused("bad_step", f"`{line[:200]}`: {said}.")
        steps.append([verb, *rest])
    if not steps or steps[0][0] != "open":
        raise Refused("bad_step", f"A recording starts with `open <address>`. {STEP}")
    if len(steps) > MOST_STEPS:
        most = f"A recording takes at most {MOST_STEPS} steps."
        raise Refused("bad_step", f"{most} Got {len(steps)}. Record less in one go.")
    return steps


def _browser(engine: Engine, session: sqlite3.Row):
    try:
        return engine.agents.browser(session["id"], session["agent"])
    except Unavailable:
        raise Refused("no_browser", NOT_THERE, 503) from None


async def _ask(browser, request: dict, within: float) -> dict:
    try:
        return await browser.ask(request, within)
    except Unavailable:  # no image: the owner is told which, and how to build it, in Settings
        raise Refused("no_browser", NOT_THERE, 503) from None
    except BrowserTrouble as trouble:
        raise Refused("browser_failed", str(trouble), 503) from None


async def screenshot(engine: Engine, session: sqlite3.Row, asked: dict) -> dict:
    """One picture of one address, as a PNG in base64, with what to tell the agent about it."""
    _open_to(engine, session)
    address = checked_address(asked.get("address"))
    said, size = checked_size(asked.get("size"))
    wait_until = asked.get("wait_until") or "load"
    if wait_until not in WAIT_UNTIL:
        raise Refused("bad_request", f"--wait-until is one of {', '.join(WAIT_UNTIL)}. Got {str(wait_until)[:40]!r}.")
    wait_for = asked.get("wait_for") or ""
    if not isinstance(wait_for, str) or len(wait_for) > 500:
        raise Refused("bad_request", "--wait-for is one selector, of at most 500 characters.")
    browser = _browser(engine, session)
    if browser is None:
        picture = placeholder(size["width"], size["height"])
        return _taken(picture, address, said, STAND_IN.format(what="picture"))
    request = {"do": "screenshot", "address": address, "full_page": bool(asked.get("full_page"))}
    answer = await _ask(browser, request | size | {"wait_until": wait_until, "wait_for": wait_for}, SHOT_WITHIN)
    if not answer.get("ok"):
        raise Refused("no_picture", str(answer.get("error") or "The browser took no picture."), 409)
    return _taken(base64.b64decode(answer["data"]), address, said, str(answer.get("note") or ""))


def _taken(data: bytes, address: str, size: str, note: str, failed: str = "") -> dict:
    return {"data": base64.b64encode(data).decode(), "address": address, "size": size, "note": note, "failed": failed}


async def record(engine: Engine, session: sqlite3.Row, asked: dict) -> dict:
    """A recording of a few steps, as a WebM in base64. When a step failed, `failed` says which,
    and the recording still shows everything up to it."""
    _open_to(engine, session)
    steps = checked_steps(asked.get("steps"))
    said, size = checked_size(asked.get("size"))
    browser = _browser(engine, session)
    if browser is None:
        return _taken(stand_in_recording(), steps[0][1], said, STAND_IN.format(what="recording"))
    answer = await _ask(browser, {"do": "record", "steps": steps} | size, RECORDING_WITHIN)
    if not answer.get("data"):
        raise Refused("no_recording", str(answer.get("error") or "The browser made no recording."), 409)
    failed = "" if answer.get("ok") else str(answer.get("error") or "A step failed.")
    return _taken(base64.b64decode(answer["data"]), steps[0][1], said, "", failed)


async def address(engine: Engine, session: sqlite3.Row) -> dict:
    """Where a session's own test script finds a browser to drive: started if it is not there."""
    _open_to(engine, session)
    browser = _browser(engine, session)
    if browser is None:
        raise Refused("no_browser", NO_ADDRESS, 409)
    try:
        answer = await browser.serve()
    except Unavailable:
        raise Refused("no_browser", NOT_THERE, 503) from None
    except BrowserTrouble as trouble:
        raise Refused("browser_failed", str(trouble), 503) from None
    if not answer.get("ok"):
        why = str(answer.get("error") or "It did not start.")
        raise Refused("browser_failed", f"The browser for your script did not start. {why} Try again.", 503)
    return {"address": f"http://127.0.0.1:{BROWSER_PORT}", "browser": str(answer.get("browser") or "")}


# A second of plain grey, 320 by 200, as the browser image itself recorded it: a real WebM, in base64.
GREY_RECORDING = (
    "GkXfo59ChoEBQveBAULygQRC84EIQoKEd2VibUKHgQJChYECGFOAZwEAAAAAAASTEU2bdLpNu4tTq4QVSalmU6yBoU27i1OrhBZU"
    "rmtTrIHhTbuMU6uEElTDZ1OsggEwTbuMU6uEHFO7a1OsggR97AEAAAAAAABZAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAVSalmuyrXsYMPQkBNgIxM"
    "YXZmNjEuMS4xMDBXQYxMYXZmNjEuMS4xMDBEYYgLX3V8w2CRwESJiECPQAAAAAAAFlSua8quAQAAAAAAAEHXgQFzxYi4622uq4eF"
    "55yBACK1nINlbmeGhVZfVlA5g4EBI+ODhAJiWgDglbCCAUC6gciagQJVsIhVt4ECVbiBAhJUw2f+c3OfY8CAZ8iZRaOHRU5DT0RF"
    "UkSHjExhdmY2MS4xLjEwMHNz2WPAi2PFiLjrba6rh4XnZ8ikRaOHRU5DT0RFUkSHl0xhdmM2MS4zLjEwMCBsaWJ2cHgtdnA5Z8ih"
    "RaOIRFVSQVRJT05Eh5MwMDowMDowMS4wMDAwMDAwMDAAH0O2dULE54EAo+uBAACAgkmDQgAT8Ax2BDgkHBgoAADAR9jOsDoOvaOw"
    "v0AAavzLsypkKDb+Y/KDD0SpEQv+4gzKmQoNv5j8oMPRKkQ6ANrMzRozD/IiqjLj21z6EzE61FP/WIHFP/k9zXsRsqPCT/TMSMot"
    "gKOagQAoAIYAQJKcJEaAAAdwrCdYuFAAWE4eUU6jloEAUACGAECSnCRHQAADcAAAWE4eUU6jloEAeACGAECSnCRGoAADcAAAWE4e"
    "UU6jloEAoACGAECSnCBGAAADcAAAWE4eUU6jloEAyACGAECSnCBFgAADcAAAWE4eUU6jloEA8ACGAECSnCBFIAADcAAAWE4eUU6j"
    "loEBGACGAECSnBxEoAADcAAAWE4eUU6jloEBQACGAECSnBxEQAADcAAAWE4eUU6jloEBaACGAECSnBxD4AADcAAAWE4eUU6jloEB"
    "kACGAMCSnBRBQAADcAAAWE4eUU6jloEBuACGAECSnBxDgAADcAAAWE4eUU6jloEB4ACGAECSnBhDQAADcAAAWE4eUU6jloECCACG"
    "AECSnBhDAAADcAAAWE4eUU6jloECMACGAECSnBhCwAADcAAAWE4eUU6jloECWACGAECSnBhCgAADcAAAWE4eUU6jloECgACGAECS"
    "nBhCQAADcAAAWE4eUU6jloECqACGAECSnBhCAAADcAAAWE4eUU6jloEC0ACGAECSnBhB4AADcAAAWE4eUU6jloEC+ACGAECSnBhB"
    "wAADcAAAWE4eUU6jpoEDIACGAMCSnABAAAAJSl07NSLeaAAALdpCNsgxXKvUAG2SMDZ4o5aBA0gAhgBAkpwUQYAAA3AAAFhOHlFO"
    "o5aBA3AAhgBAkpwUQWAAA3AAAFhOHlFOo5aBA5gAhgBAkpwUQSAAA3AAAFhOHlFOo5aBA8AAhgBAkpwUQQAAA3AAAFhOHlFOHFO7"
    "a5G7j7OBALeK94EB8YIBs/CBAw=="
)


def stand_in_recording() -> bytes:
    """A second of plain grey, where there is no browser to record with."""
    return base64.b64decode(GREY_RECORDING)
