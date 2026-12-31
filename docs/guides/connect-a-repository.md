---
title: Connect a repository
covers:
  - engine/factory/connections.py
  - engine/factory/modules/github/
  - engine/factory/work.py
  - console/src/pages/connections.tsx
  - console/src/pages/projects.tsx
---

# Connect a repository

The factory works on a repository once two things are done: GitHub is connected, and the
repository is added. Adding a repository makes a project, named after it. GitHub is the only code
host built today.

The factory acts on GitHub under an identity of its own, a GitHub App. It never acts as you.

Use [Settings → Modules](../concepts/modules.md) → **GitHub** to add or manage the GitHub App.
Choose its repositories under **Settings → Projects**. The same installation handles
pull requests and issue sync. You only need to connect it once. If you already have a
connection, keep it. Its repository choices, owners, upload token and notification address
still apply.

If a change stays in Checks, open the ticket for the reason. Check whether GitHub has
started its workflows and whether the App can still read the repository and checks. A protected
branch with no visible results needs investigation before approval. Once the App can
read the results, use **Retry verification** on a held change in **Checks**.

## Before you start

- You are signed in to the Console as an owner.
- You have a GitHub account, or an organisation you may create and install a GitHub App on.
- The repository exists and has a main branch with at least one commit.

## Steps

### Connect GitHub

1. In **Settings → Modules**, select the settings cog beside **GitHub**, then **Add a connection**.

2. Press "Connect GitHub" to let the factory create its GitHub App. The Console sends your
   browser to GitHub with a description of the App. GitHub creates it and sends you back to
   the Console.

   If you would rather make the App yourself, open "Connect an App you made yourself" in the same
   form and paste its App ID and its private key. GitHub's own guide is
   [Registering a GitHub App](https://docs.github.com/en/apps/creating-github-apps/registering-a-github-app/registering-a-github-app).

3. Install the App. The Console says "The GitHub App is made. One step is left: install it."
   Follow the link, and on GitHub choose your account or organisation and the repositories the
   factory may work on. GitHub opens in a new tab.

4. Come back to the Console and check the connection again. It now says where the App is
   installed.

5. Say who is an owner, if you need to. Foreman checks who requested work, changed a
   difficulty or its provider restriction, or removed the approval requirement. See
   [Tickets and their states](../concepts/tickets.md) for the other labels.
   - The App is installed on **your own account**: you are the owner. Nothing to do.
   - The App is installed on an **organisation**: nobody is an owner until you list some. Enter
     the GitHub user names in the connection’s **Advanced → Owners** field. It is saved
     when you leave the field.
   - With one owner, Foreman uses that login for assignments. With several trusted owners,
     select **My GitHub login** under **Advanced**. Each engineer should choose their own
     login. The App cannot tell which person signed into the Console.

### Allow workflow changes when needed

Foreman requests ordinary repository access by default. If a ticket needs to edit a file in
`.github/workflows/`, GitHub also requires permission to write workflows. This lets the App
change what Actions runs, so review the repositories covered by the installation.

In GitHub, open **Settings → Developer settings → GitHub Apps**, edit the App and open
**Permissions & events → Repository permissions**. Set **Workflows** to **Read and write**,
save, then approve the changed permissions on the installation. If a ticket already has a
commit in Foreman, reply asking the agent to retry `factory change open` on the existing branch.
A successful push to Foreman means the Engine has the commit. GitHub can still refuse the branch.

### Add repositories

No project is made by hand. You add repositories, and each one becomes a project.

1. Choose **New → Project** in the main menu. The **Add repositories** form opens.

2. Choose the repositories. They are all of one connection, and you can add up to 50 at once.

3. To keep tickets in Foreman only, open **Advanced** and turn off **Sync GitHub issues**
   before adding the repositories. Sync is on by default for new GitHub repositories. When it is on,
   tickets written here become GitHub issues. Bring in existing issues from **Tickets →
   Import issues** or add `foreman` for a draft. An owner can also add `ready` to import
   and request work. Only the sole assignee’s factory starts it. Foreman creates the labels
   it uses in the repository. Pictures you paste into a ticket or a comment in the Console are
   uploaded to the issue too, which needs an [upload token](set-an-upload-token.md); without one
   the issue says the pictures are on the ticket in the Console.
   Reports on the issue include the agent’s words. The separate [evidence scope and
   explanations](../concepts/evidence.md#evidence-gaps) stay in Foreman.

   When you [create a new ticket as a follow-up](../concepts/tickets.md#after-a-ticket-is-done),
   it uses the same repository. With sync on, GitHub gets a separate issue for the new request.
   The earlier issue stays closed. Foreman keeps the attached discussion out of the new issue.

   With [Automatic](../concepts/sessions.md#automatic-difficulty), Foreman checks assignment
   before sending issue text for assessment and again before starting implementation.
   The assessed difficulty and any provider chosen by [remaining allowance](../concepts/sessions.md#model-routing)
   stay in Foreman. Only choices you set go back to issue labels.
   Check [Activity & reports → Routing report](../concepts/accounts-and-usage.md#routing-report) for the
   choice that applied when implementation started, including any verified issue choice.

   You can change this later for each repository on its project page.

4. Add them. Each repository is now a project of its own, with that one repository in it.

A project is named after its repository:

| The repository | The project is called |
| --- | --- |
| `owner/shop`, and no project is called `shop` | `shop`: the part after the last `/` |
| `owner/shop`, and a project is called `shop` already | `owner/shop`: the whole name |
| `owner/shop`, and both names are taken | `shop 2`, then `shop 3`, and so on |

All the repositories you chose are added, or none. When one cannot be added, the Console names
it and says why.

### Rename a project

Open the project under Settings, Projects, and give it another name.

- A name is 1 to 60 characters, on one line.
- No two projects have the same name. Capitals are not told apart: `Shop` and `shop` are the same
  name.
- Nothing changes on GitHub, and no ticket's key changes.

### Projects with several repositories

Projects keeps existing groups together. Each repository has its own setup script and issue
sync setting. The project shares its machine access, safety patterns and
[environment variables](project-variables.md) across the group. After a move, the repository’s
sessions receive the destination project’s variables on their next turn. No values move with it.

Only the owner API can move a repository. The existing `POST /api/repos/{repo_id}/move`
endpoint takes the destination project ID. A move keeps tickets and history, adds the old
safety patterns to the destination and adopts its machine access. An empty source project
is removed. Wait for running turns to finish before moving a repository.

The run report lists earlier project names and the projects a repository used to belong to.
Foreman also notices a GitHub rename or transfer when the connection lists the same repository
ID under a new name. This records the name for review and leaves the configured push target alone.

### Remove a project

Open the project under **Settings → Projects**. In **Danger zone**, select **Remove project**,
check the project name and confirm. First finish or close unfinished tickets, including drafts,
and wait for running jobs, image builds, pushes and pull request updates to finish.

Foreman stops syncing issues and removes the project’s machine access. The repositories stay
on the code host and you can still read past tickets. To resume work, use **Add repositories**
and select the repositories you need. Each comes back with its history, safety patterns and
setup script. It keeps its last issue-sync setting unless you change it when adding it again.
Grant machine access again on the project page. Removal deletes the project’s variables,
so add any you still need again.

### Choose whether a repository's issues are taken

Each repository has its own switch, "Take tickets from this repository's issues". Two
repositories of one project can differ.

- **Turning it on** starts reading and writing real issues. Open tickets written in the Console
  for that repository get an issue at the next look.
- **Turning it off** leaves the issues that exist as they are. Nothing more is read from them or
  written to them, comments included.

### Choose who can create tickets from issues

Open **Settings → Projects**, select a project and find its repository. Choose
**Who can create tickets from issues?** You can save this before turning sync on.

- **Owners only** accepts issues opened by an owner listed on the connection or by
  Foreman's own App. To limit human authors to yourself, keep only your GitHub login
  on that list. Others can still report bugs on GitHub. Write a new ticket in your
  own words to act on a report.
- **Anyone, with owner approval** lets you import an outside report directly.
  Its author can edit the instructions while the ticket is a draft or queued.
  An owner still has to authorise work and the assignment rules still apply.

New public project repositories start with **Owners only**. New private ones accept
any author. Foreman checks visibility when adding a new repository. Restoring a
repository, updating Foreman or changing visibility on GitHub keeps the saved choice.
Check the setting before making a private repository public.

This setting controls incoming issues. With sync on, Console tickets and comments can
still appear on GitHub. Keep private information out of tickets for public repositories.
The optional [criteria list](../concepts/tickets.md#acceptance-criteria) and assessments
stay private. Use **Review wording** on the ticket to confirm or correct a proposal
without posting an issue comment. If an issue edit removes a quote, look for the old
result in **Earlier evidence**.
The separate ideas repository has its own sync switch. Keep it private.

### Add safety-floor patterns for a project

Skip this unless the project has paths of its own whose changes must always wait for you.

In **Settings → Projects**, select the project and expand **Advanced**. Under **Safety floor**,
write one pattern on each line. A line that starts with `#` is a comment. The patterns are
saved when you leave the field, and they hold for every repository of the project.
[The safety floor](../reference/safety-floor.md) lists what every project already has.

### Open machines to the project

This step is optional. A repository can ship without Connected machines. If Settings has no
Machines page, check [Settings → Modules](../concepts/modules.md) before planning any remote jobs.

Skip this unless the project's work needs another computer, such as a Mac or a Windows PC.

Open the project under **Settings → Projects**. Under **Machines**, turn on an existing machine
or choose **Add a machine** to register one and give this project access. A new project has
no machine access by default. Each switch controls permission. Beside it you can see whether
the machine was reachable at its last check and when that check ran.
[Add a machine](add-a-machine.md) takes you through it.

### Prepare the repository

The factory reads no file from a repository. An agent finds out how to set a repository up and
how to check it from the repository's own instructions for agents: its agents file first
(`AGENTS.md` or `CLAUDE.md`), its README second. The factory names no command.

Write these in the agents file:

- how to set up a fresh copy of the repository;
- how to run its checks;
- how to run what it builds and capture the result, including which version is running
  when a [picture or recording](../concepts/evidence.md#recording-a-capture) is taken. For a
  [comparison](../concepts/evidence.md#compare-two-files), give the agent the same sample data,
  window size and steps to use on both versions. When you have an
  [agreed design](../concepts/ideas-and-prototypes.md#choose-the-agreed-design), ask the
  agent to link its snapshot to the matching After picture in the Console.
- where its specs are kept, if it has a place for them;
- which steps belong on a connected machine, and the commands to run there.

Write them in the agents file, and not only in the README. `AGENTS.md` and `CLAUDE.md` are on the
safety floor, so a change to them waits for your approval. A change to the README does not.

A session has git, Node and Python, and nothing of the repository's own. A repository whose
setup, tests or checks need other tools gets them from a setup script, which you choose under
the project, or have an agent write: [Prepare a repository](prepare-a-repository.md).

The factory reads no `factory.toml`. A repository that still has one is not in error: the file
is ignored. Move what it said into the agents file.

## Check that it worked

- The project is listed under Settings, Projects, with its repository.
- If issues are on, the repository on GitHub has the factory's labels, such as `ready` and
  `state:working`. [Labels on issues](../reference/labels.md) lists them all.
- A ticket you write for the project and start becomes an open change on GitHub.

While the ticket is in **Checks**, Home uses GitHub’s reports and any trial build for
the latest commit on that change. After a push, earlier results no longer count as
activity. Open the ticket to see the individual checks and any trial build output.

When a check fails, the factory reads that check's log from GitHub, with the App's read access
to Actions, and tells the agent the failing tests and what they printed. A check that is not a
GitHub Actions job gives what it reported for the run instead.

The factory also reads whether each Actions job was given a runner. A failed job given none, such
as when the account's spending limit was reached, is not sent to the agent: the ticket waits for
you with what GitHub said about the job, read from its check run. [Tickets and their
states](../concepts/tickets.md) says what happens then.

To have an agent's pictures shown in the pull request itself, give the connection an upload
token: [Set an upload token](set-an-upload-token.md). It is optional.

## What can go wrong

- **"The App is not installed anywhere yet."** Install it on your account or organisation, then
  check the connection again.
- **The repository is not in the list.** The App is not installed on it. On GitHub, open the
  App's installation and add the repository.
- **The repository has no main branch.** An empty repository cannot be added. The Console says so
  and what to do.
- **The repository is already in a project.** Open that project in **Settings → Projects** to
  manage the repository. You can only add it once.
- **The repository is the ideas repository, or was.** It cannot be added. Ideas of no project
  are explored there, and nothing is built in it. An idea of a project is explored in a copy
  of one of the project's own repositories and pushes nothing.
- **A ticket needs changes in two repositories.** That is not built. A ticket works in one
  repository. Write two tickets, one for each, and start the second when the first is done.
- **Two tickets of one project have the same key.** Each came from an issue, and two
  repositories can each have an issue of the same number. The ticket shows its repository.
- **A `ready` label queues nothing.** See [Tickets and their states](../concepts/tickets.md).
- **Only one GitHub connection, installed in one place,** is supported today. Repositories of
  two different accounts or organisations cannot both be connected.
- **What has been run for real.** Creating the App from the Console, installing it, adding a
  repository and opening a change there have been run with a real GitHub account. That was before
  a repository became a project by being added. Adding several at once, renaming a project and
  moving a repository through the API are tested against a stand-in code host and have not been tried by hand.
  Taking tickets from issues, the labels, and the list of owners have been tested against a
  stand-in and never run against GitHub.
