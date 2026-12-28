"""Durable model routing, including first use and upgrades from a single default."""

import json

import pytest

from factory import providers, settings
from factory.auth import Refused
from factory.store import now

ORDINARY = ("simple", "normal", "hard")
EMPTY = {"order": [], "mappings": {}}


def routes():
    return {difficulty: {"order": [], "mappings": {}} for difficulty in (*ORDINARY, "premium")}


def account(conn, agent, checked=True):
    conn.execute(
        "INSERT INTO accounts (agent, label, kind, last_check_ok, created_at) VALUES (?, ?, 'api_key', ?, ?)",
        (agent, agent, checked, now()),
    )


def legacy(conn, default):
    previous = {"default_pick": default, "review_pick": {"agent": "codex", "model": None, "level": "low"}}
    conn.execute("INSERT INTO meta (key, value) VALUES ('settings', ?)", (json.dumps(previous),))
    return previous


def test_upgrade_preserves_exact_default_and_review_even_if_model_is_no_longer_listed(store):
    adapters = providers.adapters()
    old = {"agent": "claude", "model": "claude-previous", "level": "high"}
    with store.write() as conn:
        previous = legacy(conn, old)
        settings.change(conn, {"slots": 2}, "Owner", adapters, set())
        settings.seed_routing(conn, adapters)
        saved = settings.read(conn)
        assert "default_pick" not in saved
        assert saved["review_pick"] == previous["review_pick"] and saved["slots"] == 2
        routing = saved["model_routing"]
        for difficulty in ORDINARY:
            assert routing[difficulty] == {"order": ["claude"], "mappings": {"claude": old}}
        assert routing["premium"] == EMPTY
        routing["normal"]["mappings"]["claude"]["model"] = "opus"
        routing["simple"] = EMPTY
        settings.change(conn, {"model_routing": routing}, "Owner", adapters, set())
    with store.write() as conn:
        account(conn, "codex")
        settings.seed_routing(conn, adapters)
        saved = settings.read(conn)["model_routing"]
        assert saved == routing and saved["hard"]["mappings"]["claude"] == old
        assert saved["simple"] == EMPTY and saved["premium"] == EMPTY


def test_any_agent_seeds_checked_providers_once_in_registration_order(store):
    adapters = providers.adapters()
    with store.write() as conn:
        legacy(conn, None)
        for agent in ("codex", "claude", "codex", "fake", "missing"):
            account(conn, agent)
        settings.seed_routing(conn, adapters)
        routing = settings.read(conn)["model_routing"]
        for difficulty in ORDINARY:
            assert routing[difficulty] == {
                "order": ["claude", "codex"],
                "mappings": {name: {"agent": name, "model": None, "level": None} for name in ("claude", "codex")},
            }
        assert routing["premium"] == EMPTY


def test_first_checked_account_after_an_unrelated_settings_change_fills_only_ordinary_routes(store):
    adapters = providers.adapters()
    with store.write() as conn:
        account(conn, "codex", checked=False)
        settings.seed_routing(conn, adapters)
        settings.change(conn, {"slots": 2}, "Owner", adapters, set())
        assert settings.read(conn)["model_routing"] == routes()
        account(conn, "claude")
        settings.seed_routing(conn, adapters)
        conn.execute("UPDATE accounts SET last_check_ok = 1")
        settings.seed_routing(conn, adapters)
        routing = settings.read(conn)["model_routing"]
        assert all(routing[d]["order"] == ["claude"] for d in ORDINARY)
        assert routing["premium"] == EMPTY
        settings.change(conn, {"model_routing": routes()}, "Owner", adapters, set())
        settings.seed_routing(conn, adapters)
        assert settings.read(conn)["model_routing"] == routes()


def test_an_explicit_empty_table_before_any_account_stays_empty(store):
    adapters = providers.adapters()
    with store.write() as conn:
        settings.change(conn, {"model_routing": routes()}, "Owner", adapters, set())
        account(conn, "claude")
        settings.seed_routing(conn, adapters)
        assert settings.read(conn)["model_routing"] == routes()


def test_mapping_outside_order_is_preserved_and_normalized(store):
    with store.write() as conn:
        routing = routes()
        routing["normal"] = {"order": [], "mappings": {"codex": {"agent": "codex"}}}
        settings.change(conn, {"model_routing": routing}, "Owner", providers.adapters(), set())
        saved = settings.read(conn)["model_routing"]
        assert saved["normal"] == {
            "order": [],
            "mappings": {"codex": {"agent": "codex", "model": None, "level": None}},
        }
        assert settings.history(conn)[0]["to"] == saved


def test_allowance_is_opt_in_per_difficulty_and_saved_order_keeps_legacy_shape(store):
    adapters = providers.adapters()
    with store.write() as conn:
        routing = routes()
        routing["hard"]["mode"] = "allowance"
        routing["normal"]["mode"] = "order"
        changed = settings.change(conn, {"model_routing": routing}, "Owner", adapters, set())
        expected = routes() | {"hard": EMPTY | {"mode": "allowance"}}
        assert changed["model_routing"] == expected
        assert settings.history(conn)[0]["to"] == expected
    with store.write() as conn:
        settings.seed_routing(conn, adapters)
        assert settings.read(conn)["model_routing"] == expected
        routing["hard"]["mode"] = "order"
        settings.change(conn, {"model_routing": routing}, "Owner", adapters, set())
        stored = conn.execute("SELECT value FROM meta WHERE key = 'settings'").fetchone()[0]
        assert json.loads(stored)["model_routing"] == routes()


@pytest.mark.parametrize("invalid", [
    None,
    {},
    routes() | {"unknown": EMPTY},
    routes() | {"hard": None},
    routes() | {"hard": EMPTY | {"mode": None}},
    routes() | {"hard": EMPTY | {"mode": "random"}},
    routes() | {"hard": EMPTY | {"mode": []}},
    routes() | {"hard": EMPTY | {"mode": "allowance", "unknown": True}},
    routes() | {"hard": {"order": [], "mappings": []}},
    routes() | {"hard": {"order": "codex", "mappings": {}}},
    routes() | {"hard": {"order": [{}], "mappings": {}}},
    routes() | {"hard": {"order": ["claude"], "mappings": {}}},
    routes() | {"hard": {"order": ["codex", "codex"], "mappings": {"codex": {"agent": "codex"}}}},
    routes() | {"hard": {"order": [], "mappings": {"codex": {"agent": "claude"}}}},
    routes() | {"hard": {"order": [], "mappings": {"codex": None}}},
    routes() | {"hard": {"order": [], "mappings": {"fake": {"agent": "fake"}}}},
    routes() | {"hard": {"order": [], "mappings": {"claude": {"agent": "claude", "model": "bad"}}}},
    routes() | {"hard": {"order": [], "mappings": {"claude": {"agent": "claude", "model": "haiku", "level": "low"}}}},
])
def test_invalid_routing_is_refused(store, invalid):
    with store.write() as conn, pytest.raises(Refused) as error:
        settings.change(conn, {"model_routing": invalid}, "Owner", providers.adapters(), set())
    assert error.value.code in {"bad_routing", "bad_pick"}
