"""Hints: the Engine telling the open pages of the Console that something changed.

A hint names what changed, never the data: `tickets`, or `ticket` with an id. The page then loads
what the hint names through the routes it already uses, so there stays one way of loading data.

Hints come from one place, the store's write path. After a transaction is saved, the store says
which tables it wrote, and `TOPICS` turns each table into the topics that are shown from it. No
writer publishes anything, so none can forget to. Two topics may carry an id, `ticket` and
`session`: a writer that knows which one it wrote says so with `store.hint`, and a write that says
nothing sends the topic with no id, which means "whichever one you show".

Every hint has a number that only grows, across restarts too: it starts at the clock's
milliseconds when the Engine starts. A page that reconnects says the last number it saw and gets
what it missed; when that is too far back to know, or from before a restart, it gets one hint
that means "load everything again". Hints are kept in memory only.

A busy session writes many times a second, so a hint for the same thing is sent at most once a
second: the first at once, and one more when the second is up if anything came in between.

They travel as server-sent events: one direction, plain HTTP, the Console's own sign-in cookie,
and a browser that reconnects by itself.
"""

from __future__ import annotations

import asyncio
import json
import threading
import time
from collections import deque
from dataclasses import dataclass, field

from starlette.responses import Response
from starlette.types import Receive, Scope, Send

# What each topic means, which is which routes a page showing them loads again.
MEANING = {
    "modules": "GET /api/modules and GET /api/meta.",
    "tickets": "The list of tickets changed: GET /api/tickets, with any `kind`, and GET /api/reviews.",
    "ticket": "One ticket's page changed: GET /api/tickets/{id}. With no id: whichever ticket is shown.",
    "session": "A session did something: GET /api/sessions/{id}/events?after=. With no id: whichever is shown.",
    "sessions": "A session started, ended or changed state: GET /api/sessions.",
    "overview": "GET /api/overview. Also GET /api/activity and GET /api/cost, which have no topic of their own.",
    "notifications": "GET /api/notifications.",
    "builds": "GET /api/builds and GET /api/builds/{id}.",
    "after_merge": "GET /api/after-merge. A ticket's own line comes with `ticket`.",
    "projects": "GET /api/projects, GET /api/build-targets and GET /api/ideas-repository.",
    "cleanup": "GET /api/cleanup: a cleanup started or ended, or a setting changed.",
    "connections": "GET /api/connections, GET /api/public-address and GET /api/status.",
    "accounts": "GET /api/accounts and GET /api/status.",
    "machines": "GET /api/machines, GET /api/machines/key and GET /api/status.",
    "settings": "Settings, push devices, the public address, API tokens and event addresses.",
    "readiness": "GET /api/readiness.",
}
ALL = "all"  # load everything again: what was missed is not known
HELLO = "hello"  # the stream is open and nothing was missed: nothing to load
BY_ID = ("ticket", "session")  # topics that say which one, when the writer said

# Every table of the store, and the topics shown from it. A table that is in the store and not
# here fails a test, so the next table added cannot be forgotten.
TOPICS: dict[str, tuple[str, ...]] = {
    "module_switches": ("modules", "settings", "readiness", "tickets", "ticket", "overview", "sessions"),
    "meta": ("settings", "readiness", "cleanup"),  # the settings, the public address and its checks, the cleanup
    "events": ("settings",),  # the history of every setting
    "secrets": (),
    "setup_code": (),
    "sign_ins": (),
    "outbox": (),
    "api_tokens": ("settings",),
    "event_addresses": ("settings",),
    "owners": ("readiness",),
    "accounts": ("accounts", "readiness"),
    "connections": ("connections", "readiness"),
    "projects": ("projects", "readiness"),
    "repos": ("projects", "after_merge", "readiness"),  # a project's repositories; why one could not be read
    "machines": ("machines",),
    "machine_projects": ("machines",),  # which projects may use a machine
    "tickets": ("tickets", "ticket", "overview"),
    "ticket_phases": ("tickets", "ticket", "overview"),
    "review_measures": (),  # private input to later run reports
    "ticket_deps": ("tickets", "ticket"),
    "queue_waits": ("tickets", "ticket"),  # why each ticket in Up next waits
    "ticket_comments": ("ticket",),
    "choices": ("ticket", "overview"),
    "evidence": ("ticket",),
    "evidence_work": ("ticket",),
    "evidence_scopes": ("ticket",),
    "evidence_details": ("ticket",),
    "evidence_reuse": ("ticket",),
    "design_decisions": ("ticket",),
    "evidence_designs": ("ticket",),
    "criteria": ("ticket",),
    "criterion_versions": ("ticket",),
    "criterion_reports": ("ticket",),
    "criterion_files": ("ticket",),
    "owner_pictures": ("ticket",),
    "rounds": ("ticket",),
    "previews": ("ticket",),
    "changes": ("ticket", "tickets"),
    "verifications": ("ticket",),
    "sessions": ("sessions", "ticket", "overview"),
    "turns": ("ticket", "overview"),  # what a ticket cost
    "session_events": ("session",),
    "notifications": ("notifications",),
    "push_devices": ("settings",),
    "builds": ("builds", "ticket", "tickets"),
    "after_merges": ("after_merge", "ticket", "tickets", "overview"),
    # Builds of a repository's image, shown with the repository; a trial build, shown on its ticket.
    "image_builds": ("projects", "ticket", "tickets"),
}

GAP = 1.0  # seconds between two hints for the same thing
KEPT = 1000  # hints remembered for a page that reconnects
HEARTBEAT = 15.0  # seconds between two comments that keep a quiet stream open
RETRY = 3000  # milliseconds a browser waits before it reconnects
MOST_PER_OWNER = 16  # open streams one owner may have: a phone, a desktop, a good many tabs


def hints_of(tables: frozenset[str], named: frozenset[tuple[str, int]]) -> set[tuple[str, int | None]]:
    """What a saved transaction hints at: each topic its tables are shown from, with the ids its
    writers named for the topics that take one."""
    topics = {topic for table in tables for topic in TOPICS.get(table, ())}
    hints: set[tuple[str, int | None]] = set()
    for topic in topics:
        ids = {thing for name, thing in named if name == topic} if topic in BY_ID else set()
        hints |= {(topic, thing) for thing in ids} or {(topic, None)}
    return hints


@dataclass
class Listener:
    """One open stream. It holds no hints of its own, only how far it has read."""

    owner_id: int
    after: int
    wake: asyncio.Event = field(default_factory=asyncio.Event)
    closed: bool = False

    def close(self) -> None:
        self.closed = True
        self.wake.set()


class Hub:
    """The hints of one Engine: numbered, kept for a while, and handed to every open stream."""

    def __init__(self) -> None:
        self.start = int(time.time() * 1000)  # no hint of an earlier run has a number this high
        self.number = self.start  # the newest hint's number
        self.kept: deque[tuple[int, str, int | None]] = deque(maxlen=KEPT)
        self.listeners: list[Listener] = []
        self.loop: asyncio.AbstractEventLoop | None = None  # the loop the streams run on, once there is one
        self.closed = False
        self._sent: dict[tuple[str, int | None], float] = {}  # when each thing was last hinted at
        self._late: set[tuple[str, int | None]] = set()  # things with one more hint on its way
        self._lock = threading.Lock()

    # --- publishing -----------------------------------------------------------------------------

    def wrote(self, tables: frozenset[str], named: frozenset[tuple[str, int]]) -> None:
        """The store saved a transaction. Called on whichever thread saved it."""
        self.publish(hints_of(tables, named))

    def publish(self, hints: set[tuple[str, int | None]]) -> None:
        loop = self.loop
        if not hints or loop is None or loop.is_closed():
            return  # no page has ever listened: there is nobody to have missed anything
        try:
            loop.call_soon_threadsafe(self._publish, hints)
        except RuntimeError:  # the loop closed meanwhile
            pass

    def _publish(self, hints: set[tuple[str, int | None]]) -> None:
        at = time.monotonic()
        for key in hints:
            if key in self._late:
                continue
            since = at - self._sent.get(key, float("-inf"))
            if since >= GAP:
                self._send(key)
            else:  # one was just sent: one more when the second is up, however many come in
                self._late.add(key)
                self.loop.call_later(GAP - since, self._send, key)

    def _send(self, key: tuple[str, int | None]) -> None:
        self._late.discard(key)
        self._sent[key] = time.monotonic()
        if len(self._sent) > 4 * KEPT:  # ids come and go: forget the ones that are free to send again
            cutoff = time.monotonic() - GAP
            self._sent = {k: at for k, at in self._sent.items() if at >= cutoff}
        with self._lock:
            self.number += 1
            self.kept.append((self.number, key[0], key[1]))
        for listener in self.listeners:
            listener.wake.set()

    def since(self, after: int) -> list[tuple[int, str, int | None]] | None:
        """The hints after number `after`, oldest first. None when they are not all known any more."""
        with self._lock:
            if after == self.number:
                return []
            if after > self.number or after < self.start:
                return None  # a number this run never gave, or one from before it started
            if not self.kept or self.kept[0][0] > after + 1:
                return None  # too far back
            return [kept for kept in self.kept if kept[0] > after]

    # --- listening ------------------------------------------------------------------------------

    def join(self, owner_id: int) -> Listener:
        """A stream opened. One owner's oldest stream is closed when they have too many: a phone
        that fell asleep is not noticed for minutes, and must not keep a new tab out."""
        self.loop = asyncio.get_running_loop()
        listener = Listener(owner_id, self.number, closed=self.closed)
        theirs = [known for known in self.listeners if known.owner_id == owner_id]
        for oldest in theirs[: max(0, len(theirs) + 1 - MOST_PER_OWNER)]:
            oldest.close()
            self.listeners.remove(oldest)
        self.listeners.append(listener)
        return listener

    def leave(self, listener: Listener) -> None:
        if listener in self.listeners:
            self.listeners.remove(listener)

    def open(self) -> None:
        self.closed = False

    def close(self) -> None:
        """The Engine is shutting down: end every open stream, so that nothing waits on them.
        Safe to call from a signal handler or another thread."""
        self.closed = True
        loop = self.loop
        try:
            if loop is not None and not loop.is_closed():
                loop.call_soon_threadsafe(self._close_all)
        except RuntimeError:
            pass

    def _close_all(self) -> None:
        for listener in self.listeners:
            listener.close()


def _event(number: int, topic: str, thing: int | None = None) -> bytes:
    data = json.dumps({"topic": topic, "id": thing, "n": number}, separators=(",", ":"))
    return f"id: {number}\ndata: {data}\n\n".encode()


class HintStream(Response):
    """One page's stream of hints, as server-sent events.

    It watches for the browser going away itself, on the connection's own `receive`, and frees
    its place in the hub at once. `request.is_disconnected()` is not used."""

    media_type = "text/event-stream"

    def __init__(self, hub: Hub, owner_id: int, last: int | None) -> None:
        # `Response.__init__` is left out on purpose: it would give the stream a body and a length.
        self.hub, self.owner_id, self.last = hub, owner_id, last
        self.status_code = 200
        self.background = None
        self.body = b""
        self.raw_headers = [
            (b"content-type", b"text/event-stream; charset=utf-8"),
            (b"cache-control", b"no-cache"),  # nothing between here and the browser may keep it
            (b"x-accel-buffering", b"no"),  # ...or hold it back to send it in one piece
            (b"connection", b"keep-alive"),
        ]

    def first(self, listener: Listener) -> bytes:
        """What a stream starts with: what was missed, or everything, or just a hello."""
        hub = self.hub
        missed = hub.since(self.last) if self.last is not None else []
        listener.after = hub.number
        if missed is None:
            return _event(hub.number, ALL)
        if not missed:
            return _event(hub.number, HELLO)
        return b"".join(_event(*hint) for hint in missed)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        hub = self.hub
        listener = hub.join(self.owner_id)

        async def write() -> None:
            await send({"type": "http.response.start", "status": 200, "headers": self.raw_headers})
            start = f"retry: {RETRY}\n\n".encode() + self.first(listener)
            await send({"type": "http.response.body", "body": start, "more_body": True})
            while not listener.closed:
                try:
                    async with asyncio.timeout(HEARTBEAT):
                        await listener.wake.wait()
                except TimeoutError:
                    await send({"type": "http.response.body", "body": b": still here\n\n", "more_body": True})
                    continue
                listener.wake.clear()
                if listener.closed:
                    break
                missed = hub.since(listener.after)
                listener.after = hub.number
                body = _event(hub.number, ALL) if missed is None else b"".join(_event(*hint) for hint in missed)
                if body:
                    await send({"type": "http.response.body", "body": body, "more_body": True})
            await send({"type": "http.response.body", "body": b"", "more_body": False})

        async def gone() -> None:
            while (await receive())["type"] != "http.disconnect":
                pass

        tasks = [asyncio.create_task(write()), asyncio.create_task(gone())]
        try:
            await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        finally:
            hub.leave(listener)
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
