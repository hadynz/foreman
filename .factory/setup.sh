#!/bin/sh
# The tools the Engine's and the Console's tests need in an agent's session, beyond git, Node, Python
# and uv. Run once, as root, when the factory builds this repository's image. It stands alone and asks
# nothing. Versions are those of the workbench's Debian release.
set -eu

# ssh-keygen (openssh-client): the factory makes its own key for connected machines with it, and the
# tests of that (tests/test_machines.py, tests/test_windows_join.py) fail without it.
#
# The rest runs the Chromium that Playwright downloads for the Console's browser tests (`pnpm exec
# playwright install chromium` in console/ puts the browser itself in the agent's own home folder).
# The libraries are the ones Playwright lists for Debian 13 (`playwright install-deps chromium`),
# without its virtual display. The fonts give the pages' text and emoji something to draw with.
apt-get update
apt-get install -y --no-install-recommends \
  openssh-client \
  libasound2t64 \
  libatk-bridge2.0-0t64 \
  libatk1.0-0t64 \
  libatspi2.0-0t64 \
  libcairo2 \
  libcups2t64 \
  libdbus-1-3 \
  libdrm2 \
  libgbm1 \
  libglib2.0-0t64 \
  libnspr4 \
  libnss3 \
  libpango-1.0-0 \
  libx11-6 \
  libxcb1 \
  libxcomposite1 \
  libxdamage1 \
  libxext6 \
  libxfixes3 \
  libxkbcommon0 \
  libxrandr2 \
  libfontconfig1 \
  libfreetype6 \
  fonts-liberation \
  fonts-noto-color-emoji \
  fonts-freefont-ttf
rm -rf /var/lib/apt/lists/*

ssh-keygen -q -t ed25519 -N "" -C check -f /tmp/setup-check-key
rm -f /tmp/setup-check-key /tmp/setup-check-key.pub
