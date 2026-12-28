#!/usr/bin/env python3
"""A one-time live test: can the factory create its own GitHub App during setup?

GitHub's documentation does not say whether an App can be created
  (a) with its notifications (webhook) off, with no outside address at all, and
  (b) from a server on a private address, which GitHub's own servers cannot reach.
The answer decides how the Console's "Connect GitHub" step works (the plan, step 5.1).

This script does what the Console would do, with nothing but Python's standard library:
it serves one page, sends you to GitHub with the description of an App, and waits for
GitHub to send your browser back with a code, which it then exchanges for the App.

Run it on the machine that would run the factory, and open the address it prints in a
browser that is signed in to GitHub:

    python3 scripts/github_app_live_test.py --address http://<this machine's address>:8765

Use the machine's address on your own network (not 127.0.0.1) to test (b) properly.

It creates a real, private GitHub App on your account, called factory-live-test-<random>,
installed nowhere. It keeps nothing: the App's key and secrets are thrown away as soon as
they arrive, and are never printed or written to disk. Delete the App afterwards from the
address the script prints.
"""

from __future__ import annotations

import argparse
import html
import json
import secrets
import sys
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlsplit

PERMISSIONS = {
    "contents": "write",
    "pull_requests": "write",
    "issues": "write",
    "checks": "read",
    "actions": "read",
    "metadata": "read",
}


def manifest(name: str, address: str, variant: str) -> dict:
    described = {
        "name": name,
        "url": address,
        "redirect_url": f"{address}/callback",
        "public": False,
        "default_permissions": PERMISSIONS,
        "default_events": [],
    }
    if variant == "inactive":
        # A webhook that is described but switched off. The address is a placeholder that goes nowhere.
        described["hook_attributes"] = {"url": "https://example.invalid/not-used", "active": False}
    return described


def page(title: str, body: str) -> bytes:
    return (
        "<!doctype html><meta charset=utf-8><meta name=viewport content='width=device-width'>"
        f"<title>{html.escape(title)}</title>"
        "<body style='font: 16px system-ui; max-width: 40rem; margin: 2rem auto; padding: 0 1rem'>"
        f"<h1>{html.escape(title)}</h1>{body}"
    ).encode()


class Test:
    def __init__(self, address: str) -> None:
        self.address = address.rstrip("/")
        self.name = f"factory-live-test-{secrets.token_hex(3)}"
        self.state = secrets.token_urlsafe(16)
        self.result: dict | None = None

    def start_page(self) -> bytes:
        def form(variant: str, label: str) -> str:
            described = html.escape(json.dumps(manifest(self.name, self.address, variant)), quote=True)
            return (
                f"<form action='https://github.com/settings/apps/new?state={self.state}:{variant}' method='post'>"
                f"<input type='hidden' name='manifest' value='{described}'>"
                f"<button style='font: inherit; padding: .5rem 1rem'>{html.escape(label)}</button></form>"
            )

        return page(
            "GitHub App live test",
            f"<p>This creates a private GitHub App called <b>{html.escape(self.name)}</b> on your account. "
            "It is installed nowhere and you delete it afterwards.</p>"
            "<p><b>Try 1 first.</b> It describes an App with no webhook at all, which is what the factory wants.</p>"
            + form("none", "1. Create it with no webhook")
            + "<p>If GitHub refuses try 1, come back here and use try 2: a webhook that is described but "
            "switched off.</p>"
            + form("inactive", "2. Create it with a webhook switched off")
            + f"<p>GitHub will send your browser back to <code>{html.escape(self.address)}/callback</code>.</p>",
        )

    def finish(self, query: dict[str, list[str]]) -> tuple[int, bytes]:
        state, _, variant = query.get("state", [""])[0].partition(":")
        code = query.get("code", [""])[0]
        if state != self.state or not code:
            return 400, page("That did not come from this test", "<p>Start again from the first page.</p>")
        request = urllib.request.Request(
            f"https://api.github.com/app-manifests/{code}/conversions",
            method="POST",
            headers={"Accept": "application/vnd.github+json", "User-Agent": "factory-live-test"},
        )
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                made = json.load(response)
        except urllib.error.HTTPError as refused:
            detail = refused.read().decode(errors="replace")[:500]
            self.result = {"variant": variant, "created": False, "error": f"{refused.code}: {detail}"}
            return 502, page("GitHub refused the exchange", f"<pre>{html.escape(detail)}</pre>")
        except urllib.error.URLError as problem:
            self.result = {"variant": variant, "created": False, "error": str(problem.reason)}
            return 502, page("GitHub could not be reached", f"<p>{html.escape(str(problem.reason))}</p>")
        # Keep only what the report needs. The key and the secrets are dropped here, unread.
        self.result = {
            "variant": variant,
            "created": True,
            "id": made.get("id"),
            "slug": made.get("slug"),
            "html_url": made.get("html_url"),
            "got_key": bool(made.get("pem")),
            "got_webhook_secret": made.get("webhook_secret") is not None,
            "events": made.get("events"),
        }
        del made
        return 200, page("Done", "<p>The App was created. Go back to the terminal for the result.</p>")


def report(test: Test) -> None:
    result = test.result
    print("\n" + "=" * 68)
    if not result or not result.get("created"):
        print(" RESULT: the App was NOT created.")
        if result:
            print(f" Try: {result['variant']}.  GitHub said: {result['error']}")
        print(" If GitHub showed an error page before sending you back, note what it said.")
        print("=" * 68)
        return
    private = urlsplit(test.address).hostname not in ("127.0.0.1", "localhost")
    try_used = "no webhook at all" if result["variant"] == "none" else "webhook switched off"
    print(" RESULT: the App WAS created.")
    print(f"   try used:                 {try_used}")
    print(f"   came back to:             {test.address}/callback" + ("" if private else "  (loopback)"))
    print(f"   App id / name:            {result['id']} / {result['slug']}")
    print(f"   a private key arrived:    {'yes' if result['got_key'] else 'NO'}")
    print(f"   a webhook secret arrived: {'yes' if result['got_webhook_secret'] else 'no'}")
    print(f"   events subscribed:        {result['events']}")
    print()
    print(" What this means for the factory:")
    if result["variant"] == "none":
        print("   - An App can be created with no webhook. Setup needs no outside address.")
    else:
        print("   - An App can be created with its webhook switched off, using a placeholder address.")
    if private:
        print("   - GitHub sends the browser back to a private address. Setup works on a private network.")
    else:
        print("   - This run used loopback. Run it again with this machine's own network address")
        print("     to learn whether a private address works too.")
    print()
    print(" Now check one thing by eye, then delete the App:")
    print(f"   1. Open {result['html_url']} -> the App's settings. Under Webhook, is 'Active' unticked?")
    print(f"   2. Delete it: https://github.com/settings/apps/{result['slug']}/advanced -> Delete GitHub App")
    print("=" * 68)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument(
        "--address",
        default="http://127.0.0.1:8765",
        help="the address your browser uses to reach this script (default: %(default)s)",
    )
    args = parser.parse_args()
    address = urlsplit(args.address)
    if address.scheme not in ("http", "https") or not address.hostname:
        sys.exit("--address must look like http://<this machine's address>:8765")
    test = Test(args.address)

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_: object) -> None:
            pass

        def do_GET(self) -> None:  # noqa: N802 - the name http.server calls
            url = urlsplit(self.path)
            if url.path == "/callback":
                status, body = test.finish(parse_qs(url.query))
            elif url.path == "/":
                status, body = 200, test.start_page()
            else:
                status, body = 404, page("Not found", "")
            self.send_response(status)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    server = HTTPServer(("0.0.0.0", address.port or 80), Handler)
    print(f"Open {test.address}/ in a browser that is signed in to GitHub.")
    print("Waiting for GitHub to send your browser back. Press Ctrl-C to give up.")
    try:
        while test.result is None:
            server.handle_request()
    except KeyboardInterrupt:
        print("\nStopped before GitHub sent the browser back.")
    finally:
        server.server_close()
    report(test)


if __name__ == "__main__":
    main()
