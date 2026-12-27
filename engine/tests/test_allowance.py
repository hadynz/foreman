"""Only recent, validated provider reports affect account views and routing."""

import asyncio
from datetime import UTC, datetime, timedelta

import pytest

from factory import accounts, allowance
from factory.store import now


def later(seconds):
    return (datetime.now(UTC) + timedelta(seconds=seconds)).strftime("%Y-%m-%dT%H:%M:%SZ")


def window(name="five_hour", remaining=55, reset=None):
    return {"window": name, "remaining": remaining, "resets_at": reset or later(3600)}


def subscription(desk, agent="claude"):
    aid = accounts.add(desk.engine, agent, None, "subscription", "not-a-real-sign-in")
    with desk.store.write() as conn:
        conn.execute("UPDATE accounts SET last_check_ok = 1 WHERE id = ?", (aid,))
    return aid


def displayed(window):
    label = {"five_hour": "Current session", "seven_day": "Weekly limits"}[window["window"]]
    return window | {"label": label}


def test_declared_windows_drive_account_display_without_provider_specific_ui(desk, monkeypatch):
    from types import SimpleNamespace

    engine = desk.engine
    adapter = SimpleNamespace(
        name="example", label="Example", kinds=[{"kind": "subscription", "name": "Example plan"}],
        allowance_windows={"day": "Daily requests", "month": "Monthly credits"},
    )
    daily = window("day", 15)

    async def read(account, place):
        # Labels and accepted identifiers come from the adapter declaration, never from a raw reply.
        return [daily | {"label": "secret"}, window("five_hour"), window("other")]

    adapter.read_allowance = read
    monkeypatch.setitem(engine.adapters, adapter.name, adapter)
    aid = subscription(desk, adapter.name)
    asyncio.run(allowance.due(engine))
    report = accounts.one(engine, aid)["allowance"]
    assert report["windows"] == [
        daily | {"label": "Daily requests"},
        {"window": "month", "label": "Monthly credits", "remaining": None, "resets_at": None},
    ]
    assert engine.allowance.get(aid, now())["windows"] == [daily]


def test_freshness_per_window_and_safe_account_view(desk):
    aid = subscription(desk)
    cache = desk.engine.allowance
    earlier, current = later(-800), now()
    short, week = window(remaining=0), window("seven_day", 87.5)
    cache.record(aid, [short | {"raw": "secret"}], earlier)
    cache.record(aid, [week], current)
    view = desk.http.get("/api/accounts").json()["accounts"]
    data = next(row for row in view if row["id"] == aid)
    assert data["allowance"] == {"observed_at": earlier, "windows": [displayed(short), displayed(week)]}
    assert data["held_until"] is None and data["ok"]
    assert cache.get(aid, later(102)) == {"observed_at": current, "windows": [week]}
    assert cache.get(aid, later(901)) is None
    cache.record(aid, [window(reset=later(10))], current)
    assert cache.get(aid, later(12))["windows"] == [week]
    accounts.remove(desk.engine, aid)
    assert cache.get(aid, now()) is None


@pytest.mark.parametrize("bad", [
    window(remaining=False), window(remaining=float("nan")), window(remaining=-1), window(remaining=101),
    window(remaining="0"), window(reset="invalid"), window(reset=later(-10)), window("extra"), {}, None,
])
def test_invalid_report_is_unknown(desk, bad):
    desk.engine.allowance.record(1, [bad], now())
    assert desk.engine.allowance.get(1, now()) is None


def test_refresh_reads_only_idle_checked_subscriptions_and_deduplicates(desk, monkeypatch):
    engine = desk.engine
    good, held, unchecked = (subscription(desk) for _ in range(3))
    api = accounts.add(engine, "claude", None, "api_key", "test")
    with desk.store.write() as conn:
        conn.execute("UPDATE accounts SET last_check_ok = 0 WHERE id = ?", (unchecked,))
        conn.execute("UPDATE accounts SET last_check_ok = 1 WHERE id = ?", (api,))
        conn.execute("UPDATE accounts SET held_until = ? WHERE id = ?", (later(60), held))
    calls = []
    ready = asyncio.Event()
    finish = asyncio.Event()

    async def read(account, place):
        calls.append((account.id, place.env()["HOME"]))
        ready.set()
        await finish.wait()
        return [window(), window("seven_day")]

    monkeypatch.setattr(engine.adapters["claude"], "read_allowance", read, raising=False)

    async def run():
        async with engine.allowance.using(good):
            await allowance.due(engine)
            assert not calls
        first = asyncio.create_task(allowance.due(engine))
        await asyncio.wait_for(ready.wait(), 2)
        await allowance.due(engine)
        finish.set()
        await first
        await allowance.due(engine)

    asyncio.run(run())
    assert calls == [(good, str(engine.agent_home))]
    assert len(accounts.one(engine, good)["allowance"]["windows"]) == 2


def test_timeout_and_preemption_leave_account_usable_and_remove_place(desk, monkeypatch):
    engine = desk.engine
    aid = subscription(desk)
    ready = asyncio.Event()
    removed = []
    place = engine.account_place(engine.account(aid))

    async def remove():
        removed.append(True)

    async def read(account, place):
        ready.set()
        await asyncio.Event().wait()

    monkeypatch.setattr(engine, "account_place", lambda _: place)
    monkeypatch.setattr(place, "remove", remove)
    monkeypatch.setattr(engine.adapters["claude"], "read_allowance", read, raising=False)

    async def run():
        refresh = asyncio.create_task(allowance.due(engine))
        await asyncio.wait_for(ready.wait(), 2)
        async with engine.allowance.using(aid):
            assert removed == [True]
        await refresh
        monkeypatch.setattr(allowance, "TIMEOUT", 0.03)
        await asyncio.wait_for(allowance.due(engine), 2)

    asyncio.run(run())
    assert removed == [True, True]
    row = accounts.one(engine, aid)
    assert row["ok"] and row["allowance"] is None and row["held_until"] is None


def test_removed_account_cannot_publish_a_late_result(desk, monkeypatch):
    engine = desk.engine
    aid = subscription(desk)

    async def read(account, place):
        accounts.remove(engine, aid)
        return [window()]

    monkeypatch.setattr(engine.adapters["claude"], "read_allowance", read, raising=False)
    asyncio.run(allowance.due(engine))
    assert engine.allowance.get(aid, now()) is None


def test_working_session_keeps_readers_out_and_reports_to_its_own_account(live, monkeypatch):
    from factory.agents.base import AllowanceRead
    from factory.agents.fake import demo

    engine = live.engine
    with live.store.write() as conn:
        aid = conn.execute("SELECT id FROM accounts WHERE agent='fake'").fetchone()[0]
        conn.execute("UPDATE accounts SET kind = 'subscription' WHERE id = ?", (aid,))
    attempts = []
    windows = [window(), window("seven_day")]

    async def read(account, place):
        attempts.append(account.id)

    async def script(turn, shell):
        monkeypatch.setattr(live.fake, "read_allowance", read, raising=False)
        try:
            await allowance.due(engine)
        finally:
            monkeypatch.delattr(live.fake, "read_allowance")
        yield AllowanceRead(windows)
        async for event in demo(turn, shell, pause=0):
            yield event

    live.fake.script = script
    ticket = live.ticket(live.project()["id"], wanted="Ask a question.")
    session = live.wait(ticket["id"], "needs_owner")["sessions"][0]
    assert not attempts
    assert accounts.one(engine, aid)["allowance"]["windows"] == [displayed(w) for w in windows]
    assert all(event["type"] != "allowance" for event in live.events(session["id"]))


def test_check_supplies_a_reading_and_a_removed_account_cannot_regain_it(desk, monkeypatch):
    from factory.agents.base import AccountCheck

    engine = desk.engine
    aid = subscription(desk)
    windows = [window(), window("seven_day")]

    async def check(*args):
        return AccountCheck(True, allowance=windows)

    monkeypatch.setattr(engine.adapters["claude"], "check", check)
    asyncio.run(accounts.check(engine, aid))
    assert accounts.one(engine, aid)["allowance"]["windows"] == [displayed(w) for w in windows]

    async def removed(*args):
        accounts.remove(engine, aid)
        return AccountCheck(True, allowance=windows)

    monkeypatch.setattr(engine.adapters["claude"], "check", removed)
    asyncio.run(accounts.check(engine, aid))
    assert engine.allowance.get(aid, now()) is None


def test_real_work_does_not_cancel_or_wait_for_stuck_container_removal(desk, monkeypatch):
    engine = desk.engine
    aid = subscription(desk)
    place = engine.account_place(engine.account(aid))
    removing, finished = asyncio.Event(), asyncio.Event()

    async def remove():
        removing.set()
        try:
            await asyncio.Event().wait()
        finally:
            finished.set()

    async def read(account, place):
        return [window()]

    monkeypatch.setattr(allowance, "CLEANUP_TIMEOUT", 0.1, raising=False)
    monkeypatch.setattr(engine, "account_place", lambda _: place)
    monkeypatch.setattr(place, "remove", remove)
    monkeypatch.setattr(engine.adapters["claude"], "read_allowance", read)

    async def run():
        async with asyncio.timeout(2):
            refresh = asyncio.create_task(allowance.due(engine))
            await removing.wait()
            async with engine.allowance.using(aid):
                assert not finished.is_set()
            await refresh
            assert finished.is_set()
            assert not engine.allowance._reading

    asyncio.run(run())


def test_preemption_does_not_wait_for_a_slow_client_to_finish_stopping(desk, monkeypatch):
    engine = desk.engine
    aid = subscription(desk)
    reading, stopping, release = asyncio.Event(), asyncio.Event(), asyncio.Event()

    async def read(account, place):
        reading.set()
        try:
            await asyncio.Event().wait()
        finally:
            stopping.set()
            await release.wait()

    monkeypatch.setattr(engine.adapters["claude"], "read_allowance", read)
    monkeypatch.setattr(allowance, "PREEMPT_TIMEOUT", 0.02)

    async def run():
        async with asyncio.timeout(2):
            refresh = asyncio.create_task(allowance.due(engine))
            await reading.wait()
            try:
                async with engine.allowance.using(aid):
                    assert stopping.is_set() and not refresh.done()
            finally:
                release.set()
                await refresh

    asyncio.run(run())
