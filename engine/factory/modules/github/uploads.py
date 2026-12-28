"""Try the App first on each pass, then the owner's token for the remaining files."""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import TYPE_CHECKING

from factory.connectors.base import Repo

from .api import GitHubCodeHost
from .connection import upload_secret, uploaded

if TYPE_CHECKING:
    from factory.engine import Engine


def _why(said: Mapping[str, str], token_set: bool, where: str) -> str:
    """What to tell the owner about an upload that no sign-in got through."""
    stays = "The pictures stay on the ticket in the Console."
    if said.get("token"):
        app = f"the App's own sign-in ({said['app']}) and " if said.get("app") else ""
        needs = f"The account the token belongs to needs push access to {where}."
        return f"GitHub refused {app}the upload token ({said['token']}). {needs} {stays}"
    if said.get("app") and not token_set:
        refused = f"GitHub refused the App's own sign-in for an upload ({said['app']}), and no upload token is set."
        return f"{refused} {stays} Give this connection an upload token to show them on pull requests."
    return f"The upload failed ({'; '.join(said.values()) or 'no sign-in to try'}). {stays}"


class Uploads:
    def __init__(self, engine: Engine, connection_id: int, repo: Repo, host: GitHubCodeHost):
        self.engine, self.connection_id, self.repo, self.host = engine, connection_id, repo, host
        with engine.store.read() as conn:
            kept = conn.execute("SELECT value FROM secrets WHERE name = ?", (upload_secret(connection_id),)).fetchone()
        self.token = kept["value"] if kept else None
        self.app_first = True

    def accepts(self, media_type: str, size: int) -> bool:
        return media_type.startswith("video/") or size <= 10 * 1024 * 1024

    async def send(self, name: str, media_type: str, path: Path) -> str | None:
        try:
            url, how = await self.host.attach(
                self.repo, name, media_type, path.read_bytes(), self.token, self.app_first
            )
        except Exception as problem:  # an upload must not hold up a change
            said = getattr(problem, "said", None)
            why = (
                _why(said, bool(self.token), self.repo.host_ref)
                if said is not None
                else f"The upload failed: {problem}"
            )
            uploaded(self.engine, self.connection_id, False, why)
            return None
        self.app_first = how == "app"
        by = "the App's own sign-in" if how == "app" else "the upload token"
        uploaded(self.engine, self.connection_id, True, f"The last picture was uploaded with {by}.")
        return url
