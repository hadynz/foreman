"""GitHub Issues through the selected GitHub App installation."""

from __future__ import annotations

import re
from urllib.parse import quote

from factory.auth import Refused
from factory.connectors.base import Actor, Issue, IssueComment, IssueError, IssueGone
from factory.modules.github.api import GitHubApp, GitHubError

PAGE = 100
LOGIN = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})")  # a GitHub user name
MOST_OWNERS = 50


def owner_names(owners: list[str]) -> list[str]:
    """Validate logins and deduplicate them using GitHub’s case-insensitive comparison."""
    names: dict[str, str] = {}
    for owner in owners:
        name = str(owner).strip().removeprefix("@")
        if not LOGIN.fullmatch(name):
            message = f"Each owner is a GitHub user name: letters, digits and dashes, at most 39. Got {owner!r}."
            raise Refused("bad_owner", message)
        names.setdefault(name.lower(), name)
    if len(names) > MOST_OWNERS:
        raise Refused("bad_owner", f"A connection lists at most {MOST_OWNERS} owners. Got {len(names)}.")
    return list(names.values())


def owners(settings: dict) -> list[str]:
    personal = settings.get("account_type") != "Organization"
    return settings.get("owners") or ([settings["account"]] if personal and settings.get("account") else [])


def worker(settings: dict) -> str:
    """An installation acts as a bot. Only an unambiguous human login can own its work."""
    names = owners(settings)
    if len(names) == 1:
        return names[0]
    return next((n for n in names if n.casefold() == (settings.get("worker") or "").casefold()), "")


class GitHubIssues:
    kind = "github"
    label = "GitHub"
    label_limit = 50

    def __init__(self, app: GitHubApp, ref: str, settings: dict):
        self._app = app
        self._installation = settings["installation_id"]
        self._root = f"/repos/{ref}"
        self._bot = f"{settings['slug']}[bot]"
        self.worker = worker(settings)
        self._owners = {login.lower() for login in owners(settings)}
        self.has_owners = bool(self._owners)

    def _actor(self, user: dict | None) -> Actor:
        user = user or {}
        name = user.get("login") or ""
        factory = name.lower() == self._bot.lower()
        owner = not factory and user.get("type") != "Bot" and name.lower() in self._owners
        return Actor(name, owner, factory)

    def _issue(self, item: dict) -> Issue:
        number = item["number"]
        labels = [
            label.get("name", "") if isinstance(label, dict) else str(label) for label in item.get("labels") or []
        ]
        return Issue(
            number,
            f"#{number}",
            item.get("html_url") or "",
            item.get("title") or "",
            item.get("body") or "",
            item.get("state") == "open",
            item["updated_at"],
            self._actor(item.get("user")),
            labels,
            bool(item.get("comments", 1)),
            tuple(user["login"] for user in item.get("assignees") or []),
            (item.get("closed_by") or {}).get("login") or "",  # a list of issues leaves it out: one issue says
            (item.get("state_reason") or "") if item.get("state") == "closed" else "",
        )

    async def _call(self, method: str, path: str, body: dict | None = None, *, ignore: int | None = None):
        try:
            return await self._app.installed(self._installation, method, self._root + path, body)
        except GitHubError as problem:
            if problem.status == ignore:
                return None
            if problem.status in (404, 410):
                raise IssueGone(str(problem)) from problem
            if problem.status == 422:
                raise IssueError(str(problem)) from problem
            raise

    async def _all(self, path: str) -> list[dict]:
        items = []
        page = 1
        joiner = "&" if "?" in path else "?"
        while True:
            got = (await self._call("GET", f"{path}{joiner}per_page={PAGE}&page={page}")).json()
            items.extend(got)
            if len(got) < PAGE:
                return items
            page += 1

    async def changes(self, since: str | None) -> tuple[list[Issue], str | None]:
        asked = f"state=all&since={since}" if since else "state=open"
        items = await self._all(f"/issues?{asked}&sort=updated&direction=asc")
        newest = max((item["updated_at"] for item in items), default=None)
        return [self._issue(item) for item in items if "pull_request" not in item], newest

    async def issue(self, number: int) -> Issue:
        item = (await self._call("GET", f"/issues/{number}")).json()
        if "pull_request" in item or item["number"] != number:
            raise IssueGone("Choose an issue in this repository.")
        return self._issue(item)

    async def assign(self, number: int) -> Issue:
        if not self.worker:
            raise IssueError("Choose your GitHub login under Settings → Modules → GitHub.")
        # Add, never replace. A concurrent assignment must be visible in the result.
        response = await self._call("POST", f"/issues/{number}/assignees", {"assignees": [self.worker]})
        return self._issue(response.json())

    async def comments(self, number: int) -> list[IssueComment]:
        return [
            IssueComment(c["id"], self._actor(c.get("user")), c.get("body") or "", c["created_at"])
            for c in await self._all(f"/issues/{number}/comments")
        ]

    async def reopened_since(self, number: int, since: str) -> str | None:
        events = await self._all(f"/issues/{number}/events")
        return max(
            (e["created_at"] for e in events if e.get("event") == "reopened" and e.get("created_at", "") >= since),
            default=None,
        )

    async def label_actor(self, number: int, label: str, *, removed: bool = False) -> Actor:
        events = await self._all(f"/issues/{number}/events")
        action = "unlabeled" if removed else "labeled"
        # Several changes can share a second. Prefer the last event in the feed on ties.
        # A stale add before a removal cannot establish who applied the current label.
        matching = (
            e
            for e in reversed(events)
            if e.get("event") in ("labeled", "unlabeled")
            and ((e.get("label") or {}).get("name") or "").lower() == label
        )
        latest = max(matching, key=lambda e: e.get("created_at", ""), default={})
        return self._actor(latest.get("actor")) if latest.get("event") == action else Actor()

    async def post_comment(self, number: int, text: str) -> str:
        made = await self._call("POST", f"/issues/{number}/comments", {"body": text})
        return str(made.json()["id"])

    async def repository_labels(self) -> list[str]:
        return [label["name"] for label in await self._all("/labels")]

    async def create_label(self, name: str, colour: str, description: str) -> None:
        # Another request may already have created this label.
        await self._call("POST", "/labels", {"name": name, "color": colour, "description": description}, ignore=422)

    async def labels(self, number: int) -> list[str]:
        return [label["name"] for label in await self._all(f"/issues/{number}/labels")]

    async def remove_label(self, number: int, name: str) -> None:
        await self._call("DELETE", f"/issues/{number}/labels/{quote(name, safe='')}", ignore=404)

    async def add_labels(self, number: int, names: list[str]) -> None:
        await self._call("POST", f"/issues/{number}/labels", {"labels": names})

    async def recent_creations(self) -> list[Issue]:
        """Candidates for recovering a POST whose response was lost."""
        creator = quote(self._bot, safe="")
        path = f"/issues?state=all&creator={creator}&sort=created&direction=desc&per_page={PAGE}"
        response = await self._call("GET", path, ignore=422)
        if response is None:
            return []
        return [
            self._issue(i) for i in response.json() if "pull_request" not in i and self._actor(i.get("user")).factory
        ]

    async def create(self, title: str, body: str, labels: list[str]) -> Issue:
        fields = {"title": title, "body": body, "labels": labels}
        if "ready" in labels and self.worker:
            fields["assignees"] = [self.worker]
        made = (await self._call("POST", "/issues", fields)).json()
        return self._issue(made)

    async def edit(self, number: int, title: str, body: str) -> None:
        await self._call("PATCH", f"/issues/{number}", {"title": title, "body": body})

    async def is_open(self, number: int) -> bool:
        return (await self._call("GET", f"/issues/{number}")).json().get("state") == "open"

    async def close(self, number: int, *, completed: bool) -> None:
        reason = "completed" if completed else "not_planned"
        await self._call("PATCH", f"/issues/{number}", {"state": "closed", "state_reason": reason})

    async def reopen(self, number: int) -> None:
        await self._call("PATCH", f"/issues/{number}", {"state": "open"})
