---
title: Evidence
terms:
  - Evidence
  - Evidence browser
  - Upload token
covers:
  - engine/factory/modules/github/uploads.py
  - engine/factory/evidence.py
  - engine/factory/modules/browser/
  - deploy/browser.Dockerfile
  - deploy/browser/
---

# Evidence

## What it is

**Evidence** is what an agent attaches to back its claim about its work: a picture, a short
recording, or the output of a command, each with a caption. It is the agent's claim, not proof.
The checks decide pass or fail.

You see evidence in two places:

- under **Evidence** on the ticket's page in the Console, with the newest pictures on the
  ticket's card on the Bench
- in the text of the ticket's pull request, under the heading Evidence.

On the ticket, open **Evidence**. Tap a picture or press **Full screen** on a recording to open it at the size of the
screen. Swipe sideways (or press the arrow keys) to move between pictures, tap the picture to show
or hide its caption, and close it with the cross or Escape.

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
