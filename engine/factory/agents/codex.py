"""OpenAI Codex, driven one turn at a time through its own non-interactive mode.

A turn is `codex exec --json … -- <message>`, which prints one JSON object per line: the thread's
start, the items of the turn (messages, commands, file changes, other tools) and how the turn
ended. A later turn of the same thread adds `resume <its thread id>`. This adapter turns those
lines into the factory's events and reads nothing else of the program's.

Each account has its own folder (`CODEX_HOME`), so accounts never share a sign-in and a thread's
history stays with its account. An API key is passed in the turn's environment (`CODEX_API_KEY`,
which only `codex exec` reads). A ChatGPT subscription has no token to pass: its sign-in is the
`auth.json` that `codex login` writes, and Codex renews the tokens in that file about every eight
days, each renewal making the one before it useless. So the pasted file is never written over
`auth.json` turn after turn. The Engine writes it beside it (`files`), and the turn's command
copies it into place only when it is new or the owner has pasted another.

Seen live on Codex 0.172.0, with no sign-in and with a made-up API key: `thread.started`,
`turn.started`, the `error` lines that only say "Reconnecting…", the warning items, `turn.failed`
and its 401 message; `CODEX_API_KEY` being used and `OPENAI_API_KEY` in the environment not;
`auth.json` being written in `CODEX_HOME` by default, and its shape for an API key; the command
for a first and a later turn, with `-C` before `resume` and `--` before a message that starts
with a dash; a thread id that does not exist (no line at all, the reason on standard error).

From its source at tag `rust-v0.172.0`, not seen live: the items of a turn that works and
`turn.completed` (`codex-rs/exec/src/exec_events.rs`, `event_processor_with_jsonl_output.rs`); the
words of a usage limit and how its reset time is written (`codex-rs/protocol/src/error.rs`); the
words of a sign-in that cannot be renewed (`codex-rs/login/src/auth/manager.rs`); the shape of a
subscription's `auth.json` (`codex-rs/login/src/auth/storage.rs`); the time zone (`TZ`) deciding
how a reset time is written; the `usage` of `turn.completed` (input, cached input and output
tokens, and no cost in money). From its documentation (developers.openai.com/codex/auth and
/codex/auth/ci-cd-auth): copying `auth.json` to a server with no browser, and never writing an
older copy over it. Not run at all: a turn on a real account of either kind.

An account the owner gave no label is named by the email in its sign-in (`account_name`). That
rests on the id token of a subscription's `auth.json` being a JWT whose claims hold the account's
email. It was written from what is known of the program, not checked against that tag's source and
not seen live. A sign-in that is not shaped so names nothing, and the account takes its plain name.

The reasoning level is the program's `model_reasoning_effort` setting, given for one turn with
`-c`. Seen live on 0.172.0: the program starts a turn with that override, and does not refuse a
level it does not know, so the Engine checks the level itself (`factory.picks`). The names of the
levels were read from the program, not from a turn: which of them a given model takes is the
model's to say.
"""

from __future__ import annotations

import asyncio
import base64
import json
import re
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta, tzinfo
from pathlib import Path

from factory.agents import allowance, catalogue, test_commands
from factory.agents.base import (
    Account,
    AccountCheck,
    AgentEvent,
    Capabilities,
    Ended,
    LimitReached,
    Message,
    Reported,
    Started,
    ToolUsed,
    TurnSpec,
    Usage,
    count,
    reported,
)
from factory.agents.question import ask
from factory.procs import OWN, Place

NOT_INSTALLED = "Codex is not installed on this server."
SIGNED_OUT = (
    "Codex refused this account's sign-in. Check the API key, or sign in again and paste the new auth.json: "
    "a sign-in that is also used somewhere else stops working here."
)
NOT_A_SIGN_IN = (
    "That is not a ChatGPT sign-in. Paste the whole contents of the auth.json that `codex login` wrote "
    "after you signed in with ChatGPT."
)
LINE_LIMIT = 32 * 1024 * 1024  # one line can carry the whole output of a command

# codex exec has no tool-free mode. API keys can ask the Responses API directly from the
# account's isolated place. Use the workbench's Python, with no project imports or redirects.
RESPONSES = """
import http.client, os, sys

connection = http.client.HTTPSConnection("api.openai.com", timeout=15)
headers = {"Authorization": "Bearer " + os.environ["CODEX_API_KEY"], "Content-Type": "application/json"}
connection.request("POST", "/v1/responses", sys.stdin.buffer.read(), headers)
response = connection.getresponse()
if response.status != 200:
    sys.exit(1)
sys.stdout.buffer.write(response.read(65537))
"""

PASTED = "pasted-auth.json"  # the sign-in as the owner pasted it, written by the Engine before a turn
# Puts the pasted sign-in in place when it is new, and leaves alone the one Codex has renewed since.
SEED = (
    f'new="$CODEX_HOME/{PASTED}"; used="$new.used"; '
    'if [ -s "$new" ] && ! cmp -s "$new" "$used"; then cp "$new" "$CODEX_HOME/auth.json" && cp "$new" "$used"; fi; '
    'exec "$@"'
)

# The program gives no code for why a turn failed, only words. These are its words in 0.172.0.
LIMIT = re.compile(
    r"usage limit|out of credits|spend cap|spend limit|quota exceeded|rate limit|429 Too Many Requests", re.I
)
SIGN_IN = re.compile(
    r"401 Unauthorized|invalid_api_key|could not be refreshed|sign in again|Token data is not available|"
    r"Not logged in",
    re.I,
)
RESET = re.compile(
    r"[Tt]ry again at (?:([A-Z][a-z]{2}) (\d{1,2})(?:st|nd|rd|th), (\d{4}) )?(\d{1,2}):(\d{2}) ([AP]M)\b"
)
MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
TOOLS = ("command_execution", "file_change", "mcp_tool_call", "collab_tool_call", "web_search", "tool_call")


def _resets_at(said: str, now: datetime) -> str | None:
    """The reset time a usage limit names, as the store keeps times.

    The program writes it in its own time zone, to the minute: `try again at 3:05 PM.` when that
    is today, `Try again at Dec 21st, 2026 3:05 AM.` when it is not. `now` is the time in that zone."""
    found = RESET.search(said)
    if not found:
        return None
    month, day, year, hour, minute, half = found.groups()
    if month and month not in MONTHS:
        return None
    if not month and (now.hour, now.minute) == (0, 0):
        return None  # just past midnight, "today" may have been yesterday
    date = (int(year), MONTHS.index(month) + 1, int(day)) if month else (now.year, now.month, now.day)
    try:
        when = datetime(*date, int(hour) % 12 + (12 if half == "PM" else 0), int(minute), tzinfo=now.tzinfo)
    except ValueError:
        return None
    # The seconds are dropped from what the program writes, so the limit resets within the next minute.
    return (when + timedelta(minutes=1)).astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def ending(said: str, zone: tzinfo | None = None, failed: str | None = None) -> list[AgentEvent]:
    """How a turn that did not complete ended, told from what the program said about it.

    `zone` is the time zone the program writes times in, when that is known; without it a usage
    limit carries no reset time."""
    if LIMIT.search(said):
        return [LimitReached(_resets_at(said, datetime.now(zone)) if zone else None), Ended("limit", said)]
    if SIGN_IN.search(said):
        return [Ended("signed_out", SIGNED_OUT)]
    return [Ended("failed", failed or said)]


def _tool(item: dict) -> str:
    """A tool item in a few words: for a shell command, the command's first line."""
    kind = str(item.get("type", "tool"))
    if kind == "command_execution":
        command = str(item.get("command") or "").strip()
        return f"Shell: {command.splitlines()[0][:100]}" if command else "Shell"
    if kind == "file_change":
        paths = [str(change.get("path", "")) for change in item.get("changes") or [] if isinstance(change, dict)]
        more = f" and {len(paths) - 1} more" if len(paths) > 1 else ""
        return f"Edit: {paths[0][-100:]}{more}" if paths else "Edit"
    if kind == "mcp_tool_call":
        return f"{item.get('server', 'mcp')}.{item.get('tool', 'tool')}"
    if kind == "web_search":
        query = str(item.get("query") or "").strip()
        return f"Web search: {query.splitlines()[0][:100]}" if query else "Web search"
    return str(item.get("tool") or kind)


def _outcome(item: dict) -> str:
    """An item can end without succeeding. Keep missing outcomes distinct from success."""
    status, code = item.get("status"), item.get("exit_code")
    if status in ("cancelled", "canceled"):
        return "cancelled"
    if status in ("failed", "declined", "error") or item.get("error") or item.get("success") is False:
        return "failed"
    if type(code) is int:
        return "completed" if code == 0 else "failed"
    if status == "completed" or item.get("success") is True:
        return "completed"
    return "unknown"


def _usage(used: object) -> Usage | None:
    """What the turn used, from `turn.completed`. The program's input count already holds the
    tokens read from a cache. It reports no cost in money."""
    if not isinstance(used, dict):
        return None
    return Usage(
        count(used.get("input_tokens")),
        count(used.get("output_tokens")),
        count(used.get("cached_input_tokens")),
        cache_write_tokens=count(used["cache_write_input_tokens"]) if "cache_write_input_tokens" in used else None,
    )


def _pasted(secret: str | None) -> bool:
    """Is this the `auth.json` of a ChatGPT sign-in, with the token that renews it?"""
    try:
        return bool(json.loads(secret or "")["tokens"]["refresh_token"])
    except (ValueError, KeyError, TypeError):
        return False


class Reader:
    """Turns the program's lines into events, remembering what the ending needs to know."""

    def __init__(self, zone: tzinfo | None = None) -> None:
        self.zone = zone  # a reset time needs a time zone
        self.said = ""  # the last error the program reported; most are only "Reconnecting…"
        self.ended = False

    def read(self, line: str) -> list[AgentEvent]:
        try:
            item = json.loads(line)
        except ValueError:
            return []
        if not isinstance(item, dict):
            return []
        kind = item.get("type")
        if kind in ("thread.started", "turn.started"):
            model = reported(item.get("model"))
            level = reported(item.get("reasoning_effort")) or reported(item.get("model_reasoning_effort"))
            if kind == "thread.started":
                return [Started(str(item.get("thread_id", "")), model, level)]
            return [Reported(model, level)] if model or level else []
        if kind in ("item.started", "item.completed"):
            return self._item(item.get("item"), kind == "item.completed")
        if kind == "error":
            self.said = str(item.get("message") or self.said)
            return []
        if kind == "turn.completed":
            self.ended = True
            return [Ended("completed", usage=_usage(item.get("usage")))]
        if kind == "turn.failed":
            self.ended = True
            error = item.get("error")
            said = error.get("message") if isinstance(error, dict) else None
            return ending(str(said or self.said or "The turn failed."), self.zone)
        return []

    def _item(self, item: object, completed: bool) -> list[AgentEvent]:
        if not isinstance(item, dict):
            return []
        kind = item.get("type")
        if kind == "agent_message":
            text = str(item.get("text") or "").strip()
            return [Message(text)] if completed and text else []
        if kind in TOOLS:
            key = reported(item.get("id"))
            status = _outcome(item) if completed else "started" if key else "unknown"
            command = str(item.get("command") or "") if kind == "command_execution" and not completed else ""
            return [ToolUsed(_tool(item), key, status, test_commands.runner(command) if command else None)]
        return []  # reasoning, the to-do list, and warnings (items of type `error`)


class Codex:
    name = "codex"
    label = "Codex"
    # A usage limit arrives only as words. They usually name the reset time, which is read from them.
    can = Capabilities(typed_limit=False, limit_reset_time=True, stop=True, steer=False)
    kinds = [
        {
            "kind": "api_key",
            "label": "API key",
            "help": "Paste an OpenAI API key. Use is billed to that key.",
            "name": "Codex API key",
        },
        {
            "kind": "subscription",
            "label": "ChatGPT subscription",
            "help": "On a computer with a browser, run `mkdir ~/codex-factory && CODEX_HOME=~/codex-factory "
            "codex login` and sign in with ChatGPT. Paste the whole contents of `~/codex-factory/auth.json`, then "
            "delete that folder: a sign-in kept in two places stops working when one of them renews it.",
            "name": "Codex subscription",
        },
    ]

    # Suggested model IDs. Accounts can also use a deployment name or a newer model.
    models = [
        {"id": slug, "label": label, "default_level": default, "levels": ["low", "medium", "high", "xhigh", *extra]}
        for slug, label, default, extra in [
            ("gpt-6.3-astra", "GPT-6.3-Astra", "low", ["max", "ultra"]),
            ("gpt-6.2-sol", "GPT-6.2-Sol", "medium", ["max", "ultra"]),
            ("gpt-6.1-terra", "GPT-6.1 Terra", "low", ["max", "ultra"]),
            ("gpt-6-luna", "GPT-6-Luna", "medium", ["max"]),
            ("gpt-6.2-astra", "GPT-6.2-Astra", "low", ["max", "ultra"]),
            ("gpt-6.1-sol", "GPT-6.1-Sol", "medium", ["max", "ultra"]),
            ("gpt-6-astra", "GPT-6-Astra", "low", ["max", "ultra"]),
            ("gpt-6-sol", "GPT-6-Sol", "medium", ["max", "ultra"]),
            ("gpt-5.5", "GPT-5.5", "medium", []),
        ]
    ]
    any_model = True
    levels = ["minimal", "low", "medium", "high", "xhigh"]  # what its `model_reasoning_effort` setting takes

    def __init__(self, program: str = "codex") -> None:
        self.program = program
        self.catalogue = catalogue.Catalogue(catalogue.codex)
        self.running: dict[str, asyncio.subprocess.Process] = {}
        self.stopping: set[str] = set()

    def turn_env(self, account: Account) -> dict[str, str]:
        """What a turn's environment needs for this account: its folder and, for an API key, the key.

        The time zone is fixed so that the reset time in a usage-limit message can be read: the
        program writes it in local time and names no zone."""
        env = {"CODEX_HOME": account.folder or "", "TZ": "UTC"}
        if account.kind == "api_key":
            env["CODEX_API_KEY"] = account.secret or ""
        return env

    async def read_allowance(self, account: Account, place: Place) -> list[dict] | None:
        """Ask the account's Codex app-server for its default metered bucket, never a thread."""
        if (
            account.kind != "subscription"
            or not _pasted(account.secret)
            or not Path(account.folder or "").is_absolute()
        ):
            return None
        # The check already seeded auth.json. Never restore an older sign-in during an idle read.
        argv = [self.program, "app-server", "-c", 'cli_auth_credentials_store="file"']
        requests = [
            {"id": 1, "method": "initialize", "params": {"clientInfo": {"name": "foreman", "version": "1"}}},
            {"method": "initialized"},
            {"id": 2, "method": "account/rateLimits/read", "params": {}},
        ]
        reply = await allowance.query(place, argv, self.turn_env(account), requests)
        if not reply:
            return None
        buckets = reply.get("rateLimitsByLimitId")
        limits = buckets.get("codex") if isinstance(buckets, dict) and buckets else reply.get("rateLimits")
        if not isinstance(limits, dict) or limits.get("limitId") not in (None, "codex"):
            return None
        windows = []
        for key in ("primary", "secondary"):
            entry = limits.get(key)
            if not isinstance(entry, dict):
                continue
            minutes = entry.get("windowDurationMins")
            if minutes in (300, 10080):
                name = "five_hour" if minutes == 300 else "seven_day"
                if reading := allowance.window(name, entry.get("usedPercent"), entry.get("resetsAt")):
                    windows.append(reading)
        return windows or None

    def account_name(self, kind: str, secret: str) -> str | None:
        """The account's own name, where the sign-in as it was pasted carries one; None where it does not.

        A ChatGPT sign-in's `auth.json` holds an id token, and its claims hold the account's email.
        It is read from the file the owner pasted: nothing is asked of anyone, and the token's
        signature is not checked, since this only names the account. An API key carries no name."""
        if kind != "subscription":
            return None
        try:
            claims = str(json.loads(secret)["tokens"]["id_token"]).split(".")[1]
            said = json.loads(base64.urlsafe_b64decode(claims + "=" * (-len(claims) % 4)))
            email = said.get("email") or (said.get("https://api.openai.com/profile") or {}).get("email")
        except (ValueError, KeyError, TypeError, IndexError, AttributeError):
            return None
        plain = isinstance(email, str) and email.isprintable() and "@" in email.strip()
        return email.strip() if plain else None

    def files(self, account: Account) -> dict[str, str]:
        """What to write in the account's folder before a turn: a subscription's sign-in, as pasted.

        Not as `auth.json` itself, which Codex rewrites when it renews the sign-in (see `SEED`)."""
        return {PASTED: account.secret or ""} if account.kind == "subscription" else {}

    def argv(self, turn: TurnSpec) -> list[str]:
        # No approval questions and no sandbox of the program's own: nobody is there to answer, and
        # what bounds the agent is where it runs and the credentials it does not hold.
        argv = [
            self.program,
            "exec",
            "--json",
            "--dangerously-bypass-approvals-and-sandbox",
            "--skip-git-repo-check",
            "-C",
            str(turn.workdir),
        ]
        if turn.model:
            argv += ["-m", turn.model]
        if turn.level:  # a setting, not a flag of its own; the value is read as TOML, so it is quoted
            argv += ["-c", f'model_reasoning_effort="{turn.level}"']
        if turn.agent_session_id:
            argv += ["resume", turn.agent_session_id]
        argv += ["--", turn.message]
        if turn.account.kind == "subscription":
            argv = ["sh", "-c", SEED, "sh", *argv]
        return argv

    def can_classify(self, kind: str, model: str | None) -> bool:
        return kind == "api_key" and bool(model)

    async def classify(self, turn: TurnSpec) -> AsyncIterator[AgentEvent]:
        """Ask once, without a conversation, tool definitions or an agent process."""
        if not self.can_classify(turn.account.kind, turn.model):
            yield Ended("failed")
            return
        request = {
            "input": turn.message,
            "model": turn.model,
            "tools": [],
            "tool_choice": "none",
            "store": False,
            "max_output_tokens": 512,
        }
        if turn.level:
            request["reasoning"] = {"effort": turn.level}
        ok, item = await ask(turn, ["python3", "-I", "-c", RESPONSES], json.dumps(request))
        usage = None
        used = item.get("usage")
        if isinstance(used, dict):
            details = used.get("input_tokens_details")
            cached = count(details.get("cached_tokens")) if isinstance(details, dict) else 0
            usage = Usage(count(used.get("input_tokens")), count(used.get("output_tokens")), cached)
        output = item.get("output")
        if ok and item.get("status") == "completed" and isinstance(output, list):
            messages = [part for part in output if not isinstance(part, dict) or part.get("type") != "reasoning"]
            match messages:
                case [{"type": "message", "content": [{"type": "output_text", "text": str(text)}]}]:
                    yield Message(text)
                    yield Ended("completed", usage=usage)
                    return
        yield Ended("failed", usage=usage)

    async def run_turn(self, turn: TurnSpec) -> AsyncIterator[AgentEvent]:
        argv, env, cwd = turn.place.command(self.argv(turn), turn.env, turn.workdir)
        try:
            proc = await asyncio.create_subprocess_exec(
                *argv,
                cwd=cwd,
                env=env,
                stdin=asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                limit=LINE_LIMIT,
            )
        except FileNotFoundError:
            yield Ended("failed", NOT_INSTALLED)
            return
        zone = UTC if turn.env.get("TZ") == "UTC" else None
        reader, session_id = Reader(zone=zone), turn.agent_session_id
        # The program logs to standard error all through a turn. Read it meanwhile, or it fills and blocks.
        logged = asyncio.create_task(proc.stderr.read())
        try:
            async for raw in proc.stdout:
                for event in reader.read(raw.decode(errors="replace")):
                    if isinstance(event, Started):
                        session_id = event.agent_session_id
                        self.running[session_id] = proc
                    yield event
            errors = (await logged).decode(errors="replace").strip()
            code = await proc.wait()
        finally:
            logged.cancel()
            stopped = bool(session_id) and session_id in self.stopping
            if session_id:
                self.running.pop(session_id, None)
                self.stopping.discard(session_id)
            if proc.returncode is None:
                proc.kill()
            if not reader.ended:  # cut off, or it broke: whatever it left running where it ran is stopped
                await turn.place.stop()
            await proc.wait()  # reap it: a program left unreaped outlives the loop that started it
        if reader.ended:
            return
        logged_last = errors.splitlines()[-1] if errors else ""
        last = reader.said or logged_last or f"it exited with code {code}"
        # Only the last line: the program's own log can name a missing file for other reasons.
        missing = code == 127 or "command not found" in logged_last or "No such file" in logged_last
        if stopped:
            yield Ended("stopped")
        elif missing:
            yield Ended("failed", NOT_INSTALLED)
        else:
            for event in ending(last, zone, f"Codex stopped without a result: {last}"):
                yield event

    async def stop(self, agent_session_id: str) -> None:
        proc = self.running.get(agent_session_id)
        if proc and proc.returncode is None:
            self.stopping.add(agent_session_id)
            proc.terminate()

    async def check(
        self, account: Account, env: dict[str, str] | None = None, workdir: Path | None = None, place: Place = OWN
    ) -> AccountCheck:
        """Does this account answer? Runs one tiny real turn, since nothing less proves it.

        `workdir` is a folder of `place` that the program can be started in. A subscription's
        pasted sign-in (`files`) must be in the account's folder already."""
        if account.kind == "subscription" and not _pasted(account.secret):
            return AccountCheck(False, NOT_A_SIGN_IN)
        turn = TurnSpec(
            "Reply with the single word: ok",
            workdir or Path("/"),
            {**(env or {}), **self.turn_env(account)},
            account,
            place=place,
        )
        async for event in self.run_turn(turn):
            if isinstance(event, Ended):
                if event.reason == "completed":
                    return AccountCheck(True, "It answered.")
                return AccountCheck(False, event.error or f"The check ended: {event.reason}.")
        return AccountCheck(False, "Codex gave no answer.")
