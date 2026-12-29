"""The user documentation under `docs/`: the pages written from the code, and what keeps every page current.

`docs/README.md` says the same to a reader. There are three kinds of page:

- **Reference** (`docs/reference/`) is written here, from the code: the settings, the labels on
  issues, the `factory` commands and the safety floor. Names, defaults and rules are read from the
  modules that hold them. Only the sentences that say what a thing is for live here (`SETTINGS`,
  `ENGINE_SETTINGS`), and the tests hold each to the code both ways. `python -m factory.docs write`
  writes the pages.
- **Concepts** (`docs/concepts/`) and **guides** (`docs/guides/`) are written by hand. Each starts
  with front matter: its `title`, the `covers` paths of the code it describes, and the glossary
  `terms` it is the home of.

What keeps them current. `tests/test_docs.py` runs the first four:

1. A reference page on disk is what this module writes now (`generated`).
2. Nothing is named that does not exist (`unknown_names`), and everything there is has its entry.
3. Every `covers` path exists, and every link between pages leads somewhere (`broken_links`).
4. Every term of `GLOSSARY.md` has exactly one home page, but for any named in `AWAITING`.
5. `python -m factory.docs stale <commits>` lists the written pages whose covered code changed in
   those commits while the page did not (`behind`). A commit is let through when its message says
   why no page had to change, in a line that starts with `Docs-unchanged:`. The checks workflow
   runs it on every push.

This module is a tool for whoever changes the factory. The Engine never runs it.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

from factory import cli, floor, guide, intake, notify, outbound, picks, providers, settings
from factory.agents.base import AgentAdapter
from factory.auth import Refused
from factory.config import Settings
from factory.modules.github.issues import GitHubIssues

ROOT = Path(__file__).resolve().parents[2]
WRITTEN = ("concepts", "guides")  # the folders of pages written by hand
REGENERATE = "cd engine && uv run python -m factory.docs write"
GENERATED = (
    "<!-- Written from the code by `python -m factory.docs write`, run in `engine/`. Do not edit this page: "
    "change the code, then run that command. -->"
)

# --- the sentences only this module can give ------------------------------------------------------
# Each setting of `factory.settings`: what it does, and the page of the Console it is changed on.
SETTINGS: dict[str, tuple[str, str]] = {
    **{key: (field.description, field.page) for key, field in settings.MODULE_SETTINGS.items()},
    "paused": (
        "Pauses the queue. While on, no new work starts. Sessions already going carry on. "
        "Every Console page shows an amber bar with a Resume button.",
        "Settings, General",
    ),
    "slots": (
        "How many agent sessions may be working at the same time. A session that is waiting on you, on its "
        "checks or on a connected machine holds no slot.",
        "Settings, General",
    ),
    "turn_minutes": ("How long one turn may run before it is stopped.", "Settings, Limits"),
    "model_routing": (
        "Choose saved order or most allowance left, models and reasoning for each difficulty.",
        "Model routing",
    ),
    "classify_tickets": (
        "Assess Automatic implementation tickets once at start using an eligible Simple provider. "
        "This sends ticket text and can use provider allowance.",
        "Model routing",
    ),
    "muted_kinds": (
        "The kinds of notification that are not pushed to your devices. A kind that is turned off is still "
        "listed in the Console.",
        "Settings → Notifications",
    ),
    "after_merge_minutes": (
        "How long after a merge the factory watches what runs on the main branch. Anything still running "
        "then is left to run, and the ticket says that the factory stopped watching.",
        "Settings, Limits",
    ),
    "public_address": (
        "The public address for incoming notifications. With none, the factory asks for changes on a timer.",
        "Settings, Public address",
    ),
    "session_memory_mb": (
        "The most memory a session's container may use, in megabytes, with no swap beyond it. "
        "A limit set too low makes real builds fail.",
        "Settings, Limits",
    ),
    "session_cpus": ("The most processors a session's container may use. It may be a fraction.", "Settings, Limits"),
    "session_processes": (
        "The most processes and threads a session's container may have at once.",
        "Settings, Limits",
    ),
    "version_check": (
        "Whether the factory checks the registry every 15 minutes for a newer version. It sends nothing "
        "about your install. Turned off, it asks only when you tell it to.",
        "Settings → About",
    ),
    "version_auto_update": (
        "Install new published versions when no sessions are working. Requires automatic checks. "
        "Off by default, including after an upgrade.",
        "Settings → About",
    ),
    "image_build_minutes": (
        "How long one build of a repository's image may take before it is stopped. A setup script that "
        "installs a great deal may need more.",
        "Settings, Limits",
    ),
    "cleanup_on": (
        "Whether the cleanup runs by itself once a day. Turned off, it runs only when you start it.",
        "Settings, Storage",
    ),
    "cleanup_hour": ("The hour of the day the daily cleanup runs, on the factory's clock.", "Settings, Storage"),
    "cleanup_days": (
        "How many days after a session ended the cleanup may remove its working copy. The ticket must be done "
        "or closed, and every commit of the working copy must be on the code host.",
        "Settings, Storage",
    ),
    "time_zone": (
        "The time zone the factory's days and the hours of its daily work are counted in, by name, such as "
        "`Pacific/Auckland`. Empty: the server's own clock. Changing it keeps the daily work at the same moment "
        "and says its hours again on the new clock.",
        "Settings, General",
    ),
}
PICK = "A pick: an agent, with or without a model and a reasoning level. Or none"
# Each setting the Engine reads from its environment when it starts (`factory.config`).
ENGINE_SETTINGS: dict[str, str] = {
    "FACTORY_DATA": "The folder that holds all of the factory's data.",
    "FACTORY_HOST": "The address the Engine listens on.",
    "FACTORY_PORT": "The port the Engine listens on.",
    "FACTORY_STATIC": "The folder of the built Console. Where there is none, the Engine serves no Console.",
    "FACTORY_DEV": "Development mode, when set to anything but `0`.",
    "FACTORY_AGENT_USER": (
        "Only where sessions do not run in containers: the user that agent programs run as. "
        "Not set, they run as the Engine's own user."
    ),
    "FACTORY_WORKBENCH_IMAGE": (
        "The workbench image each session's container is started from. Not set, no session runs in a container."
    ),
    "FACTORY_DATA_VOLUME": (
        "What the data folder is to Docker: the name of a volume, or the full path of a folder on the server."
    ),
    "FACTORY_CONTAINER": "The name of the Engine's own container.",
    "FACTORY_BROWSER_IMAGE": (
        "The image a session's evidence browser is started from. Not set, no picture of a web page "
        "can be taken."
    ),
    "FACTORY_BUILD": "The version the Engine is: the short form of the commit its image was built from.",
    "FACTORY_BUILT_AT": "When that commit was made.",
    "FACTORY_PUBLISHED": (
        "Set in a published image, and not in one built from a clone. Only a factory installed from published "
        "images can be updated from the Console."
    ),
    "FACTORY_REGISTRY": (
        "Where the published Engine image is kept, which is where the Engine looks for a newer version. "
        "Not set, it looks nowhere."
    ),
}
PICK_PLACE = {"agent": "<name>", "model": "<id>", "level": "<level>"}  # how each pick label is written in general

# --- what the spine and the name check let through -----------------------------------------------
# Glossary terms that have no home page yet, on purpose: a part of the factory whose pages are still
# to be written. None today. Name a term here only until its page exists, then give it a home (a
# `terms:` line on that page) and take it off: a term both here and on a page fails.
AWAITING: tuple[str, ...] = ()
# Words in code type that look like a setting's name (`lower_case`) and are something else: two
# files of an SSH server, and the function a desktop job's script calls for a picture.
NOT_SETTINGS: frozenset[str] = frozenset({"authorized_keys", "administrators_authorized_keys", "desktop_screenshot"})
# Sites a page may link to: a step may need GitHub's or Docker's own documentation, and nothing else.
OUTSIDE = ("https://docs.github.com/", "https://docs.docker.com/")


def adapters() -> dict[str, AgentAdapter]:
    """The agent programs a real install drives. `tests/test_docs.py` holds this to the Engine's own."""
    return providers.adapters()


# --- reading the code -------------------------------------------------------------------------------


def _sentence(words: str) -> str:
    words = words.strip()
    return words[:1].upper() + words[1:]


def _code(words: object) -> str:
    return f"`{words}`"


def _table(head: list[str], rows: list[list[str]]) -> list[str]:
    def line(cells: list[str]) -> str:
        return "| " + " | ".join(cell.replace("|", "\\|").replace("\n", " ") for cell in cells) + " |"

    return [line(head), "|" + "|".join(" --- " for _ in head) + "|", *(line(row) for row in rows)]


def _takes(name: str) -> str:
    """What a Console setting takes, in the words the Engine refuses a wrong value with."""
    if name == "model_routing":
        return "Provider order, mappings and an optional mode of `order` (default) or `allowance` per difficulty"
    try:
        settings._checked(name, object(), {}, set(notify.KINDS))
    except Refused as refused:
        if refused.code == "bad_pick":
            return PICK
        if refused.code == "bad_address":
            return _sentence(settings.PUBLIC_ADDRESS.removeprefix("The public address is ").removesuffix("."))
        found = re.fullmatch(rf"{name} must be (.+)\. Got .*", refused.message, re.DOTALL)
        if refused.code == "bad_setting" and found:
            return _sentence(found[1])
    raise RuntimeError(f"factory.settings does not say what `{name}` takes in a way factory.docs can read")


def _default(value: object) -> str:
    if value is None or value == []:
        return "none"
    if isinstance(value, bool):
        return "on" if value else "off"
    return _code(value)


def install_settings() -> list[tuple[str, str]]:
    """The settings `deploy/install.sh` takes, with its own words for each, from the list at its top."""
    script = (ROOT / "deploy" / "install.sh").read_text()
    _, found, listed = script.partition("# Settings, all optional:\n")
    if not found:
        raise RuntimeError("deploy/install.sh no longer lists its settings under `# Settings, all optional:`")
    said: list[list[str]] = []
    for line in listed.splitlines():
        if not line.startswith("#"):
            break
        named = re.fullmatch(r"#\s+(FACTORY_[A-Z_]+)\s+(\S.*)", line)
        if named:
            said.append([named[1], named[2].strip()])
        elif said and line[1:].strip():
            said[-1][1] += " " + line[1:].strip()
    read = set(re.findall(r"\$\{(FACTORY_[A-Z_]+)[:}]", script))
    if read != {name for name, _ in said}:
        apart = ", ".join(sorted(read ^ {name for name, _ in said}))
        raise RuntimeError(f"deploy/install.sh reads settings its own list does not describe, or the reverse: {apart}")
    return [(name, _sentence(what)) for name, what in said]


def engine_settings() -> list[tuple[str, str | None]]:
    """Each name the Engine reads from its environment when it starts, with what it takes it as when not set."""
    asked: dict[str, str | None] = {}

    class Asked(dict):
        def get(self, name: str, default: str | None = None) -> str | None:
            asked[name] = default
            return default

    Settings.from_env(Asked())
    return list(asked.items())


@dataclass(frozen=True)
class Command:
    name: str  # `ticket show`
    usage: str  # how it is typed
    what: str  # what it is for, in one line
    about: str  # more, where the command says more
    takes: tuple[tuple[str, str], ...]  # each word or flag it takes, and what that is


def _wide(prog: str) -> argparse.HelpFormatter:
    return argparse.HelpFormatter(prog, width=10_000)  # a usage line is never broken


def _groups(parser: argparse.ArgumentParser) -> list[argparse._SubParsersAction]:
    return [action for action in parser._actions if isinstance(action, argparse._SubParsersAction)]


def command_tree() -> dict[tuple[str, ...], argparse.ArgumentParser]:
    """Every command of `factory.cli` and every group of them, by its words: `("ticket", "show")`."""
    tree: dict[tuple[str, ...], argparse.ArgumentParser] = {}

    def walk(parser: argparse.ArgumentParser, words: tuple[str, ...]) -> None:
        parser.color = False  # a newer Python colours a usage line when it is run in a terminal: never here
        tree[words] = parser
        for group in _groups(parser):
            for name, child in group.choices.items():
                walk(child, (*words, name))

    walk(cli.parser(), ())
    return tree


def commands() -> list[Command]:
    """Every command an agent can run, read from `factory.cli`'s own parser."""
    tree, found = command_tree(), []
    for words, parser in tree.items():
        if _groups(parser):
            continue
        above = _groups(tree[words[:-1]])[0]
        what = next(choice.help or "" for choice in above._choices_actions if choice.dest == words[-1])
        parser.formatter_class = _wide
        usage = parser.format_usage().removeprefix("usage: ").replace(" [-h]", "").strip()
        formatter = parser._get_formatter()
        takes = tuple(
            (formatter._format_action_invocation(action), _sentence(action.help or ""))
            for action in parser._actions
            if not isinstance(action, argparse._HelpAction)
        )
        found.append(Command(" ".join(words), usage, _sentence(what), parser.description or "", takes))
    return found


def labels() -> tuple[list[tuple[str, str]], list[tuple[str, str]]]:
    """The owner's labels and the factory's, each with what it says, as they are made on a repository."""
    theirs, ours = [], []
    for name, (_, about) in intake.ABOUT.items():
        whose, _, what = about.partition(": ")
        (ours if name.startswith(intake.STATE) else theirs).append((name, _sentence(what)))
        if whose not in ("Owner", "Factory"):
            raise RuntimeError(f"factory.intake's description of `{name}` does not start with whose label it is")
    for part in intake.PICK:
        theirs.append((f"{part}:{PICK_PLACE[part]}", _sentence(intake.PICK_ABOUT[part].partition(": ")[2])))
    return theirs, ours


def known_labels() -> set[str]:
    """Every label a page may name: each one there is, the general form of a pick label, and the prefixes."""
    theirs, ours = labels()
    prefixes = {"difficulty:", intake.STATE, *(f"{part}:" for part in intake.PICK)}
    return {name for name, _ in theirs + ours} | set(intake.every_label(adapters())) | prefixes


# --- the reference pages --------------------------------------------------------------------------


def _settings_page() -> str:
    rows = []
    for name, default in settings.DEFAULTS.items():
        what, where = SETTINGS[name]
        initial = "First checked provider for ordinary work" if name == "model_routing" else _default(default)
        rows.append([_code(name), what, initial, _takes(name), where])
    kinds = [[_code(kind), what] for kind, what in notify.KINDS.items()]
    install = [[_code(name), what] for name, what in install_settings()]
    engine = [
        [_code(name), ENGINE_SETTINGS[name], _code(default) if default else "not set"]
        for name, default in engine_settings()
    ]
    lines = [
        GENERATED,
        "",
        "# Settings",
        "",
        "The factory has two kinds of setting. You change the first kind in the Console, while the factory runs. "
        "You give the second kind to the install script, when you install the factory.",
        "",
        "## Settings in the Console",
        "",
        "A change takes effect at once, unless the setting says otherwise. Every change is kept in a history: what "
        "the setting was, what it became, and who changed it. Open Settings → Settings history to see the changes.",
        "",
        *_table(["Setting", "What it does", "Default", "What it takes", "Where you change it"], rows),
        "",
        "The three limits on a session's container take effect at that session's next turn.",
        "",
        "### Kinds of notification",
        "",
        "`muted_kinds` takes these kinds.",
        "",
        *_table(["Kind", "Sent when"], kinds),
        "",
        "## Install settings",
        "",
        "You give these to `deploy/install.sh` as environment variables, when you install the factory. All are "
        "optional. [Install on a Linux server](../guides/install.md) shows how. An update with `deploy/update.sh` "
        "reads them back from the running factory, so none is given again: "
        "[Update and back up](../guides/update-and-back-up.md).",
        "",
        *_table(["Setting", "What it is"], install),
        "",
        "## What the Engine reads when it starts",
        "",
        "The install script and the Engine's image set these for you. You need them only if you start the Engine "
        "another way.",
        "",
        *_table(["Setting", "What it is", "When not set"], engine),
    ]
    return "\n".join(lines) + "\n"


def _labels_page() -> str:
    theirs, ours = labels()
    offered = []
    for adapter in adapters().values():
        models = ", ".join(_code(f"model:{model['id']}") for model in adapter.models)
        if adapter.any_model:
            models = ", ".join(filter(None, [models, f"or a custom {_code('model:' + PICK_PLACE['model'])}"]))
        levels = ", ".join(_code(f"level:{level}") for level in picks.all_levels(adapter)) or "none"
        offered.append([adapter.label, _code(f"agent:{adapter.name}"), models or "none", levels])
    lines = [
        GENERATED,
        "",
        "# Labels on issues",
        "",
        "Where the factory takes tickets from a repository's issues, it makes these labels on that repository. "
        "You choose them from GitHub's list and never type one. "
        "[Tickets and their states](../concepts/tickets.md) says how they are used.",
        "",
        "## Your labels",
        "",
        "The factory reads these. It writes one only when you set the same thing in the Console.",
        "",
        *_table(["Label", "What it says"], [[_code(name), what] for name, what in theirs]),
        "",
        "### What a pick's labels can name",
        "",
        f"A label's name holds at most {GitHubIssues.label_limit} characters. Available reasoning levels depend on "
        "the model. The table lists built-in choices. The Console also shows models and reasoning levels "
        "from checked accounts.",
        "",
        *_table(["Agent", "Its label", "Models", "Reasoning levels"], offered),
        "",
        "An owner can choose one difficulty and optionally restrict it to one provider with `agent:`. "
        "Use model and level labels only for an exact pick. Foreman writes only explicit choices to issues. "
        "Conflicting or unverified routing changes leave the previous choice in place.",
        "",
        "With a difficulty, an unknown agent blocks the change so a misspelled restriction cannot widen the route. "
        "Without a difficulty, a label that starts with `agent:` and names no installed agent, "
        "or starts with `level:` and names "
        "no recognised level, is not a pick label. The factory takes it for another system's: it does not read it, "
        "does not take it off the issue and says nothing about it. A `model:` label is always read as a pick "
        "label. When it names a model its agent does not offer, the ticket explains why it cannot use that model.",
        "",
        "## The factory's labels",
        "",
        "The factory writes exactly one of these on an issue, to show where the ticket stands. It never reads "
        "it back. A draft and a closed ticket show none.",
        "",
        *_table(["Label", "What it says"], [[_code(name), what] for name, what in ours]),
    ]
    return "\n".join(lines) + "\n"


def _commands_page() -> str:
    lines = [
        GENERATED,
        "",
        "# The `factory` command",
        "",
        "An agent's session uses this command for everything it asks or tells the factory. You never run it "
        "yourself. You see it in a session's activity, and this page says what each command does. "
        "[Sessions](../concepts/sessions.md) says how a session uses it.",
        "",
        "A command that is refused says what was wrong and what would pass. Every command exits with 0 when it "
        "is done, 1 when it is refused, and 2 when it was typed wrongly. A job on a connected machine has two "
        f"more: {cli.JOB_FAILED} when the job failed or was cancelled, and {cli.NOT_OVER} when it is not over yet.",
    ]
    for command in commands():
        name = f"factory {command.name}"
        lines += ["", f"## `{name}`", "", f"{command.what.rstrip('.')}.", "", "```", command.usage, "```"]
        if command.about:
            lines += ["", command.about]
        if command.takes:
            rows = [[_code(typed), what] for typed, what in command.takes]
            lines += ["", *_table(["Word or flag", "What it is"], rows)]
        for kind, closed in guide.CLOSED.items():
            for shut, said in closed.items():
                if shut == command.name or shut.startswith(f"{command.name} --"):
                    whose = f"Refused when the session's ticket is {guide.KINDS[kind]}"
                    lines += ["", f"{whose}: `factory {shut}`. *{said}*"]
    return "\n".join(lines) + "\n"


def _floor_page() -> str:
    def listed(patterns: list[str]) -> str:
        return ", ".join(_code(pattern) for pattern in patterns)

    rows = [[name, listed(patterns)] for name, patterns in floor.RULES]
    rows.append([floor.WEAKER_TESTS, f"A file that the change deletes and that matches one of: {listed(floor.TESTS)}"])
    rows.append([floor.OWN, "The patterns you added for the ticket's project in the Console"])
    rows.append([floor.SETUP_SCRIPT, "The one path you chose as the setup script of the ticket's repository"])
    lines = [
        GENERATED,
        "",
        "# The safety floor",
        "",
        "A change that touches any of these paths waits for your approval, whatever its ticket says. "
        "[The safety model](../concepts/safety.md) says why.",
        "",
        *_table(["Kind of change", "Paths"], rows),
        "",
        "In a pattern, `*` is anything but a slash, `**` is anything, slashes included, and `?` is one character.",
    ]
    return "\n".join(lines) + "\n"


def _events_page() -> str:
    lines = [
        GENERATED,
        "",
        "# Outbound events",
        "",
        "The examples below are the previews shown in Settings. Each delivery is one JSON object.",
        "Times are UTC. A field with no value is null. Paths are relative to your Console.",
        "See [Receive events](../guides/receive-events.md) for how to check the signature.",
    ]
    for kind, body in outbound.previews().items():
        lines.extend(["", f"## {outbound.KINDS[kind]}", "", "```json", json.dumps(body, indent=2), "```"])
    return "\n".join(lines) + "\n"


def generated() -> dict[str, str]:
    """Every reference page as the code makes it now, by its path from the top of the repository."""
    pages = {
        "events": _events_page,
        "settings": _settings_page,
        "labels": _labels_page,
        "commands": _commands_page,
        "safety-floor": _floor_page,
    }
    return {f"docs/reference/{name}.md": page() for name, page in pages.items()}


def write(root: Path = ROOT) -> list[str]:
    """Write the reference pages, and return the paths of those that changed."""
    changed = []
    for path, text in generated().items():
        file = root / path
        if not file.is_file() or file.read_text() != text:
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_text(text)
            changed.append(path)
    return changed


# --- the pages on disk ------------------------------------------------------------------------------


@dataclass(frozen=True)
class Page:
    path: str  # from the top of the repository: `docs/concepts/sessions.md`
    meta: dict[str, str | list[str]]  # its front matter; empty for a page that has none
    body: str

    def listed(self, name: str) -> list[str]:
        value = self.meta.get(name, [])
        return value if isinstance(value, list) else [value]


def front_matter(text: str) -> tuple[dict[str, str | list[str]], str]:
    """A page's front matter and the rest of it. A value is one line of words, or a list of `- ` lines."""
    if not text.startswith("---\n"):
        return {}, text
    head, closed, body = text[4:].partition("\n---\n")
    if not closed:
        raise ValueError("the front matter is not closed by a line of `---`")
    meta: dict[str, str | list[str]] = {}
    key = None
    for line in head.splitlines():
        item, pair = re.fullmatch(r"\s+-\s+(\S.*)", line), re.fullmatch(r"([a-z]+):\s*(.*)", line)
        if item and key is not None and isinstance(meta[key], list):
            meta[key].append(item[1].strip())
        elif pair:
            key = pair[1]
            meta[key] = pair[2].strip() or []
        elif line.strip():
            raise ValueError(f"this line of the front matter is neither `name: words` nor a `  - item`: {line!r}")
    return meta, body


def pages(root: Path = ROOT, folders: tuple[str, ...] = (*WRITTEN, "reference")) -> list[Page]:
    """The pages of those folders of `docs/`, read from disk."""
    found = []
    for folder in folders:
        for file in sorted((root / "docs" / folder).glob("*.md")):
            meta, body = front_matter(file.read_text())
            found.append(Page(file.relative_to(root).as_posix(), meta, body))
    return found


def written(root: Path = ROOT) -> list[Page]:
    """The pages written by hand: the concepts and the guides."""
    return pages(root, WRITTEN)


def every_page(root: Path = ROOT) -> list[Page]:
    """Every page a reader is given: the three folders, and `docs/README.md`."""
    return [Page("docs/README.md", {}, (root / "docs" / "README.md").read_text()), *pages(root)]


def glossary(root: Path = ROOT) -> list[str]:
    """Every term of `GLOSSARY.md`: a line in bold, followed by a line that starts with a colon."""
    lines = (root / "GLOSSARY.md").read_text().splitlines()
    return [
        line[2:-2]
        for line, after in zip(lines, lines[1:], strict=False)
        if re.fullmatch(r"\*\*[^*]+\*\*", line) and after.startswith(":")
    ]


# --- nothing is named that does not exist -------------------------------------------------------------

FENCE = re.compile(r"^```(\w*)\n(.*?)^```\s*$", re.MULTILINE | re.DOTALL)


def environment_names() -> set[str]:
    """Every `FACTORY_…` name the factory reads or sets: in the Engine's code, and in what installs it."""
    files = [*(ROOT / "engine" / "factory").rglob("*.py"), *(ROOT / "deploy").iterdir()]
    files = [file for file in files if file.is_file() and file != Path(__file__).resolve()]
    return {name for file in files for name in re.findall(r"\bFACTORY_[A-Z0-9_]+", file.read_text())}


def _flag(text: str, flag: str) -> bool:
    return re.search(rf"(?<![\w-]){flag}(?![\w-])", text) is not None


def unknown_names(text: str) -> list[str]:
    """What a page names that the factory does not have, each as a sentence.

    It looks at what can be told apart for certain: any `FACTORY_…` name; a `factory …` command in
    code type, with its flags; a label in code type that starts with `state:`, `agent:` or `level:`,
    or that the word "label" follows; a `lower_case` name in code type, which is taken for a
    setting of the Console; and a name in code type that the word "setting" follows."""
    faults: list[str] = []
    console = set(settings.DEFAULTS)
    kinds = set(notify.KINDS)  # a kind of notification is a name a page may give, and is not a setting
    for name in sorted(set(re.findall(r"\bFACTORY_[A-Z0-9_]+", text)) - environment_names()):
        faults.append(f"{name} is not a name the factory reads or sets")
    plain = FENCE.sub("", text)
    tree = command_tree()
    for span in re.findall(r"`(factory [^`\n]+)`", plain):
        words: tuple[str, ...] = ()
        for word in span.split()[1:3]:  # a command is one or two plain words: `ask`, `ticket show`
            if (*words, word) not in tree:
                break
            words = (*words, word)
        flags = re.findall(r"(?<![\w-])--[a-z][a-z-]*", span)
        if not words:  # `factory <command> --help` names no command, and is something an agent can run
            faults += [f"`{span}` is not a `factory` command"] if flags != ["--help"] else []
            continue
        missing = [flag for flag in flags if not _flag(tree[words].format_help(), flag)]
        faults += [f"`{span}` uses {flag}, which that command does not take" for flag in missing]
    labels_, offered = known_labels(), adapters()
    levels = {level for adapter in offered.values() for level in picks.all_levels(adapter)}
    for span in re.findall(r"`((?:state|agent|level|difficulty):[^`\s]*)`", plain):
        part, _, value = span.partition(":")
        fine = span in labels_ or (part == "level" and value in levels)
        if not fine:
            faults.append(f"`{span}` is not a label the factory reads or writes")
    for span in re.findall(r"`([^`\s]+)`\s+labels?\b", plain):
        if span not in labels_ and not span.startswith("model:"):
            faults.append(f"`{span}` is called a label, and is not one the factory reads or writes")
    for span in re.findall(r"`([a-z]+(?:_[a-z]+)+)`", plain):
        if span not in console | kinds | NOT_SETTINGS:
            faults.append(f"`{span}` is not a setting of the Console")
    for span in re.findall(r"`([a-z_]+)`\s+settings?\b", plain):
        if span not in console:
            faults.append(f"`{span}` is called a setting, and is not one of the Console's")
    return faults


def _anchor(heading: str) -> str:
    """A heading as GitHub makes its anchor: lower case, marks dropped, spaces turned into dashes."""
    return re.sub(r"[^\w\- ]", "", heading.strip().lower()).replace(" ", "-")


def broken_links(page: Page, root: Path = ROOT) -> list[str]:
    """The links of a page that lead nowhere, or lead out of the repository to anything but `OUTSIDE`."""
    faults = []
    for target in re.findall(r"\]\(([^)\s]+)\)", FENCE.sub("", page.body)):
        if re.match(r"[a-z]+:", target):
            if not target.startswith(OUTSIDE):
                faults.append(f"{target} leads out of the repository, to something other than {' or '.join(OUTSIDE)}")
            continue
        path, _, anchor = target.partition("#")
        file = (root / page.path).parent / path if path else root / page.path
        if not file.exists():
            faults.append(f"{target} leads to a file that is not there")
        elif anchor and file.suffix == ".md":
            headings = re.findall(r"^#+\s+(.*)$", FENCE.sub("", file.read_text()), re.MULTILINE)
            if anchor not in {_anchor(heading) for heading in headings}:
                faults.append(f"{target} leads to a heading that is not on that page")
    return faults


# --- a page is behind the code it covers ----------------------------------------------------------

REASON = re.compile(r"^Docs-unchanged:[ \t]*(\S.*)$", re.MULTILINE | re.IGNORECASE)
HOW = (
    "For each page: bring it up to date in a commit of these, or, when nothing an owner sees or does "
    "changed, say so in the message of the commit that changed the code, in a line of its own:\n\n"
    "    Docs-unchanged: <why no page had to change>\n"
)


class GitProblem(Exception):
    """git could not answer. The message is what it said."""


@dataclass(frozen=True)
class Commit:
    sha: str
    subject: str
    reason: str | None  # what its message says after `Docs-unchanged:`; None when it says nothing
    files: tuple[str, ...]


def _git(root: Path, *args: str) -> str:
    done = subprocess.run(["git", *args], cwd=root, capture_output=True, text=True)
    if done.returncode != 0:
        raise GitProblem(done.stderr.strip() or f"git {args[0]} failed")
    return done.stdout


def commits(root: Path, span: str) -> list[Commit]:
    """The commits of a range such as `main..HEAD`, oldest first. A merge is left out: it changes nothing itself."""
    found = []
    for sha in _git(root, "rev-list", "--no-merges", "--reverse", span).split():
        message = _git(root, "show", "--no-patch", "--format=%B", sha)
        files = _git(root, "diff-tree", "--root", "--no-commit-id", "--name-only", "-r", "-z", sha)
        reason = REASON.search(message)
        subject = message.strip().splitlines()[0] if message.strip() else ""
        touched = tuple(filter(None, files.split("\0")))
        found.append(Commit(sha, subject, reason[1].strip() if reason else None, touched))
    return found


def _covered(file: str, covers: list[str]) -> bool:
    return any(file == cover.rstrip("/") or file.startswith(cover.rstrip("/") + "/") for cover in covers)


@dataclass(frozen=True)
class Behind:
    pages: dict[str, list[tuple[Commit, list[str]]]]  # each page that is behind: the commits, and the files of each
    stated: list[tuple[Commit, list[str]]]  # each commit let through by what it stated, and the pages it touched


def behind(span: str, root: Path = ROOT) -> Behind:
    """The written pages whose covered code changed in those commits while the page did not.

    A page that changed anywhere in the range is up to date with all of it. A commit whose message
    carries a `Docs-unchanged:` line is let through, for itself alone."""
    made = commits(root, span)
    changed = {file for commit in made for file in commit.files}
    unchanged = [page for page in written(root) if page.path not in changed]
    late: dict[str, list[tuple[Commit, list[str]]]] = {}
    stated = []
    for commit in made:
        touched = {}
        for page in unchanged:
            files = [file for file in commit.files if _covered(file, page.listed("covers"))]
            if files:
                touched[page.path] = files
        if touched and commit.reason:
            stated.append((commit, sorted(touched)))
        elif touched:
            for path, files in touched.items():
                late.setdefault(path, []).append((commit, files))
    return Behind(dict(sorted(late.items())), stated)


def report(span: str, found: Behind) -> Iterator[str]:
    """What `python -m factory.docs stale` prints."""
    for commit, paths in found.stated:
        yield f"docs: {commit.sha[:9]} changed code that {', '.join(paths)} cover, and says: {commit.reason}"
    if not found.pages:
        yield f"docs: no page is behind the code it covers in {span}."
        return
    yield f"docs: {len(found.pages)} page(s) cover code that changed in {span}, and did not change with it.\n"
    for path, late in found.pages.items():
        yield path
        for commit, files in late:
            yield f"  {commit.sha[:9]} {commit.subject}"
            yield from (f"    {file}" for file in files)
        yield ""
    yield HOW


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m factory.docs", description="Keep the pages under docs/ current.")
    doing = parser.add_subparsers(dest="doing", required=True, metavar="write|stale")
    doing.add_parser("write", help="write the reference pages under docs/reference/ from the code")
    stale = doing.add_parser(
        "stale", help="list the written pages whose covered code changed in some commits while the page did not"
    )
    stale.add_argument("commits", help="a range of commits, as git takes it: origin/main..HEAD")
    args = parser.parse_args(argv)
    if args.doing == "write":
        changed = write()
        print("\n".join(f"docs: wrote {path}" for path in changed) or "docs: every reference page was already current.")
        return 0
    if re.match(r"0+\.\.", args.commits):  # what a code host gives as "before" for the first push of a branch
        print("docs: these are the first commits here, so there is nothing to compare them with.")
        return 0
    try:
        found = behind(args.commits)
    except GitProblem as problem:
        print(f"docs: git could not read {args.commits}: {problem}", file=sys.stderr)
        return 2
    print("\n".join(report(args.commits, found)))
    return 1 if found.pages else 0


if __name__ == "__main__":
    sys.exit(main())
