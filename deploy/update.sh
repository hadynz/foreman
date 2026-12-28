#!/bin/sh
# Update the factory on this server to the newest version, and keep its data.
#
#   deploy/update.sh          update, or say that nothing is newer
#   deploy/update.sh check    say which version runs and what is newer; changes nothing
#
# There are no settings to give again. Everything is read back from the running container: its
# ports, its volume or folder, the Docker socket, development mode and the images' names. Only a
# container that is not called `factory` has to be named:
#   FACTORY_NAME   the Engine's container's name (default factory)
#
# Where the newer version comes from depends on how the factory was installed:
#   - from published images (FACTORY_PUBLISHED=1): the Engine image is pulled again at the tag main
#   - built from a clone: `git pull --ff-only` in this clone, then the three images are built again
#
# The update itself is done by a helper container, started from the new Engine image
# (engine/factory/update.py). It stops the Engine, keeps its container as <name>-previous, copies
# the store, starts the new version as the old one was started, and waits a minute for it to
# answer. If it does not, the helper puts the store's copy back and starts the old container
# again. This script follows what the helper says, and ends with 1 when the factory went back.
#
# A turn that is working when the update starts is cut off, and picked up again once.
set -eu

NAME=${FACTORY_NAME:-factory}

say() { printf 'update: %s\n' "$*"; }
stop() { printf 'update: %s\n' "$*" >&2; exit 1; }

cd "$(dirname "$0")/.."
. deploy/lib.sh

command -v docker >/dev/null 2>&1 || stop "Docker is needed and was not found."
docker info >/dev/null 2>&1 || stop "Docker is installed but not answering. Start it (or use an account allowed to run it), then run this again."

RUNS=$(docker inspect --format '{{.Image}}' "$NAME" 2>/dev/null) \
  || stop "There is no container named $NAME on this server. If the factory has another name, give it: FACTORY_NAME=<name> deploy/update.sh. To install: deploy/install.sh"

# What the running Engine's own image says: which version it is, whether it is a published one,
# and where the published images are kept.
BUILD=$(image_says "$RUNS" FACTORY_BUILD)
BUILD=${BUILD:-dev}
MADE=$(image_says "$RUNS" FACTORY_BUILT_AT)
PUBLISHED=$(image_says "$RUNS" FACTORY_PUBLISHED)
REGISTRY=$(image_says "$RUNS" FACTORY_REGISTRY)
REGISTRY=${REGISTRY:-$DEFAULT_REGISTRY}
case "$PUBLISHED" in ''|0) PUBLISHED='' ;; esac
WAS=$BUILD  # building the images below names the new version BUILD

# --- check: say where the factory stands, and change nothing ---------------------------------------

if [ "${1:-}" = check ]; then
  if [ -n "$PUBLISHED" ]; then
    # The running image asks the registry itself, as the Engine does every 15 minutes, without signing
    # in, and saying nothing about this install. It is run in a container of its own, with nothing
    # of the factory's in it.
    docker run --rm --entrypoint python "$RUNS" -m factory.version \
      || stop "The registry could not be asked. What it said is above."
    exit 0
  fi
  say "this factory runs $BUILD${MADE:+, made $MADE}, built from this clone."
  git fetch --quiet || stop "git fetch failed, so the clone cannot say what is newer."
  NEWEST=$(git rev-parse --short '@{upstream}' 2>/dev/null) \
    || stop "This clone's branch follows no branch of the repository, so there is nothing to compare with. Check out main."
  if ! git cat-file -e "$BUILD^{commit}" 2>/dev/null; then
    say "the clone does not know the commit $BUILD, so the changes cannot be counted. The newest version is $NEWEST."
    exit 0
  fi
  BEHIND=$(git rev-list --count "$BUILD..@{upstream}")
  if [ "$BEHIND" = 0 ]; then
    say "nothing is newer."
  else
    say "the newest version is $NEWEST, $BEHIND change(s) ahead:"
    git log --format='  %h %s' "$BUILD..@{upstream}"
    say "to update: deploy/update.sh"
  fi
  exit 0
fi
[ -z "${1:-}" ] || stop "There is no \`deploy/update.sh $1\`. Run deploy/update.sh to update, or deploy/update.sh check to look."

# --- what an earlier update left --------------------------------------------------------------------

if docker inspect "$NAME-previous" >/dev/null 2>&1; then
  stop "A container named $NAME-previous is on this server, left by an update that did not finish. It is the factory as it was before that update. If the factory runs well now, remove it: docker rm $NAME-previous. To go back to it instead: docker rm -f $NAME; docker rename $NAME-previous $NAME; docker start $NAME. Then run this again."
fi

# --- get the newer version ----------------------------------------------------------------------------

if [ -n "$PUBLISHED" ]; then
  TARGET=$REGISTRY:main
  say "this factory runs $WAS, from published images. Pulling $TARGET"
  docker pull "$TARGET" || stop "The image $TARGET could not be pulled. Nothing was changed."
  NEW=$(docker image inspect --format '{{.Id}}' "$TARGET")
  if [ "$NEW" = "$RUNS" ]; then
    say "nothing is newer: this factory already runs the newest published version, $WAS."
    exit 0
  fi
  TARGET=$NEW  # by its id from here on: the tag may move again
else
  say "this factory runs $WAS, built from this clone. Getting the newest commits"
  git pull --ff-only || stop "git pull --ff-only failed, so the clone is where it was. Nothing was changed."
  if [ "$(git rev-parse --verify --quiet "$WAS^{commit}" || true)" = "$(git rev-parse HEAD)" ]; then
    say "nothing is newer: this factory already runs $WAS, the newest commit of this clone."
    exit 0
  fi
  # Under the names the factory was installed with, so that it finds its images where it expects them.
  TARGET=$(docker inspect --format '{{.Config.Image}}' "$NAME")
  case "$TARGET" in ''|sha256:*) TARGET=foreman:local ;; esac
  WORKBENCH=$(started_with "$NAME" FACTORY_WORKBENCH_IMAGE)
  BROWSER=$(started_with "$NAME" FACTORY_BROWSER_IMAGE)
  VOLUME=$(started_with "$NAME" FACTORY_DATA_VOLUME)
  build_images "$TARGET" "${WORKBENCH:-foreman-workbench:local}" "${BROWSER:-foreman-browser:local}" "$REGISTRY" "${VOLUME:-factory-data}"
  NEW=$(docker image inspect --format '{{.Id}}' "$TARGET")
fi

# --- start the helper, and follow it to the end -----------------------------------------------------

# The socket the Engine was given, as it was named when the Engine was started; the usual one
# for an Engine that was given none.
SOCKET=$(docker inspect --format '{{range .HostConfig.Binds}}{{println .}}{{end}}' "$NAME" | sed -n 's|^\(.*\):/var/run/docker\.sock$|\1|p' | tail -1)
SOCKET=${SOCKET:-/var/run/docker.sock}

# The new image starts its own helper: it reads the running container and gives the helper the
# socket, the factory's data, and the Engine's user and group. This first step changes nothing.
HELPER=$(docker run --rm --user 0:0 --network none -v "$SOCKET:/var/run/docker.sock" --entrypoint python "$TARGET" \
  -m factory.update start --container "$NAME" --image "$TARGET" --socket "$SOCKET") \
  || stop "The update could not be started. Why is above. Nothing was changed."

docker logs --follow "$HELPER" 2>&1 || true
docker rm "$HELPER" >/dev/null 2>&1 || true

NOW=$(docker inspect --format '{{.Image}}' "$NAME" 2>/dev/null || true)
if [ "$NOW" != "$NEW" ]; then
  stop "The factory was not updated: it runs the version it had, $WAS. What the update said is above."
fi
say "The factory is updated. A session that was waiting carries on; a turn that was working is picked up again, once."
