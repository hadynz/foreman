"""Picks: an agent, a model and a reasoning level, chosen together and checked against what the agent offers."""

import time

import pytest

from factory import picks
from factory.agents.base import Account, TurnSpec
from factory.agents.claude_code import ClaudeCode
from factory.agents.codex import Codex
from factory.agents.fake import FakeAgent
from factory.auth import Refused

ADAPTERS = {"claude": ClaudeCode(), "codex": Codex(), "fake": FakeAgent()}


def refused(pick: object) -> str:
    with pytest.raises(Refused) as refusal:
        picks.checked(pick, ADAPTERS)
    assert (refusal.value.code, refusal.value.status) == ("bad_pick", 400)
    return refusal.value.message


def test_a_pick_names_an_agent_and_at_most_a_model_and_a_level_it_offers():
    assert picks.checked(None, ADAPTERS) is None
    assert picks.checked({"agent": "claude"}, ADAPTERS) == {"agent": "claude", "model": None, "level": None}
    whole = {"agent": "claude", "model": "opus", "level": "xhigh"}
    assert picks.checked(whole, ADAPTERS) == whole
    # An agent that cannot list its models takes any model's name.
    free = {"agent": "codex", "model": "gpt-5.5-codex", "level": "high"}
    assert picks.checked(free, ADAPTERS) == free
    assert picks.checked({"agent": "fake", "model": "", "level": None}, ADAPTERS)["model"] is None


def test_a_pick_the_agent_does_not_offer_is_refused_naming_the_argument_and_what_is_offered():
    assert "`pick` must be null or an object" in refused("claude")
    assert "`agent` must be one of: claude, codex, fake. Got 'gemini'" in refused({"agent": "gemini"})
    assert "`agent` must be one of" in refused({"model": "opus"})
    assert "`model` must be one of: fable, opus, sonnet, haiku" in refused({"agent": "claude", "model": "gpt-5.5"})
    assert "`level` must be one of: low, medium, high, xhigh, max" in refused({"agent": "claude", "level": "minimal"})
    assert "`level` must be one of: minimal, low, medium, high, xhigh" in refused({"agent": "codex", "level": "max"})
    assert "`level` must be null: Fake agent has no reasoning levels" in refused({"agent": "fake", "level": "high"})
    assert "`model` must be a model's name" in refused({"agent": "codex", "model": "--config evil"})
    assert "`model` must be text or null" in refused({"agent": "codex", "model": 5})


def test_explicit_difficulty_requires_an_order_or_a_mapping_for_the_requested_agent():
    mapped = {"agent": "claude", "model": None, "level": None}
    config = {"model_routing": {
        "simple": {"order": [], "mappings": {}},
        "normal": {"order": [], "mappings": {"claude": mapped}},
        "hard": {"order": ["claude"], "mappings": {"claude": mapped}},
        "premium": {"order": [], "mappings": {}},
    }}
    for difficulty, agent in [(None, None), ("hard", None), ("normal", "claude")]:
        assert picks.check_request(difficulty, agent, config) is None
    with pytest.raises(Refused, match="codex.*hard mapping"):
        picks.check_request("hard", "codex", config)
    for difficulty, agent in [
        ("easy", None), (None, "claude"), ("normal", None), ("premium", None), ("hard", []),
    ]:
        with pytest.raises(Refused, match="difficulty|mapping|order"):
            picks.check_request(difficulty, agent, config)


def test_each_agent_program_is_given_the_level_in_its_own_way(tmp_path):
    turn = {"model": "opus", "level": "high", "agent_session_id": "abc-123"}
    claude = ClaudeCode().argv(TurnSpec("Go.", tmp_path, {}, Account(1, "claude", "Mine", "api_key"), **turn))
    codex = Codex().argv(TurnSpec("Go.", tmp_path, {}, Account(2, "codex", "Mine", "api_key"), **turn))
    plain = Codex().argv(TurnSpec("Go.", tmp_path, {}, Account(2, "codex", "Mine", "api_key")))

    assert claude[-6:] == ["--resume", "abc-123", "--model", "opus", "--effort", "high"]
    assert codex[7:] == ["-m", "opus", "-c", 'model_reasoning_effort="high"', "resume", "abc-123", "--", "Go."]
    assert "-c" not in plain and "-m" not in plain  # nothing chosen: the program's own defaults


def test_the_console_is_told_what_each_agent_offers(desk):
    agents = {a["name"]: a for a in desk.http.get("/api/meta").json()["agents"]}

    assert not agents["claude"]["any_model"]
    assert all(m["id"].startswith("claude-") for m in agents["claude"]["models"])
    assert agents["claude"]["source"] == "bundled"
    assert agents["claude"]["other_levels"]["haiku"] == []
    assert agents["claude"]["levels"] == ["low", "medium", "high", "xhigh", "max"]
    models = {m["id"]: m for m in agents["codex"]["models"]}
    assert agents["codex"]["any_model"] and models["gpt-6.3-astra"]["default_level"] == "low"
    assert "ultra" in models["gpt-6.3-astra"]["levels"]
    assert "claude-opus-5-5" in {m["id"] for m in agents["claude"]["models"]}
    pick = {"agent": "codex", "model": "gpt-6.3-astra", "level": "ultra"}
    assert picks.checked(pick, ADAPTERS) == pick
    from factory import intake

    assert "level:ultra" in intake.every_label(ADAPTERS)
    assert intake._pick_part("level:ultra", ADAPTERS) == "level"
    assert "ultra" in refused(pick | {"model": "gpt-6-luna"})
    assert "must be null" in refused({"agent": "claude", "model": "claude-haiku-4-5", "level": "low"})
    assert agents["fake"] == {
        "name": "fake",
        "label": "Fake agent",
        "models": [{"id": "fake", "label": "Fake"}],
        "any_model": False,
        "levels": [],
        "accounts": 1,  # a picker offers only agents with an account
    }
    assert agents["claude"]["accounts"] == agents["codex"]["accounts"] == 0
    assert desk.http.get("/api/settings").json()["agents"] == list(agents.values())


def test_a_tickets_own_pick_is_what_its_session_runs_with_on_every_turn(live):
    project = live.project()
    live.fake.levels = ["low", "high"]  # the fake agent has no levels of its own to pass on
    pick = {"agent": "fake", "model": "fake", "level": "high"}
    body = {"project_id": project["id"], "title": "Picked", "wanted": "Ask me a question first.", "start": True}

    bad = live.http.post("/api/tickets", json=body | {"pick": pick | {"level": "max"}})
    assert bad.status_code == 400 and bad.json()["error"]["code"] == "bad_pick"
    assert "`level` must be one of: low, high" in bad.json()["error"]["message"]

    made = live.http.post("/api/tickets", json=body | {"pick": pick}).json()["ticket"]
    assert made["pick"] == pick and "agent" not in made and "model" not in made
    asked = live.wait(made["id"], "needs_owner")
    live.http.post(f"/api/tickets/{made['id']}/comments", json={"body": "Go ahead."})
    done = live.wait(made["id"], "done")

    first, second = live.fake.turns
    assert (first.model, first.level) == ("fake", "high") == (second.model, second.level)
    assert [(s["model"], s["level"]) for s in done["sessions"]] == [("fake", "high")] and asked["pick"] == pick
    [listed] = live.http.get("/api/sessions").json()["sessions"]
    assert (listed["model"], listed["level"]) == ("fake", "high")


def test_a_ticket_uses_the_current_hard_route_after_its_exact_pick_is_cleared(live):
    project = live.project()

    def settings(**changes) -> dict:
        return live.http.post("/api/settings", json=changes)

    assert settings(default_pick={"agent": "fake"}).json()["error"]["code"] == "no_such_setting"
    routing = live.http.get("/api/settings").json()["settings"]["model_routing"]
    # Codex has no account here, so a standalone ticket waits.
    codex = {"agent": "codex", "model": "gpt-5.5", "level": "low"}
    routing["hard"] = {"order": ["codex"], "mappings": {"codex": codex}}
    assert settings(model_routing=routing).json()["settings"]["model_routing"] == routing
    ticket = live.ticket(project["id"], start=False)
    assert ticket["pick"] is None

    own = live.http.post(f"/api/tickets/{ticket['id']}/settings", json={"pick": {"agent": "fake"}})
    assert own.json()["ticket"]["pick"] == {"agent": "fake", "model": None, "level": None}
    bad = live.http.post(f"/api/tickets/{ticket['id']}/settings", json={"pick": {"agent": "fake", "model": "opus"}})
    assert bad.json()["error"]["code"] == "bad_pick"
    assert "`model` must be one of: fake" in bad.json()["error"]["message"]
    cleared = live.http.post(f"/api/tickets/{ticket['id']}/settings", json={"pick": None})
    assert cleared.json()["ticket"]["pick"] is None

    live.http.post(f"/api/tickets/{ticket['id']}/start")
    waiting = live.view(ticket["id"])
    assert (waiting["state"], waiting["sessions"]) == ("ready", [])
    assert waiting["routing"]["waiting"]

    fake = {"agent": "fake", "model": "fake", "level": None}
    routing["hard"] = {"order": ["fake"], "mappings": {"fake": fake}}
    settings(model_routing=routing).raise_for_status()
    done = live.wait(ticket["id"], "done")
    assert done["pick"] is None and [(s["agent"], s["model"]) for s in done["sessions"]] == [("fake", "fake")]
    assert live.http.get("/api/settings").json()["history"][0]["name"] == "model_routing"


def test_a_changed_level_is_used_on_answer_and_history_is_per_turn(live):
    live.fake.levels = ["low", "high"]
    pick = {"agent": "fake", "model": "fake", "level": "low"}
    made = live.http.post("/api/tickets", json={
        "project_id": live.project()["id"], "title": "Question", "wanted": "Ask me a question.",
        "start": True, "pick": pick,
    }).json()["ticket"]
    tid = made["id"]
    live.wait(tid, "needs_owner")
    url = f"/api/tickets/{tid}"
    live.http.post(url + "/settings", json={"pick": pick | {"level": "high"}}).raise_for_status()
    live.http.post(url + "/comments", json={"body": "Yes, continue."}).raise_for_status()
    result = live.wait(tid, "done")
    assert [t.level for t in live.fake.turns] == ["low", "high"]
    [session] = result["sessions"]
    assert [t["level"] for t in session["turns"]] == ["low", "high"]
    assert session["turns"][1]["reply"] == "Yes, continue."
    assert session["turns"][0]["model_seen"] == "fake"
    assert result["effective_pick"]["level"] == "high"
    events = live.http.get(f"/api/sessions/{session['id']}/events").json()
    assert events["turns"] == session["turns"]
    assert {e["turn_id"] for e in events["events"]} == {t["id"] for t in events["turns"]}


def test_provider_switch_waits_for_valid_account_and_keeps_the_branch_and_answer(live):
    from factory.agents.fake import steps
    from factory.store import now

    other = FakeAgent(steps("test -f pending.txt", "factory ask 'Review this?'"))
    other.name = "other"
    live.engine.adapters["other"] = other
    live.fake.script = steps("echo unfinished > pending.txt", "factory ask 'Ready?'")
    tid = live.ticket(live.project()["id"])["id"]
    first = live.wait(tid, "needs_owner")["sessions"][0]
    url = f"/api/tickets/{tid}"
    live.http.post(url + "/settings", json={"pick": {"agent": "other"}}).raise_for_status()
    live.http.post(url + "/comments", json={"body": "Keep the file."}).raise_for_status()
    time.sleep(0.35)
    assert len(live.fake.turns) == 1 and not other.turns
    with live.engine.store.write() as conn:
        conn.execute("INSERT INTO accounts (agent, label, kind, last_check_at, last_check_ok, created_at) "
                     "VALUES ('other', 'Other', 'none', ?, 1, ?)", (now(), now()))
    live.engine.poke()
    [session] = live.wait(tid, "needs_owner")["sessions"]
    assert session["branch"] == first["branch"] and session["question"] == "Review this?"
    [turn] = other.turns
    assert turn.agent_session_id is None and turn.workdir == live.fake.turns[0].workdir
    assert "Keep the file." in turn.message and "factory ticket show" in turn.message
    assert [t["agent"] for t in session["turns"]] == ["fake", "other"]
