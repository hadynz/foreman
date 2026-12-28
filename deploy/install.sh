#!/bin/sh
# Install the factory on this server: get its three images, start the Engine, and print how to
# claim it.
#
#   deploy/install.sh
#
# Needs Docker Engine 26.0 or newer (any, when the data is kept in a folder: FACTORY_VOLUME).
# Run it from a clone of this repository. It builds the three images here, from the clone: the
# Engine's image, the workbench image that each agent session's container is started from, and
# the browser image that a session's evidence browser is started from. With FACTORY_PUBLISHED=1
# it pulls the published images instead, which are built for linux/amd64 only.
#
# To update a factory that is running:  deploy/update.sh
#
# The Engine is given this server's Docker socket, because it starts a container for each
# session. Whoever holds that socket can do anything on this server that root can, so the Engine
# is as trusted as root here. An agent never gets the socket: it is in no session's container.
#
# To replace a running factory by hand and keep its data:  docker rm -f factory && deploy/install.sh
# That is also how an install from before sessions had containers is moved onto this.
#
# On Docker Desktop (a Mac, or Windows) the socket is handed to a container with no leave for its
# group, so only root could use it, and the Engine is not root. The script opens it to that group
# there. Docker Desktop closes it again each time it restarts; to open it again, with the factory
# left running:  deploy/install.sh socket
#
# Settings, all optional:
#   FACTORY_PORT             the port on this server (default 8080)
#   FACTORY_NAME             the Engine's container's name (default factory). The containers and
#                            networks of sessions are named after it: factory-s12
#   FACTORY_VOLUME           the volume that holds the factory's data (default factory-data), or
#                            the full path of a folder on this server to keep it in instead
#   FACTORY_IMAGE            the Engine image's name (default foreman:local)
#   FACTORY_WORKBENCH_IMAGE  the workbench image's name (default foreman-workbench:local)
#   FACTORY_BROWSER_IMAGE    the browser image's name (default foreman-browser:local). A session's
#                            evidence browser is started from it, to take pictures of web pages
#   FACTORY_PUBLISHED        set to 1 to pull the published images and build nothing. The Engine's
#                            is taken at the tag main, and the other two as they were published
#                            from the same commit. The three image names above then default to
#                            those. For linux/amd64 only
#   FACTORY_REGISTRY         where the published Engine image is kept (default
#                            ghcr.io/hadynz/foreman). The other two are named after it, with
#                            -workbench and -browser. It is also where the Engine looks for a
#                            newer version
#   FACTORY_DOCKER_SOCKET    the Docker socket the Engine is given (default /var/run/docker.sock).
#                            Set it to `none` to give it none: then no real agent's session can
#                            run, and only development mode's fake agent works
#   FACTORY_DEV              set to 1 for development mode: a fake agent and repositories kept on
#                            this server, to try the factory with no accounts
set -eu

say() { printf 'install: %s\n' "$*"; }
stop() { printf 'install: %s\n' "$*" >&2; exit 1; }

cd "$(dirname "$0")/.."
. deploy/lib.sh

PORT=${FACTORY_PORT:-8080}
NAME=${FACTORY_NAME:-factory}
VOLUME=${FACTORY_VOLUME:-factory-data}
PUBLISHED=${FACTORY_PUBLISHED:-}
REGISTRY=${FACTORY_REGISTRY:-$DEFAULT_REGISTRY}
case "$PUBLISHED" in ''|0) PUBLISHED='' ;; esac
if [ -n "$PUBLISHED" ]; then
  IMAGE=${FACTORY_IMAGE:-$REGISTRY:main}
else
  IMAGE=${FACTORY_IMAGE:-foreman:local}
fi
WORKBENCH=${FACTORY_WORKBENCH_IMAGE:-foreman-workbench:local}
BROWSER=${FACTORY_BROWSER_IMAGE:-foreman-browser:local}
SOCKET=${FACTORY_DOCKER_SOCKET:-/var/run/docker.sock}

# Prints the number of the group the socket belongs to, as a container sees it. On Docker Desktop,
# where that group may not write to the socket, it is given leave to first: that changes the
# socket inside Docker Desktop only, for containers that are handed it, until Docker Desktop
# restarts.
socket_group() {
  in_container() { docker run --rm --user 0:0 --network none -v "$SOCKET:/var/run/docker.sock" --entrypoint "$1" "$IMAGE" "$2" "$3" /var/run/docker.sock; }
  FACTS=$(in_container stat -c '%g %A') || return 1
  case "$FACTS" in
    *' '?????w*) ;;
    *)
      if [ "$(docker info --format '{{.OperatingSystem}}' 2>/dev/null)" = "Docker Desktop" ]; then
        in_container chmod g+w -- || return 1
        say "this is Docker Desktop, where only root may use the socket: opened it to the socket's group, which the Engine is given. Docker Desktop closes it again when it restarts; then run: deploy/install.sh socket" >&2
      fi ;;
  esac
  echo "${FACTS%% *}"
}

if [ "${1:-}" = socket ]; then
  [ "$SOCKET" != none ] || stop "FACTORY_DOCKER_SOCKET is none: there is no socket to open."
  # The image the factory runs from is on this server whatever it was called when it was installed.
  IMAGE=$(docker inspect --format '{{.Image}}' "$NAME" 2>/dev/null || echo "$IMAGE")
  socket_group >/dev/null || stop "The Docker socket $SOCKET could not be given to a container. Set FACTORY_DOCKER_SOCKET to where it is, then run this again."
  say "the socket's group may use it. The Engine looks again within a minute; nothing needs restarting."
  exit 0
fi

command -v docker >/dev/null 2>&1 || stop "Docker is needed and was not found. Install Docker, then run this again."
docker info >/dev/null 2>&1 || stop "Docker is installed but not answering. Start it (or use an account allowed to run it), then run this again."

# A session's container is given one folder of the data volume, which Docker Engine 26.0 brought
# (its API 1.45). A folder of this server needs no such thing.
case "$VOLUME" in /*) NAMED=no ;; *) NAMED=yes ;; esac
if [ "$SOCKET" != none ] && [ "$NAMED" = yes ]; then
  API=$(docker version --format '{{.Server.APIVersion}}')
  case "$API" in
    1.[0-9]|1.[0-3][0-9]|1.4[0-4])
      stop "Docker Engine $(docker version --format '{{.Server.Version}}') is too old: 26.0 or newer is needed, to give each session's container one folder of the factory's data volume. Update Docker, or keep the data in a folder of this server instead (FACTORY_VOLUME=/a/full/path), then run this again." ;;
  esac
fi

if docker ps -a --format '{{.Names}}' | grep -qx "$NAME"; then
  stop "A container named $NAME already exists. To update it: deploy/update.sh. To replace it by hand and keep its data: docker rm -f $NAME, then run this again."
fi

if [ -n "$PUBLISHED" ]; then
  amd64_only || stop "The published images are built for linux/amd64 only, and this server's Docker is ${ARCH:-of another kind}. Run this again without FACTORY_PUBLISHED, which builds the images here from the clone."
  say "pulling the published Engine image $IMAGE"
  docker pull "$IMAGE" || stop "The image $IMAGE could not be pulled. If its registry asks for a sign-in, the images are not public yet: run this again without FACTORY_PUBLISHED, which builds them here from the clone."
  COMMIT=$(image_revision "$IMAGE")
  [ -n "$COMMIT" ] || stop "The image $IMAGE does not say which commit it was published from, so the two images that belong to it cannot be named. Run this again without FACTORY_PUBLISHED."
  # The two that were published from the same commit, by that commit and never by a tag that moves.
  WORKBENCH=${FACTORY_WORKBENCH_IMAGE:-$REGISTRY-workbench:$COMMIT}
  BROWSER=${FACTORY_BROWSER_IMAGE:-$REGISTRY-browser:$COMMIT}
  say "pulling the workbench image $WORKBENCH, which each session's container is started from"
  docker pull "$WORKBENCH" || stop "The image $WORKBENCH could not be pulled."
  BROWSER_ON=$(browser_setting "$IMAGE" "$VOLUME") || stop "Could not read the evidence browser setting."
  if [ "$BROWSER_ON" = on ]; then
    say "pulling the browser image $BROWSER, which a session's evidence browser is started from"
    docker pull "$BROWSER" || stop "The image $BROWSER could not be pulled."
  fi
else
  build_images "$IMAGE" "$WORKBENCH" "$BROWSER" "$REGISTRY" "$VOLUME"
fi

# Working copies and account folders belong to the Engine's user, whose user id a session's
# container runs as. In an install from before sessions had containers they belong to a second
# user that is gone now, so they are handed over, once. Nothing is moved.
HANDED=$(docker run --rm --user 0:0 --network none -v "$VOLUME:/data" --entrypoint sh "$IMAGE" -c '
  [ "$(stat -c %u /data)" = "$(id -u engine)" ] || chown engine:engine /data  # a new folder of this server
  for folder in /data/work /data/accounts; do
    if [ -d "$folder" ] && [ -n "$(find "$folder" ! -user engine -print -quit)" ]; then
      chown -R engine:engine "$folder" && echo "$folder"
    fi
  done')
if [ -n "$HANDED" ]; then
  say "handed to the Engine's user, once, for an install from before sessions had containers:" $HANDED
fi

if [ "$SOCKET" = none ]; then
  say "the Engine is given NO Docker socket: no real agent's session can run. Only development mode's fake agent works."
  set --
else
  # The Engine's user is not root, so it is given the group that may use the socket, as that
  # group is numbered where the Engine will see it.
  GROUP=$(socket_group) \
    || stop "The Docker socket $SOCKET could not be given to a container. Set FACTORY_DOCKER_SOCKET to where it is, then run this again."
  say "the Engine is given this server's Docker socket ($SOCKET), to start a container for each agent session."
  say "Whoever holds that socket can do anything on this server that root can. No agent gets it."
  set -- -v "$SOCKET:/var/run/docker.sock" --group-add "$GROUP"
fi

say "starting the container $NAME on port $PORT, with its data in the volume $VOLUME"
docker run -d --init --name "$NAME" --restart unless-stopped -p "$PORT:8080" -v "$VOLUME:/data" "$@" \
  -e FACTORY_DEV="${FACTORY_DEV:-}" -e FACTORY_CONTAINER="$NAME" -e FACTORY_DATA_VOLUME="$VOLUME" \
  -e FACTORY_WORKBENCH_IMAGE="$WORKBENCH" -e FACTORY_BROWSER_IMAGE="$BROWSER" "$IMAGE" >/dev/null

tries=0
until docker exec "$NAME" python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/api/health', timeout=2)" >/dev/null 2>&1; do
  tries=$((tries + 1))
  if [ "$tries" -ge 60 ]; then
    docker logs --tail 40 "$NAME" >&2 || true
    stop "The factory did not start within a minute. Its last log lines are above."
  fi
  if [ "$(docker inspect -f '{{.State.Running}}' "$NAME" 2>/dev/null)" != "true" ]; then
    docker logs --tail 40 "$NAME" >&2 || true
    stop "The factory stopped while starting. Its last log lines are above."
  fi
  sleep 1
done

ADDRESS=$(hostname -I 2>/dev/null | awk '{print $1}')
ADDRESS=${ADDRESS:-<this server\'s address>}
CODE=$(docker logs "$NAME" 2>&1 | sed -n 's/^ *Setup code: *//p' | tail -1)
CANNOT=$(docker logs "$NAME" 2>&1 | sed -n 's/^factory: agent sessions cannot run\. *//p' | tail -1)

echo
if [ -n "$CANNOT" ]; then
  say "Agent sessions cannot run yet. $CANNOT"
fi
if [ -n "$CODE" ]; then
  say "The factory is running and has no owner yet."
  say "Open:        http://$ADDRESS:$PORT"
  say "Setup code:  $CODE"
  say "The code works once. If it is lost, restart the container for a new one: docker restart $NAME, then docker logs $NAME"
else
  say "The factory is running and already has an owner."
  say "Open:        http://$ADDRESS:$PORT and sign in."
fi
