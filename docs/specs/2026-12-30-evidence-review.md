# Review the evidence for the change I am approving

Status: **proposed** · 2026-12-30 · Plan T-98, Improved evidence

## 1. What the owner needs

An owner reviewing a change on a phone should be able to answer four questions without
searching a gallery. What did we agree? What changed? Which version am I looking at? What
remains unverified?

The idea went straight to planning. The owner chose the flat table in the second prototype
and agreed to **revision 3 of the plan prototype** as the reference for the screens, flow and
settings below. The owner confirmed the plan after the interview. Approval of the spec's
change is still to come. Build the features afresh using the Console's existing controls.
The prototype uses sample data and takes no real action.

### A review from start to finish

Use the reading list example inspired by change #17 throughout. These are sample versions
of the reading list, distinct from the revisions of the planning prototype.

1. The owner replies about prototype revision 2, then explicitly chooses it and asks for
   percentages. Its snapshot still shows page numbers. The phone picture from main shows
   the wrong design, revision 1, with no progress. The agent attaches it as Before.
2. On commit A the agent captures the corrected screen and records a refresh retaining the
   order of three books. Checks fail. The agent fixes the test setup and pushes B.
   Until there is evidence for B, the owner can see the gap even if checks now pass.
3. The agent takes another picture on B, pairs it with the same Before, explains why the
   recording on A still applies to B and attaches output on B. The owner sees this table
   on **Criteria**. Letters stand for commits, shown with short versions in the Console.

| Criterion | Agent says | Evidence |
| --- | --- | --- |
| Show revision 2 on phones | Demonstrated on B. Progress shows as a percentage. | Compare main with B, or Design with B |
| Keep the same book order | Demonstrated on B. All three positions match. | Recording on A reused for B, output on B |
| Keep titles readable with large text | Unverified on B. No device available. | No file |

4. **Compare** opens the pictures with a divider. Slide across the percentages, switch to
   the agreed design, then go back to the same row. Open the recording to see why it was
   reused. Read the output without hunting for a filename. Tap the large-text gap to reach
   the third row. **Checks** shows the code host's three passing checks separately.
5. **Evidence** shows the design and its adjustment, the comparison, the reused recording
   and the output. **Earlier evidence** opens a single list with the old picture from A,
   a picture from a prior round and the earlier design. That makes six distinct attached
   files, four still in use and two earlier. The two prototype references add no files.
   The three rows stay three even after another push. Approval and asking for a change
   remain the owner's existing actions.

## 2. Decisions and boundaries

**Decided by the owner in T-98.** There are five improvements. The reason for each is
visible in the example.

| Improvement | Decision and reason |
| --- | --- |
| Freshness | Compare the reported capture with the revision under review. A push can leave a convincing picture describing yesterday's code. |
| Matched comparisons | Open explicitly paired pictures with a divider on the picture itself. A separate slider and large buttons took attention away from the work. |
| Design and implementation | Only the owner chooses the agreed design. A new prototype, a preference or a reply can mean something else. |
| Evidence per acceptance criterion | Keep one row per current criterion. The owner lost their place in nested sections. Earlier work can stay collapsed. |
| Advisory warnings | Point out each gap once. Passing checks and an agent's account of what they saw answer different questions. |

### Rules for every stage

- Evidence is an agent's claim. Keep checks, the safety floor, approvals, merge decisions,
  session permissions and both follow-up paths intact. No independent verifier, new agent,
  dashboard, notification, forced recapture, model call or new merge rule.
- Keep the evidence browser, connected machines, capture commands, viewer and pull request
  integration. Never infer meaning from filenames, paths, wording, captions or upload order.
  Preserve original files, links and history. Leave unlabelled evidence unclassified.
- Keep new review details private to the Console and authorised session operations. Never
  add owner pictures, criteria, explanations, adjustments, private notes, internal links or
  prototype access tokens to public text, uploads or issue sync. Keep existing file and
  caption behaviour, the 25 MB attachment limit, host limits, upload retries and the
  caption-only fallback without a token. A design reference never uploads a snapshot.
- Use synthetic data and stand-ins. Include the reading list, a text-only change and an old
  ticket with unlabelled files. Preserve work when optional modules are off. For screens,
  use T-98 revision 3 and the same samples on phone and desktop. Agree remaining visual
  choices with the owner by prototype before implementation. Provide accessible controls
  and useful empty, loading and failure states.
- Update applicable guides, concepts, glossary terms and their homes, coverage declarations
  and generated command reference in each change. Follow CONTRIBUTING.md and AGENTS.md.
  Run the relevant Engine tests, Console build and journeys for the areas changed. Report
  commands, results, what went untested and remaining gaps.

### What already exists

The Engine assigns IDs in `engine/factory/evidence.py`. The session receives a message,
while the Console receives the ordered list and file URLs. The ticket currently previews
the last viewable file and the Bench shows up to four recent pictures. The existing viewer
takes single pictures and recordings. **Select revision** records a preference. A reply
can inherit the revision from the question. Neither records agreement.

The check-handling work identified as #64 in the request is separate. On main at
`c71b4c9` the check and approval changes landed as #71. The Engine's
`verification.py`, `verifications` and `can_approve` concern the code host, current main
and the approval request. Keep those decisions independent of agent evidence. Preserve
**Verifying checks**, conflicts, verified absence of checks, trial builds, safety reasons
and the existing confirmation bound to the revision shown. Even a clean update from main
requires fresh checks and any required approval.

## 3. How it is built

The owner chose eight drafts in one repository. E1 to E8 are local references. File them
in this order. E2, E3 and E5 can proceed independently after E1. The other joins are
explicit below. The data contracts and division of implementation work are engineering
choices for this plan.

| Stage | Depends on | What becomes available |
| --- | --- | --- |
| E1 | None | Identifiable files and capture facts |
| E2 | E1 | Version labels and explained reuse |
| E3 | E1 | Matched comparisons in the viewer |
| E4 | E2, E3 | Agreed design, grouped files and relevant previews |
| E5 | E1 | Criteria and assessments a session can read and report |
| E6 | E4, E5 | The flat review table and private corrections |
| E7 | E6 | Linked evidence gaps alongside checks |
| E8 | E7 | Shipping guidance and a repeatable end-to-end demonstration |

### E1. Record what each evidence file shows and where it came from

Extend `factory evidence add`, the session API and ticket read model. Reuse the Store's
evidence ID. Return it on success alongside the existing message. Provide session readback
of IDs, roles, scenarios, sources and links after a resume. Start in
`engine/factory/evidence.py`, `sessions.py`, `api/session.py`, `cli.py`, `work.py` and
`store/migrations/` under that package. Keep existing clients and ticket listings working.
For each new command keep `engine/factory/guide.py` and generated help in step with
session permissions. Only expose ticket-scoped fields needed for the work.

Document the shared, additive contract. Accept an optional role (prototype, before, after,
verification output or unspecified), named scenario, capture source and state, version,
prototype revision where known and explicit before-file ID on an after. Keep design
identity separate from Git. Record capture time when known. Identify agent-supplied facts
and record where the capture came from, whether the evidence browser, a connected machine
or a described external run. A reported clean capture needs a full
commit ID. A changed working copy may name its base, which cannot identify the result.
Unknown remains a valid origin. Never fill capture facts from HEAD at attachment time.
Record the source when taking the file, even when it is attached after a push.

Bind files to the ticket and its current work, including the ticket round and the change
when known. Allow a resumed session in that work to use the same IDs. A later after may
reuse the same before. Require a real before in that work, a compatible scenario and valid
references. Store links explicitly even for text comparisons. Validate the link before
writing the file. A prototype reference may name only an accessible revision, with inherited
designs added by E4. Older rows retain their data and carry no invented source or role.

The Store applies gapless, unique numbers. E1 owns the next free migration after checking
main (037 was last at planning). Include the common work identity and empty storage needed
for E2 reuse and E5 criterion versions, reports and file links in this migration. Document
the keys and constraints with upgrade tests. E2 and E5 use that schema without competing
for the next number. Keep their behaviour out of E1.

**Done when**

- Upgrade an old Store, attach with the old command and resume. IDs, captions, order, URLs,
  original bytes, upload status and delivery retries survive. Pair two identically named
  files by ID and reuse the baseline.
- After restart distinguish a main baseline, a changed result uploaded after a push, a
  clean result and an external file of unknown origin. Show CLI output and ticket data.
- Exercise migration, API, CLI, readback and upload regressions around
  `engine/tests/test_evidence.py` and `test_store.py`. Reject bad roles, malformed commits,
  conflicting source facts, invalid or foreign pairs without partial rows, files, outgoing
  writes or disclosure of another ticket's files.

### E2. Show when the change has moved beyond its evidence

Derive freshness once in the Engine from E1 capture facts and the change for this work.
Use `changes.head_commit` on open, push and updates from main. Follow
`engine/factory/sessions.py`, `engine.py`, `delivery.py`, `work.py` and ticket hints.
Keep the final reviewed revision for completed work. A reopened ticket starts a new round
with no target until its own change opens, even though the previous change remains readable.
A linked follow-up starts its own review.

Return the source, target, status and reason to `console/src/pages/ticket.tsx` and its types
in `console/src/lib/api.ts`. Show short versions and reasons on the file and ticket preview.
For implementation results and verification output, distinguish no target yet, clean exact
match, earlier or different commit, changed working copy and unknown origin. Keep the
capture state visible even without a target. Only a reported clean exact match is a match.
Never promote unspecified legacy files to current results.
Leave before files and designs out of stale-result warnings. Never imply a pass.

Add session API and CLI support for explaining reuse of a result from a known clean
commit in this work for one specific later target. Retain the file, source, agent, time,
target and reason. Show **Agent confirmed reuse** beside the original version.
Do not require reattaching or uploading the file. Validate
the active work and expected head atomically. Reject stale requests and unknown or changed
sources. Another push, including a clean update from main, ends that reuse. Keep history.
Never carry it into a follow-up.

**Done when**

- On the ticket show no target, a match on A, historical A after failed checks prompt B,
  reuse for B with its reason, then a fresh capture on C. Test an update from main, final
  revision after completion, both follow-ups and an unlabelled attachment.
- Refresh an open review when the head changes. Keep the owner's place and flag the new
  version. A late response for B cannot mark C current. Reject a delayed reuse request.
  Preserve the check and approval logic including `can_approve` and the exact commit shown.
- Show Engine tests and a Console journey with phone and desktop evidence beside T-98
  revision 3, explaining any differences. A caption or attachment alone changes no
  approval and starts no work.

### E3. Compare matching pictures, recordings and output

Extend `console/src/components/evidence-viewer.tsx` and the evidence list in
`console/src/pages/ticket.tsx`. Treat an explicit E1 before/after pair as one named
comparison. Preserve both captions, source labels when present and access to each original.
Keep the component usable for Design and Built in E4. An unpaired new feature or older
single file still opens by itself.

For aligned pictures default to **Divider** on phone and desktop. Drag anywhere on the
picture with touch or mouse. Use a small handle on the dividing line, subtle Before,
Divider and After controls, clear labels and usable touch targets. Keep the slider
keyboard accessible, including its endpoints. Offer Both on desktop. Switch sides in
place without losing position. For unequal or unaligned pictures use undistorted separate
views without an overlay. During comparison, reserve image drags for the divider and use
edge controls or arrows for gallery navigation. Keep single-file swipes, supported zoom,
keyboard navigation, Escape, focus return and Back.

For compatible aligned recordings share play, pause and seek. Fall back to individual
players with a reason for incompatible durations, unavailable playback or lost alignment.
Keep text and other files individually linked and labelled. Show output only as inert
text or a safe original link. Never execute file content.

**Done when**

- In `console/scripts/evidence.test.mjs` and `console/scripts/viewers.test.mjs` or equivalent,
  exercise identical names, several pairs, a shared baseline, a single new feature, older
  files, unequal sizes, different durations, missing files, touch and keyboard. A drag,
  slider key or seek never changes the gallery entry. Closing stops both players.
- Show the ticket list and viewer on phone and desktop beside T-98 revision 3 with any
  differences, a short recording of switching, dragging and playback, and a text-only
  comparison. Check return to the exact item.

### E4. Keep the agreed design beside the delivered result

In the existing prototype controls add **Use as agreed design** for the owner, with the
revision and chosen adjustments visible before confirmation. Keep **Select revision** as
a preference. A question, answer, rejection, newer publication or agent mapping cannot
create agreement. Allow explicit replacement or clearing. Keep prior decisions available.
When undecided, label the reference as a prototype only.
Show the relevant decision without copying private notes into a draft or a change.

Support direct ticket prototypes, idea to plan to relevant child tickets and the direct
Make one ticket route. Carry the confirmed revision and adjustments as a snapshot at
handover. A new publication cannot change it. Validate the actual lineage, project
access and enabled modules on reads and writes. A parent link alone is insufficient,
especially for a linked follow-up. Through the session API and CLI let the agent explicitly
map an accessible snapshot to an implementation file in this work. Check both ends. Use
E3 for Design and Built. Show agreed adjustments beside the original snapshot so the
owner knows when the image predates them. If there is no snapshot or Ideas is off,
show only facts still available and keep implementation files usable.

Use `engine/factory/modules/ideas/discovery.py`, `previews.py`, `sharing.py` and `routes.py`
in that module, plus `engine/factory/work.py`, `drafts.py`, `api/session.py` and `cli.py`.
Extend `console/src/modules/ideas/`, `console/src/pages/ticket.tsx` and
`console/src/bench/preview.tsx`. In the ticket's Evidence view show nonempty groups
**What we agreed**, **What we built** and **How we checked it**. Keep unclassified files
clearly labelled and findable. Use one collapsed **Earlier evidence** list, newest first,
for superseded results and earlier references. Keep active baselines and reuse visible.
Rank implementation previews on the ticket and Bench by clean match, then explained
reuse, then clearly labelled historical or uncertain results. Explain a lack of current
results. Show output links for output-only work. A prototype never leads as implementation.
Count distinct attached IDs once, including history. References and pairs add no files.

**Done when**

- Confirm sample design revision 2, publish revision 3 and deliver B. Show revision 2
  against B, adjustments and access to earlier versions. The newer prototype cannot
  displace the agreed design or the implementation on either screen.
- Test both idea handovers, direct ticket, no agreement, rejection, replacement, clearing,
  missing snapshot, disabled Ideas, unrelated or inaccessible references and output alone.
  Check ticket and Bench counts, original links, navigation, API refusals and private data
  staying off the change.
- Supply phone and desktop captures of the prototype choice, ticket, Bench and comparison
  beside the corresponding T-98 revision 3 views. Agree uncovered screens by prototype
  first and document differences.

### E5. Link the agent's assessment to each acceptance criterion

Keep **What done looks like** intact. Add an optional ordered list of criteria with stable
IDs, wording versions and explicit references to the owner's words or an agreed clarification.
Distinguish owner-defined or confirmed items from agent proposals. Only the owner can
confirm or correct the owner's list. Agents may propose a breakdown and assess it immediately.
Never split prose automatically, invent requirements, change issue formatting or require a
rewrite. Expose missing structure explicitly, including when the original text is empty.

Use E1's storage and file contract in `engine/factory/work.py`, `evidence.py`, `sessions.py`,
`api/session.py` and `cli.py`. Provide private owner operations through the Console API and
additive session operations to list criteria and file IDs, propose items and report results.
Document the contract and enforce authority on the server. Keep ticket creation, comments,
approval settings and issue sync working as before.

Each assessment names the criterion version, work and relevant revision, one of demonstrated,
partly demonstrated or unverified, a short explanation, remaining gaps and zero or more
supporting file IDs. Keep an explicit reason when evidence does not apply. A file can
support multiple criteria. Absence of a report means unassessed. Validate the expected work,
revision and criterion version on write. Keep source and target separate. A report on B
citing an A file cannot confer reuse by itself. Make identical retries idempotent. Keep old reports
and changed wording as history. Editing a requirement retires affected assessments, including
when the source words change. On a new commit keep the version limitation visible. Reopening
keeps context but requires new assessments. A linked ticket has its own criteria and evidence.

**Done when**

- Show representative CLI and API output before and after resuming. Round-trip three criteria,
  one recording supporting two items, a command result and an unverified item with a reason.
  One criterion can link to several files. Repeating a report produces one current result.
- Test changed wording, superseded commits, missing free text, partial and absent reports,
  an explicit exception, both follow-ups and stale writes. Reject foreign criteria, file IDs
  and attempts by an agent to assert owner confirmation without revealing another ticket.
  Show original wording and approval settings unchanged. Cover Store, session and owner APIs,
  CLI and issue sync with stand-ins.

### E6. Review the change in one row per current criterion

Use `console/src/pages/ticket.tsx`, `console/src/lib/api.ts`, the existing viewer and the
E4 and E5 ticket data. On the ticket keep the agent's last word, change number, short
revision, checks and available approval actions in reach. Keep revision and navigation
visible while scrolling. Provide **Criteria**, **Evidence** and **Checks** tabs with counts.
Use the existing checks and change details, including safety reasons, trial builds,
verification messages, `can_approve` and confirmation for the exact commit shown.
For free text without named criteria keep the compact review and original words.

Open Criteria first when present. Show **Criterion**, **Agent says** and **Evidence** in the
owner's order. Display the latest assessment, explanation, version and direct evidence links
for each current item. Make partial, unverified and unassessed items obvious without relying
on colour. Label proposals. Mark old claims and old-only support with their original version
and limitation. Never turn one into a current pass. Use Engine freshness. Prefer a clean
match, then explained reuse, then clearly labelled historical or uncertain evidence in
each row. A push changes the version, never the row count. Flag a new revision
without silently swapping the picture under review. Preserve position and reject late data.

Open Compare, Design, Recording or Output from the row. Back and close return to the
originating tab, scroll position and control. **Earlier evidence** jumps directly to the
one collapsed history in Evidence and opens it. Include superseded reports and files newest
first. Keep the active baseline and justified reuse in view. Keep the full E4 groups and
unique counts, with no initial request per file for metadata.

**Review wording** shows the original text beside the proposed breakdown. Let the owner add,
confirm or correct items privately. Explain that a changed criterion needs a fresh assessment.
Keep its prior result in history. Saving neither rewrites the original ticket nor sends an
issue comment or wakes the agent. **Ask for a change** remains a separate action.

**Done when**

- Reproduce the three-row reading list on a phone. Open a comparison, play the reused
  recording, read the output and find the outstanding large-text gap without searching.
  A shared file counts once. Three criteria remain three through several rounds and
  15 attachments. The history opens without nested collapsible sections.
- Exercise long text, empty and multiple files, proposal correction, partial support,
  obsolete assessments, keyboard focus, browser Back and a push while viewing a file.
  Confirm the previous approval prompt cannot approve the new revision. Verify compact
  free-text review and correct counts with modules off.
- Supply a phone walkthrough and desktop comparison of all three tabs, the viewer return
  and Review wording beside T-98 revision 3, explaining differences. Cover these paths
  in Console journeys.

### E7. Show evidence gaps without blocking delivery

Add optional scope and explanation to the session report in `engine/factory/api/session.py`,
`cli.py` and `sessions.py`. Store the declaration against the work and revision. Use
`evidence.py` and `work.py` to compute deterministic findings from explicit facts. Send
them with the ticket to `console/src/pages/ticket.tsx`. Keep private fields out of the
report text that travels to an issue. Retain reasons for non-visual and
not-applicable work. Accept reports from older clients. A missing declaration means unknown.
Never infer visual scope or completeness from file paths or prose.

Show a compact summary beside the review, separate from check results. Link to the affected
criterion, file or evidence group when a file is missing. Combine repeated reasons and
retain links to each affected item. Apply these rules together.

| Declared facts | What the owner sees |
| --- | --- |
| Existing visual behaviour | Flag a missing implementation picture or recording. Flag a missing linked Before for an existing screen. |
| New visual behaviour | Flag a missing implementation visual. No Before is expected. |
| Non-visual or not applicable | Show the explanation. Require a reason for not applicable. Omit irrelevant visual prompts and retain actual reported gaps. |
| Unknown | Show scope unknown quietly. Never announce an all-clear or infer a missing baseline. |
| Demonstrated without support | Identify the unsupported claim unless evidence explicitly does not apply with a reason. |
| Only prior, changed or unknown support | Explain the limitation. Distinguish valid reuse, showing its reason and source separately from a fresh capture. |
| Partly demonstrated, unverified or unassessed | Name the gap or missing report. A missing breakdown supplies no invented criteria. |

Exclude design and baseline files from stale-result warnings. Show the lack of a target
before a change opens. Do not warn on historical tickets merely because they predate the
fields. Recompute on relevant changes. A current result clears the problem it resolves.
Make no new notifications, blocking checks, approvals, automatic work or model calls.

**Done when**

- Table-driven Engine tests cover each rule, overlapping reasons, exceptions and recovery.
  Show green checks beside a real gap, justified reuse, a documentation-only change, a new
  feature and missing scope. Show a linked gap clearing when support arrives.
- Verify identical auto-merge and approval behaviour with and without findings, including
  missing or changing checks. Test old tickets and disabled modules. Supply phone and
  desktop evidence of the summary and its destinations beside T-98 revision 3 with any
  differences, plus Console journey results.

### E8. Teach shipping agents the workflow and demonstrate it

Update `engine/factory/prompts/ship.md`, `guide.md`, applicable `prototypes.md`,
`prototype-first.md`, `follow-up.md` and `change.md` in that directory. Check
`engine/factory/guide.py`, CLI help and repair instructions delivered through
`engine/factory/delivery.py`. Keep guidance reachable after resumption and failed checks
without changing repair policy. Update `docs/concepts/evidence.md` and applicable references.
Prompt changes touch the safety floor and need approval.

Show concise examples of existing screens, new behaviour, output-only work and work where
evidence does not apply. Record capture state at capture time, obtain stable IDs, link
explicit pairs, use the owner's chosen design and adjustments, map evidence to criteria
and declare scope. After each push check what still applies. Recapture changed results,
explain justified clean-source reuse for the exact target and report remaining gaps honestly.
Keep old-client fallbacks and the existing public Evidence section.

Add a repeatable development Engine and Console journey with the stand-in code host. Use
two reading list prototype revisions, explicit agreement on revision 2 and the three sample
criteria. Capture the wrong design on main, then picture and recording on A. Fail checks,
push B and show the stale warning. Recapture the picture, explain reuse of the recording,
attach command output and leave large text unverified. Review B, then reopen and inspect
history. Include an old client and upload-enabled and no-token cases.

**Done when**

- Provide a phone recording of the full review, desktop evidence beside T-98 revision 3
  with differences, CLI transcript, resulting ticket data and generated pull request text
  both with and without uploads. Show no private additions, duplicate files, repeated
  successful uploads or unexpected work. Show the agent's claim, actual checks and owner
  decision separately. Reopening retains history without inheriting current credit.
- Check `engine/tests/test_prompts.py`, `test_guide.py`, `test_delivery.py`, evidence tests
  and Console journeys. Show guidance reaching a repair and resumed session. Report exact
  results, untested cases and gaps. Use no live application, paid account or customer data.

## 4. What only the owner does

Approve the spec's change, then choose when to start the draft tickets.
Mark **I approve this change myself** on E2, E3, E4, E6 and E7 when starting them to
judge the visible changes. E8 needs approval under the safety floor. E1 and E5 follow normal rules.
Agree any remaining visual choices by prototype before the relevant implementation.
No account, purchase, live access or configuration change is needed for the demonstration.

## 5. Terms and open decisions

Use the [glossary](../../GLOSSARY.md) meanings of Evidence, Checks, Approval, Prototype,
Adjustment and Follow-up. Introduce the following terms in the glossary and their written
homes as the corresponding behaviour ships.

- **Baseline** (E1, Evidence) is the explicitly linked Before file for a comparison.
- **Freshness** (E2, Evidence) describes how the capture relates to the revision under review.
- **Agreed design** (E4, Ideas and prototypes) is the revision and adjustments the owner
  explicitly chose for the work.
- **Acceptance criterion** (E5, Tickets and their states) is one identifiable part of what
  done looks like, traceable to the original words or an agreed clarification.
- **Assessment** (E5, Evidence) is the agent's account of a criterion for a particular
  version, with supporting files, explanations and gaps.

No product decision remains open for this plan. The prototype is a reference for behaviour
and layout. Playback fallbacks, the design confirmation control and other states it did
not show need a visual review in their own stages.
