"""What a fresh install still needs before it can ship a ticket.

One pure function from facts to a list. There is no "setup complete" flag anywhere: the list is
worked out each time it is asked for, so it cannot drift from the truth.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass


@dataclass(frozen=True)
class Facts:
    owner_claimed: bool = False
    accounts_answering: int = 0
    projects_on_a_code_host: int = 0
    outside_ticket_sources: int = 0
    reachable_from_outside: bool = False
    # Why a real agent's session cannot run now (`factory.workbench`), as one sentence that says
    # what to do; empty when it can.
    sessions_cannot_run: str = ""
    fake_agent: bool = False  # development mode: its fake agent can take a ticket all the same
    # Why no evidence browser can be started, where sessions themselves can run in containers
    # (`factory.workbench`), as one sentence that says what to do; empty when one can.
    browser_cannot_run: str = ""


@dataclass(frozen=True)
class Item:
    key: str
    title: str
    ok: bool
    blocks: bool  # whether the first ticket cannot ship without it
    fix: str  # one sentence: how to make it true

    def as_dict(self) -> dict:
        return asdict(self)


def readiness(facts: Facts) -> list[Item]:
    items = _items(facts)
    if facts.sessions_cannot_run:
        # Listed only while it is so: an install whose sessions can run has nothing to be told.
        # It blocks the first ticket unless development mode's fake agent is there to take one.
        cannot = Item(
            "sessions",
            "Agent sessions can run, each in a container of its own",
            False,
            not facts.fake_agent,
            facts.sessions_cannot_run,
        )
        items.insert(2, cannot)
    if facts.browser_cannot_run:
        # Listed only while it is so, as above. It never blocks a ticket: an agent that asks for
        # a picture is refused with the same sentence, and carries on without one.
        items.append(
            Item(
                "browser",
                "Agents can take pictures of the web pages they serve",
                False,
                False,
                facts.browser_cannot_run,
            )
        )
    return items


def _items(facts: Facts) -> list[Item]:
    return [
        Item(
            "owner",
            "An owner has claimed this factory",
            facts.owner_claimed,
            True,
            "Enter the setup code from the factory's log.",
        ),
        Item(
            "agent_account",
            "An agent account answers",
            facts.accounts_answering > 0,
            True,
            "Add an account for a coding agent, such as an API key, and check that it answers.",
        ),
        Item(
            "project",
            "A code host is connected and a repository is added",
            facts.projects_on_a_code_host > 0,
            True,
            "Connect a code host under Settings → Modules, then add one of its repositories. It becomes a project.",
        ),
        Item(
            "ticket_source",
            "Tickets can come from an outside system",
            facts.outside_ticket_sources > 0,
            False,
            "Connect a ticket source and turn on issue sync for a repository. You can also write tickets here.",
        ),
        Item(
            "reachable",
            "Outside systems can notify this factory",
            facts.reachable_from_outside,
            False,
            "Bring a public https address for the factory's /hooks/ path, under Settings, Public address, and set it "
            "on the code host. Until then the factory asks for changes on a timer, which loses nothing.",
        ),
    ]


def ready_to_ship(items: list[Item]) -> bool:
    return all(item.ok for item in items if item.blocks)
