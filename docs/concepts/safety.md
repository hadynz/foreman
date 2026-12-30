---
title: The safety model
terms:
  - Push gate
  - Safety floor
  - Approval
covers:
  - engine/factory/gate.py
  - engine/factory/floor.py
  - engine/factory/delivery.py
  - engine/factory/auth.py
  - engine/factory/variables.py
---

# The safety model

## What it is

Four things keep an agent's work safe to leave alone:

1. **The factory keeps its own credentials.** It never gives agents its keys to the code host,
   ticket source or connected machines.
2. **The push gate.** The **push gate** is the address a session pushes to. It lets through only
   the session's own branch and sends it on to the code host.
3. **The safety floor.** The **safety floor** is the kinds of change that always need your
   approval, whatever the ticket says.
4. **Approvals.** An **approval** is your yes to one change, tied to the exact version you saw.

## Why it exists

A list of commands an agent is told not to run is not a gate. The agent's own machine has to
enforce it, and the agent can go round it.

The gates here are things an agent has no credential to do. An agent cannot merge, because it
holds nothing that can merge. It cannot push to the main branch, because the only place it can
push to refuses that. Nothing depends on the agent behaving.

## How it works

### What an agent can read

- A session's container holds its own working copy and the folder of its own account. That
  account’s sign-in lets it use the agent program.
- Every agent working on a project can read its [environment variables](../guides/project-variables.md).
  So can code the agent runs. Use throwaway test credentials with limited access. Never give
  a project production credentials or a key that could bypass the push gate.
- The store keeps the values with other secrets. A backup contains them too. Keep both private.
  Foreman tells agents to keep values out of code, commits, comments, evidence and changes.
  It cannot prevent an agent or a command from printing or sharing them.
- The agent reaches the factory with the `factory` command and a key that works for one turn.
- The factory acts on GitHub under its own identity, a GitHub App, and never as you. So "you said
  this" and "an agent said this" can always be told apart.
- Only an owner's comments and labels direct the factory.
- An agent holds no key to a [connected machine](connected-machines.md) either. The server
  reaches a machine with a key of the factory's own, and only for the projects you opened it to.

A failed check can put log excerpts in both a session and the run review. Foreman keeps
the host's masking and filters common credentials such as authorization headers and token
assignments. Keep secrets out of check output, since custom formats can escape masking.

### Public repositories

When anyone can open an issue, keep reports separate from instructions to an agent.
Before syncing issues, choose [Owners only](../guides/connect-a-repository.md#choose-who-can-create-tickets-from-issues)
under **Settings → Projects**. New public projects default to this setting. Check it
explicitly when making a private repository public. With **Anyone, with owner approval**,
an outside author can edit a queued issue's title and body after you add `ready`.

1. Read the report yourself. Write a fresh ticket in your own words under your account.
   Include the expected behaviour and a safe way to check it. Leave out commands,
   links and files you have not reviewed.
2. Assign and queue your own ticket. Leave the original report out of the queue.
   Keep the ideas repository private if you use one.
3. Use sample data for evidence. Treat issue replies, pull request descriptions,
   screenshots and links as public. Keep the Console and connected machines private.

Protect the main branch on the code host as well. Review outside contributions
before allowing their workflows to run and keep those jobs off machines that hold
your accounts or can reach your network.

### When Foreman works on itself

For an initial rollout, require approval for changes to the Engine and Console.
This covers the code that handles credentials, decides merges, runs containers and
shows you what you are approving. The built-in rules already cover workflows and
deployment scripts.

In **Settings → Projects**, select the project, expand **Advanced** and find
**Safety floor**. Append these lines to **This project's own floor** and leave
the field to save. They apply to every repository in the project.

```text
engine/factory/**
console/src/**
```

This still lets documentation changes outside those paths merge automatically
when the ticket and checks allow it. The floor governs merges requested by
Foreman. It cannot stop someone with direct write access on the code host.

### The push gate

1. A session's working copy is of one repository, and it has one remote: the push gate.
2. The session pushes its ticket's own branch. Any other branch, the main branch and every tag
   are refused, also when sent in the same push as the allowed branch.
3. Deleting the branch, or rewriting its history, is refused.
4. A session that explores an idea pushes nothing at all, whether the idea belongs to a project or
   not. The gate refuses every push it makes, and says why. It may still fetch.
5. The Engine sends the branch on to the code host with its own credential. If that fails, the
   push stays at the gate. The Engine retries temporary failures. If GitHub refuses a workflow
   edit, the owner must grant the App permission before the session retries the same commit.

### Who decides a merge

For synced issues, Foreman checks the current assignee again before either an automatic or
a manually approved merge. If the issue is closed, assigned elsewhere or cannot be checked,
Foreman leaves the pull request alone.

The Engine controls the merges Foreman requests. It merges automatically only when all of these hold:

- its checks passed or Foreman verified that none apply to this revision,
- it touches nothing on the safety floor;
- its ticket is not marked for approval.

Whether a change merges by itself is decided for each ticket, never for a project. You mark a
ticket for approval when you write it, in its settings, or with the `approval` label on its issue.

Watching a check or trial build on Home never grants approval. When a change needs your
approval, open the ticket to review the evidence and approve that exact commit.

Your code host's own rules still apply on top. Where it requires a person's approval on every
change, the merge is refused there until it has one.

Other people and workflows with merge permission can act independently of Foreman. Check for
existing auto-merge workflows before relying on a Foreman approval. Use your repository's branch
rules to enforce a required review across every way of merging.

Foreman checks the pull request while waiting for checks or approval and again before merging.
If another person or workflow merged it, the ticket records the account when available, warns
you if approval was bypassed and watches the resulting commit. An external merge cannot approve
a new setup script for Foreman. If the pull request was closed without merging, or its commit or
target branch changed, Foreman stops and asks you to look at the ticket.

### The safety floor

A change that touches the safety floor waits for you, whatever its ticket says. The floor covers:

- pipelines and checks;
- how the code is deployed;
- dependencies;
- AI prompts and model settings;
- secrets and config;
- instructions for agents;
- files a repository keeps for the factory, under `.factory/`;
- the repository's setup script, wherever you chose to keep it;
- deleting a test file.

[The safety floor](../reference/safety-floor.md) lists the exact paths.

In **Settings → Projects**, select a project and expand **Advanced → Safety floor** to review the
built-in rules or add patterns. Your patterns apply to every repository in the project. The
factory stores them outside the repository so an agent cannot change them in a commit.

A repository's instructions for agents say how to set it up and how to run its checks. They are
on the floor, so a change to them waits for you. A repository's README is not on the floor.

A repository's setup script is on that repository's floor by itself, at whatever path you chose,
because the factory runs it as root when it builds the repository's image. Three more things
hold for it:

- It is read from the main branch only. A script on a ticket's branch is never run for a
  session. The one exception is the trial build of a change that touches it, whose image no
  session ever runs from.
- The build is given the script and nothing else: no credential, nothing of a session, no
  other file of the repository.
- A session's container never runs as root, whichever image it starts from.

[Setup scripts and repository images](setup-scripts.md) says how the script is built.

When an owner moves a repository through the API, its old project’s patterns are added to
the patterns of the project it joins. Nothing becomes less guarded by a move.

The floor is worked out from the files a change touches, read from the push gate's own copy of
the repository. An agent cannot change what it says.

### Approving a change

1. Foreman checks for conflicts with the current main branch before asking you and while
   you decide. If a conflict appears, it withdraws the request and sends the files in conflict
   back to the agent. The Console shows the change, its evidence and the safety rules it touches.
   If Foreman cannot establish the result, it withdraws the request and returns to Checks.
   **Retry verification** reads the open change, its checks and main again. It gives no
   consent to merge. A different revision needs fresh checks and any required approval.
2. You approve. The approval is for the commit you saw.
3. The Engine asks the code host to merge at that exact commit. If the change has moved since,
   the code host refuses, and the newer commit needs your approval again.
4. If the code host refuses because the main branch moved on, the factory merges the main
   branch into the change when that has no conflict. The resulting commit needs fresh checks
   and a fresh approval, even when the factory made the only edit.

### The rest of the boundary

- **The Console requires sign-in.** The first owner is made with the setup code and chooses a
  password of at least ten characters. A sign-in lasts thirty days. After five wrong passwords
  for one name, that name waits a minute.
- **A prototype page cannot act as the Console.** Agents write those pages, so each is served in
  a sandbox with an origin of its own. It can run its scripts. It cannot read your sign-in, call
  the Engine as you, send a form or reach another site.
- **One path may be public, and it can do one thing.** See
  [The public address](public-address.md).

## What you set up

- Nothing for the gates: they are always on.
- Extra safety-floor patterns for a project, if it has paths of its own that must wait for you.
- The `approval` mark on any ticket you want to approve yourself.
- A private network for the server. See below.

## What can go wrong

- **The factory is as trusted as root on its server.** The Engine holds the server's Docker
  socket, because it starts a container for each session. Whoever holds that socket can do
  anything on the server that root can. No agent gets the socket.
- **The Console must stay on a private network.** It is served over plain http. Do not put it on
  the open internet.
- **A session can reach the server's own network.** A container is not a firewall. Do not put the
  server on a network that holds things an agent must not reach.
- **When the Engine is down, nothing merges by itself.** You can merge on the code host directly.
- **A setup script runs as root, inside a build.** It can do anything to the image it builds,
  and it can reach the internet. It cannot reach the server itself, the factory's data or any
  session. Read a script before you approve it, as you would read anything that installs
  software.
- **An agent can change how a repository is set up and checked.** Those instructions are the
  repository's own. In its agents file (`AGENTS.md` or `CLAUDE.md`) a change to them waits for
  you. In its README it does not. [Connect a repository](../guides/connect-a-repository.md) says
  where to write them.
- **A project's own patterns hold for all its repositories.** After a repository moves in, the
  patterns it brought apply to the others too, and a change there may wait for you where it did
  not before.
- **A prototype's address is open to whoever holds it.** It cannot be guessed, and it needs no
  sign-in.
- **"Prototype first" is an instruction, not a gate.** Nothing stops an agent that ignores it.
- **An agent sent back after a failed check reads what that check printed.** The factory gives it
  the failing tests and their output from the check's log, as the code host shows it to anyone who
  opens the check. A code host hides the secrets it knows of in its logs; a check that prints
  some other secret shows it to the agent too. Checks that never started are not sent to the agent
  at all: the ticket waits for you, with the code host's reason. A reminder to review
  evidence after a repair grants no extra access and changes no approval decision.
- **The factory's data holds the credentials you gave it.** So does a backup of it. Keep both as
  carefully as you would keep the credentials themselves.
- **What has been run for real.** A real session's branch has gone through the push gate to
  GitHub, and its change was watched and merged there. The safety floor, and deciding the merge
  for each ticket, came later: they are tested against a stand-in code host and have not been
  tried by hand.
