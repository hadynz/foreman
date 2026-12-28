"""Resolve a ticket for a preview or dispatch. No writes, model calls or credentials."""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from typing import TYPE_CHECKING

from factory import allowance, classification, picks

if TYPE_CHECKING:
    from factory.engine import Engine


@dataclass
class Decision:
    request: str  # The owner's instructions, independent of account availability.
    public: dict
    account_id: int | None = None
    assessor_id: int | None = None


def automatic(conn: sqlite3.Connection, ticket) -> tuple[str, str]:
    kind = ticket["kind"]
    if kind == "ship" and ticket["parent_id"] is not None:
        plan = conn.execute(
            "SELECT key FROM tickets WHERE id = ? AND project_id = ? AND kind = 'plan' AND state = 'done'",
            (ticket["parent_id"], ticket["project_id"]),
        ).fetchone()
        if plan:
            return "normal", f"Implementation from completed plan {plan['key']}."
    reasons = {
        "idea": "Idea exploration.",
        "plan": "Planning.",
        "review": "Run Review.",
        "ship": "Work without a completed plan in this project.",
    }
    return "hard", reasons.get(kind, "Unclassified work.")


def _identity(ticket, difficulty, order) -> str:
    """Only changes to the relevant instructions release conversation affinity."""
    return json.dumps([ticket["agent"], ticket["difficulty"], ticket["routing_agent"], difficulty, order])


def upgrade_conversations(conn, config) -> None:
    """Remember the initial order for sessions that predate routing, without inventing turn history."""
    for session in conn.execute(
        "SELECT id, ticket_id, agent FROM sessions WHERE routing_request IS NULL "
        "AND state IN ('queued', 'working', 'needs_owner', 'parked')"
    ).fetchall():
        ticket = conn.execute("SELECT * FROM tickets WHERE id = ?", (session["ticket_id"],)).fetchone()
        difficulty, _, order, _ = _request(conn, ticket, config)
        if session["agent"] in order or (difficulty and not ticket["difficulty"]):
            conn.execute(
                "UPDATE sessions SET routing_request = ? WHERE id = ?",
                (_identity(ticket, difficulty, order), session["id"]),
            )


def _request(conn, ticket, config, assessment=None):
    exact = picks.of_ticket(ticket)
    difficulty, restriction = ticket["difficulty"], ticket["routing_agent"]
    if exact:
        return None, "Exact ticket choice.", [exact["agent"]], {exact["agent"]: exact}
    if difficulty:
        reason = f"Owner selected {difficulty.title()}" + (f" with {restriction} only." if restriction else ".")
    elif ticket["kind"] == "review" and (review := config.get("review_pick")):
        return None, "Run Review override.", [review["agent"]], {review["agent"]: review}
    elif assessment and assessment["category"]:
        difficulty, reason = classification.CATEGORIES[assessment["category"]]
    elif assessment:
        difficulty, rule = assessment["rule"]
        reason = f"{assessment['failure']} {rule}"
    else:
        difficulty, reason = automatic(conn, ticket)
    route = config["model_routing"][difficulty]
    return difficulty, reason, [restriction] if restriction else route["order"], route["mappings"]


def available_accounts(conn, at):
    """Least recently used first within each provider, with unused accounts first."""
    return conn.execute(
        "SELECT a.id, a.agent, a.kind, (SELECT max(s.id) FROM sessions s WHERE s.account_id = a.id) AS last_used "
        "FROM accounts a WHERE a.last_check_ok = 1 AND (a.held_until IS NULL OR a.held_until <= ?) "
        "ORDER BY last_used IS NOT NULL, last_used, a.id",
        (at,),
    ).fetchall()


def _account(engine, accounts, pick, pinned):
    agent = pick["agent"]
    adapter = engine.adapters.get(agent)
    if not adapter:
        return None, f"{agent} is not installed."
    if why := engine.agents.refusal(agent):
        return None, why
    # New choices are checked when saved. Revalidating a saved choice against the
    # combined picker would reject accounts whose individual catalogue is unknown.
    candidates = [a["id"] for a in accounts if a["agent"] == agent and (pinned is None or a["id"] == pinned)]
    if not candidates:
        if pinned is not None:
            return None, f"Waiting for this conversation’s {agent} account to be checked and free of holds."
        return None, f"No checked {agent} account is available. Check accounts and holds in Agents."
    catalogue = getattr(adapter, "catalogue", None)
    model = pick["model"]
    if catalogue and model and model not in getattr(adapter, "aliases", ()):
        known = [aid for aid in candidates if catalogue.includes(aid, model, pick["level"])]
        candidates = known or [aid for aid in candidates if not catalogue.known(aid)]
        if not candidates:
            return None, f"No available {agent} account lists {model} with the selected reasoning."
    return candidates[0], None


def _classifier(engine, config, accounts):
    route = config["model_routing"]["simple"]
    if not config["classify_tickets"]:
        return classification.assessment(failure="Assessment is off."), None
    for agent in route["order"]:
        adapter = engine.adapters.get(agent)
        pick = route["mappings"].get(agent)
        if not pick or not callable(getattr(adapter, "classify", None)):
            continue
        supports = getattr(adapter, "can_classify", None)
        eligible = [a for a in accounts if a["agent"] == agent and (not supports or supports(a["kind"], pick["model"]))]
        account_id, _ = _account(engine, eligible, pick, None)
        if account_id is not None:
            return classification.assessment(pick), account_id
    return classification.assessment(failure="No eligible Simple classifier."), None


def _by_allowance(engine, eligible: dict[str, int], at: str) -> tuple[str, str]:
    """Compare one account per provider, only when both windows are known for every account."""
    first = next(iter(eligible))
    if len(eligible) == 1:
        return first, f"{engine.adapters[first].label} was the only eligible provider, so no allowance comparison ran."

    scores = {}
    reports = []
    for agent, account_id in eligible.items():
        label = engine.adapters[agent].label
        if allowance.declared_windows(engine.adapters[agent]).keys() != allowance.WINDOWS.keys():
            return first, f"Used saved order because {label} has different allowance windows."
        reading = engine.allowance.get(account_id, at)
        remaining = {w["window"]: w["remaining"] for w in reading["windows"]} if reading else {}
        if remaining.keys() != allowance.WINDOWS.keys():
            return first, f"Used saved order because {label} allowance was unavailable or incomplete."
        scores[agent] = min(remaining.values())
        reports.append(f"{label} had {scores[agent]:g}% left")
    # max keeps the first equal score, in the owner's saved order.
    winner = max(scores, key=scores.__getitem__)
    explanation = " and ".join(reports) + "."
    if list(scores.values()).count(scores[winner]) > 1:
        return winner, f"{explanation} Used saved order to break the allowance tie."
    return winner, f"{engine.adapters[winner].label} had the most allowance left. {explanation}"


def resolve(engine: Engine, conn, ticket, config, at, *, session=None, accounts=None) -> Decision:
    assessment = None
    if ticket["kind"] == "ship" and not (ticket["agent"] or ticket["difficulty"] or ticket["routing_agent"]):
        assessor_id = None
        if "classification" in ticket.keys() and ticket["classification"]:
            assessment = json.loads(ticket["classification"])
            assessment.pop("_claim", None)
            assessment.pop("_verified_exact", None)
        elif not session and ("state" not in ticket.keys() or ticket["state"] in ("ready", "draft")):
            if accounts is None:
                accounts = available_accounts(conn, at)
            assessment, assessor_id = _classifier(engine, config, accounts)
            # Freeze the fallback when this round is claimed, even if its parent reopens.
            assessment["rule"] = list(automatic(conn, ticket))
        if assessment and assessment["status"] in ("pending", "assessing"):
            reason = "Automatic will assess this work at start." if assessor_id else "Automatic is assessing this work."
            pending = {"difficulty": None, "reason": reason, "pick": None, "skipped": [], "waiting": None}
            return Decision("", pending | {"classification": assessment}, assessor_id=assessor_id)
    difficulty, reason, order, mappings = _request(conn, ticket, config, assessment)
    # Mapping edits apply to the next turn on the same provider. A changed order or
    # ticket choice can move a conversation to another provider and start a new thread.
    request = _identity(ticket, difficulty, order)
    public = {"difficulty": difficulty, "reason": reason, "pick": None, "skipped": [], "waiting": None}
    if assessment:
        public["classification"] = assessment
    result = Decision(request, public)
    if session and session["not_before"] and session["not_before"] > at:
        public["waiting"] = f"This conversation can resume after {session['not_before']}."
        return result
    continuing = session and session["routing_request"] == request
    if continuing:
        # The old Any agent option also allowed an account that is currently unchecked.
        # Preserve that session's own pick until the owner changes its instructions.
        if not ticket["difficulty"] and session["agent"] not in mappings:
            mappings = {session["agent"]: picks.of_ticket(session)}
        order = [session["agent"]]
        public["reason"] += " Continuing the existing conversation."
    if not order:
        public["waiting"] = f"Add a provider for {difficulty.title()} in Agents → Model routing."
        return result
    if accounts is None:
        accounts = available_accounts(conn, at)
    mode = None
    if difficulty and not ticket["routing_agent"] and not continuing:
        mode = config["model_routing"][difficulty].get("mode", "order")
    eligible = {}
    for agent in order:
        pick = mappings.get(agent)
        if not pick:
            account_id, why = None, f"Configure a {difficulty.title()} mapping for {agent} in Model routing."
        else:
            pinned = session["account_id"] if session and agent == session["agent"] else None
            account_id, why = _account(engine, accounts, pick, pinned)
        if account_id is None:
            public["skipped"].append(why if len(order) == 1 or agent in why else f"{agent} — {why}")
            continue
        eligible[agent] = account_id
        if mode != "allowance":
            break
    if not eligible:
        public["waiting"] = " ".join(public["skipped"])
        return result
    if mode == "allowance":
        agent, explanation = _by_allowance(engine, eligible, at)
        public["reason"] += f" {explanation}"
    else:
        agent = next(iter(eligible))
        if mode == "order":
            public["reason"] += " Used the first eligible provider in saved order."
    if ticket["kind"] == "ship":
        # A manual choice can replace a completed assessment before the first turn.
        # The store invalidates that assessment when the work or round changes.
        prior = assessment
        if not prior and "classification" in ticket.keys() and ticket["classification"]:
            prior = json.loads(ticket["classification"])
        assessed = None
        if prior and prior["status"] == "classified":
            assessed = classification.CATEGORIES[prior["category"]][0]
        if ticket["agent"]:
            source = "exact"
        elif ticket["difficulty"]:
            source = "owner"
        else:
            source = "assessment" if assessed else "workflow"
        override = assessed is not None and assessed != difficulty
        if override and source == "exact" and not prior.get("_verified_exact"):
            override = None  # An issue label without a verified actor is not proof of owner intent.
        public.update(
            source=source,
            owner_override=override,
            assessed_difficulty=assessed,
            # Allowance mode may skip a *later* provider or prefer a better funded one.
            provider_fallback=order[0] not in eligible,
        )
    public["pick"] = mappings[agent]
    result.account_id = eligible[agent]
    return result
