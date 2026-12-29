"""A handover freezes just the owner's choice. Family links never grant access."""

import json

import pytest

from factory import designs, drafts, evidence, work
from factory.auth import Refused
from factory.modules.ideas import discovery
from factory.store import now


@pytest.mark.parametrize("route", ["plan", "one-ticket", "plan-now"])
def test_decision_at_handover_survives_later_choices_but_not_broken_lineage(desk, route):
    project = desk.project()["id"]
    settings = {"Progress": "Percentages"}
    with desk.store.write() as conn:
        idea = work.add_ticket(conn, project, "Reading list", "Show progress", "", "Sam", False, kind="idea")
        if route != "plan-now":
            finding = json.dumps({"kind": "finding", "brief": "Keep the order.", "summary": "Three books."})
            conn.execute("INSERT INTO rounds(ticket_id,n,kind,data,created_at) VALUES (?,1,'finding',?,?)",
                         (idea, finding, now()))
        origin = discovery.plan_now(conn, idea, "", "Sam") if route == "plan-now" else idea
        for n in (1, 2):
            conn.execute("INSERT INTO previews(ticket_id,rev,path,created_at) VALUES (?,?,?,?)",
                         (origin, n, f"private-{n}", now()))
        work.comment(conn, origin, "owner", "Sam", "Private feedback", preview_id=2)
        assert not designs.decisions(conn, origin)
        designs.decide(conn, origin, 2, settings, None)
        if route == "one-ticket":
            child = discovery.one_ticket(conn, idea, "", "Sam")
            parent = idea
        else:
            parent = origin if route == "plan-now" else discovery.build(conn, idea, "", "Sam", project)
            assert designs.decisions(conn, parent)[0]["adjustments"] == settings
            key = drafts.draft_ticket(conn, {"ticket_id": parent, "id": 42}, "Phone", "Reading list", "", [])
            child = conn.execute("SELECT id FROM tickets WHERE key=?", (key,)).fetchone()[0]
        decision = designs.decisions(conn, origin)[0]
        designs.decide(conn, origin, 1, {}, decision["id"])
        assert designs.references(conn, child)[2]["adjustments"] == settings
        evidence.Details(preview_id=2).check(conn, child, 1)
        with pytest.raises(Refused):
            evidence.Details(preview_id=1).check(conn, child, 1)
        sibling = work.add_ticket(conn, project, "Unrelated", "Other", "", "Sam", False, parent_id=parent)
        assert not designs.references(conn, sibling)
        work.set_state(conn, parent, "done")
        if route != "one-ticket":
            follow = work.add_ticket(conn, project, "Follow up", "Other", "", "Sam", False, follow_up_from=parent)
            assert not designs.references(conn, follow)
        wanted = conn.execute("SELECT wanted FROM tickets WHERE id=?", (child,)).fetchone()[0]
        assert all(word not in wanted for word in ("Percentages", "private-", "Private feedback"))
    assert desk.view(child)["designs"][0]["rev"] == 2
    with desk.store.write() as conn:
        conn.execute("UPDATE tickets SET parent_id=? WHERE id=?", (sibling, child))
        assert not designs.references(conn, child)
        conn.execute("UPDATE tickets SET parent_id=? WHERE id=?", (parent, child))
        conn.execute("UPDATE projects SET removed_at=? WHERE id=?", (now(), project))
        assert not designs.references(conn, child)
        with pytest.raises(Refused):
            designs.decide(conn, origin, 1, {}, None)
