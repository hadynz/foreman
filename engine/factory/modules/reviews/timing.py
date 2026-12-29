"""Compare elapsed Working intervals with recorded turn intervals, to the store's second."""

import sqlite3

from factory.store import seconds


def duration(value: int) -> str:
    hours, rest = divmod(value, 3600)
    minutes, secs = divmod(rest, 60)
    return " ".join(f"{n}{unit}" for n, unit in ((hours, "h"), (minutes, "m"), (secs, "s")) if n) or "0s"


def timed(turn: sqlite3.Row) -> bool:
    return bool(turn["started_at"] and turn["ended_at"] and turn["started_at"] <= turn["ended_at"])


def turn_time(count: int, work: int, missing: int) -> str:
    if not missing:
        return f"working for {duration(work)}"
    known = f"{duration(work)} in {count - missing} timed turns, " if count > missing else ""
    return f"working time unknown ({known}{missing} without complete timing)"


def coverage(working: list[tuple[str, str]], turns: list[sqlite3.Row]) -> str:
    """Count each second just once. A machine wait has a length but no position inside a turn."""
    if not working:
        return "Working elapsed unknown (no Working phase recorded)"
    elapsed = sum(seconds(start, end) for start, end in working)
    line = f"Working elapsed {duration(elapsed)}"
    if not turns or not all(timed(t) for t in turns):
        why = "incomplete turn timing" if turns else "no turns recorded"
        return f"{line}. Turn coverage and uncovered time unknown ({why})"

    # Merge overlapping turns before intersecting them with each visit to Working.
    intervals: list[tuple[str, str]] = []
    for start, end in sorted((t["started_at"], t["ended_at"]) for t in turns):
        if intervals and start <= intervals[-1][1]:
            start, previous = intervals.pop()
            end = max(previous, end)
        intervals.append((start, end))
    covered = sum(
        seconds(max(start, began), min(end, left))
        for start, end in intervals
        for began, left in working
        if start < left and end > began
    )
    line += f" = {duration(covered)} in recorded turns + {duration(elapsed - covered)} uncovered"
    union = sum(seconds(start, end) for start, end in intervals)
    overlap = sum(seconds(t["started_at"], t["ended_at"]) for t in turns) - union
    if union > covered:
        line += f". Turns outside Working {duration(union - covered)}"
    if overlap:
        line += f". Overlap counted once for coverage {duration(overlap)}"
    return line
