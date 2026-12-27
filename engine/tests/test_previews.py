"""Prototypes are kept in the Engine's own repository, and sent on to the ideas repository."""

import asyncio
import subprocess

from factory.connectors.base import GitAccess
from factory.modules.ideas import previews, runtime
from factory.store import now


def git(where, *args: str) -> str:
    done = subprocess.run(["git", "-C", str(where), *args], capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    return done.stdout.strip()


def save(repo, folder: str, text: str) -> None:
    """Save one prototype in the repository of prototypes, as publishing does."""

    async def saved() -> None:
        await previews.ensure(repo)
        (repo / folder).mkdir(parents=True)
        (repo / folder / "index.html").write_text(text)
        await previews._commit(repo, folder, f"{folder}: a prototype")

    asyncio.run(saved())


def test_pushing_builds_on_the_prototypes_the_ideas_repository_already_has(tmp_path):
    ideas, elsewhere, here = tmp_path / "ideas.git", tmp_path / "elsewhere", tmp_path / "here"
    subprocess.run(["git", "init", "--quiet", "--bare", str(ideas)], check=True)
    # The ideas repository already holds prototypes, saved from somewhere else.
    save(elsewhere, "T-1/r1", "theirs")
    save(elsewhere, "T-7/r1", "only theirs")
    asyncio.run(previews.push(elsewhere, GitAccess(url=str(ideas))))
    # And this factory saved some before that repository was chosen, one in a folder of the same name.
    save(here, "T-1/r1", "ours")
    save(here, "T-2/r1", "only ours")

    asyncio.run(previews.push(here, GitAccess(url=str(ideas))))
    asyncio.run(previews.push(here, GitAccess(url=str(ideas))))  # again: nothing changes

    kept = git(ideas, "ls-tree", "-r", "--name-only", "prototypes").split()
    assert kept == ["T-1/r1/index.html", "T-2/r1/index.html", "T-7/r1/index.html"]
    assert git(ideas, "rev-parse", "prototypes") == git(here, "rev-parse", "HEAD")
    # A prototype this factory serves is never rewritten by what was already there.
    assert (here / "T-1/r1/index.html").read_text() == "ours"
    assert git(ideas, "show", "prototypes:T-1/r1/index.html") == "ours"
    # A later prototype for the same ticket takes the next free name.
    assert previews._free_folder(here, "T-1", 1) == "T-1/r2" and previews._free_folder(here, "#12", 1) == "12/r1"

    # A factory with nothing saved yet starts from what the ideas repository has.
    fresh = tmp_path / "fresh"
    asyncio.run(previews.ensure(fresh))
    asyncio.run(previews.push(fresh, GitAccess(url=str(ideas))))
    assert git(fresh, "rev-parse", "HEAD") == git(ideas, "rev-parse", "prototypes")


def test_a_prototype_from_before_is_moved_into_the_repository_and_still_served(desk):
    project = desk.project()
    ticket = desk.ticket(project["id"], start=False)
    old = desk.engine.data_dir / "previews" / "an-old-token"
    old.mkdir(parents=True)
    (old / "index.html").write_text("<h1>Old</h1>")
    with desk.store.write() as conn:
        conn.execute(
            "INSERT INTO previews (ticket_id, rev, title, path, created_at) VALUES (?, 1, 'Old one', ?, ?)",
            (ticket["id"], "an-old-token", now()),
        )
    assert desk.http.get("/previews/an-old-token/").status_code == 404  # not in the repository yet

    asyncio.run(previews.adopt(desk.engine))  # what the Engine does when it starts

    page = desk.http.get("/previews/an-old-token/", headers={"Cookie": ""})
    assert page.status_code == 200 and "<h1>Old</h1>" in page.text
    assert page.headers["content-security-policy"] == previews.POLICY
    assert (runtime(desk.engine).prototypes_dir / ticket["key"] / "r1" / "index.html").is_file() and not old.exists()


def test_sync_keeps_local_revision_immutable_when_upstream_edits_it(tmp_path):
    ideas, elsewhere, here = tmp_path / "ideas.git", tmp_path / "elsewhere", tmp_path / "here"
    subprocess.run(["git", "init", "--quiet", "--bare", str(ideas)], check=True)
    access = GitAccess(url=str(ideas))
    save(here, "books/94-find/r1/site", "reviewed")
    asyncio.run(previews.push(here, access))
    asyncio.run(previews.ensure(elsewhere))
    asyncio.run(previews.push(elsewhere, access))
    changed = elsewhere / "books/94-find/r1/site"
    (changed / "index.html").write_text("replaced")
    (changed / "extra.js").write_text("new")
    asyncio.run(previews._commit(elsewhere, "books/94-find/r1", "Upstream edits"))
    save(elsewhere, "books/42-search/r1/site", "unrelated")
    git(elsewhere, "push", str(ideas), "HEAD:prototypes")
    asyncio.run(previews.push(here, access))
    assert (here / "books/94-find/r1/site/index.html").read_text() == "reviewed"
    assert not (here / "books/94-find/r1/site/extra.js").exists()
    assert (here / "books/42-search/r1/site/index.html").read_text() == "unrelated"
