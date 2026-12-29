"""Calendar totals for the owner's Velocity report, from recorded changes and turns."""

from __future__ import annotations

import calendar
import sqlite3
from collections import Counter, defaultdict
from datetime import UTC, date, datetime, timedelta
from statistics import median

from factory import clock, record, work
from factory.auth import Refused
from factory.store import at, seconds
from factory.store.db import FORM

DAY = timedelta(days=1)


def _move(day: date, period: str, step: int) -> date:
    """Keep the selected day when moving, stopping at the end of a shorter month."""
    if period in ("day", "week"):
        return day + step * (7 if period == "week" else 1) * DAY
    year, month = divmod(day.month - 1 + step * (12 if period == "year" else 1), 12)
    year += day.year
    month += 1
    return date(year, month, min(day.day, calendar.monthrange(year, month)[1]))


def _start(day: date, period: str) -> date:
    if period == "week":
        return day - day.weekday() * DAY
    if period == "month":
        return day.replace(day=1)
    if period == "year":
        return day.replace(month=1, day=1)
    return day


def report(conn: sqlite3.Connection, period: str, day: str | None, project_id: int | None, labels: dict) -> dict:
    if period not in ("day", "week", "month", "year"):
        raise Refused("bad_period", "Choose day, week, month or year.")
    if project_id is not None and project_id > 2**63 - 1:
        raise Refused("bad_project", "Choose a valid project.")
    where = clock.of(conn)
    now = clock.now(where)
    today = now.date()
    selected = record.a_day(day, "day", today)
    if selected > today or selected.year < 1000:
        raise Refused("bad_day", "Choose a date from year 1000 through today.")
    first = _start(selected, period)
    end = _move(first, period, 1)
    previous = _move(first, period, -1)
    current = today < end
    lo, hi = record.bounds(previous, min(end - DAY, today), where)
    boundary, _ = record.bounds(first, where=where)
    cutoff = boundary
    if current:
        # Match local wall time, even if the clocks changed between the two periods.
        # A previous month with no matching day has already ended.
        match = _move(today, period, -1)
        if period not in ("month", "year") or match.day == today.day:
            then = datetime.combine(match, now.time(), tzinfo=where)
            cutoff = (then.astimezone(UTC) + timedelta(seconds=1)).strftime(FORM)
        hi = (now.astimezone(UTC) + timedelta(seconds=1)).strftime(FORM)

    def bucket(d: date) -> str:
        return (d.replace(day=1) if period == "year" else d).isoformat()

    bins = {}
    for offset in range((end - first).days):
        key = bucket(first + offset * DAY)
        bins.setdefault(key, {"date": key, "merges": 0, "seconds": 0})
    before = {"merges": 0, "seconds": 0}
    durations = []
    changes = []
    projects = Counter()
    sql = (
        "SELECT c.ticket_id, c.title, c.host_number, c.created_at, c.merged_at, t.project_id, a.name AS project "
        "FROM changes c JOIN tickets t ON t.id=c.ticket_id JOIN projects a ON a.id=t.project_id "
        "WHERE c.merged_at >= ? AND c.merged_at < ? AND (? IS NULL OR t.project_id = ?) "
        "ORDER BY c.merged_at DESC, c.id DESC"
    )
    for row in conn.execute(sql, (lo, hi, project_id, project_id)):
        when = row["merged_at"]
        if when < boundary:
            if when < cutoff:
                before["merges"] += 1
            continue
        local = at(when).astimezone(where)
        bins[bucket(local.date())]["merges"] += 1
        projects[row["project_id"]] += 1
        duration = seconds(row["created_at"], when)
        durations.append(duration)
        if period == "day":
            changes.append({
                "id": row["ticket_id"], "title": row["title"], "number": row["host_number"],
                "project": row["project"], "time": local.strftime("%H:%M"), "seconds": duration,
            })

    worked_projects = set()
    agents = defaultdict(Counter)
    turns = Counter()
    tickets = {}
    # The wait in progress has not been added to waited_seconds yet. Stop the clock at its start.
    sql = f"""
        SELECT u.started_at, COALESCE(u.ended_at, s.job_wait_since, ?) AS ended_at, u.waited_seconds,
               COALESCE(u.agent, s.agent) AS agent, t.id AS ticket_id, t.key, t.kind, t.title,
               {work.PROJECT_OF}, {work.PROJECT_ID_OF}
        FROM turns u JOIN sessions s ON s.id=u.session_id
        JOIN tickets t ON t.id=s.ticket_id JOIN projects a ON a.id=t.project_id
        WHERE u.started_at >= ? AND u.started_at < ?
          AND (? IS NULL OR (t.project_id = ? AND t.kind NOT IN ('idea', 'review')))
        ORDER BY u.id
    """
    params = (now.astimezone(UTC).strftime(FORM), lo, hi, project_id, project_id)
    for row in conn.execute(sql, params):
        when = row["started_at"]
        if when < boundary:
            if when < cutoff:
                before["seconds"] += record.working_seconds(row)
            continue
        worked_projects.add(row["project_id"])
        worked = record.working_seconds(row)
        bins[bucket(at(when).astimezone(where).date())]["seconds"] += worked
        agent = labels.get(row["agent"], row["agent"])
        tid = row["ticket_id"]
        agents[agent][tid] += worked
        turns[agent] += 1
        if tid not in tickets:
            tickets[tid] = {
                "id": tid, "key": row["key"], "kind": row["kind"], "title": row["title"],
                "project": row["project"], "agents": [], "turns": 0, "seconds": 0,
            }
        item = tickets[tid]
        if agent not in item["agents"]:
            item["agents"].append(agent)
        item["turns"] += 1
        item["seconds"] += worked

    # A removed project can still account for part of a historical total.
    names = conn.execute("SELECT id, name, removed_at FROM projects WHERE ideas = 0 ORDER BY name")
    by_project = [
        {"id": pid, "name": name + (" (removed)" if removed else ""), "merges": projects[pid]}
        for pid, name, removed in names
        if not removed or projects[pid] or pid in worked_projects or pid == project_id
    ]
    by_agent = [
        {"name": name, "seconds": times.total(), "tickets": len(times), "turns": turns[name]}
        for name, times in agents.items()
    ]
    return {
        "date": selected, "today": today, "start": first, "end": end, "current": current,
        "as_of": now.strftime("%H:%M"), "timezone": where.key if where else "Server’s clock",
        "previous": _move(selected, period, -1), "next": min(today, _move(selected, period, 1)),
        "before": before, "buckets": list(bins.values()), "merges": len(durations),
        "median": median(durations) if durations else None,
        "average": len(durations) / ((min(today, end - DAY) - first).days + 1),
        "seconds": sum(item["seconds"] for item in tickets.values()),
        "turns": turns.total(), "tickets": len(tickets),
        "agents": sorted(by_agent, key=lambda item: -item["seconds"]),
        "projects": by_project, "changes": changes,
        "worked": sorted(tickets.values(), key=lambda item: -item["seconds"]) if period == "day" else [],
    }
