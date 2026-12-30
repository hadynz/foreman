---
title: Built-in modules
covers:
  - engine/factory/modules/__init__.py
  - engine/factory/modules/__main__.py
  - engine/factory/providers.py
  - engine/factory/screens.py
  - engine/factory/api/module_routes.py
  - engine/factory/channels.py
  - engine/factory/modules/github/
  - engine/factory/modules/web_push/
  - console/src/pages/modules.tsx
  - console/src/components/described-drawer.tsx
  - console/src/lib/modules.ts
  - console/src/modules/
---

# Built-in modules

## What it is

A module is a part of the factory with a job of its own. Open **Settings → Modules** to see
what each one does, whether it is on and what it needs. Four switches let you choose what runs.

## Why it exists

You can ship a ticket without a second machine, a browser, an ideas repository or a daily
review. Turn off the parts you do not use to put their pages and commands away. You can still
attach files as evidence, paste pictures into your tickets and comments, run repository checks and
approve changes.

## How it works

All four switches start on, including after an upgrade. Turning one off keeps its data and
settings. Other open pages pick up the change. A saved link to a disabled page cannot start
work. An agent trying a disabled command gets a sentence explaining why.

| Switch | While off |
| --- | --- |
| [Connected machines](connected-machines.md) | Machine jobs and desktop pictures are unavailable. The Builds page is hidden. The factory still watches a change's checks. |
| [Evidence browser](evidence.md) | Sessions cannot start a browser, record a flow or take a web screenshot. Updates skip the browser image. |
| [Ideas and prototypes](ideas-and-prototypes.md) | Explorations, plans and requested prototypes wait. Prototype links stop serving files. Design decisions and comparisons with snapshots disappear until you turn Ideas back on. Attached results stay available. The factory pauses the ideas repository's issue traffic. |
| [Run review](accounts-and-usage.md) | No daily or manual review starts. The review page and its suggestions on Home are hidden. Draft tickets already filed stay in the ticket list. |

On **Home → Bench**, you can browse projects and create tickets with all four switches off.
Turn on **Ideas and prototypes** to see **Ideation** beside **Project** above the entry field.
Choose **Ideation** to draft a thought. It keeps the project you have open, or you can pick
another, or none. Select a sketch to see the
latest update, reply to the agent or answer a question on its card. Scroll inside the card
to read a long update. On a phone, swipe sideways to move between sketches.
Choose **Try prototype** to review the current revision
and send settings with your answer. **Open idea** shows the full history.
An idea's page shows its status and a three-dots sheet of actions at the top right, as a ticket's page does.

On **Ideas**, [filter by status and project](tickets.md#filtering-and-selecting-work) and choose
**Select** to shelve or resume several ideas together. Shelving pauses exploration and
reminders. Resuming can start agents again. Open one idea to add instructions as you resume it.

Open a prototype from its idea round or ticket question. Both pages also open revisions
from a comment or **All prototypes**. These views and **Open in a new tab** use the same
protocol, host and port as the Console in your browser. If you run Foreman behind a
reverse proxy, forward `/previews/` to Foreman on that same public address.

If you turn off **Ideas and prototypes** while writing an idea, the draft card keeps your
words in that tab. Choose **Use as ticket** to continue with them, or turn the module back
on to keep exploring. Switching the module off never submits your text.

A custom build can leave a built-in out. Settings lists only the modules the Engine includes.
A missing module cannot start work, even if its last saved switch was on. Its tickets and
pending deliveries wait for a build that includes it again. The Console shows a feature
only when both the Console and the Engine include it and its switch is on.

Actions that belong to a module, such as the Ideas pages' Reply or Shelve, confirm themselves in
the same green box as the core pages do. A module only passes its words to the Console's shared
request helper. On an idea's page, **Reply** on a round also puts the cursor in its reply box.

The Engine looks up an agent, code host, ticket source or notification channel by name.
One GitHub App connection provides two roles. The code host handles branches, pull requests
and checks. It supplies the failed check's log even when no test is named. Foreman saves
the check details as it watches them, so a cancelled watch retains the last observation.
For an empty list the module also reads the main branch's protection and looks for check
suites on the change and on main. If those reads fail, the change waits in Checks.
GitHub also says whether each check was given a runner, and what it said about one that was not
started. The ticket source reads and updates issues, assignees, comments and labels. You can switch
off issue sync for a repository and still ship changes there from Console tickets.

The GitHub module lists the repositories the App can reach, uploads evidence and verifies
incoming notifications. A notification asks Foreman to check the current state. The Engine
still enforces branch restrictions, the safety floor and approval. When the Engine requests
a merge, GitHub checks that the pull request still points to the commit Foreman checked.

Open the cog beside an enabled module to change its settings. The cog opens a dialog
over the module list. Closing it returns you to the same place.

A number beside the cog counts what you have set up inside the module: a provider's accounts,
GitHub connections, connected machines or devices that receive web push. A module with
nothing set up shows no number.

Hover over a row action or focus it with the keyboard to see its name. The pulse checks a
connection or account. The pencil edits a machine. The trash icon asks for confirmation
before removing an item, including a device registered for Web push.

| Group | What you can configure |
| --- | --- |
| Agent providers | Choose Claude Code or Codex to manage its accounts. Use **Model routing** to set models and provider order by difficulty or turn [automatic assessment](sessions.md#automatic-difficulty) on or off. |
| Code and tickets | Connect the GitHub App. Under **Advanced**, list owners, choose your login when several are trusted and set an optional upload token. |
| Execution and evidence | Add and check machines, set the job time limit or change the evidence browser's memory limit. |
| Discovery and improvement | Choose the repository for ideas and prototypes, or set the daily review time and model. |
| Notifications | Choose your devices and send them a test push. Enable **Verification is on hold in Checks** to hear when you can retry a change. Turn **Foreman updated** on or off for successful manual and automatic updates, independently of other notifications. The Console keeps no list of past notifications. |

**Built in** marks providers that stay available. A temporarily disabled switch explains
which work must finish first. External [webhooks and API tokens](integrations.md) are optional.
Find them under **Settings → Integrations**.

## What you set up

Change one switch at a time. The change saves immediately. To resume, turn the module on and
check its requirements. Enabling Run review makes the feature available. Its daily schedule
has a separate switch and starts off on a new install.

With **Connected machines** on, you can [add the factory’s key](../guides/add-a-machine.md)
by hand or use a password once over HTTPS. Confirm the machine’s fingerprint first.

Turning off **Connected machines** cancels pending [Windows quick setup](../guides/add-a-machine.md#windows-quick-setup)
commands. Get a fresh command after turning the module back on. Saved machines keep their
project access. Turning the module off leaves the installed public key on the machine
and leaves OpenSSH and its firewall rule on the PC.

On a Mac, the first [desktop screenshot check](../guides/add-a-machine.md) installs
Foreman Desktop. Turning off Connected machines leaves the app and its Screen Recording
permission in place. You can revoke that permission in System Settings on the Mac.

## What can go wrong

A running job or agent turn may need to finish first. Settings explains what is keeping a switch on.
After re-enabling a module, queued work can start again. Pause the queue first to check the list.

After an update that skipped the browser image, turning it on can show a missing image.
For a source install, use the build command shown in Settings from the matching checkout.
For a published install, run `docker pull` with the exact image name shown in Settings.
The Engine checks again within a minute. A missing browser does not block a ticket.
