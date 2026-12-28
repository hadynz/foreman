"""Claude Code's lines become the factory's events.

The start, signed-out assistant and result lines are as Claude Code 2.1.332 printed them. The
tool-use and rate-limit lines follow its documentation and have not been seen live.
"""

import json

from factory.agents.base import Account, Ended, LimitReached, Message, Started, ToolUsed, TurnSpec, Usage, Used
from factory.agents.claude_code import SIGNED_OUT, ClaudeCode, Reader


def read(*items: dict) -> list:
    reader = Reader()
    return [event for item in items for event in reader.read(json.dumps(item))]


INIT = {"type": "system", "subtype": "init", "session_id": "abc-123", "model": "claude-opus-5-5", "cwd": "/w"}


def test_a_turn_that_completes():
    events = read(
        {"type": "system", "subtype": "hook_started"},
        INIT,
        {"type": "assistant", "message": {"content": [{"type": "text", "text": " Reading the ticket. "}]}},
        {
            "type": "assistant",
            "message": {
                "content": [
                    {"type": "tool_use", "name": "Bash", "input": {"command": "factory ticket show\necho more"}},
                    {"type": "tool_use", "name": "Edit", "input": {"file_path": "a.py"}},
                ]
            },
        },
        {"type": "user", "message": {"content": [{"type": "tool_result", "content": "ok"}]}},
        {
            "type": "result",
            "subtype": "success",
            "is_error": False,
            "result": "Done.",
            "total_cost_usd": 0.0421,
            "usage": {
                "input_tokens": 12,
                "cache_creation_input_tokens": 300,
                "cache_read_input_tokens": 5000,
                "output_tokens": 240,
            },
        },
    )

    assert events == [
        Started("abc-123", "claude-opus-5-5"),
        Message("Reading the ticket."),
        ToolUsed("Bash: factory ticket show"),
        ToolUsed("Edit"),
        # Everything sent to the model is input, whether it was read from a cache, written to one or neither.
        Ended(
            "completed",
            usage=Usage(
                input_tokens=5312, output_tokens=240, cached_tokens=5000, cost_usd=0.0421, cache_write_tokens=300
            ),
        ),
    ]
    # A result line that reports nothing is no usage at all, not a usage of nothing.
    assert read({"type": "result", "subtype": "success", "is_error": False})[-1] == Ended("completed")


def reply(id: str, text: str, output: int, **more) -> dict:
    usage = {"input_tokens": 10, "cache_creation_input_tokens": 100, "cache_read_input_tokens": 1000}
    return {
        "type": "assistant",
        **more,
        "message": {"id": id, "content": [{"type": "text", "text": text}], "usage": usage | {"output_tokens": output}},
    }


def test_what_a_turn_has_used_so_far_comes_with_each_reply_of_the_model():
    """A turn cut off before its result line keeps what its replies had used (`Used`). A reply comes in
    several lines, each with the reply's usage as it stood: each reply counts once, as last seen."""
    events = read(
        INIT,
        reply("msg_1", "Reading.", 5),
        reply("msg_1", "Still the same reply.", 5),  # nothing new: no event
        reply("msg_1", "More of it.", 30),
        reply("msg_2", "A sub-agent's reply.", 7, parent_tool_use_id="tool_1"),
    )

    assert [e for e in events if isinstance(e, Used)] == [
        Used(Usage(input_tokens=1110, output_tokens=5, cached_tokens=1000, cache_write_tokens=100)),
        Used(Usage(input_tokens=1110, output_tokens=30, cached_tokens=1000, cache_write_tokens=100)),
        Used(Usage(input_tokens=2220, output_tokens=37, cached_tokens=2000, cache_write_tokens=200)),
    ]
    # No cost in money comes before the result line.
    assert all(e.usage.cost_usd is None for e in events if isinstance(e, Used))


def test_an_account_that_is_not_signed_in():
    events = read(
        INIT,
        {
            "type": "assistant",
            "error": "authentication_failed",
            "message": {"model": "<synthetic>", "content": [{"type": "text", "text": "Not logged in"}]},
        },
        {"type": "result", "subtype": "success", "is_error": True, "terminal_reason": "api_error", "result": "x"},
    )

    assert events[-1] == Ended("signed_out", SIGNED_OUT)


def test_a_usage_limit_carries_its_reset_time():
    events = read(
        INIT,
        {"type": "rate_limit_event", "rate_limit_info": {"status": "allowed_warning", "resetsAt": 1797800000}},
        {"type": "rate_limit_event", "rate_limit_info": {"status": "rejected", "resetsAt": 1797800000}},
        {"type": "result", "is_error": True, "result": "You've hit your session limit"},
    )

    assert events[1:] == [LimitReached("2026-12-20T20:53:20Z"), Ended("limit", "You've hit your session limit")]


def test_any_other_error_fails_with_what_the_program_said():
    events = read(INIT, {"type": "result", "is_error": True, "result": "The model is overloaded."})

    assert events[-1] == Ended("failed", "The model is overloaded.")


def test_lines_that_are_not_events_are_ignored():
    reader = Reader()

    assert reader.read("not json") == [] and reader.read("[1, 2]") == [] and reader.read('{"type": "other"}') == []
    assert not reader.ended


def test_the_command_for_a_first_and_a_later_turn(tmp_path):
    adapter = ClaudeCode()
    account = Account(1, "claude", "Mine", "api_key", str(tmp_path), "sk-test")
    first = TurnSpec("Do it.", tmp_path, {}, account)
    later = TurnSpec("Carry on.", tmp_path, {}, account, model="sonnet", agent_session_id="abc-123")

    assert adapter.argv(first)[:3] == ["claude", "-p", "Do it."] and "--resume" not in adapter.argv(first)
    assert adapter.argv(later)[-4:] == ["--resume", "abc-123", "--model", "sonnet"]
    assert "stream-json" in adapter.argv(first) and "--dangerously-skip-permissions" in adapter.argv(first)


def test_each_kind_of_account_gets_its_own_credential_and_folder(tmp_path):
    adapter = ClaudeCode()
    key = adapter.turn_env(Account(1, "claude", "Key", "api_key", str(tmp_path / "1"), "sk-test"))
    token = adapter.turn_env(Account(2, "claude", "Sub", "subscription", str(tmp_path / "2"), "tok-test"))

    assert key == {"CLAUDE_CONFIG_DIR": str(tmp_path / "1"), "ANTHROPIC_API_KEY": "sk-test"}
    assert token == {"CLAUDE_CONFIG_DIR": str(tmp_path / "2"), "CLAUDE_CODE_OAUTH_TOKEN": "tok-test"}
