"""Implementation outcomes by starting route. A ticket contributes once, regardless of later switches."""

from __future__ import annotations

import json
import sqlite3
from collections import defaultdict
from datetime import timedelta
from statistics import median

from factory import clock, picks, record, work
from factory.auth import Refused

PAGE_SIZE = 25
DECISIONS = ("assessed", "overridden", "fallback", "workflow")

# Find the first turn across all sessions *before* restricting dates. Never read the
# ticket's current pick or the session's current agent as a substitute for history.
STARTS = """
    WITH starts AS (
        SELECT s.ticket_id, min(u.id) AS first_id
        FROM turns u JOIN sessions s ON s.id = u.session_id JOIN tickets t ON t.id = s.ticket_id
        WHERE t.kind = 'ship' AND (:project IS NULL OR t.project_id = :project)
        GROUP BY s.ticket_id
    )
    SELECT t.id, t.key, t.title, t.state, p.name AS project, u.started_at, u.agent,
           u.model, u.model_seen, u.level, u.level_seen, u.routing
    FROM starts JOIN turns u ON u.id = starts.first_id
    JOIN tickets t ON t.id = starts.ticket_id JOIN projects p ON p.id = t.project_id
    WHERE u.started_at >= :start AND u.started_at < :end
    ORDER BY u.started_at DESC, t.id DESC
"""


def _start(row: sqlite3.Row) -> dict:
    route = json.loads(row["routing"]) if row["routing"] else {}
    difficulty = route.get("difficulty")
    label = difficulty.title() if difficulty in picks.DIFFICULTIES else "Unknown"
    if difficulty is None and route.get("pick"):
        label = "Exact model"

    # Older automatic snapshots record the classification but a manual choice
    # used to omit any prior assessment. Unknown is different from a negative.
    classification = route.get("classification") or {}
    source = route.get("source")
    assessed = route.get("assessed_difficulty")
    if not source and classification.get("status") == "classified":
        source, assessed = "assessment", difficulty
    if not source and classification.get("status") == "fallback":
        source = "workflow"
    # An older empty skip list rules out a fallback. A nonempty one may
    # describe a later provider skipped during an allowance comparison.
    fallback = route.get("provider_fallback")
    if fallback is None and route.get("pick") and route.get("skipped") == []:
        fallback = False
    facts = {
        "assessed": assessed is not None if source else None,
        "overridden": route.get("owner_override", False if source in ("assessment", "workflow") else None),
        "fallback": fallback,
        "workflow": source == "workflow" if source or label == "Exact model" else None,
    }
    pick = None
    if row["agent"]:
        pick = {
            "agent": row["agent"],
            "model": row["model_seen"] or row["model"],
            "level": row["level_seen"] or row["level"],
        }
    return {
        **{name: row[name] for name in ("id", "key", "title", "state", "project", "started_at")},
        "difficulty": label,
        "pick": pick,
        "model_requested": bool(row["model"] and not row["model_seen"]),
        "level_requested": bool(row["level"] and not row["level_seen"]),
        "assessed_difficulty": assessed.title() if assessed else None,
        "tokens": None,
        "partial_usage": False,
        "working_seconds": None,
        "incomplete_time": False,
        "retried": False,
        "facts": facts,
    }


def _outcomes(conn: sqlite3.Connection, tickets: dict[int, dict]) -> None:
    """Three batched reads, independent of the number of tickets and the Machines switch."""
    ids = (json.dumps(list(tickets)),)
    for turn in conn.execute(
        "SELECT s.ticket_id, u.started_at, u.ended_at, u.waited_seconds, u.input_tokens, u.output_tokens "
        "FROM turns u JOIN sessions s ON s.id = u.session_id WHERE s.ticket_id IN (SELECT value FROM json_each(?))",
        ids,
    ):
        item = tickets[turn["ticket_id"]]
        if turn["ended_at"]:
            item["working_seconds"] = (item["working_seconds"] or 0) + record.working_seconds(turn)
        else:
            item["incomplete_time"] = True
        if turn["input_tokens"] is None:
            item["partial_usage"] = True
        else:
            item["tokens"] = (item["tokens"] or 0) + turn["input_tokens"] + (turn["output_tokens"] or 0)

    checks = defaultdict(list)
    for check in conn.execute(
        "SELECT ticket_id, state, ended_at FROM builds WHERE kind='checks' AND ended_at IS NOT NULL "
        "AND ticket_id IN (SELECT value FROM json_each(?)) ORDER BY id DESC",
        ids,
    ):
        checks[check["ticket_id"]].append(check)
    phases = defaultdict(list)
    for phase in conn.execute(
        "SELECT ticket_id, at, state FROM ticket_phases "
        "WHERE ticket_id IN (SELECT value FROM json_each(?)) ORDER BY id",
        (json.dumps(list(checks)),),
    ):
        phases[phase["ticket_id"]].append(dict(phase))
    for tid, runs in checks.items():
        tickets[tid]["retried"] = work.check_outcomes(phases[tid], runs)


def _stats(items: list[dict]) -> dict:
    times = [i["working_seconds"] for i in items if i["working_seconds"] is not None]
    tokens = [i["tokens"] for i in items if i["tokens"] is not None]
    return {
        "tickets": len(items),
        "done": sum(i["state"] == "done" for i in items),
        "retried": sum(i["retried"] for i in items),
        "tokens": sum(tokens) if tokens else None,
        "missing_usage": sum(i["partial_usage"] for i in items),
        "median_seconds": median(times) if times else None,
        "incomplete_time": sum(i["incomplete_time"] for i in items),
    }


def _groups(items, by, labels):
    buckets = defaultdict(list)
    if by == "difficulty":
        for tier in picks.DIFFICULTIES:
            buckets[tier.title()] = []
    for item in items:
        pick = item["pick"]
        if by == "difficulty":
            key = item["difficulty"]
        elif pick is None:
            key = None
        elif by == "provider":
            key = pick["agent"]
        else:
            key = (pick["agent"], pick["model"], pick["level"])
        buckets[key].append(item)

    groups = []
    matches = {}
    for key, members in buckets.items():
        pick = None
        label = key or "Unknown"
        if by != "difficulty" and key is not None:
            pick = members[0]["pick"]
            label = labels.get(pick["agent"], pick["agent"])
            if by == "provider":
                pick = {"agent": pick["agent"], "model": None, "level": None}
        # A stable identifier even for custom model names containing punctuation.
        identity = by + ":" + json.dumps(key, separators=(",", ":"))
        matches[identity] = members
        groups.append(
            {
                "key": identity,
                "label": label,
                "pick": pick,
                "model_requested": by == "model" and any(m["model_requested"] for m in members),
                "level_requested": by == "model" and any(m["level_requested"] for m in members),
                **_stats(members),
            }
        )
    if by != "difficulty":
        groups.sort(key=lambda g: (-g["tickets"], g["key"]))
    return groups, matches


def report(conn, days, project_id, by, selection, page, labels):
    if days not in (7, 30, 90) or by not in ("difficulty", "provider", "model"):
        raise Refused("bad_report", "Choose 7, 30 or 90 days and group by difficulty, provider or model.")
    if project_id is not None and project_id > 2**63 - 1:
        raise Refused("bad_project", "Choose a valid project.")
    where = clock.of(conn)
    last = record.today(where)
    first = last - timedelta(days=days - 1)
    start, end = record.bounds(first, last, where)
    tickets = {r["id"]: _start(r) for r in conn.execute(STARTS, {"project": project_id, "start": start, "end": end})}
    if tickets:
        _outcomes(conn, tickets)
    items = list(tickets.values())
    groups, choices = _groups(items, by, labels)
    choices.update(
        all=items,
        done=[i for i in items if i["state"] == "done"],
        retried=[i for i in items if i["retried"]],
        tokens=[i for i in items if i["tokens"] is not None],
    )
    decisions = {}
    for key in DECISIONS:
        choices[key] = [i for i in items if i["facts"][key]]
        decisions[key] = {"count": len(choices[key]), "known": sum(i["facts"][key] is not None for i in items)}
    if selection is not None and selection not in choices and not selection.startswith(by + ":"):
        raise Refused("bad_filter", "Select a routing group, outcome or decision.")
    matches = choices.get(selection, [])
    offset = (page - 1) * PAGE_SIZE
    shown = [{k: v for k, v in item.items() if k != "facts"} for item in matches[offset : offset + PAGE_SIZE]]
    return {
        "from": first.isoformat(),
        "to": last.isoformat(),
        "timezone": record.timezone(where),
        "total": _stats(items),
        "groups": groups,
        "decisions": decisions,
        "matches": len(matches),
        "page": page,
        "page_size": PAGE_SIZE,
        "items": shown,
    }
