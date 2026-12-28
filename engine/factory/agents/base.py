"""What every agent adapter does, and the events it reports.

The Engine learns everything about a turn from these events. An adapter never asks the Engine to
read an agent's own files or its screen.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Protocol

from factory.procs import OWN, Place


@dataclass(frozen=True)
class Capabilities:
    """What an agent program can do, stated so the Engine never assumes."""

    typed_limit: bool = False  # a usage limit arrives as an event, not as words
    limit_reset_time: bool = False  # ...and says when it resets
    stop: bool = False  # a running turn can be stopped
    steer: bool = False  # a running turn can be given a new message


@dataclass(frozen=True)
class Account:
    id: int
    agent: str
    label: str
    kind: str  # api_key | subscription | none
    folder: str | None = None
    secret: str | None = None


@dataclass(frozen=True)
class AccountCheck:
    ok: bool
    message: str = ""
    allowance: list[dict] | None = None


@dataclass(frozen=True)
class TurnSpec:
    message: str
    workdir: Path
    env: dict[str, str]  # the whole environment of the turn: nothing else is passed on
    account: Account
    model: str | None = None  # None: the program's own default
    agent_session_id: str | None = None  # set when this turn continues an earlier one
    level: str | None = None  # the reasoning level; None: the program's own default
    # Where the turn's programs run. An adapter starts everything through it and never asks how.
    place: Place = OWN


# --- events -------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Started:
    agent_session_id: str
    model: str | None = None
    level: str | None = None
    type: str = field(default="started", init=False)


@dataclass(frozen=True)
class Reported:
    """Turn settings identified after startup. Missing fields leave earlier observations alone."""

    model: str | None = None
    level: str | None = None
    type: str = field(default="reported", init=False)


def reported(value: object) -> str | None:
    return value.strip() if isinstance(value, str) and value.strip() else None


@dataclass(frozen=True)
class ToolUsed:
    name: str
    tool_id: str | None = None
    status: str = "unknown"  # started, completed, failed, cancelled or unknown
    test_command: str | None = None
    type: str = field(default="tool", init=False)


@dataclass(frozen=True)
class Message:
    text: str
    type: str = field(default="message", init=False)


@dataclass(frozen=True)
class AllowanceRead:
    """Subscription windows reported during a turn, independent of a limit rejection."""

    windows: list[dict]
    type: str = field(default="allowance", init=False)


@dataclass(frozen=True)
class LimitReached:
    resets_at: str | None = None  # None when the program does not say
    type: str = field(default="limit", init=False)


ENDINGS = ("completed", "failed", "limit", "stopped", "signed_out")


@dataclass(frozen=True)
class Usage:
    """What a turn used, as the agent program itself reported it at the end of the turn.

    `input_tokens` is everything sent to the model, and `cached_tokens` the part of it that was
    read from a cache. `cache_write_tokens` is also part of input when reported. `cost_usd` is set
    only when the program reported a cost in money. List-price estimates are kept separately."""

    input_tokens: int = 0
    output_tokens: int = 0
    cached_tokens: int = 0
    cost_usd: float | None = None
    cache_write_tokens: int | None = None


def count(value: object) -> int:
    """A token count as a program reported it; anything that is not a whole number counts as none."""
    return value if isinstance(value, int) and not isinstance(value, bool) and value > 0 else 0


@dataclass(frozen=True)
class Used:
    """What the turn has used so far, while it runs: the totals up to now, as the program reported
    them message by message. The Engine keeps them on the turn as they come, so a turn cut off by a
    restart of the Engine keeps what it had used up to then. The figures at the end of the turn
    (`Ended.usage`) take their place. No cost in money comes this way: a program reports that only
    at the end of a turn."""

    usage: Usage
    type: str = field(default="used", init=False)


@dataclass(frozen=True)
class Ended:
    reason: str  # one of ENDINGS
    error: str = ""
    usage: Usage | None = None  # None when the program reported none
    type: str = field(default="ended", init=False)


AgentEvent = Started | Reported | ToolUsed | Message | AllowanceRead | LimitReached | Used | Ended


def event_data(event: AgentEvent) -> dict:
    data = asdict(event)
    data.pop("type")
    if isinstance(event, ToolUsed) and not event.test_command:
        data.pop("test_command")
    return data


class AgentAdapter(Protocol):
    name: str
    label: str
    can: Capabilities
    # The kinds of account an owner can add for it: {"kind", "label", "help", "name"}. `help` says what
    # to paste and how to get it. `name` is what an account of that kind is called when the owner
    # gives it no label. An adapter may also have `account_name(kind, secret)`: the account's own
    # name as the pasted sign-in carries it, or None; it reads the sign-in and asks nobody.
    kinds: list[dict]
    # Optional allowance_windows maps stable IDs to plain-text labels in display order.
    # Defaults to agents.allowance.WINDOWS. Use the same IDs in read_allowance(account, place),
    # AccountCheck.allowance and AllowanceRead. Only declare limits that apply to this plan.
    # What a pick may name for this agent (`factory.picks`). Models best first, levels lowest first.
    models: list[dict]  # {"id", "label"}; empty when the program cannot list them
    any_model: bool  # the program cannot list its models, and takes any model's name
    levels: list[str]  # its reasoning levels; empty when it has none

    def turn_env(self, account: Account) -> dict[str, str]:
        """What a turn's environment needs for this account: where its folder is, and its credential."""

    async def check(
        self, account: Account, env: dict[str, str] | None = None, workdir: Path | None = None, place: Place = OWN
    ) -> AccountCheck:
        """Is this account signed in and usable? `workdir` is a folder of `place` to start the program in."""

    def run_turn(self, turn: TurnSpec) -> AsyncIterator[AgentEvent]:
        """Run one turn and report what happens. The last event is always `Ended`."""

    async def stop(self, agent_session_id: str) -> None:
        """Stop a running turn, if the program can."""
