# What deploy/install.sh, deploy/update.sh and deploy/publish.sh share. It is read by them
# (`. deploy/lib.sh`), from the top of the clone, and never run by itself. Each of them brings its
# own `say`.

# Where the factory's published images are kept, unless FACTORY_REGISTRY says otherwise. This is
# the Engine image's address; the other two are named after it, with -workbench and -browser.
DEFAULT_REGISTRY=ghcr.io/hadynz/foreman
# The label of a published image that names the commit it was built from, in full.
REVISION_LABEL=org.opencontainers.image.revision

# Sets BUILD and BUILT_AT for the commit that is checked out: its short form, and when it was made.
build_stamp() {
  BUILD=$(git rev-parse --short HEAD 2>/dev/null || echo dev)
  BUILT_AT=$(TZ=UTC git show -s --format=%cd --date=format-local:%Y-%m-%dT%H:%M:%SZ HEAD 2>/dev/null || true)
}

# Read the switch from the existing data using the new Engine, before the first migration.
# A fresh install and a store from before switches both get the browser by default.
browser_setting() {
  docker run --rm --network none --user 0:0 --volume "$2:/data:ro" --entrypoint python "$1" -m factory.modules
}

# build_images ENGINE WORKBENCH BROWSER REGISTRY VOLUME
# Builds the three images from the clone, under those names. The Engine's image is told which
# version it is, and where the published images are kept, so that it can look for a newer one.
build_images() {
  build_stamp
  say "building the Engine image $1 (build $BUILD); the first time takes a few minutes"
  docker build -f deploy/Dockerfile --build-arg FACTORY_BUILD="$BUILD" --build-arg FACTORY_BUILT_AT="$BUILT_AT" \
    --build-arg FACTORY_REGISTRY="$4" -t "$1" .
  say "building the workbench image $2, which each session's container is started from"
  docker build -f deploy/workbench.Dockerfile -t "$2" .
  BROWSER_ON=$(browser_setting "$1" "$5") || stop "Could not read the evidence browser setting."
  [ "$BROWSER_ON" = on ] || return 0
  say "building the browser image $3, which a session's evidence browser is started from; the first time it downloads a browser"
  docker build -f deploy/browser.Dockerfile -t "$3" .
}

# image_says IMAGE NAME
# Prints one value that an image itself sets in its environment, such as FACTORY_BUILD. Nothing
# when the image does not set it. Only that one value is ever printed.
image_says() {
  docker image inspect --format '{{range .Config.Env}}{{println .}}{{end}}' "$1" 2>/dev/null | sed -n "s/^$2=//p" | tail -1
}

# started_with CONTAINER NAME
# Prints one value of the environment a container was started with, such as
# FACTORY_WORKBENCH_IMAGE. Only that one value is ever printed.
started_with() {
  docker inspect --format '{{range .Config.Env}}{{println .}}{{end}}' "$1" 2>/dev/null | sed -n "s/^$2=//p" | tail -1
}

# image_revision IMAGE
# Prints the commit a published image was built from, in full. Nothing for one built from a clone.
image_revision() {
  docker image inspect --format "{{index .Config.Labels \"$REVISION_LABEL\"}}" "$1" 2>/dev/null | grep -E '^[0-9a-f]{7,64}$' || true
}

# The published images are built for one kind of server only.
amd64_only() {
  ARCH=$(docker version --format '{{.Server.Arch}}' 2>/dev/null || true)
  [ "$ARCH" = amd64 ] || [ "$ARCH" = x86_64 ]
}
