# Foreman

A software factory you run yourself. You write tickets saying what you want; AI coding agents
do the work, show evidence of it, and ship it. Nobody reads the code.

A Foreman install is called a factory throughout: the factory takes a ticket, the factory merges
a change.

## Status

**Early access.** We use Foreman to develop Foreman itself. This gives us experience
shipping changes to one real application. We are still learning how well it works on
other projects and other people's infrastructure.

An earlier private version shipped three products on one home server. This repository
is a rewrite. You can try the ticket workflow in development mode with a fake agent
and local repositories before connecting any accounts.

Read [the safety model](docs/concepts/safety.md) before installing, especially if
[anyone can open issues](docs/concepts/safety.md#public-repositories).
Please [report security problems privately](SECURITY.md).

## Install

On a Linux server with Docker Engine 26.0 or newer and git (for an older Docker Engine, see
[Install on a Linux server](docs/guides/install.md)):

```sh
git clone https://github.com/hadynz/foreman.git && cd foreman
deploy/install.sh
```

The script builds three images, starts the factory, and prints an address and a one-time setup
code:

```
install: The factory is running and has no owner yet.
install: Open:        http://<the server's address>:8080
install: Setup code:  XXXX-XXXX-XXXX
```

Open the address from a browser on the same network and enter the code. That makes you the
factory's first owner. Then, in the Console: add an agent account (Claude Code or Codex), connect
GitHub, add a repository, write a ticket and press Start.

Two things to know before you install:

- **The factory is given the server's Docker socket**, because it starts a container for each
  agent session. Whoever holds that socket can do anything on the server that root can: treat the
  factory as you would treat root on that server. No agent gets the socket.
- **Keep it on a private network.** The Console is served over plain http. Its only guard against
  guessing a password is small: a name waits 60 seconds after five wrong passwords, and that
  count is kept in memory. So do not put it on the open internet. Reach it over your own network
  or a private one such as a VPN.

To try it with no accounts at all, with a fake agent and repositories kept on the server:

```sh
FACTORY_DEV=1 deploy/install.sh
```

## Documentation

Everything else is in [the documentation](docs/README.md). The pages you will want first:

| To do this | Read |
| --- | --- |
| Install it: what the server needs, the script's settings, Docker Desktop, what gets installed, logs, removing it | [Install on a Linux server](docs/guides/install.md) |
| See that a newer version exists, update it with one command or one button, clean up what nothing needs, back it up | [Update and back up](docs/guides/update-and-back-up.md) |
| Publish the images that an install pulls and updates from | [Publish the images](docs/guides/publish-the-images.md) |
| Go from the setup code to a first ticket | [Set it up for the first time](docs/guides/first-setup.md) |
| Add an account for Claude Code or Codex | [Sign in an agent account](docs/guides/sign-in-an-agent-account.md) |
| Connect GitHub, add repositories, choose who is an owner, move a repository into another project, say in its agents file how to work in it | [Connect a repository](docs/guides/connect-a-repository.md) |
| Give a repository the tools its tests need: choose a setup script, or have an agent write one | [Prepare a repository](docs/guides/prepare-a-repository.md), [Setup scripts and repository images](docs/concepts/setup-scripts.md) |
| Work from GitHub Issues with labels | [Tickets and their states](docs/concepts/tickets.md), [Labels on issues](docs/reference/labels.md) |
| See what ran on the main branch after a merge, and how it ended | [How a ticket becomes a merged change](docs/concepts/overview.md#after-the-merge) |
| Run steps on another computer, such as a Mac or a Windows PC | [Add a machine](docs/guides/add-a-machine.md), [Connected machines](docs/concepts/connected-machines.md) |
| Have GitHub notify the factory, at a public address for one path | [Set a public address](docs/guides/set-a-public-address.md) |
| See an agent's pictures on the pull request itself | [Evidence](docs/concepts/evidence.md), [Set an upload token](docs/guides/set-an-upload-token.md) |
| Understand what an agent can and cannot do | [The safety model](docs/concepts/safety.md), [Sessions](docs/concepts/sessions.md) |
| Look up a setting, a label or a command | [Settings](docs/reference/settings.md), and the rest of the reference |

## Work on it

```sh
cd engine  && uv sync && uv run pytest          # the Engine and its tests
cd console && pnpm install && pnpm build        # the Console
cd console && pnpm test                         # two journeys, in a real browser, against a real Engine
```

Node 24, pnpm and uv are needed. `pnpm test` needs the Console built first, and Playwright's
Chromium (`pnpm exec playwright install chromium`).
[CONTRIBUTING.md](CONTRIBUTING.md) says how to run every check, and which tests to run when.

## What it will do

- Install on a headless Linux server with one command, then finish setup in a web page.
- Take tickets from more than one ticketing system: GitHub Issues first, Jira later.
- Keep code on more than one code host: GitHub first, Bitbucket later.
- Drive coding-agent programs you already have (Claude Code, Codex, Gemini CLI), with any
  number of accounts.
- Merge a change by itself when its checks pass, and hold the ones that need your approval.
- Run single steps on other machines, such as an iOS build on a Mac.
- Watch what runs on a repository's main branch after each merge, and say on the ticket how it
  ended.

## Read next

- [The documentation](docs/README.md): how the factory works, how to do each task, and every
  setting, label and command.
- [The design](docs/specs/2026-12-20-factory-design.md): what is being built and why, every
  decision, and what is still open.
- [The plan for milestones 1 and 2](docs/plans/2026-12-20-milestones-1-2.md): what gets built
  first.
- [The glossary](GLOSSARY.md): the words this project uses.

## Licence

Apache-2.0. See [LICENSE](LICENSE).
