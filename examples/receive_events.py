"""A loopback receiver for trying Foreman events. Run with python3 examples/receive_events.py."""

import getpass
import hmac
import json
from http.server import BaseHTTPRequestHandler, HTTPServer


def handler(secret, accept):
    """Check the bytes as received, before parsing or acting on anything."""
    if not secret:
        raise ValueError("A signing key is required.")

    class Receiver(BaseHTTPRequestHandler):
        def do_POST(self):
            if self.path != "/events":
                return self.send_error(404)
            try:
                size = int(self.headers.get("Content-Length", ""))
            except ValueError:
                return self.send_error(400)
            if not 0 < size <= 1_048_576:
                return self.send_error(413)
            body = self.rfile.read(size)
            signature = "sha256=" + hmac.digest(secret.encode(), body, "sha256").hex()
            given = self.headers.get("X-Foreman-Signature", "")
            if not given.isascii() or not hmac.compare_digest(signature, given):
                return self.send_error(403)
            accept(json.loads(body))
            self.send_response(204)
            self.end_headers()

    return Receiver


if __name__ == "__main__":
    key = getpass.getpass("Signing key for http://127.0.0.1:8765/events: ")
    with HTTPServer(("127.0.0.1", 8765), handler(key, lambda event: print(json.dumps(event)))) as server:
        server.serve_forever()
