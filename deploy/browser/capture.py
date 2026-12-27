"""The evidence browser's capture script: the one program of the browser image.

The Engine runs it inside a session's browser container, once for each thing it is asked: one
request as a line of JSON on standard input, one answer as a line of JSON on standard output.
It is given nothing else: no working copy, no account, no key. A picture or a recording leaves
as base64 in the answer, and the Engine takes it from there.

What it can be asked (`do`):

- `screenshot`: open one address at one size and answer with a PNG.
- `record`: run a short list of steps and answer with a WebM recording of them. When a step
  fails, the answer says which, and still carries what was recorded up to there.
- `serve`: start a browser that a session's own test script can connect to, on the session's own
  `127.0.0.1`, and stay until that browser is gone. The Engine starts this one detached.
- `served`: whether that browser answers yet.

Chromium's own sandbox is off here. It needs to make user namespaces, which a container with every
capability dropped, no new privileges and Docker's default system-call filter may not do. What
holds a page in is the container: no folder of the factory's, an ordinary user, no capabilities,
and its limits on memory and processes.
"""

from __future__ import annotations

import base64
import json
import shutil
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

from playwright.sync_api import Error, Page, sync_playwright
from playwright.sync_api import TimeoutError as TimedOut

PORT = 9222  # where a session's own script finds the served browser, on 127.0.0.1
ARGS = ["--disable-dev-shm-usage"]  # a container's /dev/shm is small; pages are kept in /tmp instead
OPEN_WITHIN = 30_000  # milliseconds an address may take to open
STEP_WITHIN = 10_000  # milliseconds any other step may take
LONGEST = 80.0  # seconds a whole recording may take
LARGEST = 25 * 1024 * 1024  # bytes: what the factory takes as one piece of evidence


class Failed(Exception):
    """What was asked could not be done. The message is for the agent: what went wrong, and what would pass."""


def _first(problem: Exception) -> str:
    """A browser's error in one line, without its call log."""
    lines = [line.strip() for line in str(problem).splitlines() if line.strip()]
    return lines[0] if lines else type(problem).__name__


def _open(page: Page, address: str, wait_until: str = "load", within: float = OPEN_WITHIN) -> str:
    """Go to an address. Answers with a note when the page said it failed, and raises when nothing opened."""
    try:
        response = page.goto(address, wait_until=wait_until, timeout=within)
    except TimedOut:
        raise Failed(
            f"{address} had not finished loading after {within / 1000:.0f} seconds (waiting for "
            f"`{wait_until}`). A page that keeps a connection open never reaches `networkidle`: wait for `load`, "
            "and for an element of the page instead."
        ) from None
    except Error as problem:
        said = _first(problem)
        if "ERR_CONNECTION_REFUSED" in said:
            raise Failed(
                f"Nothing answered at {address}. Start your server first, in the background, and have it listen on "
                "localhost: the browser shares your session's network, so `localhost` there is your own."
            ) from None
        raise Failed(f"The browser could not open {address}: {said}") from None
    if response is not None and response.status >= 400:
        return f"The page answered {response.status}."
    return ""


def _context(browser, asked: dict, **more):
    size = {"width": int(asked["width"]), "height": int(asked["height"])}
    mobile = bool(asked.get("mobile"))
    scale = float(asked.get("scale") or 1)
    return browser.new_context(viewport=size, device_scale_factor=scale, is_mobile=mobile, has_touch=mobile, **more)


def screenshot(asked: dict) -> dict:
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(args=ARGS)
        try:
            page = _context(browser, asked).new_page()
            page.set_default_timeout(STEP_WITHIN)
            note = _open(page, asked["address"], asked.get("wait_until") or "load")
            if asked.get("wait_for"):
                try:
                    page.wait_for_selector(asked["wait_for"])
                except Error as problem:
                    said = f"Nothing matching `{asked['wait_for']}` showed on the page"
                    raise Failed(f"{said}: {_first(problem)}") from None
            try:
                picture = page.screenshot(full_page=bool(asked.get("full_page")), type="png")
            except Error as problem:
                raise Failed(f"The picture could not be taken: {_first(problem)}") from None
        finally:
            browser.close()
    if len(picture) > LARGEST:
        raise Failed("The picture is over 25 MB. Take it at a smaller size, or without the whole page.")
    return {"ok": True, "data": base64.b64encode(picture).decode(), "note": note}


def _step(page: Page, step: list[str], left: float) -> None:
    """Run one step. `left` is the milliseconds the whole recording still has: no step gets more."""
    verb, words = step[0], step[1:]
    page.set_default_timeout(min(STEP_WITHIN, left))
    if verb == "open":
        _open(page, words[0], within=min(OPEN_WITHIN, left))
    elif verb == "click":
        page.click(words[0])
    elif verb == "type":
        page.fill(words[0], words[1])
    elif verb == "press":
        page.keyboard.press(words[0])
    elif verb == "hover":
        page.hover(words[0])
    elif verb == "wait":
        page.wait_for_timeout(min(float(words[0]) * 1000, left))
    elif verb == "wait-for":
        page.wait_for_selector(words[0])
    else:
        raise Failed(f"`{verb}` is not a step.")


def record(asked: dict) -> dict:
    folder = Path(tempfile.mkdtemp(prefix="recording-"))
    size = {"width": int(asked["width"]), "height": int(asked["height"])}
    failed, started = "", time.monotonic()
    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(args=ARGS)
            try:
                # A recording is as large as the page: one dot for each dot, whatever the size's own scale.
                context = _context(browser, asked | {"scale": 1}, record_video_dir=str(folder), record_video_size=size)
                page = context.new_page()
                for number, step in enumerate(asked["steps"], 1):
                    said = " ".join(step)
                    left = (LONGEST - (time.monotonic() - started)) * 1000
                    if left < 500:
                        failed = (
                            f"The flow ran for {LONGEST:.0f} seconds and was stopped before step {number} "
                            f"(`{said}`). Record less in one go."
                        )
                        break
                    try:
                        _step(page, step, left)
                    except Failed as problem:
                        failed = f"Step {number} (`{said}`) failed. {problem}"
                        break
                    except Error as problem:
                        failed = f"Step {number} (`{said}`) failed: {_first(problem)}"
                        break
                try:
                    page.wait_for_timeout(700)  # so that what the last step left is seen
                except Error:
                    pass
                video = page.video
                context.close()  # the recording is written when its page closes
                data = Path(video.path()).read_bytes() if video else b""
            finally:
                browser.close()
    finally:
        shutil.rmtree(folder, ignore_errors=True)
    if not data:
        raise Failed(failed or "The browser made no recording.")
    if len(data) > LARGEST:
        raise Failed("The recording is over 25 MB. Record fewer steps, or at a smaller size.")
    return {"ok": not failed, "error": failed, "data": base64.b64encode(data).decode()}


def _answers() -> str:
    """The served browser's own name for itself, or nothing when none answers."""
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{PORT}/json/version", timeout=2) as answer:
            return str(json.load(answer).get("Browser", "a browser"))
    except (urllib.error.URLError, OSError, ValueError):
        return ""


def serve(asked: dict) -> dict:
    """Start a browser that takes connections on 127.0.0.1, and stay for as long as it does."""
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(args=[*ARGS, f"--remote-debugging-port={PORT}"])
        try:
            missed = 0
            while missed < 3:  # gone, or never there: this ends, and the next ask starts a fresh one
                time.sleep(5)
                missed = 0 if _answers() else missed + 1
        finally:
            browser.close()
    return {"ok": False, "error": "The served browser is gone."}


def served(asked: dict) -> dict:
    until = time.monotonic() + float(asked.get("wait") or 0)
    while True:
        name = _answers()
        if name:
            return {"ok": True, "browser": name, "port": PORT}
        if time.monotonic() >= until:
            return {"ok": False, "error": "No browser answers on 127.0.0.1 yet."}
        time.sleep(0.3)


DO = {"screenshot": screenshot, "record": record, "serve": serve, "served": served}


def main() -> None:
    try:
        asked = json.loads(sys.stdin.readline() or "{}")
        answer = DO[asked["do"]](asked)
    except Failed as failed:
        answer = {"ok": False, "error": str(failed)}
    except Exception as problem:  # noqa: BLE001 - whatever went wrong is the answer
        answer = {"ok": False, "error": f"The browser failed: {_first(problem)}"}
    sys.stdout.write(json.dumps(answer) + "\n")
    sys.stdout.flush()


if __name__ == "__main__":
    main()
