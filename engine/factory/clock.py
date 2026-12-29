"""The factory's clock: the time zone its days, and the hours of its daily work, are counted in.

The store keeps every time in UTC. A day (what happened today, what a day cost) and an hour of the
day that a daily setting names (the cleanup's, the run review's) are counted in the factory's time
zone: the one the owner chose in Setup (the setting `time_zone`), or, until they choose one, the
zone the Engine's process runs in (its `TZ`; UTC in the image unless set). So an owner sets the
hour of the daily review on their own clock, and it keeps that hour when the clocks change.

A zone here is a `tzinfo`, or None for the process's own zone: `datetime.astimezone(None)` takes
the process's zone, so None can be passed wherever a zone goes.
"""

from __future__ import annotations

import sqlite3
import zoneinfo
from datetime import UTC, date, datetime, time, tzinfo
from functools import lru_cache


@lru_cache(maxsize=1)
def names() -> frozenset[str]:
    """Every zone this server knows by name, such as `Pacific/Auckland`."""
    return frozenset(zoneinfo.available_timezones())


def zone(name: str | None) -> tzinfo | None:
    """The zone a name gives; None (the process's own) for no name, or one this server cannot read."""
    if not name:
        return None
    try:
        return zoneinfo.ZoneInfo(name)
    except (zoneinfo.ZoneInfoNotFoundError, ValueError):
        return None


def of(conn: sqlite3.Connection) -> tzinfo | None:
    """The factory's zone, as the owner set it."""
    from factory import settings  # noqa: PLC0415 - settings checks its zone by this module's names

    return zone(settings.read(conn)["time_zone"])


def now(where: tzinfo | None) -> datetime:
    """The time now, in a zone."""
    return datetime.now(UTC).astimezone(where)


def midnight(day: date, where: tzinfo | None) -> datetime:
    """The moment a day starts, in a zone."""
    if where is None:
        return datetime.combine(day, time.min).astimezone()
    return datetime.combine(day, time.min, tzinfo=where)


def says(where: tzinfo | None, moment: datetime | None = None) -> str:
    """A zone as a name and its distance from UTC now, such as `NZDT (+13:00)`; or at a moment, which
    across a change of the clocks can be another (`NZST (+12:00)`)."""
    local = moment.astimezone(where) if moment else now(where)
    offset = local.strftime("%z")
    return f"{local.tzname()} ({offset[:3]}:{offset[3:]})"


def moved(hour: int, was: tzinfo | None, becomes: tzinfo | None) -> int:
    """The hour of the day in one zone that is the same moment, today, as an hour in another. Where
    the zones are not a whole number of hours apart, the hour it falls in."""
    today = now(was).date()
    start = datetime.combine(today, time(hour), tzinfo=was) if was else datetime.combine(today, time(hour)).astimezone()
    return start.astimezone(becomes).hour
