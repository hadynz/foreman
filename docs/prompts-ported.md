# Where the first factory's rules went

The prompts in `engine/factory/prompts/` carry behaviour the first factory earned over hundreds of
tickets. This file lists every rule in the first factory's instructions for agents, in general
words, with what became of it. Nothing here names a project, a machine, a person or a ticket of
that install.

Each rule went into one of four piles:

1. **Ported.** Earned behaviour that holds for any factory. It is reworded for the `factory`
   command and this project's vocabulary, and the table says where it lives now.
2. **Dropped.** Mechanics the Engine now does: labels, opening and merging changes by hand, working
   folders, the queue and its slots, restarts, polling, usage limits, posting comments. A few are
   dropped because the design here decides the matter another way; those say so.
3. **Not ported.** Specific to one project or one machine. They are listed so that each can move
   into that project's own repository. The Engine knows nothing of any build tool, simulator, phone or
   desktop program.
4. **Ported, with a reference removed.** A pile 1 rule that was tied to an earlier ticket, a name
   or the date of an incident. The rule is kept and the reference is gone.

A rule that was half general is split into two rows. A ported rule that needs something this
factory does not have yet says "Waits for" and what; those are gathered at the end.

## Counts

| Source | Pile 1 | Pile 2 | Pile 3 | Pile 4 | All |
|---|---|---|---|---|---|
| The first factory's ship instructions | 38 | 19 | 6 | 0 | 63 |
| Its explore instructions | 53 | 16 | 1 | 0 | 70 |
| Its planning (interview) instructions | 30 | 9 | 5 | 0 | 44 |
| Its run review instructions | 37 | 11 | 4 | 0 | 52 |
| Its prototype command | 8 | 3 | 0 | 0 | 11 |
| Its live preview command | 4 | 3 | 2 | 0 | 9 |
| Its instructions for adding a repository | 2 | 5 | 3 | 0 | 10 |
| Its shipping rules | 51 | 59 | 18 | 15 | 143 |
| Its prototype rules | 11 | 9 | 5 | 0 | 25 |
| Its ideas rules | 8 | 15 | 1 | 0 | 24 |
| Its standing instructions for agents | 12 | 4 | 14 | 2 | 32 |
| **In all** | **254** | **153** | **59** | **17** | **483** |

## The first factory's ship instructions

### Pile 1. Ported

| Rule | Where it lives now |
|---|---|
| The ticket holds the intent; the agent reads it with every comment before anything else. | `ship.md` › The work, in order |
| When the owner's newest comment asks a question instead of asking for work, answer it, ask whether to go ahead, and build only once they say so. | `asking.md` › Asking the owner |
| When what done looks like is unclear, ask and wait instead of guessing. | `asking.md` › Asking the owner |
| When the owner's answer changes what was asked for, the ticket's own text is brought up to date so it stays true. | `asking.md` › Asking the owner. Partly: the agent states what was agreed at the top of the change. Waits for a way to edit the ticket's text. |
| A ticket marked prototype-first gets a prototype, and the owner's answer, before any branch or change. | `prototype-first.md` › A prototype first |
| The first prototype round posts the prototype, a screenshot, what to try and one question ("build it like this?"), then waits. | `prototype-first.md` › A prototype first |
| When the owner says to build it, the change's evidence gains a part saying what was agreed: which prototype, and how the result differs. | `prototype-first.md` › A prototype first |
| Any other reply (changes, doubts) gets the next revision and the same question again. | `prototype-first.md` › A prototype first |
| A revision the owner has seen is never edited; feedback makes a new one. | `prototypes.md` › Prototypes |
| A prototype's folder is never committed to the repository. | `prototypes.md` › Prototypes |
| A branch is brought up to date by merging the main branch into it; a pushed branch is never rebased or force-pushed. | `change.md` › Your branch and your change |
| When the owner writes "rebase", the agent merges, says so, and does not ask. | `change.md` › Your branch and your change |
| A branch that already holds an earlier session's work is carried on from, not started again. | `change.md` › Your branch and your change |
| The repository's own instructions for agents are opened in full, including any under the area worked in, before any other file of the repository. | `ship.md` › The work, in order |
| A follow-up does only what the owner's comments since the merge ask for, after looking at what the merged change did. | `follow-up.md` › A follow-up |
| A follow-up's change starts by saying it follows the earlier one. | `follow-up.md` › A follow-up |
| While iterating, run only the tests being changed; run the whole suite once, right before the first push; after that let the checks run, and repeat the whole suite locally only to reproduce a failure. | `change.md` › Checks |
| Every change has an evidence section with the agent's claim and what it saw, before and after for existing behaviour, even when the work failed. | `ship.md` › Evidence |
| A change with no screen shows the same command, run or log before and after; a claim about speed or cost shows measured numbers for both. | `ship.md` › Evidence |
| "Not applicable" is allowed only when nothing behaves differently, and it gives its reason. | `ship.md` › Evidence |
| The before is taken before the first edit. | `ship.md` › The work, in order, `ship.md` › Evidence |
| Steps on another machine go through the one command made for that, never another way in. | `guide.md` › The `factory` command |
| A long job on another machine runs while the agent does other work. | `guide.md` › The `factory` command |
| A job waiting for a machine says what holds it, and is never polled with process listings or sleep loops. | `guide.md` › The `factory` command |
| The agent does not wait for the checks: it ends its turn and is told the result. | `change.md` › Checks |
| When the checks fail: fix, push, and end the turn again. | `change.md` › Checks |
| A failing test the change does not touch is looked up on the main branch before anything is fixed. | `change.md` › Checks. Partly: the agent runs it on the main branch locally. Waits for a way to read the checks of the main branch and of other changes. |
| A test that also fails elsewhere is not this ticket's: it is not fixed in this branch. | `change.md` › Checks |
| For a failure that is not its own, the agent comments on the ticket that covers it, or asks the owner for one without blocking. | `change.md` › Checks. The agent sees the project's open tickets by title and files a draft where none covers it. |
| Failed checks are run again once, to tell a check that fails at random from a real break; a second run that passes is not a failed round. | Waits for a way to run a change's failed checks again. |
| If the second run fails the same way, the change waits for the other ticket's fix, and the agent says so. | `change.md` › Checks. Partly: the agent tells the owner and leaves the failure alone. |
| No waiting in the foreground: no sleep-then-look loops. | `guide.md` › The `factory` command |
| The agent never merges. | `change.md` › Your branch and your change |
| Every background command the agent started is stopped before it finishes: one left running keeps the session looking busy. | `change.md` › Before you end a turn |
| Every container stack the agent started is taken down. | `change.md` › Before you end a turn |
| Temporary images and folders the agent made are removed, also on failure. | `change.md` › Before you end a turn |
| A choice left for the owner (a part not done, an option to pick) is stated as the last thing on the ticket, with its options, and does not block. | `asking.md` › Asking the owner |
| No choice, no such line: it is never written with nothing to decide. | `asking.md` › Asking the owner |

### Pile 2. Dropped: the Engine does it now, or the new design decides otherwise

- Replying to an owner's comment in the place it was posted, with the code host's own comment commands.
- A machine-readable footer on each question, progress note and acknowledgement, so the web UI can link to it.
- A change with no ticket as a work item of its own: how its session starts, where it replies, and keeping its base, draft state and labels.
- Setting and clearing the labels that mean waiting on the owner and being worked on.
- Removing a prototype's folder from the server along with the ticket's working folder.
- Starting a branch from another open change's branch, with the instructions for that passed in the environment.
- Making the working folder and the branch by a naming scheme, from the main clone.
- Cloning a second repository beside the working folder for work that spans two, and removing it later. (The new design: a ticket works in one repository, and work in two is two tickets.)
- Numbering a follow-up's new branch and never reusing the merged one.
- The closing keyword on a line of its own in the change's text, and how to quote text that looks like one.
- The base, marker line and draft state of a change stacked on another, and what to do when the parent merged or closed.
- Putting the approval label on the change when the ticket has it.
- Which repositories build on a second machine, kept as a flag in a file of the factory's. (The new design: no file says it. The agent names the machine, or what it must offer, for each job.)
- Ending the turn with one fixed line so the scheduler can free the slot and type the result in.
- The code host commands for listing a pipeline's runs and reading a failed run's log.
- Stopping after three failed rounds of checks and asking the owner.
- A session the owner started by hand waiting for the checks itself, with a polling loop in the background.
- Reporting the change's link and whether it merges by itself, waits for the owner, or waits for a parent change.
- The fixed one-line form of a choice, with lettered options, which the web UI turns into buttons.

### Pile 3. Not ported: specific to one project or machine

- Where one install keeps its repositories, working folders and prototypes on its server, and the address prototypes are served at.
- One repository's own name for its instructions file.
- The test commands of one repository, and that its web tests run in several parts in its pipeline.
- One repository whose changes always need approval.
- A ticket mode in which each round's build is installed on the owner's own phone, and the session stays open for their reaction.
- That a container stack left running spends one account's quota with the code host.

## Its explore instructions

### Pile 1. Ported

| Rule | Where it lives now |
|---|---|
| The exploring agent helps the owner decide whether an idea deserves more work, and builds nothing. | `explore.md` › opening |
| Everything said so far is read first: the idea, the brief, earlier rounds and the owner's replies. | `explore.md` › Each round, in order |
| Earlier rounds may be another agent's: they are treated as the agent's own, with no starting over and no repeated research. | `explore.md` › Each round, in order |
| Every choice and correction is carried forward; nothing the owner settled is asked again. | `explore.md` › Each round, in order, `explore.md` › The owner's reply |
| The agent may read and may search the public web. | `explore.md` › Each round, in order |
| Public research never carries the owner's private details, private code or anything from the server. | `owner.md` › Working for the owner |
| No product edits, new dependencies, paid services, accounts, repositories, branches, changes or deployments. | `explore.md` › What you may not do |
| Interest in a prototype is never permission to build it. | `explore.md` › What you may not do |
| An exploration settles four things: what the idea is, who it is for, what using it is like, and whether it is worth pursuing. | `explore.md` › What an exploration settles |
| How it would be built, run, priced, licensed or hosted is not an exploration question: a line at most, noted for the plan, never a decision. | `explore.md` › What an exploration settles |
| Investigate before asking, and say what was found and where. | `explore.md` › Each round, in order |
| Make it concrete: one real example walked through, or the smallest comparison that could change the owner's mind. | `explore.md` › Each round, in order |
| Name the assumption most likely to make the whole idea useless, with the cheapest test of it: an hour, not a build. | `explore.md` › Each round, in order |
| Facts are kept apart from guesses, and what stays unverified is said. | `explore.md` › How a round reads, `owner.md` › Working for the owner |
| A weak idea is called weak, plainly, with why, and shelving is suggested. | `explore.md` › What an exploration settles |
| A decision is a product choice only the owner can make, where something is given up whichever way: one question, two to four options, each with what it gives that the others do not and what it costs, and a recommendation with its reason. | `explore.md` › The round |
| A decision asked again in a new version keeps its identity and counts its versions. | `explore.md` › The owner's reply. Partly: the new round says in its summary what changed. Waits for a decision that keeps its identity from one round to the next. |
| A finding is for when only one direction makes sense or nothing needs deciding yet: it explains, and gives the cheapest next test. | `explore.md` › The round |
| What the owner's words or plain reasoning already settle is the agent's to decide, in one line. | `explore.md` › What an exploration settles |
| Every technical consequence of a product choice is the agent's; the owner is asked product questions, never technical ones. | `explore.md` › What an exploration settles |
| Options must differ: one that gives nothing more is dropped, and options are never padded to a number. One direction left is a finding. | `explore.md` › The round |
| One question at a time, in order: the one the others depend on. | `explore.md` › The round |
| An idea is ready once four things are settled (chosen by the owner, or stated and not corrected) and no product question is open. | `explore.md` › When the idea is ready |
| A ready finding carries a prototype of the core experience. | `explore.md` › When the idea is ready |
| A ready round says what is settled, lists the assumptions made, and points to what is left for the plan. | `explore.md` › When the idea is ready |
| After a ready finding no new decision is raised unless the owner asks or changes direction. | `explore.md` › When the idea is ready |
| When the owner says something is good enough, that topic is settled. | `explore.md` › When the idea is ready |
| A round opens with one or two sentences that give the answer; a reader who stops there has the gist. | `explore.md` › How a round reads |
| Then short sections: what was found with sources, the example, the riskiest assumption, facts and guesses, the question or finding. | `explore.md` › How a round reads |
| About 400 to 500 words, fewer when ready; empty sections left out; one fact per sentence; short option labels. | `explore.md` › How a round reads, `explore.md` › The round |
| Nothing settled, and nothing the page already shows, is repeated. | `explore.md` › How a round reads |
| After the owner's reply, what they said is named in one line, not recapped. | `explore.md` › Each round, in order |
| The owner chose: settled, and never asked again unless they correct the agent. | `explore.md` › The owner's reply |
| The owner discusses without choosing: the choice stays open, the agent answers, then asks the same decision again, revised if needed. | `explore.md` › The owner's reply |
| The owner asks for another version: the card is changed as asked. | `explore.md` › The owner's reply |
| The owner skipped a question: it is never asked again, and goes to the plan with the assumption made. | `explore.md` › The owner's reply |
| The owner adds a thought that is not an answer: it is worked in, and the open question stays open. | `explore.md` › The owner's reply |
| The owner moves on to a prototype: nothing more is asked; the next round is a ready finding with a prototype and an assumption for each open point. | `explore.md` › The owner's reply |
| The brief is the whole current understanding, rewritten every round, in named parts: intent, audience, experience, evidence, unknowns, left for the plan, next test. | `explore.md` › The brief |
| The brief includes the owner's corrections, and is written for a reader who saw none of the conversation. | `explore.md` › The brief |
| A picture only when seeing settles more than reading; at most four a round, ideally one per option. | `explore.md` › Pictures. Partly: a picture is attached to the ticket as an image. Waits for pictures that belong to a round and to its options. |
| Rough and legible beats pretty. | `explore.md` › Pictures |
| The words must still work without the picture. | `explore.md` › Pictures |
| A prototype when trying it settles more than reading or a sketch. | `prototypes.md` › Prototypes |
| A prototype is a short clickable flow of two to five screens, phone-sized, with sample data and nothing behind it. | `prototypes.md` › Prototypes |
| Sample data is made up, never the owner's private details. | `prototypes.md` › Prototypes |
| To compare options: one prototype with the options as a setting; one per option only when the directions cannot share a page. | `prototypes.md` › Prototypes |
| Each control the owner may adjust is wired as a named setting, with stable names and units; the settings come back with the owner's answer. | `adjustments.md` (the paragraph inside Prototypes) |
| Everything in a prototype is local: no web fonts, no files or calls to anywhere else. | `prototypes.md` › Prototypes |
| The round says in one line what to try and which settings to flip. | `prototypes.md` › Prototypes |
| The words must work for a reader who never opens the prototype. | `prototypes.md` › Prototypes |
| A prototype ships nothing. | `prototypes.md` › Prototypes |
| The shape of a round's data: its fields, their length limits, short lower-case ids. | `explore.md` › The round |

### Pile 2. Dropped: the Engine does it now, or the new design decides otherwise

- The same instructions being run by two different agent programs.
- The scheduler writing a file for each round with the idea, the brief and the conversation, for the agent to read.
- The owner's words arriving as the next message, and that file being written again.
- An exploring agent having no shell and no way to change anything, enforced by a sandbox. (The new design gives it a session like any other, in a copy of the ideas repository.)
- A related project's main clone being offered as context. (The new design: an exploring session sees no project's code.)
- A finding ending quietly with nothing waiting on the owner.
- A numbered heading at the top of each round, with nothing before it.
- Answers that are out of date, duplicated or late being ignored.
- A note on each of the owner's comments saying which kind of answer it is, and the scheduler refusing a round that breaks the rules for versions.
- Ending the turn with the round's text followed by one tagged block of data, which the scheduler checks and posts.
- Leaving the owner's choices out of the brief because the scheduler adds them. (The new brief carries them itself.)
- Drawing a sketch as a vector drawing inside the round, held to an allow-list of elements and size limits.
- A redrawn picture counting as a new version of its card, and reusing an earlier one by copying it exactly.
- Writing a prototype only into a folder the scheduler names, starting from a template.
- A prototype's limits on files and size, and a check that sends it back once with its problems.
- Naming the prototype inside the round's data with a caption and its settings.

### Pile 3. Not ported: specific to one project or machine

- The paths on one server where a round's file, a project's clone and an idea's prototypes are kept.

## Its planning (interview) instructions

### Pile 1. Ported

| Rule | Where it lives now |
|---|---|
| A plan ticket holds an idea, not work: it is turned into a spec by interviewing the owner, and no code is written. | `plan.md` › opening |
| The ticket and its comments are read first. | `plan.md` › The work, in order |
| The repository's own instructions for agents are opened in full, including any under the area the idea touches, before any other file of the repository. | `plan.md` › The work, in order |
| The specs and docs the idea touches are read. | `plan.md` › The work, in order |
| Earlier rounds are carried on from: the last "settled so far" and the owner's answers after it. A settled question is never asked again. | `plan.md` › Settled and open |
| An open spec change for the ticket means rework on it. | `plan.md` › When the owner comments on the spec |
| In a plan that came from an idea, nothing gets said twice. | `plan.md` › Settled and open |
| The owner's note outranks the idea's brief where they differ. | `plan.md` › Settled and open |
| The idea's prototype is looked at before the first round: its files read, its screens captured, its screens, flow and chosen settings listed. | `plan.md` › Settled and open. Partly: the prototype is the reference when the brief describes it. Waits for the plan ticket to name the idea's prototype and give the planning session its files. |
| Settled from the first round: the owner's note and words, the brief's intent, audience, experience and choices with their reasons, and the prototype's screens, flow and settings. | `plan.md` › Settled and open |
| Open, and the only things to ask: decisions marked open, unknowns, what was left for the plan, skipped questions, and what a spec needs that the ticket does not say. | `plan.md` › Settled and open |
| A settled choice is never asked again or put up for confirmation; it is reopened only for a fact that breaks it, found afterwards, and the question names that fact. | `plan.md` › Settled and open |
| A prototype is the reference for screens, flow and settings, not pixel for pixel; code is written fresh; a difference the plan needs is a question that says what differs. | `plan.md` › Settled and open |
| The interview walks a tree of decisions in rounds, each asking everything that can be asked now, with a recommended answer per question worded so that "yes" accepts it. | `plan.md` › The interview |
| Facts are the agent's to find; only decisions go to the owner. | `plan.md` › The work, in order, `asking.md` › Asking the owner |
| A fact only another system has is asked of the owner in a form they can act on at once. | `asking.md` › Asking the owner |
| Each round is kept on the ticket with a list of everything settled so far, in the owner's words where they changed the recommendation, so a fresh session can carry on. | `plan.md` › The interview |
| When nothing is left to ask, one last round states the whole shared understanding and asks whether that is what was agreed; nothing is written until the owner says yes. | `plan.md` › The work, in order |
| The spec goes where the repository's own instructions say specs go. | `plan.md` › The spec |
| The spec follows the shape of the existing ones: date and status, goal, done when, out of scope, decisions with why and who agreed, stages each with a done when, the owner's steps, open points, new terms. | `plan.md` › The spec |
| The spec uses the glossary's words and adds new terms to it. | `plan.md` › The spec |
| A plan from an idea names the idea and writes the prototype's screens, flow and settings into "done when", screen by screen, with each agreed difference. | `plan.md` › The spec |
| A spec's change says its evidence is not applicable, because it is a spec. | `plan.md` › The work, in order |
| The work is filed as draft tickets, one per stage or piece, which the agent never starts. | `plan.md` › The draft tickets, `plan.md` › The work, in order |
| Each draft starts with the spec's path and the decision or stage it builds, says what to build and what done looks like, and names what it depends on. | `plan.md` › The draft tickets |
| A draft that builds a screen names it in "done when" and says its evidence shows the screen beside the prototype's, with any difference. | `plan.md` › The draft tickets |
| A draft is marked for the owner's approval only when the owner asked for that in the rounds. | `plan.md` › The draft tickets. Partly: the draft says so in its first line. Waits for a way to mark a draft for approval when filing it. |
| The spec's change lists the draft tickets. | `plan.md` › The work, in order |
| On rework the spec and the draft tickets are changed to match, pushed, and what changed is said. | `plan.md` › When the owner comments on the spec. Partly: the spec is changed; the agent reports which drafts no longer match. Waits for a way to edit or withdraw a draft already filed. |
| Checks and finishing follow the ship rules; the report names the spec's change and the drafts. | `plan.md` › The work, in order, `change.md` › Checks, `change.md` › Before you end a turn |

### Pile 2. Dropped: the Engine does it now, or the new design decides otherwise

- A hidden marker at the end of a ticket's text that says it came from an idea.
- A machine-readable footer on each round and on its acknowledgement.
- Setting and clearing the waiting labels around each round, and holding no slot while waiting.
- Making the branch and working folder as for a ship ticket.
- Opening the spec's change with a closing line and the approval label.
- The plan ticket closing when the owner merges the spec, and the owner's comments on the change coming back to the session.
- Copying the plan's stacking label to its draft tickets, and a draft the owner edited keeping its own mode.
- Writing the tickets of a project whose repository does not exist yet into the spec, and filing them later.
- Commenting the drafts' links on the plan ticket.

### Pile 3. Not ported: specific to one project or machine

- Reading one install's own standing instructions and glossary as part of every plan.
- A named third-party interviewing skill, and a script that installs it when missing.
- Getting a fact from the machine that hosts the server, by way of a prompt the owner pastes to an agent there.
- The folder where one repository keeps its specs.
- The owner's steps for a new project in one install: the repository, a container, a tunnel, an access rule, then adding it in the web UI.

## Its run review instructions

### Pile 1. Ported

| Rule | Where it lives now |
|---|---|
| The reviewer is not the author: it changes nothing in any project or in the factory. | `review.md` › opening, `review.md` › Rules |
| It writes two things only: its report, and suggested tickets. | `review.md` › The work, in order |
| It looks for what slows the work down or wastes effort, and why; it does not judge what the projects do. | `review.md` › opening |
| All of the collected facts are read. | `review.md` › The work, in order |
| Earlier reviews are compared with: what got better or worse, and whether earlier findings moved the numbers they predicted. | `review.md` › The work, in order |
| Look for anything that cost a lot, or cost a little many times. | `review.md` › The work, in order |
| Waiting: time spent waiting on checks, a lock or the owner instead of working. | `review.md` › What to look for |
| Slow checks and builds: whether the cause is the tests or what they run on, and what would tell the two apart. | `review.md` › What to look for |
| Missing context: an agent that searched, guessed, retried or rebuilt what the repository, its docs or an earlier session already had. The cheapest fixes. | `review.md` › What to look for |
| Context not loaded: sessions that worked in a repository without reading its rules. | Waits for the review to be given each session's own record of what it read and ran. |
| Token waste: outsized results, the same thing read again and again, slow starts; with what it cost and what would have avoided it. | `review.md` › What to look for. Partly: tickets that used far more turns or tokens than others. Waits for the per-step record. |
| Missing tooling: the same hand-written script or chain of commands across sessions. | Waits for the same per-step record. |
| Fighting the tools: the same class of error again and again. | `review.md` › What to look for. Partly, as repeated mistakes across tickets. |
| Loops: tickets with several sessions, restarts, rework rounds, follow-ups. | `review.md` › What to look for |
| Broken machinery: repeated factory messages, failing scheduled jobs, something that failed after a merge. | `review.md` › What to look for |
| Checks that fail at random: the same commit both failing and passing. | `review.md` › What to look for |
| Gaps in the data: anything that would stop the next review. | `review.md` › What to look for |
| The cause of each candidate is found before it is written down. | `review.md` › Finding the cause, `review.md` › The work, in order |
| Count how often it happened and what it cost in the window: hours, sessions, share of time. | `review.md` › Finding the cause |
| Read only: never run a repository's tests, start a session or push. | `review.md` › Finding the cause |
| Drop what cannot be backed with evidence, or say plainly that it is a guess. | `review.md` › Finding the cause |
| A big find gets a ticket of its own: an hour or more, recurring, holding up the queue, or risking lost data. | `review.md` › What gets a ticket |
| Small, obvious fixes go together in one ticket per repository. | `review.md` › What gets a ticket |
| A finding already covered by an earlier suggestion is not filed again. | `review.md` › What gets a ticket |
| A ticket the owner wrote covers a finding just the same. | Waits for the report to list the owner's own open tickets, not only earlier suggestions. |
| A covered finding is raised again only when something changed: its cost moved by a quarter or more, or its cause turned out different. | `review.md` › What gets a ticket |
| A suggestion the owner closed without doing stays closed; the finding goes in the report only. | `review.md` › What gets a ticket |
| A fix that just landed is judged only on the work since it landed. | `review.md` › Finding the cause |
| Too little work since (under three, or under a day) is too early: say so and file nothing. | `review.md` › Finding the cause |
| If the work since still shows the problem, suggest again with the numbers before and after; if not, report the fix as working with the same numbers. | `review.md` › Finding the cause |
| A suggested ticket is written so the agent that later works it can act on it alone. | `review.md` › What gets a ticket |
| A suggestion is never queued by the reviewer; the owner decides what gets worked on. | `review.md` › Rules |
| A suggestion's text has fixed parts: what was seen, why, the proposed change, the expected effect, and whether the fix touches the safety floor. | `review.md` › What gets a ticket |
| The report starts with a table of findings (kind, project, cost, ticket), then each in full, then what changed since earlier reviews and what could not be checked. | `review.md` › The findings |
| A phone-sized summary: at most five short lines, counts first, then the one to three findings that matter most with their cost. | `review.md` › The work, in order |
| Never print secrets; quote commands and output only as far as the point needs. | `owner.md` › Working for the owner |
| The owner's own words in a session are quoted only as far as a finding needs. | `review.md` › Rules |

### Pile 2. Dropped: the Engine does it now, or the new design decides otherwise

- Filing only when a flag says so, and nothing otherwise.
- Sending a fix in the factory itself to the factory's repository as a ticket. (The new design: such a fix goes in the findings, not in a ticket.)
- The definition of a run as one ticket's journey through sessions, check rounds, the merge and what ran after it.
- Collecting the facts by running a collector script, keeping a digest per day, and reusing today's.
- The tools for digging: the collector's per-session view, the scheduler's log, the code host's failed-run logs.
- Listing existing improvement tickets with the code host's tool to find duplicates, and reading how one was closed.
- Adding a new small fix as a comment on an open small-fixes ticket.
- Choosing the repository by where the fix is made, and one ticket in each when a finding needs two. (The new design: a suggestion names its project and, where the project has several, the repository it works in.)
- Creating the improvement label when a repository lacks it.
- A footer telling the owner how to queue a suggestion or ask about it first.
- Saving the report and the summary as files in the day's folder.

### Pile 3. Not ported: specific to one project or machine

- The owner's own interactive sessions on the server counting as runs.
- A note that the owner's time zone is ahead of the date used to name the day's folder.
- The named machines whose hardware might explain slow checks.
- The folder on one server whose contents must never be quoted.

## Its prototype command

### Pile 1. Ported

| Rule | Where it lives now |
|---|---|
| A prototype is static files and ships nothing. | `prototypes.md` › Prototypes |
| Two to five screens, phone-sized, with sample data and nothing behind it. | `prototypes.md` › Prototypes |
| The settings the owner may want to flip are added as named settings, such as the options of a decision. | `adjustments.md` (the paragraph inside Prototypes), `prototypes.md` › Prototypes |
| Local files only, and nothing private in sample data. | `prototypes.md` › Prototypes |
| For something that exists already, only what is needed (a stylesheet, a palette) is copied into the folder. | `prototypes.md` › Prototypes |
| The owner is given the link and a screenshot, and told which settings to try. | `prototypes.md` › Prototypes, `prototype-first.md` › A prototype first |
| On feedback a new revision is made from the last; one the owner has seen is never edited. | `prototypes.md` › Prototypes |
| Never a deployment, a change or an edit to a project's code from a prototype; if it grows into real work, the owner decides on a ticket. | `prototypes.md` › Prototypes, `explore.md` › What you may not do |

### Pile 2. Dropped: the Engine does it now, or the new design decides otherwise

- Naming a prototype by a space and a key taken from the factory's list of projects.
- A script that makes the next revision's folder and prints its address.
- A script that checks a prototype, with at most three attempts to fix what it reports.

## Its live preview command

### Pile 1. Ported

| Rule | Where it lives now |
|---|---|
| A preview uses development servers only: never live data or secrets. | `owner.md` › Working for the owner |
| When something does not load, say what was checked and do not guess. | `owner.md` › Working for the owner |
| Working with the owner in conversation, with no ticket and no change until they say to ship. | Waits for a way to work with the owner live, outside a ticket. |
| Each edit is kept small so the owner sees it at once; a screenshot after each significant change; one or two lines on what changed. | Waits for the same. |

### Pile 2. Dropped: the Engine does it now, or the new design decides otherwise

- Working in a folder and branch made for the preview, committing locally and not pushing until shipping.
- Shipping from a preview: opening a ticket that states the intent, renaming the branch, then following the ship rules.
- Stopping without shipping: pushing first, and never deleting a working folder that holds unpushed work.

### Pile 3. Not ported: specific to one project or machine

- A live preview of one named project at one address, one session at a time.
- The scripts that start, stop and report on that preview, and its lock, which is never taken over without asking.

## Its instructions for adding a repository

### Pile 1. Ported

| Rule | Where it lives now |
|---|---|
| The output of a setup step is kept and shown as the change's evidence. | `ship.md` › Evidence |
| When a step needs the owner, the failing step and its output are put to them, and the agent waits. | `asking.md` › Asking the owner |

### Pile 2. Dropped: the Engine does it now, or the new design decides otherwise

- Checking a repository's connection (collaborator, notification settings, a fresh delivery) and reporting drift.
- Adding a repository as a ticket in the factory's own repository whose code change is one registration entry.
- A script that accepts the invitation, sets up notifications, verifies a delivery and prepares the entry.
- Confirming an already registered repository and closing its ticket.
- The scheduler verifying the clone, the labels and a delivery after the owner merges.

### Pile 3. Not ported: specific to one project or machine

- Which server and which agent account do the work, and where the credential for adding repositories stays.
- A paste-ready prompt for setting up one install's tunnel and web UI.
- Telling the owner that the machine that builds a program for a phone is set up separately.

## Its shipping rules

### Pile 1. Ported

| Rule | Where it lives now |
|---|---|
| Tickets hold intent; the conversation with the owner happens apart from the ticket's text. | `ship.md` › The work, in order, `asking.md` › Asking the owner |
| A change that touches the safety floor waits for the owner whatever the ticket says. | `change.md` › Your branch and your change. The Engine decides; the agent is told what is on the floor, to touch it only when the ticket needs it, and to say which it touched. |
| Weaker tests count as a safety matter: deleted tests, new skips or expected failures, changed baselines or recorded data. | `change.md` › Checks |
| A branch with an earlier session's work, or an open change, is continued. | `change.md` › Your branch and your change |
| Every change carries the agent's evidence: screenshots of what changed, before and after scores for a pipeline change, before and after measurements for a change with no screen. | `ship.md` › Evidence |
| After each push the agent ends its turn; it does not wait for the checks. | `change.md` › Checks |
| The agent never merges. | `change.md` › Your branch and your change |
| A choice's wording is kept short, with more said above it. | `asking.md` › Asking the owner |
| A choice is never written when there is nothing to decide. | `asking.md` › Asking the owner |
| A question that blocks the work is a question, never a choice left behind. | `asking.md` › Asking the owner |
| A ticket marked prototype-first gets a prototype before any code. | `prototype-first.md` › A prototype first |
| The prototype is posted with a screenshot, what to try and "build it like this?", and the agent waits with no branch or change yet. | `prototype-first.md` › A prototype first |
| "Build it" continues to a change whose evidence says what was agreed; any other reply makes a new revision and asks again. | `prototype-first.md` › A prototype first |
| A prototype is never committed to the repository. | `prototypes.md` › Prototypes |
| A planning session finds the facts itself and asks the decisions in rounds: every question it can ask now, numbered, each with a recommended answer worded so that "yes" accepts it. | `plan.md` › The interview |
| Each round is kept with what is settled so far, so a fresh session carries on if this one is closed. | `plan.md` › The interview |
| When nothing is left to ask, the agent sums up and waits for the owner to confirm before writing anything. | `plan.md` › The work, in order |
| The spec is written as a change the owner approves, and the work is filed as draft tickets that each start with the spec's path. | `plan.md` › The spec, `plan.md` › The draft tickets |
| A plan that came from an idea lists what the idea settled from the first round and asks only what is open, reopening a choice only for a fact that breaks it. | `plan.md` › Settled and open |
| The prototype's screens go into the spec's "done when" and into the draft tickets that build them. | `plan.md` › The spec, `plan.md` › The draft tickets |
| A planning session writes no code, and its change's evidence is "not applicable, a spec". | `plan.md` › opening, `plan.md` › The work, in order |
| A follow-up's change starts by saying it follows the earlier one. | `follow-up.md` › A follow-up |
| A small change to an open change is rework on it; a new piece of work is a new ticket. | `follow-up.md` › A follow-up, `change.md` › Scope |
| The owner does not read code, so the picture is how they judge what the agent called done. | `ship.md` › Evidence |
| Evidence is the agent's claim, not proof; the checks decide pass or fail. | `ship.md` › Evidence |
| The repository's own instructions say how to run what it builds and how to capture. | `ship.md` › The work, in order |
| Capture while working, not afterwards. | `ship.md` › Evidence |
| A change someone can see: a screenshot of the changed screen; a flow or movement: a short recording. | `ship.md` › Evidence |
| A change in a pipeline or an export: its visible output. | `ship.md` › Evidence |
| A change with no screen: the same command, run or log on the main branch and on the branch, side by side. | `ship.md` › Evidence |
| Existing behaviour: the before from the main branch before any code changes, then the after; same screen, same data, same window size. New behaviour: the after only. | `ship.md` › Evidence |
| Attach, do not commit: evidence never goes into the branch. | `ship.md` › Evidence |
| Recordings are kept short. | `ship.md` › Evidence |
| The claim is stated in an evidence section: one word (Done, Partly, Not done), each picture with what it shows and what was concluded, the commands run, and what was not seen or could not be checked. | `ship.md` › Evidence |
| When it is not working, say so and still show it, marked as not working, and ask the owner. | `ship.md` › Evidence |
| A claim of success that the evidence contradicts is the worst outcome. | `owner.md` › Working for the owner |
| An agent that stops without a change posts the same evidence on the ticket. | `ship.md` › Evidence |
| Not applicable only when nothing behaves differently; it is written with its reason, the section is never left out, and "no screen" is not a reason. | `ship.md` › Evidence |
| Claims of speed, cost or quota are measured, never estimated: the same workload on both sides, the same way, both numbers in a table, more than one run when the numbers vary. | `ship.md` › Evidence |
| Where the before already exists in the record of past runs, compare with those real runs. | Waits for a way to read the code host's record of past runs. |
| A behaviour fix shows the real output with the fault before and the same output after; a test that fails before and passes after counts. | `ship.md` › Evidence |
| When the after can only be seen once merged: measure the closest stand-in, claim Partly, say where and when the real after will show, and never claim Done on an expected number. | `ship.md` › Evidence |
| Whenever the agent needs the owner, it also says what it saw, with the pictures, so the owner can judge without opening the change. | `asking.md` › Asking the owner |
| Rework attaches new evidence and updates the claim; an old claim is never left beside new code. | `change.md` › Your branch and your change, `change.md` › Scope |
| Which commands to run on a second build machine is for the repository's own instructions to say. | `guide.md` › The `factory` command |
| One command is the only way onto another machine: it copies the working folder to the ticket's own folder there and runs the command; agents cannot log in. | `guide.md` › The `factory` command |
| When the machine is taken, the command says at once what holds it and how many are ahead. | `guide.md` › The `factory` command |
| A waiting job is never polled with process listings, sleep or log-following loops. | `guide.md` › The `factory` command |
| While a job waits its turn, the wait costs the session nothing. | `guide.md` › The `factory` command |
| Agents never start a release or a deploy. | `owner.md` › Working for the owner |
| A setting only the owner may change is asked for in a form they can act on at once. | `asking.md` › Asking the owner |

### Pile 4. Ported, with a reference removed

| Rule | Where it lives now |
|---|---|
| A choice left for the owner when the work is finished: a part not done, an option to pick, a follow-up recommended. | `asking.md` › Asking the owner |
| A choice lists its options in short labels, with one for doing nothing when that is an answer. | `asking.md` › Asking the owner |
| A ticket marked for planning holds an idea, not work, and its session interviews the owner. | `plan.md` › opening |
| A follow-up does only what the owner's comments since the merge ask for. | `follow-up.md` › A follow-up |
| A change says what the agent claims and shows what it saw, whether or not the work succeeded. | `ship.md` › Evidence |
| Evidence is required in every repository and on every change, whether or not it needs approval. | `ship.md` › The work, in order |
| A change with no screen still changes something that can be run, timed or read, and shows that before and after. | `ship.md` › Evidence |
| The pattern for a speed claim: the same checks, timed on the main branch and on the branch. | `ship.md` › Evidence |
| A failing test the change does not touch is checked against the main branch first, and fixed in a ticket of its own, not in this branch. | `change.md` › Checks |
| Long jobs on another machine run while the agent does other work. | `guide.md` › The `factory` command |
| A branch is brought up to date by a merge, never a rebase; asked to rebase, the agent merges and says so. | `change.md` › Your branch and your change |
| Sent back for a conflict, the agent merges the main branch, settles the conflict, reruns the checks and pushes, and changes nothing else. | `change.md` › Your branch and your change |
| The agent ends its turn after each push, because waiting on checks was a large share of agents' time. | `change.md` › Checks |
| A background command left running keeps a finished session looking busy and holds up the tickets behind it. | `change.md` › Before you end a turn |
| When the same test fails on the main branch too, the agent does not fix it in its own branch. | `change.md` › Checks |

### Pile 2. Dropped: the Engine does it now, or the new design decides otherwise

- The label names, their meanings, a file that defines them, and the scheduler keeping them in every repository.
- Which labels are the owner's to set and which only the scheduler sets, and the order they move through.
- Writing a ticket's dependencies as lines in its text.
- A change merging by itself once its checks pass, unless its ticket asks for approval or it touches the safety floor.
- Only the owner's own action merging an approval change, and agents never removing the approval mark.
- Removing approval from a ticket affecting only changes opened afterwards.
- The list of what is on the safety floor, and each repository's own list in a file that is itself on the floor. (The new design: a project's own list is kept in the Console, and no file of a repository holds it.)
- Visible changes to the interface not being on the floor.
- The pipelines every repository carries: one that checks, one that classifies a change against the floor, one that merges, one that deploys.
- How a session is named, and the owner being given a way into it only when they are needed.
- Replying where the owner asked, with the scheduler passing each comment's link.
- Posting a question on the ticket too, so it survives if the session ends.
- How to tell that a repository has no checks.
- Stopping after three failed rounds of checks.
- A session started by hand watching its checks in the background, because a foreground wait is cut off by the agent program.
- The scheduler removing a working folder only when its ticket is closed and its work is pushed, keeping and reporting unpushed work.
- The scheduler stopping leftover containers and processes before removing a working folder, and a daily sweep.
- The fixed one-line form of a choice and the buttons the web UI makes of it.
- A pick on a finished ticket coming back to the agent as the owner's reply.
- The ticket's page showing the agent's last word.
- The ticket's page not yet showing the prototype, and settings not travelling back for tickets. (They do now.)
- The owner answering a planning round with "yes to all" and one box for changes in the web UI.
- The plan ticket closing on merge, merging the spec being the owner's yes, and one button queueing all its drafts.
- A plan written in the web UI being the same kind of ticket.
- The hidden marker on a plan that came from an idea.
- The owner reopening a merged ticket and commenting, with no label, to start a follow-up.
- A follow-up's branch being new and numbered, and its change closing the ticket again.
- A follow-up merging under the same rules as the original.
- Only a change merged after the session started counting as that session's work.
- Only the owner's reopen counting, and only for a recently merged ticket.
- Clearing a stale working label when a session is stopped, and on a timer.
- Uploading evidence with the code host's own attach commands.
- One job at a time on a machine, each job's wait and run time logged, and the order in which kinds of job wait.
- The scheduler's loop: a session for each queued ticket up to a limit, priority first, a blocked ticket waiting.
- Every notification opening the page it is about.
- A session waiting on the owner holding no slot, being closed after a day, and a later answer starting a fresh one.
- A session being stopped after a fixed working time.
- A session waiting for a machine's lock holding no slot, with the wait not counted as working time.
- A session that ends by itself without a change having its work pushed and being restarted once.
- A change that conflicts with the main branch being sent back once per commit.
- An approval change the owner has not approved being held instead of updated each time the main branch moves, and updated when queued work waits on it.
- A session on a bare change running under the same permission settings as a ticket's.
- A session parked while its checks run, resumed with the result ahead of new tickets.
- When an idle session counts as done, and the scheduler closing its ticket.
- A busy session whose change merged and which has been silent for ten minutes counting as done.
- The owner's comments being answers with no label needed, and where each is routed.
- A change with no ticket being queued by the owner's comment.
- A usage limit being read only from the agent program's own record, the hold that follows, and when it lifts.
- Choosing the agent program, model and effort per ticket or per kind of work.
- A session that died because its account changed being closed and its ticket queued again.
- Pausing the queue from a control ticket, and a morning report posted there.
- An agent that never started pausing the queue, and what counts as never started.
- Changes stacked on another open change: when one may start, its base, its promotion when the parent merges.
- A timer that reports merges into branches other than the main one.
- The scheduler watching deploy runs from outside and alerting on one that is stuck or failed. (The new design: the Engine watches everything that ran on the main branch for a merge's commit, and does not know which run is a deploy.)
- The scheduler reading the newest result of the checks on the main branch, showing it, and alerting once when it turns red.
- Sessions running in a mode where nothing asks for permission and anything not allowed is refused.
- A deny-list of commands: pushing to the main branch, force pushes, merging, reading credentials, raising privilege, logging in to other machines.
- Prompts kept where agents can edit them through a change the owner approves.

### Pile 3. Not ported: specific to one project or machine

- A ticket mode that installs each round's build on the owner's own phone as a separate copy of the program, and removes it when the ticket closes.
- One repository's own check on which tickets a change closes, and its checks also running on every push to its main branch.
- A deploy that runs on the machine that serves what is live.
- The server's setup being applied from the repository after a merge, and what still needs the owner.
- One platform's projects having evidence rules of their own: a screenshot of each changed screen and a recording of the changed flow.
- The wrapper's sub-commands for a ticket's own simulator, its screenshots and recordings, and the owner's phone.
- Only one simulator running at a time, another job shutting it down, and starting it taking the build lock.
- Passing a per-ticket folder for build products to one build tool, with other caches shared.
- The review modes of one platform's tickets, chosen by the owner.
- A nightly run of the full interface tests on the main branch, started at a set local time, keeping its screenshots for agents' before pictures.
- Releases of one project coming only from the owner starting its release pipeline.
- The owner's phone having to be reachable on the home network.
- A third machine's lock for a desktop program working like the build lock.
- The server's memory and disk alarms, and nothing starting when memory is low.
- A separate tool that switches between the owner's accounts, and the host machine's part in it.
- Where the queue's own machinery is documented for one server.
- The code host refusing one account a view of the deploy machine's state, and the file the scheduler keeps its state in.
- The server's network isolation being the real boundary behind the deny-list.

## Its prototype rules

### Pile 1. Ported

| Rule | Where it lives now |
|---|---|
| A prototype is static files that show how something could look and feel: a phone-sized clickable flow of two to five screens, with sample data and nothing behind it. | `prototypes.md` › Prototypes |
| It ships nothing: no deployment, no change, no edit to a project's code. | `prototypes.md` › Prototypes |
| A sketch is the cheapest and is enough when a picture settles it; a prototype is for when trying it settles more. | `prototypes.md` › Prototypes, `explore.md` › Pictures |
| To compare options: one prototype with the options as a setting; one per option only when the directions are very different. | `prototypes.md` › Prototypes |
| A script the page includes records a named setting and applies settings sent back; the settings travel with the owner's reply, with no agent turn needed. | `adjustments.md` (the paragraph inside Prototypes) |
| Local files only: nothing loaded from a project or anywhere else; what is needed is copied in. | `prototypes.md` › Prototypes |
| Nothing private in sample data: no real names, emails, tokens, customer data or live data. | `prototypes.md` › Prototypes |
| A revision the owner has seen is never edited; a new one is made. | `prototypes.md` › Prototypes |
| Every "ready to build" finding includes a prototype of the core experience. | `explore.md` › When the idea is ready |
| A ticket marked prototype-first makes its session show a prototype and wait for the owner's reaction before building. | `prototype-first.md` › A prototype first |
| When the owner discusses something whose look or feel matters, a prototype is offered in one line. | Waits for a way to talk with the owner outside a ticket. The rule for when a prototype is worth making is in `prototypes.md`, and `guide.md` tells every kind of session to consider one. |

### Pile 2. Dropped: the Engine does it now, or the new design decides otherwise

- The folder layout of prototypes by space, key and revision.
- The ideas' prototypes living on a branch of the ideas repository that only the scheduler commits and pushes.
- Scripts that make a revision, check it in a headless phone-sized browser, and print its address.
- A starting template: a phone frame with two screens, a tab bar and one example setting.
- A strip that shows the settings when a prototype is opened by itself.
- Limits on a prototype's files, size, file types and settings.
- A strict content policy on every response, which a prototype cannot loosen.
- An exploring agent having no shell and writing only into its idea's prototype folder, inside a sandbox. (The new design gives it a session like any other.)
- The scheduler checking, committing and posting an exploring agent's prototype.

### Pile 3. Not ported: specific to one project or machine

- The address prototypes are served at, the login in front of it, and that it shares a site with what is live.
- A live preview of one real project as another way to show something.
- A copy of a build on the owner's phone as another way to show something.
- The folder on one server where prototypes are kept, made by its setup script.
- The owner's one-time steps for the prototype server, and the commands that check its service.

## Its ideas rules

### Pile 1. Ported

| Rule | Where it lives now |
|---|---|
| A round may carry up to four pictures the agent draws, each with a caption and the option it shows. | `explore.md` › Pictures. Partly, as in the explore instructions. |
| When a picture is missing, the words still compare the options. | `explore.md` › Pictures |
| Each round carries the agent's brief, rewritten every round, with the choices made and turned down and their reasons. | `explore.md` › The brief |
| A session that expired, or a change of agent, starts from the brief without the owner explaining again. | `explore.md` › Each round, in order |
| The owner decides whether to pursue an idea; nothing is handed on automatically. | `explore.md` › What you may not do |
| A skipped question is not settled, is listed for the plan, and is never asked again. | `explore.md` › The owner's reply |
| A thought is not feedback on the open card: the agent works it in and asks the open question again, revised if the thought changes it. | `explore.md` › The owner's reply |
| After "move on to a prototype", the next round is a ready finding with a prototype and an assumption for each open point. | `explore.md` › The owner's reply |

### Pile 2. Dropped: the Engine does it now, or the new design decides otherwise

- An idea being one issue in a repository apart from every project, and every loop that ships reading only the projects.
- Refusing an idea outside the ideas repository, or one whose registration conflicts, so that it never falls through to shipping.
- Ideas having a page of their own and never showing among tickets.
- Saving an idea from one sentence, with a derived title, an optional related project and a picked agent.
- Starting an exploration, the agent reading only a brief the scheduler writes, and the scheduler posting each round.
- A decision waiting on the owner and a finding ending quietly.
- Ideas never reaching change lookups, restarts, merges or deploys.
- The decision card's actions (choose, discuss, ask for a revision), one alert per decision, and a stale choice settling nothing.
- Shelving and resuming an idea.
- Holding a round's pictures to an allow-list and showing them side by side, each version with its own.
- Copying or downloading the brief.
- Skip, thought and move-on as kinds of reply with hidden markers, and the scheduler refusing rounds that ignore them. (They now reach the agent as the owner's words.)
- A reply's hidden line carrying the prototype's settings.
- "Build it": the confirm sheet, the calls behind it, closing the idea and marking it pursued.
- The handover as a ticket's text in a fixed order, ending in a marker.

### Pile 3. Not ported: specific to one project or machine

- The owner's one-time setup of one install's ideas repository: its name, the agent account's role in it, and the web UI's token.

## Its standing instructions for agents

### Pile 1. Ported

| Rule | Where it lives now |
|---|---|
| Use the glossary's words. | `plan.md` › The spec |
| What a repository needs is installed inside its own folder, not system-wide. | `change.md` › Before you end a turn |
| Never connect to anything live and never deploy by hand; reaching users is the repository's own pipeline, after a merge. | `owner.md` › Working for the owner |
| Never print, copy or commit tokens or keys. | `owner.md` › Working for the owner |
| What is blocked on purpose is not worked round; the agent asks instead. | `guide.md` › The `factory` command |
| When something is needed that only the owner can get, the agent writes exactly what is needed, the background and what to report back, ready to use. | `asking.md` › Asking the owner |
| A repository's matters are documented in the repository's own docs, following its instructions. | `plan.md` › The spec |
| Stop and ask for: a product or visual judgement, a new dependency, anything that costs money, anything that touches what is live. | `asking.md` › Asking the owner |
| Report results faithfully, with the commands run and their output. | `owner.md` › Working for the owner |
| Questions go to the owner and the agent waits for the answer. | `guide.md` › The `factory` command, `asking.md` › Asking the owner |
| The agent never merges. | `change.md` › Your branch and your change |
| A prototype is offered in one line when look or feel matters. | Waits for a way to talk with the owner outside a ticket, as in the prototype rules. |

### Pile 4. Ported, with a reference removed

| Rule | Where it lives now |
|---|---|
| The repository's own instructions are opened in full, not skimmed or searched, before anything else in the repository. | `ship.md` › The work, in order, `plan.md` › The work, in order |
| A server started in the background is stopped by its port or its process id, never by matching a pattern, which also matches the shell that runs the command. | `change.md` › Before you end a turn |

### Pile 2. Dropped: the Engine does it now, or the new design decides otherwise

- Acting as the agent's own account, never as the owner.
- Every change going through a branch and a change, and never pushing to the main branch.
- The loop in short: queued tickets, a scheduler that starts sessions, a limit on how many work at once.
- Never removing the approval label.

### Pile 3. Not ported: specific to one project or machine

- Reading one install's current milestone plan before changing the factory itself.
- The name of the server, its operating system and its folder layout.
- A second machine for one platform's builds and a third for a desktop program's checks, each reached by its own wrapper command.
- The tools installed on the server.
- Changes to the server's setup going into one setup script that must stay safe to run again.
- The commands for working with images and video on that server.
- A helper that starts a sample copy of the web UI for screenshots.
- Never working in the scheduler's live checkout; making a separate working folder for factory changes.
- The name of a notification topic that must stay secret.
- What the server's network can and cannot reach.
- A session on the host machine being allowed to log in to the server and look around.
- Asking the host machine's agent for something by a prompt the owner pastes.
- One agent program loading a repository's instructions only when a particular tool touches a file there.
- The factory's own changes always needing approval.

## Rules that wait for something not built

Each is a pile 1 rule. What still holds without the missing piece is in the prompts; nothing was
invented to stand in for it.

| Rule | From | What it waits for |
|---|---|---|
| When the owner's answer changes what was asked for, the ticket's own text is brought up to date so it stays true. | The first factory's ship instructions | Partly: the agent states what was agreed at the top of the change. Waits for a way to edit the ticket's text. |
| A failing test the change does not touch is looked up on the main branch before anything is fixed. | The first factory's ship instructions | Partly: the agent runs it on the main branch locally. Waits for a way to read the checks of the main branch and of other changes. |
| Failed checks are run again once, to tell a check that fails at random from a real break; a second run that passes is not a failed round. | The first factory's ship instructions | Waits for a way to run a change's failed checks again. |
| A decision asked again in a new version keeps its identity and counts its versions. | Its explore instructions | Partly: the new round says in its summary what changed. Waits for a decision that keeps its identity from one round to the next. |
| A picture only when seeing settles more than reading; at most four a round, ideally one per option. | Its explore instructions | Partly: a picture is attached to the ticket as an image. Waits for pictures that belong to a round and to its options. |
| The idea's prototype is looked at before the first round: its files read, its screens captured, its screens, flow and chosen settings listed. | Its planning (interview) instructions | Partly: the prototype is the reference when the brief describes it. Waits for the plan ticket to name the idea's prototype and give the planning session its files. |
| A draft is marked for the owner's approval only when the owner asked for that in the rounds. | Its planning (interview) instructions | Partly: the draft says so in its first line. Waits for a way to mark a draft for approval when filing it. |
| On rework the spec and the draft tickets are changed to match, pushed, and what changed is said. | Its planning (interview) instructions | Partly: the spec is changed; the agent reports which drafts no longer match. Waits for a way to edit or withdraw a draft already filed. |
| Context not loaded: sessions that worked in a repository without reading its rules. | Its run review instructions | Waits for the review to be given each session's own record of what it read and ran. |
| Token waste: outsized results, the same thing read again and again, slow starts; with what it cost and what would have avoided it. | Its run review instructions | Partly: tickets that used far more turns or tokens than others. Waits for the per-step record. |
| Missing tooling: the same hand-written script or chain of commands across sessions. | Its run review instructions | Waits for the same per-step record. |
| A ticket the owner wrote covers a finding just the same. | Its run review instructions | Waits for the report to list the owner's own open tickets, not only earlier suggestions. |
| Working with the owner in conversation, with no ticket and no change until they say to ship. | Its live preview command | Waits for a way to work with the owner live, outside a ticket. |
| Each edit is kept small so the owner sees it at once; a screenshot after each significant change; one or two lines on what changed. | Its live preview command | Waits for the same. |
| Where the before already exists in the record of past runs, compare with those real runs. | Its shipping rules | Waits for a way to read the code host's record of past runs. |
| When the owner discusses something whose look or feel matters, a prototype is offered in one line. | Its prototype rules | Waits for a way to talk with the owner outside a ticket. The rule for when a prototype is worth making is in `prototypes.md`, and `guide.md` tells every kind of session to consider one. |
| A prototype is offered in one line when look or feel matters. | Its standing instructions for agents | Waits for a way to talk with the owner outside a ticket, as in the prototype rules. |

## Pile 3 rules left out of this file

None. Every rule that is specific to one project or machine could be described in general words, and
is listed above under its source.
