---
title: Tickets and their states
terms:
  - Ticket
  - Acceptance criterion
  - Ticket source
  - State label
  - Phase
  - Follow-up
  - Notification
covers:
  - console/src/pages/ticket.tsx
  - console/src/components/criteria-review.tsx
  - console/src/lib/use-ticket.ts
  - console/src/pages/tickets.tsx
  - console/src/pages/agents.tsx
  - console/src/components/work-list.tsx
  - console/src/components/work-row.tsx
  - console/src/components/bulk-actions.tsx
  - console/src/modules/ideas/ideas.tsx
  - console/src/bench/composer.tsx
  - console/src/lib/creation.ts
  - engine/factory/modules/github/__init__.py
  - engine/factory/work.py
  - engine/factory/criteria.py
  - engine/factory/owner_pictures.py
  - console/src/components/pictures.tsx
  - engine/factory/check_activity.py
  - engine/factory/drafts.py
  - engine/factory/intake.py
  - engine/factory/connectors/base.py
  - engine/factory/modules/github/issues.py
  - engine/factory/notify.py
---

# Tickets and their states

## What it is

A **ticket** is one unit of work. It says what you want and what done looks like. A ticket holds
the intent: an agent reads it, and nothing else, to know what to build.

Keep test credentials out of tickets and comments, which can become public issues.
[Set a project variable](../guides/project-variables.md) and give the agent its name.

On the ticket page, **The agent's last word** shows its latest comment and when it arrived.
If the agent asks a question, choose **Answer** there. A prototype appears with the question
only when the agent linked one. Your answer stays beside the question until the agent writes again.
The box for your words opens in place of the button that opened it, with **Send answer** and
**Cancel** under it, so the one filled button is the one that sends. **Add a comment**, **Ask for
a change** and **Follow up**'s **Reopen this ticket** open their boxes the same way. While **Start**
or **Approve and merge** is on the card, **Add a comment** and **Ask for a change** are plain
buttons, and so is the box's **Comment**.
Open **Comments** to read the thread, including earlier questions and answers.

When you press **Start**, **Approve and merge** or **Close ticket**, or send an answer, a comment
or a follow-up, a green box in this card says what happened, such as **Ticket started.** or
**Answer sent.** Changing Priority or another option in **Ticket options** says so there too.
Dismiss the box, or it goes when you leave the page.

**Ticket details** shows what you want, what done looks like and the agent for the next turn.
It opens by default for a draft and folds away when you start the ticket. If you open or
close it yourself, this browser remembers your choice for that ticket. The title, state
and actions stay visible either way.

A ticket belongs to a project, and it works in one repository of that project. Its session's
working copy, its branch and its change are of that one repository.

An [idea](ideas-and-prototypes.md) can belong to a project too, but it is not one of the
project's tickets. It is kept out of the project's list of tickets, its counts and its queue, and
it is never made an issue. The idea's own page and the list of ideas show which project it is for.
An idea becomes a ticket only when you choose **Make one ticket** on it: that makes one draft
ticket in the idea's repository, linked to the idea, and starts nothing. Its page says which idea
it came from.

A **ticket source** is a system tickets come from. There are two today:

- **The Console.** You can always write a ticket there.
- **GitHub Issues.** The factory can take tickets from a repository's issues. That is one switch
  for each repository. With it on, every ticket that works in that repository is an issue,
  whichever side it was written on. A pull request can appear in GitHub’s issue feed.
  Foreman skips it when importing tickets.

A ticket is in one state at a time:

| State | It means |
| --- | --- |
| Draft | Written, and not started. Nothing works on it |
| Up next | Queued. It starts when a slot is free and nothing else holds it. It says why it waits, and since when |
| Working | An agent is working on it. While it waits for its repository's image to be built, the ticket says so |
| Needs you | It waits for you: a question, or a session that stopped |
| Checks | Its change is open and Foreman is waiting for the checks. A change that touches the repository's setup script also waits here for its trial build |
| Approval | Its change waits for your approval |
| Done | Its change merged. For an idea: you made a plan or a ticket of it |
| Closed | You closed it without finishing it. For an idea: the answer was all you wanted |
| Shelved | An idea you put aside |

A **phase** is a stage a ticket passed through, recorded at the moment it happened: draft, up
next, working, checks, approval, done. Open **Phases** on the ticket to see the timeline.
Open **Activity** for agent usage and the log of each session. The three dots at the top of
the page also take you straight to these sections.

On the Bench, a ticket in **Checks** can be waiting for a job to start. A running check or
trial build takes precedence. If nothing is running, Foreman shows a failure, including
a cancellation, before any queued work. If all reports are successful or there is no
current report, the ticket stays still. Open it to see individual results.

The timeline, individual checks and runs after a merge use a green tick for success, an amber
spinner for work in progress and a red cross for failure. A clock means waiting. Skipped,
cancelled and unknown results have separate icons. If Foreman has stopped watching a run,
the last report stays visible without a spinner. Failed check phases stay visible even
when the Connected machines module is off.

When a check fails, the ticket goes back to **Working** and its agent is told which tests failed
and what they printed, read from the check's log on the code host. After three failed rounds the
ticket waits for you, and the factory's comment names the failing tests. A failure is sent back
once for each commit: if the agent reports done again without a new commit, the ticket waits for
you instead.

If Foreman cannot verify the result after 12 attempts, **Checks** stays on hold.
Home lists it under **Needs you**. Open **Checks** on the ticket to see the reason,
the last check time and whether main moved since an earlier approval request.
When Foreman lacks either revision, it says what it could read.

Choose **Retry verification** to check the same change again. Only one retry runs at a
time. If the answer is still unknown after another 12 attempts, the change stays on hold.
A retry starts no agent and grants no approval. A confirmed conflict goes back to the
agent for repair. When the change passes, the usual approval rules apply.

When the checks never started, the ticket goes to **Needs you** instead, and its agent is not sent
back. That is when every failed check was given no runner and ended within seconds, or the code
host said it was not started, such as for a spending limit. The factory's comment gives the code
host's reason; press Start once the checks can run again. Until then the repository's tickets that
are **Up next** wait, and each says why. They start by themselves once a check of that repository
is given a runner again, or once you press Start on the ticket that waits.

### Why a ticket waits in Up next

Each ticket in **Up next** says why it has not started yet, and since when, on **By stage**, on its
Bench card and on its page. The reason is one of these:

| It says | It means |
| --- | --- |
| Waiting on T-3 | A ticket it depends on is not done yet |
| All 3 slots busy | It could start, but every slot is taken |
| Repository on hold | Its repository's checks cannot run, so it waits (see above) |
| Another restriction, in a few words | Such as Queue paused, No agent account free, Choosing its agent, or Waiting for the factory to update |
| Ready, not started yet | Nothing the factory knows of holds it: it starts on the factory's next look, within seconds |
| Reason unknown | Nothing was recorded: the factory was not running, or the time is from before it kept reasons |

The factory looks at the queue every few seconds and whenever something happens, and keeps each
reason as a period with a start and an end. A prerequisite is named first; a ticket waits for a
slot only when nothing else holds it. Nothing here changes what starts or when: the queue's rules
are as they were.

**Time in Up next** on the ticket's page splits the ticket's whole time there by reason. Each visit
to Up next is shown on its own, with each period in order and how the visit ended. The periods of a
visit always add up to it, and the visits to the ticket's whole time in Up next, each second counted
once. When the factory restarts while a ticket waits, the period that was going ends where it was
last seen, and the gap until the factory looks again is unknown. Times are on the factory's clock
(the time zone under **Settings → General**), in 12-hour form; lengths are to the minute, rounded so
that the parts still add up. The factory keeps them to the second. A ticket that left Up next
before reasons were kept shows no such section.

## Why it exists

You set things from more than one place: the Console, or GitHub on a phone. The factory also
shows its progress in both places. If both sides could write the same fact, the two copies would
drift apart.

So each fact has one writer:

| Fact | Who writes it | Where it lives |
| --- | --- | --- |
| What you want: the ticket's text, your comments, your labels | You | The ticket source |
| What the factory is doing: the state, the agent's comments | The factory | The store. It is shown on the issue and never read back from there |

## How it works

### Acceptance criteria

An **acceptance criterion** identifies one part of what you want. You can keep writing
**What done looks like** as ordinary text, or leave it empty. Foreman never splits that
text into requirements. The separate, ordered list is optional. On the ticket, choose
**Review wording** to read the original alongside the list. On a phone the original
appears first. If the list is empty, use **Add criterion** to start one.

- Choose **Confirm** to accept a proposed item as written.
- Choose **Correct** and **Save wording** to change one item. Your new words become a
  private clarification. A correction needs a fresh assessment. Find the old wording
  and its result under **Earlier evidence**.
- Choose **Done** to return to the review. Each item saves separately.

The agent can propose an item and [assess it](evidence.md#assessments) straight away.
A proposal stays labelled as such until you confirm or correct it. Confirming the same
words keeps their version and any assessment. A correction keeps the item's ID and
position and starts a new version, even if only the quoted source changes. If an edit
to the ticket or its issue removes a quoted passage, the items relying on that quote
move to history. Other quotes can still stand. Restoring text never revives old claims.

Saving a criterion leaves the ticket, approval choice, issue and comments alone. It
doesn't wake the agent. Use **Ask for a change** on an open change to send the agent back. Reopening the
same ticket keeps its criteria and requires fresh assessments. A linked new ticket
starts with its own empty list and no evidence.

#### Private Console API

Sign in as an owner. Script tokens cannot read or write this list. Use
`GET /api/tickets/{ticket_id}/criteria` to read it. The [response](evidence.md#assessments)
includes the original text, available sources, items in order and history. Send JSON by
POST to that same address or append the suffix below. Use the usual Console request header.

| Operation | Request |
| --- | --- |
| Add at the end | Send `wording`, **source_ref** and **source_words** to the list address. |
| Confirm | Send **criterion_id** and `version` to `/confirm`. |
| Correct | Send the ID and version with all three wording fields to `/correct`. |
| Retire | Send the ID and version to `/retire` to keep the item in history only. |
| Reorder | Send `ids` to `/order`, an array of all current IDs in the new order, each once. |

For **source_ref**, choose `wanted`, **done_when** or `comment:ID` from `sources`. Give
an exact, nonempty quote in **source_words**. Only owner comments on this ticket qualify.
You can also use `clarification` to supply agreed words privately yourself. The wording
can have up to 2,000 characters and the quote up to 20,000. Add and correct return
`id` and `version`. Read the list again if the version has changed.

### Writing and starting a ticket

1. Choose **New → New ticket** in the menu or use **Home** on a larger screen. You can also
   open an issue in the repository.
2. Press Start in the Console. On GitHub, assign the issue to one engineer and add `ready`.
3. The ticket is up next. The queue takes priority tickets first, then the oldest.

A ticket written in the Console, for a repository whose issues are taken, is made an issue there.
It keeps its own key, such as `T-12`, and the Console shows the issue's number beside it. A
ticket that started as an issue has the issue's number as its key, such as `#12`.

### Filtering and selecting work

In **Tickets**, **Ideas** or **By stage**, choose **Status** and **Project** together to narrow
the list. The filters and **Select** share one row at the top of the list, right under the
page's title in **Tickets** and **Ideas**, and the row stays in view as you scroll. Choose
several projects or statuses to include any of them. **No project** finds ideas you saved
without choosing a project. With issue sync on, **Tickets** also lets you choose **Mine** or
**Unassigned**. Use **Clear filters**, the × beside the filters, to see the whole list again.

Press **Select**, then tap individual rows or **All shown**. In **By stage** this includes
only the tickets in the displayed groups, leaving any completions behind **Show more** alone.
Choose **Actions** to mark tickets as priority, remove priority, shelve ideas or resume them.
Review the titles and any items marked **Skipped** before pressing **Apply**. You can cancel
without changing anything. If an update fails, the list identifies the item and says why.
Open an individual ticket to approve or close it.

On **Agents**, **Status** and **Project** filter sessions across **Working now** and **Earlier**.
The counts show matching sessions. A ticket can have more than one session. Choose **No project**
for ideas and run reviews without a project. Open a row to see the ticket or idea. The filters
leave **Provider accounts** unchanged.

### Pictures in your words

Paste a picture into the Bench box that describes new work, into a comment box on a ticket, or into
a reply or answer on a Bench card. PNG, JPEG, GIF and WebP work, up to 5 MB each and 6 for one text.
Each shows as a small preview under the box. Choose its cross to remove it, or the picture itself
to see it large: a click, the cross or Escape closes it again.

The pictures are kept with the ticket, or with the comment they were sent with, and show under that
text on the ticket's page. The agent reads them too: `factory ticket show` lists each with a number,
and `factory ticket picture <number> --to <file>` saves one in its working copy.

On a repository whose issues are taken, the pictures also go to the issue: each is uploaded to
GitHub and put under your words, in the issue's text for a new ticket and in the comment for a
comment. GitHub takes an upload only from a person's token, so this needs an
[upload token](../guides/set-an-upload-token.md). Without one the issue gets your words and a line
saying the pictures are on the ticket in the Console. A picture pasted and never sent is removed
after a day.

### Starting from Bench

On Home, choose **Bench**, then **Project**. Select a project or type what should change
and choose the project later. Enter adds a line. Press **⌘ Enter** on Mac or **Ctrl Enter**
elsewhere to open the draft card. Choose a project and repository when prompted. Select the
project name on the card to change the destination. Select the suggested title or description
to edit it, add what done looks like and review the agent and approval settings.

On a phone, each step of writing on the Bench fills the screen, and every step looks the same.
The page's tabs and bars are covered and the words take the room the keyboard leaves. A bar
at the top says what you are writing and which step it is, such as *New ticket · Step 1 of 3 ·
Describe*. Each part has a label over it, a hint sits above the keyboard, and the main button
(**Next**, **Apply**, **Send**) sits beside it. A step stays open until you tap one of its own
buttons. The steps:

- **Describe.** **Ideation** and **Project** sit beside **Next**. Longer text scrolls inside the
  field. The arrow at the top, or Escape, closes the entry and keeps your words. The label
  asks the question, the field shows an example of a good answer (and names the open project),
  and the hint says what happens next: an idea is explored first and nothing is built until you
  start a ticket from it, while a ticket is built by an agent from your words.
- **Project**, only when the Bench cannot tell which project the ticket is for.
- **Review.** Title, project, description, what done looks like, and the agent and merging
  settings, each under its label. Tap one to change it: it opens in the same full-screen way,
  with **Apply** above the keyboard and the cursor at the end of your words. **Save as draft**
  and **Start** stay at the bottom.

The **Ideation** and **Project** switch sits centered above the Bench text field. On a phone,
tapping either option keeps the entry closed. Tap the field to start writing.

Answering a question or replying to an idea's agent on the Bench works the same way. The
question stays pinned above your answer, and **Send** sits above the keyboard. On a wider
screen the Bench's cards stay as they are.

**Back** returns to the entry field with your text. **Save as draft** records the ticket
without starting an agent. **Start** queues it for work. Pressing the shortcut again with
the review focused also starts work.

Unsubmitted text stays in this signed-in tab as you move between pages and views. Clear,
signing out or reloading discards it. A saved draft survives. If drafts are hidden, choose
**Start** on the confirmation to queue this ticket or **Show drafts** to see all drafts.
For a ticket linked to an issue, the card tells you if starting it will assign the issue
to you or if the assignment needs to change first.

If a request loses its connection, check the matching tickets before trying again so you
avoid creating a second copy.

### Which repository a ticket works in

- **A ticket from an issue** works in that issue's repository.
- **A ticket you write in the Console** names its project and its repository. Where the project
  has exactly one repository, there is nothing to choose.
- **A draft ticket that a plan's agent files** works in the plan's repository, unless the agent
  names another repository of the project.
- **A suggested ticket of a run review** names its project, and its repository where the project
  has several.

A ticket that spans repositories is not built. One piece of work in two repositories is two
tickets, one for each. Start the second when the first is done.

An issue's number is its repository's own. Two repositories of one project can each have an issue
#5, so two tickets of one project can share the key `#5`. The ticket shows its repository.

### Bringing in existing issues

Open **Tickets → Import issues** and choose a repository with issue sync on. Search the open
issues by title, number, label, author or assignee. Select up to 100 and import them as drafts.
Changing the search keeps your selection. The issue number, link, settings and trusted comments
stay with the ticket. Importing leaves assignment alone and never starts work.

Foreman adds `foreman` to imported issues and issues created from Console tickets. Adding it
on GitHub also brings an issue in as a draft. An issue with `ready` comes in automatically
and keeps `foreman` if you remove `ready`. Other open project issues stay in the import list.

With [Owners only](../guides/connect-a-repository.md#choose-who-can-create-tickets-from-issues),
outside issues stay out of the import list, even if you label or assign them on GitHub.
Foreman checks the issue author again before assessment, starting a session and merging.
Switching this on keeps earlier tickets in the store. While sync is on, outside edits
stop coming in and queued outside work cannot start. It does not interrupt a session
already running. Review existing work before changing the setting.

### Sharing a backlog

Use **All**, **Mine** or **Unassigned** on Tickets. Everyone syncing the repository can see
tracked tickets. Only the factory whose GitHub login is the sole assignee runs the work.
With no assignee or several, the ticket waits. The engineer who added the label can be
different from the person assigned.

**Start** assigns an unassigned issue to your login and adds `ready`. Foreman checks the
assignment before each turn. If the assignment changes, the old factory stops work when it
sees the change. The new factory can start a fresh session. Existing branches, pull requests
and session history stay where they were. Use distinct logins for different factories.

### What you set on the issue

Your labels are the ticket's settings. You can set each of them in the Console too, and the
factory then writes the label for you. [Labels on issues](../reference/labels.md) lists them all.

- The `ready` label requests work for the assignee. It counts only when an owner or their factory added it. When someone else
  did, the ticket stays a draft and says why.
- The `approval` label tells Foreman to wait for you before merging. Other workflows can
  still merge independently. See [who decides a merge](safety.md#who-decides-a-merge).
- The `priority` label puts the ticket ahead of everything else in the queue.
- The `prototype` label asks for a prototype, and your answer, before any code.
- Set one of `difficulty:simple`, `difficulty:normal`, `difficulty:hard` or `difficulty:premium`.
  Add an agent label such as `agent:codex` to use only that provider’s mapping. An unknown
  restriction, multiple difficulties, or a model or level alongside a difficulty blocks the
  change. Foreman keeps the previous choice and explains the problem on the ticket.
  It verifies that the owner or the factory changed the routing labels. Automatic decisions
  and provider fallbacks stay off the issue.
- Without a difficulty, the pick labels choose the agent, the model and the reasoning level for the ticket's sessions.
  A pick its agent does not offer is not used, and the ticket says why.
- A label that only starts like a pick label is not one. It starts with `agent:` and names no
  agent the factory has, or starts with `level:` and names no level of any agent. The factory
  takes it for another system's label: it does not read it, leaves it on the issue and says
  nothing. A `model:` label is always read, because a model's name can be anything.

More of what you do on the issue is followed:

- Take `ready` off before a session has started, and the ticket goes back to a draft.
- Close the issue, and the ticket is closed and its session stopped. If GitHub closed it
  because the linked change merged, Foreman records the merge and marks the ticket done.
  The ticket's record keeps who closed the issue and how (completed, not planned or a
  duplicate), where GitHub says, and the run report gives it.
  If someone also closed the pull request without merging, a separate comment names
  who closed the change. The branch is kept. Reopen the pull request before resuming work.
- Edit the title or the text while the ticket is a draft or up next, and the new words are read.
  Once an agent has started, comment instead.
- Comment, and your words reach the agent. A comment from you is an answer. It needs no label.

Who counts as an owner on GitHub is set on the connection. See
[Connect a repository](../guides/connect-a-repository.md).

### What the factory writes back

- **One state label.** The factory puts exactly one **state label** on the issue, such as
  `state:working`, to show where the ticket stands. A draft and a closed ticket show none. The
  factory decides nothing by this label. If someone changes or removes it, the factory puts the
  right one back at its next look, and nothing else happens.
- **Comments.** The agent's reports and questions, and the factory's own words, are posted on the
  issue. An answer you give in the Console is posted there too, by the factory, marked as yours.
- **Closing.** The factory closes the issue of a ticket that is done.

`ready` and the state label sit on the issue together. `ready` is you saying "work on this". The
state label is the factory saying how far it has got.

### When both sides change the same thing

The factory keeps what it last saw on the issue. At each look it takes a setting, or the text,
from the issue only when it differs from what it last saw there. So a change made on the issue
wins, and a change made in the Console is not undone before it has reached the issue.

### What the agent shows you

Evidence is what an agent attaches to back its claim about its work: an image, a short
recording, or the output of a command, each with a caption. You see it on the ticket's page, and
listed in the pull request. Evidence is the agent's claim, not proof. The checks decide pass or
fail. [Evidence](evidence.md) explains how a picture is taken and how it gets to the pull request.
Choose **Compare** to [see linked files together](evidence.md#compare-two-files).
The count includes each attachment once, even when two results share a Before.
A new round keeps earlier files in the list. Comparisons use a baseline from the same round.
A separate follow-up ticket has its own attachments.

When the ticket has named criteria, **Criteria** opens first. Read one row per current
item in your order. **Agent says** gives the [assessment](evidence.md#assessments) and
its revision. Open the files in that row or switch to **Evidence** for every attachment.
**Checks** gives the change description, individual results and any verification message.
The revision and tabs stay visible as you scroll through the review.

Below the tabs, follow an [evidence gap](evidence.md#evidence-gaps) to its criterion,
file or missing picture group. Expand a reused file to read the reason. You can still
approve when the checks and approval request allow it. Changing an assessment never
starts another session.

Without a list, the compact update keeps the original words under **Ticket details**.
Choose **View all evidence** for the attachments or **Change and checks** for check results.
The agent's update favours a result matching the change, then one with explained reuse.
Open **Evidence** to [compare the agreed design with the build](evidence.md#review-the-design).
Open **Earlier evidence** for earlier results and design decisions. For output alone, look
for a link to the result. Before the change opens, a result shows its capture state. After
it opens, check the versions below the caption. **Agent confirmed reuse** keeps the original
version visible with the agent's reason. A new revision ends that reuse, including when
Foreman brings the branch up to date with main.
If the change needs your approval, choose **Approve and merge** and check the revision
in the confirmation. A push closes the previous prompt. To send the agent back instead,
choose **Ask for a change**. The ticket's card on the Bench
uses the same preference and counts each attached file once, including earlier files.

The latest update identifies the revision when results are missing, unreadable or from another
commit. It says when Foreman has verified that no checks apply. A conflict sends the work back
to the agent and removes **Approve and merge**. Once the agent has resolved it, review the
new revision and its own results.

An agent can also leave you a choice when its work is finished. The choice does not hold the
work up. You pick an option on the ticket's page, or dismiss it. On a ticket that is done, a pick
reopens it as a follow-up, so that an agent does what you picked. "Leave it" is kept on the ticket
and starts nothing.

### Other work an agent comes across

An agent does only what its ticket asks. Something else that is broken or worth doing, it files
as a **draft ticket** in the same project, at most ten from one ticket. The draft says which
ticket it was filed from, and that ticket lists it. Nothing works on a draft until you start it.
Close the ones you do not want. An agent sees the titles of the project's other open tickets, so
that it does not file the same thing twice.

### How the factory tells you

A **notification** is a message from the factory to you. It opens the page it is about. There is
one kind for each thing worth telling: a question, a choice, verification on hold, approval, a
session that stopped, a merge, a usage limit, something that failed after a merge, a finished run
review, a repository's image that could not be built, or a successful Foreman update.
You can turn each kind off in the Console
under Settings → Notifications
([Settings](../reference/settings.md)). Home lists everything that waits for you, each with its
next step.

### After a ticket is done

The factory watches what runs on the repository's main branch for the merge, and the ticket says
how it ended: passed, failed, nothing ran, or still running when the factory stopped watching.
The ticket stays done whatever ran. [After the merge](overview.md#after-the-merge) has the
details.

On a **Done** ticket, choose **Follow up** from the latest update or the ticket actions menu.
Choose the kind of **follow-up** that fits the work.

- **Reopen this ticket** to correct or refine the work. Say what to change and press **Reopen
  ticket**. A new session starts from the main branch on a new branch. Its change goes on top of
  the one that merged. Where the ticket has a GitHub issue, the issue reopens too and your
  words appear on it. You can also reopen the issue on GitHub with a comment. If the agent only
  needs to answer a question or file a ticket, it can finish without a new change.
- **Create a new ticket** to track related work separately. For example, after an invoice export
  ships, you could ask for a monthly email that uses it. The original stays done. Open **Context
  from** to see what the new agent will receive. Give the new work a title and say what you want.
  Choose **Start** or **Save as draft**. The project and repository stay the same. **Advanced**
  holds agent, priority and approval options.

The new ticket links back to the original, which lists it under the tickets filed from it.
At creation Foreman saves a copy of the original request, what done looks like and the text of
the comments, including the agent's final report. Later comments stay on their own ticket.
The copy stays separate from your new request and does not appear in the new GitHub issue.
Pictures and evidence remain on the original ticket.

An idea you made a plan or a ticket of, and a run review, have no change of their own.
Neither offers **Follow up**. A ticket marked **Closed** was stopped and stays closed.

## What you set up

To file tickets from a script, give it a [ticket-writing API token](integrations.md).
To follow a ticket as it moves between states, subscribe to ticket state changes.

- Nothing, to write tickets in the Console.
- To take tickets from issues: connect GitHub and add the repository. Taking tickets from its
  issues is on unless you turn it off, and you can change it later for each repository. See
  [Connect a repository](../guides/connect-a-repository.md).
- The factory makes its labels on the repository, so you choose them from GitHub's list.

### Choosing a route through the ticket API

When creating a ticket or posting to its settings endpoint, send one of these JSON choices.
Sending any choice field replaces the previous choice. Omit all three to leave it unchanged
when editing other settings.

| Choice | JSON |
| --- | --- |
| Automatic | `{"pick":null}` |
| Ordered providers for Hard | `{"difficulty":"hard"}` |
| Only the Codex mapping for Normal | `{"difficulty":"normal","routing_agent":"codex"}` |
| Exact model | `{"pick":{"agent":"claude","model":"opus","level":"high"}}` |

The ticket’s `routing` object previews the next turn. Reading it never starts an assessment.
For [Automatic implementation](sessions.md#automatic-difficulty), check
`routing.classification.status` when present. While it is `pending` or `assessing`,
`routing.difficulty` and `routing.pick` are null. After `classified` or `fallback`,
`routing.reason` explains the difficulty. The assessment’s `pick` identifies the provider
asked to assess the ticket. The outer `routing.pick` identifies who can do the work and
can be null while the ticket waits. Only explicit choices go back to issue labels.

A turn’s own `routing` object records the decision at dispatch. Older turns can have no
recorded decision. For new implementation turns, `routing.source` identifies the
choice as `assessment`, `workflow`, `owner` or `exact`. The snapshot also records
`routing.assessed_difficulty` when available and `routing.provider_fallback` for the applicable order.
If an exact issue choice replaces an assessment without a verified actor,
`routing.owner_override` is unknown.

The owner-only [routing report](accounts-and-usage.md#routing-report) reads the first
turn of each implementation ticket. For example, `GET /api/routing-report?days=7&by=difficulty&filter=all`
returns the week's totals and the first page of tickets. Add `&project_id=1` to narrow
the results to project 1. Use a returned group key as `filter` to inspect it and `page` for later pages.

## What can go wrong

- **A label of another system looks like a pick label.** One that starts with `agent:` or
  `level:` and names nothing the factory has is ignored. One that starts with `model:` is read as
  the ticket's model. Without a pick label for its agent, the ticket uses Automatic and
  says why.
- **A `ready` label does nothing.** Check for a single assignee matching your factory.
  If that matches, someone outside the trusted owners may have added it, or GitHub's record does
  not say who did. The ticket stays a draft and says why. An owner takes the label off and puts it
  on again, or presses Start in the Console.
- **Nobody is an owner.** The GitHub App is installed on an organisation and no owner is listed on
  the connection. Then no label and no comment directs the factory. List the owners' GitHub user
  names on the connection.
- **A setting changed in the Console does not show on the issue.** A write that GitHub refuses is
  tried again for an hour and then given up. The store then holds what you set and the issue does
  not, until you change that setting again on either side.
- **Check who can label issues.** Legacy exact picks and priority can still be set by anyone
  with label access. Foreman verifies changes to difficulty routes, adding `ready` and
  removing `approval` against the trusted owners or the factory’s own actions.
- **Putting `ready` back on a shelved idea's issue does not resume it.** Resume it in the Console.
- **A pull request shows the pictures only if you set an upload token.** Without one it lists
  each piece of evidence with its caption, and the pictures are on the ticket's page.
  [Set an upload token](../guides/set-an-upload-token.md).
- **Notifications do not reach your phone.** Web push needs the Console on HTTPS.
  Check Settings → Notifications on that device. Check the device's own notification settings too.
- **If the store is lost**, a fresh factory connected to the same repositories finds its tickets
  again from their issues, with their text, settings and pick. Sessions in flight, timelines and
  the `T-12` keys are lost. A ticket whose repository's issues are not taken lives only in the
  store.
- **What has been run for real.** Tickets written in the Console have been shipped with a real
  repository. Everything about issues and labels has been tested against a stand-in and never
  run against GitHub.
