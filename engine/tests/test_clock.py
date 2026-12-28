"""The factory's clock: the time zone the owner sets, which the hours of the daily work and the
factory's days are counted in (factory.clock)."""

import asyncio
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
