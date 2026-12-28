"""The Console draws the two add forms from the same description, checked at Engine startup."""

from types import SimpleNamespace

import pytest

from factory import screens
from factory.agents.claude_code import ClaudeCode
from factory.engine import Engine


def test_meta_describes_each_credential_without_the_console_knowing_the_provider(desk):
    forms = desk.http.get("/api/meta").json()["screens"]
    account = forms["accounts"]
    assert account["title"] == "Add an account"
    fields = account["fields"]
    agent = next(f for f in fields if f["name"] == "agent")
    assert {o["value"] for o in agent["options"]} == {"claude", "codex"}
    for adapter in desk.engine.adapters.values():
        for kind in adapter.kinds:
            when = {"agent": adapter.name, "kind": kind["kind"]}
            [secret] = [f for f in fields if f["name"] == "secret" and f["when"] == when]
            assert secret["kind"] == "secret" and secret["description"] == kind["help"]
            if when == {"agent": "claude", "kind": "subscription"}:
                assert secret["label"] == "OAuth token" and secret["numbered"]
    manual = forms["connections"]["alternative"]
    assert [f["name"] for f in manual["fields"]] == ["app_id", "private_key"]
    assert all(f["description"].strip() for f in fields + manual["fields"])


def test_a_provider_without_help_is_refused_at_startup(monkeypatch, store, tmp_path):
    monkeypatch.setattr(ClaudeCode, "kinds", [{"kind": "api_key", "label": "Key", "help": "  "}])
    with pytest.raises(ValueError, match="secret.*description"):
        Engine(store, tmp_path)


def test_a_field_in_the_alternative_form_also_needs_a_description():
    forms = screens.descriptions(SimpleNamespace(adapters={}))
    assert forms["accounts"]["empty"] and not forms["accounts"]["fields"]
    manual = forms["connections"]["alternative"]
    del manual["fields"][-1]["description"]
    with pytest.raises(ValueError, match="private_key.*description"):
        screens.validate(forms["connections"])
