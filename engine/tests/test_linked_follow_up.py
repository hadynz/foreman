"""A new follow-up is independent work, with the finished ticket as background."""

import pytest

from factory import cli, intake, sessions, work


@pytest.mark.parametrize("start", [False, True])
def test_linked_ticket_keeps_a_snapshot_for_the_agent(desk, start, monkeypatch, capsys):
    project = desk.project()
    source = desk.http.post("/api/tickets", json={
        "project_id": project["id"], "title": "Export invoices as CSV",
        "wanted": "Download the filtered invoices.", "done_when": "Only visible invoices appear.",
    }).json()["ticket"]
    original = source["id"]
    with desk.store.write() as conn:
        work.comment(conn, original, "agent", "Agent", "Which order?")
        work.comment(conn, original, "owner", "Owner", "Keep the sort order.\nOldest first.")
        work.comment(conn, original, "agent", "Agent", "Added the CSV download.")
        work.set_state(conn, original, "done")
    before = desk.view(original)
    body = {
        "project_id": project["id"], "follow_up_from": original, "start": start,
        "title": "Email monthly exports", "wanted": "Send last month’s invoices.",
    }
    response = desk.http.post("/api/tickets", json=body)
    assert response.status_code == 200
    child = response.json()["ticket"]
    assert child["state"] == ("ready" if start else "draft")
    assert child["id"] != original and child["parent"]["id"] == original
    assert child["repo_id"] == source["repo_id"] and child["project_id"] == project["id"]
    assert child["round"] == 1 and not child["comments"] and not child["last_word"]
    assert child["wanted"] == body["wanted"] and child["done_when"] == ""
    after = desk.view(original)
    assert [c["id"] for c in after["children"]] == [child["id"]]
    for key in ("state", "round", "phases", "comments", "sessions", "updated_at"):
        assert after[key] == before[key]
    with desk.store.write() as conn:
        work.comment(conn, original, "owner", "Owner", "Later comment.")
        row = conn.execute("SELECT * FROM tickets WHERE id = ?", (child["id"],)).fetchone()
        issue = intake._body(row, intake._origin(conn, row))
        assert "as a follow-up" in issue and "Keep the sort order" not in issue
    if not start:
        assert desk.http.post(f"/api/tickets/{child['id']}/start").status_code == 200
    shown = sessions.ticket(desk.store, {"ticket_id": child["id"], "branch": "demo"})
    assert shown["follow_up_context"] == child["follow_up_context"]
    monkeypatch.setattr(cli, "_call", lambda method, path: {"ticket": shown})
    cli._ticket_show(None)
    output = capsys.readouterr().out
    assert f"Background from {source['key']}" in output
    assert "> Original request: Download the filtered invoices." in output
    assert "> Done when: Only visible invoices appear." in output
    assert "> agent: Which order?\n> owner: Keep the sort order.\n> Oldest first." in output
    assert output.count("Added the CSV download.") == 1 and "> Final report: Added" in output
    assert "Later comment" not in output
    assert "Current ticket:\nWhat is wanted:\nSend last month’s invoices." in output
    assert output.endswith("Comments: none yet.\n")


def test_only_done_work_in_the_same_repository_can_provide_context(desk):
    project = desk.project()
    original = desk.ticket(project["id"], start=False)["id"]
    body = {"project_id": project["id"], "follow_up_from": original, "title": "Other", "wanted": "New work."}

    def refused(code, **changes):
        response = desk.http.post("/api/tickets", json=body | changes)
        assert response.status_code in (404, 409) and response.json()["error"]["code"] == code

    refused("no_such_ticket", follow_up_from=original + 100)
    refused("not_done")
    with desk.store.write() as conn:
        work.set_state(conn, original, "closed")
    refused("not_done")
    with desk.store.write() as conn:
        work.set_state(conn, original, "done")
    other = desk.project("Other")
    refused("wrong_repository", project_id=other["id"])
    refused("wrong_repository", repo_id=other["repos"][0]["id"])
    assert len(desk.http.get("/api/tickets").json()["tickets"]) == 1


def test_new_session_reads_the_source_beside_its_own_request(live):
    from factory.agents.base import Message

    project = live.project("Ledger")
    body = {
        "project_id": project["id"], "title": "Export invoices as CSV",
        "wanted": "Let me download the filtered invoice list as a CSV file.",
        "done_when": "Only the visible invoices are included.",
    }
    original = live.http.post("/api/tickets", json=body).json()["ticket"]
    path = f"/api/tickets/{original['id']}"
    live.http.post(path + "/comments", json={"body": "Keep the current sort order in the file."})
    live.http.post(path + "/start")
    finished = live.wait(original["id"], "done")
    seen = []

    async def read_ticket(turn, sh):
        seen.append((await sh("factory ticket show")).out)
        await sh("factory ask 'Which day should the export run?'")
        yield Message("Asked.")

    live.fake.script = read_ticket
    linked = live.http.post("/api/tickets", json={
        "project_id": project["id"], "follow_up_from": original["id"], "start": True,
        "title": "Email monthly invoice exports", "wanted": "Send last month’s CSV by email.",
    }).json()["ticket"]
    waiting = live.wait(linked["id"], "needs_owner")
    assert waiting["sessions"][0]["branch"] != finished["sessions"][0]["branch"]
    assert live.view(original["id"])["state"] == "done"
    [shown] = seen
    print(shown)
    assert f"Background from {original['key']}" in shown
    assert body["wanted"] in shown and body["done_when"] in shown
    assert "Keep the current sort order" in shown and finished["last_word"]["body"] in shown
    assert "Current ticket:\nWhat is wanted:\nSend last month’s CSV by email." in shown
