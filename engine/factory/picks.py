"""Picks: an agent, a model and a reasoning level, chosen together.

A pick is `{"agent": …, "model": … or None, "level": … or None}`. A model or level of None means
the agent program's own default. Each adapter says which models and levels it offers, and a pick
that names anything else is refused, with what the agent does offer.

A route maps providers to picks at one difficulty. Only providers in its order participate in
automatic selection. A ticket may also request a specific mapped provider or an exact pick.
"""

from __future__ import annotations

import re
from collections.abc import Mapping

from factory.agents.base import AgentAdapter
from factory.auth import Refused

DIFFICULTIES = ("simple", "normal", "hard", "premium")
MODEL_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:/\[\]-]{0,99}")
SHAPE = '{"agent": "<name>", "model": "<name>" or null, "level": "<name>" or null}'


def discovered(adapter: AgentAdapter) -> list[dict]:
    catalogue = getattr(adapter, "catalogue", None)
    return catalogue.models if catalogue else []


def all_levels(adapter: AgentAdapter, *, bundled_only: bool = False) -> list[str]:
    """All reasoning labels this agent recognises, including model-specific settings."""
    models = adapter.models if bundled_only else [*adapter.models, *discovered(adapter)]
    levels = [level for model in models for level in model.get("levels", ())]
    return list(dict.fromkeys([*adapter.levels, *levels]))


def offer(adapter: AgentAdapter) -> dict:
    """What a pick may name for one agent, as the Console is told it."""
    preferred = discovered(adapter)
    aliases = getattr(adapter, "aliases", ())
    models = preferred or [m for m in adapter.models if m["id"] not in aliases]
    # A saved alias or a custom name can still have model-specific restrictions.
    offered = {m["id"] for m in models}
    other_levels = {m["id"]: m["levels"] for m in adapter.models if "levels" in m and m["id"] not in offered}
    return {
        **({"other_levels": other_levels} if other_levels else {}),
        "name": adapter.name,
        "label": adapter.label,
        "models": [dict(model) for model in models],
        **({"source": "account" if preferred else "bundled"} if hasattr(adapter, "catalogue") else {}),
        "any_model": adapter.any_model,
        "levels": list(adapter.levels),
    }


def _bad(message: str) -> Refused:
    return Refused("bad_pick", message)


def checked(value: object, adapters: Mapping[str, AgentAdapter]) -> dict | None:
    """A pick as the store keeps it, or None for no pick. Refused if its agent does not offer it."""
    if value is None:
        return None
    if not isinstance(value, dict):
        raise _bad(f"`pick` must be null or an object: {SHAPE}. Got {type(value).__name__}.")
    agent = value.get("agent")
    adapter = adapters.get(agent) if isinstance(agent, str) else None
    if adapter is None:
        raise _bad(f"`agent` must be one of: {', '.join(adapters)}. Got {agent!r}.")
    model = _name(value.get("model"), "model")
    level = _name(value.get("level"), "level")
    models = [*discovered(adapter), *adapter.models]
    ids = list(dict.fromkeys(m["id"] for m in models))
    if model is not None and not adapter.any_model and model not in ids:
        raise _bad(
            f"`model` must be one of: {', '.join(ids)}; or null for {adapter.label}'s own default. Got {model!r}."
        )
    if model is not None and adapter.any_model and not MODEL_NAME.fullmatch(model):
        raise _bad(
            f"`model` must be a model's name as {adapter.label} takes it: up to 100 letters, digits, dots, "
            f"dashes, colons and slashes, starting with a letter or digit; or null for its own default. Got {model!r}."
        )
    selected = next((item for item in models if item["id"] == model), {})
    levels = selected.get("levels", adapter.levels)
    if level is not None and level not in levels:
        if not levels:
            label = selected.get("label", adapter.label)
            raise _bad(f"`level` must be null: {label} has no reasoning levels. Got {level!r}.")
        raise _bad(
            f"`level` must be one of: {', '.join(levels)}; or null for {adapter.label}'s own default. "
            f"Got {level!r}."
        )
    return {"agent": adapter.name, "model": model, "level": level}


def _name(value: object, what: str) -> str | None:
    """A model or level as given: text, or nothing at all."""
    if value is None or value == "":
        return None
    if not isinstance(value, str):
        raise _bad(f"`{what}` must be text or null. Got {type(value).__name__}.")
    return value.strip() or None


def of_ticket(ticket: Mapping) -> dict | None:
    """A ticket's own pick, from its row; None if it has none."""
    if not ticket["agent"]:
        return None
    return {"agent": ticket["agent"], "model": ticket["model"], "level": ticket["level"]}


def check_request(difficulty: str | None, routing_agent: str | None, config: dict) -> None:
    """Validate an explicit route without requiring an account to be free right now."""
    if difficulty is None and routing_agent is None:
        return
    if difficulty not in DIFFICULTIES:
        raise Refused("bad_routing", f"Choose a difficulty from {', '.join(DIFFICULTIES)}.")
    route = config["model_routing"][difficulty]
    if routing_agent is None:
        if not route["order"]:
            raise Refused("bad_routing", f"Add a provider to the {difficulty} order in Agents → Model routing.")
    elif not isinstance(routing_agent, str) or routing_agent not in route["mappings"]:
        raise Refused("bad_routing", f"Give {routing_agent!r} a {difficulty} mapping in Agents → Model routing.")


def checked_routing(value: object, previous: dict, adapters: Mapping[str, AgentAdapter]) -> dict:
    """Validate a complete routing table, including mappings kept outside the order."""
    if not isinstance(value, dict) or set(value) != set(DIFFICULTIES):
        raise Refused("bad_routing", f"Model routing must include exactly {', '.join(DIFFICULTIES)}.")
    result = {}
    for difficulty in DIFFICULTIES:
        route = value[difficulty]
        if not isinstance(route, dict) or route.keys() - {"mode"} != {"order", "mappings"}:
            raise Refused("bad_routing", f"Give {difficulty} an order and mappings.")
        mode = route.get("mode", "order")
        if mode not in ("order", "allowance"):
            raise Refused("bad_routing", f"Choose order or allowance for the {difficulty} route.")
        order, mappings = route["order"], route["mappings"]
        if not isinstance(order, list) or not all(isinstance(name, str) for name in order):
            raise Refused("bad_routing", f"The {difficulty} order must be a list of providers.")
        if len(set(order)) != len(order):
            raise Refused("bad_routing", f"List each provider only once in the {difficulty} order.")
        if not isinstance(mappings, dict) or not set(order) <= mappings.keys():
            raise Refused("bad_routing", f"Each provider in the {difficulty} order needs a mapping.")
        saved = previous[difficulty]
        choices = {}
        for agent, pick in mappings.items():
            if not isinstance(pick, dict) or pick.get("agent") != agent:
                raise Refused("bad_routing", f"The {difficulty} mapping for {agent} must name that provider.")
            # A model can disappear from discovery temporarily. Keep its saved pick when editing
            # another route, but check any changed pick or newly enabled provider.
            unchanged = saved["mappings"].get(agent) == pick
            activating = agent in order and agent not in saved["order"]
            choices[agent] = pick if unchanged and not activating else checked(pick, adapters)
        result[difficulty] = {"order": order, "mappings": choices}
        # Keep old routes unchanged, including for the Console's expected-route check.
        if mode != "order":
            result[difficulty]["mode"] = mode
    return result
