---
title: Prepare a repository
covers:
  - engine/factory/images.py
  - engine/factory/prompts/prepare.md
  - console/src/pages/projects.tsx
---

# Prepare a repository

A session starts with git, Node and Python, and nothing else. When a repository's setup, tests
or checks need other tools, give it a setup script. The factory runs the script once, as root,
builds an image from it, and starts that repository's sessions from the image.
The build gets none of the [project’s environment variables](project-variables.md).
[Setup scripts and repository images](../concepts/setup-scripts.md) says how it works.

A repository that needs no other tool needs none of this. You can prepare a repository
with issue sync on or off. With sync on, Foreman assigns the preparation issue to your
GitHub login before the first turn.

You can [receive an event](receive-events.md) if the new image fails to build. Open the project in
the Console to read the build log.

## Before you start

- [Add the repository](connect-a-repository.md) under **Settings → Projects**. If you removed
  the project earlier, adding the repository again restores its setup script selection. Check
  the current path and build status before choosing another script.
- For a public repository, check [who can create tickets from issues](connect-a-repository.md#choose-who-can-create-tickets-from-issues)
  before enabling issue sync. You can choose **Owners only** while sync is off.
- The factory runs sessions in containers, which a normal install does.

## Steps

There are two ways to get a script. Use the first when the repository already has one, or you
would rather write it yourself. Use the second to have an agent work out what is needed.

### Choose a script that is in the repository

1. In **Settings → Projects**, select the project row. Each repository has a **Setup script** setting.
   Changes to the selected script always need your approval. To review the other protected paths,
   expand **Advanced** and look under **Safety floor**.

2. Open the list. The factory reads the repository's main branch and offers the shell scripts
   it finds at likely places:
   - `.factory/setup.sh`, first;
   - any other shell script in `.factory/`;
   - a file called `setup`, `bootstrap`, `provision`, `install-tools` or `setup-tools`, with
     `.sh` or with no ending, at the top of the repository or in `script`, `scripts`, `bin`,
     `tools`, `dev`, `ci` or `.devcontainer`.

   If your script is somewhere else, type its path. Any file on the main branch can be chosen.

3. Choose one. The factory starts building the repository's image at once. The row shows how it
   stands: being built, built and when, or failed with the last lines of the build's output.

A script that was written for a person's own machine is rarely right as it is. Read "What a
good script looks like" below before you choose one.

### Have an agent write one

The project’s **Edit model routing** link opens **Model routing**.
[Automatic](../concepts/sessions.md#automatic-difficulty) assesses preparation tickets like
other implementation work. All projects share the choice of saved order or remaining
allowance for each difficulty.

1. Open the repository's row as above, and press **Prepare this repository**. It is offered only
   for a repository that has no script.

2. The factory makes a ticket in that repository and queues it. The ticket asks an agent to
   read the repository, work out which tools it needs, write `.factory/setup.sh`, and say in
   the repository's agents file how to set it up and how to check it.

3. Wait for the ticket to need your approval. The change touches the safety floor, so it never
   merges by itself.

4. Read the ticket. It shows the script, the agent's account of which commands it could run and
   which it could not, and the **trial build**: the factory built the script once, as the change
   has it, and says whether it built. A failed trial shows the last lines of its output.

5. Approve the change, or comment to send the agent back. When the change merges,
   `.factory/setup.sh` becomes the repository's setup script, and its image is built.

The agent cannot try the script itself: it is not root in its session. The trial build is the
test.

### What a good script looks like

- **It stands alone.** The build is given the script and nothing else of the repository. It
  must not read, copy or run another file of the repository.
- **It installs tools, not the repository's packages.** A compiler, a linter, a database client
  belong in it. What the repository's package installer brings does not: the agent installs
  that in its working copy, in each session, as the agents file says.
- **It asks nothing.** Nobody answers. Give each installer its flag for that.
- **It installs for every user, on the standard path.** A session runs as a user that is not
  root, and its path holds only the system's standard folders. Use system packages, or put a
  program in `/usr/local/bin`. Put nothing in a home folder.
- **It names versions.** The same script should install the same tools next month.
- **It stops at the first failure.**
- **It holds no secret.** The build is given none.

The workbench is a Debian system, so system packages come from `apt-get`. A short example, with
made-up tools:

```sh
#!/bin/sh
# The tools this repository's checks need, beyond git, Node and Python.
set -eu

apt-get update
apt-get install -y --no-install-recommends make shellcheck jq
rm -rf /var/lib/apt/lists/*

# One program that is not a system package: a named version, where every user finds it.
curl -fsSL -o /usr/local/bin/a-tool https://downloads.example.com/a-tool/1.4.2/a-tool-linux-amd64
chmod 0755 /usr/local/bin/a-tool
a-tool --version
```

### Change the script later

Write a ticket that says which tool is missing. The change always waits for your approval,
because the script's path is on the repository's safety floor, and it comes with a trial build.
You can also change the file yourself on the code host.

When the change merges, the factory builds the new image. Sessions that start meanwhile wait
for it.

### Rebuild for newer versions of the same tools

Press **Rebuild** on the repository's row. The image is built again from nothing, without
Docker's cache. Use it:

- when a script installs "the newest" of something, and something newer exists;
- when a build failed for a reason that has passed, such as a download that could not be
  reached.

### Take the script away

Choose "No setup script" on the repository's row. Its sessions start from the workbench again.
The image is removed by the next cleanup.

## Check that it worked

- The repository's row says that its image is built, and when.
- Start a ticket in the repository. Its page says which image the session ran on. An agent that
  runs `factory help` is told that it has what the setup script installed.
- A command that could not run before, for a missing tool, now runs.

## What can go wrong

- **"There is no file … on the main branch."** A script can be chosen once it is on the main
  branch. Merge it first, or use Prepare this repository.
- **The build fails.** The row shows the last lines of the output. Sessions keep running, on
  the last image that built, or on the workbench when there is none, and each ticket says
  which. Fix the script with a ticket, or press Rebuild if the cause has passed.
- **The build is stopped after 20 minutes.** Raise `image_build_minutes` under Settings, Limits,
  then press Rebuild.
- **An agent still cannot find a tool.** The script installed it outside the standard path.
  Link it into `/usr/local/bin`.
- **The first session after a change waits.** It waits for the build, and holds no slot
  meanwhile. The ticket says so.
- **"Prepare this repository" is not offered.** The repository has a script already, or a ticket
  is already preparing it. The row names that ticket.
- **Nothing is built, and the row says why.** The factory cannot use Docker, or runs sessions
  as processes. [Install on a Linux server](install.md) says how sessions get containers.
- **What has been run for real.** See
  [Setup scripts and repository images](../concepts/setup-scripts.md#what-can-go-wrong). The
  Console's side of these steps is built after the Engine's, from a written contract.
