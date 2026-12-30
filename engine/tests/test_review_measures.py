"""A review's private observations travel with its suggestions, separate from ticket text."""

import json

import pytest
from pydantic import ValidationError

from factory import cli, drafts, intake, sessions, work
from factory.api.session import DraftBody
from factory.auth import Refused
from factory.modules.reviews import reviews
from factory.store import now


@pytest.fixture
def reviewer(store):
    with store.write() as conn:
        link = conn.execute(
            "INSERT INTO connections (kind, role, label, created_at) VALUES ('local', 'code_host', 'Here', ?)", (now(),)
        ).lastrowid
        project = work.add_project(conn, "Atlas")
        work.add_repo(conn, project, link, "atlas/web", "main")
        parent = work.add_ticket(conn, project, "Review", "Sample", "", "Factory", False)
        conn.execute("UPDATE tickets SET kind = 'review' WHERE id = ?", (parent,))
    return {"id": 1, "ticket_id": parent}


def test_private_measures_stay_out_of_ticket_issue_and_shipping_session(store, reviewer, monkeypatch, tmp_path):
    wanted = tmp_path / "wanted"
    wanted.write_text("A short description")
    data = tmp_path / "measures"
    sample = {"measure": "Queue delay", "unit": "min", "baseline": 0, "basis": "over 8 builds", "target": 1.5}
    data.write_text(json.dumps([sample]))

    def submit(method, path, body):
        assert (method, path) == ("POST", "/session-api/draft")
        request = DraftBody.model_validate(body)
        key = sessions.draft_ticket(
            store, reviewer, request.title, request.wanted, "", [], request.project, request.repo, request.measures
        )
        return {"message": key}

    monkeypatch.setattr(cli, "_call", submit)
    cli.main(["ticket", "draft", "--title", "Fix", "--project", "Atlas", "--wanted-file", str(wanted),
              "--measures-file", str(data)])
    sessions.draft_ticket(store, reviewer, "Older client", "Description", "", [], "Atlas")
    with store.read() as conn:
        first, second = reviews.suggested(conn)
        records = conn.execute("SELECT measures FROM review_measures ORDER BY ticket_id").fetchall()
        assert json.loads(records[0][0]) == [sample | {"operator": "="}]
        assert json.loads(records[1][0]) == []
        assert "Queue delay" not in json.dumps([first, second])
        ticket = conn.execute("SELECT * FROM tickets WHERE id = ?", (first["id"],)).fetchone()
        assert ticket["wanted"] == wanted.read_text() and "Queue delay" not in json.dumps(dict(ticket))
        assert intake._body(ticket, "") == wanted.read_text()
    agent_view = sessions.ticket(store, {"ticket_id": first["id"], "branch": "sample"})
    assert "Queue delay" not in json.dumps(agent_view)
    with pytest.raises(Refused, match="only for a run review"):
        sessions.draft_ticket(store, {"id": 2, "ticket_id": first["id"]}, "Fix", "Wanted", "", [], measures=[])


@pytest.mark.parametrize("bad", [{"measure": "two\nlines"}, {"baseline": False}, {"target": float("inf")},
                                 {"repo": "another"}, {"baseline": "0"}])
def test_wrong_measure_fields_are_refused(bad):
    with pytest.raises(ValidationError):
        drafts.ReviewMeasure(**bad)


def test_history_counts_complete_suggestions_once_and_lists_each_gap(store, reviewer, monkeypatch):
    monkeypatch.setattr(reviews, "now", lambda: "2026-04-10T12:00:00Z")
    monkeypatch.setattr(reviews, "_since", lambda: "2026-04-07T12:00:00Z")
    monkeypatch.setattr(work, "now", lambda: "2026-04-08T12:00:00Z")
    wait = drafts.ReviewMeasure(measure="Wait", unit="min", baseline=8, basis="over 24 hours", target=4, operator="<=")
    zero = drafts.ReviewMeasure(measure="Retries", unit="runs", baseline=0, basis="per 10 builds", target=2)

    def file(items):
        return sessions.draft_ticket(
            store, reviewer, "Small fixes from the review", "What we saw: Retries: 9 of 10 runs", "", [],
            "Atlas", measures=items,
        )

    group = file([wait, zero])
    partial = file([wait, zero.model_copy(update={"baseline": None, "unit": None})])
    absent = file(None)
    file([wait])  # still a draft
    with store.write() as conn:
        for key in (group, partial, absent):
            conn.execute("UPDATE tickets SET state = 'done' WHERE key = ?", (key,))
        project = conn.execute("SELECT id FROM projects WHERE name = 'Atlas'").fetchone()[0]
        old = work.add_ticket(conn, project, "Wait 4 minutes", "No figures", "", "Factory", False,
                              parent_id=reviewer["ticket_id"])
        conn.execute("UPDATE tickets SET state = 'done' WHERE id = ?", (old,))
        history = reviews.report(conn).split("## What earlier reviews suggested")[1]
    assert "1 of 3 new completed suggestions have all their measures. Older completions excluded: 1." in history
    assert f"{partial} — measure 2 (Retries) missing unit, baseline" in history
    assert f"{absent} — missing measure, unit, baseline, denominator or time window, target" in history
    assert "Wait — baseline 8 min, target <= 4 min, over 24 hours" in history
    assert "Retries — baseline 0 runs, target 2 runs, per 10 builds" in history
    assert "9 of 10" not in history and "Measure and baseline unknown" in history
    assert "Elapsed time and later starts unknown" in history and "Ready to compare" not in history


def test_both_comparison_thresholds_are_inclusive_and_repository_specific(store, reviewer, monkeypatch):
    monkeypatch.setattr(reviews, "_since", lambda: "2026-04-07T12:00:00Z")
    reading = drafts.ReviewMeasure(measure="Retries", unit="runs", baseline=3, basis="per 10 builds", target=0)
    key = sessions.draft_ticket(store, reviewer, "Fix", "Wanted", "", [], "Atlas", measures=[reading])
    with store.write() as conn:
        fix = conn.execute("SELECT * FROM tickets WHERE key = ?", (key,)).fetchone()
        conn.execute("UPDATE tickets SET state = 'done' WHERE id = ?", (fix["id"],))
        other = work.add_repo(conn, fix["project_id"], 1, "atlas/worker", "main")

        def move(ticket, state, when):
            conn.execute(
                "INSERT INTO ticket_phases(ticket_id, at, state, by) VALUES (?, ?, ?, 'Factory')",
                (ticket, when, state),
            )

        def start(repo, when):
            ticket = work.add_ticket(conn, fix["project_id"], "Work", "Wanted", "", "Factory", False, repo_id=repo)
            move(ticket, "working", when)
            return ticket

        def history(when):
            monkeypatch.setattr(reviews, "now", lambda: when)
            return reviews.report(conn).split("## What earlier reviews suggested")[1]

        move(fix["id"], "done", "2026-04-09T12:00:00Z")
        equal = start(fix["repo_id"], "2026-04-09T12:00:00Z")
        move(equal, "working", "2026-04-09T12:00:01Z")
        start(other, "2026-04-09T13:00:00Z")
        start(fix["repo_id"], "2026-04-09T13:00:00Z")
        start(fix["repo_id"], "2026-04-09T14:00:00Z")
        assert "24h 00m 00s. Later first starts: 2. Too early" in history("2026-04-10T12:00:00Z")
        start(fix["repo_id"], "2026-04-09T15:00:00Z")
        assert "23h 59m 59s. Later first starts: 3. Too early" in history("2026-04-10T11:59:59Z")
        result = history("2026-04-10T12:00:00Z")
        assert "24h 00m 00s. Later first starts: 3. Ready to compare" in result
        assert "Repository: atlas/web" in result and "target 0 runs" in result
