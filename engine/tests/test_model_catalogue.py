"""The models the checked accounts' agent programs actually list, without their private data."""

import json

import pytest

from factory import accounts, intake, picks, settings
from factory.auth import Refused
from factory.store import now


def account(desk, agent, checked=True):
    with desk.store.write() as conn:
        aid = conn.execute(
            "INSERT INTO accounts (agent, label, kind, last_check_ok, created_at) VALUES (?, ?, 'api_key', ?, ?)",
            (agent, agent, checked, now()),
        ).lastrowid
    folder = desk.engine.accounts_dir / str(aid)
    folder.mkdir(parents=True)
    return folder


def offer(desk, agent, path="meta"):
    data = desk.http.get("/api/" + path).json()
    return next(a for a in data["agents"] if a["name"] == agent)


def test_claude_catalogue_follows_checked_accounts_and_validates_effort(desk):
    folder = account(desk, "claude")
    directory = folder / "cache" / "model-catalog"
    directory.mkdir(parents=True)
    model = {
        "id": "claude-opus-9-1",
        "name": "Opus 9.1",
        "description": "private text",
        "thinking": {"effort_options": [{"id": "medium", "admin_default": True}, {"id": "high"}, {"id": "special"}]},
    }
    catalog = {"catalog": {"surface": "cc", "config": {"models": [model, model, {"id": "opus"}]}}}
    (directory / "user-cc.json").write_text(json.dumps(catalog))
    (directory / "user-cc.badges.json").write_text('{"bad": true}')
    data = offer(desk, "claude")
    assert data["source"] == "account"
    assert data["models"] == [
        {
            "id": "claude-opus-9-1",
            "label": "Opus 9.1",
            "levels": ["medium", "high", "special"],
            "default_level": "medium",
        }
    ]
    assert data == offer(desk, "claude", "settings")
    assert "private text" not in json.dumps(data)
    pick = {"agent": "claude", "model": model["id"], "level": "high"}
    assert picks.checked(pick, desk.engine.adapters) == pick
    with pytest.raises(Refused, match="medium, high"):
        picks.checked(pick | {"level": "low"}, desk.engine.adapters)
    # Account-specific suggestions aren't broadcast to repositories as default labels.
    assert "level:special" not in intake.every_label(desk.engine.adapters)
    assert "model:claude-opus-9-1" not in intake.every_label(desk.engine.adapters)
    assert picks.checked(pick | {"model": "opus"}, desk.engine.adapters)["model"] == "opus"
    accounts.remove(desk.engine, int(folder.name))
    assert offer(desk, "claude")["source"] == "bundled"


def test_codex_cache_refreshes_and_rejects_private_or_invalid_fields(desk):
    path = account(desk, "codex") / "models_cache.json"
    model = {
        "slug": "gpt-9-demo",
        "display_name": "GPT-9 Demo",
        "visibility": "list",
        "default_reasoning_level": "high",
        "base_instructions": "private data",
        "supported_reasoning_levels": [{"effort": "high"}, {"effort": "ultra"}, {"effort": 'bad"'}],
    }
    path.write_text(
        json.dumps(
            {"models": [model, model | {"slug": "hidden", "visibility": "hide"}, model | {"slug": "--bad"}, None]}
        )
    )
    data = offer(desk, "codex")
    assert data["models"] == [
        {"id": "gpt-9-demo", "label": "GPT-9 Demo", "levels": ["high", "ultra"], "default_level": "high"}
    ]
    assert "private data" not in json.dumps(data)
    assert (
        picks.checked({"agent": "codex", "model": "gpt-9-demo", "level": "ultra"}, desk.engine.adapters)["level"]
        == "ultra"
    )
    path.write_text('{"models": [')
    assert offer(desk, "codex")["source"] == "bundled"
    path.unlink()
    secret = path.parent / "other.json"
    secret.write_text(json.dumps({"models": [model]}))
    path.symlink_to(secret)
    assert offer(desk, "codex")["source"] == "bundled"


def test_unchecked_and_symlinked_catalogues_are_ignored(desk):
    folder = account(desk, "claude", checked=False)
    directory = folder / "cache" / "model-catalog"
    directory.mkdir(parents=True)
    (directory / "user-cc.json").write_text(
        json.dumps({"catalog": {"surface": "cc", "config": {"models": [{"id": "claude-demo-9", "name": "Demo 9"}]}}})
    )
    other = account(desk, "claude")
    (other / "cache").symlink_to(folder / "cache")
    assert offer(desk, "claude")["source"] == "bundled"


def test_new_session_prefers_an_available_account_that_lists_the_selected_model(desk):
    account(desk, "codex")
    supported = account(desk, "codex")
    (supported / "models_cache.json").write_text(
        json.dumps(
            {
                "models": [{"slug": "gpt-9", "visibility": "list", "supported_reasoning_levels": [{"effort": "high"}]}],
            }
        )
    )
    offer(desk, "codex")
    ticket = desk.ticket(desk.project()["id"])
    desk.http.post(
        f"/api/tickets/{ticket['id']}/settings",
        json={
            "pick": {"agent": "codex", "model": "gpt-9", "level": "high"},
        },
    ).raise_for_status()
    with desk.store.write() as conn:
        session, _ = desk.engine._start_a_ticket(conn, settings.read(conn), now())
        assert conn.execute("SELECT account_id FROM sessions WHERE id = ?", (session,)).fetchone()[0] == int(
            supported.name
        )


def test_removing_an_account_cannot_give_its_folder_to_the_next_one(desk):
    old = account(desk, "codex")
    accounts.remove(desk.engine, int(old.name))
    new = accounts.add(desk.engine, "codex", "Another", "api_key", "example")
    assert desk.engine.account(new).folder != str(old)


def test_levels_are_combined_but_only_attributed_to_the_account_that_offers_them(desk):
    low, high = account(desk, "codex"), account(desk, "codex")
    for directory, level in [(low, "low"), (high, "high")]:
        model = {
            "slug": "gpt-9",
            "visibility": "list",
            "default_reasoning_level": level,
            "supported_reasoning_levels": [{"effort": level}],
        }
        (directory / "models_cache.json").write_text(json.dumps({"models": [model]}))
    [model] = offer(desk, "codex")["models"]
    assert model["levels"] == ["low", "high"]
    assert "default_level" not in model  # the accounts disagree
    catalogue = desk.engine.adapters["codex"].catalogue
    assert catalogue.includes(int(high.name), "gpt-9", "high")
    assert not catalogue.includes(int(low.name), "gpt-9", "high")


def test_missing_reasoning_metadata_preserves_bundled_restrictions(desk):
    folder = account(desk, "claude")
    directory = folder / "cache" / "model-catalog"
    directory.mkdir(parents=True)
    models = [{"id": "claude-haiku-4-5"}, {"id": "claude-opus-4-6", "thinking": {"effort_options": []}}]
    (directory / "test-cc.json").write_text(json.dumps({"catalog": {"surface": "cc", "config": {"models": models}}}))
    visible = offer(desk, "claude")["models"]
    assert [m["levels"] for m in visible] == [[], []]
    for model in models:
        request = {"agent": "claude", "model": model["id"], "level": "high"}
        with pytest.raises(Refused, match="no reasoning levels"):
            picks.checked(request, desk.engine.adapters)
        catalogue = desk.engine.adapters["claude"].catalogue
        assert not catalogue.includes(int(folder.name), model["id"], "high")


def test_updating_models_checks_each_account_and_names_what_is_new(desk, monkeypatch):
    """The owner's way to pick up a model launched since the accounts were last checked."""
    folder = account(desk, "claude")
    with desk.store.write() as conn:  # a signed-in account, not a removed one
        conn.execute("INSERT INTO secrets (name, value, updated_at) VALUES ('account:t', 'x', ?)", (now(),))
        conn.execute("UPDATE accounts SET secret_name = 'account:t' WHERE id = ?", (int(folder.name),))
    directory = folder / "cache" / "model-catalog"
    directory.mkdir(parents=True)

    def write(*names):
        models = [{"id": name, "name": name.replace("claude-", "").title()} for name in names]
        catalog = {"catalog": {"surface": "cc", "config": {"models": models}}}
        (directory / "user-cc.json").write_text(json.dumps(catalog))

    write("claude-opus-9-1")
    assert [m["id"] for m in offer(desk, "claude")["models"]] == ["claude-opus-9-1"]
    asked = []

    async def check(engine, account_id):  # a real check runs the program, which writes its list again
        asked.append(account_id)
        write("claude-opus-9-1", "claude-opus-9-2")
        with engine.store.write() as conn:
            conn.execute("UPDATE accounts SET last_check_ok = 1 WHERE id = ?", (account_id,))
        engine.refresh_models()

    monkeypatch.setattr(accounts, "check", check)
    answer = desk.http.post("/api/models/update", json={"agent": "claude"})
    assert answer.status_code == 200, answer.text
    assert answer.json() == {
        "agents": [
            {
                "agent": "claude",
                "label": "Claude Code",
                "accounts": 1,
                "failed": 0,
                "source": "account",
                "models": 2,
                "added": ["Opus-9-2"],
            }
        ]
    }
    assert asked == [int(folder.name)]
    assert [m["id"] for m in offer(desk, "claude")["models"]] == ["claude-opus-9-1", "claude-opus-9-2"]
    # With no agent named, each agent that has accounts is checked; one with none is left out.
    named = [a["agent"] for a in desk.http.post("/api/models/update").json()["agents"]]
    assert "claude" in named and "codex" not in named
    assert desk.http.post("/api/models/update", json={"agent": "nobody"}).status_code == 404
