"""What the provider actually reported, even when the requested settings differ."""

import json

from factory.agents import claude_code, codex
from factory.agents.base import event_data


def read(reader, *items):
    return [event for item in items for event in reader.read(json.dumps(item))]


def test_only_program_reported_settings_are_observed():
    init = {"type": "system", "subtype": "init", "session_id": "abc", "model": "opus", "effort": "max"}
    [start] = read(claude_code.Reader(), init)
    assert event_data(start) == {"agent_session_id": "abc", "model": "opus", "level": "max"}
    [start] = read(codex.Reader(), {"type": "thread.started", "thread_id": "def", "reasoning_effort": "low"})
    assert event_data(start) == {"agent_session_id": "def", "model": None, "level": "low"}
    [start] = read(claude_code.Reader(), init | {"model": {}, "effort": []})
    assert event_data(start) == {"agent_session_id": "abc", "model": None, "level": None}


def test_claude_matches_tool_results_by_id_without_persisting_outputs():
    use = {"type": "tool_use", "name": "Read"}
    result = {"type": "tool_result", "content": "private output"}
    events = read(
        claude_code.Reader(),
        {"type": "assistant", "message": {"content": [use | {"id": "a"}, use | {"id": "b"}]}},
        {"type": "user", "message": {"content": "go"}},
        {"type": "user", "message": {"content": [result | {"tool_use_id": "b", "is_error": True}]}},
        {"type": "user", "message": {"content": [result | {"tool_use_id": "a"}]}},
    )
    assert [event_data(e) for e in events] == [
        {"name": "Read", "tool_id": "a", "status": "started"},
        {"name": "Read", "tool_id": "b", "status": "started"},
        {"name": "Read", "tool_id": "b", "status": "failed"},
        {"name": "Read", "tool_id": "a", "status": "completed"},
    ]


def test_codex_tool_exit_and_status_are_distinct_from_the_turn_result():
    command = {"type": "command_execution", "command": "make", "id": "first"}
    events = read(
        codex.Reader(),
        {"type": "item.started", "item": command},
        {"type": "item.completed", "item": command | {"exit_code": 1, "status": "completed"}},
        {"type": "item.completed", "item": {"id": "second", "type": "mcp_tool_call", "status": "failed"}},
        {"type": "item.completed", "item": {"id": "third", "type": "tool_call"}},
    )
    assert [(event_data(e).get("tool_id"), event_data(e).get("status")) for e in events] == [
        ("first", "started"),
        ("first", "failed"),
        ("second", "failed"),
        ("third", "unknown"),
    ]


def test_reported_settings_follow_their_turn_and_never_fill_gaps_from_the_previous_turn(live):
    async def script(turn, sh):
        if not turn.agent_session_id:
            yield from_provider
            await sh("factory ask 'Continue?'")
        else:
            await sh("factory ask 'Any changes?'")

    [from_provider] = read(codex.Reader(), {"type": "turn.started", "model": "resolved", "reasoning_effort": "low"})
    live.fake.script = script
    live.fake.levels = ["high"]
    made = live.http.post(
        "/api/tickets",
        json={
            "project_id": live.project()["id"],
            "title": "Question",
            "wanted": "Ask me twice.",
            "start": True,
            "pick": {"agent": "fake", "model": "fake", "level": "high"},
        },
    ).json()["ticket"]
    tid = made["id"]
    live.wait(tid, "needs_owner")
    live.http.post(f"/api/tickets/{tid}/comments", json={"body": "Yes."}).raise_for_status()
    [session] = live.wait(tid, "needs_owner")["sessions"]
    result = live.http.get(f"/api/sessions/{session['id']}/events").json()
    assert result["turns"] == session["turns"]
    assert [(t["model"], t["level"], t["model_seen"], t["level_seen"]) for t in result["turns"]] == [
        ("fake", "high", "resolved", "low"),
        ("fake", "high", "fake", None),
    ]


def test_claude_main_assistant_can_identify_a_resolved_model_but_children_and_errors_cannot():
    message = {"type": "assistant", "message": {"model": "resolved", "content": []}}
    events = read(
        claude_code.Reader(),
        message | {"parent_tool_use_id": "worker"},
        message | {"message": {"model": "<synthetic>", "content": []}},
        message,
        message,
    )
    assert [event_data(e) for e in events] == [{"model": "resolved", "level": None}]
