"""Why each ticket in Up next has not started yet, and since when: for the queue, the ticket's page and the run report.

The factory keeps a ticket's time in Up next as periods, each with one reason:

- `prerequisite`: a ticket it depends on is not done yet. The detail names those tickets.
- `slots`: it could start, but every slot is busy. The detail is the number of slots.
- `repository`: its repository's checks cannot run, so it is held (`check_starts.held`). The detail
  names the repository.
- `other`: another known restriction, in a few words: the queue is paused, no agent account is free,
  its agent is still being chosen, and the like.
- `ready`: nothing the factory knows of holds it: it has just been queued, or it starts on the
  Engine's next pass.

A period begins whenever the Engine sees another reason on a pass of its loop (`observe`), and it
ends when the reason changes or the ticket leaves Up next (`left`). The Engine passes every few
seconds and whenever something happens, so a reason is as fresh as that. From the moment a ticket
enters Up next to the Engine's first look at it, it is `ready`.

Time in Up next that no period covers is `unknown`: while the factory was not running, and before
it kept reasons. It is never filled in by a guess. After a restart, the period that was going ends
where the Engine last saw it holding (`seen_at`, kept to within `HEARTBEAT` seconds), and the time
from there to the Engine's next pass is unknown.

Nothing here decides what starts: the queue's rules are the Engine's (`Engine._next_session`). This
only records what held each ticket. A ticket's periods are read against its moves (`ticket_phases`)
so that they add up to its time in Up next exactly, each second counted once, on every visit
(`visits`).
"""

from __future__ import annotations

import sqlite3
from datetime import tzinfo

from factory import check_starts, clock, modules
from factory.store import at as stored_time
from factory.store import hint, now, seconds

HEARTBEAT = 30  # seconds: how often a reason that still holds is marked as seen
REASONS = ("prerequisite", "slots", "repository", "other", "ready", "unknown")
KINDS = {  # each reason as one kind of wait, the words the run report and the Console use for it
    "prerequisite": "A prerequisite ticket",
    "slots": "All slots busy",
    "repository": "Repository on hold",
    "other": "Other known restriction",
    "ready": "Ready, not started yet",
    "unknown": "Reason unknown",
}
READY_TIME = ("slots", "ready")  # the time a ticket could have started, but for a slot: what more slots shorten
TARGET = 95  # percent of time in Up next to explain, as T-117 set it

# The words of `other`, each short enough for a mark on a card.
PAUSED = "Queue paused"
UPDATING = "Waiting for the factory to update"
NO_ACCOUNT = "No agent account free"
ROUTING = "Choosing its agent"
CHECKING_ISSUE = "Checking its issue"
TURNED_OFF = "Its kind of ticket is turned off"
NO_REPOSITORY = "No repository"


def label(reason: str, detail: str) -> str:
    """One period's reason in a few words, such as `Waiting on T-3` or `All 3 slots busy`."""
    if reason == "prerequisite":
        return f"Waiting on {', '.join(detail.split())}" if detail else "Waiting on another ticket"
    if reason == "slots":
        return "The only slot is busy" if detail == "1" else f"All {detail} slots busy" if detail else KINDS["slots"]
    if reason == "repository":
        return f"{KINDS['repository']}: checks of {detail} cannot run" if detail else KINDS["repository"]
    if reason == "other":
        return detail or KINDS["other"]
    return KINDS[reason]


# --- keeping the periods --------------------------------------------------------------------------


def left(conn: sqlite3.Connection, ticket_id: int, when: str) -> None:
    """The ticket moved out of Up next: its period ends."""
    conn.execute("UPDATE queue_waits SET ended_at = ? WHERE ticket_id = ? AND ended_at IS NULL", (when, ticket_id))


def resume(conn: sqlite3.Connection) -> None:
    """The Engine has started: each period left going ends where it was last seen holding. The time
    from there to the Engine's first look is then covered by nothing, and so counted as unknown."""
    conn.execute("UPDATE queue_waits SET ended_at = seen_at WHERE ended_at IS NULL")


def holding(
    conn: sqlite3.Connection, ticket: sqlite3.Row, active: dict[str, bool], blocked: str | None, slots: int
) -> tuple[str, str] | None:
    """What holds a ticket in Up next, as far as the queue's own rules tell without choosing an agent
    for it; None when they do not. `blocked` is why the Engine's pass started nothing at all, if it
    did not: `update`, `slots` or `paused`. A prerequisite comes first, then what holds the ticket
    alone, then what holds the whole queue: a ticket waits for a slot only when nothing else holds it."""
    waiting_on = conn.execute(
        "SELECT p.key FROM ticket_deps d JOIN tickets p ON p.id = d.depends_on "
        "WHERE d.ticket_id = ? AND p.state != 'done' ORDER BY p.id",
        (ticket["id"],),
    ).fetchall()
    if waiting_on:
        return "prerequisite", " ".join(row["key"] for row in waiting_on)
    if modules.held(active, ticket):
        return "other", TURNED_OFF
    if ticket["repo_id"] is None:
        return "other", NO_REPOSITORY
    if check_starts.held(conn, ticket["repo_id"]):
        repo = conn.execute("SELECT host_ref FROM repos WHERE id = ?", (ticket["repo_id"],)).fetchone()
        return "repository", repo["host_ref"] if repo else ""
    if blocked == "update":
        return "other", UPDATING
    if blocked == "slots":
        return "slots", str(slots)
    if blocked == "paused":
        return "other", PAUSED
    return None


def observe(conn: sqlite3.Connection, reasons: dict[int, tuple[str, str]], when: str, running_since: str) -> None:
    """What the Engine saw holding each ticket in Up next on one pass. A reason that still holds is
    marked as seen; another ends the period going and begins one of its own.

    A ticket that entered Up next while this Engine was running (since `running_since`), and has no
    period yet on this visit, was ready from the moment it entered until this pass: the Engine was
    there, and had not yet looked. One that entered before has no such period: that time is unknown."""
    going = {
        row["ticket_id"]: row
        for row in conn.execute("SELECT id, ticket_id, reason, detail, seen_at FROM queue_waits WHERE ended_at IS NULL")
    }
    for ticket_id, (reason, detail) in reasons.items():
        row = going.get(ticket_id)
        if row is not None and (row["reason"], row["detail"]) == (reason, detail):
            if seconds(row["seen_at"], when) >= HEARTBEAT:
                conn.execute("UPDATE queue_waits SET seen_at = ? WHERE id = ?", (when, row["id"]))
                hint(conn, "ticket", ticket_id)  # only its own page hears of it
            continue
        begins = when
        if row is not None:
            conn.execute("UPDATE queue_waits SET ended_at = ?, seen_at = ? WHERE id = ?", (when, when, row["id"]))
        else:
            entered = conn.execute(
                "SELECT max(at) AS at FROM ticket_phases WHERE ticket_id = ? AND state = 'ready'", (ticket_id,)
            ).fetchone()["at"]
            first = entered and not conn.execute(
                "SELECT 1 FROM queue_waits WHERE ticket_id = ? AND ended_at > ?", (ticket_id, entered)
            ).fetchone()
            if first and running_since <= entered < when:
                if reason == "ready":
                    begins = entered
                else:
                    conn.execute(
                        "INSERT INTO queue_waits (ticket_id, reason, started_at, ended_at, seen_at) "
                        "VALUES (?, 'ready', ?, ?, ?)",
                        (ticket_id, entered, when, when),
                    )
        conn.execute(
            "INSERT INTO queue_waits (ticket_id, reason, detail, started_at, seen_at) VALUES (?, ?, ?, ?, ?)",
            (ticket_id, reason, detail, begins, when),
        )
        hint(conn, "ticket", ticket_id)  # a page showing the ticket shows its new reason


def now_holding(conn: sqlite3.Connection, ticket_ids: list[int]) -> dict[int, dict]:
    """The reason each of these tickets in Up next waits now, and since when, also on the factory's
    clock (`since_clock`); unknown, since it entered Up next, for one with no period going."""
    if not ticket_ids:
        return {}
    zone = clock.of(conn)
    today = clock.now(zone).date().isoformat()
    marks = ",".join("?" * len(ticket_ids))
    rows = conn.execute(
        f"SELECT ticket_id, reason, detail, started_at FROM queue_waits WHERE ended_at IS NULL "
        f"AND ticket_id IN ({marks})",
        ticket_ids,
    ).fetchall()
    found = {row["ticket_id"]: row for row in rows}
    out = {}
    for ticket_id in ticket_ids:
        row = found.get(ticket_id)
        if row is None:
            since = conn.execute(
                "SELECT max(at) AS at FROM ticket_phases WHERE ticket_id = ? AND state = 'ready'", (ticket_id,)
            ).fetchone()["at"]
            out[ticket_id] = {"reason": "unknown", "detail": "", "label": KINDS["unknown"], "since": since}
        else:
            out[ticket_id] = {
                "reason": row["reason"],
                "detail": row["detail"],
                "label": label(row["reason"], row["detail"]),
                "since": row["started_at"],
            }
    for found_now in out.values():
        found_now["since_clock"] = clock_time(found_now["since"], zone, today) if found_now["since"] else ""
    return out


# --- reading them back ----------------------------------------------------------------------------


def _part(reason: str, detail: str, begin: str, finish: str, **more: object) -> dict:
    length = seconds(begin, finish)
    return {"reason": reason, "detail": detail, "start": begin, "end": finish, "seconds": length, **more}


def visits(conn: sqlite3.Connection, ticket_id: int, phases: list[sqlite3.Row], until: str) -> list[dict]:
    """Each visit of a ticket to Up next, from its moves: when it began and ended, the move that ended
    it (None while it goes on), and its parts in order, each a period with its reason clipped to the
    visit, with the time no period covers as `unknown`. The parts of a visit add up to it exactly.
    An unknown part says whether it came after a recorded period (`after_record`), which is a
    restart of the factory, or before any (the visit began before reasons were kept)."""
    waits = conn.execute(
        "SELECT reason, detail, started_at, ended_at FROM queue_waits WHERE ticket_id = ? ORDER BY started_at, id",
        (ticket_id,),
    ).fetchall()
    out = []
    for n, move in enumerate(phases):
        if move["state"] != "ready":
            continue
        start = move["at"]
        after = phases[n + 1] if n + 1 < len(phases) else None
        end = after["at"] if after else max(until, start)
        parts: list[dict] = []
        cursor = start
        for wait in waits:
            begin = max(wait["started_at"], cursor)
            finish = min(wait["ended_at"] or end, end)
            if finish <= begin:
                continue
            if begin > cursor:
                parts.append(_part("unknown", "", cursor, begin, after_record=bool(parts)))
            parts.append(_part(wait["reason"], wait["detail"], begin, finish))
            cursor = finish
        if cursor < end:
            parts.append(_part("unknown", "", cursor, end, after_record=bool(parts)))
        out.append({"start": start, "end": end, "seconds": seconds(start, end),
                    "ended_by": after["state"] if after else None, "parts": parts})  # fmt: skip
    return out


def totals(all_visits: list[dict]) -> dict:
    """Time in Up next by reason, over visits, in seconds: each reason's time, the whole, how much
    of it has a known reason, its share as a percentage (None for no time at all), and ready time."""
    by = dict.fromkeys(REASONS, 0)
    for visit in all_visits:
        for piece in visit["parts"]:
            by[piece["reason"]] += piece["seconds"]
    whole = sum(by.values())
    explained = whole - by["unknown"]
    return {
        "by_reason": by,
        "seconds": whole,
        "explained": explained,
        "explained_share": round(explained * 100 / whole, 1) if whole else None,
        "ready_time": sum(by[reason] for reason in READY_TIME),
    }


def batch(conn: sqlite3.Connection, ticket_ids: list[int], until: str) -> tuple[dict, dict[int, list[dict]]]:
    """The totals over several tickets' whole time in Up next, and each one's visits."""
    each = {}
    for ticket_id in ticket_ids:
        phases = conn.execute(
            "SELECT at, state FROM ticket_phases WHERE ticket_id = ? ORDER BY id", (ticket_id,)
        ).fetchall()
        each[ticket_id] = visits(conn, ticket_id, phases, until)
    counted = [visit for found in each.values() for visit in found]
    return totals(counted) | {"tickets": sum(1 for found in each.values() if found)}, each


# --- for the Console --------------------------------------------------------------------------------


def minutes(values: list[int]) -> list[int]:
    """Lengths in seconds, rounded to whole minutes so that the rounded parts still add up to their
    rounded total: each rounded down, then the minutes left given to the largest remainders."""
    whole = (sum(values) + 30) // 60  # half a minute rounds up
    floors = [value // 60 for value in values]
    left = whole - sum(floors)
    order = sorted(range(len(values)), key=lambda i: (values[i] % 60, values[i]), reverse=True)
    for i in order[: max(left, 0)]:
        floors[i] += 1
    return floors


def clock_time(when: str, zone: tzinfo | None, today: str) -> str:
    """A stored time on the factory's clock, in 12-hour form to the minute: `9:40 AM`, or with its
    day, `Dec 28, 9:40 AM`, when that is not `today` (a date on the same clock, as `YYYY-MM-DD`)."""
    local = stored_time(when).astimezone(zone)
    hour = f"{local.hour % 12 or 12}:{local.minute:02d} {'AM' if local.hour < 12 else 'PM'}"
    return hour if local.date().isoformat() == today else f"{local.strftime('%b')} {local.day}, {hour}"


def for_console(visit_list: list[dict], zone: tzinfo | None, today: str) -> dict:
    """A ticket's visits to Up next as its page shows them: times on the factory's clock, each visit
    with its `day` (empty for today), lengths in whole minutes that add up, within each visit and over
    all of them, and the time by reason."""
    found = totals(visit_list)
    kinds = [reason for reason in REASONS if found["by_reason"][reason]]
    kind_minutes = dict(zip(kinds, minutes([found["by_reason"][k] for k in kinds]), strict=True))
    shown_visits = []
    for visit in visit_list:
        lengths = minutes([piece["seconds"] for piece in visit["parts"]])
        # Its day is said once, with the visit; a time within the visit says its day only if it is another.
        day = stored_time(visit["start"]).astimezone(zone).date()
        on = day.isoformat()
        shown_visits.append(
            {
                "day": "" if on == today else f"{day.strftime('%b')} {day.day}",
                "start": visit["start"],
                "start_clock": clock_time(visit["start"], zone, on),
                "end": visit["end"],
                "end_clock": clock_time(visit["end"], zone, on),
                "ended_by": visit["ended_by"],
                "seconds": visit["seconds"],
                "minutes": sum(lengths),
                "parts": [
                    {
                        "reason": piece["reason"],
                        "label": label(piece["reason"], piece["detail"]),
                        "start": piece["start"],
                        "start_clock": clock_time(piece["start"], zone, on),
                        "seconds": piece["seconds"],
                        "minutes": shown,
                        "after_record": piece.get("after_record", False),
                    }
                    for piece, shown in zip(visit["parts"], lengths, strict=True)
                ],
            }
        )
    return {
        "seconds": found["seconds"],
        "minutes": sum(kind_minutes.values()),
        "explained_share": found["explained_share"],
        "unknown_seconds": found["by_reason"]["unknown"],
        "by_reason": [
            {"reason": k, "label": KINDS[k], "seconds": found["by_reason"][k], "minutes": kind_minutes[k]}
            for k in kinds
        ],
        "visits": shown_visits,
    }


def summary_for_console(found: dict) -> dict:
    """Totals over several tickets, as the Run review page shows them: each reason's time in whole
    minutes that add up to the whole, and its share."""
    kinds = list(REASONS)
    shown = minutes([found["by_reason"][k] for k in kinds])
    whole = found["seconds"]
    return {
        "tickets": found["tickets"],
        "seconds": whole,
        "minutes": sum(shown),
        "explained_share": found["explained_share"],
        "target": TARGET,
        "unknown_minutes": shown[kinds.index("unknown")],
        "ready_minutes": sum(shown[kinds.index(k)] for k in READY_TIME),
        "ready_share": round(found["ready_time"] * 100 / whole, 1) if whole else None,
        "by_reason": [
            {
                "reason": k,
                "label": KINDS[k],
                "seconds": found["by_reason"][k],
                "minutes": m,
                "share": round(found["by_reason"][k] * 100 / whole, 1) if whole else None,
            }  # fmt: skip
            for k, m in zip(kinds, shown, strict=True)
        ],
    }


def of_ticket(conn: sqlite3.Connection, ticket_id: int, state: str) -> dict | None:
    """A ticket's time in Up next, as its page shows it, with the factory's clock it is told on
    (`zone`). None for a ticket never in Up next, and for one that left it before reasons were kept:
    all of its time would be unknown."""
    if state != "ready" and not conn.execute("SELECT 1 FROM queue_waits WHERE ticket_id = ?", (ticket_id,)).fetchone():
        return None
    phases = conn.execute(
        "SELECT at, state FROM ticket_phases WHERE ticket_id = ? ORDER BY id", (ticket_id,)
    ).fetchall()
    zone = clock.of(conn)
    found = visits(conn, ticket_id, phases, now())
    if not found:
        return None
    return for_console(found, zone, clock.now(zone).date().isoformat()) | {"zone": clock.says(zone)}
