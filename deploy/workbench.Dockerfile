# The default workbench: the image a session's container is started from. It holds what an agent
# works with (the agent programs, the `factory` command, git, Node and Python) and nothing of the
# Engine's: no store, no credential, no Docker client.
# Build from the repository root:  docker build -f deploy/workbench.Dockerfile -t foreman-workbench:local .
#
# Everything the factory itself brings is under one folder, /opt/factory, and runs from there with
# nothing else of this image but git and the C library:
#   /opt/factory/bin     `factory`, `claude`, `codex`: the only folder a session's path needs
#   /opt/factory/node    the Node the agent programs run on, and the programs themselves
#   /opt/factory/python  the Python the `factory` command runs on
#   /opt/factory/lib     the `factory` command
#
# It holds nothing for any repository. A repository that needs other tools has a setup script, and
# the Engine builds that repository's own image from this one: this image, then the script run
# once as root, then this image's user and folder again (engine/factory/images.py). So what this
# file ends with (USER, WORKDIR) is what every such image ends with too, and a tool the script
# installs must be on the path below to be found: a session's path is /opt/factory/bin and the
# system's standard folders, /usr/local/bin among them.

FROM python:3.12-slim
# procps: `ps`, which development mode's stand-in machine uses to stop a job and what it started.
RUN apt-get update \
 && apt-get install -y --no-install-recommends git ca-certificates curl procps \
 && rm -rf /var/lib/apt/lists/*

# Node, and the agent programs, each pinned to a version that has been built into an image and
# run. Each program gets a launcher that names its own Node, so that the path of what an agent
# runs can hold a repository's own Node instead.
COPY --from=node:24-slim /usr/local/bin/node /opt/factory/node/bin/node
COPY --from=node:24-slim /usr/local/lib/node_modules /opt/factory/node/lib/node_modules
ARG CLAUDE_CODE_VERSION=2.1.353
ARG CODEX_VERSION=0.172.0
RUN set -e; node=/opt/factory/node; mkdir -p /opt/factory/bin /opt/factory/lib; \
    ln -s ../lib/node_modules/npm/bin/npm-cli.js $node/bin/npm; \
    ln -s ../lib/node_modules/npm/bin/npx-cli.js $node/bin/npx; \
    PATH="$node/bin:$PATH" npm install --global --prefix $node --no-fund --no-audit \
      "@anthropic-ai/claude-code@${CLAUDE_CODE_VERSION}" "@openai/codex@${CODEX_VERSION}"; \
    for name in claude codex; do \
      program="$(readlink -f $node/bin/$name)"; test -f "$program"; \
      if [ "$(head -c 2 "$program")" = "#!" ]; then with="$node/bin/node "; else with=""; fi; \
      printf '#!/bin/sh\nexec %s"%s" "$@"\n' "$with" "$program" > /opt/factory/bin/$name; \
      chmod 0755 /opt/factory/bin/$name; \
    done; \
    /opt/factory/bin/claude --version; /opt/factory/bin/codex --version

# The `factory` command: one file that needs only Python's own library, run by a Python of its
# own (`-I`: it reads nothing of a repository's Python settings or packages).
COPY --from=ghcr.io/astral-sh/uv:0.13.9 /uv /usr/local/bin/uv
RUN set -e; UV_PYTHON_INSTALL_DIR=/opt/factory/python uv python install 3.12; \
    python="$(find /opt/factory/python -type f -name python3.12 | head -n 1)"; test -x "$python"; \
    printf '#!/bin/sh\nexec "%s" -I /opt/factory/lib/cli.py "$@"\n' "$python" > /opt/factory/bin/factory; \
    chmod 0755 /opt/factory/bin/factory
COPY engine/factory/cli.py /opt/factory/lib/cli.py
RUN /opt/factory/bin/factory --help > /dev/null

# What a repository's code is built with, as before: this image's own Python 3.12, the same Node 24, and uv.
RUN for name in node npm npx; do ln -s /opt/factory/node/bin/$name /usr/local/bin/$name; done \
 && node --version && npm --version

# The agent: never root. A session's container runs as the Engine's user id, which is this one
# in an install. The home folder is open to any user id, so that a container started as another
# one (an Engine run from a checkout) still has a home; nobody else is ever in the container.
RUN useradd --create-home --uid 1000 agent && chmod 1777 /home/agent
ENV PATH=/opt/factory/bin:$PATH HOME=/home/agent LANG=C.UTF-8
USER agent
WORKDIR /home/agent
CMD ["sleep", "infinity"]
