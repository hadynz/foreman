"""What a session is told about the `factory` command, and what `factory help` answers.

Three things, each with one home:

- **The guide** is `prompts/guide.md`: each thing the factory offers, and when it is worth using.
  It is the same for every kind of session and part of its first message (`factory.sessions`). Its
  words steer an agent, so it is a prompt and sits on the safety floor with the others.
- **The commands** are read from `factory.cli`'s own parser. What `factory help` lists therefore
  cannot miss one, and `tests/test_prompts.py` holds the guide to the same list, both ways.
- **The facts of one session** are worked out here, from the store, each time they are asked for:
  its ticket and kind, its project and the one repository it works in, what a session of that kind
  may not do, and the connected machines open to its project, each with the owner's notes about
  it and whether desktop jobs can run on it. A machine that is not open to the project is not
  among them: a session is never told of it. They are written into the session's first message,
  so an agent that never asks has them. `factory help` prints them again as they are then, which
  is how they stay true in a session that lasts many turns while machines come and go.

**How to set up and check a repository is the repository's to say.** The factory names no
command for it. Every prompt tells the agent to read the repository's own instructions for agents
and to follow them: its agents file first (`AGENTS.md` or `CLAUDE.md`), its README second.

**The tools a session has.** The guide says in general words that a session has git, Node and
Python, and what its repository's setup script installed (`factory.images`). The facts say which
image this session's container was started from at its newest turn, and name the script.

**Which lives where, for a connected machine.** Three places, and the guide tells the agents so.
The guide says how the factory's commands work. The owner's notes on a machine hold facts about
that one machine: where a program is installed, helper scripts kept on it, what not to touch. How
a repository's code is built or tested on such a machine is in that repository's own instructions
for agents.

**A picture of the work, wherever it runs.** The guide gives the one idea in general words: web
pages the session serves are shown by the evidence browser (`factory screenshot`, `factory record`,
`factory browser`; `factory.modules.browser`), a desktop program by a desktop job on a connected machine,
a program on a phone by a plain job that runs the simulator's own screenshot command; each ends as
a file in the working copy, attached with `factory evidence add`. The facts add how the evidence
browser stands in this session, which the caller that has the Engine works out
(`factory.modules.browser`).

Not here yet, and so in neither the guide nor the facts: a live copy of what a session is running
that the owner can open. It gets a line in `prompts/guide.md`, and a command in `factory.cli`,
when it is built.
"""

from __future__ import annotations

import argparse
import sqlite3
from collections.abc import Iterator

from factory import cli, modules, work
from factory.drafts import NO_DRAFTS, NO_NAMING
from factory.refusals import NO_EXPLORING, NO_PROJECT, NO_REVIEW

CORE_COMMANDS = {
    "help", "ticket show", "ticket picture", "ticket draft", "ask", "evidence add", "evidence list",
    "evidence reuse", "criteria list", "criteria propose", "criteria report", "report", "change open",
}
KINDS = {"ship": "a ticket to ship", "idea": "an idea to explore", "plan": "a plan to write", "review": "a run review"}
ROUNDS = "Rounds belong to exploring an idea. This ticket is to be built: do the work."
# What a session of each kind may not do: the command, and the refusal it gives. The Engine refuses
# these where it does the work (`factory.sessions`, `factory.modules.ideas`), and `tests/test_guide.py`
# holds this table to those refusals, both ways. A name is a command, or a command and one flag.
CLOSED: dict[str, dict[str, str]] = {
    "ship": {"round publish": ROUNDS, "ticket draft --project": NO_NAMING},
    "plan": {
        "round publish": ROUNDS,
        "ticket draft --project": NO_NAMING,
    },
    # A machine is open to projects, and a run review belongs to none. An exploration is given none,
    # even when its idea belongs to a project.
    "idea": {
        "change open": "An exploration builds nothing and opens no change. Publish a round.",
        "desktop screenshot": NO_EXPLORING,
        "report --done": "An exploration is not reported done: it ends each turn with a round. "
        "Run `factory round publish --file <file>`, then end your turn.",
        "run": NO_EXPLORING,
        "ticket draft": NO_DRAFTS,
    },
    # A run review also runs nothing of its own, so it has nothing to show in a browser.
    "review": {
        "browser": NO_REVIEW,
        "change open": "A run review changes no code and opens no change. Report your findings and file drafts.",
        "desktop screenshot": NO_PROJECT,
        "record": NO_REVIEW,
        "round publish": ROUNDS,
        "run": NO_PROJECT,
        "screenshot": NO_REVIEW,
    },
}
NO_MACHINES = (
    "- **Connected machines open to this project:** none. If a step cannot be done without one, say so with "
    "`factory ask` and try no other way."
)
ONE_REPOSITORY = (
    "Your working copy, your branch and your change are of that one repository. A ticket works in one "
    "repository: if this one cannot be done without a change in another, say so with `factory ask`."
)
ONE_REPOSITORY_READ = (
    "Your working copy is of that one repository: an idea is explored in one. Where the others matter, say so "
    "in your round, from what you know of them."
)
TOOLS = {
    "repository": "git, Node and Python, and what this repository's setup script ({script}) installed.",
    "earlier": (
        "git, Node and Python, and what an earlier version of this repository's setup script ({script}) "
        "installed: the image for the current one is not there, so a tool it should bring may be missing."
    ),
    "workbench": (
        "git, Node and Python only. This repository has a setup script ({script}), and its image is not there, "
        "so the tools it installs are missing."
    ),
    "none": "git, Node and Python. This repository has no setup script.",
}
EXPLORING_COPY = (
    "none. The push gate refuses every push of an exploring session. Each round starts from the newest main "
    "branch, and what you tried in your copy before is thrown away."
)
NOTES = "The owner's notes about this machine:"
SHIP_REVIEW = (
    "When shipping, on resume and after each push, run `factory evidence list --review` and "
    "`factory criteria list`. Check the round and full open target. Recapture changed results, "
    "use `factory evidence reuse` only for unaffected clean results with a reason for that exact target, "
    "then update `factory criteria report` with files and gaps. Declare `--scope` with your final report. "
    "Keep review details private. Use plain attachments and reports on older clients."
)
AT_START = "What follows was so when this session started. `factory help` prints it as it is now."


def _wide(prog: str) -> argparse.HelpFormatter:
    return argparse.HelpFormatter(prog, width=10_000)  # a usage line is never broken


def _leaves(parser: argparse.ArgumentParser, words: list[str], what: str) -> Iterator[tuple[str, str, str]]:
    groups = [action for action in parser._actions if isinstance(action, argparse._SubParsersAction)]
    if not groups:
        parser.formatter_class = _wide
        usage = parser.format_usage().removeprefix("usage: ").replace(" [-h]", "").strip()
        yield " ".join(words), usage, what
    for group in groups:
        said = {choice.dest: choice.help or "" for choice in group._choices_actions}
        for name, child in group.choices.items():
            yield from _leaves(child, [*words, name], said.get(name, ""))


def commands() -> list[tuple[str, str, str]]:
    """Every command of `factory.cli`: its name (`ticket show`), how it is typed, and what it is for."""
    return list(_leaves(cli.parser(), [], ""))


def _machine(machine: dict) -> list[str]:
    """One machine as a session is told of it: what it is and how it stands, then the owner's notes."""
    offers = f"; offers {', '.join(machine['offers'])}" if machine["offers"] else ""
    if machine["ok"] is None:
        health = "not checked yet"
    else:
        health = "answered when last checked" if machine["ok"] else f"could not be reached: {machine['message']}"
    desk = machine["desktop"]
    if not desk["supported"]:
        desktop = "takes no desktop jobs"
    elif desk["ok"] is None:
        desktop = "desktop jobs not checked yet"
    else:
        desktop = "desktop jobs ready" if desk["ok"] else f"desktop jobs not ready: {desk['message']}"
    at_once = f"{machine['jobs_at_once']} job{'' if machine['jobs_at_once'] == 1 else 's'} at once"
    lines = [f"  - {machine['name']} ({machine['os']}{offers}): {health}; {desktop}; {at_once}."]
    if machine["notes"].strip():
        lines += [f"    {NOTES}"] + [f"    > {line}" for line in machine["notes"].strip().splitlines()]
    return lines


def facts(
    conn: sqlite3.Connection, session: sqlite3.Row, now: bool = False, browser: str = "", names: tuple[str, ...] = ()
) -> str:
    """What this session has: its ticket and kind, its project and the repository it works in,
    what it may not do, how its evidence browser stands, and the connected machines open to its
    project. `now` is for `factory help`: it also gives each refusal's words. `browser` is how the
    evidence browser stands, in a few words, from whoever has the Engine; with none, nothing is
    said of it."""
    ticket = conn.execute(
        "SELECT t.key, t.kind, t.project_id, a.name AS project, a.ideas, r.host_ref AS repo FROM tickets t "
        "LEFT JOIN projects a ON a.id = t.project_id LEFT JOIN repos r ON r.id = t.repo_id WHERE t.id = ?",
        (session["ticket_id"],),
    ).fetchone()
    exploring = ticket["kind"] == "idea" and ticket["ideas"] == work.PROJECT  # an idea of a project
    kind = ticket["kind"]
    project = ticket["project"] if exploring or kind not in work.NO_PROJECT else None
    lines = ["## This session", ""] + ([] if now else [AT_START, ""])
    if exploring:
        where = f"of the project {project}, explored in a copy of its repository {ticket['repo']} that you read"
    elif project:
        where = f"in the project {project}, in its repository {ticket['repo']}, on your branch `{session['branch']}`"
    else:
        where = "which belongs to no project"
    lines.append(f"- **Ticket:** {ticket['key']}, {KINDS.get(kind, kind)}, {where}.")
    if exploring:
        lines.append(f"- **Pushing:** {EXPLORING_COPY}")
    if project:
        others = conn.execute(
            "SELECT host_ref FROM repos WHERE project_id = ? AND id != ? ORDER BY id",
            (ticket["project_id"], session["repo_id"]),
        ).fetchall()
        if others:
            named = ", ".join(row["host_ref"] for row in others)
            one = ONE_REPOSITORY_READ if exploring else ONE_REPOSITORY
            lines.append(f"- **The project's other repositories:** {named}. {one}")
    if names and project and kind in ("ship", "plan"):
        lines.append("- **Project environment variables:** " + ", ".join(f"`{name}`" for name in names) + ".")
    closed = CLOSED.get(kind, {})
    if closed and now:
        lines.append("- **Not open to a session of this kind.** Each is refused with these words:")
        lines += [f'  - `factory {name}`: "{said}"' for name, said in closed.items()]
    elif closed:
        commands = ", ".join(f"`factory {name}`" for name in closed)
        lines.append(f"- **Not open to a session of this kind:** {commands}. Each is refused, and says why.")
    ran_on = conn.execute(
        "SELECT s.image_kind, r.setup_script FROM sessions s JOIN repos r ON r.id = s.repo_id WHERE s.id = ?",
        (session["id"],),
    ).fetchone()
    if project and ran_on and ran_on["image_kind"]:  # only where sessions run in containers
        tools = TOOLS[ran_on["image_kind"] if ran_on["setup_script"] else "none"]
        lines.append(f"- **Tools:** {tools.format(script=ran_on['setup_script'])}")
    active = modules.switches(conn)
    for item in modules.BUILTINS:
        if not active[item.name]:
            lines.append(f"- {item.label} is off. Its commands are unavailable.")
    if browser and active["browser"] and "screenshot" not in closed:
        lines.append(f"- **The evidence browser,** for `factory screenshot` and `factory record`: {browser}")
    if not active["machines"]:
        return "\n".join(lines)
    listed = modules.machines(conn, session)
    if listed:
        lines.append("- **Connected machines open to this project:**")
        for machine in listed:
            lines += _machine(machine)
    elif project and not exploring:
        lines.append(NO_MACHINES)
    return "\n".join(lines)


def help_text(
    conn: sqlite3.Connection, session: sqlite3.Row, browser: str = "", names: tuple[str, ...] = ()
) -> str:
    """What `factory help` prints: the commands open to this session, then its facts as they are now."""
    kind = conn.execute("SELECT kind FROM tickets WHERE id = ?", (session["ticket_id"],)).fetchone()["kind"]
    closed = CLOSED.get(kind, {})
    active = modules.switches(conn)
    # The standalone CLI ships in its own image and can be newer than the server.
    available = {cmd for item in modules.PACKAGES if active[item.name] for cmd in item.commands}
    allowed = (CORE_COMMANDS | available) - closed.keys()
    lines = ["## What you can run", ""]
    lines += [f"- `{usage}`: {what}" for name, usage, what in commands() if name in allowed]
    if kind == "ship":
        lines += ["", SHIP_REVIEW]
    told = facts(conn, session, now=True, browser=browser, names=names)
    lines += ["", "`factory <command> --help` gives a command's every flag.", "", told]
    return "\n".join(lines)
