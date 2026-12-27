"""Start the Engine: `python -m factory`.

Opens the store, brings its schema up to date, prints a setup code if nobody owns this install yet,
and serves the API and the Console on one port.
"""

from __future__ import annotations

import sys

import uvicorn

from factory import __version__, auth
from factory.api import create_app
from factory.config import Settings
from factory.engine import Engine
from factory.store import Store, StoreTooNew
from factory.version import Versions
from factory.workbench import Docker

EXIT_CONFIG = 78  # a problem a restart will not fix
STOP_WITHIN = 20  # seconds a request still running may take when the Engine is told to stop


class Server(uvicorn.Server):
    """The web server, told what to do first when the Engine is asked to stop.

    It waits for open requests before it stops, and a stream of hints stays open for as long as
    its page does. So the streams are ended here, the moment the signal arrives."""

    def __init__(self, config: uvicorn.Config, engine: Engine) -> None:
        super().__init__(config)
        self.engine = engine

    def handle_exit(self, sig, frame) -> None:
        self.engine.hints.close()
        super().handle_exit(sig, frame)


def announce_setup_code(code: str, port: int) -> None:
    line = "=" * 64
    print(
        f"\n{line}\n"
        " This factory has no owner yet.\n"
        f" Open:        http://<this server's address>:{port}\n"
        f" Setup code:  {code}\n"
        f"{line}\n",
        flush=True,
    )


def main() -> None:
    settings = Settings.from_env()
    settings.store_path.parent.mkdir(parents=True, exist_ok=True)
    settings.store_path.parent.chmod(0o700)  # the store is for the Engine's user only
    store = Store(settings.store_path)
    try:
        schema = store.migrate()
    except StoreTooNew as problem:
        print(f"factory: {problem}", file=sys.stderr, flush=True)
        sys.exit(EXIT_CONFIG)
    print(f"factory {__version__}, build {settings.build}: store at {settings.store_path}, schema {schema}", flush=True)
    if settings.static_dir is None:
        print("factory: no built Console found (FACTORY_STATIC); serving the API only", flush=True)

    code = auth.issue_setup_code(store)
    if code:
        announce_setup_code(code, settings.port)

    def announce(new_code: str) -> None:
        announce_setup_code(new_code, settings.port)

    # A real install was told a workbench image: each session then runs in a container of its
    # own, and reaches the Engine on that container's network. Without one, sessions are processes
    # here and reach the Engine on this machine itself. Either way, never at the owner's address.
    docker = None
    if settings.workbench_image:
        docker = Docker(
            settings.workbench_image,
            settings.container or "factory",
            settings.data_dir,
            settings.port,
            settings.data_volume,
            settings.container,
            browser=settings.browser_image,
        )
    versions = Versions(settings.build, settings.built_at, settings.published, settings.registry)
    engine = Engine(
        store,
        settings.data_dir,
        f"http://127.0.0.1:{settings.port}",
        settings.dev,
        settings.agent_user,
        docker,
        versions,
    )
    engine.prepare()
    if settings.dev:
        print("factory: development mode: a fake agent and repositories kept on this server", flush=True)

    web = create_app(store, settings.static_dir, announce_code=announce, engine=engine)
    config = uvicorn.Config(
        web, host=settings.host, port=settings.port, log_level="info", timeout_graceful_shutdown=STOP_WITHIN
    )
    Server(config, engine).run()


if __name__ == "__main__":
    main()
