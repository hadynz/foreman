"""A stand-in agent that follows a script and calls no model.

Tests use it so the Engine can be tested end to end without a model. In development mode the
owner can use it to try the factory with no account: its built-in script makes one small change.
A script runs real shell commands in the session's working copy, with the session's own
environment, so the push gate and the `factory` command are exercised for real.
"""

from __future__ import annotations

import asyncio
import json
import shlex
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from pathlib import Path

from factory.agents.base import (
    Account,
    AccountCheck,
    AgentEvent,
    Capabilities,
    Ended,
    Message,
    Started,
    ToolUsed,
    TurnSpec,
    Usage,
)
from factory.procs import OWN, CommandFailed, Place, Result

Shell = Callable[[str], Awaitable[Result]]
Script = Callable[[TurnSpec, Shell], AsyncIterator[AgentEvent]]


# What every turn of the fake agent says it used. Made up, and small: it calls no model. It is
# there so that cost shows something in development mode and in tests.
USAGE = Usage(input_tokens=1200, output_tokens=300, cached_tokens=900, cost_usd=0.01)
DEMO_PAUSE = 0.7  # seconds between the built-in script's steps, so an owner can watch it work


async def explore(sh: Shell, ticket: str) -> AsyncIterator[AgentEvent]:
    """The built-in script for an idea: read the working copy, and publish a finding that names what
    was read and the commit it was read at. It shows that an idea of a project is explored in that
    project's code, and that each round reads the newest main branch."""
    yield ToolUsed("git ls-files")
    files = (await sh("git ls-files | head -n 20")).out.split()
    commit = (await sh("git log -1 --format='%h %s'")).out.strip()
    where = ticket.split("\n", 2)[1].strip()
    listed = "\n".join(f"- `{name}`" for name in files) or "- (no files)"
    round_ = {
        "kind": "finding",
        "summary": f"The stand-in agent read {len(files)} files at commit {commit}."[:600],
        "body": f"## How it works today\n\n{where}\n\nThe files read:\n\n{listed}\n\n"
        "The stand-in agent calls no model: it reads and lists, and understands nothing.",
        "brief": f"**Today:** read at {commit}.\n\n**Left for the plan:** everything.",
        "ready": False,
    }
    yield ToolUsed("factory round publish")
    await sh(f"cat > .git/factory-round.json <<'JSON'\n{json.dumps(round_)}\nJSON")
    await sh("factory round publish --file .git/factory-round.json")
    yield Message("I published a round and am ending my turn.")


async def demo(turn: TurnSpec, sh: Shell, pause: float = DEMO_PAUSE) -> AsyncIterator[AgentEvent]:
    """The built-in script: read the ticket, then either ask a question or make one small change. An
    idea is explored instead (`explore`)."""
    yield Message("Reading the ticket.")
    yield ToolUsed("factory ticket show")
    ticket = await sh("factory ticket show")
    await asyncio.sleep(pause)
    if ticket.out.split("\n", 2)[1:2] and ticket.out.split("\n", 2)[1].startswith("An idea"):
        async for event in explore(sh, ticket.out):
            yield event
        return
    if turn.agent_session_id is None and "question" in ticket.out.lower():
        yield ToolUsed("factory ask")
        await sh("factory ask " + shlex.quote("The ticket mentions a question, so here is one: shall I go ahead?"))
        yield Message("I asked the owner a question and am ending my turn.")
        return
    yield Message("Making a small change.")
    await asyncio.sleep(pause)
    yield ToolUsed("git commit")
    await sh("printf '%s\\n' 'A line added by the fake agent.' >> FACTORY-DEMO.md")
    await sh("git add -A && git commit -q -m 'Add a line to FACTORY-DEMO.md'")
    yield ToolUsed("git push")
    await sh("git push -q origin HEAD")
    await asyncio.sleep(pause)
    yield ToolUsed("factory change open")
    body = "Adds one line to FACTORY-DEMO.md.\n\n## Evidence\n\nDone. The fake agent ran no checks."
    await sh(f"printf '%s' {shlex.quote(body)} > .git/factory-change.md")
    await sh("factory change open --title 'Add a line to FACTORY-DEMO.md' --body-file .git/factory-change.md")
    await sh("factory report --done 'Opened the change.'")
    yield Message("The change is open.")


def steps(*commands: str) -> Script:
    """A script that runs these shell commands in order, for tests."""

    async def script(turn: TurnSpec, sh: Shell) -> AsyncIterator[AgentEvent]:
        for command in commands:
            yield ToolUsed(command.split()[0])
            await sh(command)

    return script


async def ignore(turn: TurnSpec, sh: Shell) -> AsyncIterator[AgentEvent]:
    """What it does when reminded to end with a report or a question: nothing, as an agent that ignores it."""
    return
    yield


class FakeAgent:
    name = "fake"
    label = "Fake agent"
    can = Capabilities(typed_limit=True, limit_reset_time=True, stop=False, steer=False)
    kinds: list[dict] = []  # no account of this kind can be added: development mode makes the only one
    models = [{"id": "fake", "label": "Fake"}]
    any_model = False
    levels: list[str] = []

    def __init__(self, script: Script = demo) -> None:
        self.script = script
        self.reminded: Script = ignore  # the turn after the factory's reminder (`factory.sessions.REMIND`)
        self.turns: list[TurnSpec] = []  # every turn it was asked to run, for tests to look at

    def turn_env(self, account: Account) -> dict[str, str]:
        return {}

    async def check(
        self, account: Account, env: dict[str, str] | None = None, workdir: Path | None = None, place: Place = OWN
    ) -> AccountCheck:
        return AccountCheck(True, "The fake agent is always available.")

    async def stop(self, agent_session_id: str) -> None:
        return None

    async def run_turn(self, turn: TurnSpec) -> AsyncIterator[AgentEvent]:
        self.turns.append(turn)

        async def sh(command: str) -> Result:
            return await turn.place.run(["sh", "-c", command], turn.env, turn.workdir)

        yield Started(turn.agent_session_id or f"fake-{uuid.uuid4().hex[:12]}", "fake")
        try:
            from factory.sessions import REMIND  # noqa: PLC0415 - the sessions module runs this agent

            script = self.reminded if REMIND in turn.message else self.script
            async for event in script(turn, sh):
                yield event
                if isinstance(event, Ended):
                    return
        except CommandFailed as failed:
            yield Message(f"$ {failed.argv[-1]}\n{failed.result.text}")
            yield Ended("failed", str(failed), USAGE)
            return
        yield Ended("completed", usage=USAGE)
