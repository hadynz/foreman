"""The few settings the Engine needs before it can open the store. Everything else lives in the store."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


def store_file(data_dir: Path) -> Path:
    """Where the store is, in the factory's data. SQLite keeps two more files beside it while it
    is open, named after it with `-wal` and `-shm`."""
    return Path(data_dir) / "store" / "factory.db"


@dataclass(frozen=True)
class Settings:
    data_dir: Path
    host: str
    port: int
    static_dir: Path | None
    dev: bool  # development mode: a fake agent and a local code host, for trying the factory with no accounts
    # The process way only (`factory.workbench`): the user agent processes run as. None runs them
    # as the Engine's own user.
    agent_user: str | None
    # The container way. The workbench image a session's container is started from; None means no
    # containers at all: everything an agent runs is a process here (a checkout, the tests).
    workbench_image: str | None = None
    # What `data_dir` is to Docker: a named volume, or the full path of a folder on the Docker
    # host. None: the Engine runs on the Docker host itself.
    data_volume: str | None = None
    container: str | None = None  # the Engine's own container; None: the Engine runs on the Docker host itself
    # The image a session's evidence browser is started from (`factory.modules.browser`), beside the
    # session's own container. None: no picture of a web page can be taken.
    browser_image: str | None = None
    # The version this Engine is (`factory.version`): the short form of the commit it was built
    # from, and when that commit was made. Both are baked into the image; `dev` is a build that
    # was told neither, such as a checkout.
    build: str = "dev"
    built_at: str | None = None
    published: bool = False  # the image is one the pipeline published, not one built from a clone
    registry: str | None = None  # where the published Engine image is kept; None: nowhere is asked

    @property
    def store_path(self) -> Path:
        return store_file(self.data_dir)

    @classmethod
    def from_env(cls, env: dict[str, str] | None = None) -> Settings:
        env = os.environ if env is None else env
        static = Path(env.get("FACTORY_STATIC", "/app/static"))
        return cls(
            data_dir=Path(env.get("FACTORY_DATA", "/data")),
            host=env.get("FACTORY_HOST", "0.0.0.0"),
            port=int(env.get("FACTORY_PORT", "8080")),
            static_dir=static if (static / "index.html").is_file() else None,
            dev=env.get("FACTORY_DEV", "") not in ("", "0"),
            agent_user=env.get("FACTORY_AGENT_USER") or None,
            workbench_image=env.get("FACTORY_WORKBENCH_IMAGE") or None,
            data_volume=env.get("FACTORY_DATA_VOLUME") or None,
            container=env.get("FACTORY_CONTAINER") or None,
            browser_image=env.get("FACTORY_BROWSER_IMAGE") or None,
            build=env.get("FACTORY_BUILD", "dev") or "dev",
            built_at=env.get("FACTORY_BUILT_AT") or None,
            published=env.get("FACTORY_PUBLISHED", "") not in ("", "0"),
            registry=env.get("FACTORY_REGISTRY") or None,
        )
