# The Engine image: the Engine, the built Console, git, and Docker's command-line client. It holds
# no agent program: each session runs in a container of its own, started from the workbench image
# (deploy/workbench.Dockerfile) by the Engine, through the Docker socket the install script gives it.
# It holds no browser either: a session's evidence browser is a third image (deploy/browser.Dockerfile).
# Build from the repository root:  docker build -f deploy/Dockerfile -t foreman:local .

# Docker's command-line client, pinned, with its build plugin (buildx): the Engine builds an
# image for each repository that has a setup script (engine/factory/images.py), and Docker's
# older way of building, which the client falls back to without the plugin, is on its way out.
# Only the client and that plugin are taken from this image: no daemon.
ARG DOCKER_CLIENT_VERSION=27.5.1
FROM docker:${DOCKER_CLIENT_VERSION}-cli AS docker-client

FROM node:24-slim AS console
RUN corepack enable
WORKDIR /console
COPY console/package.json console/pnpm-lock.yaml ./
RUN pnpm install --frozen-lockfile
COPY console/ ./
RUN pnpm build

FROM python:3.12-slim
# openssh-client: how the Engine reaches connected machines (ssh, ssh-keygen, ssh-keyscan).
# procps: `ps`, which development mode's stand-in machine uses to stop a job and what it started,
# when it runs in this container because the Engine was given no Docker socket.
RUN apt-get update \
 && apt-get install -y --no-install-recommends git ca-certificates openssh-client procps \
 && rm -rf /var/lib/apt/lists/*
COPY --from=docker-client /usr/local/bin/docker /usr/local/bin/docker
COPY --from=docker-client /usr/local/libexec/docker/cli-plugins/docker-buildx \
     /usr/local/libexec/docker/cli-plugins/docker-buildx

# One user, `engine`, who owns all of the factory's data. An agent is never a user of this
# container. A session's container is given two of these folders and nothing else: its own working
# copy, and the folder of the account it runs on. It runs as this same user id, so the Engine makes
# the folders and the session uses them; what keeps the rest from it is that the rest is not there.
#   /data/store      the store
#   /data/gate       one bare repository for each repository of a project (the push gate)
#   /data/ssh        the factory's own SSH key and each machine's pinned host key (made at start)
#   /data/jobs       working copies on their way to a machine, and jobs' logs (made at start)
#   /data/local-host the factory's own small repository that a run review's session works in
#                    (made when the first review runs)
#   /data/accounts   one folder per account, mounted only into sessions that run on that account
#   /data/work       one working copy per session, mounted only into that session
RUN useradd --create-home --uid 1000 engine \
 && mkdir -p /data/store /data/gate /data/accounts /data/work \
 && chown -R engine:engine /data \
 && chmod 0755 /data /data/work \
 && chmod 0700 /data/store /data/gate /data/accounts

COPY --from=ghcr.io/astral-sh/uv:0.13.9 /uv /usr/local/bin/uv
WORKDIR /app
ENV UV_PROJECT_ENVIRONMENT=/app/.venv PATH=/app/.venv/bin:$PATH PYTHONUNBUFFERED=1 UV_COMPILE_BYTECODE=1
COPY engine/pyproject.toml engine/uv.lock ./
RUN uv sync --frozen --no-dev
COPY engine/factory ./factory
COPY --from=console /console/dist ./static

# FACTORY_WORKBENCH_IMAGE is what makes this a real install: sessions run in containers from that
# image, or not at all. The install script says which image, and also tells the Engine its own
# container's name and its data volume's (FACTORY_CONTAINER, FACTORY_DATA_VOLUME).
# FACTORY_BROWSER_IMAGE is the image a session's evidence browser is started from.
#
# Which version this image is, baked in by whoever builds it (deploy/lib.sh, deploy/publish.sh):
#   FACTORY_BUILD      the short form of the commit it was built from; `dev` when it was told none
#   FACTORY_BUILT_AT   when that commit was made, such as 2026-12-21T02:00:00Z
#   FACTORY_PUBLISHED  1 in an image the pipeline published; empty in one built from a clone
#   FACTORY_REGISTRY   where the published Engine image is kept, which is where the Engine looks
#                      for a newer version
# An update never carries these over from the old container: they are the image's, not the start's.
ARG FACTORY_BUILD=dev
ARG FACTORY_BUILT_AT=
ARG FACTORY_PUBLISHED=
ARG FACTORY_REGISTRY=
ENV FACTORY_BUILD=$FACTORY_BUILD FACTORY_BUILT_AT=$FACTORY_BUILT_AT FACTORY_PUBLISHED=$FACTORY_PUBLISHED \
    FACTORY_REGISTRY=$FACTORY_REGISTRY FACTORY_DATA=/data FACTORY_PORT=8080 FACTORY_STATIC=/app/static \
    FACTORY_WORKBENCH_IMAGE=foreman-workbench:local FACTORY_BROWSER_IMAGE=foreman-browser:local

USER engine
EXPOSE 8080
# Declared after the folders are made, so a new volume starts with their owners and modes.
VOLUME /data
HEALTHCHECK --interval=30s --timeout=3s --start-period=10s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/api/health', timeout=2)"
CMD ["python", "-m", "factory"]
