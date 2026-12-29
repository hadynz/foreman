"""Velocity uses local calendar boundaries, per-change merges and per-turn work."""

from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from factory import clock
from factory.store import at
from factory.store.db import FORM

URL = "/api/velocity"


def read(desk, **params):
    response = desk.http.get(URL, params=params)
    assert response.status_code == 200, response.text
    return response.json()


def change(conn, ticket, number, merged, minutes=10):
    opened = (at(merged or "2025-01-01T00:00:00Z") - timedelta(minutes=minutes)).strftime(FORM)
    conn.execute(
        "INSERT INTO changes(ticket_id, repo_id, branch, host_number, title, body, head_commit, created_at, merged_at) "
        "SELECT id, repo_id, ?, ?, title, 'private body', '', ?, ? FROM tickets WHERE id=?",
        (str(number), str(number), opened, merged, ticket),
    )


def turn(conn, ticket, agent, start, wait=0):
    session = conn.execute(
        "INSERT INTO sessions(ticket_id, repo_id, account_id, agent, state, branch, started_at) "
        "SELECT id, repo_id, (SELECT id FROM accounts WHERE agent='fake'), 'fake', 'done', 'branch', ? "
        "FROM tickets WHERE id=?",
        (start, ticket),
    ).lastrowid
    end = (at(start) + timedelta(hours=1)).strftime(FORM)
    conn.execute(
        "INSERT INTO turns(session_id, n, message, started_at, ended_at, waited_seconds, agent) "
        "VALUES (?, 1, 'private message', ?, ?, ?, ?)",
        (session, start, end, wait, agent),
    )


@pytest.fixture(autouse=True)
def fixed_clock(monkeypatch):
    now = datetime(2026, 3, 31, 12, 30, tzinfo=UTC)
    monkeypatch.setattr(clock, "now", lambda zone: now.astimezone(zone))


def test_dst_day_includes_both_midnight_edges_and_counts_follow_ups(desk):
    desk.http.post("/api/settings", json={"time_zone": "America/New_York"})
    project = desk.project()["id"]
    one = desk.ticket(project)["id"]
    other_project = desk.project("Other")["id"]
    other = desk.ticket(other_project)["id"]
    with desk.store.write() as conn:
        change(conn, one, 1, "2026-03-08T04:59:59Z")
        change(conn, one, 2, "2026-03-08T05:00:00Z")
        change(conn, one, 3, "2026-03-09T03:59:59Z", 30)
        change(conn, one, 4, "2026-03-09T04:00:00Z")
        change(conn, one, 5, None)
        change(conn, other, 6, "2026-03-08T09:00:00Z")
    result = read(desk, period="day", day="2026-03-08", project_id=project)
    assert result["timezone"] == "America/New_York"
    assert result["merges"] == 2 and result["median"] == 1200
    assert result["before"]["merges"] == 1
    assert [(c["number"], c["time"]) for c in result["changes"]] == [("3", "23:59"), ("2", "00:00")]
    assert "private body" not in str(result)
    week = read(desk, day="2026-03-08")
    assert week["start"] == "2026-03-02" and week["end"] == "2026-03-09"
    assert [b["merges"] for b in week["buckets"]] == [0, 0, 0, 0, 0, 1, 3]
    assert week["average"] == 4 / 7 and week["changes"] == []
    assert {p["id"]: p["merges"] for p in week["projects"]} == {project: 3, other_project: 1}


def test_turns_on_their_start_day_exclude_waits_and_count_each_ticket_once(desk):
    desk.http.post("/api/settings", json={"time_zone": "Asia/Tokyo"})
    project = desk.project()["id"]
    one = desk.ticket(project)["id"]
    other_project = desk.project("Other")["id"]
    other = desk.ticket(other_project)["id"]
    with desk.store.write() as conn:
        turn(conn, one, "codex", "2026-02-01T14:40:00Z", 600)
        turn(conn, one, "claude", "2026-02-01T13:00:00Z")
        turn(conn, other, "fake", "2026-02-01T12:00:00Z")
    data = read(desk, day="2026-02-01", period="day", project_id=project)
    assert (data["turns"], data["tickets"], data["seconds"], data["merges"]) == (2, 1, 6600, 0)
    assert data["median"] is None and "private message" not in str(data)
    assert [a["seconds"] for a in data["agents"]] == [3600, 3000]
    assert data["worked"][0]["seconds"] == 6600 and len(data["worked"][0]["agents"]) == 2
    assert read(desk, period="day", day="2026-02-02")["seconds"] == 0
    annual = read(desk, period="year")
    assert len(annual["buckets"]) == 12 and annual["buckets"][1]["seconds"] == 10200
    assert annual["worked"] == [] and annual["tickets"] == 2


def test_previous_period_matches_local_time_and_stops_at_shorter_month(desk):
    desk.http.post("/api/settings", json={"time_zone": "UTC"})
    tid = desk.ticket(desk.project()["id"])["id"]
    with desk.store.write() as conn:
        change(conn, tid, 1, "2026-02-28T23:59:59Z")
        change(conn, tid, 2, "2026-03-24T12:30:00Z")
        change(conn, tid, 3, "2026-03-24T12:30:01Z")
        change(conn, tid, 4, "2026-03-30T12:00:00Z")
        turn(conn, tid, "fake", "2026-03-24T13:00:00Z")
    week = read(desk)
    assert week["current"] and week["average"] == 0.5
    assert week["before"] == {"merges": 1, "seconds": 0}
    month = read(desk, period="month")
    assert month["previous"] == "2026-02-28" and month["before"]["merges"] == 1
    assert len(month["buckets"]) == 31 and month["merges"] == 3
    assert len(read(desk, period="month", day="2024-02-29")["buckets"]) == 29


def test_only_signed_in_owners_and_valid_dates(desk):
    assert TestClient(desk.http.app).get(URL).status_code == 401
    for params in [{"day": "bad"}, {"day": "2026-04-01"}, {"period": "hour"}, {"project_id": 2**64}]:
        assert desk.http.get(URL, params=params).status_code == 400

def test_an_active_machine_wait_does_not_inflate_working_time(desk):
    tid = desk.ticket(desk.project()["id"])["id"]
    with desk.store.write() as conn:
        turn(conn, tid, "fake", "2026-03-31T11:00:00Z", 60)
        conn.execute("UPDATE turns SET ended_at = NULL")
        conn.execute("UPDATE sessions SET job_wait_since = '2026-03-31T11:10:00Z'")
    assert read(desk)["seconds"] == 540
