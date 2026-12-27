"""The preview, the scheduler and the historical decision must agree."""

import json

import pytest

from factory import routing, settings, work
from factory.store import now


def route(*agents):
    return {"order": list(agents), "mappings": {a: {"agent": a, "model": None, "level": None} for a in agents}}


def configure(desk, **routes):
    table = desk.http.get("/api/settings").json()["settings"]["model_routing"]
    response = desk.http.post("/api/settings", json={"model_routing": table | routes})
    assert response.status_code == 200, response.text


def account(desk, agent="codex", kind="api_key"):
    with desk.store.write() as conn:
        return conn.execute(
            "INSERT INTO accounts (agent, label, kind, last_check_ok, created_at) VALUES (?, ?, ?, 1, ?)",
            (agent, agent, kind, now()),
        ).lastrowid


def test_preview_uses_only_done_plans_from_this_project(desk):
    project = desk.project()["id"]
    other = desk.project("Other")["id"]
    child = desk.ticket(project, wanted="The plan is done.")["id"]
    assert desk.view(child)["routing"]["difficulty"] == "hard"
    with desk.store.write() as conn:
        parent = work.add_ticket(conn, project, "Plan", "Plan this", "", "me", False, kind="plan")
        conn.execute("UPDATE tickets SET parent_id = ? WHERE id = ?", (parent, child))
    assert desk.view(child)["routing"]["difficulty"] == "hard"
    with desk.store.write() as conn:
        conn.execute("UPDATE tickets SET state = 'done' WHERE id = ?", (parent,))
    assert desk.view(child)["routing"]["difficulty"] == "normal"
    with desk.store.write() as conn:
        conn.execute("UPDATE tickets SET project_id = ? WHERE id = ?", (other, parent))
    assert desk.view(child)["routing"]["difficulty"] == "hard"
    with desk.store.write() as conn:
        conn.execute("UPDATE tickets SET project_id = ?, kind = 'review' WHERE id = ?", (project, parent))
    assert desk.view(child)["routing"]["difficulty"] == "hard"


def test_fallback_is_within_one_difficulty_and_a_live_conversation_stays_put(desk):
    configure(desk, normal=route("fake", "codex"), hard=route("codex", "fake"))
    tid = desk.ticket(desk.project()["id"])["id"]
    preview = desk.view(tid)["routing"]
    assert preview["difficulty"] == "hard" and preview["pick"]["agent"] == "fake"
    assert "codex" in preview["skipped"][0]
    sid = desk.engine._next_session()
    account(desk)
    with desk.store.write() as conn:
        saved = conn.execute("SELECT routing FROM sessions WHERE id = ?", (sid,)).fetchone()[0]
        assert json.loads(saved) == preview
        conn.execute("UPDATE sessions SET state = 'queued', agent_session_id = 'keep' WHERE id = ?", (sid,))
        conn.execute("UPDATE accounts SET held_until = '2999' WHERE agent = 'fake'")
    assert desk.view(tid)["routing"]["waiting"]
    assert desk.engine._next_session() is None
    with desk.store.write() as conn:
        conn.execute("UPDATE accounts SET held_until = NULL")
    assert desk.engine._next_session() == sid
    with desk.store.read() as conn:
        row = conn.execute("SELECT agent, agent_session_id FROM sessions WHERE id = ?", (sid,)).fetchone()
        assert tuple(row) == ("fake", "keep")


def test_restrictions_premium_and_empty_orders_never_fall_through(desk):
    configure(desk, normal=route("fake", "codex"), hard=route("codex", "fake"))
    account(desk)
    project = desk.project()["id"]
    body = {"project_id": project, "title": "Work", "wanted": "Do this", "start": True}
    assert desk.http.post("/api/tickets", json=body | {"difficulty": "premium"}).status_code == 400
    made = desk.http.post("/api/tickets", json=body | {"difficulty": "normal"}).json()["ticket"]
    assert made["effective_pick"]["agent"] == "fake"
    url = f"/api/tickets/{made['id']}/settings"
    for bad in ({"routing_agent": "fake"}, {"difficulty": "hard", "pick": {"agent": "fake"}},
                {"difficulty": "normal", "routing_agent": "claude"}):
        assert desk.http.post(url, json=bad).status_code == 400
    configure(desk, premium=route("claude", "fake"))
    result = desk.http.post(url, json={"difficulty": "premium", "routing_agent": "claude"}).json()["ticket"]
    assert result["routing"]["waiting"] and desk.engine._next_session() is None
    assert desk.http.post(url, json={"difficulty": None}).json()["ticket"]["effective_pick"]["agent"] == "codex"
    configure(desk, hard=route())
    assert "Hard" in desk.view(made["id"])["routing"]["waiting"]
    assert desk.engine._next_session() is None
    assert desk.http.post(url, json={"pick": {"agent": "fake"}}).json()["ticket"]["difficulty"] is None
    assert desk.engine._next_session()


def test_routing_explanations_survive_a_mapping_change(live):
    configure(live, hard=route("codex", "fake"))
    tid = live.ticket(live.project()["id"], wanted="Ask me a question.")["id"]
    first = live.wait(tid, "needs_owner")["sessions"][0]["turns"][0]["routing"]
    assert first["difficulty"] == "hard" and first["skipped"]
    live.http.post(f"/api/tickets/{tid}/settings", json={"difficulty": "simple"}).raise_for_status()
    assert live.view(tid)["routing"]["difficulty"] == "simple"
    live.http.post(f"/api/tickets/{tid}/comments", json={"body": "Go ahead."}).raise_for_status()
    a, b = live.wait(tid, "done")["sessions"][0]["turns"]
    assert a["routing"] == first and b["routing"]["difficulty"] == "simple"
    assert b["model_seen"] == "fake"
    report = live.http.get("/api/routing-report?filter=all").json()
    assert report["total"]["tickets"] == report["total"]["done"] == 1
    assert report["total"]["retried"] == 0
    assert report["items"][0]["difficulty"] == "Hard"
    assert report["decisions"]["workflow"] == {"count": 1, "known": 1}


def test_upgrade_keeps_open_conversations_on_their_account(desk):
    ticket = desk.ticket(desk.project()["id"])
    sid = desk.engine._next_session()
    account(desk)
    with desk.store.write() as conn:
        conn.execute("UPDATE meta SET value = ? WHERE key = 'settings'", (json.dumps({"default_pick": None}),))
        conn.execute("UPDATE sessions SET state = 'queued', routing_request = NULL, routing = NULL")
        conn.execute("UPDATE accounts SET held_until = '2999' WHERE agent = 'fake'")
    desk.engine.prepare()
    assert desk.view(ticket["id"])["routing"]["waiting"]
    assert desk.engine._next_session() is None
    with desk.store.write() as conn:
        conn.execute("UPDATE accounts SET held_until = NULL")
    assert desk.engine._next_session() == sid
    assert desk.view(ticket["id"])["sessions"][0]["agent"] == "fake"


@pytest.mark.parametrize("mode", ["order", "allowance"])
def test_known_incompatible_catalogue_skips_provider_but_missing_data_is_inconclusive(desk, mode):
    aid = account(desk, "claude")
    directory = desk.engine.accounts_dir / str(aid) / "cache" / "model-catalog"
    directory.mkdir(parents=True)
    catalogue = directory / "account-cc.json"

    def publish(name):
        catalogue.write_text(json.dumps({"catalog": {"surface": "cc", "config": {"models": [{"id": name}]}}}))
        desk.engine.refresh_models()

    publish("claude-available-9")
    hard = route("claude", "fake") | {"mode": mode}
    hard["mappings"]["claude"]["model"] = "claude-available-9"
    configure(desk, hard=hard)
    tid = desk.ticket(desk.project()["id"])["id"]
    assert desk.view(tid)["effective_pick"]["agent"] == "claude"
    publish("claude-other-9")
    assert desk.view(tid)["effective_pick"]["agent"] == "fake"
    catalogue.unlink()
    desk.engine.refresh_models()
    assert desk.view(tid)["effective_pick"]["agent"] == "claude"


def test_automatic_work_and_review_override(desk):
    with desk.store.read() as conn:
        config = settings.read(conn)
        review = {"agent": "fake", "model": "fake", "level": None}
        for kind in ("idea", "plan", "review", "other", "ship"):
            ticket = dict(kind=kind, parent_id=None, agent=None, difficulty=None, routing_agent=None)
            decision = routing.resolve(desk.engine, conn, ticket, config, now())
            assert decision.public["difficulty"] == "hard"
        ticket["kind"] = "review"
        config["review_pick"] = review
        assert routing.resolve(desk.engine, conn, ticket, config, now()).public["pick"] == review
        ticket["difficulty"] = "simple"
        assert routing.resolve(desk.engine, conn, ticket, config, now()).public["difficulty"] == "simple"


def test_clearing_a_restricted_mapping_stops_the_next_turn_until_restored(desk):
    configure(desk, premium=route("fake"))
    ticket = desk.ticket(desk.project()["id"])
    url = f"/api/tickets/{ticket['id']}/settings"
    desk.http.post(url, json={"difficulty": "premium", "routing_agent": "fake"}).raise_for_status()
    sid = desk.engine._next_session()
    with desk.store.write() as conn:
        conn.execute("UPDATE sessions SET state = 'queued' WHERE id = ?", (sid,))
    configure(desk, premium=route())
    assert "mapping" in desk.view(ticket["id"])["routing"]["waiting"]
    assert desk.engine._next_session() is None
    configure(desk, premium=route("fake") | {"order": []})
    assert desk.engine._next_session() == sid


def test_runtime_refusal_and_a_changed_order_are_used_at_dispatch(desk, monkeypatch):
    account(desk)
    configure(desk, hard=route("codex", "fake"))
    tid = desk.ticket(desk.project()["id"])["id"]
    monkeypatch.setattr(desk.engine.agents, "refusal", lambda name: "Runtime offline." if name == "codex" else None)
    result = desk.view(tid)["routing"]
    assert result["pick"]["agent"] == "fake" and "Runtime offline." in result["skipped"][0]
    sid = desk.engine._next_session()
    with desk.store.write() as conn:
        conn.execute("UPDATE sessions SET state = 'queued', agent_session_id = 'old' WHERE id = ?", (sid,))
    monkeypatch.setattr(desk.engine.agents, "refusal", lambda _: None)
    configure(desk, hard=route("codex"))
    assert desk.view(tid)["effective_pick"]["agent"] == "codex"
    assert desk.engine._next_session() == sid
    with desk.store.read() as conn:
        session = conn.execute("SELECT agent, agent_session_id FROM sessions WHERE id = ?", (sid,)).fetchone()
        assert tuple(session) == ("codex", None)


def test_the_console_saves_one_difficulty_without_overwriting_another_edit(desk):
    before = desk.http.get("/api/settings").json()["settings"]["model_routing"]
    url = "/api/settings/model-routing/"
    hard = {"expected": before["hard"], "route": route("codex", "fake")}
    normal = {"expected": before["normal"], "route": route("fake", "codex")}
    assert desk.http.put(url + "hard", json=hard).is_success
    result = desk.http.put(url + "normal", json=normal).json()["settings"]["model_routing"]
    assert result == before | {"hard": hard["route"], "normal": normal["route"]}
    stale = desk.http.put(url + "hard", json=hard | {"route": route()})
    assert stale.status_code == 409
    assert desk.http.put(url + "simple", json={"expected": before["simple"], "route": {}}).status_code == 400
    assert desk.http.put(url + "other", json=normal).status_code == 400
    assert desk.http.get("/api/settings").json()["settings"]["model_routing"] == result


def test_mode_only_edits_participate_in_route_conflicts(desk):
    url = "/api/settings/model-routing/hard"
    old = desk.http.get("/api/settings").json()["settings"]["model_routing"]["hard"]
    changed = old | {"mode": "allowance"}
    assert desk.http.put(url, json={"expected": old, "route": changed}).is_success
    assert desk.http.put(url, json={"expected": old, "route": route("codex")}).status_code == 409
    revert = desk.http.put(url, json={"expected": changed, "route": old | {"mode": "order"}})
    assert revert.json()["settings"]["model_routing"]["hard"] == old


def test_mode_explains_selection_even_when_only_one_provider_is_eligible(desk):
    hard = route("codex", "fake")
    configure(desk, hard=hard)
    tid = desk.ticket(desk.project()["id"])["id"]
    assert "saved order" in desk.view(tid)["routing"]["reason"].lower()
    configure(desk, hard=hard | {"mode": "allowance"})
    preview = desk.view(tid)["routing"]
    assert "allowance" in preview["reason"].lower() and "only eligible" in preview["reason"]
    assert preview["pick"]["agent"] == "fake" and "codex" in preview["skipped"][0]
    assert preview["provider_fallback"] is True
    configure(desk, hard=route("fake", "codex") | {"mode": "allowance"})
    preview = desk.view(tid)["routing"]
    assert preview["skipped"] and preview["provider_fallback"] is False


def reading(desk, aid, short, weekly):
    windows = [
        {"window": name, "remaining": left, "resets_at": "2099-01-01T00:00:00Z"}
        for name, left in (("five_hour", short), ("seven_day", weekly))
        if left is not None
    ]
    desk.engine.allowance.record(aid, windows, now())


def test_allowance_compares_limiting_windows_and_keeps_the_dispatch_decision(desk):
    claude = account(desk, "claude", "subscription")
    codex = account(desk, "codex", "subscription")
    hard = route("claude", "codex") | {"mode": "allowance"}
    hard["mappings"]["codex"].update(model="gpt-5.5", level="high")
    configure(desk, hard=hard)
    reading(desk, claude, 80, 12)
    reading(desk, codex, 45, 60)
    tid = desk.ticket(desk.project()["id"])["id"]
    preview = desk.view(tid)["routing"]
    assert preview["pick"] == hard["mappings"]["codex"]
    assert preview["provider_fallback"] is False
    assert all(word in preview["reason"] for word in ("allowance", "Claude Code", "12%", "Codex", "45%"))
    sid = desk.engine._next_session()
    reading(desk, claude, 95, 90)
    reading(desk, codex, 0, 10)
    with desk.store.write() as conn:
        row = conn.execute("SELECT routing, account_id FROM sessions WHERE id = ?", (sid,)).fetchone()
        assert json.loads(row["routing"]) == preview and row["account_id"] == codex
        conn.execute("UPDATE sessions SET state = 'queued' WHERE id = ?", (sid,))
    assert desk.view(tid)["effective_pick"] == preview["pick"]
    configure(desk, hard=hard | {"mode": "order"})
    assert desk.engine._next_session() == sid
    with desk.store.read() as conn:
        assert conn.execute("SELECT account_id FROM sessions WHERE id = ?", (sid,)).fetchone()[0] == codex


def test_incomplete_allowances_and_ties_use_the_order_of_this_difficulty(desk):
    claude = account(desk, "claude", "subscription")
    codex = account(desk, "codex", "subscription")
    configure(
        desk,
        hard=route("claude", "codex") | {"mode": "allowance"},
        normal=route("codex", "claude") | {"mode": "allowance"},
    )
    tid = desk.ticket(desk.project()["id"])["id"]
    reading(desk, codex, 70, 80)
    for short in (None, 5):
        reading(desk, claude, short, None)
        preview = desk.view(tid)["routing"]
        assert preview["pick"]["agent"] == "claude"
        assert all(word in preview["reason"] for word in ("saved order", "Claude Code", "unavailable"))
    reading(desk, claude, 95, 70)
    preview = desk.view(tid)["routing"]
    assert preview["pick"]["agent"] == "claude" and "tie" in preview["reason"]
    desk.http.post(f"/api/tickets/{tid}/settings", json={"difficulty": "normal"}).raise_for_status()
    assert desk.view(tid)["effective_pick"]["agent"] == "codex"
    reading(desk, claude, 95, 90)
    assert desk.view(tid)["effective_pick"]["agent"] == "claude"
    configure(desk, normal=route("codex", "claude"))
    assert desk.view(tid)["effective_pick"]["agent"] == "codex"


def test_allowance_compares_only_the_account_that_would_run_and_never_creates_holds(desk):
    first = account(desk, "claude", "subscription")
    second = account(desk, "claude", "subscription")
    codex = account(desk, "codex", "subscription")
    configure(desk, hard=route("claude", "codex") | {"mode": "allowance"})
    reading(desk, first, 0, 90)
    reading(desk, second, 90, 90)
    reading(desk, codex, 50, 50)
    tid = desk.ticket(desk.project()["id"])["id"]
    preview = desk.view(tid)["routing"]
    assert preview["pick"]["agent"] == "codex" and "0%" in preview["reason"] and not preview["skipped"]
    with desk.store.write() as conn:
        conn.execute("UPDATE accounts SET held_until = '2999' WHERE id = ?", (first,))
    assert desk.view(tid)["effective_pick"]["agent"] == "claude"
    with desk.store.write() as conn:
        conn.execute("UPDATE accounts SET held_until = '2999' WHERE id = ?", (second,))
    preview = desk.view(tid)["routing"]
    assert preview["pick"]["agent"] == "codex" and "claude" in preview["skipped"][0]


def test_daily_window_is_not_compared_as_a_five_hour_or_weekly_limit(desk, monkeypatch):
    claude = account(desk, "claude", "subscription")
    codex = account(desk, "codex", "subscription")
    configure(desk, hard=route("claude", "codex") | {"mode": "allowance"})
    adapter = desk.engine.adapters["claude"]
    monkeypatch.setattr(adapter, "allowance_windows", {"daily": "Daily limit"}, raising=False)
    desk.engine.allowance.record(claude, [
        {"window": "daily", "remaining": 1, "resets_at": "2099-01-02T00:00:00Z"}
    ], now(), adapter=adapter)
    reading(desk, codex, 99, 99)
    tid = desk.ticket(desk.project()["id"])["id"]
    preview = desk.view(tid)["routing"]
    assert preview["pick"]["agent"] == "claude"
    assert "Used saved order" in preview["reason"]


def test_api_key_with_unknown_allowance_keeps_saved_order(desk):
    account(desk, "codex")
    reading(desk, account(desk, "claude", "subscription"), 90, 90)
    configure(desk, hard=route("codex", "claude") | {"mode": "allowance"})
    preview = desk.ticket(desk.project()["id"])["routing"]
    assert preview["pick"]["agent"] == "codex" and "Codex" in preview["reason"] and "unavailable" in preview["reason"]


def test_allowance_never_overrides_classifier_owner_choices_or_the_premium_boundary(desk, monkeypatch):
    # Let both subscriptions classify, so the classifier and the implementation can genuinely diverge.
    monkeypatch.setattr(desk.engine.adapters["codex"], "can_classify", lambda kind, model: True)
    reading(desk, account(desk, "claude", "subscription"), 10, 10)
    reading(desk, account(desk, "codex", "subscription"), 90, 90)
    ranked = route("claude", "codex") | {"mode": "allowance"}
    configure(desk, simple=ranked, hard=ranked | {"order": ["claude"]}, premium=ranked)
    with desk.store.read() as conn:
        config = settings.read(conn)
        ticket = dict(kind="ship", parent_id=None, agent=None, difficulty=None, routing_agent=None)

        def decide(**changes):
            return routing.resolve(desk.engine, conn, ticket | changes, config, now()).public

        assert decide()["classification"]["pick"]["agent"] == "claude"
        assert decide(difficulty="simple")["pick"]["agent"] == "codex"
        assert decide(difficulty="simple", routing_agent="claude")["pick"]["agent"] == "claude"
        assert decide(difficulty="hard", routing_agent="codex")["pick"]["agent"] == "codex"
        assert decide(kind="plan")["pick"]["agent"] == "claude"
        assert decide(difficulty="premium")["pick"]["agent"] == "codex"
        exact = {"agent": "claude", "model": "opus", "level": "high"}
        assert decide(**exact)["pick"] == exact
        config["review_pick"] = exact
        assert decide(kind="review")["pick"] == exact


def test_a_parked_conversation_still_needs_its_account(desk):
    from factory import accounts
    from factory.auth import Refused

    aid = account(desk)
    configure(desk, hard=route("codex"))
    desk.ticket(desk.project()["id"])
    sid = desk.engine._next_session()
    with desk.store.write() as conn:
        conn.execute("UPDATE sessions SET state = 'parked' WHERE id = ?", (sid,))
    with pytest.raises(Refused, match="session is using this account"):
        accounts.remove(desk.engine, aid)
