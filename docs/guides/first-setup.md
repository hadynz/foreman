---
title: Set it up for the first time
terms:
  - Setup code
  - Readiness
covers:
  - engine/factory/modules/github/connection.py
  - engine/factory/readiness.py
  - engine/factory/auth.py
  - console/src/pages/claim.tsx
---

# Set it up for the first time

A fresh install has nothing: no owner, no accounts, no connections, no projects. This guide takes
you from the setup code to your first ticket.

Two words first:

- The **setup code** is the one-time code a fresh install prints. Whoever enters it becomes the
  first owner.
- **Readiness** is what a fresh install still needs before it can ship a ticket. The factory
  works it out from facts each time it is asked. There is no "setup complete" switch.

## Before you start

- The factory is installed: [Install on a Linux server](install.md).
- You have the address and the setup code the install script printed.
- You have an account for a coding agent: an API key, or a subscription.
- You have a GitHub account, and a repository for the factory to work on.

## Steps

1. **Claim the factory.** Open the address in a browser on the same network. Enter the setup
   code, a name, and a password of at least ten characters. The code is three groups of four
   letters and digits, such as `ABCD-EFGH-JKMN`. Capitals, spaces and dashes do not matter. You are now the factory's first
   owner, and you are signed in.

2. **Read the readiness list on Home.** Until the factory can ship a ticket, Home shows what is
   still missing, each with how to fix it:

   | What is needed | Does the first ticket wait for it? |
   | --- | --- |
   | An owner has claimed this factory | Yes |
   | An agent account answers | Yes |
   | A code host is connected and a repository is added | Yes |
   | Agent sessions can run, each in a container of its own | Yes. It is listed only while they cannot |
   | Tickets can come from an outside system | No. Until then, write tickets in the Console |
   | Outside systems can notify this factory | No. Until then the factory asks on a timer |
   | Agents can take pictures of the web pages they serve | No. It is listed only while they cannot |

3. **Add an agent account.** Under Settings → Providers. See
   [Sign in an agent account](sign-in-an-agent-account.md).

4. **Connect GitHub and add a repository.** Open the GitHub cog in **Settings → Modules**. Add the
   repository under **Settings → Projects**. It becomes a project named after the repository.
   The readiness list counts an outside ticket source when at least one active repository has issue sync on. See
   [Connect a repository](connect-a-repository.md).

5. **Choose an ideas repository** if you want to record ideas. Open **Settings → Modules → Ideas and prototypes**
   and choose a repository outside your projects. See
   [Ideas and prototypes](../concepts/ideas-and-prototypes.md).

6. **Add a connected machine**, if a project's work needs a step on another computer, such as a
   Mac or a Windows PC. Open the project under **Settings → Projects** and choose a machine or
   register one. See [Add a machine](add-a-machine.md).

7. **Set an upload token**, if you want an agent's pictures shown on the pull request itself.
   Under **Settings → Modules → GitHub**, expand **Advanced**. See [Set an upload token](set-an-upload-token.md).

8. **Write your first ticket.** Choose **New → New ticket** in the menu or use **Home** on a larger
   screen. Say what you want and what done looks like. Press Start.

9. **Watch it.** Open **Activity** on the ticket to follow the session as it happens. Answer the agent
   if it asks. When the change's checks pass, the change merges by itself, unless you marked the
   ticket for approval or the change touches the safety floor.

## Check that it worked

- Home no longer shows the readiness list.
- The ticket moves from Up next to Working, then to Checks, then to Done.
- The change is on GitHub, opened by the factory's GitHub App and not by you.

## What can go wrong

- **"That setup code is wrong."** The code is read from the factory's log on the server. After
  five wrong tries the factory makes a new one and prints it in the log:

  ```sh
  docker logs factory
  ```

- **The setup code is lost.** While the factory has no owner, a restart makes a new code:

  ```sh
  docker restart factory
  docker logs factory
  ```

- **"This factory already has an owner."** Someone has claimed it. Sign in instead.
- **A password is forgotten.** There is no way to reset one yet.
- **The readiness list says agent sessions cannot run.** The line says why and what to do. See
  [Install on a Linux server](install.md).
- **The ticket stays Up next.** A slot may be taken, the queue may be paused, or the ticket's
  agent may have no account that answers. The ticket says why when it cannot start.
- **The ticket needs you and says a session stopped.** Read why on the ticket, then press Start
  to try again.
- **More than one owner.** The setup code makes the first owner. Adding a second is not built
  yet.
- **What has been run for real.** Claiming, adding a real agent account, connecting a real GitHub
  repository and shipping a ticket written in the Console have been run by hand. That was before
  each session had a container of its own; no real agent's turn has run in one yet.
