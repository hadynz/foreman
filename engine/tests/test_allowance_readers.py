"""Exercise the installed clients' JSON protocols using stand-ins and disposable account folders."""

import asyncio
import gc
import json
import os
import sys
from dataclasses import replace
from pathlib import Path

import pytest

from factory.agents import allowance
from factory.agents.base import Account, LimitReached
from factory.agents.claude_code import ClaudeCode, Reader
from factory.agents.codex import Codex
from factory.procs import Process

TOKEN = "synthetic-token"
AUTH = json.dumps({"tokens": {"refresh_token": TOKEN}})
SHORT = {"window": "five_hour", "remaining": 71.5, "resets_at": "2027-01-15T08:00:00Z"}
WEEK = {"window": "seven_day", "remaining": 8, "resets_at": "2027-01-16T08:00:00Z"}


def setup(tmp_path, adapter, body):
    executable = tmp_path / "provider"
    executable.write_text(f"#!{sys.executable}\nimport json, os, sys, time\nfrom pathlib import Path\n{body}")
    executable.chmod(0o700)
    provider = adapter(str(executable))
    folder = tmp_path / "account"
    folder.mkdir()
    account = Account(1, provider.name, "Sub", "subscription", str(folder), TOKEN if adapter is ClaudeCode else AUTH)
    if adapter is Codex:
        (folder / "pasted-auth.json").write_text(AUTH)
        (folder / "auth.json").write_text(AUTH)
    return provider, account, Process(home=tmp_path, scratch=tmp_path)


# The server waits for requests and can send notifications between replies. The real Codex
# app-server may exit without answering if its stdin is closed before the second reply.
SERVER = """
def read():
    return json.loads(sys.stdin.readline())

def send(message):
    print(json.dumps(message), flush=True)

def reply(request, result):
    if 'request_id' in request:
        send({'type': 'control_response', 'response': {'subtype': 'success',
              'request_id': request['request_id'], 'response': result}})
    else:
        send({'id': request['id'], 'result': result})

init = read()
reply(init, {'account': 'private'})
send({'method': 'remoteControl/status/changed', 'params': {'private': True}})
request = read()
if request.get('method') == 'initialized':
    initialized = request
    request = read()
    assert 'id' not in initialized
Path('called').write_text(json.dumps([sys.argv[1:], dict(os.environ), init, request]))
"""


def read(tmp_path, adapter, body):
    provider, account, place = setup(tmp_path, adapter, SERVER + body)
    return asyncio.run(asyncio.wait_for(provider.read_allowance(account, place), 5))


def test_claude_asks_only_for_usage_and_keeps_only_plan_windows(tmp_path, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "personal")
    result = read(
        tmp_path,
        ClaudeCode,
        """
config = Path(os.environ["CLAUDE_CONFIG_DIR"])
assert config.is_dir() and not list(config.iterdir())
reply(request, {'session': {'total_cost_usd': 99}, 'subscription_type': 'pro',
    'rate_limits_available': True, 'rate_limits': {
        'five_hour': {'utilization': 28.5, 'resets_at': '2027-01-15T21:00:00.000+13:00'},
        'seven_day': {'utilization': 92, 'resets_at': '2027-01-16T08:00:00Z'},
        'seven_day_opus': {'utilization': 99, 'resets_at': '2027-01-16T08:00:00Z'},
        'extra_usage': {'private': 'secret'}}})
""",
    )
    assert result == [SHORT, WEEK]
    argv, env, init, request = json.loads((tmp_path / "called").read_text())
    assert env["HOME"] == str(tmp_path)
    assert env["CLAUDE_CONFIG_DIR"] != str(tmp_path / "account")
    assert not Path(env["CLAUDE_CONFIG_DIR"]).exists()
    assert env["CLAUDE_CODE_OAUTH_TOKEN"] == TOKEN and "ANTHROPIC_API_KEY" not in env
    assert TOKEN not in str(argv) and {"--safe-mode", "--no-session-persistence", "--strict-mcp-config"} <= set(argv)
    assert argv[argv.index("--input-format") + 1] == "stream-json"
    assert init["type"] == request["type"] == "control_request"
    assert init["request"]["subtype"] == "initialize"
    assert request["request"] == {"subtype": "get_usage", "skip_behaviors": True}


def test_codex_reads_plan_windows_by_duration_and_preserves_renewed_sign_in(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "personal")
    provider, account, place = setup(
        tmp_path,
        Codex,
        SERVER
        + """
assert initialized['method'] == 'initialized'
assert Path(os.environ['CODEX_HOME'], 'auth.json').read_text() == 'renewed'
reply(request, {'rateLimits': {'limitId': 'other'}, 'rateLimitsByLimitId': {
    'codex': {'limitId': 'codex', 'planType': 'plus', 'credits': {'balance': 'private'},
        'primary': {'usedPercent': 92, 'windowDurationMins': 10080, 'resetsAt': 1800086400},
        'secondary': {'usedPercent': 25, 'windowDurationMins': 300, 'resetsAt': 1800000000}},
    'review': {'primary': {'usedPercent': 100, 'windowDurationMins': 300, 'resetsAt': 1800000000}}}})
""",
    )
    (tmp_path / "account" / "auth.json").write_text("renewed")
    result = asyncio.run(asyncio.wait_for(provider.read_allowance(account, place), 5))
    assert result
    assert sorted(result, key=lambda row: row["window"]) == [SHORT | {"remaining": 75}, WEEK]
    argv, env, init, request = json.loads((tmp_path / "called").read_text())
    assert argv[0] == "app-server" and TOKEN not in str(argv) and "exec" not in argv
    assert env["CODEX_HOME"] == str(tmp_path / "account") and env["HOME"] == str(tmp_path)
    assert "OPENAI_API_KEY" not in env and "CODEX_API_KEY" not in env
    assert init["method"] == "initialize" and request["method"] == "account/rateLimits/read"


def test_codex_older_single_bucket_and_partial_read(tmp_path):
    assert read(
        tmp_path,
        Codex,
        """
assert Path(os.environ['CODEX_HOME'], 'auth.json').read_text() == Path('account/pasted-auth.json').read_text()
reply(request, {'rateLimits': {'primary': None,
    'secondary': {'usedPercent': 92, 'windowDurationMins': 10080, 'resetsAt': 1800086400}}})
""",
    ) == [WEEK]


@pytest.mark.parametrize("adapter", [ClaudeCode, Codex])
def test_no_probe_for_api_key_or_missing_account_folder(tmp_path, adapter):
    provider, account, place = setup(tmp_path, adapter, "Path('called').touch()")
    for other in (replace(account, kind="api_key"), replace(account, folder=None), replace(account, secret=None)):
        assert asyncio.run(provider.read_allowance(other, place)) is None
    assert not (tmp_path / "called").exists()


@pytest.mark.parametrize(
    ("adapter", "body"),
    [
        (ClaudeCode, "reply(request, {'rate_limits_available': False, 'rate_limits': None})"),
        (
            ClaudeCode,
            "reply(request, {'rate_limits_available': True, 'rate_limits': "
            "{'five_hour': {'utilization': 10, 'resets_at': 'secret'}}})",
        ),
        (ClaudeCode, "print('x' * 1000000)"),
        (ClaudeCode, "print('invalid: private')"),
        (Codex, "send({'id': request['id'], 'error': {'message': 'secret'}})"),
        (Codex, "reply(request, {'rateLimits': {'primary': {'usedPercent': True, 'windowDurationMins': 300}}})"),
        (Codex, "reply(request, {'rateLimits': {'primary': {'usedPercent': -1, 'resetsAt': 1800000000}}})"),
    ],
)
def test_unavailable_or_invalid_read_returns_nothing(tmp_path, adapter, body, capfd):
    assert read(tmp_path, adapter, "print('private', file=sys.stderr)\n" + body) is None
    assert capfd.readouterr() == ("", "")


def test_claude_never_sends_a_token_through_sudo_arguments(tmp_path, monkeypatch):
    provider, account, place = setup(tmp_path, ClaudeCode, "")
    place.agent_user = "another-user"
    monkeypatch.setattr(place, "command", lambda *_: pytest.fail("Would pass the token in argv"))
    assert asyncio.run(provider.read_allowance(account, place)) is None


def test_cancelled_read_stops_the_client_and_its_place(tmp_path, monkeypatch):
    monkeypatch.setattr(allowance, "STOP_TIMEOUT", 0.05, raising=False)
    provider, account, place = setup(
        tmp_path, Codex, SERVER + "Path('pid').write_text(str(os.getpid()))\ntime.sleep(30)"
    )

    async def stop():
        (tmp_path / "stopped").touch()
        await asyncio.Event().wait()

    async def cancel():
        place.stop = stop
        async with asyncio.timeout(5):
            task = asyncio.create_task(provider.read_allowance(account, place))
            while not (tmp_path / "pid").exists() and not task.done():
                await asyncio.sleep(0.01)
            task.cancel()
            done, _ = await asyncio.wait([task], timeout=1)
            assert task in done and task.cancelled()

    asyncio.run(cancel())
    assert (tmp_path / "stopped").exists()
    with pytest.raises(ProcessLookupError):
        os.kill(int((tmp_path / "pid").read_text()), 0)


INFO = {
    "status": "allowed_warning",
    "rateLimitType": "seven_day",
    "utilization": 0.92,
    "resetsAt": 1800086400,
    "unifiedWindows": {
        "five_hour": {"utilization": 0.285, "resetsAt": 1800000000},
        "seven_day": {"utilization": 0.92, "resetsAt": 1800086400},
    },
}


def test_claude_turn_supplies_both_windows_even_if_its_usage_read_lacks_profile_scope():
    events = Reader().read(json.dumps({"type": "rate_limit_event", "rate_limit_info": INFO}))
    assert len(events) == 1 and events[0].type == "allowance" and events[0].windows == [SHORT, WEEK]


def test_claude_single_window_event_preserves_existing_limit_handling():
    info = INFO | {"unifiedWindows": None, "status": "rejected"}
    events = Reader().read(json.dumps({"type": "rate_limit_event", "rate_limit_info": info}))
    assert events[-1] == LimitReached(WEEK["resets_at"])
    assert events[0].windows == [WEEK]


@pytest.mark.parametrize("used", [None, "secret", True, -1, 1.1, float("nan")])
def test_claude_ignores_invalid_event_fractions(used):
    info = INFO | {"unifiedWindows": {}, "utilization": used}
    assert Reader().read(json.dumps({"type": "rate_limit_event", "rate_limit_info": info})) == []


def test_existing_claude_sign_in_check_returns_allowance_without_a_second_turn(tmp_path):
    provider, account, place = setup(
        tmp_path,
        ClaudeCode,
        f"""
Path('called').touch(exist_ok=False)
print(json.dumps({{'type': 'rate_limit_event', 'rate_limit_info': {INFO!r}}}))
print(json.dumps({{'type': 'result', 'is_error': False}}))
""",
    )
    result = asyncio.run(provider.check(account, place.env(), place.scratch, place))
    assert result.ok and result.allowance == [SHORT, WEEK]


@pytest.mark.parametrize(
    "adapter, done",
    [
        (ClaudeCode, "{'type': 'result', 'is_error': False}"),
        (Codex, "{'type': 'turn.completed', 'usage': {}}"),
    ],
)
def test_a_check_that_stops_reading_early_leaves_no_program_unreaped(tmp_path, monkeypatch, adapter, done):
    """The program is still running when its answer arrives. The check stops it and waits for it, so
    nothing is left to be cleaned up after the loop is closed ("Event loop is closed")."""
    provider, account, place = setup(tmp_path, adapter, f"print(json.dumps({done}), flush=True)\ntime.sleep(30)")
    left = []
    monkeypatch.setattr(sys, "unraisablehook", left.append)
    result = asyncio.run(provider.check(account, place.env(), place.scratch, place))
    gc.collect()
    assert result.ok
    assert left == []


def test_malformed_rejection_reset_does_not_break_a_turn():
    info = {"status": "rejected", "rateLimitType": "five_hour", "utilization": 1, "resetsAt": 10**30}
    assert Reader().read(json.dumps({"type": "rate_limit_event", "rate_limit_info": info})) == [LimitReached()]
