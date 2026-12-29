"""What a ticket source and a code host must be able to do.

These are separate because they vary independently: tickets may come from one system and the code
live on another. Shared code never assumes either one is GitHub:
- a ticket's key is a string its source chooses, never parsed;
- a comment or description is a `Doc`, which each connector turns into what its system takes;
- "merge only if still at this commit" is done by the best means each host has.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Literal, Protocol, runtime_checkable

if TYPE_CHECKING:
    from factory.engine import Engine


@dataclass(frozen=True)
class Doc:
    """A comment or description in the factory's own neutral form."""

    text: str  # Markdown
    files: list[Path] = field(default_factory=list)  # attachments, such as evidence images
    closes: tuple[str, int] | None = None  # repository and issue number on the same code host


@dataclass(frozen=True)
class GitAccess:
    """How the Engine fetches from and pushes to a repository on a code host."""

    url: str
    config: list[str] = field(default_factory=list)  # `-c key=value` settings for one command, e.g. a token header
    author_name: str = "Factory"
    author_email: str = "factory@localhost.invalid"


@dataclass(frozen=True)
class Repo:
    id: int
    host_ref: str  # what the host calls it, e.g. "owner/name"
    main_branch: str


@dataclass(frozen=True)
class Change:
    number: str  # what the host calls the change, e.g. "12"; empty if it has no number
    url: str  # where a person can open it; empty if there is nowhere


@dataclass(frozen=True)
class ChangeStatus:
    """The code host's current decision. A merge commit is meaningful only after a merge."""

    state: Literal["open", "closed", "merged"]
    head_commit: str
    base: str
    actor: str = ""
    merge_commit: str = ""
    merged_at: str | None = None
    base_commit: str = ""


@dataclass(frozen=True)
class Heard:
    """What an incoming notification points at: where to look, never what happened.

    The Engine acts on nothing a notification says. It asks the system for the current state, with
    the code its timers use, so a forged or repeated one can only cause a look."""

    event: str  # the system's own word for what it told of, kept only to show
    repo: str | None = None  # the repository it is about, as its host calls it
    looks: tuple[str, ...] = ()  # which looks it asks for: "tickets", "changes", "after_merge"


class ConnectionProvider(Protocol):
    """The connection's public fields and owner actions, separate from its cached host."""

    def screen(self) -> dict: ...
    def view(self, settings: dict) -> dict: ...
    def owner_names(self, owners: list[str]) -> list[str]: ...
    def forget(self, engine: Engine, connection_id: int) -> None: ...
    async def refresh(self, engine: Engine, connection_id: int) -> None: ...
    async def check_token(self, token: str) -> str: ...
    def save_token(self, conn: sqlite3.Connection, connection_id: int, token: str, checked: str) -> None: ...
    def clear_upload_token(self, engine: Engine, connection_id: int) -> None: ...


class Notifier(Protocol):
    """Verify incoming requests locally and manage the host's notification settings.

    Only verified and heard run on the incoming path. The Engine schedules all subsequent reads.
    """

    def verified(self, headers: Mapping[str, str], body: bytes, secret: str) -> bool:
        """Whether the delivery was signed with the connection's secret. `headers` are lower-case."""

    def heard(self, headers: Mapping[str, str], body: bytes) -> Heard:
        """Where a delivery that passed `verified` says to look. One it does not know says nowhere."""

    label: str
    target: str
    nothing_to_redeliver: str

    async def read(self, engine: Engine, connection_id: int, recent: int) -> dict: ...
    def delivery(self, found: dict, since: str) -> dict: ...
    def judge(self, host: dict, want: str) -> dict: ...
    def details(self, host: dict, settings: dict) -> dict: ...
    async def set_hook(self, engine: Engine, connection_id: int, url: str, secret: str) -> None: ...
    async def redeliver(self, engine: Engine, connection_id: int, delivery_id: int) -> None: ...


class NotBuiltYet(NotImplementedError):
    """A connector method that a later milestone builds."""


class CodeHostError(RuntimeError):
    """The code host could not carry out a request."""


@dataclass(frozen=True)
class Repository:
    """A repository the connection can reach, before it has a local id."""

    name: str
    main_branch: str
    private: bool = False
    host_id: str | None = None


class UploadBatch(Protocol):
    """One pass over a change's evidence. Stop on the first refused upload."""

    def accepts(self, media_type: str, size: int) -> bool: ...
    async def send(self, name: str, media_type: str, path: Path) -> str | None: ...


@runtime_checkable
class UploadHost(Protocol):
    def uploads(self, engine: Engine, connection_id: int, repo: Repo) -> UploadBatch: ...


@dataclass(frozen=True)
class PushPermission:
    """Recognise a host rejection without ever showing the remote's raw error."""

    code: str
    message: str
    matches: Callable[[str], bool]


class CodeHost(Protocol):
    kind: str
    push_permission: PushPermission | None
    description_limit: int | None

    async def repositories(self) -> list[Repository]: ...

    async def git_access(self, repo: Repo) -> GitAccess: ...

    async def open_change(self, repo: Repo, branch: str, base: str, title: str, body: Doc) -> Change: ...

    async def update_change(self, repo: Repo, change: Change, title: str, body: Doc) -> None: ...

    async def comment(self, repo: Repo, change: Change, body: Doc) -> str: ...

    async def checks(self, repo: Repo, commit: str) -> list[dict]:
        """Everything the host reports as run for one commit, each as `{"name", "status",
        "conclusion", "url"}`: `status` is `completed` once it is over, and `conclusion` is then
        the host's own word for how it ended. Asked of a change's newest commit, these are its
        checks; asked of the commit a merge made, they are what ran on the main branch after it
        (`factory.after_merge`). The factory only reads them: it never starts, stops or repeats one."""

    async def checks_ran(self, repo: Repo, commit: str) -> list[dict]:
        """What each check for one commit took and ran on, asked once its checks are over, for the
        run report: each as `{"name", "conclusion", "started_at", "completed_at", "ran_on", "commit",
        "trigger", "pipeline", "attempt"}`, with an empty string for what the host does not say. `commit` is the
        commit the check ran for; `trigger` is what started its pipeline in the host's word (`push`,
        `pull_request`); `pipeline` names the pipeline, so that two for one commit can be told apart;
        `attempt` is which run of that pipeline it was, above 1 for one run again, 0 where the host does not say.
        `runner` names what ran the check: an empty string when the host says it was given nothing to
        run on, and None when the host cannot say. `said` is what the host said about a failed check
        that was given nothing to run on, such as why it was not started (`factory.check_starts`).
        Optional: a host without it says nothing."""

    async def check_log(self, repo: Repo, commit: str, name: str) -> str:
        """What a failed check called `name`, for one commit, printed: its log as the host shows it to
        anyone who opens the check, for `factory.check_failures` to read the failing tests from.
        Optional: a host without it, or that cannot say, gives an empty string, and the agent is told
        only which check failed."""

    async def change_status(self, repo: Repo, change: Change) -> ChangeStatus | None:
        """Read this change from the host. None only for a local change with no host record."""

    async def merge_if_at(self, repo: Repo, change: Change, commit: str) -> str | None:
        """Merge a change, only if it is still at `commit`. Returns the commit the merge made on the
        main branch, or an empty string when the host does not say which; None when it refused,
        because the change moved or cannot be merged."""


@dataclass(frozen=True)
class Actor:
    name: str = ""
    owner: bool = False
    factory: bool = False


@dataclass(frozen=True)
class Issue:
    number: int
    key: str
    url: str
    title: str
    body: str
    open: bool
    updated_at: str
    author: Actor
    labels: list[str]
    has_comments: bool
    assignees: tuple[str, ...] = ()
    # Once it is closed: who closed it, where the source says, and how, in the source's word (on
    # GitHub its `state_reason`, such as `completed` or `not_planned`). Empty where it does not say.
    closed_by: str = ""
    closed_reason: str = ""

    def assigned_to(self, login: str) -> bool:
        return bool(login) and len(self.assignees) == 1 and self.assignees[0].casefold() == login.casefold()


@dataclass(frozen=True)
class IssueComment:
    id: int
    author: Actor
    body: str
    created_at: str


class IssueError(RuntimeError):
    """A refusal specific to one issue. Other issues can still be processed."""


class IssueGone(IssueError):
    """There is no longer an issue to update."""


@runtime_checkable
class TicketSource(Protocol):
    """One repository's issue feed. The Engine decides which actions a person may take."""

    kind: str
    label: str
    label_limit: int
    has_owners: bool
    worker: str

    async def issue(self, number: int) -> Issue: ...
    async def assign(self, number: int) -> Issue: ...

    async def changes(self, since: str | None) -> tuple[list[Issue], str | None]:
        """Return issues and the most recent timestamp in the feed, including skipped entries."""

    async def comments(self, number: int) -> list[IssueComment]: ...
    async def reopened_since(self, number: int, since: str) -> str | None: ...
    async def label_actor(self, number: int, label: str, *, removed: bool = False) -> Actor: ...
    async def post_comment(self, number: int, text: str) -> str: ...
    async def repository_labels(self) -> list[str]: ...
    async def create_label(self, name: str, colour: str, description: str) -> None: ...
    async def labels(self, number: int) -> list[str]: ...
    async def remove_label(self, number: int, name: str) -> None: ...
    async def add_labels(self, number: int, names: list[str]) -> None: ...
    async def recent_creations(self) -> list[Issue]: ...
    async def create(self, title: str, body: str, labels: list[str]) -> Issue: ...
    async def edit(self, number: int, title: str, body: str) -> None: ...
    async def is_open(self, number: int) -> bool: ...
    async def close(self, number: int, *, completed: bool) -> None: ...
    async def reopen(self, number: int) -> None: ...
