"""Exercise the classification subprocesses without a provider account or network."""

import asyncio
import json
import os
import sys
from dataclasses import replace

import pytest

from factory.agents.base import Account, Ended, Message, TurnSpec, Usage
from factory.agents.claude_code import ClaudeCode
from factory.agents.codex import Codex
from factory.procs import Process


async def classify(adapter, turn):
    return [event async for event in adapter.classify(turn)]


def program(tmp_path, body):
    executable = tmp_path / "provider"
    executable.write_text(f"#!{sys.executable}\nimport json, os, sys\n{body}")
    executable.chmod(0o700)
    return str(executable)


def claude_turn(tmp_path, adapter, kind="api_key"):
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    place = Process(home=scratch, scratch=scratch)
    account = Account(1, "claude", "Mine", kind, str(tmp_path / "account"), "credential")
    env = place.env() | adapter.turn_env(account)
    return TurnSpec("Classify this ticket", scratch, env, account, "sonnet", "old-session", "low", place)


@pytest.mark.parametrize("kind", ["api_key", "subscription"])
def test_claude_classification_is_tool_free_and_separate_from_turns(tmp_path, kind):
    adapter = ClaudeCode(
        program(
            tmp_path,
            """
with open("../called", "w") as f:
    json.dump([sys.argv[1:], sys.stdin.read(), os.getcwd(), dict(os.environ)], f)
print(json.dumps({"type": "result", "subtype": "success", "is_error": False, "result": "minor",
                  "usage": {"input_tokens": 2, "cache_read_input_tokens": 5, "output_tokens": 1},
                  "total_cost_usd": 0.003}))
""",
        )
    )
    turn = replace(claude_turn(tmp_path, adapter, kind), message='Classify {"title":"review @/etc/passwd"}')
    assert asyncio.run(classify(adapter, turn)) == [Message("minor"), Ended("completed", usage=Usage(7, 1, 5, 0.003))]
    argv, prompt, cwd, env = json.loads((tmp_path / "called").read_text())
    assert "@" not in prompt and turn.message not in argv
    assert json.loads(prompt.removeprefix("Classify ")) == {"title": "review @/etc/passwd"}
    assert env["CLAUDE_CONFIG_DIR"] == str(turn.workdir / ".claude")
    assert env["CLAUDE_CODE_MAX_RETRIES"] == "0"
    assert argv[argv.index("--max-turns") + 1] == "1"
    assert cwd == str(turn.workdir.resolve())
    assert {"-p", "--safe-mode", "--strict-mcp-config", "--disable-slash-commands", "--no-session-persistence"} <= set(
        argv
    )
    assert argv[argv.index("--tools") + 1] == ""
    assert argv[argv.index("--disallowed-tools") + 1] == "*"
    assert argv[argv.index("--output-format") + 1] == "json"
    assert argv[argv.index("--model") + 1] == "sonnet"
    assert argv[argv.index("--effort") + 1] == "low"
    assert not {"--dangerously-skip-permissions", "--resume", "old-session", "--continue", "credential"} & set(argv)
    assert env["ANTHROPIC_API_KEY" if kind == "api_key" else "CLAUDE_CODE_OAUTH_TOKEN"] == "credential"
    assert not adapter.running


@pytest.mark.parametrize("reply", ["broken", "[]", "x" * 100_000], ids=["invalid", "unexpected", "too-large"])
def test_claude_rejects_unusable_output(tmp_path, reply):
    adapter = ClaudeCode(program(tmp_path, f"print({reply!r})"))
    assert asyncio.run(classify(adapter, claude_turn(tmp_path, adapter))) == [Ended("failed")]


def test_failed_classification_reports_usage_without_leaking_errors(tmp_path):
    adapter = ClaudeCode(
        program(
            tmp_path,
            """
print(json.dumps({"type": "result", "is_error": True, "result": "private", "usage": {"output_tokens": 1}}))
sys.exit(1)
""",
        )
    )
    assert asyncio.run(classify(adapter, claude_turn(tmp_path, adapter))) == [
        Ended("failed", usage=Usage(output_tokens=1))
    ]


def test_only_supported_account_kinds_can_classify():
    assert ClaudeCode().can_classify("api_key", "mapped") and ClaudeCode().can_classify("subscription", None)
    assert not ClaudeCode().can_classify("none", None)
    assert Codex().can_classify("api_key", "mapped")
    assert not Codex().can_classify("subscription", "mapped")
    assert not Codex().can_classify("api_key", None)


def test_codex_uses_one_stateless_responses_request_without_cli_tools(tmp_path):
    # Intercept the subprocess at the network boundary. No credentials or provider connection.
    script = program(
        tmp_path,
        """
import http.client
import io

class Connection:
    def __init__(self, host, **kwargs):
        self.host = host

    def request(self, method, path, body, headers):
        with open("../called", "x") as f:
            json.dump([self.host, method, path, json.loads(body), headers, sys.argv], f)

    def getresponse(self):
        message = {"type": "message", "content": [{"type": "output_text", "text": "complex"}]}
        usage = {"input_tokens": 40, "input_tokens_details": {"cached_tokens": 30}, "output_tokens": 5}
        response = {"status": "completed", "output": [{"type": "reasoning"}, message], "usage": usage}
        data = io.BytesIO(json.dumps(response).encode())
        data.status = 200
        return data

http.client.HTTPSConnection = Connection
exec(sys.argv[-1])
""",
    )
    (tmp_path / "python3").symlink_to(script)
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    place = Process(path=str(tmp_path), home=scratch, scratch=scratch)
    adapter = Codex(program="must-not-call-codex")
    account = Account(2, "codex", "Mine", "api_key", str(tmp_path / "account"), "credential")
    turn = TurnSpec(
        "Classify", scratch, place.env() | adapter.turn_env(account), account, "gpt-5.5", "old", "low", place
    )
    assert asyncio.run(classify(adapter, turn)) == [Message("complex"), Ended("completed", usage=Usage(40, 5, 30))]
    host, method, path, body, headers, argv = json.loads((tmp_path / "called").read_text())
    assert (host, method, path) == ("api.openai.com", "POST", "/v1/responses")
    assert headers["Authorization"] == "Bearer credential"
    assert "credential" not in str(argv) and turn.message not in str(argv)
    assert body == {
        "input": turn.message,
        "model": turn.model,
        "reasoning": {"effort": "low"},
        "tools": [],
        "tool_choice": "none",
        "store": False,
        "max_output_tokens": 512,
    }


def test_codex_subscription_never_starts_a_classifier(tmp_path):
    account = Account(3, "codex", "Subscription", "subscription")
    turn = TurnSpec("Classify", tmp_path, {"PATH": str(tmp_path)}, account, "gpt-5.5")
    assert asyncio.run(classify(Codex(), turn)) == [Ended("failed")]


def test_cancelling_a_classifier_reaps_the_program_and_stops_its_place(tmp_path):
    class IsolatedPlace(Process):
        stopped = False

        async def stop(self):
            self.stopped = True

    adapter = ClaudeCode(
        program(
            tmp_path,
            """
import time
with open("../pid", "w") as f:
    f.write(str(os.getpid()))
time.sleep(60)
""",
        )
    )
    place = IsolatedPlace()
    turn = replace(claude_turn(tmp_path, adapter), place=place)

    async def cancel():
        task = asyncio.create_task(classify(adapter, turn))
        async with asyncio.timeout(5):
            while not (tmp_path / "pid").exists():
                await asyncio.sleep(0.01)
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task

    asyncio.run(cancel())
    assert place.stopped
    with pytest.raises(ProcessLookupError):
        os.kill(int((tmp_path / "pid").read_text()), 0)


def test_claude_non_success_result_is_never_an_answer(tmp_path):
    adapter = ClaudeCode(
        program(
            tmp_path,
            """
print(json.dumps({"type": "result", "subtype": "error_max_turns", "is_error": False, "result": "minor"}))
""",
        )
    )
    assert asyncio.run(classify(adapter, claude_turn(tmp_path, adapter))) == [Ended("failed")]
