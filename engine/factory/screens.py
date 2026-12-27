"""Descriptions of Setup's add forms. Only the Console supplies controls and actions.

A field may depend on choices made above it. The account form uses this twice: for the kinds
an agent takes and for what the selected kind asks the owner to paste.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from factory import accounts, providers

if TYPE_CHECKING:
    from factory.engine import Engine

FIELD_KINDS = {"text", "long_text", "secret", "number", "switch", "choice", "patterns"}


def validate(screen: dict) -> None:
    """Refuse an unusable description before anybody opens Setup, including any folded fields."""
    for field in screen["fields"]:
        for key in ("name", "label", "description"):
            if not isinstance(field.get(key), str) or not field[key].strip():
                raise ValueError(f"{screen['title']}: field {field.get('name')!r} needs a {key}.")
        if field["kind"] not in FIELD_KINDS:
            raise ValueError(f"{screen['title']}: unknown field kind {field['kind']!r}.")
        if field["kind"] == "choice" and not field.get("options"):
            raise ValueError(f"{screen['title']}: field {field['name']!r} needs choices.")
    if "alternative" in screen:
        validate(screen["alternative"])


def _accounts(engine: Engine) -> dict:
    agents = [adapter for adapter in engine.adapters.values() if adapter.kinds]
    title = "Add an account"
    if not agents:
        return {"title": title, "empty": "This factory has no agent that takes an account.", "fields": []}
    fields = [
        {
            "name": "agent",
            "kind": "choice",
            "label": "Agent",
            "description": "The agent program this account is for.",
            "options": [{"value": a.name, "label": a.label} for a in agents],
        }
    ]
    for agent in agents:
        fields.append(
            {
                "name": "kind",
                "kind": "choice",
                "label": "Kind",
                "description": "An API key bills by usage. A subscription signs in to a plan you already pay for.",
                "when": {"agent": agent.name},
                "options": [{"value": k["kind"], "label": k["label"]} for k in agent.kinds],
            }
        )
    fields.append(
        {
            "name": "label",
            "kind": "text",
            "label": "Label",
            "description": "A name to tell accounts apart. Leave it empty and the factory names the account.",
            "placeholder": "Optional",
            "optional": True,
            "max_length": accounts.MOST_LABEL,
        }
    )
    for agent in agents:
        for kind in agent.kinds:
            field = {
                "name": "secret",
                "kind": "secret",
                "label": kind.get("secret_label", "API key" if kind["kind"] == "api_key" else "Key or token"),
                "description": kind.get("help"),
                "numbered": kind.get("numbered", False),
                "when": {"agent": agent.name, "kind": kind["kind"]},
            }
            if kind["kind"] == "subscription":
                field["warning"] = (
                    "The provider's terms decide whether a subscription may be used unattended. "
                    "Check them before relying on this."
                )
            fields.append(field)
    return {
        "title": title,
        "submit": "Add and check",
        "submitting": "Checking…",
        "waiting": "Checking that the account answers. This can take up to a minute.",
        "fields": fields,
    }


def descriptions(engine: Engine) -> dict:
    screens = {"accounts": _accounts(engine)}
    # The Console has one add-connection drawer. Never silently replace its description.
    if providers.CONNECTIONS:
        [provider] = providers.CONNECTIONS.values()
        screens["connections"] = provider.screen()
    for screen in screens.values():
        validate(screen)
    return screens
