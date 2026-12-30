---
title: Sessions
terms:
  - Agent
  - Adapter
  - Pick
  - Session
  - Workbench
  - Turn
  - Slot
  - Working copy
  - Guide
covers:
  - engine/factory/sessions.py
  - engine/factory/variables.py
  - engine/factory/gate.py
  - engine/factory/workbench.py
  - engine/factory/picks.py
  - engine/factory/routing.py
  - engine/factory/classification.py
  - console/src/pages/model-routing.tsx
  - console/src/components/model-label.tsx
  - console/src/components/pick.tsx
  - console/src/lib/picks.ts
  - console/src/components/routing-explanation.tsx
  - engine/factory/guide.py
  - engine/factory/prompts/guide.md
  - deploy/workbench.Dockerfile
---

# Sessions

## What it is

A **session** holds the work on one ticket across as many turns as it takes. It works
apart from every other session.

While the session waits, the factory can test its commit against the latest main branch
without changing the session’s branch. If they conflict, the same session gets the file names
and a turn to resolve them. The new commit goes through checks again.

- An **agent** is a coding-agent program the factory can drive. Two are built in: Claude Code and
  Codex.
- An **adapter** is the part of the Engine that drives one agent program and reports what it does:
  a turn started, a tool was used, the agent said something, a usage limit was reached, the turn
  ended.
- A **pick** is an agent, a model and a reasoning level, chosen together. You can set an exact
  pick on a ticket or let Foreman choose one by difficulty.
- A **turn** is one stretch of a session's work, from a message it is given to the point it stops.
- A **working copy** is the session's own copy of one repository's code: the repository its
  ticket works in. No other session can see it.
- The **workbench** is the image a session's container is started from, unless its repository
  has an image of its own. It holds only what the factory needs to run a session, and nothing
  for any project.
- A **slot** is permission for one session to be working right now. A session that is waiting
  holds none.
- The **guide** is what every session is told about the `factory` command: each thing the factory
  offers an agent, and when it is worth using.

## Why it exists

An agent runs commands you never see. So it must be shut away from everything it does not need.

Each session runs in a container of its own. The container holds that session's working copy and
the folder of the one account it runs on. It holds nothing else of the factory: not the store,
not the push gate, not another session's work, not another account.

Slots keep the server from being overrun, and they count only real work. A session that waits
holds no slot, so one waiting ticket never blocks the others.

## How it works

1. **A ticket is up next and a slot is free.** The Engine gives the slot to a session that was
   already going, if one can carry on: one you answered, one whose checks failed, one whose
   change conflicts with the main branch, one whose account's usage limit has reset. Otherwise it takes a ticket: priority tickets first, then the
   oldest. A ticket whose agent has no account free right now is passed over, not waited on.
2. **The Engine chooses a provider and account.** For a new implementation ticket on
   [Automatic](#automatic-difficulty), it first assesses the work. It then applies the [routing mode](#model-routing)
   for that difficulty. A provider needs a working runtime and a
   checked account free of holds.
   Accounts that list the requested model and reasoning come first, then accounts with no model
   list. Within each group the account used longest ago goes first. If no provider qualifies,
   the ticket waits and explains why. Foreman keeps the same difficulty while it waits.
3. **The Engine starts the session's container** from the workbench, or from the repository's
   own image where the repository has a setup script. That image is built first when it is not
   there, and the session waits for it, holding no slot. Either way the container runs as a user
   that is not root, with no privileges and no Docker socket, on a network of its own. It
   reaches the Engine and the internet. It cannot reach another session.
4. **The working copy is made**: a clone of the ticket's repository, whose only remote is the
   push gate. The session's branch is named after the ticket, such as
   `factory/12-add-opening-hours`. An idea of a project is explored in a copy of its repository,
   which is put back at the newest main branch at every round that follows your reply; an idea
   with no project, in a copy of the ideas repository. Neither may push.
5. **The first turn starts.** The agent is given its instructions, the ticket, the guide, and the
   facts of this session: its ticket, its project and the one repository it works in, the
   project's other repositories, and the connected machines open to the project. It can read
   those facts again at any time with `factory help`.
6. **The agent reads the repository's own instructions for agents**, and follows them: its agents
   file first (`AGENTS.md` or `CLAUDE.md`), its README second. They say how to set up the working
   copy and how to run the repository's checks. The factory names no command for either, and
   reads no file of the repository for it. A ticket that cannot be done without a change in a
   second repository is not built: the agent says so and asks you.
7. **The agent works**, and tells the factory things with the `factory` command.
   [The `factory` command](../reference/commands.md) lists every command.
8. **The turn ends**, and how it ended decides what happens next:
   - The agent asked you a question: the ticket needs you. Your answer starts the next turn.
   - The agent reported the work done and its change is open: the ticket moves to checks.
   - The agent reported a [follow-up](tickets.md#after-a-ticket-is-done) done and it needed no change:
     the ticket is done again.
   - The agent ended its turn with neither a report nor a question: the factory reminds it once,
     in the same session, to end with one. If its next turn ends the same way, the session
     stops, and the ticket needs you. Its comment quotes the agent's last message, and Start
     tries again. If a session on this ticket already stopped that way, the factory starts
     no other one: the ticket waits on you, with the agent's last message, and your reply
     carries on that same session. Or you close the ticket.
   - Anything else: the session stopped. The ticket needs you and says why. Start tries again.
   An agent that wants a picture of the web pages it is serving asks for one, and the Engine
   starts a browser beside the session for it. [Evidence](evidence.md) says how. Pictures you pasted
   into the ticket or a comment are listed by `factory ticket show`, and `factory ticket picture`
   saves one in the working copy for the agent to look at.
   On a shipping ticket, `factory help` reminds the agent to check the revision and refresh
   the private review after each push. The same reminder accompanies a failed check.
   A resumed agent can use `factory evidence list` to recover attachment IDs and capture
   details on its own ticket. Only a Before from the current round can serve as a baseline.
   With `factory evidence list --review` it can also see which results match the revision
   under review. `factory evidence reuse` records why a clean result still applies to a
   particular later commit in this round. A new revision needs its own explanation.
   With Ideas on, the same review lists available designs. The agent can use
   `factory evidence design` to [link a snapshot](evidence.md#review-the-design) to an After
   picture. Only you can confirm or clear the agreement.
   Use `factory criteria list` to recover [assessments](evidence.md#assessments) and the
   current target. A session can propose and assess items only on its own ticket.
   Reporting an assessment leaves the turn running. The agent can include a private
   [evidence scope](evidence.md#evidence-gaps) and explanation with its report. A new
   revision needs its own declaration. Older agents can still send just the report text.
   For a [follow-up filed as a new ticket](tickets.md#after-a-ticket-is-done), `factory ticket show`
   quotes the earlier request, completion criteria and discussion, including the final report,
   as background before the current request. The new session has its own thread and branch.
9. **While it waits, the session holds no slot.** It waits on you, on its checks, on a
   [connected machine's](connected-machines.md) turn, or on its repository's image being built.
   With the same account, the next turn can reuse the container.
10. **The session ends** when its ticket is done or closed. Its container is removed within a
    minute. The working copy stays in the factory's data until the cleanup removes it, a week
    after the session ended unless you change that:
    [Update and back up](../guides/update-and-back-up.md#clean-up).

Each turn gets a fresh key. With it the session can use the `factory` command and the push gate
for as long as the turn runs. The key stops working when the turn ends.

### Project environment variables

At the start of each turn, Claude Code or Codex and the commands it runs receive the
[variables you set for the project](../guides/project-variables.md). This applies to tickets
and plans in any of its repositories. The first message and `factory help` list only the names.
A replacement or removal takes effect on the next turn. It leaves the current turn and the
session’s container alone.

Other projects, ideas (even ideas for this project) and run reviews get neither names nor
values. Foreman does not pass these variables to setup script builds, jobs on connected
machines or the evidence browser.

### Model routing

In **Model routing**, select **+ Add** beside a difficulty. The picker
opens beside the button on desktop and as a bottom sheet on phones. Choose a provider,
model and reasoning level, then select **Add provider**. You can use the provider’s defaults.
Each provider appears once per difficulty.

The picker lists only providers that have an account, here and on a ticket. A provider
you add later appears once its account is saved. A provider that loses its last account
stays in the order with a **No account** note until you remove it, and Foreman skips it.

Use the arrows to change the order. Select a model to edit it. **×** removes the provider
from the order but keeps its model and reasoning for tickets restricted to that provider.
To restore it, select **+ Add** and choose the provider again. To forget its settings
entirely, select **Clear mapping** in the picker.

The orange Claude mark and monochrome ChatGPT mark identify Claude Code and Codex.
The model name and reasoning follow the mark. A chevron means you can change the choice.
Hover over the label for the full model identifier.

Choose a mode separately for each difficulty. **Saved order** is the default, including after
an upgrade. It uses the first eligible provider in the list. A difficulty with no providers
shows no mode. Its saved mode returns when you add a provider.

**Most allowance left** compares the [subscription readings](accounts-and-usage.md#remaining-allowance)
for the accounts that would run the work. Each provider keeps its own model and reasoning.
Foreman looks at the lower of the five-hour and weekly percentages left for each account
and chooses the provider with the highest result. For example, Claude Code with 80% left
for five hours and 12% for the week scores 12%. Codex with 45% and 60% scores 45%, so Codex
gets the new conversation. These percentages compare how much of each plan remains. They
cannot tell you how many tickets each plan can finish.

Ties follow the saved order. If any eligible provider uses different windows or lacks
either reading, Foreman uses saved order for the whole choice. The ticket explains why. A later change in allowance
does not move a conversation or rewrite the decision recorded in Activity.

You can put Claude Code first for Hard and Codex first for Normal. If Claude Code is
on hold when a new Hard ticket starts, Foreman tries the next Hard provider using its Hard
model and reasoning. It never moves that ticket to Normal to find an available account.

| Ticket choice | How Foreman decides |
| --- | --- |
| Automatic | Assess each implementation ticket for Simple, Normal or Hard. Exploration, planning and Run Review use Hard. A saved Run Review pick takes precedence for a review. |
| Simple, Normal, Hard or Premium | Skip assessment and use that difficulty’s routing mode. Restrict it to a provider to wait for that provider alone. Only you can select Premium. |
| Exact model | Use the chosen provider, model and reasoning directly. |

The first checked provider fills Simple, Normal and Hard. Upgrading copies the previous
pick into those three routes. If you used Any agent, they start with the checked providers.
Premium starts empty. Adding another account leaves your saved orders alone.

### Automatic difficulty

**Assess ticket difficulty** is on by default in **Model routing**.
It covers implementation tickets from the Console, API and synced issues, including work
from a plan or a run review. Foreman waits until the ticket can start, including checking
dependencies and issue assignment. Viewing a ticket or saving a draft never triggers a call.

| Difficulty | Example |
| --- | --- |
| Simple | Add a README section explaining the project and ask before committing. |
| Normal | Fix a bounded bug with a clear way to check the result. |
| Hard | Redesign authentication, even if the ticket also asks for a README edit. |

Foreman sends a single request to the first eligible account in your
**Simple** order, even when Simple work uses **Most allowance left**. The assessment uses
that provider’s Simple model and reasoning. This can use your
provider allowance **even when a different provider does the work**. The request includes
up to 6,000 characters each from the title, what you want, what done looks like and
your follow-up request, if any.
The model has no tools, working copy, session key or connected machines. It can only
suggest a category. Your provider orders, permissions and approval rules still apply.

Claude Code can assess tickets with a subscription or API key. Codex needs an API key and
a specific model selected for Simple. Foreman skips Codex subscriptions for assessment
because it cannot disable every tool with that sign-in. You can still use a subscription
for the work itself. The development fake agent skips assessment.

If you turn assessment off, leave Simple empty or have no eligible account, Foreman uses
**Normal** for work from a completed plan in the same project and **Hard** for other
implementation. The same rule applies if the call fails, returns an invalid answer or
takes more than 15 seconds. Restarting during a call also uses this rule to avoid a
second charge. The ticket explains the decision. If the chosen difficulty
has no available provider, the ticket waits for one at that difficulty.

The ticket shows when assessment is pending or underway, then shows the reason and
the model chosen for the work. Foreman keeps the decision across waits, restarts and
replies. Editing the work before it starts or opening a new follow-up round lets Foreman
assess the changed request. Each turn keeps its own explanation in **Activity**, even if
you change the order later.

The [routing report](accounts-and-usage.md#routing-report) groups each implementation
ticket by its starting difficulty. Switching models or opening a follow-up round keeps
the ticket in its original group.

### Changing models between turns

Select **Exact model** on the ticket, choose a provider, and search by name or version.
Select **Show more** to see the full list. Search includes models outside the short list.
The second column shows the selected model’s reasoning options. **From checked accounts**
means Foreman found a model list saved by the provider’s program. **Suggested models** are
built into Foreman and may differ from what your account offers. To read an account’s list
again, [check the account](../guides/sign-in-an-agent-account.md). Existing choices such as
`opus` still work. Codex also accepts a custom model name. Favourites and remembered
reasoning choices stay in this browser.

A conversation keeps its provider and account across ordinary replies and temporary holds.
Changes you request take effect on the next turn. Choose **Automatic** to clear an override.

For example, if Claude asks a question, you can switch to Codex before answering. Your reply
starts the next turn on the same branch with the same files. The new agent gets the ticket,
the previous agent's latest comment and your answer. It starts its own conversation. On an idea,
`factory ticket show` also gives it the newest brief and every decision with your answer, so
nothing settled is lost. If no checked account is available for that agent, the ticket waits.

Activity groups events by turn and keeps each turn’s provider, model and reasoning level.
**Reported** means the agent program identified the value. **Requested** shows what you
asked for when the program omitted a value or reported a different one. Changing the next
turn leaves this history intact.

Activity highlights failed tools and sessions and shows any error the agent reported.
For the run review, Foreman pairs a local test command's start and finish in the same turn.
It recognizes common runners such as pytest, pnpm test and node --test. The report lists
the runner and elapsed seconds, including failed tests. Custom scripts may go unrecognized.
A missing finish leaves the duration unknown.
Messages and successful steps appear without a tick. A spinner means a tool is still
running in the current turn. If the turn ends without a matching result, a question mark
shows that the outcome is unknown. Activity follows new events until you scroll up.
Scroll back to the bottom to resume following.

### What the workbench holds, and what it does not

The workbench holds only what the factory needs to run a session:

- git;
- the agent programs;
- the `factory` command;
- Node 24 and Python 3.12, because the agent programs and the `factory` command run on them.

It holds nothing for any project, and it is not a development environment. The tools that come
with Node or Python, such as their package installers, and the few small programs the image's
own build uses, are there as a side effect, not a promise.

A repository whose tests need other tools gets them from a setup script of its own: one file of
the repository, which you choose. The factory runs it once, as root, and builds the repository's
own image from the workbench and the script. Sessions of that repository start from that image,
and still run as a user that is not root.
[Setup scripts and repository images](setup-scripts.md) says how.

A repository with no setup script has the workbench and nothing more. Its agent is told what to
do when a tool is missing: not to try to become root, to say on the ticket which command it could
not run and which tool that lacked, and to carry on with the rest of the work. The change's
checks run on the code host, not in the session, and they still decide pass or fail.

What the repository's instructions tell an agent to run for setup is not the setup script. The
agent runs those commands itself, in each session, as a user that is not root: they install the
repository's own packages. The setup script installs tools, once, for every session.

### Kinds and limits

A session's kind follows its ticket's: a ticket to ship, an idea to explore, a plan to write, or
a run review. Each kind gets its own instructions, and some commands are closed to some kinds.

Limits that end or hold a turn:

- **Time.** A turn is stopped after two hours. You can change that. Time spent waiting for a
  connected machine does not count.
- **A usage limit.** The account is held until the limit resets, and the session carries on then.
  When the agent program gives no reset time, the account is tried again after half an hour.
- **A restart of the Engine.** A session that was working has its turn cut off. It carries on by
  itself, however often that happens, and is told to check what took effect before repeating a
  step. Nobody has to press Start. One whose first turn had not begun starts it again from the
  beginning, and words the agent had not yet been given, such as your answer, still reach it. The
  turn that was cut off keeps the tokens it had used up to the restart. Its cost in money is lost,
  because Claude Code reports that only at the end of a turn, and the run review counts it as cut
  off by a restart, not as not reported. Only a session cut off five turns in a row, with no turn
  ending any other way between, is stopped instead, in case it is what stops the Engine. A session
  that was waiting keeps its container and carries on in it. An update of the factory is such a restart,
  also one that goes back to the old version: [Update and back up](../guides/update-and-back-up.md).
  When the Engine starts it removes the containers that no session needs any more. It never
  removes the helper container of an update, nor the old Engine's container that an update keeps
  until the new version answers.

## What you set up

An agent can check which commands are available with `factory help`. Turning off a
[module](modules.md) removes its commands from that list, even during a session. The same applies when the
Engine was built without that module. The command installed in a workbench can still list
its flags, but the Engine accepts only the commands it provides.

These optional settings are in Settings under General, Limits and Model routing.
[Settings](../reference/settings.md) lists each one:

- **Slots:** how many agent sessions may be working at the same time. A session that is waiting
  on you, on its checks or on a connected machine holds no slot. One, unless you change it.
- **Model routing** sets the routing mode, provider order, model and reasoning for each difficulty.
- **Minutes a turn may run.**
- **Limits on each session's container:** memory, processors and processes. Memory and processors
  are not limited unless you say so, because a limit set too low makes real builds fail.
- **Pause the queue:** no new work starts. Sessions already going carry on. While the queue is paused, every page of
  the Console, the Bench included, shows an amber bar at the top and an amber outline around the window. The bar has a
  Resume button that turns the queue back on.

You cannot add tools to the workbench. A repository that needs more gets a setup script:
[Prepare a repository](../guides/prepare-a-repository.md).
[What the workbench holds](#what-the-workbench-holds-and-what-it-does-not) says what a session
has.

## What can go wrong

- **An agent says it could not run a command.** The repository's tests need a tool that its
  session does not have. The agent names the command on the ticket. Give the repository a setup
  script that installs the tool, or add the tool to the one it has:
  [Prepare a repository](../guides/prepare-a-repository.md).
- **A ticket says it ran without its repository's tools.** The repository's image could not be
  built, so the session ran on the last image that built, or on the workbench. The ticket says
  which, and the repository's row under Settings, Projects shows the build's last lines.
- **Agent sessions cannot run.** The Engine has no Docker socket, may not use the one it has, or
  Docker is too old. No real agent's session starts, and nothing falls back to another way.
  Settings explains why in one sentence, with what to do, and a ticket that would have started waits
  and says the same. See [Install on a Linux server](../guides/install.md).
- **A process is killed for using too much memory**, when you set a memory limit. If it was a
  command the agent ran, the agent sees it fail and carries on. If it was the agent program
  itself, the session stops, and the ticket says that a process was killed and what the limit is.
- **Work in a session runs slowly**, when you set a processor limit. Nothing is ended.
- **About thirty sessions can be alive at once.** Each has a network of its own, and Docker's
  default stock of network addresses allows about thirty. More needs Docker's
  `default-address-pools` made larger. See
  [Docker's documentation](https://docs.docker.com/reference/cli/dockerd/).
- **A changed limit, a new workbench image, or a new image of its repository replaces a
  session's container at its next turn.** What the agent had installed in its home folder goes
  with it. The working copy stays.
- **An update of the factory ends a running turn.** The session is picked up again once. The
  Console says how many sessions are working before you confirm an update there.
- **A session can still reach the server's own addresses** and whatever else is on the server's
  network. A container is not a firewall.
- **A working copy with work that was never pushed stays for good.** The cleanup removes a
  working copy only when every commit in it is on the code host. One that holds a commit that
  never got there is kept, and the cleanup's report names it.
- **What has been run for real.** A real Claude Code session has shipped a ticket, before each
  session had a container of its own. No real agent's turn has run inside a session's container
  yet, and Codex has never been run with a real account.
