---
title: Setup scripts and repository images
terms:
  - Setup script
  - Repository image
  - Fingerprint
  - Trial build
  - Rebuild
covers:
  - console/src/components/image.tsx
  - engine/factory/images.py
  - engine/factory/prompts/prepare.md
  - deploy/workbench.Dockerfile
---

# Setup scripts and repository images

## What it is

A **setup script** is one file of a repository that installs the tools its work needs: a
compiler, a linter, a database client. You choose which file it is. The factory runs it once, as
root, and never in a session.

A **repository image** is the workbench with that repository's setup script run on top. Sessions
of the repository start from it, exactly as other sessions start from the workbench.

Three more words belong to it:

- A **fingerprint** names one repository image. It is worked out from three things: the script
  as it is on the main branch, the workbench image it is built on, and the repository's rebuild
  count. When one of them changes, the fingerprint changes, and a new image is built.
- A **trial build** is a build of a setup script as a change would leave it. It is made so that
  you see whether the script builds before you approve the change. No session ever runs from
  its image.
- **Rebuild** is your asking for a repository's image to be built again from nothing, to get
  newer versions of the same tools.

A repository with no setup script works as before: its sessions start from the workbench.

## Why it exists

The workbench holds only what the factory needs to run a session: git, the agent programs, the
`factory` command, Node and Python. A repository whose tests need anything else could not run
them in a session.

Two other ways were considered and not taken:

- **Adding project tools to the workbench.** Every project would carry every other project's
  tools, and each new tool would need a new version of the factory.
- **Using a repository's own Dockerfile.** Such a file says how to run the product. It does not
  say how to develop it, and it is rarely kept for that.

A script is a small thing to ask of a repository. It is plain to read, an agent can write it,
and you approve it like any other change.

## How it works

### The script

- **It is one path in the repository.** You choose it from the scripts the factory finds on the
  main branch, or you type the path. The factory never chooses one by itself, with one
  exception: see "Prepare this repository" below.
- **It installs tools only.** The repository's own packages, which its package installer brings,
  stay with the agent, which installs them in its working copy in each session.
- **It runs once, as root, while the image is built.** Sessions still run as a user that is not
  root, with no privileges.
- **It stands alone.** The build is given the script and nothing else of the repository. So a
  merge that does not touch the script never asks for a new image.
- **It is read from the main branch only,** from the Engine's own copy of the repository. A
  script on a ticket's branch is never run for a session. The one exception is a trial build.
- **Its path is on the repository's safety floor.** A change to it always waits for you,
  wherever you keep it. [The safety model](safety.md) says more.
- **The build holds no secret.** It gets no credential of the factory's and nothing of any
  session. It may reach the internet, because it installs things.

### The image

1. **A session starts.** The Engine works out the fingerprint of the repository's image.
2. **An image with that fingerprint is on the server:** the session's container starts from it.
3. **It is not there:** the Engine builds it first, and the session waits. The ticket shows that
   it waits for its repository's image. A session that waits holds no slot, so other tickets
   carry on.
4. **The build has a time limit,** 20 minutes unless you change it. A build that takes longer is
   stopped and counts as failed.

The Engine also builds beside its other work, so that the next session rarely waits:

- right after you choose a script;
- right after a merge in a repository that has a script, when the merge changed the image that
  is needed;
- once when the Engine starts, for each active project whose repository image is missing.
  Removing a project keeps the script selection and build history. Foreman skips those
  repositories at startup until you add them again.

One build runs at a time. Two sessions that need the same image wait for one build.

The image is the workbench, then the script, then the workbench's own user and folder again. It
is named after the factory and the repository and tagged with its fingerprint, such as
`factory-repository-3:9f2c4e1ab07d5c33`, and it carries the factory's labels. The script runs in
a folder of its own, which is removed when the script ends.

### When a build fails

- **Sessions keep the last image that built.** The ticket says that it ran on an image from an
  earlier version of the script, and why.
- **With no earlier image, the session runs on the workbench,** and its ticket says plainly that
  the repository's tools are missing.
- **You are told once:** a notification, and a line with the repository's script in the
  Console, under Settings, Projects, with the last lines of the build's output.
- **The same build is not tried again by itself.** The same script on the same workbench would
  fail the same way, and every session would wait for it. A changed script, a new workbench or
  Rebuild makes a new fingerprint, which is built.

### A trial build

When a change touches the repository's setup script, the Engine builds the script as that
change's branch has it, once for each commit, while the change's checks run. The change goes on
to you only when the trial is over. The ticket then says how it went: built, or failed with the
last lines of the build's output.

The trial's image is removed as soon as the build ends. A failed trial does not stop you from
approving. It tells you what would happen if you did.

For a repository that has no script yet, a change that adds `.factory/setup.sh` gets a trial
build the same way.

### Rebuild

Rebuild raises the repository's rebuild count by one. That makes a new fingerprint, and the
image is built without Docker's cache, so every tool is fetched again. Use it when newer
versions of the same tools exist, or when a build failed for a reason that has passed, such as
a download that was not reachable.

### "Prepare this repository"

For a repository with no script, you can have an agent write one. The factory makes an ordinary
ticket in that repository, with fixed words. They ask the agent to:

- read the repository and work out which tools its setup, tests and checks need beyond what a
  session already has;
- write a setup script at `.factory/setup.sh` that stands alone, runs as root, and installs
  only those tools;
- say in the repository's agents file how to set it up and how to check it.

The change touches the safety floor, so it waits for you, with its trial build on the ticket.
When you approve it and it merges, `.factory/setup.sh` becomes the repository's setup script:
you approved it by approving the change. The factory never makes this ticket by itself.

[Prepare a repository](../guides/prepare-a-repository.md) takes you through both ways.

### What an agent is told

Every session is told what tools it has: git, Node and Python, and what the repository's setup
script installed. It is told never to try to become root. When a command cannot run because a
tool is missing, the agent says on the ticket which command and which tool. Where the
repository has a setup script, the agent is told that the right fix is a change to that script,
which waits for you.

## What you set up

You can [send an event](integrations.md) when a repository image fails to build. It identifies
the project and repository and leaves out the build log.

- **The script,** for each repository that needs one, in the Console under Settings, Projects.
  None is required.
- **Minutes a build may take:** the setting `image_build_minutes`, under Settings, Limits.
  [Settings](../reference/settings.md) lists it.

## What can go wrong

- **An update of the factory rebuilds every repository's image once.** A repository's image is
  built on the workbench image, and an update that brings a new workbench image changes every
  fingerprint. The Engine builds them one after another when it starts, beside its other work.
  A session that starts before its repository's turn waits for the build.
- **A tool is installed and an agent cannot find it.** A session's path holds the system's
  standard folders, such as `/usr/local/bin`, and nothing else. A script that puts a program in
  a home folder, or in a folder of its own, must also link it into `/usr/local/bin`.
- **A script that reads another file of the repository fails.** The build sees the script only.
- **A script that asks a question never ends.** Nothing answers it. It is stopped at the time
  limit. Give each installer its flag for "ask nothing".
- **A failed build is not tried again until something changes.** Press Rebuild when the cause
  has passed.
- **A session that carries on after its repository's image changed gets a new container** at
  its next turn. What the agent had installed in its home folder goes with the old one. The
  working copy stays.
- **Images take disk.** Each repository that has a script has an image. The image that is no
  longer needed is removed by the cleanup, once a day:
  [Update and back up](../guides/update-and-back-up.md#clean-up).
- **Without Docker, nothing is built.** Where sessions run as processes, such as development
  mode with no Docker socket, the choice is saved, the Console says why no image is built, and
  sessions have the tools of the machine they run on.
- **In development mode, a prepared script is not chosen by itself.** The stand-in code host
  cannot merge, so nothing is approved there. Choose the script in the Console.
- **A script changed on the main branch by hand,** and not through the factory, is not seen
  until a session starts in that repository or the factory merges a change there: the Engine
  reads the main branch at those moments.
- **What has been run for real.** One made-up script was built by the Engine's own code on a
  small stand-in for the workbench, with both of Docker's ways of building: it built, a session's
  user ran the tool it installed, a failing script fell back to the image before, and Rebuild
  made another image. Everything else is tested against a stand-in for Docker. No real agent's
  session has started from a repository's image, no build has run on the real workbench image or
  from inside the Engine's own container, and "Prepare this repository" has never been run with
  a real agent.
