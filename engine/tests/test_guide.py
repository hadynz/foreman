"""What a session is told it has, what `factory help` answers later, and that the refusals named
for each kind of session are the ones the Engine gives."""

import asyncio

import pytest

from factory import guide, sessions
from factory.auth import Refused
from factory.modules.browser import browser
from factory.modules.ideas import discovery
from factory.modules.machines import jobs, machines
from factory.sessions import NOTHING_REPORTED

KIND_REFUSALS = {"not_an_idea", "not_a_plan", "not_a_review", "not_for_ideas", "not_for_reviews", "no_project"}


@pytest.mark.module(name="machines")
def test_a_session_is_told_what_it_has_and_factory_help_says_it_again_as_it_is_now(live):
    async def script(turn, sh):
        await sh("factory help > before.txt")
        # While the turn runs, a machine is connected and opened to the project.
        box = {"name": "box", "kind": "local", "os": "linux", "offers": ["tool"], "projects": [project["id"]]}
        machines.add(live.engine, box | {"notes": "Its tool is kept in /opt/tool."})
        await sh("factory help > after.txt")
        return
        yield  # an agent's script is a generator of events; this one has none of its own

    project = live.project()
    live.fake.script = script
    ticket = live.ticket(project["id"])
    stopped = live.wait(ticket["id"], "needs_owner")
    assert stopped["sessions"][0]["end_reason"] == NOTHING_REPORTED, live.events(stopped["sessions"][0]["id"])

    told = live.fake.turns[0].message  # the first message: the guide, then this session's facts as it started
    assert told.index("## The `factory` command") < told.index("## This session") and guide.AT_START in told
    repo = project["repos"][0]["host_ref"]
    where = f"in the project Demo, in its repository {repo}, on your branch `"
    assert f"- **Ticket:** {ticket['key']}, a ticket to ship, {where}" in told
    assert "**Not open to a session of this kind:** `factory round publish`, `factory ticket draft --project`." in told
    assert "- **Connected machines open to this project:** none." in told
    # How to set up and check the repository is the repository's to say: the factory names no command.
    assert "factory.toml" not in told and "its agents file first" in told and "its README second" in told
    assert "other repositories" not in told  # said only of a project that has more than one
    assert "run review" not in told  # the stand-in agent of other tests tells a review by these words

    workdir = live.fake.turns[0].workdir
    before, after = (workdir / "before.txt").read_text(), (workdir / "after.txt").read_text()
    assert "## What you can run" in before and "- `factory ticket show`: " in before
    assert "- `factory run [--on MACHINE]" in before and "\n- `factory round publish" not in before
    assert f'  - `factory round publish`: "{guide.ROUNDS}"' in before and guide.AT_START not in before
    assert "- `factory desktop screenshot [--on MACHINE]" in before and "[--desktop]" in before
    assert "- **Connected machines open to this project:** none." in before and "box" not in before
    # The machine that came since, with the owner's notes about it.
    assert "  - box (linux; offers tool): not checked yet; takes no desktop jobs; 1 job at once." in after
    assert f"    {guide.NOTES}\n    > Its tool is kept in /opt/tool." in after


def _tried(live, session, name: str) -> Refused | None:
    """Do what a command of that name does, as this session, and give the refusal if there is one."""
    store = live.store
    try:
        if name == "round publish":
            with store.write() as conn:
                discovery.publish_round(conn, session, {})
        elif name == "ticket draft":
            sessions.draft_ticket(store, session, "A piece of work", "Wanted.", "", [])
        elif name == "ticket draft --project":
            sessions.draft_ticket(store, session, "A piece of work", "Wanted.", "", [], "Demo")
        elif name == "change open":  # with no title: whatever kind may open one is refused for that, at once
            asyncio.run(sessions.open_change(live.engine, session, "", "A body."))
        elif name == "report --done":
            sessions.report(store, session, "Finished.", True)
        elif name == "run":  # on a machine there is not: whatever kind may run one is refused for that
            asyncio.run(jobs.check(live.engine, session, {"command": "true", "on": "nowhere"}))
        elif name == "desktop screenshot":
            asyncio.run(jobs.picture(live.engine, session, {"on": "nowhere"}))
        elif name == "screenshot":  # of no address: whatever kind may take one is refused for that
            asyncio.run(browser.screenshot(live.engine, session, {"address": ""}))
        elif name == "record":
            asyncio.run(browser.record(live.engine, session, {"steps": []}))
        elif name == "browser":  # the tests run sessions as processes, where there is none to connect to
            asyncio.run(browser.address(live.engine, session))
        else:
            raise AssertionError(f"this test does not know how to try `factory {name}`")
    except Refused as refused:
        return refused
    return None


def test_what_each_kind_may_not_do_is_what_the_engine_refuses(live):
    ticket = live.ticket(live.project()["id"])
    live.wait(ticket["id"], "done")
    with live.store.read() as conn:
        session = conn.execute("SELECT * FROM sessions WHERE ticket_id = ?", (ticket["id"],)).fetchone()
    names = sorted({name for closed in guide.CLOSED.values() for name in closed})
    assert set(guide.CLOSED) == set(sessions.PROMPTS) == set(guide.KINDS)
    for kind, closed in guide.CLOSED.items():
        with live.store.write() as conn:
            conn.execute("UPDATE tickets SET kind = ? WHERE id = ?", (kind, ticket["id"]))
        for name in names:
            refused = _tried(live, session, name)
            if name in closed:  # named as closed: refused, in the words the session is given
                assert refused is not None and refused.message == closed[name], (kind, name, refused)
            elif not any(name.startswith(f"{other} ") for other in closed):  # not named: open to this kind
                assert refused is None or refused.code not in KIND_REFUSALS, (kind, name, refused.message)
        with live.store.read() as conn:
            told, asked = guide.facts(conn, session), guide.help_text(conn, session)
        for name, words in closed.items():
            assert f"`factory {name}`" in told and words not in told and f'`factory {name}`: "{words}"' in asked
        assert (guide.SHIP_REVIEW in asked) == (kind == "ship")
        listed = asked.split("## This session")[0]  # the commands open to this kind, and no other
        for name, usage, _ in guide.commands():
            assert (f"\n- `{usage}`: " in listed) == (name not in closed), (kind, name)
        assert f", {guide.KINDS[kind]}, " in told
        if kind == "review":
            assert "which belongs to no project" in told and "This project" not in told
        else:  # the stand-in agent of other tests tells a review from other work by these words
            assert "run review" not in told
