"""What the prompts say: every shared part is filled in, every `factory` command they name exists,
and every `factory` command there is has its place in the guide every session gets."""

import re
from pathlib import Path

import pytest

from factory import cli, floor, guide, sessions

FILES = sorted(sessions.PROMPTS_DIR.glob("*.md"))
TOLD = sessions.PROMPTS | {
    "idea of a project": sessions.EXPLORE_PROJECT,
    "prototype first": sessions.PROTOTYPE_FIRST,
    "follow-up": sessions.FOLLOW_UP,
}
GUIDE = sessions._prompt("guide")


def _help(capsys, words: list[str]) -> str | None:
    """What `factory <words> --help` prints, or None when there is no such command."""
    with pytest.raises(SystemExit) as left:
        cli.main([*words, "--help"])
    out = capsys.readouterr().out
    return out if left.value.code == 0 else None


def _has(text: str, flag: str) -> bool:
    return re.search(rf"(?<![\w-]){flag}(?![\w-])", text) is not None


def test_every_shared_part_a_prompt_names_is_filled_in():
    for kind, text in TOLD.items():
        left = set(re.findall(r"\{[a-z-]+\}", text)) - {"{ticket}"}
        assert not left, f"{kind}: {left}"
    assert "{ticket}" in sessions.PROMPTS["ship"]
    for name in sessions.SHARED:  # none is left unused
        assert any(sessions._filled(sessions._prompt(name)).strip() in text for text in TOLD.values()), name


def test_each_kind_is_told_the_rules_it_needs():
    ship, idea, plan, review = (sessions.PROMPTS[kind] for kind in ("ship", "idea", "plan", "review"))
    for text in (ship, idea, plan, review):  # every kind: the rules of working for the owner, then the guide, last
        assert "## Working for the owner" in text and text.endswith(GUIDE.strip())
        assert text.count("## The `factory` command") == 1
    for text in (ship, plan):
        assert "## Asking the owner" in text and "## Checks" in text and "Never weaken a test" in text
    assert "## Evidence" in ship and "before and after" in ship
    assert "## Checks" not in idea
    for text in (ship, idea, plan):  # whoever may show the owner something is told how a prototype is made
        assert text.count("## Prototypes") == 1 and "/previews/factory.js" in text
        assert "pushState" in text and "hashchange" in text  # several screens move through the browser's history
    assert "## Prototypes" not in review and "## Prototypes" not in sessions.PROTOTYPE_FIRST
    assert "comments since that merge" in sessions.FOLLOW_UP
    # An idea of a project is explored in that project's code: its first round says how it works today, what
    # limits the options and where it could go, naming the files read; the detailed design is left to the plan.
    project_idea = sessions.EXPLORE_PROJECT
    assert "## Working for the owner" in project_idea and project_idea.endswith(GUIDE.strip())
    assert "## Checks" not in project_idea and project_idea.count("## Prototypes") == 1
    for words in ("How it works today", "What limits the options", "Where it could go", "Name every file you read",
                  "technical", "Detailed design is for the plan", "newest main branch", "refuses every push"):
        assert words in project_idea, words
    assert "ideas repository" in idea and "ideas repository" not in project_idea.split("## The `factory` command")[0]
    # The stand-in agent in the tests tells a review from other work by these words.
    assert "run review" in review
    for text in (ship, idea, plan, sessions.PROTOTYPE_FIRST, sessions.FOLLOW_UP, GUIDE):
        assert "run review" not in text


def test_every_factory_command_a_prompt_names_exists(capsys):
    named = set()
    for file in FILES:
        for span in re.findall(r"`(factory [^`]+)`", file.read_text()):
            words = span.split()[1:]
            path = []
            for word in words[:2]:  # a command is one or two plain words: `ask`, `ticket show`
                if not re.fullmatch(r"[a-z]+", word) or _help(capsys, [*path, word]) is None:
                    break
                path.append(word)
            flags = re.findall(r"(?<![\w-])--[a-z][a-z-]*", span)
            named.add((file.name, span, tuple(path), tuple(flags)))
    assert len(named) > 20
    helps: dict[str, str] = {}  # by file: the help of every command it names
    for name, span, path, flags in sorted(named):
        text = _help(capsys, list(path))
        assert text is not None and (path or flags == ("--help",)), f"{name}: `{span}` is not a factory command"
        helps[name] = helps.get(name, "") + text
        for flag in flags:
            assert _has(text, flag), f"{name}: `{span}` uses {flag}, which is not there"
    for file in FILES:  # a flag named by itself belongs to one of the commands its file names
        for flag in re.findall(r"`(--[a-z][a-z-]*)[ `]", file.read_text()):
            assert _has(helps.get(file.name, ""), flag), f"{file.name}: {flag} is no flag of a command named there"


def test_every_factory_command_there_is_has_its_place_in_the_guide():
    """The other way round: a command cannot be added to `cli.py` without the agents being told."""
    spans = re.findall(r"`(factory [^`]+)`", GUIDE)
    listed = guide.commands()
    assert len(listed) >= 15 and len({name for name, _, _ in listed}) == len(listed)
    for name, usage, what in listed:
        assert usage.startswith(f"factory {name}") and what.strip(), f"`factory {name}` needs a `help` line in cli.py"
        told = any(span == f"factory {name}" or span.startswith(f"factory {name} ") for span in spans)
        assert told, f"`factory {name}` is in cli.py and not in prompts/guide.md: say what it is for, and when"
    for closed in guide.CLOSED.values():  # what a kind may not do names commands and flags that exist
        for name in closed:
            command, _, flag = name.partition(" --")
            usage = next((usage for known, usage, _ in listed if known == command), None)
            assert usage is not None and (not flag or _has(usage, f"--{flag}")), name


def test_a_change_to_any_prompt_is_on_the_safety_floor():
    patterns = dict(floor.RULES)["AI prompts and model settings"]
    top = Path(sessions.__file__).parents[2]
    for file in FILES:
        assert floor.matches(str(file.relative_to(top)), patterns), file.name


def test_shipping_examples_cover_private_review_and_keep_the_public_claim():
    ship = sessions.PROMPTS["ship"].split("## Prototypes")[0]
    assert ship.index("factory change open") < ship.index("Check the open revision")
    for scope in ("existing-visual", "new-visual", "non-visual", "not-applicable"):
        assert scope in ship
    for words in ("--capture", "--before", "factory evidence design", "factory evidence reuse",
                  "factory criteria report", "--file", "unverified", "--scope", "older client", "## Evidence"):
        assert words in ship
    assert "privately in the assessment" in sessions.PROTOTYPE_FIRST
    assert "factory evidence list --review" in sessions.FOLLOW_UP
