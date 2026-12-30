"""Running a session: one agent working on one ticket, a turn at a time.

A turn gets a fresh key. With it the session can use the `factory` command and the push gate for
as long as the turn runs; the key stops working when the turn ends. The agent's own program is
told nothing else about the factory, and holds no credential for the code host.

How a turn's end decides the session's state, and with it the ticket's (`TICKET_AFTER`):
- the agent asked the owner a question      -> needs owner; the owner's answer starts the next turn
- it reported done and its change is open   -> parked, and the ticket moves to checks, on a code host
                                               that can merge (`factory.delivery` takes it from
                                               there); done, on one that cannot
- it ended with neither                     -> reminded once, in the same session (`REMIND`); after that the
                                               session stops and its last message is kept on the ticket. On a
                                               ticket where a session stopped that way before, it waits on the
                                               owner instead, so no further session starts (`_nothing_reported`)
- anything else                             -> failed: the ticket needs the owner, and says why
"""

from __future__ import annotations

import asyncio
import base64
import binascii
import hashlib
import json
import secrets
import sqlite3
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import TYPE_CHECKING

from factory import (
    after_merge,
    builds,
    criteria,
    designs,
    drafts,
    evidence,
    gate,
    guide,
    images,
    modules,
    notify,
    outbox,
    owner_pictures,
    settings,
    variables,
    work,
)
from factory.agents import prices
from factory.agents.base import (
    AllowanceRead,
    Ended,
    LimitReached,
    Reported,
    Started,
    TurnSpec,
    Usage,
    Used,
    event_data,
)
from factory.auth import Refused
from factory.connectors.base import GitAccess, Repo
from factory.procs import Place, Result
from factory.store import Store, hint, now
from factory.workbench import Unavailable

if TYPE_CHECKING:
    from factory.engine import Engine

PROMPTS_DIR = Path(__file__).parent / "prompts"


def _prompt(name: str) -> str:
    return (PROMPTS_DIR / f"{name}.md").read_text()


# The parts several prompts share, each kept in a file of its own so every prompt says the same.
# A prompt takes one by naming it in braces. `prototypes` (the rules for a prototype) itself takes
# `adjustments` (the one paragraph about the script a prototype may include), so it is filled first.
# `guide` is what the `factory` command offers: every kind of session gets it, at the end of its
# prompt, and the facts of the session itself follow it (`factory.guide`).
SHARED = ("prototypes", "adjustments", "asking", "change", "owner", "guide")


def _filled(text: str) -> str:
    """A prompt with every shared part it names put in. `{ticket}` is left for the turn to fill."""
    for name in SHARED:
        text = text.replace("{" + name + "}", _prompt(name).strip())
    return text


# What each kind of ticket's session is first told. An idea that belongs to a project is explored
# against that project's code, and is told so in words of its own (`prompt_of`).
PROMPTS = {
    kind: _filled(_prompt(name)).rstrip()
    for kind, name in (("ship", "ship"), ("idea", "explore"), ("plan", "plan"), ("review", "review"))
}
EXPLORE_PROJECT = _filled(_prompt("explore-project")).rstrip()


def prompt_of(session: sqlite3.Row) -> str:
    """The first words of a session, from a row that has its ticket's kind and `project_idea`."""
    first = EXPLORE_PROJECT if session["project_idea"] else PROMPTS[session["ticket_kind"]]
    return first.replace("{ticket}", session["ticket_key"])
PROTOTYPE_FIRST = "\n\n" + _filled(_prompt("prototype-first")).strip()  # added for a ticket that asks for one
FOLLOW_UP = "\n\n" + _filled(_prompt("follow-up")).strip()  # added for a ticket reopened after its change merged
NO_ROUND = "The agent ended its turn without publishing a round."
NO_REASON = "The agent program stopped without saying why."
NOTHING_REPORTED = "The agent ended its turn without asking a question or reporting the work done."
# Said to an agent whose turn ended with neither a report nor a question, once in a session, in the same session.
REMIND = (
    "Your turn ended without `factory report --done` or `factory ask`, so the factory cannot tell how the work "
    "stands. End this turn with one of them. Once the work is finished, report it done; where it ends in a change, "
    "open the change first. If you are waiting on the owner, or cannot finish, put that to them with `factory ask`, "
    "saying what you found. This is the only reminder: a turn that ends again without one stops this session."
)
# What the owner is told when a session stopped after its reminder: the first time on a ticket, and after that.
STOPPED_ONCE = "The factory reminded it once to end with a report or a question, and its next turn ended the same way."
STOPPED_AGAIN = (
    "Another session on this ticket ended its turn without asking a question or reporting the work done, also after "
    "a reminder, so the factory starts no further session for it."
)
LAST_WORDS = 2000  # characters of the agent's last message kept on the ticket
RESTARTED = (
    "The factory restarted while you were working, and your turn was cut off. Look at what you had "
    "done (`git status`, `git log`), check what took effect before repeating any step, then carry on."
)
LIMIT_RESET = "Your account's usage limit has reset. Carry on from where you stopped."
FROM_MAIN = (
    "Your working copy was put at the newest `{main}` ({commit}) for this round: what you tried in it before "
    "is gone. Read again what changed there since your last round, if it matters."
)
HOLD_WITHOUT_A_TIME = 30 * 60  # seconds to wait when a usage limit comes with no reset time
# Where a ticket goes when its session's turn ends in each state.
TICKET_AFTER = {"done": "done", "parked": "checks", "needs_owner": "needs_owner", "failed": "needs_owner"}


def key_hash(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()


def for_key(store: Store, key: str | None) -> sqlite3.Row | None:
    """The session whose running turn this key belongs to, or None."""
    if not key:
        return None
    with store.read() as conn:
        return conn.execute(
            "SELECT s.*, t.key AS ticket_key, t.round AS ticket_round FROM sessions s "
            "JOIN tickets t ON t.id = s.ticket_id "
            "WHERE s.key_hash = ? AND s.state = 'working'",
            (key_hash(key),),
        ).fetchone()


def record(store: Store, session_id: int, turn_id: int | None, kind: str, data: dict) -> None:
    with store.write() as conn:
        hint(conn, "session", session_id)  # only the page showing this session loads its events again
        conn.execute(
            "INSERT INTO session_events (session_id, turn_id, at, type, data) VALUES (?, ?, ?, ?, ?)",
            (session_id, turn_id, now(), kind, json.dumps(data)),
        )


def close(
    conn: sqlite3.Connection, session_id: int, ticket_id: int, state: str, reason: str = "", said: str = ""
) -> None:
    """End a turn: set the session's state, retire its key, and move the ticket to match. `said` is put in the
    comment of a session that stopped, before what the owner can do."""
    over = state in ("done", "failed")
    conn.execute(
        "UPDATE sessions SET state = ?, key_hash = NULL, end_reason = ?, ended_at = ? WHERE id = ?",
        (state, reason, now() if over else None, session_id),
    )
    conn.execute(
        "UPDATE turns SET ended_at = ?, end_reason = ? WHERE session_id = ? AND ended_at IS NULL",
        (now(), reason or state, session_id),
    )
    by = "Factory" if state == "failed" or reason else "The agent"
    work.set_state(conn, ticket_id, TICKET_AFTER[state], by)
    if state == "needs_owner":
        asked = conn.execute("SELECT question FROM sessions WHERE id = ?", (session_id,)).fetchone()
        notify.about(conn, "question", ticket_id, asked["question"] or "")
    elif state == "failed":
        notify.about(conn, "stopped", ticket_id, reason)
    if state == "failed":
        why = reason if reason.endswith((".", "!", "?")) else f"{reason}."
        said = f"\n\n{said}\n\n" if said else " "
        words = f"The session stopped: {why}{said}Press Start to try again."
        work.comment(conn, ticket_id, "factory", "Factory", words)


# --- one turn -----------------------------------------------------------------------------------


def _safe_error(message: str, project_env: dict[str, str]) -> str:
    if any(value and value in message for value in project_env.values()):
        return "The agent program failed. Its error contained a project value and was withheld."
    return message


def _env(place: Place, key: str, access: GitAccess) -> dict[str, str]:
    """The base environment before provider and project settings. Nothing inherited from the Engine."""
    return {
        **place.env(),  # the path, with the `factory` command on it, and the home folder, as they are there
        "GIT_TERMINAL_PROMPT": "0",
        "GIT_AUTHOR_NAME": access.author_name,
        "GIT_AUTHOR_EMAIL": access.author_email,
        "GIT_COMMITTER_NAME": access.author_name,
        "GIT_COMMITTER_EMAIL": access.author_email,
        "FACTORY_URL": place.url,  # where the Engine is, seen from there
        "FACTORY_SESSION_KEY": key,
    }


# The turn's key reaches git from the turn's environment, where the shell reads it: it is never
# part of a command line the Engine starts. "$1" is the push gate's address for this repository.
BEARER = '"http.extraHeader=Authorization: Bearer $FACTORY_SESSION_KEY"'
# The folder is the session's own, and empty, unless a restart of the Engine cut off a clone into it:
# what that left is cleared first.
CLONE = f'find . -mindepth 1 -delete && git -c {BEARER} clone --quiet "$1" .'
POINT = 'git remote set-url origin "$1" && git config http.extraHeader "Authorization: Bearer $FACTORY_SESSION_KEY"'


async def _git(place: Place, args: list[str], env: dict[str, str], cwd: Path, check: bool = True) -> Result:
    return await place.run(["git", *args], env, cwd, check)


def _gate(place: Place, repo: Repo) -> str:
    return f"{place.url}/gate/{repo.id}.git"


async def _make_working_copy(place: Place, session: sqlite3.Row, repo: Repo, env: dict, path: Path) -> None:
    """The session's own clone, in its folder, which is there. Its only remote is the push gate."""
    await place.run(["sh", "-c", CLONE, "sh", _gate(place, repo)], env, path)
    for setting, value in (("push.default", "current"), ("push.autoSetupRemote", "true")):
        await _git(place, ["config", setting, value], env, path)
    await _use_key(place, path, repo, env)
    branch = session["branch"]
    find = ["rev-parse", "--verify", "--quiet", f"refs/remotes/origin/{branch}"]
    earlier = await _git(place, find, env, path, check=False)
    start = f"origin/{branch}" if earlier.code == 0 else f"origin/{repo.main_branch}"
    await _git(place, ["checkout", "--quiet", "--no-track", "-b", branch, start], env, path)


async def _from_main(place: Place, session: sqlite3.Row, repo: Repo, env: dict, path: Path) -> str:
    """Put an exploring session's working copy at its repository's main branch as it is now, and
    return that commit. What the agent tried in it before is thrown away: an exploration keeps
    nothing in its copy, and each round reads the newest code. Ignored files, such as packages the
    agent installed, are kept."""
    main = repo.main_branch
    await _git(place, ["fetch", "--quiet", "origin", f"+refs/heads/{main}:refs/remotes/origin/{main}"], env, path)
    branch = ["checkout", "--quiet", "--force", "--no-track", "-B", session["branch"], f"origin/{main}"]
    await _git(place, branch, env, path)
    await _git(place, ["clean", "--quiet", "--force", "-d"], env, path)
    return (await _git(place, ["rev-parse", "--short", "HEAD"], env, path)).out.strip()


async def _use_key(place: Place, workdir: Path, repo: Repo, env: dict) -> None:
    """Give the working copy this turn's key, and the gate's address as it is from where the turn
    runs: a working copy made before sessions had containers still names the Engine's own machine."""
    await place.run(["sh", "-c", POINT, "sh", _gate(place, repo)], env, workdir)


async def run_turn(engine: Engine, session_id: int) -> None:
    """Run the next turn of a session that holds a slot, then set its state from how the turn ended."""
    store = engine.store
    with store.read() as conn:
        session = conn.execute(
            "SELECT s.*, t.key AS ticket_key, t.round AS ticket_round, t.kind AS ticket_kind, t.project_id, "
            "t.prototype_first, t.kind = 'idea' AND a.ideas = 0 AS project_idea FROM sessions s "
            "JOIN tickets t ON t.id = s.ticket_id JOIN projects a ON a.id = t.project_id WHERE s.id = ?",
            (session_id,),
        ).fetchone()
        minutes = settings.read(conn)["turn_minutes"]
    limit_reset: str | None = None
    key = secrets.token_urlsafe(32)
    turn_id: int | None = None
    ended: Ended | None = None
    park = False
    place: Place | None = None
    project_env: dict[str, str] = {}
    try:
        adapter = engine.adapters[session["agent"]]
        repo, host = engine.repo_and_host(session["repo_id"])
        park = bool(getattr(host, "merges", False))  # a host that can merge has checks to wait for
        access = await host.git_access(repo)
        account = engine.account(session["account_id"])
        workdir = Path(session["workdir"] or engine.work_dir / f"s{session_id}")
        gate_path = await gate.ensure(engine.gate_dir, repo.id)
        # A first turn starts from the main branch as it is now, and so does every round of an idea of a project.
        if not session["workdir"] or (session["project_idea"] and session["pending_reply"] is not None):
            await gate.fetch_main(gate_path, access, repo.main_branch)
        # The repository's own image, where it has a setup script: built first when it is not
        # there, while this session waits and holds no slot (`factory.images`).
        chosen = await images.for_session(engine, session)
        place = engine.session_place(session_id, workdir, account, chosen.image)
        await place.ready()
        await engine.allowance.preempt(account.id)
        await engine.ensure_account_folder(account, place)
        env = _env(place, key, access) | adapter.turn_env(account)
        with store.write() as conn:
            conn.execute("UPDATE sessions SET key_hash = ? WHERE id = ?", (key_hash(key), session_id))
            # Take one snapshot for the agent and its guide. Setup and git still get only env.
            project_env = variables.for_turn(conn, session["project_id"], session["ticket_kind"])
        names = tuple(project_env)
        if not session["workdir"] or not session["agent_session_id"]:
            with store.read() as conn:
                browser = modules.browser_state(engine, session["agent"])
                first = prompt_of(session) + "\n\n" + guide.facts(conn, session, browser=browser, names=names)
        if session["workdir"]:
            await _use_key(place, workdir, repo, env)
            message = session["pending_message"] or "Carry on."
            # Each round of an idea of a project reads the newest code, however long the owner took to reply. A
            # turn that carries on the same round (after a usage limit or a restart) keeps what it had.
            if session["project_idea"] and session["pending_reply"] is not None:
                commit = await _from_main(place, session, repo, env, workdir)
                message += f"\n\n{FROM_MAIN.format(main=repo.main_branch, commit=commit)}"
            if not session["agent_session_id"]:
                # A new provider cannot resume the old provider's conversation. Retain the
                # branch, uncommitted work, ticket context and the most recent question.
                with store.read() as conn:
                    previous = conn.execute(
                        "SELECT body FROM ticket_comments WHERE ticket_id = ? AND who = 'agent' "
                        "ORDER BY id DESC LIMIT 1", (session["ticket_id"],)
                    ).fetchone()
                context = first
                if session["ticket_kind"] == "ship" and session["prototype_first"]:
                    context += PROTOTYPE_FIRST
                message = (
                    context + "\n\nContinue the previous agent's work on the current branch. "
                    "Run `factory ticket show` to read the thread and inspect git status and the diff. "
                    "Preserve the working copy.\n"
                    + (f"Previous agent: {previous['body'][:4000]}\n" if previous else "") + message
                )
        else:
            await _make_working_copy(place, session, repo, env, workdir)
            message = first
            feature = modules.CATALOG.get(modules.TICKETS.get(session["ticket_kind"]))
            if feature and feature.before_turn:
                await feature.before_turn(engine, session["ticket_id"], place, workdir, env)
            if session["ticket_kind"] == "ship" and session["prototype_first"]:
                message += PROTOTYPE_FIRST
            if session["ticket_round"] > 1:
                message += FOLLOW_UP
        with store.write() as conn:
            n = conn.execute("SELECT count(*) FROM turns WHERE session_id = ?", (session_id,)).fetchone()[0] + 1
            turn_id = int(
                conn.execute(
                    "INSERT INTO turns (session_id, n, message, started_at, agent, model, level, reply, routing) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (session_id, n, message, now(), session["agent"], session["model"],
                     session["level"], session["pending_reply"], session["routing"]),
                ).lastrowid
            )
            conn.execute(
                "UPDATE sessions SET workdir = ?, pending_message = NULL, pending_reply = NULL, "
                "pending_preview_id = NULL WHERE id = ?",
                (str(workdir), session_id),
            )
        turn = TurnSpec(
            message,
            workdir,
            project_env | env,
            account,
            model=session["model"],
            agent_session_id=session["agent_session_id"],
            level=session["level"],
            place=place,
        )
        events = adapter.run_turn(turn)
        try:
            async with asyncio.timeout(minutes * 60) as clock:
                engine.variable_names[session_id] = names
                engine.clocks[session_id] = clock  # stopped while the session waits for a connected machine
                async for event in events:
                    if isinstance(event, AllowanceRead):
                        if account.kind == "subscription":
                            engine.allowance.record(account.id, event.windows, now(), adapter=adapter)
                        continue  # account metadata, never part of a ticket's activity
                    if isinstance(event, Used):
                        _used(store, turn_id, event.usage)
                        continue  # what the turn has used so far, kept on the turn, never part of its activity
                    if isinstance(event, Started | Reported):
                        with store.write() as conn:
                            conn.execute(
                                "UPDATE turns SET model_seen = COALESCE(?, model_seen), "
                                "level_seen = COALESCE(?, level_seen) WHERE id = ?",
                                (event.model, event.level, turn_id),
                            )
                            if isinstance(event, Started):
                                conn.execute(
                                    "UPDATE sessions SET agent_session_id = ?, model_seen = ? WHERE id = ?",
                                    (event.agent_session_id, event.model, session_id),
                                )
                            elif event.model:
                                conn.execute(
                                    "UPDATE sessions SET model_seen = ? WHERE id = ?", (event.model, session_id)
                                )
                        if isinstance(event, Reported):
                            continue  # turn metadata, not an extra step in the activity log
                    if isinstance(event, Ended) and event.error:
                        event = replace(event, error=_safe_error(event.error, project_env))
                    record(store, session_id, turn_id, event.type, event_data(event))
                    if isinstance(event, LimitReached):
                        limit_reset = event.resets_at
                    if isinstance(event, Ended):
                        ended = event
        except TimeoutError:
            ended = Ended("stopped", f"The turn ran for more than {minutes} minutes and was stopped.")
            record(store, session_id, turn_id, ended.type, event_data(ended))
        finally:
            engine.variable_names.pop(session_id, None)
            engine.clocks.pop(session_id, None)
            await events.aclose()  # stops the agent program if it is still running
        if ended is None:
            ended = Ended("failed", NO_REASON)
            record(store, session_id, turn_id, ended.type, event_data(ended))
        if ended.reason == "failed" and (why := await place.trouble()):
            # The place itself had trouble, such as a process killed at the session's memory limit.
            why = _safe_error(why, project_env)
            ended = Ended("failed", f"{ended.error} {why}".strip(), ended.usage)
            record(store, session_id, turn_id, "message", {"text": why})
    except Exception as problem:  # noqa: BLE001 - whatever went wrong becomes the session's stated reason
        said = str(problem) if isinstance(problem, Unavailable) else f"{type(problem).__name__}: {problem}"
        ended = Ended("failed", _safe_error(said, project_env))
        record(store, session_id, turn_id, ended.type, event_data(ended))
    _finish(store, session_id, ended, park, limit_reset, turn_id)
    if place is not None:
        with store.read() as conn:
            state = conn.execute("SELECT state FROM sessions WHERE id = ?", (session_id,)).fetchone()["state"]
        if state not in work.LIVE:  # the session is over: what it ran in goes, its working copy stays
            await place.remove()


def _hold(conn: sqlite3.Connection, session: sqlite3.Row, resets_at: str | None, said: str) -> None:
    """The account hit its usage limit: hold it, and queue the session to carry on when it resets."""
    until = resets_at or (datetime.now(UTC) + timedelta(seconds=HOLD_WITHOUT_A_TIME)).strftime("%Y-%m-%dT%H:%M:%SZ")
    conn.execute(
        "UPDATE accounts SET held_until = ?, held_reason = ? WHERE id = ?",
        (until, said or "It reached its usage limit.", session["account_id"]),
    )
    conn.execute(
        "UPDATE sessions SET state = 'queued', key_hash = NULL, not_before = ?, pending_message = ? WHERE id = ?",
        (until, LIMIT_RESET, session["id"]),
    )
    conn.execute(
        "UPDATE turns SET ended_at = ?, end_reason = 'limit' WHERE session_id = ? AND ended_at IS NULL",
        (now(), session["id"]),
    )
    when = "when the limit resets" if resets_at else "in half an hour, to see whether the limit has reset"
    words = f"The agent's account reached its usage limit. This session carries on {when} ({until})."
    work.comment(conn, session["ticket_id"], "factory", "Factory", words)
    notify.about(conn, "limit", session["ticket_id"], words)


def _save_usage(conn: sqlite3.Connection, turn_id: int, used: Usage) -> None:
    turn = conn.execute(
        "UPDATE turns SET input_tokens = ?, output_tokens = ?, cached_tokens = ?, cache_write_tokens = ?, "
        "cost_usd = ? WHERE id = ? RETURNING model, model_seen, input_tokens, output_tokens, "
        "cached_tokens, cache_write_tokens, cost_usd",
        (used.input_tokens, used.output_tokens, used.cached_tokens, used.cache_write_tokens, used.cost_usd, turn_id),
    ).fetchone()
    if turn:
        conn.execute("UPDATE turns SET estimated_usd = ? WHERE id = ?", (prices.estimate(turn), turn_id))


def _used(store: Store, turn_id: int, used: Usage) -> None:
    """Keep what a turn has used so far, while it runs. A turn cut off by a restart of the Engine keeps
    these, and its end (`_finish`) puts the program's own figures for the whole turn in their place."""
    with store.write() as conn:
        _save_usage(conn, turn_id, used)


def _finish(
    store: Store,
    session_id: int,
    ended: Ended,
    park: bool = False,
    limit_reset: str | None = None,
    turn_id: int | None = None,
) -> None:
    with store.write() as conn:
        if ended.usage is not None and turn_id is not None:  # what the turn used, however it ended
            _save_usage(conn, turn_id, ended.usage)
        session = conn.execute("SELECT * FROM sessions WHERE id = ?", (session_id,)).fetchone()
        if session["state"] != "working":
            return  # the owner closed the ticket while the turn ran
        if ended.reason == "limit":
            _hold(conn, session, limit_reset, ended.error)
            return
        if ended.reason == "signed_out":
            conn.execute(
                "UPDATE accounts SET last_check_ok = 0, last_check_message = ?, last_check_at = ? WHERE id = ?",
                (ended.error or "The sign-in was refused.", now(), session["account_id"]),
            )
        change = conn.execute(
            "SELECT * FROM changes WHERE repo_id = ? AND branch = ?", (session["repo_id"], session["branch"])
        ).fetchone()
        kind = conn.execute("SELECT kind FROM tickets WHERE id = ?", (session["ticket_id"],)).fetchone()["kind"]
        published = conn.execute(
            "SELECT count(*) FROM rounds WHERE session_id = ? AND created_at >= "
            "(SELECT max(started_at) FROM turns WHERE session_id = ?)",
            (session_id, session_id),
        ).fetchone()[0]
        if ended.reason != "completed":
            state, reason = "failed", ended.error or f"The turn ended: {ended.reason}."
        elif session["question"]:
            state, reason = "needs_owner", ""
        elif kind == "idea":  # an exploration never ends in a change: it waits on the owner after each round
            state, reason = ("needs_owner", "") if published else ("failed", NO_ROUND)
        elif kind == "review" and session["reported_done"]:  # a run review opens no change: it is done when it says so
            state, reason = "done", ""
        elif kind == "review":
            _nothing_reported(conn, session, turn_id)
            return
        elif session["reported_done"] and change:
            state, reason = ("parked" if park else "done"), ""
            if park:  # the wait for this change's checks starts now
                conn.execute(
                    "UPDATE changes SET checks_since = ?, checks = '[]' WHERE repo_id = ? AND branch = ?",
                    (now(), session["repo_id"], session["branch"]),
                )
                builds.watching(conn, change)  # a run of the repository's checks, for the list of builds
            else:  # a code host that cannot merge: done is as far as the change goes, so the watch begins here
                after_merge.begin(conn, change["id"], session["repo_id"], change["head_commit"])
        elif session["reported_done"]:  # a follow-up that needed no change (`report`): the ticket is done again
            state, reason = "done", ""
        else:
            _nothing_reported(conn, session, turn_id)
            return
        close(conn, session_id, session["ticket_id"], state, reason)
        feature = modules.CATALOG.get(modules.TICKETS.get(kind))
        if state == "done" and feature and feature.completed:
            feature.completed(conn, session["ticket_id"])


def last_words(conn: sqlite3.Connection, turn_id: int | None) -> str:
    """The last thing the agent said in a turn, as it said it; empty when it said nothing."""
    row = conn.execute(
        "SELECT data FROM session_events WHERE turn_id = ? AND type = 'message' ORDER BY id DESC LIMIT 1", (turn_id,)
    ).fetchone()
    return (json.loads(row["data"]).get("text") or "").strip() if row else ""


def _quote(words: str) -> str:
    if len(words) > LAST_WORDS:
        words = words[:LAST_WORDS].rstrip() + " …"
    return "\n".join(f"> {line}" if line else ">" for line in words.splitlines())


def _quoted(before: str, after: str) -> str:
    """What the agent last said before its reminder, and after it, quoted for the ticket."""
    if before and after and before != after:
        return f"Its last message before the reminder:\n\n{_quote(before)}\n\nAnd after it:\n\n{_quote(after)}"
    if before or after:
        return f"Its last message:\n\n{_quote(after or before)}"
    return "It said nothing in this session."


def _nothing_reported(conn: sqlite3.Connection, session: sqlite3.Row, turn_id: int | None) -> None:
    """A turn ended with neither a report nor a question. The first time in a session, the same session is
    queued again with a reminder. After that the session stops, with its last message on the ticket; and on a
    ticket where a session stopped that way before, it waits on the owner instead, so that no further session
    is started for it. The owner's reply carries it on, as an answer does."""
    session_id, ticket_id = session["id"], session["ticket_id"]
    reminded = conn.execute(
        "SELECT id FROM turns WHERE session_id = ? AND id != ? AND end_reason = ? ORDER BY id DESC LIMIT 1",
        (session_id, turn_id or 0, NOTHING_REPORTED),
    ).fetchone()
    if not reminded:
        conn.execute(
            "UPDATE sessions SET state = 'queued', key_hash = NULL, pending_message = ? WHERE id = ?",
            (REMIND, session_id),
        )
        conn.execute(
            "UPDATE turns SET ended_at = ?, end_reason = ? WHERE session_id = ? AND ended_at IS NULL",
            (now(), NOTHING_REPORTED, session_id),
        )
        return
    said = _quoted(last_words(conn, reminded["id"]), last_words(conn, turn_id))
    before = conn.execute(
        "SELECT 1 FROM sessions WHERE ticket_id = ? AND id != ? AND end_reason = ?",
        (ticket_id, session_id, NOTHING_REPORTED),
    ).fetchone()
    if not before:
        close(conn, session_id, ticket_id, "failed", NOTHING_REPORTED, f"{STOPPED_ONCE} {said}")
        return
    question = (
        f"{STOPPED_AGAIN}\n\n{said}\n\nReply to tell the agent what to do, and this same session carries on "
        "with your words. Or close the ticket."
    )
    conn.execute("UPDATE sessions SET question = ?, question_preview_id = NULL WHERE id = ?", (question, session_id))
    work.comment(conn, ticket_id, "factory", "Factory", question)
    close(conn, session_id, ticket_id, "needs_owner", NOTHING_REPORTED)


# --- what a session may ask of the Engine, through the `factory` command -----------------------


def ticket(store: Store, session: sqlite3.Row) -> dict:
    with store.read() as conn:
        view = work.ticket_view(conn, session["ticket_id"])
        beside = drafts.open_beside(conn, session["ticket_id"])
    keep = ("key", "kind", "project", "repo", "title", "wanted", "done_when", "prototype_first")
    out = {name: view[name] for name in keep}
    out["comments"] = [
        {k: c[k] for k in ("who", "author", "body", "created_at", "preview_id", "preview_rev")}
        | {"pictures": [_picture(p) for p in c["pictures"]]}
        for c in view["comments"]
    ]
    out["pictures"] = [_picture(p) for p in view["pictures"]]
    out["branch"] = session["branch"]
    out["open_tickets"] = beside
    if view["follow_up_context"]:
        out["follow_up_context"] = view["follow_up_context"]
    if view["kind"] == "idea":
        out |= settled(view)
    return out


def _picture(picture: dict) -> dict:
    return {k: picture[k] for k in ("id", "name", "media_type", "size")}


def picture(store: Store, session: sqlite3.Row, picture_id: int) -> dict:
    """One picture the owner pasted on the session's own ticket: its name and its bytes, base64."""
    with store.read() as conn:
        found = owner_pictures.file(conn, picture_id, session["ticket_id"])
    return {"name": found["name"], "data": base64.b64encode(Path(found["path"]).read_bytes()).decode()}


def settled(view: dict) -> dict:
    """What an idea's exploring has settled so far, for whoever takes it up: the newest brief, and every
    decision the owner answered, with the answer. An agent that takes over partway (another program,
    another session) reads it with `factory ticket show`, whatever it was told before. An idea of a
    project also says which project, and which of its repositories it is explored in."""
    decisions = [
        {
            "round": r["n"],
            "question": r["question"],
            "answer": r["answer"]["label"],
            "words": r["answer"]["words"],
            "adjustments": r["answer"].get("adjustments"),
        }
        for r in view.get("rounds", [])
        if r["kind"] == "decision" and r["answer"]
    ]
    out = {"brief": view.get("brief", ""), "decisions": decisions, "rounds": len(view.get("rounds", []))}
    if view.get("in_project"):
        out |= {"project": view["in_project"]["project"], "repo": view["in_project"]["repo"], "explores_project": True}
    return out


def ask(store: Store, session: sqlite3.Row, question: str, preview_id: int | None = None) -> None:
    question = question.strip()
    if not question:
        raise Refused("bad_text", 'A question needs words. For example: factory ask "Which colour?"')
    with store.write() as conn:
        if preview_id is not None:
            modules.require(conn, "ideas")
        elif modules.enabled(conn, "ideas"):
            preview_id = session["pending_preview_id"]
        work.comment(conn, session["ticket_id"], "agent", session["agent"], question, preview_id=preview_id)
        conn.execute(
            "UPDATE sessions SET question = ?, question_preview_id = ?, pending_preview_id = NULL WHERE id = ?",
            (question, preview_id, session["id"]),
        )


async def unopened(engine: Engine, session: sqlite3.Row) -> bool:
    """Whether the session's branch was pushed with work that is not on the main branch."""
    repo, _ = engine.repo_and_host(session["repo_id"])
    return await gate.ahead(gate.path(engine.gate_dir, repo.id), session["branch"], repo.main_branch)


def report(
    store: Store, session: sqlite3.Row, words: str, done: bool, unopened: bool = False, *,
    scope: evidence.Scope | None = None, explanation: str = "",
) -> None:
    """The agent's words, on the ticket. `done` says the work is finished, which takes an open
    change, with one exception: a ticket that was done before and is a follow-up now. What the
    owner said since may ask for nothing in the code (a ticket to file, a question, "that is all"),
    so its session may finish with no change, and the ticket is done again. Not when its branch
    holds pushed work (`unopened`): that would be left behind."""
    words = words.strip()
    if not words:
        raise Refused("bad_text", 'A report needs words. For example: factory report "Tests pass."')
    with store.write() as conn:
        kind = conn.execute("SELECT kind FROM tickets WHERE id = ?", (session["ticket_id"],)).fetchone()["kind"]
        if done and kind == "idea":
            raise Refused(
                "not_for_ideas",
                "An exploration is not reported done: it ends each turn with a round. "
                "Run `factory round publish --file <file>`, then end your turn.",
                409,
            )
        if done and kind == "review":  # a run review opens no change: its findings and drafts are the work
            conn.execute("UPDATE sessions SET reported_done = 1 WHERE id = ?", (session["id"],))
        elif done:
            change = conn.execute(
                "SELECT 1 FROM changes WHERE repo_id = ? AND branch = ?", (session["repo_id"], session["branch"])
            ).fetchone()
            if not change and (unopened or not work.was_done(conn, session["ticket_id"])):
                raise Refused(
                    "no_change",
                    "The work cannot be reported done before its change is open. "
                    "Run `factory change open --title … --body-file …` first.",
                    409,
                )
            conn.execute("UPDATE sessions SET reported_done = 1 WHERE id = ?", (session["id"],))
        comment_id = work.comment(conn, session["ticket_id"], "agent", session["agent"], words)
        if kind == "ship" or scope or explanation:
            evidence.declare(conn, session, comment_id, scope or "unknown", explanation)


def draft_ticket(
    store: Store,
    session: sqlite3.Row,
    title: str,
    wanted: str,
    done_when: str,
    deps: list[str],
    project: str | None = None,
    repo: str | None = None,
    measures: list[drafts.ReviewMeasure] | None = None,
) -> str:
    with store.write() as conn:
        return drafts.draft_ticket(conn, session, title, wanted, done_when, deps, project, repo, measures)


def leave_choice(store: Store, session: sqlite3.Row, question: str, options: list[str]) -> None:
    """Something the agent leaves the owner to decide. It does not block the work."""
    with store.write() as conn:
        work.add_choice(conn, session["ticket_id"], question, options)
        notify.about(conn, "choice", session["ticket_id"], question.strip())


def list_criteria(store: Store, session: sqlite3.Row) -> dict:
    with store.read() as conn:
        conn.execute("BEGIN")  # target, wording and reports as of one revision
        return criteria.listing(conn, session["ticket_id"])


def submit_criterion(store: Store, session: sqlite3.Row, body: criteria.Proposal | criteria.Report) -> dict:
    with store.write() as conn:
        return criteria.submit(conn, session, body)


def list_evidence(store: Store, session: sqlite3.Row, *, review: bool = False) -> dict:
    fields = ("id", "name", "caption", "media_type", "review")
    if review:
        fields += ("freshness", "reuse", "design")
    with store.read() as conn:
        conn.execute("BEGIN")
        if not conn.execute(
            "SELECT 1 FROM sessions s JOIN tickets t ON t.id=s.ticket_id AND s.repo_id=t.repo_id "
            "WHERE s.id=? AND s.key_hash=? AND s.state='working' AND t.id=? AND t.round=?",
            (session["id"], session["key_hash"], session["ticket_id"], session["ticket_round"]),
        ).fetchone():
            raise Refused("bad_work", "This turn no longer belongs to the current work.", 409)
        items = evidence.listing(conn, session["ticket_id"])
        refs = designs.references(conn, session["ticket_id"]) if review else {}
    return {
        **({"references": list(refs.values())} if refs else {}),
        "ticket_round": session["ticket_round"],
        "evidence": [
            {key: item[key] for key in fields if key in item}
            for item in items
        ],
    }


def add_evidence(
    engine: Engine, session: sqlite3.Row, name: str, caption: str, data_b64: str,
    details: evidence.Details | None = None,
) -> int:
    try:
        data = base64.b64decode(data_b64, validate=True)
    except (binascii.Error, ValueError) as problem:
        raise Refused("bad_file", "The file did not arrive whole. Send it again.") from problem
    with engine.store.write() as conn:
        evidence_id = evidence.add(conn, engine.data_dir / "evidence", session, name, caption, data, details)
        change = conn.execute(
            "SELECT c.id FROM evidence_details d JOIN evidence_work w USING (ticket_id, ticket_round) "
            "JOIN changes c ON c.id = w.change_id WHERE d.evidence_id = ? AND c.merged_at IS NULL",
            (evidence_id,),
        ).fetchone()
        if change:  # the change is open already: its text is sent again, with this in its list of evidence
            write = {"change_id": change["id"]}
            outbox.enqueue(conn, "change_text", write, f"change_text:{change['id']}:e{evidence_id}")
    engine.poke()
    return evidence_id


async def open_change(engine: Engine, session: sqlite3.Row, title: str, body: str) -> dict:
    """Open the change for the session's branch, or update it if it is already open."""
    title, body = title.strip(), body.strip()
    with engine.store.read() as conn:
        kind = conn.execute("SELECT kind FROM tickets WHERE id = ?", (session["ticket_id"],)).fetchone()["kind"]
    if kind == "idea":
        raise Refused("not_for_ideas", "An exploration builds nothing and opens no change. Publish a round.", 409)
    if kind == "review":
        message = "A run review changes no code and opens no change. Report your findings and file drafts."
        raise Refused("not_for_reviews", message, 409)
    if not title or len(title) > 200 or not body:
        raise Refused("bad_text", "A change needs a title of 1 to 200 characters and a body that is not empty.")
    store = engine.store
    repo, host = engine.repo_and_host(session["repo_id"])
    gate_path = gate.path(engine.gate_dir, repo.id)
    branch = session["branch"]
    commit = await gate.head(gate_path, branch)
    if not commit:
        raise Refused(
            "not_pushed",
            "Your branch has not been pushed. Commit your work, run `git push origin HEAD`, then try again.",
            409,
        )
    if commit == await gate.head(gate_path, repo.main_branch):
        raise Refused(
            "no_commits",
            f"Your branch has no commit beyond {repo.main_branch}. Commit your work, push it, then try again.",
            409,
        )
    if await engine.forward(repo.id, branch, retry=True) != "sent":
        with store.read() as conn:
            row = conn.execute(
                "SELECT last_error FROM outbox WHERE idem_key = ?", (f"forward:{repo.id}:{branch}:{commit}",)
            ).fetchone()
        if row and host.push_permission and row["last_error"] == host.push_permission.message:
            raise Refused(host.push_permission.code, host.push_permission.message, 403)
        raise Refused(
            "host_unreachable",
            "Foreman has your commit but could not publish the branch. Retry `factory change open` in a minute.",
            503,
        )

    def opened(conn: sqlite3.Connection) -> sqlite3.Row | None:
        return conn.execute("SELECT * FROM changes WHERE repo_id = ? AND branch = ?", (repo.id, branch)).fetchone()

    with store.write() as conn:
        if opened(conn):
            conn.execute(
                "UPDATE changes SET title = ?, body = ?, head_commit = ? WHERE repo_id = ? AND branch = ?",
                (title, body, commit, repo.id, branch),
            )
            # The code host is given the new words, with the ticket's evidence listed in them.
            again = f"change_text:{opened(conn)['id']}:{secrets.token_hex(4)}"
            write_id = outbox.enqueue(conn, "change_text", {"change_id": opened(conn)["id"]}, again)
        else:
            write = {
                "ticket_id": session["ticket_id"],
                "ticket_round": conn.execute(
                    "SELECT round FROM tickets WHERE id = ?", (session["ticket_id"],)
                ).fetchone()[0],
                "repo_id": repo.id,
                "branch": branch,
                "title": title,
                "body": body,
                "commit": commit,
            }
            write_id = outbox.enqueue(conn, "open_change", write, f"open_change:{repo.id}:{branch}")
            outbox.retry_failed(conn, write_id, write)
    if write_id is not None:
        await outbox.send(store, engine.handlers, write_id)
    with store.read() as conn:
        change = opened(conn)
    if change is None:
        raise Refused(
            "host_unreachable",
            "The branch arrived but the code host has not confirmed the pull request. Retry `factory change open`.",
            503,
        )
    return {"branch": branch, "number": change["host_number"], "url": change["url"]}
