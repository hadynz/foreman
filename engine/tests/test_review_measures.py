"""A review's private observations travel with its suggestions, separate from ticket text."""

import json

import pytest
from pydantic import ValidationError

from factory import cli, drafts, sessions, work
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


def test_only_reviews_save_private_draft_measures(store, reviewer, monkeypatch, tmp_path):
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
    with pytest.raises(Refused, match="only for a run review"):
        sessions.draft_ticket(store, {"id": 2, "ticket_id": first["id"]}, "Fix", "Wanted", "", [], measures=[])


@pytest.mark.parametrize("bad", [{"measure": "two\nlines"}, {"baseline": False}, {"target": float("inf")},
                                 {"repo": "another"}, {"baseline": "0"}])
def test_wrong_measure_fields_are_refused(bad):
    with pytest.raises(ValidationError):
        drafts.ReviewMeasure(**bad)
