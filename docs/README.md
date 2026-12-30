# The documentation

These pages are for an owner: someone who installs a factory, writes tickets and judges the
results, and never reads the code. They describe what is built today.

## Where to start

- New here: [How a ticket becomes a merged change](concepts/overview.md).
- Installing: [Install on a Linux server](guides/install.md), then
  [Set it up for the first time](guides/first-setup.md).
- Looking something up: the reference pages below.

## The pages

**Concepts** say what a part of the factory is, why it exists, how it works, what you set up, and
what can go wrong.

- [How a ticket becomes a merged change](concepts/overview.md)
- [Tickets and their states](concepts/tickets.md)
- [Sessions](concepts/sessions.md)
- [Setup scripts and repository images](concepts/setup-scripts.md)
- [The safety model](concepts/safety.md)
- [Connected machines](concepts/connected-machines.md)
- [Evidence](concepts/evidence.md)
- [Ideas and prototypes](concepts/ideas-and-prototypes.md)
- [Accounts and usage](concepts/accounts-and-usage.md)
- [The public address](concepts/public-address.md)
- [Built-in modules](concepts/modules.md)
- [Outbound events and API tokens](concepts/integrations.md)

**Guides** take you through one task, step by step.

- [Install on a Linux server](guides/install.md)
- [Update and back up](guides/update-and-back-up.md)
- [Publish the images](guides/publish-the-images.md)
- [Set it up for the first time](guides/first-setup.md)
- [Connect a repository](guides/connect-a-repository.md)
- [Set a project’s environment variables](guides/project-variables.md)
- [Prepare a repository](guides/prepare-a-repository.md)
- [Sign in an agent account](guides/sign-in-an-agent-account.md)
- [Add a machine](guides/add-a-machine.md)
- [Set a public address](guides/set-a-public-address.md)
- [Set an upload token](guides/set-an-upload-token.md)
- [Receive events and use the API](guides/receive-events.md)

**Reference** lists every event, setting, label and command. These pages are written from the code.

- [Outbound events](reference/events.md)
- [Settings](reference/settings.md): the Console's settings and the install settings
- [Labels on issues](reference/labels.md): yours and the factory's
- [The `factory` command](reference/commands.md): what an agent's session can run
- [The safety floor](reference/safety-floor.md): the paths that always wait for your approval

The words these pages use are in the [glossary](../GLOSSARY.md). The
[design](specs/2026-12-20-factory-design.md) and the [plan](plans/2026-12-20-milestones-1-2.md)
are the record of decisions and of what was built when. They are history, not user documentation.

## How these pages stay current

This part is for whoever changes the factory. Every command below is run in `engine/`.
How to run every check, and which tests to run when, is in [CONTRIBUTING.md](../CONTRIBUTING.md).

### The reference is written from the code

One command writes every page under `reference/`:

```sh
uv run python -m factory.docs write
```

Never edit a reference page by hand. Change the code, then run the command. A test fails when a
reference page on disk is not what the command would write now, and names the command.

Names, defaults and rules come from the code itself. The sentence that says what a setting is for
lives in `engine/factory/docs.py`. A setting, label or command with no entry fails a test.

### A page names nothing that does not exist

A test reads every page and fails when one names a `FACTORY_…` setting, a `factory` command or
flag, a label or a Console setting that the code does not have. Every link between pages must lead
somewhere, and a link out of the repository may lead only to GitHub's or Docker's own
documentation.

### Every written page names the code it describes

A concept or a guide starts with front matter:

```
---
title: Sessions
terms:
  - Session
  - Turn
covers:
  - engine/factory/sessions.py
  - engine/factory/workbench.py
---
```

- `covers` lists the files and folders the page describes, from the top of the repository. A test
  checks that each one exists.
- `terms` lists the glossary terms the page is the home of.

When a commit changes covered code, the page must change too, or the commit must say why not.
This command lists the pages that fell behind in a range of commits:

```sh
uv run python -m factory.docs stale origin/main..HEAD
```

For each commit in the range, it finds the pages whose covered files that commit touched. A page
is behind when no commit in the range changed the page itself. There are two ways to clear it:

1. Bring the page up to date, in a commit of the same range.
2. When nothing an owner sees or does changed, say so in the message of the commit that changed
   the code, in a line of its own:

   ```
   Docs-unchanged: the queue is read in one query now; nothing an owner sees changed
   ```

   The line clears that one commit, for every page it touched. The command prints each such line,
   so the reasons can be read later.

Run it before you push. The checks workflow runs it again on every push to `main` and on every
pull request, over the commits of that push.

What it does not do, said plainly:

- It looks only at the commits it is given, and remembers nothing. A push to `main` that fails
  stays red, and the next push is judged by itself. Whoever made the change puts it right in a
  later commit: by updating the page, which is then current again.
- It cannot tell whether a page is right. It only makes sure that somebody looked.
- It follows `covers`. Code that no page covers is never flagged, so add a path when a page starts
  to describe it.

### Every glossary term has one home

Every term in `GLOSSARY.md` is in the `terms` of exactly one page. A test fails when a term has no
home, has two, or when a page claims a term the glossary does not have. Add a term to the
glossary and you must say which page explains it.

A short list in `engine/factory/docs.py`, `AWAITING`, is for terms that have no home yet on
purpose, while the pages of a new part are still to be written. It is empty today.

### The shape of a concept page

Every concept page has the same five headings, in this order: What it is, Why it exists, How it
works, What you set up, What can go wrong. A test checks it.

A page describes what is built today. Something designed and not built is left out, or marked
"not built yet" in one line. Something built and never run for real is said in "What can go
wrong".
