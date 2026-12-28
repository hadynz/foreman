#!/bin/sh
# The tools the Engine's tests need in an agent's session, beyond git, Node, Python and uv.
# Run once, as root, when the factory builds this repository's image. It stands alone and asks
# nothing. Versions are those of the workbench's Debian release.
set -eu

# ssh-keygen: the factory makes its own key for connected machines with it, and the tests of
# that (tests/test_machines.py, tests/test_windows_join.py) fail without it.
apt-get update
apt-get install -y --no-install-recommends openssh-client
rm -rf /var/lib/apt/lists/*

ssh-keygen -q -t ed25519 -N "" -C check -f /tmp/setup-check-key
rm -f /tmp/setup-check-key /tmp/setup-check-key.pub
