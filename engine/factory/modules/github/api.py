"""GitHub as a code host, through a GitHub App the factory owns.

The App is the factory's identity on GitHub: its pull requests and comments are the App's, never
the owner's. The Engine signs requests as the App, and gets short-lived tokens for the place the
App is installed. A token is used for one request or one git command and is never written down.

Not yet run against GitHub: this was written from GitHub's documentation and the plan's checks.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import re
import time
from collections.abc import Mapping
from typing import TYPE_CHECKING
from urllib.parse import parse_qs, quote

import httpx
import jwt

from factory import check_failures
from factory.auth import Refused
from factory.connectors.base import (
    Change,
    ChangeStatus,
    CodeHostError,
    Doc,
    GitAccess,
    Heard,
    PushPermission,
    Repo,
    Repository,
)

if TYPE_CHECKING:
    from factory.engine import Engine

    from .uploads import Uploads

API = "https://api.github.com"
UPLOADS = "https://uploads.github.com"  # where a file is sent to be shown in an issue or a pull request
# How every request here leaves: None is the network. The tests put a stand-in here, so that
# nothing they do ever reaches GitHub.
TRANSPORT: httpx.AsyncBaseTransport | None = None
PERMISSIONS = {
    "contents": "write",
    "pull_requests": "write",
    "issues": "write",
    "checks": "read",
    "actions": "read",
    "metadata": "read",
}


# How a check run ended when it failed, as GitHub words it (`factory.delivery.FAILED`).
FAILING = {"failure", "timed_out", "cancelled", "action_required", "startup_failure"}
LOG_KEPT = 1_000_000  # bytes kept from the end of a job's log


class GitHubError(CodeHostError):
    def __init__(self, status: int, message: str) -> None:
        self.status = status
        super().__init__(f"GitHub answered {status}: {message}")


# The events the factory asks GitHub to notify it of, each with the looks it makes due. They are what
# the timers read: issues and their comments (the intake look), changes and their checks (the
# delivery look), and what runs on the main branch after a merge (the after-merge look), which a
# push and every kind of run can change. Every one needs a permission the App already asks for
# above: Issues, Pull requests, Checks, Actions and Contents.
EVENTS = {
    "issues": ("tickets",),
    "issue_comment": ("tickets",),
    "pull_request": ("changes",),
    "check_run": ("changes", "after_merge"),
    "check_suite": ("changes", "after_merge"),
    "workflow_run": ("changes", "after_merge"),
    "push": ("after_merge",),
}
# As GitHub's settings page names them, under "Subscribe to events".
EVENT_NAMES = {
    "issues": "Issues",
    "issue_comment": "Issue comment",
    "pull_request": "Pull request",
    "check_run": "Check run",
    "check_suite": "Check suite",
    "workflow_run": "Workflow run",
    "push": "Push",
}


def manifest(origin: str, name: str, hook_url: str | None = None, events: bool = True) -> dict:
    """The description of the App the factory asks GitHub to create.

    With no public address (`hook_url`) the App is described with no events and no notification
    settings: the description that has been run against GitHub and works from a private address.
    An owner who brings an address later ticks Active and chooses the events on the App's settings
    page, since GitHub's API offers neither.

    With a public address the App is created subscribed to the events the factory uses and with
    its notifications switched on and sent there. `events=False` leaves them out even then. The
    description with events has not been run against GitHub."""
    described = {
        "name": name,
        "url": origin,
        "redirect_url": f"{origin}/api/connections/github/callback",
        "public": False,
        "default_permissions": PERMISSIONS,
        "default_events": [],
    }
    if events and hook_url:
        described["default_events"] = list(EVENTS)
        described["hook_attributes"] = {"url": hook_url, "active": True}
    return described


def settings_page(slug: str, owner: dict | None) -> str:
    """Where the App's owner changes it on GitHub. An organisation's App lives under the organisation."""
    owner = owner or {}
    if owner.get("type") == "Organization" and owner.get("login"):
        return f"https://github.com/organizations/{owner['login']}/settings/apps/{slug}"
    return f"https://github.com/settings/apps/{slug}"


class Notifications:
    """How GitHub notifies the factory (`connectors.base.Notifier`)."""

    @staticmethod
    def verified(headers: Mapping[str, str], body: bytes, secret: str) -> bool:
        """GitHub signs each delivery: `X-Hub-Signature-256` is `sha256=` and the HMAC of the body
        with the secret, in hex. Compared in constant time."""
        expected = "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
        return hmac.compare_digest(headers.get("x-hub-signature-256", "").encode(), expected.encode())

    @staticmethod
    def heard(headers: Mapping[str, str], body: bytes) -> Heard:
        """Which repository to look at, and which looks. Nothing else in the payload is read."""
        event = headers.get("x-github-event", "")[:60]
        try:
            if headers.get("content-type", "").startswith("application/x-www-form-urlencoded"):
                body = parse_qs(body.decode())["payload"][0].encode()  # GitHub's other way of sending
            payload = json.loads(body)
            repo = payload["repository"]["full_name"]
        except (ValueError, KeyError, IndexError, TypeError):
            repo = None
        return Heard(event, repo if isinstance(repo, str) else None, EVENTS.get(event, ()))


async def _send(method: str, url: str, token: str | None, body: dict | None = None) -> httpx.Response:
    headers = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    async with httpx.AsyncClient(timeout=30, transport=TRANSPORT) as client:
        response = await client.request(method, url, headers=headers, json=body)
    if response.status_code >= 400:
        try:
            message = response.json().get("message", response.text)
        except ValueError:
            message = response.text
        raise GitHubError(response.status_code, str(message)[:300])
    return response


async def _log(url: str) -> str:
    """A job's log, from the short-lived address GitHub gave for it. The address carries its own
    signature, so no token is sent there. Keep the first error even if it precedes the rolling tail."""
    kept = b""
    first = pending = b""
    async with httpx.AsyncClient(timeout=60, transport=TRANSPORT) as client:
        async with client.stream("GET", url) as response:
            if response.status_code >= 400:
                raise GitHubError(response.status_code, "the job's log could not be fetched")
            async for chunk in response.aiter_bytes():
                kept = (kept + chunk)[-LOG_KEPT:]
                if not first:
                    *lines, pending = (pending + chunk).split(b"\n")
                    pending = pending[:check_failures.MOST_OUTPUT]
                    for line in lines:
                        if check_failures.is_error(line.decode("utf-8", "replace")):
                            first = line[:check_failures.MOST_OUTPUT]
                            break
    if first and first not in kept:
        kept = first + b"\n" + kept.partition(b"\n")[2]
    return kept.decode("utf-8", "replace")


def _bounded_log(text: str) -> str:
    if len(text) <= LOG_KEPT:
        return text
    first = next((line for line in text.splitlines() if check_failures.is_error(line)), "")
    tail = text[-LOG_KEPT:].partition("\n")[2]
    return first[:check_failures.MOST_OUTPUT] + "\n" + tail if first and first not in tail else tail


async def whose(token: str, api: str = API) -> str:
    """The user name of the account a token is for. This is all that is asked of GitHub when an
    upload token is set: it shows that GitHub accepts the token, and nothing about what it may do."""
    return str((await _send("GET", f"{api}/user", token)).json().get("login") or "")


class UploadRefused(RuntimeError):
    """No sign-in that was tried got a file uploaded. `said` holds what each was answered:
    `app` for the App's own, `token` for the upload token. Empty: there was none left to try."""

    def __init__(self, said: dict[str, str]) -> None:
        self.said = said
        super().__init__("; ".join(f"{how}: {why}" for how, why in said.items()) or "no sign-in to upload with")


async def upload(
    token: str, repository_id: int, name: str, media_type: str, data: bytes, uploads: str = UPLOADS
) -> str:
    """Send one file to GitHub to be shown in an issue or a pull request, and give the address to
    put in the text. An upload cannot be undone.

    This is not in GitHub's API documentation. It is the request GitHub's own command-line client
    makes for `--attach` (`internal/attachments/client.go` in `cli/cli`, read 2026-12-21): one
    `POST` with the file's name, its type and the repository's numeric id in the query, the token
    as `Authorization: token …`, and the file's bytes as the body; the answer is JSON whose `url`
    is the address. As that source and its issue 14309 say: the token's account needs push access
    to the repository, and the endpoint answers 404, not 403, to one that lacks it and to a GitHub
    App's installation token. Never run from here against GitHub."""
    asked = {"name": name, "content_type": media_type, "repository_id": str(repository_id)}
    headers = {
        "Authorization": f"token {token}",
        "Content-Type": "application/octet-stream",
        "Accept": "application/vnd.github+json",
    }
    async with httpx.AsyncClient(timeout=120, transport=TRANSPORT) as client:
        response = await client.post(f"{uploads}/user-attachments/assets", params=asked, headers=headers, content=data)
    try:
        answer = response.json()
    except ValueError:
        answer = {}
    answer = answer if isinstance(answer, dict) else {}
    if response.status_code >= 400:
        raise GitHubError(response.status_code, str(answer.get("message") or response.text)[:300])
    if not answer.get("url"):
        raise GitHubError(response.status_code, "the answer held no address for the file")
    return str(answer["url"])


async def exchange(code: str, api: str = API) -> dict:
    """Swap the code GitHub sent back for the App it created: its id, name, key and secrets."""
    return (await _send("POST", f"{api}/app-manifests/{quote(code)}/conversions", None)).json()


class GitHubApp:
    def __init__(self, app_id: int | str, private_key: str, api: str = API) -> None:
        self.app_id, self.private_key, self.api = str(app_id), private_key, api
        self._tokens: dict[int, tuple[str, float]] = {}

    def _jwt(self) -> str:
        at = int(time.time())
        return jwt.encode({"iat": at - 60, "exp": at + 540, "iss": self.app_id}, self.private_key, algorithm="RS256")

    async def as_app(self, method: str, path: str, body: dict | None = None) -> dict | list:
        return (await _send(method, self.api + path, self._jwt(), body)).json()

    async def token(self, installation_id: int) -> str:
        """A token for where the App is installed. GitHub's last an hour; this asks again before then."""
        cached = self._tokens.get(installation_id)
        if cached and cached[1] > time.time() + 300:
            return cached[0]
        made = await self.as_app("POST", f"/app/installations/{installation_id}/access_tokens")
        self._tokens[installation_id] = (made["token"], time.time() + 3300)
        return made["token"]

    async def installed(self, installation_id: int, method: str, path: str, body: dict | None = None) -> httpx.Response:
        return await _send(method, self.api + path, await self.token(installation_id), body)

    # --- notifications: all of these are asked as the App itself, never as an installation ---------

    async def about(self) -> dict:
        """The App as GitHub has it: among other things the events it is subscribed to, and its owner."""
        return await self.as_app("GET", "/app")

    async def hook(self) -> dict:
        """Where GitHub sends this App's notifications. GitHub does not say whether they are switched on."""
        return await self.as_app("GET", "/app/hook/config")

    async def set_hook(self, url: str, secret: str) -> dict:
        """Set the address and the secret. These four are all GitHub's API takes: switching
        notifications on, and choosing the events, is done only on the App's settings page."""
        asked = {"url": url, "content_type": "json", "secret": secret, "insecure_ssl": "0"}
        return await self.as_app("PATCH", "/app/hook/config", asked)

    async def deliveries(self, most: int = 30) -> list[dict]:
        """GitHub's own record of the newest notifications it sent, and what it got back for each."""
        return await self.as_app("GET", f"/app/hook/deliveries?per_page={most}")

    async def redeliver(self, delivery_id: int) -> None:
        """Have GitHub send one delivery again. It has no test delivery for an App; this is the nearest."""
        await _send("POST", f"{self.api}/app/hook/deliveries/{int(delivery_id)}/attempts", self._jwt())

    async def repos(self, installation_id: int) -> list[dict]:
        """Every repository the App was given, a hundred at a time."""
        found, page = [], 1
        while True:
            answer = (
                await self.installed(installation_id, "GET", f"/installation/repositories?per_page=100&page={page}")
            ).json()
            found += answer.get("repositories", [])
            if len(found) >= answer.get("total_count", 0) or not answer.get("repositories"):
                return found
            page += 1


def _description(repo: Repo, body: Doc) -> str:
    """Use the issue's repository even when the change lives in a different one."""
    if not body.closes:
        return body.text
    source, number = body.closes
    if not re.fullmatch(r"[\w.-]+/[\w.-]+", source):
        return body.text
    prefix = "" if source.lower() == repo.host_ref.lower() else source
    line = f"Closes {prefix}#{number}"
    if any(word.strip().lower() == line.lower() for word in body.text.splitlines()):
        return body.text
    return f"{line}\n\n{body.text}"


WORKFLOW_PERMISSION = (
    "GitHub refused the push because it changes a workflow. The owner must give the GitHub App "
    "Workflows read and write access and approve it on the installation. Then retry `factory change open` "
    "with the existing commit."
)


def _workflow_refused(stderr: str) -> bool:
    error = stderr.lower()
    return "refusing to allow a github app to create or update workflow" in error or (
        "workflow" in error and "without `workflows` permission" in error
    )


class GitHubCodeHost:
    push_permission = PushPermission("workflow_permission", WORKFLOW_PERMISSION, _workflow_refused)
    kind = "github"
    description_limit = 65_000  # leave room for the issue link
    merges = True  # changes here have checks to wait for, and can be merged by the factory

    def __init__(self, app: GitHubApp, installation_id: int, bot_name: str, bot_email: str) -> None:
        self.app, self.installation_id = app, installation_id
        self.bot_name, self.bot_email = bot_name, bot_email
        self._repository_ids: dict[str, int] = {}  # each repository's numeric id, asked for once

    async def _call(self, method: str, path: str, body: dict | None = None) -> httpx.Response:
        return await self.app.installed(self.installation_id, method, path, body)

    async def repositories(self) -> list[Repository]:
        try:
            entries = await self.app.repos(self.installation_id)
        except GitHubError as problem:
            raise Refused("github_error", str(problem), 502) from problem
        return [
            Repository(r["full_name"], r.get("default_branch", "main"), bool(r.get("private")),
                       str(r["id"]) if r.get("id") else None)
            for r in entries
        ]

    async def git_access(self, repo: Repo) -> GitAccess:
        token = await self.app.token(self.installation_id)
        basic = base64.b64encode(f"x-access-token:{token}".encode()).decode()
        return GitAccess(
            url=f"https://github.com/{repo.host_ref}.git",
            config=[f"http.extraHeader=Authorization: Basic {basic}"],
            author_name=self.bot_name,
            author_email=self.bot_email,
        )

    async def open_change(self, repo: Repo, branch: str, base: str, title: str, body: Doc) -> Change:
        ask = {"title": title, "head": branch, "base": base, "body": _description(repo, body)}
        try:
            made = (await self._call("POST", f"/repos/{repo.host_ref}/pulls", ask)).json()
        except GitHubError as refused:
            if refused.status != 422:
                raise
            # GitHub refuses a second pull request for the same branch: use the one that is open.
            owner = repo.host_ref.split("/")[0]
            open_ones = (
                await self._call("GET", f"/repos/{repo.host_ref}/pulls?state=open&head={owner}:{quote(branch)}")
            ).json()
            if not open_ones:
                raise
            made = open_ones[0]
            # A retry can learn the issue number after the original POST succeeded.
            # Preserve edits to the existing description and only repair the missing link.
            if body.closes and "body" in made:
                current = made["body"] or ""
                linked = _description(repo, Doc(current, closes=body.closes))
                if linked != current:
                    await self._call("PATCH", f"/repos/{repo.host_ref}/pulls/{made['number']}", {"body": linked})
        return Change(str(made["number"]), made["html_url"])

    async def update_change(self, repo: Repo, change: Change, title: str, body: Doc) -> None:
        asked = {"title": title, "body": _description(repo, body)}
        await self._call("PATCH", f"/repos/{repo.host_ref}/pulls/{change.number}", asked)

    def uploads(self, engine: Engine, connection_id: int, repo: Repo) -> Uploads:
        from .uploads import Uploads

        return Uploads(engine, connection_id, repo, self)

    async def attach(
        self, repo: Repo, name: str, media_type: str, data: bytes, upload_token: str | None, app_first: bool = True
    ) -> tuple[str, str]:
        """Upload one picture or recording to be shown in a change's text. Returns its address,
        and which sign-in got it there: `app` or `token`.

        The App's own sign-in is tried first, then the connection's upload token where the owner
        gave one. Today GitHub refuses an App (`upload`), so it is the token that works; trying
        the App first means uploads carry on by themselves on the day GitHub takes Apps.
        `app_first=False` leaves the App out, for the rest of a pass in which it was just refused."""
        if repo.host_ref not in self._repository_ids:
            found = (await self._call("GET", f"/repos/{repo.host_ref}")).json()
            self._repository_ids[repo.host_ref] = int(found["id"])
        said: dict[str, str] = {}
        for how in ("app", "token"):
            if (how == "app" and not app_first) or (how == "token" and not upload_token):
                continue
            try:
                token = upload_token if how == "token" else await self.app.token(self.installation_id)
                return await upload(token, self._repository_ids[repo.host_ref], name, media_type, data), how
            except (GitHubError, httpx.HTTPError) as problem:
                said[how] = str(problem) or type(problem).__name__
        raise UploadRefused(said)

    async def comment(self, repo: Repo, change: Change, body: Doc) -> str:
        made = await self._call("POST", f"/repos/{repo.host_ref}/issues/{change.number}/comments", {"body": body.text})
        return str(made.json()["id"])

    async def checks(self, repo: Repo, commit: str) -> list[dict]:
        runs = (await self._call("GET", f"/repos/{repo.host_ref}/commits/{commit}/check-runs?per_page=100")).json()
        return self._outcomes(runs["check_runs"])

    @staticmethod
    def _outcomes(runs: list[dict]) -> list[dict]:
        return [
            {"name": r["name"], "status": r["status"], "conclusion": r.get("conclusion"), "url": r.get("html_url")}
            for r in runs
        ]

    async def _requirements(self, repo: Repo, main: str) -> tuple[bool, set[str]]:
        """Use the branch read available to the App without asking for administration access."""
        root = f"/repos/{repo.host_ref}"
        branch = (await self._call("GET", f"{root}/branches/{quote(repo.main_branch, safe='')}")).json()
        if branch["commit"]["sha"] != main or not isinstance(branch["protected"], bool):
            raise ValueError("The main revision could not be confirmed.")
        rules = (branch.get("protection") or {}).get("required_status_checks") or {}
        contexts = rules.get("contexts", [])
        if not isinstance(contexts, list):
            raise ValueError("Unreadable required checks.")
        return branch["protected"], set(contexts) | {check["context"] for check in rules.get("checks", [])}

    async def missing_checks(self, repo: Repo, main: str, names: set[str]) -> bool:
        _, required = await self._requirements(repo, main)
        return bool(required - names)

    async def checks_expected(self, repo: Repo, commit: str, main: str) -> bool:
        """Only a known unprotected branch with no check suites on either revision can be check-free."""
        protected, required = await self._requirements(repo, main)
        if protected or required:
            return True
        root = f"/repos/{repo.host_ref}"
        for sha in (commit, main):
            suites = (await self._call("GET", f"{root}/commits/{sha}/check-suites?per_page=1")).json()
            if suites["total_count"] != 0 or suites["check_suites"] != []:
                return True
        return False

    async def check_snapshot(
        self, repo: Repo, commit: str, previous: list[dict] | None = None
    ) -> tuple[list[dict], list[dict]]:
        """Use the very same check runs for the decision and the record, even during a rerun."""
        runs = (await self._call("GET", f"/repos/{repo.host_ref}/commits/{commit}/check-runs?per_page=100")).json()
        checks = runs["check_runs"]
        total = runs.get("total_count", len(checks))
        if not isinstance(checks, list) or not isinstance(total, int):
            raise ValueError("Unreadable check list.")
        while len(checks) < total:
            if not checks or len(checks) % 100 or len(checks) >= 1000:
                raise ValueError("The check list is incomplete.")
            path = f"/repos/{repo.host_ref}/commits/{commit}/check-runs?per_page=100&page={len(checks) // 100 + 1}"
            page = (await self._call("GET", path)).json()
            if page["total_count"] != total or not page["check_runs"]:
                raise ValueError("The check list changed while reading it.")
            checks.extend(page["check_runs"])
        if len(checks) != total or (total > 100 and len({r["id"] for r in checks}) != total):
            raise ValueError("Inconsistent check list.")
        outcomes = self._outcomes(checks)
        # Capture the runner and trigger even if a push or closure interrupts the watch.
        # An unchanged in-progress poll leaves the saved snapshot alone.
        if outcomes == previous and any(r["status"] != "completed" for r in outcomes):
            return outcomes, []
        return outcomes, await self._details(repo, commit, checks)

    async def checks_ran(self, repo: Repo, commit: str) -> list[dict]:
        """When each check run started and ended, and what it ran on: for a GitHub Actions job (whose
        check run shares its id), the runner's labels and name, read from the job; else the app that ran it.
        Each also says the commit it ran for, and what started its pipeline (the workflow run's `event`,
        such as `push` or `pull_request`) with the pipeline's number, so that two pipelines for one
        commit can be told apart, and which attempt of the pipeline it was: above 1 when someone ran it again.

        `runner` is the name of the runner a GitHub Actions job was given, an empty string when GitHub
        says it was given none, and None when that cannot be read. For a failed job given none, `said`
        is what GitHub said about it, such as "The job was not started because ... your spending limit
        needs to be increased", for `factory.check_starts`."""
        runs = (await self._call("GET", f"/repos/{repo.host_ref}/commits/{commit}/check-runs?per_page=100")).json()
        return await self._details(repo, commit, runs["check_runs"])

    async def _details(self, repo: Repo, commit: str, checks: list[dict]) -> list[dict]:
        out = []
        pipelines: dict[int, dict] = {}  # a workflow run is asked once, for all its jobs
        for r in checks:
            app = r.get("app") or {}
            ran_on = app.get("name") or ""
            trigger, pipeline, attempt, runner, said = "", "", 0, None, ""
            if app.get("slug") == "github-actions" and r.get("id"):
                try:
                    job = (await self._call("GET", f"/repos/{repo.host_ref}/actions/jobs/{r['id']}")).json()
                except (GitHubError, httpx.HTTPError, ValueError):
                    job = {}  # what it ran on is left as the app's name
                if job.get("run_id"):
                    pipeline = str(job["run_id"])
                    if job["run_id"] not in pipelines:
                        try:
                            found = await self._call("GET", f"/repos/{repo.host_ref}/actions/runs/{job['run_id']}")
                            pipelines[job["run_id"]] = found.json()
                        except (GitHubError, httpx.HTTPError, ValueError):
                            pipelines[job["run_id"]] = {}  # the trigger is left unsaid
                    trigger = str(pipelines[job["run_id"]].get("event") or "")
                    attempt = int(job.get("run_attempt") or pipelines[job["run_id"]].get("run_attempt") or 0)
                labels = ", ".join(job.get("labels") or [])
                if job:  # a job that could not be read leaves its runner unknown
                    runner = str(job.get("runner_name") or "")
                if labels or runner:
                    ran_on = f"{ran_on or 'GitHub Actions'}: {labels or 'no labels'}"
                    ran_on += f" (runner {runner})" if runner else ""
                if runner == "" and r.get("conclusion") in FAILING:
                    said = await self._said(repo, r)
            out.append(
                {
                    "name": r["name"],
                    "conclusion": r.get("conclusion") or "",
                    "started_at": r.get("started_at") or "",
                    "completed_at": r.get("completed_at") or "",
                    "ran_on": ran_on,
                    "commit": r.get("head_sha") or commit,
                    "trigger": trigger,
                    "pipeline": pipeline,
                    "attempt": attempt,
                    "runner": runner,
                    "said": said,
                }
            )
        return out

    async def _said(self, repo: Repo, run: dict) -> str:
        """What GitHub said about one check run: its title and summary, and the messages of its
        annotations, where it says why a job was not started. Empty when none can be read."""
        output = run.get("output") or {}
        said = [str(output[k]) for k in ("title", "summary") if output.get(k)]
        if output.get("annotations_count") and run.get("id"):
            try:
                asked = f"/repos/{repo.host_ref}/check-runs/{int(run['id'])}/annotations"
                notes = (await self._call("GET", asked)).json()
            except (GitHubError, httpx.HTTPError, ValueError):
                notes = []  # only the reason is lost: the run is still told apart by its missing runner
            said += [str(note.get("message")) for note in notes if isinstance(note, dict) and note.get("message")]
        return "\n".join(dict.fromkeys(said))[:2000]

    async def check_log(self, repo: Repo, commit: str, name: str) -> str:
        """What the failed check run called `name` printed. For a GitHub Actions job (whose check run
        shares its id) that is the job's log, which GitHub answers with a short-lived address to
        fetch it from; for any other app, the title, summary and text it reported for the run. Empty
        when GitHub does not say: the agent is then told only which check failed."""
        runs = (await self._call("GET", f"/repos/{repo.host_ref}/commits/{commit}/check-runs?per_page=100")).json()
        found = [r for r in runs.get("check_runs", []) if r.get("name") == name and r.get("conclusion") in FAILING]
        if not found:
            return ""
        run = found[0]
        if (run.get("app") or {}).get("slug") == "github-actions" and run.get("id"):
            answer = await self._call("GET", f"/repos/{repo.host_ref}/actions/jobs/{int(run['id'])}/logs")
            if answer.is_redirect and answer.headers.get("location"):
                return await _log(answer.headers["location"])
            return _bounded_log(answer.text)
        said = run.get("output") or {}
        return _bounded_log("\n\n".join(str(said[k]) for k in ("title", "summary", "text") if said.get(k)))

    async def change_status(self, repo: Repo, change: Change) -> ChangeStatus:
        pull = (await self._call("GET", f"/repos/{repo.host_ref}/pulls/{change.number}")).json()
        head, base = pull["head"]["sha"], pull["base"]["ref"]
        # GitHub can also return a speculative merge_commit_sha on an open pull request.
        if pull["merged"]:
            return ChangeStatus(
                "merged",
                head,
                base,
                (pull.get("merged_by") or {}).get("login") or "",
                pull.get("merge_commit_sha") or "",
                pull.get("merged_at"),
            )
        if pull["state"] == "closed":
            # Only the issue endpoint names the person who closed a pull request without merging it.
            try:
                issue = (await self._call("GET", f"/repos/{repo.host_ref}/issues/{change.number}")).json()
            except (GitHubError, httpx.HTTPError, ValueError):
                issue = {}  # the closure itself is already confirmed
            actor = issue.get("closed_by") or pull.get("closed_by") or {}
            return ChangeStatus("closed", head, base, actor.get("login") or actor.get("slug") or "")
        if pull["state"] != "open":
            raise ValueError("GitHub did not return a known pull request state.")
        return ChangeStatus("open", head, base, base_commit=pull["base"].get("sha", ""))

    async def merge_if_at(self, repo: Repo, change: Change, commit: str) -> str | None:
        """Merge only if the change is still at `commit`: GitHub refuses with 409 when it has moved.
        Returns the commit the merge made, which GitHub's answer names as `sha`."""
        try:
            made = await self._call(
                "PUT", f"/repos/{repo.host_ref}/pulls/{change.number}/merge", {"sha": commit, "merge_method": "squash"}
            )
        except GitHubError as refused:
            if refused.status in (405, 409):
                return None
            raise
        try:
            result = made.json()
            return str(result.get("sha") or "") if result.get("merged") else None
        except (ValueError, AttributeError):
            return None  # no confirmation: the caller reads the pull request again
