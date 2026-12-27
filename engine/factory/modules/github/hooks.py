"""Read and configure GitHub App webhooks and interpret their delivery history."""

from __future__ import annotations

from typing import TYPE_CHECKING

from . import api as github
from . import connection

if TYPE_CHECKING:
    from factory.engine import Engine

verified = github.Notifications.verified
heard = github.Notifications.heard
label = "GitHub"
target = "the GitHub App"
nothing_to_redeliver = (
    "GitHub has no delivery to send again yet. The first real event will show here: comment on an "
    "issue, or push a commit."
)


def _line(ok: bool | None, message: str, at: str | None) -> dict:
    return {"ok": ok, "message": message, "at": at}


def delivery(found: dict, since: str) -> dict:
    """One delivery from GitHub's record, with what GitHub got back in words."""
    code = found.get("status_code") or 0
    if 200 <= code < 400:
        outcome, words = "delivered", f"Delivered: this factory answered {code}."
    elif code >= 400:
        outcome, words = "refused", f"Refused: GitHub got {code} back."
    else:
        outcome, words = "no_answer", f"No answer: {found.get('status') or 'GitHub could not connect'}."
    at = found.get("delivered_at") or ""
    return {
        "id": found.get("id"),
        "at": at,
        "event": found.get("event") or "",
        "action": found.get("action"),
        "status_code": code or None,
        "outcome": outcome,  # delivered, refused or no_answer
        "message": words,
        "redelivery": bool(found.get("redelivery")),
        "since_set": bool(since) and at[:19] >= since[:19],  # sent after the address was set on the App
    }


def _tick(missing: list[str]) -> str:
    names = [github.EVENT_NAMES.get(event, event) for event in missing]
    listed = names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}"
    return (
        "On the App's settings page, under General, tick Active under Webhook and save. Then under "
        f"Permissions & events, in Subscribe to events, tick {listed}, and save."
    )


def judge(host: dict, want: str) -> dict:
    """Check b's line, from what GitHub said of the App and of its newest deliveries."""
    at = host.get("read_at")
    if host.get("problem"):
        return _line(False, host["problem"], at)
    if host.get("url") != want or host.get("on_app") != want:
        return _line(None, "The address has not been set on the GitHub App yet. Set it up to have GitHub notify.", at)
    missing = [event for event in github.EVENTS if event not in (host.get("events") or [])]
    if missing:
        words = f"GitHub has the address, but the App is not subscribed to every event. {_tick(missing)}"
        return _line(False, words, at)
    sent = [d for d in host.get("deliveries") or [] if d["since_set"]]
    if not sent:
        older = " Or have GitHub send its newest delivery again." if host.get("deliveries") else ""
        return _line(
            None,
            "GitHub has sent nothing since the address was set. It has no test delivery for an App, so the first "
            f"real event will show here: comment on an issue, or push a commit.{older} If nothing shows after "
            "that, tick Active under Webhook on the App's settings page.",
            at,
        )
    newest = sent[0]
    what = f"{newest['event']} at {newest['at']}"
    if newest["outcome"] == "delivered":
        return _line(True, f"GitHub's newest delivery got through ({what}).", at)
    how = f"GitHub got {newest['status_code']} back" if newest["outcome"] == "refused" else newest["message"][:-1]
    return _line(
        False,
        f"GitHub's newest delivery did not get through ({what}): {how}. Something in front of the address may let "
        "this server in and keep GitHub out, such as a login wall.",
        at,
    )


async def read(engine: Engine, connection_id: int, recent: int) -> dict:
    found = {}
    github_app, _ = connection.github_app(engine, connection_id)
    try:
        found["on_app"] = (await github_app.hook()).get("url")
    except github.GitHubError as none:
        if none.status != 404:  # an App with no notification settings at all has none to show
            raise
        found["on_app"] = None
    about = await github_app.about()
    found["events"] = list(about.get("events") or [])
    found["slug"] = about.get("slug") or ""
    owner = about.get("owner") or {}
    found["owner"] = {"login": owner.get("login"), "type": owner.get("type")}
    found["raw"] = (await github_app.deliveries(recent))[:recent]
    return found


async def set_hook(engine: Engine, connection_id: int, url: str, secret: str) -> None:
    app, _ = connection.github_app(engine, connection_id)
    await app.set_hook(url, secret)


async def redeliver(engine: Engine, connection_id: int, delivery_id: int) -> None:
    app, _ = connection.github_app(engine, connection_id)
    await app.redeliver(delivery_id)


def details(host: dict, settings: dict) -> dict:
    slug = host.get("slug") or settings.get("slug", "")
    page = github.settings_page(slug, host.get("owner")) if slug else ""
    subscribed = list(host.get("events") or [])
    asked = "events" in host
    return {
        "settings_url": page,  # the App's settings page: General, where Active is ticked
        "events_url": f"{page}/permissions" if page else "",  # ...and Permissions & events, for the events
        "events": {
            "wanted": list(github.EVENTS),
            "subscribed": subscribed,
            # What is still to be ticked on the App's settings page. Empty until GitHub was asked.
            "missing": [event for event in github.EVENTS if event not in subscribed] if asked else [],
            "names": github.EVENT_NAMES,  # as that page names them
            "read": asked,
        },
    }
