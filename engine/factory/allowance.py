"""Short-lived subscription readings. Dispatch and previews only ever read the local cache."""

from __future__ import annotations

import asyncio
import time
from collections import Counter
from contextlib import asynccontextmanager

from factory.agents.allowance import WINDOWS
from factory.store import at, now, seconds

MAX_AGE = 15 * 60
REFRESH = 5 * 60
TIMEOUT = 15
CLEANUP_TIMEOUT = 2
PREEMPT_TIMEOUT = 0.25
PARALLEL = 2


def declared_windows(adapter) -> dict[str, str]:
    return getattr(adapter, "allowance_windows", WINDOWS)


class Allowance:
    def __init__(self, hints):
        self.hints = hints
        self._reports: dict[int, dict[str, tuple[str, dict]]] = {}
        self._next: dict[int, float] = {}
        self._reading: dict[int, asyncio.Task] = {}
        self._cleaning: set[asyncio.Task] = set()
        self._users: Counter[int] = Counter()

    def record(self, account_id, windows, observed_at, *, adapter=None):
        """A turn may describe just one window. Never renew another window's timestamp."""
        if not isinstance(windows, list):
            return
        declared = declared_windows(adapter)
        changes = {}
        for item in windows:
            if not isinstance(item, dict):
                continue
            name, left, reset = item.get("window"), item.get("remaining"), item.get("resets_at")
            if not isinstance(name, str) or name not in declared:
                continue
            if type(left) not in (int, float) or not 0 <= left <= 100:
                continue
            if not isinstance(reset, str) or len(reset) != 20 or reset <= observed_at:
                continue
            try:
                at(reset)
            except ValueError:
                continue
            changes[name] = (observed_at, {"window": name, "remaining": left, "resets_at": reset})
        if changes:
            self._reports.setdefault(account_id, {}).update(changes)
            self.hints.publish({("accounts", None), ("ticket", None)})

    def get(self, account_id, when):
        reports = self._reports.get(account_id, {})
        fresh = []
        for stamp, window in reports.values():
            if stamp <= when < window["resets_at"] and seconds(stamp, when) <= MAX_AGE:
                fresh.append((stamp, window))
        if not fresh:
            return None
        return {"observed_at": min(stamp for stamp, _ in fresh), "windows": [window for _, window in fresh]}

    def view(self, account_id, when, adapter):
        """Only the account view includes labels and placeholders for missing readings."""
        report = self.get(account_id, when)
        if not report:
            return None
        readings = {item["window"]: item for item in report["windows"]}
        windows = []
        for name, label in declared_windows(adapter).items():
            reading = readings.get(name, {"window": name, "remaining": None, "resets_at": None})
            windows.append(reading | {"label": label})
        return {"observed_at": report["observed_at"], "windows": windows}

    def forget(self, account_id):
        self._reports.pop(account_id, None)
        self._next.pop(account_id, None)
        task = self._reading.pop(account_id, None)
        if task and task not in self._cleaning and not task.cancelling():
            task.cancel()

    async def preempt(self, account_id):
        """A real sign-in, classification or turn takes precedence over an idle read."""
        task = self._reading.get(account_id)
        if task and task not in self._cleaning:
            if not task.cancelling():
                task.cancel()
            # Give the client a chance to exit, but never wait on a stuck Docker daemon.
            await asyncio.wait([task], timeout=PREEMPT_TIMEOUT)

    @asynccontextmanager
    async def using(self, account_id):
        # Checks and classifications, unlike active turns, have no working session row.
        self._users[account_id] += 1
        try:
            await self.preempt(account_id)
            yield
        finally:
            self._users[account_id] -= 1
            if not self._users[account_id]:
                del self._users[account_id]

    async def _refresh(self, engine, account_id, read):
        try:
            account = engine.account(account_id)
            place = engine.account_place(account)
            try:
                async with asyncio.timeout(TIMEOUT):
                    await place.ready()
                    # Account checks already seeded the sign-in. Never rewrite it to measure usage.
                    windows = await read(account, place)
                    if self._reading.get(account_id) is asyncio.current_task():
                        self.record(account_id, windows, now(), adapter=engine.adapters[account.agent])
            finally:
                # No sign-in access remains. Let cleanup finish even if work arrives now.
                task = asyncio.current_task()
                self._cleaning.add(task)
                try:
                    async with asyncio.timeout(CLEANUP_TIMEOUT):
                        await place.remove()
                finally:
                    self._cleaning.discard(task)
        except Exception:  # noqa: BLE001 - no provider diagnostics or credentials in the log or health state
            pass

    def _finished(self, account_id, task):
        if self._reading.get(account_id) is task:
            del self._reading[account_id]
            if not task.cancelled():
                self._next[account_id] = time.monotonic() + REFRESH

    async def refresh_due(self, engine):
        with engine.store.read() as conn:
            candidates = conn.execute(
                "SELECT id, agent FROM accounts a WHERE kind = 'subscription' AND last_check_ok = 1 "
                "AND (held_until IS NULL OR held_until <= ?) AND NOT EXISTS "
                "(SELECT 1 FROM sessions s WHERE s.account_id = a.id AND s.state = 'working')",
                (now(),),
            ).fetchall()
        started = []
        for row in sorted(candidates, key=lambda r: self._next.get(r["id"], 0)):
            if len(self._reading) >= PARALLEL:
                break
            aid = row["id"]
            if aid in self._users or aid in self._reading or self._next.get(aid, 0) > time.monotonic():
                continue
            read = getattr(engine.adapters.get(row["agent"]), "read_allowance", None)
            if callable(read):
                task = asyncio.create_task(self._refresh(engine, aid, read))
                self._reading[aid] = task
                task.add_done_callback(lambda done, account_id=aid: self._finished(account_id, done))
                started.append(task)
        await asyncio.gather(*started, return_exceptions=True)


async def due(engine):
    await engine.allowance.refresh_due(engine)
