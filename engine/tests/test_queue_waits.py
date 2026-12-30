"""Why each ticket in Up next waits: the periods the Engine keeps on its passes, read back so that they
add up to each ticket's time in Up next, on the queue, the ticket's page, the Run review page and in
the run report."""

import pytest

from factory import engine as engine_module
from factory import queue_waits, work
from factory.modules.reviews import reviews


class Clock:
    """The time the Engine, the moves and the periods are kept by, moved on by hand."""

    def __init__(self) -> None:
        self.seconds = 0

    def __call__(self) -> str:
        hours, rest = divmod(self.seconds, 3600)
        return f"2026-12-29T{20 + hours:02d}:{rest // 60:02d}:{rest % 60:02d}Z"

    def go(self, seconds: int) -> str:
        self.seconds += seconds
        return self()


@pytest.fixture
def clock(monkeypatch) -> Clock:
    kept = Clock()
    for module in (engine_module, work, queue_waits):
        monkeypatch.setattr(module, "now", kept)
    monkeypatch.setattr(reviews, "now", kept)
    monkeypatch.setattr(reviews, "_since", lambda: "2026-12-29T00:00:00Z")
    return kept


def a_pass(engine) -> list[int]:
    """One pass of the Engine's queue, as its loop makes it: start what may start, then note what
    held each ticket still in Up next. The sessions it starts are only made, never run."""
    started = []
    engine._held, engine._blocked = {}, None
    while (session_id := engine._next_session()) is not None:
        started.append(session_id)
    engine._note_queue()
    return started


def finish(desk, ticket_id: int) -> None:
    """The ticket's session ends and the ticket is done: its slot is free."""
    with desk.store.write() as conn:
        conn.execute("UPDATE sessions SET state = 'done' WHERE ticket_id = ?", (ticket_id,))
        work.set_state(conn, ticket_id, "done")


def queue(desk) -> dict[str, dict]:
    return {t["key"]: t["queue_wait"] for t in desk.http.get("/api/tickets").json()["tickets"] if t["queue_wait"]}


def parts(view: dict) -> list[list[tuple[str, int]]]:
    return [[(p["label"], p["seconds"]) for p in visit["parts"]] for visit in view["up_next"]["visits"]]


def test_a_ticket_waits_for_a_prerequisite_then_a_slot_then_starts_through_a_restart_and_a_second_visit(desk, clock):
    with desk.store.write() as conn:
        conn.execute("UPDATE meta SET value = json_set(value, '$.slots', 1) WHERE key = 'settings'")
    project = desk.project()["id"]
    first = desk.ticket(project, "Add a dark theme")
    after = desk.ticket(project, "Show the theme on every report")
    other = desk.ticket(project, "Rename the billing tab")
    with desk.store.write() as conn:
        conn.execute("INSERT INTO ticket_deps (ticket_id, depends_on) VALUES (?, ?)", (after["id"], first["id"]))
    desk.engine.running_since = "2026-12-29T19:00:00Z"

    assert len(a_pass(desk.engine)) == 1  # the first ticket takes the only slot
    now = queue(desk)
    assert now[after["key"]] | {"since_clock": ""} == {
        "reason": "prerequisite", "detail": first["key"], "label": f"Waiting on {first['key']}",
        "since": "2026-12-29T20:00:00Z", "since_clock": "",
    }  # fmt: skip
    assert now[other["key"]]["label"] == "The only slot is busy"

    clock.go(40 * 60)
    a_pass(desk.engine)  # nothing changed: the same periods go on, marked as seen
    # The factory stops here, and is started again 52 seconds later: what was going ends where it
    # was last seen, and the time it was away is unknown.
    clock.go(52)
    desk.engine._queue_resumed = False
    desk.engine.running_since = clock()
    a_pass(desk.engine)

    clock.go(31 * 60 + 48)
    finish(desk, first["id"])  # the prerequisite is done: the waiting ticket starts, the other waits on
    assert len(a_pass(desk.engine)) == 1
    assert desk.view(after["id"])["state"] == "working"
    # A question for the owner: the ticket leaves its slot, and the other one starts.
    clock.go(18 * 60 + 25)
    with desk.store.write() as conn:
        conn.execute("UPDATE sessions SET state = 'done' WHERE ticket_id = ?", (after["id"],))
        work.set_state(conn, after["id"], "needs_owner")
    assert len(a_pass(desk.engine)) == 1

    view = desk.view(other["id"])
    assert view["state"] == "working"
    assert parts(view) == [[
        ("The only slot is busy", 40 * 60),
        ("Reason unknown", 52),
        ("The only slot is busy", 31 * 60 + 48 + 18 * 60 + 25),
    ]]  # fmt: skip
    view = desk.view(after["id"])
    assert parts(view) == [[
        (f"Waiting on {first['key']}", 40 * 60),
        ("Reason unknown", 52),
        (f"Waiting on {first['key']}", 31 * 60 + 48),
    ]]  # fmt: skip
    assert view["up_next"]["visits"][0]["parts"][1]["after_record"] is True  # after a restart

    # A second visit: the owner presses Start again, and its repository's checks cannot run.
    clock.go(3 * 60)
    with desk.store.write() as conn:
        work.set_state(conn, after["id"], "ready", "Sam")
        conn.execute(
            "UPDATE repos SET checks_stuck = 'Spending limit', checks_stuck_at = ?, checks_stuck_ticket = ?",
            (clock(), first["id"]),
        )
    clock.go(5)
    a_pass(desk.engine)
    assert queue(desk)[after["key"]]["reason"] == "repository"
    clock.go(17 * 60 + 45)
    with desk.store.write() as conn:
        conn.execute("UPDATE repos SET checks_stuck = NULL")
    finish(desk, other["id"])
    assert len(a_pass(desk.engine)) == 1

    view = desk.view(after["id"])
    assert view["state"] == "working"
    repo = desk.http.get("/api/projects").json()["projects"][-1]["repos"][0]["host_ref"]
    second = parts(view)[1]
    assert second == [
        ("Ready, not started yet", 5),  # entered while the Engine ran, before its next look
        (f"Repository on hold: checks of {repo} cannot run", 17 * 60 + 45),
    ]
    # Each visit's parts add up to it, and the visits to the ticket's whole time in Up next.
    up_next = view["up_next"]
    for visit in up_next["visits"]:
        assert sum(p["seconds"] for p in visit["parts"]) == visit["seconds"]
        assert sum(p["minutes"] for p in visit["parts"]) == visit["minutes"]
    assert up_next["seconds"] == (40 * 60 + 52 + 31 * 60 + 48) + (5 + 17 * 60 + 45)
    assert sum(r["minutes"] for r in up_next["by_reason"]) == up_next["minutes"] == 91
    assert up_next["explained_share"] == 99.0


def test_time_in_up_next_from_before_reasons_were_kept_is_unknown_and_not_shown_on_the_page(desk, clock):
    project = desk.project()["id"]
    ticket = desk.ticket(project, "Tidy the README")
    clock.go(25 * 60)
    with desk.store.write() as conn:
        work.set_state(conn, ticket["id"], "working")
        visits = queue_waits.visits(
            conn, ticket["id"], conn.execute("SELECT at, state FROM ticket_phases WHERE ticket_id = ?",
                                             (ticket["id"],)).fetchall(), clock()  # fmt: skip
        )
    assert [[(p["reason"], p["seconds"], p["after_record"]) for p in v["parts"]] for v in visits] == [
        [("unknown", 25 * 60, False)]
    ]
    assert desk.view(ticket["id"])["up_next"] is None  # nothing to show but unknown


def test_the_run_report_and_the_run_review_page_give_the_share_explained_and_the_ready_time(desk, clock):
    project = desk.project()["id"]
    story = desk.ticket(project, "Fix the export date format")["id"]
    old = desk.ticket(project, "Tidy the README")["id"]
    with desk.store.write() as conn:
        for at, ticket, state in (("2026-12-29T21:31:12Z", story, "working"), ("2026-12-29T20:10:00Z", old, "working")):
            conn.execute("INSERT INTO ticket_phases (ticket_id, at, state, by) VALUES (?, ?, ?, 'Factory')",
                         (ticket, at, state))  # fmt: skip
            conn.execute("UPDATE tickets SET state = ? WHERE id = ?", (state, ticket))
        for reason, detail, start, end in (
            ("prerequisite", "T-9", "2026-12-29T20:00:00Z", "2026-12-29T20:40:00Z"),
            ("prerequisite", "T-9", "2026-12-29T20:40:52Z", "2026-12-29T21:12:40Z"),
            ("slots", "3", "2026-12-29T21:12:40Z", "2026-12-29T21:31:05Z"),
            ("ready", "", "2026-12-29T21:31:05Z", "2026-12-29T21:31:12Z"),
        ):
            conn.execute(
                "INSERT INTO queue_waits (ticket_id, reason, detail, started_at, ended_at, seen_at) "
                "VALUES (?, ?, ?, ?, ?, ?)", (story, reason, detail, start, end, end),
            )  # fmt: skip
    clock.go(3 * 3600)
    with desk.store.read() as conn:
        report = reviews.report(conn)
    assert "- Up next time: 1h 41m 12s over 2 tickets" in report
    assert (
        "- Explained: 89.3% (5420 s of 6072 s); unknown 10m 52s. Target: at least 95% explained (not met)"
    ) in report
    assert "- Ready time (all slots busy, and ready but not started): 18m 32s (18.3%)" in report
    assert "a prerequisite ticket 1h 11m 48s (70.9%)" in report
    for line in (
        "    - 2026-12-29T20:00:00Z waiting on T-9, 40m 00s",
        "    - 2026-12-29T20:40:00Z reason unknown (after a restart of the factory), 52s",
        "    - 2026-12-29T21:12:40Z all 3 slots busy, 18m 25s",
        "    - 2026-12-29T21:31:05Z ready, not started yet, 7s",
        "    - These add up to 1h 31m 12s, its time in Up next this visit",
        "    - 2026-12-29T20:00:00Z reason unknown (no reason recorded), 10m 00s",
    ):
        assert line in report

    shown = desk.http.get("/api/reviews").json()["up_next"]
    assert shown["explained_share"] == 89.3 and shown["target"] == 95 and shown["tickets"] == 2
    assert shown["minutes"] == sum(r["minutes"] for r in shown["by_reason"]) == 101
    assert shown["ready_share"] == 18.3


def test_minutes_shown_add_up_to_the_rounded_whole():
    assert queue_waits.minutes([2400, 52, 1908, 1105, 7]) == [40, 1, 32, 18, 0]
    assert sum(queue_waits.minutes([29, 29, 29])) == 1


def test_a_time_on_the_factory_clock_is_told_in_twelve_hours_to_the_minute():
    from zoneinfo import ZoneInfo

    auckland = ZoneInfo("Pacific/Auckland")
    assert queue_waits.clock_time("2026-12-29T20:40:52Z", auckland, "2026-12-30") == "9:40 AM"
    assert queue_waits.clock_time("2026-12-30T00:02:10Z", auckland, "2026-12-30") == "1:02 PM"
    assert queue_waits.clock_time("2026-12-29T10:00:00Z", auckland, "2026-12-30") == "Dec 29, 11:00 PM"


def test_a_paused_queue_is_said_as_another_restriction_and_a_prerequisite_comes_before_it(desk, clock):
    project = desk.project()["id"]
    first = desk.ticket(project, "Add a dark theme")
    after = desk.ticket(project, "Show the theme on every report")
    with desk.store.write() as conn:
        conn.execute("INSERT INTO ticket_deps (ticket_id, depends_on) VALUES (?, ?)", (after["id"], first["id"]))
        conn.execute("UPDATE meta SET value = json_set(value, '$.paused', json('true')) WHERE key = 'settings'")
    assert a_pass(desk.engine) == []
    now = queue(desk)
    assert now[first["key"]]["label"] == "Queue paused" and now[first["key"]]["reason"] == "other"
    assert now[after["key"]]["label"] == f"Waiting on {first['key']}"
