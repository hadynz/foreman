#!/bin/sh
# Publish the factory's three images for the commit that is checked out: the Engine's, the
# workbench's and the browser's. The checks workflow runs this when publishing is enabled on main, once the
# checks have passed (.github/workflows/checks.yml). Nobody needs to run it by hand.
#
#   FACTORY_REGISTRY=ghcr.io/<owner>/<repository> deploy/publish.sh
#
# It needs Docker with buildx and a builder that can push (`docker buildx create --use`), a
# sign-in to the registry that may push there (`docker login`), and a clone that holds the last
# 50 commits.
#
# Each image is pushed under two tags: the commit, in full, and `main`, which moves. The workbench
# and the browser go first and the Engine last, so that when the Engine's `main` moves, the two
# that belong to it are already there under its commit. They are built for linux/amd64 only.
#
# The Engine's image says which version it is (deploy/Dockerfile), and carries three labels:
#   org.opencontainers.image.revision   the commit, in full
#   org.opencontainers.image.created    when that commit was made
#   foreman.changes                     the last 50 commits, newest first, one a line: its short
#                                       form, then its subject
# The last is how an install with no access to the repository learns what changed.
set -eu

say() { printf 'publish: %s\n' "$*"; }
stop() { printf 'publish: %s\n' "$*" >&2; exit 1; }

cd "$(dirname "$0")/.."
. deploy/lib.sh

[ -n "${FACTORY_REGISTRY:-}" ] || stop "FACTORY_REGISTRY is not set: say where the Engine image is published, such as ghcr.io/<owner>/<repository>."
# A registry takes lower-case names only, and an owner's name may hold capitals.
REGISTRY=$(printf '%s' "$FACTORY_REGISTRY" | tr '[:upper:]' '[:lower:]')

build_stamp
[ "$BUILD" != dev ] || stop "This is not a clone with commits, so there is no version to publish."
COMMIT=$(git rev-parse HEAD)
CHANGES=$(git log -50 --format='%h %s' HEAD)

# publish IMAGE DOCKERFILE [more arguments for the build]
# No provenance attestation: the tag is then a plain image, which the Engine reads in one step.
publish() {
  image=$1
  file=$2
  shift 2
  say "publishing $image:$COMMIT, and as $image:main"
  docker buildx build --platform linux/amd64 --provenance=false --push -f "$file" \
    --cache-from "type=registry,ref=$image:buildcache" \
    --cache-to "type=registry,ref=$image:buildcache,mode=max" \
    -t "$image:$COMMIT" -t "$image:main" "$@" .
}

publish "$REGISTRY-workbench" deploy/workbench.Dockerfile
publish "$REGISTRY-browser" deploy/browser.Dockerfile
publish "$REGISTRY" deploy/Dockerfile \
  --build-arg FACTORY_BUILD="$BUILD" --build-arg FACTORY_BUILT_AT="$BUILT_AT" \
  --build-arg FACTORY_PUBLISHED=1 --build-arg FACTORY_REGISTRY="$REGISTRY" \
  --label "$REVISION_LABEL=$COMMIT" --label "org.opencontainers.image.created=$BUILT_AT" \
  --label "foreman.changes=$CHANGES"
say "published $BUILD"
