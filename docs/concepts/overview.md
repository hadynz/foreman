---
title: How a ticket becomes a merged change
terms:
  - Factory
  - Owner
  - Engine
  - Console
  - Store
  - Project
  - Code host
  - Connection
  - Change
  - Checks
  - Build
  - After the merge
  - Hint
covers:
  - console/src/bench/attention.ts
  - console/src/bench/bench.tsx
  - console/src/bench/card.tsx
  - console/src/bench/stack.tsx
  - console/src/bench/decisions.tsx
  - console/src/bench/navigation.ts
  - console/src/bench/draw.ts
  - console/src/bench/factory.tsx
  - console/src/bench/layout.ts
  - console/src/bench/line.ts
  - console/src/bench/line-draw.ts
  - console/src/bench/line-labels.ts
  - console/src/bench/line-layout.ts
  - console/src/bench/line-motion.ts
  - console/src/bench/line-tools.tsx
  - console/src/lib/board.ts
  - console/src/bench/stage.tsx
  - console/src/bench/use-attention.ts
  - console/src/pages/home.tsx
  - console/src/components/board.tsx
  - console/src/components/shell.tsx
  - console/src/bench/mark.ts
  - console/src/bench/bench.css
  - engine/factory/modules/github/api.py
  - engine/factory/engine.py
  - engine/factory/delivery.py
  - engine/factory/verification.py
  - engine/factory/check_failures.py
  - engine/factory/after_merge.py
  - engine/factory/builds.py
  - engine/factory/stream.py
---

# How a ticket becomes a merged change

## What it is

A **factory** is one install of Foreman. You are its **owner**: you say what you want, and you
judge the result. You never read the code. AI coding agents do the work.

You write a ticket. An agent works on it, shows evidence of what it did, and opens a change. The
factory watches the change's checks and merges it when they pass, or waits for your approval.

The agent can also [assess each criterion](evidence.md#assessments) privately. Changes to
that list or its reports tell the Console to refresh the ticket. The ticket also refreshes
when you confirm or clear an agreed design, or the agent links a picture to a prototype.
The Console refreshes [evidence gaps](evidence.md#evidence-gaps) when the agent
reports the scope, supplies evidence or assesses a criterion. A gap can remain beside
passing checks. These updates leave the checks, approval and merge decision unchanged.

The parts:

- The **Engine** is the one long-running program. It decides what to work on, runs agent
  sessions, holds the gates, and keeps the record.
- The **Console** is the Engine's web page for you: setup, tickets, what needs you, health.
- The **store** is the Engine's own database. It is one file, and it holds what the factory is
  doing.
- A **project** is what the factory works on: one or more repositories. A project is made when
  you add a repository, and is named after it. Its repositories share the
  [environment variables](../guides/project-variables.md) you give their agents.
- A **code host** is where a repository's code, changes and checks live. Today that is GitHub.
- A **connection** gives the factory access to a code host, a ticket source or both.
  One GitHub App connection provides both roles.
- A **change** is a pull request on a code host.
- **Checks** are the automatic tests a change must pass before it can merge.

```mermaid
flowchart TD
    owner(["You, the owner"])
    source["Ticket source: the Console, or GitHub Issues"]
    host["Code host: GitHub"]
    after["The repository's own pipelines, on its main branch"]

    subgraph server ["Your server"]
        engine["Engine: queue, slots, gates, store, Console"]
        gate["Push gate"]
        subgraph box ["A session's container"]
            agent["Agent, in its own working copy"]
        end
    end

    owner -->|"1: writes a ticket and starts it"| source
    source -->|"2: the ticket is queued"| engine
    engine -->|"3: starts a session when a slot is free"| agent
    agent -->|"4: asks, reports, attaches evidence"| engine
    agent -->|"5: pushes its own branch"| gate
    gate -->|"6: the Engine sends the branch on and opens the change"| host
    host -->|"7: the checks' results"| engine
    engine -->|"8: merges, or waits for your approval"| host
    owner -->|"answers and approves, in the Console"| engine
    host -->|"9: the merge makes a commit on the main branch"| after
    after -.->|"10: watched, never started"| engine
```

## Why it exists

An agent that holds your credentials can merge anything and push anywhere. Rules that tell it not
to are only words. Here the agent holds no credential at all. Everything that reaches your code
host goes through the Engine, and the Engine decides what merges.

Each fact has one writer. What you want lives on the ticket. What the factory is doing lives in
the store. The code and its checks live on the code host. Nothing is kept in two places that can
drift apart.

## How it works

1. **You write a ticket** in the Console, or as an issue on GitHub. It says what you want and what
   done looks like. [Tickets and their states](tickets.md) has the details.
2. **You start it.** Press Start in the Console, or assign the issue to yourself and add
   `ready` on GitHub. Only the sole assignee’s factory starts work.
3. **The Engine starts a session** when a slot is free. A session is one agent working on one
   ticket, in a container of its own, with its own copy of one repository's code.
   [Sessions](sessions.md) has the details. Until then the ticket is **Up next**, and says
   [why it waits](tickets.md#why-a-ticket-waits-in-up-next).
4. **The agent works.** It talks to the factory only with the `factory` command. It can ask you a
   question, which makes the ticket wait for you. It attaches evidence of what it did. It can look at
   the pictures you pasted into the ticket.
5. **The agent pushes its branch** to the push gate. The gate lets through only that one branch.
   The Engine sends it on to the code host with a credential the agent never holds.
   Branch names for issue tickets include a factory identifier so a handoff starts on a separate branch.
6. **The agent opens the change** and reports its work done. The session stops working and holds
   no slot. The change is linked to the evidence already attached in this round. A push leaves
   the reported capture versions intact. The ticket refreshes the version labels when the
   revision changes or the agent explains reuse. An update from main also ends reuse for
   the previous revision. When the ticket has a GitHub issue, Foreman adds a closing link such as
   `Closes #251` to the pull request and keeps it when the evidence changes.
7. **The Engine watches the change's checks**, every twenty seconds.
   - Home refreshes when a check or trial starts, even while the ticket stays in Checks.
     A job on a previous commit cannot light up the current one.
   - Checks still running: it keeps waiting. After an hour it asks you.
   - No results yet? Foreman checks both revisions for workflow files, looks for previous checks
     in this repository and asks the host about branch protection and check suites. Only a
     confirmed absence lets the change proceed. A missing result, an unreadable reply or a result
     for another commit keeps it in Checks. After 12 inconclusive reads Foreman tells you once
     and holds the change in **Checks**. The session keeps its place without taking a slot.
     Open **Needs you** and choose **Retry verification** on the ticket when the host can
     answer again. Each retry allows up to 12 more inconclusive reads. Foreman still watches
     for someone closing, replacing or merging the change while it waits.
   - A check failed: the session is woken with what failed. It is told the failing tests by name
     and what they printed, read from the check's log on the code host and cut to a few thousand
     characters, so it can tell a failure of its own from one that has nothing to do with its
     change. If the log names no failing test, the agent and the run report get the first error
     and the last 20 lines, including anything printed after the test summary. Where the code host
     does not give the log, the agent is told only which check failed. This happens three times
     at most. Then the ticket waits for you, with the failing tests named. Only a new commit's
     failure counts: if the agent reports done again without a new commit, the same failed checks
     are not sent back to it a second time, and the ticket waits for you.
     The repair instructions remind the agent to [review its evidence](evidence.md#what-the-shipping-agent-reports)
     on the new commit before reporting done again.
   - The checks never started: every failed check ended within seconds and was given no runner, or
     the code host said it was not started, such as for a spending limit. The change is not at
     fault, so the agent is not sent back and no round is counted. The ticket waits for you, with
     the code host's reason, and you press Start once the checks can run again. Meanwhile the
     repository's tickets that are up next wait too, each marked **Repository on hold** (see
     [why a ticket waits in Up next](tickets.md#why-a-ticket-waits-in-up-next)). They start once a check of
     that repository is given a runner again, or once you press Start on the ticket that waits.
   - All passed: go to the next step.
8. **The Engine merges the change**, unless the ticket is marked for approval or the change
   touches the safety floor. Then the ticket waits for you. You approve one exact commit, the one
   you saw, and that commit is merged. [The safety model](safety.md) has the details. A change
   that touches a repository's setup script comes to you with a trial build of that script:
   [Setup scripts and repository images](setup-scripts.md).
   - The code host may refuse the merge because the main branch moved on while the change
     waited. The factory then finds out which of three things happened, and the ticket says so.
   - The change only fell behind: the factory merges the main branch into it and checks it again.
     If your approval is required, you review the new commit before it merges.
   - The change conflicts with the main branch: its own session is woken with the files in
     conflict, settles them and reports done again.
   - Neither: the code host's own rules held it, and the ticket waits for you.
   - After three of these for one change, the ticket waits for you. The run report counts them,
     and lists each time the factory could not merge a change and asked you, with its reason.
9. **The ticket is done.** GitHub can close the linked issue on merge. If it is still open,
   Foreman closes it. If someone else merged the change while Foreman waited for checks or
   approval, the ticket records who merged it and warns you about any approval they bypassed.
   Closing the pull request without merging it stops the session. The branch stays on the host.
   The ticket and run report name the person or app that closed the change when GitHub identifies them.
10. **The factory watches what runs after the merge**, and the ticket says how it ended. See
    [After the merge](#after-the-merge), below.

The Console follows this path in two lists:

- **Builds** is one list of every run of a repository's checks on one commit of a change, and
  every job on a connected machine. Each is a **build**: waiting, running, done, failed or
  cancelled. The [Connected machines module](modules.md) supplies this page. The Engine keeps
  watching checks when the page is unavailable and ends the watch if you close the ticket.
- What ran after each merge, newest first, with its ticket, its project and its repository. The
  list can be narrowed to one project, one repository or one outcome.

An open page of the Console updates by itself. The Engine sends the page a **hint**: a short
message that names what changed. The page then loads that part again. A hint never carries the
change itself.

By default, the Engine checks for a newer version every 15 minutes. Select **Update available**
in the sidebar or phone menu to open **Settings → About**. You can update manually or turn
on automatic installs, which wait until no sessions are working.
[Update and back up](../guides/update-and-back-up.md) says how to update.

### Finding your way around the Console

On a phone, open the menu at the top left. A shadow separates the menu from the strip of
your page on the right. Tap that strip to return to your place. A dot on the menu button
means something needs you or an update is available. On a phone with a home bar, the menu's
buttons, the Bench's entry and the bars at the bottom of sheets sit just above the home bar,
without extra space below them.

On a larger screen the same choices are in the sidebar, and **Search or jump to** finds
any page by name.

- **Home**, **Tickets**, **By stage** and **Ideas** are at the top. The counts beside **Home**
  and **Agents** show how many tickets need you and how many are in progress.
- Under **Factory**, open **Projects** to manage repositories, **Agents** to see who is working,
  or **Model routing** to choose which models to use.
- Expand **Activity & reports** for **Activity**, **Velocity**, **Builds**, **After the merge**,
  **Routing report** and **Run review**. Open [Velocity](accounts-and-usage.md#velocity)
  to compare merged pull requests and agent time across days, weeks, months or years.
- At the bottom right, **New** opens a menu. **New ticket** opens the ticket form.
  **Ideation** opens the new idea form. **Project** opens **Add repositories**.
  Each repository you add becomes a project. Features that are off stay out of the menu.

The gear at the bottom left opens **Settings** over your page. On a phone, use the back arrow
to see all settings again. Close Settings to return to your work. **Sign out** is beside your name.

Under **Appearance**, pick **Light**, **Dark** or **Auto**. Auto follows your device.
The choice applies at once, including on the Bench, and stays in this browser.

While the queue is paused, every page shows a slim amber bar at the top, saying that no new work
starts, and an amber outline round the window. Press **Resume** in the bar to turn the queue back
on. The bar and the outline go away by themselves. The Bench shows them too.

When an action works, the page says so in a green box with a tick, such as **Comment sent.** or
**Ticket closed.** The box stays until you dismiss it, do something else or leave the page. A
refusal is shown as a red error instead. A setting that saves itself says **Saved** in its row.

The Console follows the device's light or dark appearance on every page, the Bench included.
Changing the appearance keeps what you were writing and where you were.

### Seeing your factory on Bench

**Home** is always the Bench: Foreman's avatar, the work in progress, what needs you and the
place to write the next ticket or idea. On a phone the folded F sits beside its name. If the
factory still needs setup, the readiness list comes first.

**By stage** is a page of its own. It lists what needs you, then every ticket in progress in the
phase it is in. Wide screens show columns and phones show a list with section headings.
[Filter and select tickets](tickets.md#filtering-and-selecting-work) in either layout.
**Status** starts with the Bench's **Show** choices for drafts and completions. When all
the active stages are shown, changing whether to include drafts or completions also updates
**Show** on this device. Filtering to just **Working**, for example, leaves the Bench alone.

Choose **Project** at the bottom to see the production line. The first time you open
Bench, tickets and plans from every project share one line. Each package has a stripe
in its project's colour. Hover over a project name below the line or focus it with the
keyboard to highlight its work. Select the name to keep the highlight, then select it
again to clear it. Highlighting keeps the other projects in view and leaves the counts
and the destination for new work alone.

Turn on **Group by project** beside **Show** to compare projects on separate platforms.
Only projects with visible work appear. A platform shows its ticket count, how many
are active and how many requests need you. Select it to enter that project's line.
Select the project name to go back. The Console remembers grouping on this device.
Changing it keeps an open card and any unsent reply. The project filter on By stage stays
separate. With only one project, Bench goes straight to its line.

Choose **Ideation** while a project's line is open, and the line stays in view: the idea is for
that project, and its review card says so. You can pick another project there, or none.
With only one project, Bench shows its line without opening it, so an idea written there
is for no project until you pick one.

Follow the line clockwise from **Up next** through **Build** and **Checks** to **Done**.
Draft packages have dashed edges. Two or more drafts share a stack at **Up next**,
leaving ready work separate. Completed tickets stack at **Done**. A single draft or
completed ticket opens directly.

**Done** on Bench covers the last 24 hours, starting when a ticket entered Done.
Later updates leave that time unchanged. Tickets drop off the line automatically,
and a project disappears from the overview when it has no other visible work.
Older completions remain available in **By stage** and **Tickets**.

A question can take work aside at Build. A change
that needs approval waits beside the exit from Checks. If a check fails and an agent
starts repairing the change, the package travels back to Build.

The treads move slowly. When a new ticket appears on the line you're watching, its
package rises from the bottom of Bench and lands at the open end of the conveyor.
It follows the belt to its station, even if an agent has already picked it up.
Opening Bench or reconnecting leaves existing work in place.

Packages move when the work changes stage. A shared tool and brief sparks show an
active build. The blue scanner runs when the current commit has a running check or
trial build. A queued check alone leaves it still. If the connection drops, Bench
keeps the last known positions and stops showing live activity.

On a desktop, the line keeps its size even with little work. On wide screens, use the
magnifying glass at the upper right to enlarge the conveyor and its labels by 20%.
Select it again to return to the normal size. The card and entry field stay the same size.

Select a package to read its card. On the main line, only cards with pending
requests stack, and only when **Needs you** has at least two requests.

Select a station name to browse its tickets as a stack on a separate
conveyor. The draft stack opens just drafts. Select **Up next** to
include ready work too. **Search station** matches a ticket number, title or project
across all pages.

A pair of tickets shares the front of the conveyor. For larger groups, select a
ticket or use the arrows on its card to bring it to the front. Closing the
card keeps the conveyor in place. With reduced motion, the selection moves to the
front immediately. The main production line stays fixed while you browse.
If the ticket moves while you are reading, you can follow it to the new station.
The back arrow returns to the line. On a phone, you can select the next station
without opening the text editor.

Change **Drafts** or **Done** under **Show** to update the work and counts immediately.
To start work in an empty project, type what you want to build and choose **Continue**.
You can pick any project when placing the ticket.

Choose **Ideation** to explore sketches independently of a project. Switching between **Ideation**
and **Project** keeps your words.

Choose **Continue** to review your idea or ticket in a draft card. Select the title or
description to edit it in place. **Back** returns to the entry field with your words intact.
You can save for later or start an agent. The same space then shows the saved work, its
latest update and any decision Foreman needs from you.

**Needs you** sits above the entry field. Select a request, an amber ticket or the amber
light on a project to open its card. When several requests are pending, the arrows on
the card step through all of them across the factory, even from inside a project.
Each choice on a ticket has its own place in the queue. You can move between requests
without sending a reply. Your unsent answer stays with its question.
When an agent's question comes with a prototype, its card shows **Try prototype**. Choose it to
open the ticket with that prototype revision already full screen.

On a phone, swipe left for the next card in a stack or right for the previous one.
Drag at least a quarter of the card’s width and release to send it behind the stack. A shorter drag returns
it to the front. Scroll up and down inside a long card to read it. **Maximize card** fills
the screen and keeps it open as you switch cards. **Restore card** returns to the Bench.

An [idea card](ideas-and-prototypes.md#starting-on-bench) shows the latest decision or
finding. You can try its prototype and send feedback directly from the card.

You can answer a question, choose an option or start a suggested draft here. Use **Open ticket**
to check the change and its evidence before approving a merge. Browser Back restores your place.
Close the card to return to where you started. If you opened it from the conveyor,
Bench finds the original ticket even if the window has changed size.

After 12 idle seconds a progress preview closes and Bench returns to your chosen
factory view, either the combined line or the project platforms.
**Pin preview** keeps the card open. Requests for a decision, selected ideas, station searches and active edits
stay open too.

Foreman rests as an F when the factory is quiet. Click the mark to unfold it, or click the
avatar to fold it back. After 30 idle seconds the mark reflects the factory again. Queued
work, builds, checks and requests for you keep Foreman awake. With reduced motion enabled,
the shape changes without animation and the Bench stays where you left it.

### Projects and repositories

No project is made by hand. You add repositories, and each becomes a project named after it. You
can rename it in **Settings → Projects**. Existing projects with several repositories keep them
together. [Connect a repository](../guides/connect-a-repository.md) explains project settings.

| Kept for each project | Kept for each repository |
| --- | --- |
| Its name | Where it is on the code host |
| Its own safety-floor patterns | Whether its issues are a ticket source |
| Which connected machines are open to it | Its changes |
| Its record and its usage | What ran on its main branch after each merge |

All projects share the [model routing](sessions.md#model-routing) settings for each difficulty.
New conversations use the saved provider order unless you choose **Most allowance left**
for that difficulty. On [Automatic](sessions.md#automatic-difficulty), a provider in the Simple order can assess
an implementation ticket before another provider starts the work.

A ticket belongs to a project and works in one repository of it. A ticket that spans repositories
is not built: one piece of work in two repositories is two tickets.
[Tickets and their states](tickets.md) says which repository a ticket works in.

The ideas repository is not a project. See [Ideas and prototypes](ideas-and-prototypes.md).

### After the merge

**After the merge** is what ran on a repository's main branch for the commit a merged change
made, and how it ended. The factory watches it. It never starts, stops or repeats any of it.

The factory puts nothing in front of your users, and it does not know which of a repository's
pipelines does. So it watches everything the code host reports as run for that one commit. On
GitHub that is the commit's check runs: every job of every workflow, and anything else that
reports a check there. There is nothing to set up.

The ticket shows one line about it. While the factory watches, the line says what is running.
Then it gives the outcome:

| Outcome | It means |
| --- | --- |
| Passed | Everything that ran is over, and nothing failed |
| Failed | Everything that ran is over, and something failed. The ticket names each run that failed, with a link where the code host gives one |
| Nothing ran | Nothing was reported for the commit |
| Still running when the factory stopped watching | Something had not ended by then. It is left to run |

A run counts as failed when the code host says that it failed, timed out, was cancelled, could
not start, or waits for someone to act. Any other run that is over counts as passed, a skipped
one included.

A run cancelled because a newer commit reached the main branch is the exception. A pipeline may
cancel its older run there when a newer push arrives: on GitHub, a workflow whose `concurrency`
has `cancel-in-progress`. The newer commit holds the merged code, so the factory looks at the
newer commits on the main branch, nearest first, for a run of the same name that was not
cancelled too. That run replaced the cancelled one, and the cancelled run counts as it does:
running while it runs, passed when it passed, failed when it failed. The ticket names the newer
commit, as in "Engine tests was cancelled for a newer commit, 9802415, which passed it". A
cancelled run that nothing newer replaced, because it was cancelled by hand, by a time limit or
by a restart, failed.

The timing:

- **Nothing reported yet.** The factory waits five minutes after the merge before it says that
  nothing ran.
- **Everything it has seen is over.** It waits three minutes more, with nothing new, before it
  takes the outcome. One pipeline may start another when it ends.
- **It stops watching an hour after the merge.** You can change that with `after_merge_minutes`,
  under Settings, Limits ([Settings](../reference/settings.md)).
- **It reads the code host every thirty seconds.** While incoming notifications arrive, it reads
  every five minutes, and each notification about the repository makes it read at once.
  [The public address](public-address.md) says how they arrive.

What the factory does with what it sees:

- **It tells you once**, the first time it sees a run that failed. That may be while other runs
  are still going.
- **The ticket stays done.** The factory undoes no merge.
- **A merge whose runs failed, or were still running when the factory stopped watching, waits
  under "needs you"** on Home, while it is the newest of its repository. A later merge in the
  same repository takes its place.
- **You can ask the factory to look again**, with "Look again" on the ticket. It reads the code
  host at once and takes what it sees. Use it after you ran something again on the code host.
- **A notification does the same by itself.** For a day after the merge, a notification about the
  repository makes the factory read once more what did not pass.

GitHub's own deployment records are not read.

In development mode the stand-in code host cannot merge, so a ticket is done when its change is
open. The factory watches from that moment. On such a ticket you can say that a stand-in run is
running, has passed or has failed, to see the whole path with no account.

## What you set up

You can [turn off optional modules](modules.md) and still ship a ticket. To tell another
service about changes, see [Outbound events and API tokens](integrations.md).

- One server, with the factory installed: [Install on a Linux server](../guides/install.md).
- An owner, an agent account, a connection to GitHub, and one repository:
  [Set it up for the first time](../guides/first-setup.md).
- Nothing, for what runs after a merge to be watched.

## What can go wrong

- **When the Engine is down, nothing merges by itself.** You can always merge on the code host
  directly. The factory does not notice a change that was merged by hand, so that ticket is never
  marked done.
- **Something failed after a merge.** The factory repeats nothing and undoes no merge. Open the
  run that failed on the code host, and fix it or run it again there. Then press "Look again" on
  the ticket.
- **A pipeline that starts late is not seen.** When nothing was reported in the first five
  minutes, the factory says that nothing ran, and stops watching. Without incoming notifications
  it does not look again by itself. Press "Look again" on the ticket.
- **The factory cannot tell one pipeline from another.** Every run for the commit counts the
  same. A failed run that has nothing to do with reaching your users still makes the outcome
  failed.
- **What ran after a merge cannot be read.** The code host did not answer, or refused. The
  factory tries again after a minute. Until then the ticket's line stays as it was.
- **What has been run for real.** A ticket written in the Console has been taken to an open change
  with a real agent account and a real GitHub repository. Watching what runs after a merge has
  never been run against GitHub: it is tested against a stand-in code host. The pages that update
  by themselves have been run against a real server and never in a browser.
