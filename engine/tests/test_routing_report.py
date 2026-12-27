"""Routing outcomes belong to the first turn, even across sessions and subsequent changes."""

import json
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from factory import record, work
from factory.store import at, now

URL = "/api/routing-report"


def report(desk, **params):
    response = desk.http.get(URL, params=params)
    assert response.status_code == 200, response.text
    return response.json()


def turn(conn, tid, route, *, start=None, agent="fake", model="small", seen=None, tokens=10, duration=30, wait=0):
    start = start or now()
    end = (at(start) + timedelta(seconds=duration)).strftime("%Y-%m-%dT%H:%M:%SZ") if duration is not None else None
    sid = conn.execute(
        "INSERT INTO sessions (ticket_id, repo_id, account_id, agent, state, branch, started_at) "
        "SELECT id, repo_id, (SELECT id FROM accounts WHERE agent='fake'), ?, 'done', 'branch', ? "
        "FROM tickets WHERE id=?",
        (agent, start, tid),
    ).lastrowid
    conn.execute(
        "INSERT INTO turns (session_id, n, message, started_at, ended_at, agent, model, model_seen, level, routing, "
        "input_tokens, output_tokens, cached_tokens, waited_seconds) "
        "VALUES (?, 1, 'private prompt', ?, ?, ?, ?, ?, 'low', ?, ?, ?, ?, ?)",
        (
            sid,
            start,
            end,
            agent,
            model,
            seen,
            json.dumps(route) if route else None,
            tokens,
            2 if tokens is not None else None,
            5 if tokens is not None else None,
            wait,
        ),
    )


def test_first_route_and_all_work_across_sessions(desk):
    pid = desk.project()["id"]
    tid = desk.ticket(pid)["id"]
    desk.ticket(pid)  # never started
    other = desk.ticket(desk.project("Other")["id"])["id"]
    with desk.store.write() as conn:
        plan = work.add_ticket(conn, pid, "Plan", "Plan it", "", "Sam", False, kind="plan")
        turn(conn, plan, None)
        conn.execute("UPDATE tickets SET state='done', parent_id=?, difficulty='hard' WHERE id=?", (plan, tid))
        turn(
            conn,
            tid,
            {
                "difficulty": "simple",
                "classification": {"category": "minor", "status": "classified", "usage": {"input_tokens": 1000}},
            },
            seen="small-v2",
            wait=7,
        )
        turn(conn, tid, {"difficulty": "hard"}, agent="codex", model="large", wait=40)
        turn(conn, other, None, tokens=None, duration=None)
    data = report(desk, filter="all")
    assert data["total"] == dict(
        tickets=2, done=1, retried=0, tokens=24, missing_usage=1, median_seconds=23, incomplete_time=1
    )
    assert data["decisions"]["assessed"] == {"count": 1, "known": 1}
    assert data["decisions"]["fallback"]["known"] == 0
    assert [g["label"] for g in data["groups"]] == ["Simple", "Normal", "Hard", "Premium", "Unknown"]
    assert [g["tickets"] for g in data["groups"]] == [1, 0, 0, 0, 1]
    assert "private prompt" not in str(data)
    for key in ("assessed", "done", "tokens", data["groups"][0]["key"]):
        [item] = report(desk, filter=key)["items"]
        assert item["id"] == tid and item["tokens"] == 24
        assert item["pick"] == {"agent": "fake", "model": "small-v2", "level": "low"}
        assert not item["model_requested"] and item["level_requested"]
    for by in ("model", "provider"):
        summary = report(desk, project_id=pid, by=by)
        assert summary["items"] == []
        [group] = summary["groups"]
        assert group["tickets"] == 1 and group["pick"]["agent"] == "fake"
        assert report(desk, by=by, project_id=pid, filter=group["key"])["matches"] == 1
    assert report(desk, project_id=999)["total"]["tickets"] == 0


def test_period_selects_starts_before_followups_and_retries_are_delivery_only(desk):
    pid = desk.project()["id"]
    before, inside = [desk.ticket(pid)["id"] for _ in range(2)]
    boundary, _ = record.bounds(record.today() - timedelta(days=6))
    previous = (at(boundary) - timedelta(seconds=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
    with desk.store.write() as conn:
        turn(conn, before, None, start=previous)
        turn(conn, before, None)
        turn(conn, inside, {"difficulty": None, "pick": {"agent": "fake"}}, start=boundary)
        turn(conn, inside, None, tokens=None)
        for state in ("checks", "working", "checks", "working", "checks", "done"):
            work._phase(conn, inside, state, "Factory", boundary)
        for state in ("failed", "failed", "passed"):
            conn.execute(
                "INSERT INTO builds(kind,ticket_id,state,queued_at,ended_at) VALUES ('checks',?,?,?,?)",
                (inside, state, boundary, boundary),
            )
    data = report(desk, days=7, filter="retried")
    assert data["total"]["tickets"] == data["total"]["retried"] == 1
    [item] = data["items"]
    assert item["id"] == inside and item["difficulty"] == "Exact model"
    assert item["partial_usage"] and item["tokens"] == 12
    assert report(desk, days=30)["total"]["tickets"] == 2


@pytest.mark.parametrize(
    ("choice", "expected"),
    [
        ({"difficulty": "hard"}, True),
        ({"pick": {"agent": "fake"}}, True),
        ({"difficulty": "simple", "routing_agent": "fake"}, False),
        ({}, False),
    ],
)
def test_pre_start_override_survives_in_first_snapshot(desk, choice, expected):
    tid = desk.ticket(desk.project()["id"])["id"]
    assessment = {"status": "classified", "category": "minor", "failure": None, "usage": None}
    with desk.store.write() as conn:
        conn.execute("UPDATE tickets SET classification=? WHERE id=?", (json.dumps(assessment), tid))
    if choice:
        desk.http.post(f"/api/tickets/{tid}/settings", json=choice).raise_for_status()
    assert report(desk)["total"]["tickets"] == 0
    sid = desk.engine._next_session()
    with desk.store.write() as conn:
        route = json.loads(conn.execute("SELECT routing FROM sessions WHERE id=?", (sid,)).fetchone()[0])
        turn(conn, tid, route)
        conn.execute("UPDATE tickets SET classification=NULL WHERE id=?", (tid,))
    data = report(desk, filter="assessed")
    assert data["items"][0]["assessed_difficulty"] == "Simple"
    assert data["decisions"]["overridden"] == {"count": int(expected), "known": 1}
    assert report(desk, filter="overridden")["matches"] == int(expected)


def test_stale_assessments_and_provider_fallback(desk):
    table = desk.http.get("/api/settings").json()["settings"]["model_routing"]
    table["hard"] = {
        "order": ["codex", "fake"],
        "mappings": {a: {"agent": a, "model": None, "level": None} for a in ("codex", "fake")},
    }
    desk.http.post("/api/settings", json={"model_routing": table}).raise_for_status()
    tid = desk.ticket(desk.project()["id"])["id"]
    with desk.store.write() as conn:
        previous = {"status": "classified", "category": "minor"}
        conn.execute("UPDATE tickets SET classification=? WHERE id=?", (json.dumps(previous), tid))
        conn.execute("UPDATE tickets SET wanted='Different work' WHERE id=?", (tid,))
    route = desk.view(tid)["routing"]
    with desk.store.write() as conn:
        turn(conn, tid, route)
    data = report(desk, filter="fallback")
    assert data["matches"] == 1 and data["items"][0]["assessed_difficulty"] is None
    assert data["decisions"]["workflow"] == {"count": 1, "known": 1}
    assert data["decisions"]["assessed"] == {"count": 0, "known": 1}


def test_page_order_coverage_and_permissions(desk):
    guest = TestClient(desk.http.app)
    assert guest.get(URL).status_code == 401
    token = desk.http.post("/api/tokens", json={"name": "Test", "scope": "write"}).json()["token"]
    assert desk.http.get(URL, headers={"Authorization": f"Bearer {token}"}).status_code == 403
    for query in ({"days": 8}, {"by": "other"}, {"page": 0}, {"filter": "private"}, {"project_id": 2**63}):
        assert desk.http.get(URL, params=query).status_code == 400
    size = report(desk)["page_size"]
    project = desk.project()["id"]
    stamp = now()
    with desk.store.write() as conn:
        for i in range(size + 1):
            tid = work.add_ticket(conn, project, f"Ticket {i}", "Work", "", "Sam", True)
            turn(conn, tid, None, start=stamp, tokens=None)
    a = report(desk, filter="all")
    b = report(desk, filter="all", page=2)
    assert a["matches"] == b["matches"] == size + 1
    assert len(a["items"]) == size and len(b["items"]) == 1
    assert [i["title"] for i in a["items"] + b["items"]] == [f"Ticket {i}" for i in reversed(range(size + 1))]
    assert a["total"]["tokens"] is None
    assert all(d["known"] == 0 for d in a["decisions"].values())


def test_historical_known_negatives_and_uncertain_provider_selection(desk):
    pid = desk.project()["id"]
    a, b, c = [desk.ticket(pid)["id"] for _ in range(3)]
    with desk.store.write() as conn:
        turn(conn, a, {"pick": {"agent": "fake"}, "difficulty": None, "skipped": []})
        turn(conn, b, {"pick": {"agent": "fake"}, "difficulty": "hard", "skipped": ["another provider"]})
        turn(conn, c, None)
    data = report(desk)
    assert data["decisions"]["fallback"] == {"count": 0, "known": 1}
    assert data["decisions"]["workflow"] == {"count": 0, "known": 1}
    assert data["decisions"]["overridden"] == {"count": 0, "known": 0}


def test_model_identity_and_median_use_ticket_totals(desk):
    pid = desk.project()["id"]
    with desk.store.write() as conn:
        for i, state in enumerate(("done", "closed", "shelved", "working")):
            tid = work.add_ticket(conn, pid, str(i), "Work", "", "Sam", True)
            conn.execute("UPDATE tickets SET state=? WHERE id=?", (state, tid))
            turn(conn, tid, None, agent="codex" if i == 1 else "fake", seen="same / model + v1", duration=10 * i)
            if i == 2:
                conn.execute("UPDATE turns SET level_seen='high' WHERE id=last_insert_rowid()")
            if i == 0:
                turn(conn, tid, None, duration=100)
    data = report(desk, by="model", days=90)
    assert data["total"]["done"] == 1
    assert data["total"]["median_seconds"] == 25  # Ticket times are 100, 10, 20 and 30.
    assert [g["tickets"] for g in data["groups"]] == [2, 1, 1]
    for group in data["groups"]:
        rows = report(desk, by="model", days=90, filter=group["key"])["items"]
        assert len(rows) == group["tickets"]
        assert all(row["pick"] == group["pick"] for row in rows)
