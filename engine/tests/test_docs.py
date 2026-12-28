"""The user documentation under `docs/`: the reference is what the code makes now, everything there
is has its entry, no page names what does not exist, every written page names code that exists,
every glossary term has one home, and a page whose code changed without it is found."""

import os
import re
import subprocess

from factory import docs, floor, guide, intake, notify, settings
from factory.engine import Engine

SHAPE = ["What it is", "Why it exists", "How it works", "What you set up", "What can go wrong"]


def _read(path: str) -> str:
    return (docs.ROOT / path).read_text()


def _row(name: str) -> str:
    return f"| `{name}` |"


# --- the reference ----------------------------------------------------------------------------------


def test_the_reference_pages_are_what_the_code_makes_now():
    made = docs.generated()
    on_disk = {page.path for page in docs.pages(folders=("reference",))}
    assert on_disk == set(made), f"docs/reference/ holds other pages than the code makes. Run: {docs.REGENERATE}"
    for path, text in made.items():
        assert _read(path) == text, f"{path} is not what the code makes now. Run: {docs.REGENERATE}"


def test_every_setting_label_key_and_command_has_its_entry(store, tmp_path):
    """Whatever is added to the code needs its words in `factory.docs` and its line on a page."""
    page = _read("docs/reference/settings.md")
    assert set(docs.SETTINGS) == set(settings.DEFAULTS)  # each Console setting says what it does, and no other
    assert set(docs.ENGINE_SETTINGS) == {name for name, _ in docs.engine_settings()}
    install = [name for name, _ in docs.install_settings()]
    assert "FACTORY_PORT" in install and "FACTORY_VOLUME" in install and len(install) >= 7
    for name in [*settings.DEFAULTS, *install, *docs.ENGINE_SETTINGS, *notify.KINDS]:
        assert _row(name) in page, f"{name} has no line in docs/reference/settings.md"

    page = _read("docs/reference/labels.md")
    assert set(docs.adapters()) == set(Engine(store, tmp_path).adapters)  # the agents a real install drives
    for name in intake.every_label(docs.adapters()):
        assert f"`{name}`" in page, f"the label {name} is not in docs/reference/labels.md"
    for name in [*intake.STATE_LABELS.values(), "ready", *intake.FLAGS, "agent:<name>", "model:<id>", "level:<level>"]:
        assert _row(name) in page, f"the label {name} has no line in docs/reference/labels.md"

    page = _read("docs/reference/commands.md")
    listed = docs.commands()
    assert [command.name for command in listed] == [name for name, _, _ in guide.commands()] and len(listed) >= 15
    for command in listed:
        assert command.usage.startswith(f"factory {command.name}") and command.what, command.name
        assert f"\n## `factory {command.name}`\n" in page and f"\n```\n{command.usage}\n```\n" in page, command.name
    for closed in guide.CLOSED.values():
        for name, said in closed.items():
            assert f"`factory {name}`. *{said}*" in page, name

    page = _read("docs/reference/safety-floor.md")
    for name, patterns in [*floor.RULES, (floor.WEAKER_TESTS, floor.TESTS)]:
        assert f"| {name} |" in page and all(f"`{pattern}`" in page for pattern in patterns), name


# --- what the pages name --------------------------------------------------------------------------


def test_no_page_names_what_does_not_exist():
    for page in docs.every_page():
        faults = docs.unknown_names(_read(page.path))
        assert not faults, f"{page.path}: " + "; ".join(faults)


def test_a_name_that_does_not_exist_is_found():
    """The check itself: each of these is something a page might name that the factory does not have."""
    wrong = {
        "Set FACTORY_COLOUR to blue.": "FACTORY_COLOUR",
        "The agent runs `factory tickets list`.": "factory tickets list",
        "The agent runs `factory report --finished`.": "--finished",
        "It shows `state:paused`.": "state:paused",
        "Add the `urgent` label.": "urgent",
        "Add `agent:nobody`.": "agent:nobody",
        "Change `turn_hours` in Settings.": "turn_hours",
        "Change the `speed` setting.": "speed",
    }
    for text, name in wrong.items():
        faults = docs.unknown_names(text)
        assert len(faults) == 1 and name in faults[0], (text, faults)
    fine = (
        'Set FACTORY_PORT. The agent runs `factory ask --not-blocking "Which?" --option "One"`, `factory job wait '
        "<key>` and `factory <command> --help`. It shows `state:up-next` beside the `ready` label, `agent:claude`, "
        "`model:<id>` and `level:high`; one `state:` label. Change `turn_minutes`, or the `slots` setting.\n"
        "```toml\nanything = 1\n```\n```sh\nFACTORY_NOT_THERE=1 factory nothing\n```\n"
    )
    assert docs.unknown_names(fine) == ["FACTORY_NOT_THERE is not a name the factory reads or sets"]


def test_every_link_leads_somewhere():
    readme = docs.Page("README.md", {}, _read("README.md"))  # the repository's own, which points into these pages
    assert "(docs/README.md)" in readme.body
    for page in [readme, *docs.every_page()]:
        faults = docs.broken_links(page)
        assert not faults, f"{page.path}: " + "; ".join(faults)
    made_up = docs.Page(
        "docs/concepts/overview.md", {}, "[a](nowhere.md) [b](tickets.md#no-such-part) [c](https://x.test/)"
    )
    assert len(docs.broken_links(made_up)) == 3
    assert not docs.broken_links(docs.Page("docs/README.md", {}, "[a](concepts/tickets.md#what-it-is)"))


# --- the written pages ----------------------------------------------------------------------------


def test_every_written_page_names_code_that_exists():
    written = docs.written()
    assert len(written) >= 15
    for page in written:
        assert set(page.meta) <= {"title", "terms", "covers"}, f"{page.path}: front matter it should not have"
        assert isinstance(page.meta.get("title"), str) and page.meta["title"], f"{page.path} has no title"
        assert page.body.lstrip().startswith("# "), f"{page.path} does not start with its heading"
        covers = page.listed("covers")
        assert covers, f"{page.path} names no code under `covers:`. Say which files it describes."
        for path in covers:
            assert not path.startswith(("/", "docs/")) and ".." not in path, f"{page.path}: {path}"
            assert (docs.ROOT / path).exists(), f"{page.path} covers {path}, which is not there"
    for page in docs.pages(folders=("reference",)):  # a reference page covers nothing: it is made from the code
        assert not page.meta and page.body.startswith(docs.GENERATED), page.path


def test_every_concept_page_has_the_same_shape():
    concepts = docs.pages(folders=("concepts",))
    assert len(concepts) >= 8
    for page in concepts:
        headings = re.findall(r"^## (.+)$", docs.FENCE.sub("", page.body), re.MULTILINE)
        assert headings == SHAPE, f"{page.path} has the headings {headings}; a concept page has {SHAPE}"


def test_every_glossary_term_has_exactly_one_home():
    terms = docs.glossary()
    assert len(terms) >= 50 and len(set(terms)) == len(terms)
    homes: dict[str, list[str]] = {}
    for page in docs.pages():
        for term in page.listed("terms"):
            homes.setdefault(term, []).append(page.path)
            said = f"**{term.lower()}" in page.body.lower()
            assert said, f"{page.path} is the home of {term} and never puts it in bold"
    for term, pages in homes.items():
        assert term in terms, f"{pages[0]} is the home of {term}, which is not a term of GLOSSARY.md"
        assert len(pages) == 1, f"{term} has more than one home: {', '.join(pages)}"
    for term in docs.AWAITING:
        assert term in terms, f"{term} awaits a home page in factory.docs and is not a term of GLOSSARY.md"
        assert term not in homes, f"{term} has a home now ({homes.get(term)}): take it off AWAITING in factory.docs"
    homeless = [term for term in terms if term not in homes and term not in docs.AWAITING]
    assert not homeless, f"no page is the home of {', '.join(homeless)}: add each to one page's `terms:`"


def test_front_matter_is_read_and_a_bad_one_says_so():
    page = "---\ntitle: A page\nterms:\n  - One\n  - Two words\ncovers:\n  - a/b.py\n---\n\n# A page\n"
    meta, body = docs.front_matter(page)
    assert meta == {"title": "A page", "terms": ["One", "Two words"], "covers": ["a/b.py"]} and body == "\n# A page\n"
    assert docs.front_matter("# No front matter\n") == ({}, "# No front matter\n")
    for bad in ("---\ntitle: Never closed\n", "---\n- a list with no name\n---\n"):
        try:
            docs.front_matter(bad)
        except ValueError:
            continue
        raise AssertionError(bad)


# --- a page that fell behind its code -----------------------------------------------------------


def _repo(tmp_path):
    """A small repository with one written page, and a way to commit to it."""
    env = os.environ | {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull}
    who = ["-c", "user.name=Test", "-c", "user.email=test@example.com", "-c", "commit.gpgsign=false"]

    def git(*args: str) -> str:
        done = subprocess.run(["git", *who, *args], cwd=tmp_path, env=env, capture_output=True, text=True, check=True)
        return done.stdout.strip()

    def commit(message: str, files: dict[str, str]) -> str:
        for path, text in files.items():
            file = tmp_path / path
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_text(text)
        git("add", "-A")
        git("commit", "--quiet", "-m", message)
        return git("rev-parse", "HEAD")

    git("init", "--quiet", "--initial-branch=main")
    page = "---\ntitle: A page\ncovers:\n  - engine/thing.py\n  - engine/parts/\n---\n\n# A page\n"
    files = {"docs/concepts/page.md": page, "engine/thing.py": "1\n", "engine/parts/a.py": "1\n", "other.py": "1\n"}
    first = commit("Start", files)
    return commit, first


def test_a_page_is_behind_when_its_code_changed_and_it_did_not(tmp_path):
    commit, first = _repo(tmp_path)
    page = "docs/concepts/page.md"
    assert docs.behind(f"{first}..HEAD", tmp_path) == docs.Behind({}, [])

    commit("Not covered by any page", {"other.py": "2\n"})
    assert not docs.behind(f"{first}..HEAD", tmp_path).pages

    changed = commit("Change the thing", {"engine/thing.py": "2\n"})
    found = docs.behind(f"{first}..HEAD", tmp_path)
    assert list(found.pages) == [page] and not found.stated
    ((late, files),) = found.pages[page]
    assert (late.sha, late.subject, files) == (changed, "Change the thing", ["engine/thing.py"])
    said = "\n".join(docs.report(f"{first}..HEAD", found))
    assert page in said and changed[:9] in said and "engine/thing.py" in said and "Docs-unchanged:" in said

    # A reason lets its own commit through, in a folder the page covers, and no other commit.
    reason = "Docs-unchanged: a name inside changed, nothing an owner sees"
    stated = commit(f"Tidy a part\n\n{reason}", {"engine/parts/a.py": "2\n"})
    found = docs.behind(f"{first}..HEAD", tmp_path)
    assert [commit_.sha for commit_, _ in found.pages[page]] == [changed]
    assert [(commit_.sha, pages) for commit_, pages in found.stated] == [(stated, [page])]
    only = docs.behind(f"{changed}..HEAD", tmp_path)
    said = "\n".join(docs.report("these", only))
    assert (
        not only.pages and "nothing an owner sees" in said and "no page is behind the code it covers in these" in said
    )

    # The page changed in the same range: it is up to date with all of it.
    wider = "---\ntitle: A page\ncovers:\n  - engine/\n---\n\n# A page\n"
    commit("Bring the page up to date", {"docs/concepts/page.md": wider})
    assert docs.behind(f"{first}..HEAD", tmp_path) == docs.Behind({}, [])
    after = commit("An empty reason is no reason\n\nDocs-unchanged:", {"engine/new.py": "1\n"})
    assert list(docs.behind(f"{after}~1..HEAD", tmp_path).pages) == [page]


def test_the_command_says_how_it_went(capsys):
    assert docs.main(["stale", "0000000000000000000000000000000000000000..HEAD"]) == 0  # the first push of a branch
    assert "nothing to compare" in capsys.readouterr().out
    assert docs.main(["stale", "no-such-commit..HEAD"]) == 2
    assert "git could not read no-such-commit..HEAD" in capsys.readouterr().err
