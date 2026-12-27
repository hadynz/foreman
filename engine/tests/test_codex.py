"""Codex's lines become the factory's events.

The signed-out lines are as Codex 0.172.0 printed them, with no sign-in and with a made-up API
key. The lines of a turn that works and the words of a usage limit follow its source at that
version and have not been seen live.
"""

import asyncio
import base64
import json
import subprocess
from datetime import UTC, datetime

from factory.agents.base import Account, Ended, LimitReached, Message, Started, ToolUsed, TurnSpec, Usage
from factory.agents.codex import NOT_A_SIGN_IN, PASTED, SEED, SIGNED_OUT, Codex, Reader, _resets_at


def read(*items: dict, reader: Reader | None = None) -> list:
    reader = reader or Reader()
    return [event for item in items for event in reader.read(json.dumps(item))]


START = {"type": "thread.started", "thread_id": "0199a213-81c0-7800-8aa1-bbab2a035a53"}
SIGN_IN = json.dumps(
    {"auth_mode": "chatgpt", "tokens": {"id_token": "a.b.c", "access_token": "x", "refresh_token": "y"}}
)

# What `codex exec --json` printed with an empty CODEX_HOME (some of the "Reconnecting" lines left out).
NOT_SIGNED_IN = """
{"type":"thread.started","thread_id":"01a29124-92c9-7422-bcc6-022fa8e9f0bb"}
{"type":"turn.started"}
{"type":"error","message":"Reconnecting... 2/5 (unexpected status 401 Unauthorized: Missing bearer or basic authentication in header, url: wss://api.openai.com/v1/responses, cf-ray: a6cafef72e68d9b7-AKL)"}
{"type":"item.completed","item":{"id":"item_0","type":"error","message":"Falling back from WebSockets to HTTPS transport. unexpected status 401 Unauthorized: Missing bearer or basic authentication in header, url: wss://api.openai.com/v1/responses, cf-ray: a6caff1f0e13a6d2-AKL"}}
{"type":"error","message":"Reconnecting... 1/5 (unexpected status 401 Unauthorized: Missing bearer or basic authentication in header, url: https://api.openai.com/v1/responses, cf-ray: a6caff1f5f02a6d2-AKL, request id: req_a41971d9b6274d4d9b029013ef019871)"}
{"type":"error","message":"unexpected status 401 Unauthorized: Missing bearer or basic authentication in header, url: https://api.openai.com/v1/responses, cf-ray: a6caff4e49ef1880-AKL, request id: req_f42883dd136c4ed68c048e30575e8fef"}
{"type":"turn.failed","error":{"message":"unexpected status 401 Unauthorized: Missing bearer or basic authentication in header, url: https://api.openai.com/v1/responses, cf-ray: a6caff4e49ef1880-AKL, request id: req_f42883dd136c4ed68c048e30575e8fef"}}
"""  # noqa: E501

# The last line it printed with CODEX_API_KEY set to a key that does not exist.
WRONG_KEY = """{"type":"turn.failed","error":{"message":"unexpected status 401 Unauthorized: Incorrect API key provided: sk-not-a*****-key. You can find your API key at https://platform.openai.com/account/api-keys., url: https://api.openai.com/v1/responses, cf-ray: a6cb00e7df98d9af-AKL, request id: req_15f082e05d094025869601d8c008cab0, auth error: 401, auth error code: invalid_api_key"}}"""  # noqa: E501

# The words of `UsageLimitReachedError` for a Plus plan, when the limit resets on another day.
LIMIT = (
    "You’ve hit your usage limit. Upgrade to Pro (https://chatgpt.com/explore/pro), visit "
    "https://chatgpt.com/settings/usage to purchase more credits or try again at Dec 21st, 2026 3:05 AM."
)


def test_a_turn_that_completes():
    command = {"id": "item_1", "type": "command_execution", "command": "bash -lc 'factory ticket show\necho more'"}
    search = {"id": "item_4", "type": "web_search", "query": "codex exec json"}
    events = read(
        START,
        {"type": "turn.started"},
        {"type": "item.completed", "item": {"id": "item_0", "type": "reasoning", "text": "**Reading the ticket**"}},
        {
            "type": "item.started",
            "item": {**command, "aggregated_output": "", "exit_code": None, "status": "in_progress"},
        },
        {
            "type": "item.completed",
            "item": {**command, "aggregated_output": "ok", "exit_code": 0, "status": "completed"},
        },
        {
            "type": "item.completed",
            "item": {
                "id": "item_2",
                "type": "file_change",
                "changes": [{"path": "/w/a.py", "kind": "update"}, {"path": "/w/b.py", "kind": "add"}],
                "status": "completed",
            },
        },
        {"type": "item.started", "item": {"id": "item_3", "type": "mcp_tool_call", "server": "docs", "tool": "find"}},
        {"type": "item.completed", "item": {"id": "item_3", "type": "mcp_tool_call", "server": "docs", "tool": "find"}},
        {"type": "item.started", "item": search},
        {"type": "item.started", "item": {"id": "item_5", "type": "todo_list", "items": []}},
        {"type": "item.completed", "item": {"id": "item_6", "type": "agent_message", "text": " Done. "}},
        {
            "type": "turn.completed",
            "usage": {"input_tokens": 24763, "cached_input_tokens": 24448, "output_tokens": 122},
        },
    )

    assert events == [
        Started("0199a213-81c0-7800-8aa1-bbab2a035a53", None),
        ToolUsed("Shell: bash -lc 'factory ticket show", "item_1", "started"),
        ToolUsed("Shell: bash -lc 'factory ticket show", "item_1", "completed"),
        ToolUsed("Edit: /w/a.py and 1 more", "item_2", "completed"),
        ToolUsed("docs.find", "item_3", "started"),
        ToolUsed("docs.find", "item_3", "unknown"),
        ToolUsed("Web search: codex exec json", "item_4", "started"),
        Message("Done."),
        # What the turn used: the input already counts what was read from a cache, and no cost is reported.
        Ended("completed", usage=Usage(input_tokens=24763, output_tokens=122, cached_tokens=24448, cost_usd=None)),
    ]


def test_only_a_reported_model_is_recorded_as_observed():
    assert read(START) == [Started(START["thread_id"], None)]
    assert read(START | {"model": "gpt-5.5"}) == [Started(START["thread_id"], "gpt-5.5")]


def test_an_account_that_is_not_signed_in():
    reader = Reader()
    events = [event for line in NOT_SIGNED_IN.splitlines() for event in reader.read(line)]

    assert events == [Started("01a29124-92c9-7422-bcc6-022fa8e9f0bb", None), Ended("signed_out", SIGNED_OUT)]
    assert Reader().read(WRONG_KEY) == [Ended("signed_out", SIGNED_OUT)]


def test_a_sign_in_that_cannot_be_renewed_is_signed_out():
    said = (
        "Your access token could not be refreshed because your refresh token was already used. "
        "Please log out and sign in again."
    )

    assert read(START, {"type": "turn.failed", "error": {"message": said}})[-1] == Ended("signed_out", SIGNED_OUT)


def test_a_usage_limit_carries_its_reset_time_when_the_time_zone_is_known():
    failed = {"type": "turn.failed", "error": {"message": LIMIT}}

    assert read(START, failed, reader=Reader(zone=UTC))[1:] == [
        LimitReached("2026-12-21T03:06:00Z"),
        Ended("limit", LIMIT),
    ]
    assert read(START, failed)[1:] == [LimitReached(None), Ended("limit", LIMIT)]


def test_a_reset_time_is_read_only_when_it_is_certain():
    now = datetime(2026, 12, 20, 9, 30, tzinfo=UTC)

    assert _resets_at("You’ve hit your usage limit. Try again at 3:05 PM.", now) == "2026-12-20T15:06:00Z"
    assert _resets_at("Switch to another model now, or try again at 12:30 AM.", now) == "2026-12-20T00:31:00Z"
    assert _resets_at("Try again at Jan 1st, 2027 12:00 PM.", now) == "2027-01-01T12:01:00Z"
    assert _resets_at("You’ve hit your usage limit. Try again later.", now) is None
    assert _resets_at("Try again at 11:59 PM.", datetime(2026, 12, 21, 0, 0, 20, tzinfo=UTC)) is None


def test_other_limits_have_no_reset_time():
    for said in (
        "Your workspace is out of credits. Add credits to continue.",
        "Quota exceeded. Check your plan and billing details.",
        "exceeded retry limit, last status: 429 Too Many Requests, request id: req_1",
    ):
        events = read({"type": "turn.failed", "error": {"message": said}}, reader=Reader(zone=UTC))
        assert events == [LimitReached(None), Ended("limit", said)]


def test_any_other_error_fails_with_what_the_program_said():
    said = "Selected model is at capacity. Please try a different model."
    events = read(START, {"type": "error", "message": said}, {"type": "turn.failed", "error": {"message": said}})

    assert events[1:] == [Ended("failed", said)]
    assert read({"type": "error", "message": "It broke."}, {"type": "turn.failed"}) == [Ended("failed", "It broke.")]


def test_lines_that_are_not_events_are_ignored():
    reader = Reader()

    assert reader.read("not json") == [] and reader.read("[1, 2]") == [] and reader.read('{"type": "other"}') == []
    assert reader.read('{"type": "item.completed", "item": "x"}') == []
    assert reader.read('{"type": "error", "message": "Reconnecting... 2/5"}') == []
    assert not reader.ended


def test_the_command_for_a_first_and_a_later_turn(tmp_path):
    adapter = Codex()
    account = Account(1, "codex", "Mine", "api_key", str(tmp_path), "sk-test")
    first = TurnSpec("- Do it.", tmp_path, {}, account)
    later = TurnSpec("Carry on.", tmp_path, {}, account, model="gpt-5.5", agent_session_id="abc-123")

    assert adapter.argv(first) == [
        "codex",
        "exec",
        "--json",
        "--dangerously-bypass-approvals-and-sandbox",
        "--skip-git-repo-check",
        "-C",
        str(tmp_path),
        "--",
        "- Do it.",
    ]
    assert adapter.argv(later)[7:] == ["-m", "gpt-5.5", "resume", "abc-123", "--", "Carry on."]


def test_a_subscription_turn_puts_its_sign_in_in_place_first(tmp_path):
    account = Account(2, "codex", "Sub", "subscription", str(tmp_path), SIGN_IN)
    argv = Codex().argv(TurnSpec("Do it.", tmp_path, {}, account))

    assert argv[:5] == ["sh", "-c", SEED, "sh", "codex"] and argv[-2:] == ["--", "Do it."]


def test_a_pasted_sign_in_replaces_only_one_it_was_not_copied_from(tmp_path):
    pasted, auth = tmp_path / PASTED, tmp_path / "auth.json"

    def turn() -> str:
        subprocess.run(["sh", "-c", SEED, "sh", "true"], env={"PATH": "/usr/bin:/bin", "CODEX_HOME": str(tmp_path)})
        return auth.read_text()

    pasted.write_text("first")
    assert turn() == "first"
    auth.write_text("renewed by Codex")
    assert turn() == "renewed by Codex"
    pasted.write_text("second")
    assert turn() == "second"


def test_each_kind_of_account_gets_its_own_credential_and_folder(tmp_path):
    adapter = Codex()
    key = Account(1, "codex", "Key", "api_key", str(tmp_path / "1"), "sk-test")
    sub = Account(2, "codex", "Sub", "subscription", str(tmp_path / "2"), SIGN_IN)

    assert adapter.turn_env(key) == {"CODEX_HOME": str(tmp_path / "1"), "TZ": "UTC", "CODEX_API_KEY": "sk-test"}
    assert adapter.turn_env(sub) == {"CODEX_HOME": str(tmp_path / "2"), "TZ": "UTC"}
    assert adapter.files(key) == {} and adapter.files(sub) == {PASTED: SIGN_IN}


def test_a_subscription_that_is_not_a_sign_in_is_refused_before_any_turn(tmp_path):
    adapter = Codex(program="no-such-program")
    for secret in ("sk-test", '{"auth_mode": "apikey", "OPENAI_API_KEY": "sk-test"}', "[]", None):
        check = asyncio.run(adapter.check(Account(2, "codex", "Sub", "subscription", str(tmp_path), secret)))
        assert (check.ok, check.message) == (False, NOT_A_SIGN_IN)


def sign_in(claims: object) -> str:
    """A made-up ChatGPT sign-in whose id token holds these claims. Nothing in it is real."""
    part = base64.urlsafe_b64encode(json.dumps(claims).encode()).decode().rstrip("=")
    return json.dumps({"tokens": {"id_token": f"e30.{part}.made-up", "access_token": "x", "refresh_token": "y"}})


def test_a_subscription_is_named_by_the_email_in_its_sign_in_and_nothing_else_is():
    adapter = Codex()
    assert adapter.account_name("subscription", sign_in({"email": " sam@example.com "})) == "sam@example.com"
    profile = {"https://api.openai.com/profile": {"email": "sam@example.com"}}
    assert adapter.account_name("subscription", sign_in(profile)) == "sam@example.com"
    # No email, one that is no address, claims that are no object, a token that is no token, no sign-in at all.
    nameless = (sign_in({}), sign_in({"email": "sam"}), sign_in({"email": 7}), sign_in([]), SIGN_IN, "sk-test", "[]")
    for secret in nameless:
        assert adapter.account_name("subscription", secret) is None, secret
    assert adapter.account_name("api_key", sign_in({"email": "sam@example.com"})) is None  # a key carries no name
