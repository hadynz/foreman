---
title: Ideas and prototypes
terms:
  - Idea
  - Idea of a project
  - Ideas repository
  - Plan now
  - Make one ticket
  - Round
  - Decision card
  - Prototype
  - Previews
  - Adjustment
  - Agreed design
covers:
  - engine/factory/prompts/prototypes.md
  - engine/factory/prompts/prototype-first.md
  - engine/factory/designs.py
  - engine/factory/store/migrations/039_agreed_designs.sql
  - engine/factory/drafts.py
  - console/src/components/adjustments.tsx
  - console/src/modules/ideas/sharing.tsx
  - console/src/modules/ideas/bench.tsx
  - console/src/modules/ideas/bench-create.tsx
  - console/src/modules/ideas/build-it.tsx
  - console/src/modules/ideas/idea.tsx
  - console/src/modules/ideas/rounds.tsx
  - console/src/modules/ideas/previews.tsx
  - console/src/modules/ideas/new-idea.tsx
  - engine/factory/modules/ideas/
  - engine/factory/prompts/explore-project.md
---

# Ideas and prototypes

## What it is

An **idea** is something you might pursue. Exploring it carries no commitment to build. An idea
belongs to a project, or to no project. Either way it is never one of a project's tickets.

- An **idea of a project** is explored against that project's real code, in a copy of one of its
  repositories. It lives in Foreman only: it is never made an issue.
- The **ideas repository** is the one repository ideas with no project belong to, apart from every
  project. It is not a project itself. Those ideas are explored in a copy of it, and prototypes are
  saved in it. Choose a repository the connected code host can reach. When issue sync is on, open
  issues in this repository become ideas. An idea of a project needs no ideas repository.
- **Plan now** plans an idea of a project straight away, with no round of exploring.
- **Make one ticket** turns an explored idea of a project into one draft ticket.
- A **round** is one turn of exploring an idea. It ends in a finding, or in one decision for you.
- A **decision card** is one choice for you, with its options, what each gains and loses, and a
  recommendation.
- A **prototype** is a small set of static pages an agent makes to show how something could look
  or feel.
- **Previews** is the part of the factory that serves prototypes. It is reached under the
  Console's own address.
- An **adjustment** is a named setting you changed while trying a prototype. It is sent back to
  the agent with your reply.
- An **agreed design** is the prototype revision and adjustments you explicitly choose for the work.

## Why it exists

A ticket says what done looks like. Often you do not know that yet. An idea lets an agent do the
thinking with you first, without building anything and without filling a project's list of
tickets.

A prototype you have tried costs far less than building the wrong thing. So an agent can show you
one before any code is written, on an idea or on an ordinary ticket.

## How it works

### Starting on Bench

On the Bench, choose **Ideation** above the text field and type a thought. Switching to **Project** keeps
the words. If a project is open on Bench when you choose **Ideation**, the idea is for that project: the
card says "Idea · " and the project's name. You can pick another project on the card, or "No
project" when there is an ideas repository. A project with several repositories asks which one.
Enter adds a line. Press **⌘ Enter** on Mac or **Ctrl Enter** elsewhere to open the draft card.
Select the name or description to edit it, or choose **Back** to return to the entry field.
Review the agent and choose **Save for later** to save a draft. **Explore** or the same shortcut
on the review starts an agent. An idea of a project also has **Plan now**. The line under the
buttons says when to use each: Explore when you are not sure what to do, Plan now when you know
what you want.

On a phone each of these steps fills the screen, as a ticket's do: *Idea · Step 1 of 2 ·
Describe*, then *Step 2 of 2 · Review*, with the main button above the keyboard. See
[Starting from Bench](tickets.md#starting-from-bench).

Open a request under **Needs you**, or choose **Ideation** and select a sketch. The card shows
the latest round. On a phone it fills the screen. When several cards are available,
swipe left or right to move between them. Expand **Round details** for the longer
explanation.

- For a decision, compare the options and the recommendation. Tap an option to select it,
  or tap it again to clear it. Add a note or answer entirely in your own words. Only
  **Send answer** sends the decision. You can paste pictures into the answer box, as into any
  box that takes your words: [Pictures in your words](tickets.md#pictures-in-your-words).
- For a finding, use **Send reply** to continue exploring. When ready, choose **Make a plan**,
  check the destination and confirm that planning should start. You decide which draft tickets to start.
- **Try prototype** opens the revision for this round. Close it to return to the card.
  Changed settings appear there. Remove any you want to leave out before sending.

**Open idea** takes you to the full page with the brief, comments and prototypes. Explore, Reply,
Shelve, Resume, Close and answering a round each say on that page, in a green box, that they
worked, such as **Reply sent.** **Reply** on a round opens its reply box with the cursor already in it,
ready to type. **N comments** opens the thread to read and leaves the cursor where it was.
**Earlier rounds** opens the previous round there. Use **Back to card** to return.
Your unsent choice, note and settings stay with the round while you move between cards
or visit the idea in the same tab. Reloading the tab clears these drafts.

### From an idea to tickets

1. **Record the idea.** Choose **New → Ideation** in the menu to write an idea, with a project or without
   one. Or open an issue in the ideas repository: every open issue there is an idea with no
   project.
2. **Start exploring it.** In the Console, Explore starts an agent on the idea, and Save for later
   keeps it as a draft. A saved idea has Explore on its page. To start an idea from GitHub, assign
   it to yourself and add `ready`. For an idea of a project you can also choose **Plan now**,
   there or on the saved idea's page, and skip to step 6.
3. **An agent explores it in rounds.** An idea of a project is explored in a copy of its
   repository, from that repository's own image where it has one. Each round starts from the
   newest main branch, even when your reply comes days later, and what the agent tried in its copy
   before is thrown away. Its first round says how things work today, naming the files it read,
   what limits the options, and where it could go. Exploring settles the broad approach, technical
   direction included when that is the real question; the detailed design is left to the plan. An
   idea with no project is explored in a copy of the ideas repository and sees no project's code.
   Either way the session builds nothing, and the push gate refuses any push it tries. Each of its
   turns ends with one round.
4. **You answer the round.** The newest round opens first. Choose **View options** to compare
   the choices, pick one or write your own answer, then choose **Send answer**. A finding needs
   no choice. Only the newest round can be answered. Your answer
   starts the next round. Whoever explores next, after you switch the agent or in a new session,
   reads the newest brief and every decision with your answer in `factory ticket show`.
5. **Finish it.** Open **What next** on the idea’s page to choose how to proceed.
   - **Make a plan** (called "Build it" before): you confirm, and say which repository to build it
     in. An idea of a project opens with its own project and repository chosen.
   - **Make one ticket**, for an idea of a project with at least one round: one draft ticket in its
     repository, with the brief and your decisions, linked to the idea. Nothing starts until you
     start it.
   - **Close**, when the answer was all you wanted. Its rounds and brief stay on its page.
   - **Shelve** puts the idea aside until you **Resume** it.

   Making a plan or a ticket ends the idea as done.

   The idea's page shows where it stands at the top right, in the bar, with a three-dots sheet beside
   it: Shelve, copy the link, open the issue on GitHub, Close, and jumps to the page's sections. It is the same sheet a ticket's page has.
6. **A planning agent writes the plan.** It works in that repository. It is handed what the idea
   settled, so it asks you only what is still open. After Plan now nothing is settled: it is told
   the idea was not explored, and interviews you on whatever is open. It writes a spec as a change that needs your
   approval, and files draft tickets. Each draft works in one repository: the plan's own, unless
   the agent names another repository of the same project. A piece of work that needs two
   repositories is two drafts, the second depending on the first.
7. **You approve the spec.** That is your yes to the plan. Then you start the draft tickets, one
   by one or all at once. A ticket that builds on another is not started until that one is done.

With [Automatic](sessions.md#automatic-difficulty), exploration and planning use Hard.
Foreman assesses each implementation ticket separately when it can start. If assessment
is off or unavailable, work from the completed plan uses Normal. An exact pick on the idea
also applies to its plan.

You can change the difficulty, agent, model or reasoning level before replying to a round. The next
turn uses your selection. [Sessions](sessions.md) explains what carries over between agents.

Open **Idea details** for your original description, the current brief and the agent picker.
Choose an earlier round to see its answer and discussion together. The other rounds fold away.
**Round details** holds the longer explanation. A comment can refer to a different prototype
from the one the round introduced. Tap the revision beside that comment to see the version it
refers to. Close it to return to the discussion.

Where the ideas repository takes issues, each round also appears on the idea's issue as a
comment. Your comments there reach the exploring session.

### Prototypes

1. **An agent publishes a prototype** with `factory preview publish`: a folder of static pages.
   Each publish is a new revision. Any kind of session may do this.
2. **The factory checks and saves it.** Prototypes are kept in a repository of their own on the
   server on the `prototypes` branch. New folders include the source repository, ticket number
   or key, title and a unique suffix, for example
   `acme-books/94-quick-find-43de31b710a932ab/r1/`. Renaming a ticket keeps its folder.
   Each revision has a `manifest.json` beside the `site/` it serves. The manifest records the
   source, title, revision, publication time and optional description and image. Anyone with
   access to the ideas repository can read that metadata and the site. Old folders and links
   stay in place. Sync keeps existing local revisions intact and adds new ones from other factories.
3. **You open it.** Tap the prototype in an idea round or beside a ticket question.
   On either page, tap a revision in a comment or choose one under **All prototypes**. Expand **Links and sharing** to open a separate tab, select a revision
   or share it. Both pages open the revision full screen with a yellow bar that says
   PROTOTYPE, with a **Back** button and a cross to close. Back goes to the prototype's previous
   screen, when the prototype includes the factory's script and keeps its screens in the browser's
   history (a hash such as `#detail`, or `history.pushState`); otherwise it does nothing. Its
   address cannot be guessed. It works from any device that can reach the Console.
4. **You try it and reply.** If the prototype has settings you can change, the ones you changed
   are sent with your reply, written out in words, so the agent knows what you settled on.
5. **It is saved in the ideas repository too**, where there is one. The factory pushes the
   `prototypes` branch there, after saving. With no ideas repository, prototypes are kept and
   served on the server only.

A ticket can ask for a prototype first. Mark it when you write it, in its settings, or with the
`prototype` label on its issue. Its agent is told to publish a prototype, ask you, and write no
code until you answer. Your answer can tell it to start building. Recording the
agreed design is a separate action. The agent checks for your confirmed adjustments and
explains differences in the private assessment. The public change describes the result.

### Choose the agreed design

Open **All prototypes** on the idea, plan or ticket. Under **Links and sharing**, choose
**Use as agreed design**. Check the revision and the settings from your reply or the changes
you just tried. Untick any you want to leave out and choose **Confirm design**. For example,
you can agree to revision 2 with percentages even though its original picture shows pages.

Only confirmation records agreement. A question, reply, rejection, **Select revision**, a new
publication or a comparison leaves it alone. To change it, choose **Review adjustments** or
open a different revision and confirm **Replace agreed design**. To remove it, choose
**Clear agreement** and confirm. Prior decisions stay under **Evidence → Earlier evidence**.

When you make a plan, it receives a copy of the decision at that moment. Each draft filed by
that plan receives the plan's decision at filing. **Make one ticket** copies the decision
directly to the draft. Later changes at the source leave those copies alone. A separate
follow-up or an agent's suggestion gets no such copy. The decision travels privately, outside
the draft text. The agent can [compare the snapshot with a result](evidence.md#review-the-design)
without sharing it or sending it to the code host.

### Find and share a revision

Open **Ideas → Prototypes** to search across projects and tickets, filter by repository, or
show selected revisions. Open a card to jump to the original revision, including on a closed
ticket. The gallery shows the latest feedback for that revision and links to the ticket's
change when available. Older comments with no recorded revision remain on the ticket.

**Select revision** marks one preference per ticket. It neither answers the agent nor approves
a change. Use **Feedback for** to tell the agent which revision you mean. If two versions have
settings with the same name, send one revision at a time. The other settings stay staged while
the page remains open. The next blocking question or idea round after a publish in the same
turn references that revision. Agents can also specify a revision ID explicitly.

Under **Sharing**, choose what others can see.

- **Private link** opens the revision on its ticket in the signed-in Console.
- **Snapshot** is available when the revision includes a thumbnail and has a linked issue.
  Provide a static `thumbnail.png` beside `index.html` (up to 10 MiB and 16 million pixels).
  The factory removes extra PNG metadata for the gallery and upload. The original file remains
  in the site, so include only sample data. Add `description.txt` for a gallery description of
  up to 500 characters. Review the picture before uploading. The issue must be assigned to you alone and the code host must
  support uploads. After the upload, the normal issue sync posts the picture. It remains on
  the host even if you revoke a shared link.
- **Create shared link** gives you a link to copy. Anyone with the link and network access to
  the Console can try that revision without signing in. They cannot reply through the standalone
  page. Replacing or revoking the link stops future requests. It cannot recall downloaded files.

## What you set up

The **Ideas and prototypes** switch in [Settings → Modules](modules.md) controls explorations,
plans and prototype links. A ticket marked Prototype first waits while this module is off.

- **Choose the ideas repository**, in the Console under Settings → Modules → Ideas and prototypes. It must be a repository the
  factory can reach that is in no project. You can choose another at any time: ideas already
  explored stay where they are, and new ideas go to the new one.
- **Decide whether ideas also come from its issues.** This is on when you choose a repository on
  GitHub. One switch turns it off.
- **Console address** under the same module lets the factory link directly to a revision in
  synced questions and feedback. Use the address you open in your browser, for example
  `https://foreman.example.org`. Recipients need network access and a Console sign-in. Leaving
  it blank keeps the address private and sends the revision label alone.

Without an ideas repository, an idea with no project cannot be recorded. The Console says so and
where to choose one. An idea of a project needs none. Development mode makes a stand-in ideas
repository on the server, and its stand-in agent explores an idea by listing the files it read
and the commit it read them at.

## What can go wrong

- **Every open issue in the ideas repository becomes a draft idea** the first time it is read.
  Choose a repository whose issues are meant to be ideas, or turn the switch off.
- **An answer given as a comment on the idea's issue reaches the agent, and does not settle the
  decision card.** Only an answer in the Console marks the round answered.
- **Putting `ready` back on a shelved idea's issue does not resume it.** Resume it in the Console.
- **A repository that is the ideas repository, or was, cannot be added to a project.** Nothing
  is built in it.
- **Keep the standalone preview address private.** The raw address from Open in a new tab grants
  access to the files. Use a revocable link for sharing. Pages run in a sandbox and are never
  exposed by the public webhook address.
- **"Prototype first" is an instruction, not a gate.** Nothing stops an agent that ignores it.
- **"Make a plan" may make a project.** You can choose a repository that is in no project yet. It
  is added at that moment, as a project named after it.
- **An idea of a project reads one repository.** Where the project has several, the agent reads
  the one you chose and says in its rounds where the others matter.
- **Exploring sessions get no connected machine**, with a project or without one.
- **What an agent tried in its copy does not last.** Each round of an idea of a project starts from
  the newest main branch. Ask for what you need in its round, not in its working copy.
