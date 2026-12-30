<!-- Written from the code by `python -m factory.docs write`, run in `engine/`. Do not edit this page: change the code, then run that command. -->

# The `factory` command

An agent's session uses this command for everything it asks or tells the factory. You never run it yourself. You see it in a session's activity, and this page says what each command does. [Sessions](../concepts/sessions.md) says how a session uses it.

A command that is refused says what was wrong and what would pass. Every command exits with 0 when it is done, 1 when it is refused, and 2 when it was typed wrongly. A job on a connected machine has two more: 3 when the job failed or was cancelled, and 75 when it is not over yet.

## `factory help`

What this session has, as it is now: its ticket, its commands, and the machines open to it.

```
factory help
```

## `factory ticket show`

Print the ticket and every comment on it.

```
factory ticket show
```

## `factory ticket picture`

Save one picture the owner pasted on the ticket, to look at: the numbers are in `ticket show`.

```
factory ticket picture --to FILE number
```

| Word or flag | What it is |
| --- | --- |
| `number` | The picture's number, as `factory ticket show` lists it |
| `--to FILE` | Where to save it, in your working copy |

## `factory ticket draft`

File one piece of work, other than this ticket's own, as a draft ticket the owner can start.

```
factory ticket draft --title WORDS --wanted-file FILE [--done-when-file FILE] [--depends-on KEY] [--project NAME] [--repo NAME] [--measures-file FILE]
```

| Word or flag | What it is |
| --- | --- |
| `--title WORDS` | What the ticket delivers |
| `--wanted-file FILE` | A file saying what is wanted |
| `--done-when-file FILE` | A file saying what done looks like |
| `--depends-on KEY` | The key of an earlier draft this one builds on |
| `--project NAME` | In a run review: the name of the project the ticket is for |
| `--repo NAME` | The repository of the project that the ticket works in, when the project has several |
| `--measures-file FILE` | In a run review: a private JSON list of measures, one per fix |

Refused when the session's ticket is a ticket to ship: `factory ticket draft --project`. *--project is for a run review. A draft goes in this ticket's own project.*

Refused when the session's ticket is a plan to write: `factory ticket draft --project`. *--project is for a run review. A draft goes in this ticket's own project.*

Refused when the session's ticket is an idea to explore: `factory ticket draft`. *An exploration files no draft tickets: the owner has the idea built when it is ready. Publish a round.*

## `factory round publish`

When exploring an idea: publish the round written in a JSON file.

```
factory round publish --file FILE
```

| Word or flag | What it is |
| --- | --- |
| `--file FILE` | The round, as one JSON object |

Refused when the session's ticket is a ticket to ship: `factory round publish`. *Rounds belong to exploring an idea. This ticket is to be built: do the work.*

Refused when the session's ticket is a plan to write: `factory round publish`. *Rounds belong to exploring an idea. This ticket is to be built: do the work.*

Refused when the session's ticket is a run review: `factory round publish`. *Rounds belong to exploring an idea. This ticket is to be built: do the work.*

## `factory preview publish`

Show the owner a prototype: publish a folder that has an index.html at its top.

```
factory preview publish [--title WORDS] folder
```

| Word or flag | What it is |
| --- | --- |
| `folder` | The folder to publish |
| `--title WORDS` | What the prototype shows |

## `factory ask`

Ask the owner a question, then end your turn.

```
factory ask [--preview PREVIEW] [--not-blocking] [--option WORDS] question
```

| Word or flag | What it is |
| --- | --- |
| `question` | The question, in quotes |
| `--preview PREVIEW` | The prototype ID returned by preview publish |
| `--not-blocking` | Leave the owner a choice without waiting for it: carry on and finish your work |
| `--option WORDS` | With --not-blocking: one option to pick (repeat for each) |

## `factory criteria list`

Read the criteria, assessments, round and target revision.

```
factory criteria list [--json]
```

| Word or flag | What it is |
| --- | --- |
| `--json` | Include source references and complete history as JSON |

## `factory criteria propose`

Propose one item quoting the ticket or an owner comment.

```
factory criteria propose --wording WORDING --source SOURCE --quote QUOTE --round ROUND --target TARGET
```

| Word or flag | What it is |
| --- | --- |
| `--wording WORDING` | The proposed criterion |
| `--source SOURCE` | Use wanted, done_when or comment:ID from criteria list --json |
| `--quote QUOTE` | Exact words from that source |
| `--round ROUND` | Ticket round from criteria list |
| `--target TARGET` | Full target commit from criteria list, or none |

## `factory criteria report`

Assess one wording version privately for the listed round and target.

```
factory criteria report --id ID --version VERSION --result {demonstrated,partly_demonstrated,unverified} --explanation EXPLANATION [--gaps GAPS] [--file ID] [--not-applicable REASON] --round ROUND --target TARGET
```

| Word or flag | What it is |
| --- | --- |
| `--id ID` | Criterion ID |
| `--version VERSION` | Wording version |
| `--result {demonstrated,partly_demonstrated,unverified}` | What was demonstrated for this version |
| `--explanation EXPLANATION` | What the agent saw or could not verify |
| `--gaps GAPS` | What remains to check |
| `--file ID` | Evidence ID, repeatable |
| `--not-applicable REASON` | Why evidence does not apply |
| `--round ROUND` | Ticket round from criteria list |
| `--target TARGET` | Full target commit from criteria list, or none |

## `factory evidence add`

Attach one file to the ticket and return its evidence ID.

```
factory evidence add [--caption WORDS] [--capture FILE] [--role {prototype,before,after,verification,unspecified}] [--scenario SCENARIO] [--source {browser,machine,external,unknown}] [--machine MACHINE] [--external EXTERNAL] [--state {clean,changed,unknown}] [--commit SHA] [--base SHA] [--captured-at TIME] [--preview ID] [--before ID] file
```

Record the source, time and version when taking the file. Supply those facts here even if you have pushed since. Omit unknown facts. Only the name, caption and usual uploads go to the code host.

| Word or flag | What it is |
| --- | --- |
| `file` | An image, a recording, or a text file of output |
| `--caption WORDS` | One sentence: what it shows and what you conclude from it |
| `--capture FILE` | Use the matching JSON record saved at capture time |
| `--role {prototype,before,after,verification,unspecified}` | What this shows (verification means command or check output) |
| `--scenario SCENARIO` | Name the same scenario on both sides of a comparison |
| `--source {browser,machine,external,unknown}` | Where the file came from (browser means the evidence browser) |
| `--machine MACHINE` | Name of the connected machine, required for source machine |
| `--external EXTERNAL` | Describe the run, required for source external |
| `--state {clean,changed,unknown}` | Working copy at capture |
| `--commit SHA` | Full commit ID, required for clean only |
| `--base SHA` | Optional full base ID for changed only |
| `--captured-at TIME` | Capture time in ISO 8601 with a time zone |
| `--preview ID` | Available prototype ID |
| `--before ID` | Baseline evidence ID for an after |

## `factory evidence list`

Read this ticket's evidence IDs, capture facts and links.

```
factory evidence list [--review]
```

| Word or flag | What it is |
| --- | --- |
| `--review` | Check versions and reuse after a push, plus available designs and adjustments |

## `factory evidence reuse`

Explain why a clean result still applies to this exact target after a push.

```
factory evidence reuse --target SHA --reason REASON ID
```

| Word or flag | What it is |
| --- | --- |
| `ID` | An after or verification file in this ticket round |
| `--target SHA` | Full current change commit ID |
| `--reason REASON` | Why the earlier capture still applies, kept private |

## `factory evidence design`

Pair an After picture with a private prototype snapshot.

```
factory evidence design --preview PREVIEW FILE
```

| Word or flag | What it is |
| --- | --- |
| `FILE` | After evidence ID in this round |
| `--preview PREVIEW` | ID from evidence list --review |

## `factory report`

Tell the owner about progress or completion and optionally declare private evidence scope.

```
factory report [--done] [--scope {existing-visual,new-visual,non-visual,not-applicable,unknown}] [--explanation EXPLANATION] words
```

| Word or flag | What it is |
| --- | --- |
| `words` | Words for the owner in quotes, safe to publish without private review details |
| `--done` | The work is finished: its change is open, or it is a follow-up that needs none |
| `--scope {existing-visual,new-visual,non-visual,not-applicable,unknown}` | Private evidence scope for the current revision (default: unknown) |
| `--explanation EXPLANATION` | Private reason for this scope, required for not-applicable |

Refused when the session's ticket is an idea to explore: `factory report --done`. *An exploration is not reported done: it ends each turn with a round. Run `factory round publish --file <file>`, then end your turn.*

## `factory change open`

Open the change for your branch, or update it if it is already open.

```
factory change open --title WORDS (--body-file FILE | --body WORDS)
```

| Word or flag | What it is |
| --- | --- |
| `--title WORDS` | What changed, in a few words |
| `--body-file FILE` | A file holding the change's description, with its Evidence section |
| `--body WORDS` | The description itself, for a short one |

Refused when the session's ticket is an idea to explore: `factory change open`. *An exploration builds nothing and opens no change. Publish a round.*

Refused when the session's ticket is a run review: `factory change open`. *A run review changes no code and opens no change. Report your findings and file drafts.*

## `factory run`

Run a command on a connected machine, in this ticket's own folder there.

```
factory run [--on MACHINE] [--needs OFFERS] [--get PATH] [--diagnostics SCRIPT] [--desktop] [--wait SECONDS] command [command ...]
```

Copy your working copy to a connected machine, run a command there, and bring back files. Unix scripts stop on unhandled failures, including failed pipelines. Windows runs PowerShell. The script finds the ticket's key and the project's name in FACTORY_TICKET and FACTORY_PROJECT. Exit codes: 0 the command exited 0; 3 it failed or was cancelled; 75 it is not over yet (wait for it with `factory job wait <key>`); 1 refused.

| Word or flag | What it is |
| --- | --- |
| `--on MACHINE` | The machine's name (`factory machines` lists them) |
| `--needs OFFERS` | Or: any machine that offers all of these, such as macos,xcode |
| `--get PATH` | A file or folder to bring back afterwards (repeat for each) |
| `--diagnostics SCRIPT` | Collect files after the command exits, even if it failed. Its separate exit code leaves the command's result unchanged. Use --get to bring files back. |
| `--desktop` | Run it inside the desktop session of the machine's signed-in user, for a step that needs a screen; the script may then call `desktop_screenshot <path>` to save a picture of the desktop |
| `--wait SECONDS` | Seconds to wait for the job before leaving it to carry on (default 110) |
| `command` | After `--`: the script, as one quoted line or as separate words |

Refused when the session's ticket is an idea to explore: `factory run`. *An exploration uses no connected machine, whether its idea belongs to a project or not. Say in your round what a step on one would show.*

Refused when the session's ticket is a run review: `factory run`. *A step on a connected machine belongs to a project's work, and this ticket belongs to no project.*

## `factory job wait`

Carry on waiting for a job, printing its output as it arrives.

```
factory job wait [--wait SECONDS] key
```

| Word or flag | What it is |
| --- | --- |
| `key` | The job's key, such as J-12 |
| `--wait SECONDS` | Seconds to wait for the job before leaving it to carry on (default 110) |

## `factory job show`

Where a job stands, what holds its machine, and the end of its log.

```
factory job show key
```

| Word or flag | What it is |
| --- | --- |
| `key` | The job's key |

## `factory job get`

Bring files back from this ticket's folder on the job's machine.

```
factory job get key [path ...]
```

| Word or flag | What it is |
| --- | --- |
| `key` | The job's key |
| `path` | Files or folders, by their path inside the ticket's folder |

## `factory job cancel`

Cancel a job that is waiting or running.

```
factory job cancel key
```

| Word or flag | What it is |
| --- | --- |
| `key` | The job's key |

## `factory machines`

The connected machines open to this project, and what each offers.

```
factory machines
```

## `factory desktop screenshot`

Save a picture of a connected machine's desktop, as it is now, into your working copy.

```
factory desktop screenshot [--on MACHINE] [--needs OFFERS] [--to FILE] [--capture FILE] [--clean SHA | --changed [BASE]]
```

| Word or flag | What it is |
| --- | --- |
| `--on MACHINE` | The machine's name (`factory machines` lists them) |
| `--needs OFFERS` | Or: any machine that offers all of these |
| `--to FILE` | Where to save it (default: desktop-<machine>.png, where you are) |
| `--capture FILE` | Save the source, time and file digest in a new JSON file for factory evidence add --capture |
| `--clean SHA` | Record a clean commit in --capture (full ID) |
| `--changed [BASE]` | Record a changed copy in --capture, optionally with its full base ID |

Refused when the session's ticket is an idea to explore: `factory desktop screenshot`. *An exploration uses no connected machine, whether its idea belongs to a project or not. Say in your round what a step on one would show.*

Refused when the session's ticket is a run review: `factory desktop screenshot`. *A step on a connected machine belongs to a project's work, and this ticket belongs to no project.*

## `factory screenshot`

Save a picture of a web page you are serving, into your working copy.

```
factory screenshot [--size SIZE] [--full-page] [--wait-until {load,domcontentloaded,networkidle,commit}] [--wait-for SELECTOR] [--to FILE] [--capture FILE] [--clean SHA | --changed [BASE]] address
```

Open one address in the session's evidence browser and save a picture of it as a PNG. The browser shares your session's network, so `localhost` is the server you started. The sizes: phone is 390x844, tablet 820x1180, desktop 1440x900.

| Word or flag | What it is |
| --- | --- |
| `address` | The page, such as http://localhost:3000/settings |
| `--size SIZE` | Phone, tablet or desktop, or a width and height such as 1280x720 (default desktop) |
| `--full-page` | The whole page, not only what fits the size |
| `--wait-until {load,domcontentloaded,networkidle,commit}` | When the page counts as open (default load) |
| `--wait-for SELECTOR` | Then wait until something matching this is shown |
| `--to FILE` | Where to save it (default: screenshot.png, where you are) |
| `--capture FILE` | Save the source, time and file digest in a new JSON file for factory evidence add --capture |
| `--clean SHA` | Record a clean commit in --capture (full ID) |
| `--changed [BASE]` | Record a changed copy in --capture, optionally with its full base ID |

Refused when the session's ticket is a run review: `factory screenshot`. *A run review reads the factory's record and runs nothing: there is nothing for a browser to show.*

## `factory record`

Save a recording of a short flow through the web pages you are serving, into your working copy.

```
factory record [--step STEP] [--steps-file FILE] [--size SIZE] [--to FILE] [--capture FILE] [--clean SHA | --changed [BASE]]
```

Run a few steps in the session's evidence browser and save a recording of them as a WebM. The steps, in order: `open <address>`, `click <selector>`, `type <selector> <text>`, `press <key>`, `hover <selector>`, `wait <seconds>`, `wait-for <selector>`. The first is `open`. Put quotes round a selector or a text that holds a space. At most 40 steps and 80 seconds; a step has 10 seconds, an `open` 30. When a step fails the command exits 1 and says which, and what was recorded up to there is still saved.

| Word or flag | What it is |
| --- | --- |
| `--step STEP` | One step, in quotes (repeat for each, in order) |
| `--steps-file FILE` | Or: a file with one step on each line |
| `--size SIZE` | Phone, tablet or desktop, or a width and height such as 1280x720 (default desktop) |
| `--to FILE` | Where to save it (default: recording.webm, where you are) |
| `--capture FILE` | Save the source, time and file digest in a new JSON file for factory evidence add --capture |
| `--clean SHA` | Record a clean commit in --capture (full ID) |
| `--changed [BASE]` | Record a changed copy in --capture, optionally with its full base ID |

Refused when the session's ticket is a run review: `factory record`. *A run review reads the factory's record and runs nothing: there is nothing for a browser to show.*

## `factory browser`

Print the address of a browser your own test script can connect to, started if it is not there.

```
factory browser
```

Start a browser beside this session, if none is there, and print the one address it takes connections on, over the DevTools protocol that Chromium speaks (CDP). Your script needs a library that can connect to a running browser that way, and no browser of its own.

Refused when the session's ticket is a run review: `factory browser`. *A run review reads the factory's record and runs nothing: there is nothing for a browser to show.*
