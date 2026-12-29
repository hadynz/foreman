"""The factory's clock: the time zone the owner sets, which the hours of the daily work and the
factory's days are counted in (factory.clock)."""

import asyncio
import time
from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo

from factory import cleanup, clock, record, settings
from factory.engine import Engine

TOKYO = ZoneInfo("Asia/Tokyo")  # nine hours ahead of UTC all year: no change of clocks to allow for


def test_an_hour_is_said_again_on_another_clock_at_the_same_moment():
    assert clock.moved(6, ZoneInfo("UTC"), TOKYO) == 15
    assert clock.moved(15, TOKYO, ZoneInfo("UTC")) == 6
    assert clock.moved(20, ZoneInfo("UTC"), TOKYO) == 5  # the next day there
    assert clock.moved(6, ZoneInfo("UTC"), ZoneInfo("Asia/Kolkata")) == 11  # 11:30: the hour it falls in


def test_a_day_starts_and_ends_at_midnight_on_the_factorys_clock():
    assert record.bounds(date(2026, 12, 26), where=TOKYO) == ("2026-12-25T15:00:00Z", "2026-12-26T15:00:00Z")
    assert record.local_day("2026-12-25T16:00:00Z", TOKYO) == "2026-12-26"
    assert record.timezone(TOKYO) == "JST (+09:00)"


def test_setting_a_time_zone_keeps_the_daily_work_at_the_same_moment(owner_client):
    r = owner_client.post("/api/settings", json={"time_zone": "UTC", "cleanup_hour": 4, "review_hour": 6})
    assert r.status_code == 200, r.text

    r = owner_client.post("/api/settings", json={"time_zone": "Asia/Tokyo"})
    assert r.status_code == 200, r.text
    shown = r.json()["settings"]
    assert (shown["time_zone"], shown["cleanup_hour"], shown["review_hour"]) == ("Asia/Tokyo", 13, 15)
    # Each hour that was said again is in the history, beside the zone.
    changed = {(row["name"], row["from"], row["to"]) for row in r.json()["history"][:3]}
    assert changed == {("time_zone", "UTC", "Asia/Tokyo"), ("cleanup_hour", 4, 13), ("review_hour", 6, 15)}

    # An hour set in the same change is taken as it is, on the new clock.
    r = owner_client.post("/api/settings", json={"time_zone": "UTC", "cleanup_hour": 2})
    shown = r.json()["settings"]
    assert (shown["time_zone"], shown["cleanup_hour"], shown["review_hour"]) == ("UTC", 2, 6)

    # Empty goes back to the server's own clock.
    r = owner_client.post("/api/settings", json={"time_zone": ""})
    assert r.json()["settings"]["time_zone"] is None


def test_a_time_zone_the_server_does_not_know_is_refused_in_words(owner_client):
    for wrong in ("Mars/Olympus", "../etc/passwd", 13):
        r = owner_client.post("/api/settings", json={"time_zone": wrong})
        assert r.status_code == 400, r.text
        assert "time_zone must be the name of a time zone" in r.json()["error"]["message"]
    assert owner_client.get("/api/settings").json()["settings"]["time_zone"] is None


def test_the_meta_names_the_zone_the_owner_chose(owner_client):
    owner_client.post("/api/settings", json={"time_zone": "Asia/Tokyo"})
    assert owner_client.get("/api/meta").json()["timezone"] == "JST (+09:00)"


def test_the_daily_cleanup_starts_at_its_hour_on_the_factorys_clock(store, tmp_path, monkeypatch):
    engine = Engine(store, tmp_path)
    swept: list[str] = []

    async def sweep(engine, by="Factory"):
        swept.append(by)

    monkeypatch.setattr(cleanup, "sweep", sweep)
    monkeypatch.setattr(cleanup, "SETTLE", -1)  # no wait after the Engine starts
    # It is 01:00 in UTC, which is 10:00 in Tokyo.
    monkeypatch.setattr(clock, "now", lambda where: datetime(2026, 12, 26, 1, tzinfo=UTC).astimezone(where))

    with store.write() as conn:
        settings.change(conn, {"time_zone": "UTC", "cleanup_hour": 9}, "Sam", {}, set())
    asyncio.run(cleanup.due(engine))
    assert swept == []  # 09:00 has not come in UTC

    with store.write() as conn:
        settings.change(conn, {"time_zone": "Asia/Tokyo", "cleanup_hour": 9}, "Sam", {}, set())
    asyncio.run(cleanup.due(engine))
    assert swept == ["Factory"]  # it has in Tokyo


def _times_on(store, day: str, *moments: str) -> list[tuple[str, str]]:
    """The times Activity says for things that happened at these moments, newest first, on a day."""
    with store.write() as conn:
        for at in moments:
            conn.execute(
                "INSERT INTO events (at, kind, subject, details) VALUES (?, 'setting_changed', 'slots', ?)",
                (at, '{"by": "Sam", "from": 1, "to": 2}'),
            )
    with store.read() as conn:
        return [(item["time"], item["zone"]) for item in record.activity(conn, day, None, {})["items"]]


def test_activity_says_each_time_with_the_clock_that_held_then(store, monkeypatch):
    # It is summer in Auckland (NZDT, +13:00), and the day asked about is in winter (NZST, +12:00).
    monkeypatch.setattr(clock, "now", lambda where: datetime(2026, 12, 29, 1, tzinfo=UTC).astimezone(where))
    with store.write() as conn:
        settings.change(conn, {"time_zone": "Pacific/Auckland"}, "Sam", {}, set())

    winter = _times_on(store, "2026-06-19", "2026-06-19T04:19:00Z", "2026-06-19T11:30:00Z")
    assert winter == [("23:30", "NZST (+12:00)"), ("16:19", "NZST (+12:00)")]  # not 00:30 and 17:19

    # 5 April 2026: at 03:00 NZDT the clocks went back to 02:00 NZST, so 02:30 came twice.
    back = _times_on(store, "2026-04-05", "2026-04-04T13:30:00Z", "2026-04-04T14:30:00Z", "2026-04-04T15:30:00Z")
    assert back == [("03:30", "NZST (+12:00)"), ("02:30", "NZST (+12:00)"), ("02:30", "NZDT (+13:00)")]

    # 27 September 2026: at 02:00 NZST the clocks went forward to 03:00 NZDT, so no time is said in that hour.
    forward = _times_on(store, "2026-09-27", "2026-09-26T13:30:00Z", "2026-09-26T14:30:00Z")
    assert forward == [("03:30", "NZDT (+13:00)"), ("01:30", "NZST (+12:00)")]


def test_activity_on_the_servers_clock_says_each_time_with_the_clock_that_held_then(store, monkeypatch):
    # No zone chosen: the process's own, which here is Auckland's.
    monkeypatch.setenv("TZ", "Pacific/Auckland")
    time.tzset()
    try:
        winter = _times_on(store, "2026-06-19", "2026-06-19T04:19:00Z")
        assert winter == [("16:19", "NZST (+12:00)")]
    finally:
        monkeypatch.undo()
        time.tzset()
