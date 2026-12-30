---
title: Evidence
terms:
  - Evidence
  - Evidence scope
  - Evidence gap
  - Assessment
  - Baseline
  - Comparison
  - Freshness
  - Evidence browser
  - Upload token
covers:
  - engine/factory/prompts/ship.md
  - engine/factory/prompts/change.md
  - engine/factory/prompts/follow-up.md
  - engine/factory/prompts/asking.md
  - console/src/components/evidence-summary.tsx
  - engine/factory/work.py
  - engine/factory/store/migrations/040_evidence_scope.sql
  - console/src/bench/preview.tsx
  - engine/factory/designs.py
  - engine/factory/store/migrations/039_agreed_designs.sql
  - console/src/components/evidence-comparison.tsx
  - console/src/components/criteria-review.tsx
  - console/src/lib/evidence.ts
  - engine/factory/modules/github/uploads.py
  - engine/factory/evidence.py
  - engine/factory/sessions.py
  - engine/factory/stream.py
  - console/src/pages/ticket.tsx
  - console/src/components/evidence-version.tsx
  - console/src/components/evidence-viewer.tsx
  - console/src/lib/api.ts
  - engine/factory/criteria.py
  - engine/factory/cli.py
  - engine/factory/api/session.py
  - engine/factory/api/console.py
  - engine/factory/store/migrations/038_evidence.sql
  - engine/factory/modules/browser/
  - deploy/browser.Dockerfile
  - deploy/browser/
---

# Evidence

## What it is

**Evidence** is what an agent attaches to back its claim about its work: a picture, a short
recording, or the output of a command, each with a caption. It is the agent's claim, not proof.
The checks decide pass or fail.

Keep [project variable](../guides/project-variables.md) values out of screenshots, recordings
and command output. The evidence browser gets no variables of its own, but it can show
anything the application displays. Check the file before sharing it.

You see evidence in two places:

- under **Evidence** on the ticket's page in the Console, with a preview on the ticket’s Bench card
- in the text of the ticket's pull request, under the heading Evidence.

On a ticket with named criteria, open a file directly from its row in **Criteria**.
Choose **Compare** for a linked pair, **Design** for an agreed snapshot beside the build,
**Recording** for playback or **Output** for plain text. The **Evidence** tab groups all
attachments, including those that no row cites. In the compact review, open **View all
evidence**, then tap a picture or press **Full screen** on a recording. Swipe sideways from a single file or use
the arrow keys to move through the gallery. Tap a single picture to show or hide its caption.
Back, Escape and the cross return you to the item you opened.

The **evidence browser** is a browser the factory starts beside a session, so that its agent can
take a picture or a recording of the web pages it is serving.

An **upload token** is a personal access token of your own that you may give a GitHub connection.
The factory uses it for one thing: to upload a picture to GitHub, so that the pull request can
show it.

## Why it exists

You never read the code. You judge a result from what the agent shows you, so the agent needs a
way to show it, and you need to see it where you already look.

A picture can come from three places, and all three end the same way:

| What is shown | Where it runs | How the picture is taken |
| --- | --- | --- |
| Web pages the session serves | In the agent's session, on the server | The evidence browser |
| A desktop program | On a connected Windows or Mac machine | A picture of that machine's desktop |
| A program on a phone | In a simulator on a connected Mac | The simulator's own screenshot command, run in a job |

Each ends as a file in the session's working copy. The agent attaches it to the ticket and never
commits it. [Connected machines](connected-machines.md) covers the second and third rows.

The browser has an image of its own. That keeps the workbench small, and no repository's own
image ever has to carry a browser.

## How it works

### What the shipping agent reports

The agent reads the private review before it starts and again when it resumes. It keeps
capture records as it works, attaches the files and opens the change. Only then is there
a revision to assess. The agent checks the full commit ID and the current wording of each
criterion before linking files to its claims. It declares the scope when reporting done.

| Work | What you should see |
| --- | --- |
| Existing reading list | A picture from main linked to the new phone picture, with a recording of refresh. |
| New search screen | An After picture or recording. There was no previous screen to capture. |
| Order check | Command output listing the books. A changed command can have paired text results. |
| Spelling correction only | A reason evidence does not apply, both in the private report and under Evidence on the change. |

After a fix the agent checks what changed, captures affected results again and explains
any [reuse](#explaining-reuse) for the new target. For example, the picture from main can
stay as the baseline for a second picture. A recording of unchanged refresh behaviour
can still help, with its original version visible. The agent reports any gaps again,
including a device it could not try. A reopened ticket keeps the earlier files and
assessments as history. The new round needs its own baseline and assessments.

The public **Evidence** section still gives the overall claim, safe observations,
commands, results and limits. The private review stays in the Console. An older client
can still attach files with captions and report in words. Missing labels, scope and
assessments stay unknown or unassessed.

### A picture of a web page

An agent asks through the `factory` command. There are three commands:

- `factory screenshot` saves one picture of one page. It takes a named size (`phone`, `tablet`,
  `desktop`) or a width and height, and can take the whole page.
- `factory record` saves a recording of a short flow: open an address, click, type, press a key,
  hover, wait. It takes 40 steps and 80 seconds at most. When a step fails, the recording up to
  that step is still saved.
- `factory browser` gives the address of a running browser that the agent's own test script can
  connect to, for a flow too involved for a few steps.

This is what happens:

1. **The Engine starts the browser the first time a session asks.** It is a container of its own,
   started from the browser image, beside the session's container.
2. **It shares the session's network.** So `localhost` in the browser is the server the agent
   started in its session.
3. **It holds nothing.** It is given no working copy, no account folder and no Docker socket. It
   runs as an ordinary user, with every capability dropped, no way to gain new ones, and a limit
   on processes, as a session's container does.
4. **The Engine takes the picture out.** The picture comes back as the answer to a command. The
   `factory` command then writes the file, inside the session's own container.
5. **The browser goes** when its session's container goes, and when nothing has asked for it for
   15 minutes. The next ask starts a fresh one.

The browser has a memory limit of its own, 1024 MB unless you change it. A browser that runs out
of memory fails that one picture, with a message that says so. The agent's turn carries on.

A run review cannot use these commands. It reads the factory's record and runs nothing of any
project.

### What a file shows

Every attachment has an ID. A **baseline** is the Before file the agent links to an After
by ID. Two pictures called `phone.png` can show different things. The agent can link a new
result to the same baseline after a fix. Text output can be paired just like pictures.
An attachment without a role stays unclassified, whatever its name, caption or place in the list.

The agent can say which scenario it ran, where and when it captured the file, which prototype
it refers to and which code it ran. These are the agent's claims. A prototype revision is
separate from a Git commit. Referring to a revision neither chooses it for you nor uploads
its snapshot. A changed working copy can name the commit it started from. That commit alone
cannot tell you what was running.

The signed-in Console receives these details with the ticket. The agent can read them again
with `factory evidence list`, including after a restart. They stay out of the pull request,
issue sync and script API responses. The original file, its name and its caption still follow
the rules below.

### Review the design

Open **Evidence** to see the groups that have something to show.

- **What we agreed** links to the [agreed design](ideas-and-prototypes.md#choose-the-agreed-design).
  Check the adjustments beside the original picture. A snapshot can predate them.
- **What we built** shows the agent’s After files and the Before files they use.
  Choose **Design vs Built** to compare a linked snapshot with the result. If the result
  also has a baseline, switch to **Before vs After** in the viewer. A prototype alone
  carries no agreement. A missing snapshot leaves the implementation available.
- **How we checked it** holds verification files, including links to command output.
  Files without a role keep their **Unclassified** label.

Choose **Earlier evidence** below the criteria to open the history in **Evidence**.
One list holds superseded reports, previous wording, files and earlier references, newest
first. A report keeps its own round and revision. Opening a file and returning with Back
or Close keeps you on the same tab and control.
A reused recording and a baseline still in use stay visible. Four active attachments and
two earlier pictures count as six files. A pair and two design references add none.

The ticket and Bench prefer a clean match, then a result the agent explained reusing,
then an earlier or uncertain result with its limitation. Look for an output link when
there is no picture. A prototype never represents the build.

### Compare two files

A **comparison** shows one After with the Before the agent linked to it. The name comes
from the scenario, or the two file IDs if there is no scenario. For example, if the agent
links pictures from A and B to the same picture from main, you see two comparisons.
The Evidence count is three files. Without a link the files stay separate, even if their
names and captions match.

Choose **Compare** on the ticket. Each side has its own caption and **Original** link.
Source labels describe what the agent reported at capture. Use the arrows at the top
to move to another gallery entry.

- **Pictures.** Equal-sized pictures open with a divider. Drag anywhere on the picture.
  With the divider focused, use the arrow keys to move it, or Home and End to reach
  the edges. **Before** and **After** show each side in place. **Divider** remembers
  where you left the line. If the layouts don't line up, use **View separately** on
  a phone or **Both** on a larger screen. Different sizes open separately automatically.
- **Recordings.** Play, pause or seek both together. If the lengths differ, a recording
  can't play or the two drift apart, the viewer explains why and gives each its own
  controls. Leaving the comparison stops both.
- **Output.** Read plain text above and below on a phone or side by side on a larger
  screen. The viewer displays markup literally. Use the original links for text over
  128 KiB and other file types.

### Which revision a result shows

**Freshness** tells you how the agent's reported capture relates to the revision you are
reviewing. Read the label in the row or open **Evidence**. In the full-screen
viewer, tap a single picture for its caption. A comparison shows both captions and labels. The short versions identify commits. Foreman compares
the full IDs. The labels describe After files and verification output independently of checks.

| Label | What it tells you |
| --- | --- |
| No change open yet | You can see what the agent captured. There is no revision to compare it with in this round. |
| Matches | The agent reported a clean working copy at exactly the revision shown. A check can still fail. |
| Different revision | The file came from another commit. Both versions are shown. |
| Changed working copy | The agent ran with edits. A base version only tells you where those edits started. |
| Unknown origin | The agent supplied no usable capture version. |
| Agent confirmed reuse | The agent explained why a clean capture from a different commit still applies. Read the reason beside the two versions. |
| Captured in an earlier round | The file belongs to previous work on this ticket, even if the version is the same. |

A Before or prototype is a reference. Files without a role stay **Unclassified**.
When the agent pushes or Foreman merges main into the branch, the open ticket flags the new
revision. An open viewer stays on the same file. Previous reuse ends, and its explanation
stays in the history. A completed ticket keeps its final reviewed revision. Reopening starts
a round without a target until its own change opens. A separate follow-up starts empty.

### Explaining reuse

Suppose a recording showed three books staying in order on refresh. The next commit changed
only the test setup. After the push, the agent can check the full target ID and explain why
the recording still applies. Here the recording has ID 19.

```sh
factory evidence list --review
factory evidence reuse 19 --target b493fe12b493fe12b493fe12b493fe12b493fe12 --reason "Only the test setup changed. Refresh still uses the same book order."
```

The explanation stays private. It changes no approval, starts no work and sends no file or
caption to the code host. The agent can read the history after resuming. If the change moved,
the request is refused. Review the new revision before explaining reuse again.

### Recording a capture

Use the version and time at capture, even if the attachment follows a push. For example, with
the reading list running from a clean copy of main, the agent can save a local record beside
the picture. The following example assumes the first attachment returns ID 17.

```sh
factory screenshot http://localhost:3000 --size phone --to main.png --capture main.json --clean "$(git rev-parse HEAD)"
factory evidence add main.png --capture main.json --role before --scenario "Reading list on phone" --caption "No progress shown."
# Later, while running a changed copy
factory screenshot http://localhost:3000 --size phone --to result.png --capture result.json --changed "$(git rev-parse HEAD)"
# Even after committing and pushing
factory evidence add result.png --capture result.json --role after --scenario "Reading list on phone" --before 17 --caption "Progress shows as a percentage."
```

`factory record` and `factory desktop screenshot` also accept `--capture`. Use a new file for
each record. Keep it out of commits and uploads. It holds the source, machine name where
applicable, time, any reported version and a SHA-256 digest of the bytes. The command checks
the digest when attaching and refuses conflicting flags. It never looks for a record by name.
For other commands and external runs the agent can supply the facts directly at attachment.
Neither the command nor the Engine looks up a commit at attachment time.

### Shared file and work contract

`POST /session-api/evidence` still accepts `name`, optional `caption` and base64 `data`.
It returns the same `message` and the integer `id` from `evidence.id`. These additional request
fields are optional. The [command reference](../reference/commands.md#factory-evidence-add)
lists the corresponding flags.

| Fields | Meaning and rules |
| --- | --- |
| `role`, `scenario` | `prototype`, `before`, `after`, `verification` (output) or `unspecified`. A scenario names the case being shown. |
| `source`, `machine`, `external` | `browser` for the evidence browser, `machine` with a machine name, `external` with a description of the run, or `unknown`. Supply only the matching detail. Names and descriptions, including scenarios, take 1 to 200 characters after trimming. |
| `state`, **commit_id**, **base_commit** | `clean` requires a commit ID. Only `changed` accepts an optional base ID. Omitted or `unknown` state takes neither. Use full IDs of 40 or 64 hexadecimal digits. |
| **captured_at** | ISO 8601 time with a zone, independent of attachment time (**created_at**). |
| **preview_id** | ID of a local prototype or the agreed revision handed to this work with Ideas enabled. The Engine resolves its revision number. |
| **before_id** | Only on an After. The Before must exist in this ticket round with the same trimmed, case-sensitive scenario, or both must omit it. |

`GET /session-api/evidence` needs the running turn's key and takes no ticket selector. It gives
the current **ticket_round** and this ticket's `evidence` in ID order. Each item has `id`, `name`,
`caption`, **media_type** and, for new attachments, `review`. The Console keeps the same fields
as before, including `url` (`/api/evidence/{id}`) and **on_change**, and adds the same `review`.
It contains the supplied fields with **reported_by** set to `agent` when present. The Engine adds
**ticket_round**, **change_id** once known, and **preview_rev** for an accessible prototype. With
Ideas off, both prototype fields are omitted. Older rows have no review record.

The Console and `GET /session-api/evidence?review=true` include `freshness` for results.
It holds `source` (the clean commit or null), `target` (this round's head or null), `reason`
and `status` (**no_target**, `match`, `different`, `changed`, `unknown`, `reused` or **earlier_round**).
A file's optional `reuse` list keeps its explanations with the target, agent and time.

With Ideas enabled, `factory evidence list --review` also lists accessible prototype IDs,
the current agreement and its adjustments. For example, `factory evidence design 19 --preview 42`
links After picture 19 to the snapshot for prototype ID 42. The command sends **evidence_id**
and **preview_id** to `POST /session-api/evidence/design`. The Engine checks the running turn,
repository, change if open, round, file and snapshot. An inherited design also requires the
recorded handover and continued access to the source projects. Only the Console and this
ticket's authorised session see the link. It adds no file, upload or approval.

`POST /session-api/evidence/reuse` accepts **evidence_id**, **target_commit** and `reason`.
The running turn, ticket round, branch, repository, open change and exact head must still
agree when the explanation is saved. Only a clean After or verification file in this work at
a different commit qualifies. An identical retry keeps the first record. Changing its reason
is refused.

Migration 038 keeps the following keys together. Citing a file in an assessment leaves
its capture details and any separate record of reuse alone.

| Store table | Identity and constraints |
| --- | --- |
| **evidence_work** | One row per ticket ID and round. Its optional, unique change ID belongs to that ticket. Opening a change binds files already attached in that round. |
| **evidence_details** | One row per new file ID, linked to its ticket and work. The optional Before points to another file in that work. A new round or a linked ticket has its own work. |
| **evidence_reuse** | One explanation per file and target commit, linked to the file in that work. The file keeps its source. The row records the time, session and agent at that time. |
| `criteria`, **criterion_versions** | A stable ticket item has a position and optional retirement time. Each numbered version records wording, source reference and words, authority, author and time. |
| **criterion_reports** | Each report refers to a version on the same ticket and a work round, with its own target, session, agent, result, explanation, gaps, optional reason evidence does not apply and time. A retry key is unique within the work. |
| **criterion_files** | One link per report and file, both in the same work. A report can have no files and a file can support several reports. |

### Assessments

An **assessment** records what the agent demonstrated for one
[acceptance criterion](tickets.md#acceptance-criteria), what it saw and what remains
unchecked. Checks and approval still decide whether the change can merge.

The **Criteria** tab counts current items. Another push can change all the results without
adding a row. **Demonstrated**, **Partly demonstrated** and **Unverified** are the agent’s
words for the version shown. **Unassessed** means there is no report for this wording,
round and revision. A previous claim can appear below it with its original version.
An earlier file alone cannot show what happened on the new revision.

Read across to **Evidence**. A matching file comes first, then explained reuse, then
older or uncertain files with their limitations. Open a reused recording to read the
agent's reason. A file cited in several rows counts once in the tab. **Checks** counts
the code host’s checks separately. **Retry verification** checks the same revision
again. Its evidence and your review stay in place. If the revision changes, review the
new results and evidence labels before approving.

For example, the agent can show that all three books kept their order, cite a recording
and command output, and separately mark large text unverified because it had no device.
One recording can support several items. A report on commit B citing a recording made on
A still shows A as the source. The report alone never confirms reuse.

`factory criteria list` shows the ticket round, current target and each item with its
authority and assessment. Use `factory criteria list --json` for the full private response
from `GET /session-api/criteria`. The [owner's list](tickets.md#private-console-api) has
the same shape.

| Field | Meaning |
| --- | --- |
| **done_when**, **has_done_when**, `structure` | The original text, whether it is present, and `listed` or `missing` for the separate breakdown. |
| `sources`, `criteria` | Available quotes by reference, then ordered items with ID, version, wording, reference, quoted words, author, time and authority (`owner`, `confirmed` or `proposed`). A null `assessment` means unassessed for the current wording, round and target. |
| **ticket_round**, **change_id**, **target_commit** | The current work. The change and target are null until this round's change opens. |
| `files` | File IDs with capture details where known. Use `factory evidence list` for names and captions. Old files with no known round remain unclassified. |
| `history`, **earlier_versions** | Older reports, newest first, with the reason each stopped applying, and earlier or retired wording. A push puts the previous assessment here with its original target. |

The running turn can POST JSON to the following routes. Both require **ticket_round** and
**target_commit** from the list. Use JSON null for no target, or `--target none` on the
command line. Read again after a conflict. The Engine takes the ticket, session and
reporting agent from the running turn.

- `/session-api/criteria/propose` takes the three wording fields used to add an item.
  The agent must quote this ticket or an owner comment. It cannot supply authority or
  a private clarification. The answer gives the criterion `id` and `version`.
- `/session-api/criteria/report` takes **criterion_id**, `version`, `result` and
  `explanation`. Choose `demonstrated`, **partly_demonstrated** or `unverified`. Include
  `gaps` for remaining work and **file_ids** for any supporting files in this round.
  When evidence does not apply, give **not_applicable_reason** and omit files. Each
  explanation, gap or reason takes at most 2,000 characters. The answer gives the report
  `id`. Repeating the same report returns the same ID, even with files in a different order.

For example, before opening a change, in round 1 with the quoted words in the ticket
and a proposal that returns ID 3, the agent could run the following commands.

```sh
factory criteria propose --round 1 --target none --source done_when --quote "Keep titles readable with large text" --wording "Large titles stay readable"
factory criteria report --round 1 --target none --id 3 --version 1 --result unverified --explanation "No device available" --gaps "Check large text on a phone"
```

These details stay private. The pull request still includes the usual files and captions.
Keep private words out of both and out of the change description.

### Evidence gaps

An **evidence gap** tells you what the agent still hasn’t shown for the revision in front
of you. For example, all three checks can pass while large text remains unverified. Tap
the linked title to reach its row. A reason shared by several items appears once, with
a link to each. A file link opens **Evidence** at that file, expanding **Earlier evidence**
when needed. If the picture is missing, **What we built** takes you to the empty group.

**Evidence scope** is the agent’s description of the kind of work it is reporting. The
agent can use `factory report --scope` with an optional private `--explanation`.

| Scope | What to look for |
| --- | --- |
| `existing-visual` | An After picture or recording and a linked Before for the screen. A picture and recording of the same scenario can share one comparison. |
| `new-visual` | An After picture or recording. A new screen needs no Before. |
| `non-visual` | The explanation, when given, and any reported gaps. No picture is expected. |
| `not-applicable` | A reason is required, for example a correction to glossary wording. Reported gaps still appear. |
| `unknown` or omitted | A quiet note. Foreman draws no conclusion about pictures or completeness from file names, captions or the report text. |

A demonstrated item needs a linked result unless the agent explains why evidence does
not apply to the item or the work. Design references and Before files never count as
results. When the only support is from a different revision, an earlier round, a changed
copy or an unknown version, the summary explains the limitation. Expand a reused file
to see why the agent says its original capture still applies. Its source stays visible.

Before a change opens there is no target revision. A push, a new assessment or a new
file can change the summary. A current result clears the limitation it addresses. Attach
it to the assessment to support that particular claim. An unassessed row still needs
its own report. Without a breakdown Foreman creates no rows. Old tickets with unlabelled
files keep their original review.

`POST /session-api/report` accepts optional `scope` and `explanation` alongside `words`
and `done`. The explanation can be up to 2,000 characters after trimming. Migration 040
stores each declaration by report, ticket round and revision, including a null target
before opening. The latest report for that round and revision supplies the scope.
Only the words go to the issue. Keep private review details out of those words.
The signed-in Console reads **evidence_summary** with the ticket, including the reasons, affected criterion and file IDs, and reused file IDs.
The summary has no effect on checks, approval, merging or which work runs next.

### On the pull request

The Engine writes a list of the ticket's evidence into the text of the pull request, under the
heading Evidence. The rest of the text is the agent's own, and is not changed.

1. **When.** When the pull request is opened, when the agent sends a new description, and each
   time evidence is added afterwards.
2. **What.** Each piece of evidence with its caption. A picture is shown in place. A recording is
   shown as a player.
3. **Pictures are uploaded to GitHub, and never stored in your repository.** Each file is
   uploaded once.
4. **Two sign-ins are tried, each time:** the factory's own GitHub App first, then your upload
   token if you gave one. GitHub refuses an App today, so the token is what works. If GitHub
   starts to take Apps, the uploads carry on without the token.
5. **With no token, or when both are refused,** every piece is still listed with its caption. The
   list then says that the pictures are on the ticket in the Console, and names the ticket by its
   key, such as T-12. It gives no link: the Console's address is yours, and a pull request's text
   can be read by anyone who can read the repository. The ticket's page says that the pictures are
   not on the pull request, and where to set a token.

A text file of output is listed with its caption and is not uploaded. A picture over 10 MB is
listed and not uploaded either: GitHub takes no larger image.

## What you set up

[Settings → Modules](modules.md) controls the **Evidence browser**. Even with it off, agents
can attach files and you can still view evidence already on a ticket.

- **Nothing, for pictures on the ticket.** `deploy/install.sh` builds the browser image with the
  other two.
- **An upload token, if you want pictures on the pull request.**
  [Set an upload token](../guides/set-an-upload-token.md) takes you through it.
- **The browser's memory limit,** if a heavy page needs more: the `browser_memory_mb` setting.
  [Settings](../reference/settings.md) lists it. 0 means no limit.

## What can go wrong

- **GitHub's upload is not part of its documented API.** The factory makes the same request that
  GitHub's own command-line program makes. GitHub can change it without notice. Uploads would
  then fail, and the pictures would stay on the ticket.
- **The upload has never been run against GitHub from the factory.** It was written from the
  source of GitHub's command-line program and tested against a stand-in.
- **A failed upload never holds a pull request up.** The pull request is opened without the
  picture. The connection says what the last upload came to.
- **The token's account needs push access to the repository.** GitHub answers "Not Found" to one
  that lacks it, which reads like a missing repository.
- **A picture on a private repository can be seen only by people who can see the repository.** On
  a public repository, anyone with the picture's address can see it.
- **An upload cannot be undone.** The factory cannot remove a picture from GitHub.
- **A recording is a WebM file.** GitHub shows it as a player, and says that not every browser
  plays every recording. On a free GitHub plan it takes a recording of 10 MB at most, and the
  factory takes one of up to 25 MB: a larger one is refused by GitHub and stays on the ticket.
- **What an agent writes goes into the pull request as it wrote it:** a caption, and a file's
  name. The factory adds nothing about your install to that text, and does not check what an
  agent put there.
- **A pull request's text that you edit by hand on GitHub is replaced** the next time the factory
  sends it.
- **Chromium's own sandbox is switched off in the browser's container.** It cannot start there:
  the container may not make the namespaces it needs. What holds a page in is the container
  itself, which holds nothing of yours.
- **The browser can reach whatever the session can reach.** That includes the internet.
- **The browser image is missing.** Settings explains so, with the command that builds it. An agent
  that asks for a picture is told only that the owner must put it right. Nothing needs restarting
  once the image is built.
- **Without Docker, there is no browser.** Development mode's fake agent then gets a plain grey
  picture in its place, so that the rest can be tried.
- **What has been run for real.** A real picture, a real recording and a script's connection, in
  real containers, on a desktop Docker. Never on a Linux server, and never by a real agent.
