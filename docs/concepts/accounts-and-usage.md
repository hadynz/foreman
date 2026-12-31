---
title: Accounts and usage
terms:
  - Provider
  - Account
  - Usage
  - Run review
  - Suggested ticket
covers:
  - console/src/bench/usage.ts
  - console/src/bench/preview.tsx
  - engine/factory/accounts.py
  - engine/factory/allowance.py
  - console/src/components/account-limits.tsx
  - engine/factory/agents/
  - engine/factory/record.py
  - engine/factory/velocity.py
  - console/src/pages/velocity.tsx
  - engine/factory/routing_report.py
  - console/src/pages/routing-report.tsx
  - engine/factory/modules/reviews/
  - engine/factory/prompts/review.md
  - engine/factory/store/migrations/042_review_measures.sql
---

# Accounts and usage

## What it is

- A **provider** is the company an agent's model use is billed to.
- An **account** is one sign-in or API key with a provider. A provider can have many accounts.
- **Usage** is what a turn used, as its agent program reported it: tokens in, tokens out, tokens
  read from a cache, and its cost in money when the program gives one.
- A **run review** is an agent's look back over the factory's recent work for waste. It ends in
  findings and suggested tickets. It starts nothing. It receives no names or values of
  [project environment variables](../guides/project-variables.md).
- A **suggested ticket** is a draft ticket a run review filed. It stays a draft until you start
  it.

## Why it exists

You bring the accounts that pay for the factory’s work. Sessions run through coding-agent
programs. Before a session starts, [Automatic](sessions.md#automatic-difficulty) can also use
an account to assess the ticket. For a Codex API key, this assessment goes directly to
OpenAI’s Responses API with tools disabled.

An agent program keeps its sign-in in one folder. With one folder there can be only one sign-in,
and every session would share it. So the factory gives each account a folder of its own. Two
accounts of one provider can then run sessions at the same time, and a usage limit on one account
holds only that account.

Agents spend tokens when nobody watches. So the factory keeps what each turn used, and an agent
can look back over recent work for waste.

## How it works

### Accounts

1. **You add an account** in the Console, under Settings → Providers: the agent it is for, its kind,
   and the key or token. A label of your own is optional. With none, the factory names the
   account: by the email in a Codex subscription's sign-in, or else by agent and kind, such as
   "Claude subscription". It asks nobody for a name.
2. **Foreman checks the account** by running a small real turn. It can take up to a minute.
   When the answer arrives, Foreman stops the agent's program and waits for it to end.
   A green dot means the check passed, a red dot means it failed and a hollow dot means
   the account has not been checked. Use the pulse icon to run another check. **Update models**
on Settings → Providers checks every account of a provider this way, so a newly launched model
reaches the picker, and says which models are new.
3. **A session is given one account** when it starts: an account of its ticket's agent that
   passed its check and is not held. Foreman prefers an account whose saved model list includes the
   selected model and reasoning level. Among equally suitable accounts, the one used longest
   ago goes first. A missing list does not disqualify an account.
4. **A session keeps its account while it uses the same agent.** Switching agents starts a new
   conversation with a checked account for the selected agent. The working copy stays in place.
   Usage already recorded stays with the agent that used it.
5. **A session's container holds its own account's folder and no other.** An API key is handed to
   the turn when it starts. Each turn starts with a clean environment, so nothing but the chosen
   account's credential reaches the agent program. Removing an account and adding another
   gives the new account a fresh folder. It cannot inherit the old model list or sign-in.

There are two kinds of account:

- **An API key.** The simplest kind. Use is billed to the key.
- **A subscription.** A sign-in made with the agent program's own sign-in flow, on a computer
  with a browser. You paste what it gives you into the Console. For Claude Code that is the one
  long OAuth token that `claude setup-token` prints, and not an API key.
  [Sign in an agent account](../guides/sign-in-an-agent-account.md) has the steps.

### Remaining allowance

Find subscription usage under each account in **Settings → Providers** and on **Agents**.
The logo beside the account name matches the model picker. Hover over it for the provider name.
Providers without a logo show their name beside a generic icon.

Each bar shows the percentage used for one limit. For Claude Code and Codex, **Current session**
covers the provider’s five-hour window across the account, so several tickets can contribute
to it. **Weekly limits** covers seven days. Other providers can report different windows.
Hover over an account or move keyboard focus into its row to see the last check, the age
of the usage reading and reset times in your local time. On touch screens and narrow
windows those details stay visible. A limit warning always shows its reset time.

At 80% used, the bar turns orange and says **Near limit**. At 100%, it turns red and says
**Limit reached**. A hold reported by the provider appears in red even without a reading.
These warnings do not change routing or put an account on hold.

[Most allowance left](sessions.md#model-routing) uses the smaller percentage *remaining*
across the two windows. With several accounts, Foreman compares the account that the usual
model and least-recently-used rules select for each provider. It never adds accounts together.

The Engine asks checked, idle subscriptions for usage in the background about every five
minutes. This request sends no ticket or model prompt. Claude Code can also report limits
during an account check or a turn. Some subscription tokens only provide readings that way.
When a host process uses `FACTORY_AGENT_USER`, Foreman skips idle Claude checks to keep
the token out of sudo arguments. It can still use readings from checks and turns.
The Engine keeps the readings in memory. Restarting it clears them until the next report.

A window becomes unknown when it resets or its reading is more than 15 minutes old.
For readings that arrived separately, the age shown is that of the older usable reading.
An empty bar means 0% used. A missing subscription reading shows **Unavailable**.
You can add both a subscription and an API key for the same provider as separate accounts.
The API key bills separately, so its row has no subscription bars.
Foreman never estimates the percentage from token counts. Missing data does not fail a
check, and a percentage by itself does not place an account on hold.

### Usage limits

1. An agent program reports that its account reached a usage limit.
2. The factory holds that account until the limit resets. New work goes to another account with
   room.
3. When the limit resets, the session carries on from where it stopped.
4. When the program gives no reset time, the account is tried again after half an hour.

A new ticket tries the next provider at the same difficulty. If none can run, it waits and
says why. A conversation already in progress waits for its own account. Agents lists every account,
the result of its last check and when any hold ends.

### Usage

Each agent program says what a turn used when the turn ends. The factory keeps those numbers with
the turn. Spending totals include only money the program reported. Working time is a turn's
length less the time it waited for a connected machine.

When a turn has token counts and a known model but no reported cost, the run review gives
a separate estimate. It uses standard short-context API prices for ordinary input, cache reads,
short cache writes and output. A subscription bill can differ. The estimate uses the
OpenAI and Anthropic rates from December 2026.
A missing model price or token count leaves the estimate unavailable.

On Bench, select a working ticket to see the reported agent, model and usage when available.
The Checks label describes work on the change. A running check alone does not mean an agent
is spending tokens.

The Engine adds usage up by ticket, project, kind of work, agent and day. A day is a calendar day in
the factory's time zone, which you choose under **Settings → General → Time zone**. Until you choose
one, it is the server's time zone. The cost API counts each turn on the day it started.
**Activity** uses the same days. It shows each time as that zone's clock read it at that moment, so a
day in the other season, or one when the clocks changed, keeps its own times. Hover over a time to see
its zone, such as NZST (+12:00).

An assessment is separate from a session turn. Foreman keeps any usage the provider
reports for it with the routing decision. The turn totals cover the work itself.

### Velocity

Open **Activity & reports → Velocity** to see this week across all projects. Pick one project
to narrow the report. Use the arrows to move back and forward, or choose **Day**, **Week**,
**Month** or **Year**. Select a month in the year, then a date on the calendar, to see the
work behind a total. The weekly bars also open individual days.

- **PRs merged** counts each factory pull request on the day it merged. A follow-up that
  merges another pull request counts again. The daily average includes days with no merges.
  The median is the middle time from opening a pull request to merging it. Open a day to see
  its pull requests, newest first, and select one to go to the ticket.
- **Agent time** shows work even on days with no merges. Each turn counts on the day it
  started, with time waiting for connected machines taken out. Work in parallel adds up, so
  the total can exceed 24 hours in a day. A ticket worked on by two agents counts for each
  agent and once in the overall ticket count. Open a day to see which tickets they worked on.

Expand **Factory time** for the exact dates. Days run from one local midnight to the next in
the factory's time zone, including when the clocks change. Weeks start on Monday. An unfinished
period compares merges and turns started by the same local time in the previous period.
If the previous month was shorter, the comparison stops at its end. The average includes
today so far and leaves out future days.

### Routing report

Open **Activity & reports → Routing report** to see how implementation tickets fare after their first
routing decision. Choose a project or all projects and the last 7, 30 or 90 days,
including today in the factory's time zone. The default is 30 days. The report reads
saved history and works with all optional modules off. Opening it never calls a model.

A ticket counts once, on the day its first turn started. This includes work from plans.
If a ticket starts on Simple and moves to Hard, **Simple** gets the result, working
time and tokens for the whole ticket. Switch to **Provider** or **Model** to group
by the first turn's provider or by provider, model and reasoning together. A requested
value means the provider didn't confirm what ran. **Exact model** means the first
choice had no difficulty. **Unknown** means the history is missing.

- **Done** is the share of started tickets that are done now. The denominator includes
  unfinished, closed and shelved tickets.
- **Retried** counts a ticket once if failed delivery checks sent it back to work.
  A reply, restart or provider limit alone doesn't count.
- **Median work** uses each ticket's completed turns, less time waiting for machines.
  Running turns make the timing incomplete. Tickets with no completed turn have no time yet.
- **Tokens used** adds reported input and output across all turns. Cached input is
  already included. Assessment usage is separate. Partial means some readings are missing.

**Routing decisions** can overlap. A successful automatic assessment still counts if
the owner changed the difficulty or chose an exact model before work began. That change
also counts as an override. A provider fallback means the first provider was ineligible.
Choosing another eligible provider on remaining allowance alone doesn't count. Workflow
defaults apply when automatic assessment was off, unavailable or unsuccessful. Each row
shows how many tickets have enough history to answer that question.

Select a total, group or decision to see the matching tickets. Open one and check
**Activity** for later changes. Use Back to return to the same filters and page.

### Reading a ticket on Bench

Select a ticket on Bench to see its status, including on a busy conveyor where only its
number may be visible. When checks pass after a merge,
the ticket shows **Done**. Failures still appear on the Bench. Open the ticket for the full results.

The [evidence preview](evidence.md#review-the-design) identifies the result and its version.
An agreed prototype revision has its own label and adds nothing to the file count.
Scroll inside the card to read a long update, or choose **Maximize card** for more room.
Select a running ticket to see its agent and any model and reasoning level the agent has
reported for this turn. Choose
**Open ticket** to compare those reports with the settings Foreman requested.
If the agent's question comes with a prototype, choose **Try prototype** on the card to open the
ticket with that revision full screen. The box where you answer takes pasted pictures, shown at
its top ([Pictures in your words](tickets.md#pictures-in-your-words)).

The ticket total includes input and output across its sessions. Cached input already counts
toward input. Choose **Open ticket** and see **Activity** for the breakdown. A partial total excludes
turns without usage reports. Pending and unavailable mean the count is unknown.

### The run review

1. **It is off unless you turn it on**, because it spends tokens. Under **Settings → Modules → Run review** you
   choose whether it runs every day, at which hour on the factory's clock, and with which pick.
   The Run review page also lets you change the schedule and start a review immediately.
2. **A review is a ticket of its own kind.** It belongs to no project. Its session waits for a slot
   like any other.
3. **The factory writes it a report** of facts, from the store alone. For each ticket worked on
   in the last three days, it gives:
   - its phases as a timeline, each with its time, and the time spent in each
   - how much of **Working** fell inside recorded turns, and how much was uncovered.
     Both use the whole ticket, to the second. Overlapping turns cover the same time only once.
     Turn work adds each turn separately and subtracts recorded machine waits. The report
     shows overlap and time outside Working separately. Uncovered time has no assumed cause
     and adds nothing to turn work. An unfinished turn leaves the total and coverage unknown
   - each wait on you, with the question or words that started it, shortened, and how it ended:
     answered, closed, or still waiting
   - each session, with its pick, when it started and ended, its turns, working time and tokens,
     reported cost and any separate estimate. Cache reads and writes are shown for each session
     and turn. Both count toward input. A restart can leave partial counts
   - time spent running local test commands in each session and across the ticket. Overlapping
     commands count once. A command that mixes setup and testing includes time for both
   - earlier project and repository names and the projects a repository has moved from
   - the size of each merged change, in files and lines. A ticket sent back and later followed up
     has more than one merged change: each is listed once, numbered, with when it merged
   - each run of its checks, with each check's time, what it ran on, the commit it ran for and
     what started its pipeline (a push, or the change being opened or updated), where the code
     host says so. Two pipelines for one commit show as the same commit with two starters
   - for a draft ticket, which session of which ticket filed it
   - the failing tests named in each failed check log and how often each test failed. When a log
     names none, the report includes its first error and last 20 lines, trimmed for length
   - runs whose checks could not run, because none was given a runner, with the code host's
     reason, apart from the checks that failed. They count as no round sent back to the agent
   - how often the main branch moved under its change (brought up to date, or a conflict sent
     back to the agent)
   - each uncertain check decision, the revisions Foreman could identify and the reason it
     waited or stopped. The report counts unsupported requests for approval against the earlier
     Foreman figure of 3 in 47 check rounds. It separates conflicts found before approval from
     requests withdrawn for conflicts and excludes those withdrawn waits from owner decision time
   - verification holds and retries, including whether a new session followed. The report
     counts each affected visit to Checks once, including time between retries, and adds
     time waiting for Start to show total time held. It counts forced starts separately
     from merges outside Foreman and flags approval bypasses. Compare periods with
     similar numbers of holds against the five-stop baseline
   - waits for a connected machine, usage-limit holds and restarts, given as 0 where there were
     none
   - each turn that ended without a question or a report, with the agent's last words
   - under each visit to **Up next**, why the ticket waited there, period by period, to the
     second, adding up to that visit ([why a ticket waits in Up next](tickets.md#why-a-ticket-waits-in-up-next))

   A section **Up next** totals that over every ticket of the report: the time in Up next, the
   share with a known reason against a target of 95%, the time unknown, the time for each reason,
   and the **ready time**: time a ticket could have started but for a free slot, or had nothing
   known holding it. That is the part more slots could shorten. The Run review page shows the
   same figures under **Why tickets waited in Up next**, in whole minutes, so that you see what
   the next review will be told.

   The report also lists suggestions filed or completed in the last 30 days. For a finished
   suggestion it gives the latest move to Done and lists later starts in the same repository
   from this report. A start is a ticket's first move to Working. Resuming a ticket that was
   already underway does not count.

   **Too early to compare** means fewer than three later starts or less than 24 hours
   since completion. The report gives elapsed time and how much longer to wait or how many
   more starts are needed. Reaching both thresholds allows a comparison. It does not tell
   you whether the fix worked.

   The reviewer saves a private record with each new suggestion. Each fix in a group can
   have its own measure, unit, starting value, denominator or time window, and target.
   For example, retries might start at 3 per 12 runs with a target of 0, while the same
   ticket aims to cut median wait from 8 minutes to 4 over a day. The record stays out of
   issue and change text.

   **What earlier reviews suggested** counts a new completed ticket once, even for a group.
   It lists missing fields and says how many of these tickets have every measure intact.
   A ticket can have all its numbers while it is still too early to compare.
   Older drafts stay outside this count. For those, the report can still read explicit
   observations such as `Check retries: 3 of 12 runs` under **What we saw**.
   Missing readings stay unknown. A title or target never supplies a starting value.

   What was not kept is said to be not recorded, so it is never shown as 0. A change merged
   before this version has no size, and a run of checks before it has no time, commit or trigger for each
   check. A draft filed before it names the owner, not the session that filed it.
   Failed runs whose logs were unavailable also lack the names of failing tests.
4. **The agent reports what it found** and files a suggested ticket for each fix it proposes, ten
   at most. Each names its project, and its repository where the project has several.
5. **You start the suggested tickets you want.** Nothing else starts them.

One review runs at a time. A day with no work to look at is passed over.

## What you set up

The **Run review** module must be on to run a review. Turning it off under
[Settings → Modules](modules.md) keeps the schedule and previous reviews.

- At least one account. See [Sign in an agent account](../guides/sign-in-an-agent-account.md).
- [Model routing](sessions.md#model-routing) in the main menu. Each difficulty has its
  own routing mode, provider order and model choices. An optional exact Run Review pick overrides Hard.
- The run review, if you want it.

## What can go wrong

- **An account does not answer.** The check says why. A key may be wrong or used up, or a
  subscription's sign-in may have run out. Add the account again with a fresh key or token.
- **Agent sessions cannot run.** Then an account's check is refused too, with the same sentence.
  See [Sessions](sessions.md).
- **A subscription may not be allowed for this.** Each provider's terms decide whether a
  subscription may be used unattended. Read them before you add one. A company should expect to
  use API keys.
- **A Codex subscription must be a sign-in of its own**, made for the factory. Codex renews a
  sign-in about weekly, and each renewal ends older copies of it. A sign-in kept in two places
  stops working when one of them renews it.
- **Codex's usage limit is read from its words**, because the program gives nothing else. A reset
  time is read when the words give one.
- **A turn that is cut off reports no usage.** The programs say what they used only at the end.
- **The run review's hour is on the factory's clock**: the time zone chosen under Settings → General,
  or the server's clock until one is chosen, which is UTC in the factory's image.
- **A review that stopped and waits for you still counts as going.** The next one is passed over
  until you close it or start it again.
- **What has been run for real.** A real Claude Code account has shipped a ticket. Codex has
  never been run with a real account. No real turn's usage has been read. The run review and
  exploring an idea of a project have been tested with a stand-in agent only.
