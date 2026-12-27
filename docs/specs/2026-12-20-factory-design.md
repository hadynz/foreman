# Factory design

Status: **the design, with what has been built marked in place.** Written 2026-12-20. Sections
marked "as built" say what the code does; the plan's progress section says how each part was
checked and what was never run.

**Revised 2026-12-21, for three changes that are built.** What the factory works on is a
**project**, one or more repositories, where it used to be an app. The factory reads no file from
a repository: `factory.toml` is gone, and an agent learns how to set up and check a repository
from that repository's own instructions for agents (section 14). And the factory watches what ran
**after the merge** of each change, where it used to watch one named deploy pipeline (section 19).
A decision these replaced is kept where it stood, in one line that says it is superseded and by
what.

**Revised again 2026-12-21, for two more parts that are built.** A repository may have a **setup
script**, and the Engine builds a **repository image** from it, which that repository's sessions
start from (section 14). And a daily **cleanup** removes the working copies and the images that
nothing needs any more (section 14).

This is the founding spec for a rewrite of a private software factory as an open-source
project. It is self-contained: everything needed to understand the design is in this file.
The product is called Foreman. One install of it is a factory, the word used throughout.

Each decision below is marked **Decided** (the owner settled it) or **Proposed** (a
recommendation the owner has not confirmed yet). Section 15 lists each proposal and its status.

## 1. What this is

A factory is software that turns what an owner wants into shipped, checked changes, with AI
coding agents doing the work and nobody reading the code. The owner supplies intent and
judgement: they write tickets, answer questions, and approve the changes that need approval.
Agents do the rest.

A private version of this has run for a month on one home server and shipped three production
apps: a web app, an iOS app that builds on a Mac, and a web app whose output is checked inside
a Windows desktop program. It proved the idea and the rules. It cannot be given to anyone
else: its setup is about twenty hand-run steps, and its owner's hostnames, addresses, accounts
and app names are written into the code.

The rewrite has two purposes:

1. **Anyone can install it** and run their own factory, with nothing about the first owner's
   setup assumed.
2. **The same software serves different environments.** A home setup uses GitHub for tickets
   and code. A company setup may use Jira for tickets and Bitbucket for code. The factory must
   not care which.

## 2. What the first factory taught us

### Rules worth keeping

These came from real failures. Section 13 lists them as behaviours the rewrite must keep.

- A ticket holds the intent. The owner never reviews code; they review outcomes and evidence.
- Agents act under their own identity, never the owner's.
- A change merges by itself when its checks pass, unless it touches the safety floor or the
  owner asked to approve it.
- A working slot is held only while an agent is actually working. Waiting for checks, for the
  owner, or for a busy machine holds none.
- When something cannot be done as asked, the factory refuses and says why. It never falls
  back silently to something else.

### Problems to design out

| # | Problem in the first factory | What caused it |
|---|---|---|
| 1 | The same fact was kept in up to three places (ticket labels, a state file, a database mirror) and they drifted | No rule about who owns each fact |
| 2 | Workflow state was hidden in comment text that two programs had to parse identically | Agents had no direct way to tell the factory anything |
| 3 | An agent's state was worked out by reading its private transcript files and terminal screen | Agents ran in terminal windows, not through a structured interface |
| 4 | The gates were deny-lists the agent's own machine enforced | The agent held credentials that could merge and push anywhere |
| 5 | Setup needed about twenty manual steps across two machines | Everything was provisioned by one long script written for one server |
| 6 | Only two agent programs, each wired in by hand, and one active login per machine | No account model; a separate tool swapped the single login |
| 7 | Reaching another machine meant writing a new wrapper script and editing the scheduler | No model of a machine |
| 8 | Tickets and code had to be on GitHub | GitHub's conventions were written into the scheduler and the prompts |
| 9 | Updating the factory could end live agent sessions | The scheduler updated itself from the folder it ran in |
| 10 | The web UI had no sign-in | It was reachable only on a home network |

## 3. Goals and non-goals

**Goals**

- Install on a headless Linux server with one command, then finish setup in the web UI.
- Nothing is preconfigured: a fresh install has no owner, accounts, projects or connections.
- Tickets can come from more than one ticketing system. GitHub Issues first; Jira later.
- Code can live on more than one code host. GitHub first; Bitbucket later.
- Any number of agent accounts, across providers, including several for one provider.
- Some steps of some projects can run on other machines (a Mac, a Windows PC).
- Gates that an agent cannot reach or change.
- Safe updates while agents are working.
- Open source under Apache-2.0, in one repository with a clean history.

**Non-goals for the first version**

- Agent sessions running on a machine other than the server.
- ~~A container or sandbox per ticket.~~ **Reversed 2026-12-20, by the owner:** each session runs
  in a container of its own (section 5). With one container for the Engine and every session, the
  factory's container was also every project's development machine. Every agent ran as the same
  user, so a session on one project could read another's working copy and every account's folder.
  A tool a project needs that only root can install had to be built into the factory's image by
  whoever installed it. Sessions shared one network, where two servers on one port collide, and
  one set of limits. Updating the factory ended every session. And an owner with many kinds of
  repository needs each to declare its own environment, in the form repositories already have.
- Calling model APIs directly. The factory drives coding-agent programs.
- Building or releasing what a project makes. Whatever a repository's own pipelines do when a
  change merges is theirs to do; the factory watches what ran and how it ended (section 19).
- Several unrelated teams sharing one install.
- Windows or macOS as the server.
- Matching how the first factory was installed and run, or reusing its code.

What the first factory gave its owner is not a non-goal. **Decided 2026-12-20:** the rewrite
builds the same functionality as the first factory's web UI, taking its good parts, unless the
owner has agreed a feature is out of scope. Section 19 lists every feature and where it stands.

## 4. Vocabulary

| Word | Meaning |
|---|---|
| **Factory** | The whole product |
| **Owner** | A person who decides what gets built and judges the results |
| **Engine** | The one long-running program: it decides what to work on, runs agent sessions, holds the gates, and keeps the record |
| **Console** | The Engine's web UI: setup, tickets, what needs the owner, health |
| **Previews** | Serves agent-made prototypes under the Console's own address. Each prototype has an address that cannot be guessed, and each page is shut in a sandbox of its own |
| **Project** | What the factory works on: one or more repositories. A project is made when a repository is added, and is named after it |
| **Ticket** | One unit of work, stating what done looks like. It belongs to a project and works in one of its repositories |
| **Ticket source** | A system tickets come from: GitHub Issues, Jira, or the Console itself |
| **Code host** | Where a repository's code, pull requests and checks live: GitHub, Bitbucket |
| **Change** | A pull request on a code host, whatever that host calls it |
| **Agent** | A coding-agent program the factory can drive (Claude Code, Codex, Gemini CLI) |
| **Pick** | An agent, a model and a reasoning level, chosen together |
| **Provider** | The company an agent's model use is billed to |
| **Account** | One sign-in or API key with a provider. A provider can have many |
| **Session** | One agent working on one ticket, across as many turns as it takes |
| **Workbench** | The image a session's container is started from, unless its repository has an image of its own |
| **Setup script** | One file of a repository, chosen by the owner, that installs the tools its work needs. The factory runs it once, as root, when it builds the repository's image |
| **Repository image** | The workbench with one repository's setup script run on top. That repository's sessions start from it |
| **Fingerprint** | What names one repository image: its script as the main branch has it, the workbench it is built on, and its rebuild count |
| **Trial build** | A build of a setup script as a change would leave it, so that the owner sees whether it builds before approving. No session runs from its image |
| **Rebuild** | The owner asking for a repository image to be built again from nothing |
| **Cleanup** | The factory removing what nothing needs any more: working copies of sessions long over, and images of its own that are no longer used |
| **Slot** | Permission for one session to be working right now |
| **Connected machine** | Another computer the server can run single steps on |
| **Job** | One script run on a connected machine for a ticket. A plain job runs over SSH; a desktop job runs inside the desktop session of the machine's signed-in user |
| **Safety floor** | The kinds of change that always need the owner's approval |
| **After the merge** | What ran on a repository's main branch for the commit a merged change made, and how it ended. The factory watches it; it never starts, stops or repeats any of it |
| **Evidence** | What an agent shows to back its claim about its work |
| **Evidence browser** | A browser the factory starts beside a session, for a picture or a recording of the web pages the session is serving |
| **Upload token** | A token of the owner's own, given to a connection so that the factory can show evidence on a change |
| **Idea** | Something the owner might pursue. It belongs to a project, and is explored against one of its repositories, or to the ideas repository. Either way it is never one of a project's tickets |
| **Ideas repository** | The one repository ideas with no project belong to: where they are explored, where their issues are read, and where prototypes are saved. It is not a project |

The word "worker" is not used: it meant too many things in earlier drafts.

*Superseded 2026-12-21:* three words are gone from this table. **App**, a product the factory
works on, is replaced by **Project**. **App config file**, the `factory.toml` a repository
carried, is replaced by the repository's own instructions for agents (section 14). **Deployment**,
one run of a named deploy pipeline, is replaced by **After the merge** (section 19).

## 5. Architecture

```
Server (headless Linux)
 ├─ Engine: one program, one database file
 │    ├─ Console and Previews (web)
 │    ├─ record: sessions, queue, holds, decisions, outgoing writes, event log
 │    ├─ connectors: ticket sources · code hosts
 │    └─ gates: merge policy, safety floor, the only credentials that can merge
 ├─ session containers: one per session, started by the Engine from the workbench image,
 │    each holding its own working copy and its account's folder, and nothing else
 ├─ evidence browsers: one beside a session that asked for a picture, from the browser image,
 │    on that session's network, holding nothing
 └─ reaches connected machines to run single steps (a Mac, a Windows PC)
```

**Decided**

- The factory lives on a headless server. Agent sessions run on that server, each in a
  container of its own ("A container per session", below).
- Some projects need some steps on other machines. Those machines are connected machines
  (section 10). A session never moves to one; it stays on the server and sends steps over.
- Ticket sources and code hosts are separate, replaceable parts (section 7).
- Previews is part of the Engine and is served on the Console's own port, under the Console's
  own address. An earlier draft gave it a web origin and a port of its own; the owner decided
  against that on 2026-12-20. What keeps a prototype apart from the Console is described in
  section 12.

- One Engine program replaces the first factory's separate scheduler and web UI. They shared
  rules by copying them, and that is where much of the drift came from.
- The Engine is long-running and reacts to events: a change on a ticket source or code host, an
  event from an agent, a timer. It is not a script started every minute.
- Each event is handled in one database transaction that records both the new state and the
  writes to send out. The writes are then sent with an identifier that makes a repeat harmless.
  A crash halfway loses nothing and sends nothing twice.
- One SQLite file is the store. No separate database server.

### A container per session

**Decided 2026-12-20, by the owner. Built 2026-12-20, as the first of three steps** (section 17).
It replaces one container that held the Engine and every session (section 3 says why).

**Two images.** The Engine image holds the Engine, the built Console, git and Docker's
command-line client: the client only, pinned, with no daemon. It holds no agent program. The
**workbench** image is what a session's container is started from: the agent programs at their
pinned versions, the `factory` command, git, Node and Python, and a user that is not root. It
holds nothing of the Engine's. *Since 2026-12-21 there is a third, the browser image, which
neither of these two carries: "The evidence browser", below.*

**What a session's container holds.** Two folders of the factory's data, at the same paths the
Engine knows them by: that session's working copy, and the folder of the account the session runs
on. The agent programs write to the account's folder (a renewed sign-in, and what a later turn
needs to carry on from an earlier one), so it outlives the container. Nothing else of the data is
there: not the store, not the push gate, not another session's working copy, not another
account's folder.

- **How one folder is mounted.** As a sub-folder of the factory's one data volume
  (`volume-subpath`). Existing data stays where it is, and the Engine goes on writing files as it
  did. It needs Docker Engine 26.0 or newer: the Engine asks Docker's version when it starts, and
  says so in one sentence when it is too old. An owner may keep the data in a folder of the server
  instead of a volume; the sub-folder is then mounted directly, on any version. A volume for each
  session and each account was the other way, and was not taken: it moves existing data and puts
  the factory's data in many places.
- **One user id.** A session's container runs as the Engine's own user id, which is never root.
  The Engine makes a session's and an account's folder; the container uses them. What keeps the
  rest of the data from a session is that it is not in the container, and no longer that another
  user owns it. The install script hands an existing install's working copies and account folders
  to the Engine's user, once; nothing is moved.
- **The network.** Each container has a network of its own, and the Engine joins it under the
  name `factory-engine`. A session reaches the Engine there (the session routes and the push gate)
  and the internet: model providers, package registries, the code host for what an agent program
  reads. It cannot reach another session's container, which is on another network.
- **One container for the life of a session.** It is made before the session's first turn. Every
  turn runs inside it, and so does everything else the Engine runs for the session: the clone,
  the git settings, a run review's report. It keeps running while the session waits on the owner
  or on its checks. It is removed when the session ends, within a minute of its ticket being
  closed, and when the Engine starts and finds one whose session is over. It is made afresh at the
  session's next turn when the workbench image or the limits have changed. The working copy and
  the account's folder stay.
- **Named and labelled.** A session's container and network are called after the Engine's
  container and the session: `factory-s12`. Both carry labels saying which factory made them, and
  the factory looks at nothing without its own label.
- **No privileges.** Every capability dropped, no gaining of new ones, never root, and at most
  4096 processes and threads, which is a setting.
- **Limits on memory and processors** are two settings, read and changed like the others, with
  their history: megabytes of memory, and processors, which may be a fraction. Both are off unless
  the owner sets them, since a limit set too low makes real builds fail. They take effect at a
  session's next turn. What a session sees when it reaches one:
  - *Memory.* The server ends one process in the container, usually the one using most. There is
    no swap beyond the limit. When that process is a command the agent ran, the agent sees it fail
    ("Killed", exit code 137) and its turn carries on; the ticket shows nothing. When it is the
    agent program itself, the turn ends and the session stops. The ticket then says that the
    program stopped without a result, that a process in the container was killed for using too
    much memory, and what the limit is; it waits for the owner, who can start it again. The
    container is not removed either way.
  - *Processors.* Work in the container runs slower. Nothing is ended, and the turn's own time
    limit still holds.
  - *Processes.* Starting one more fails ("Cannot fork"). The agent sees that command fail, and
    its turn carries on.
- **Outside a session.** Checking an account runs an agent program with no session. It gets a
  container for that one command, with that account's folder alone, on a network the Engine does
  not join. Development mode's stand-in machine gets a container of its own with its own folder.
- **The seam.** One place in the Engine decides how anything runs as the agent, and nothing that
  runs something for an agent knows which way is in use. There are two ways. In a container: an
  install. As a process on the Engine's own machine: the Engine run from a checkout, and its
  tests, which need no Docker.
- **Without Docker.** An Engine that was told a workbench image and cannot use Docker (no socket,
  a socket its user may not use, too old, no image) starts no real agent's session and never falls
  back to running one beside the Engine. Readiness says why in one sentence, with what to do. A
  ticket that would have started waits and says the same once. An account's check is refused the
  same way. Development mode's fake agent still works, as a process in the Engine's own container.
- **Restart and update.** A session that was working when the Engine stopped is picked up again,
  once, as before. A turn does not outlive the Engine: when the Engine starts, the container of a
  session that was working is removed, since the turn's program may still be running in it, and
  the session gets a fresh one. A session that was waiting keeps its container through an update.
  What it would take for a running turn to carry on through an update is in section 12.

**The costs, which the owner accepted:**

- **The Engine holds the server's Docker socket.** Whoever holds it can do anything on the server
  that root can, so the Engine is as trusted as root there (section 11).
- **An agent still cannot run Docker commands itself.** No socket and no client are in a session's
  container.
- **The first session in a repository that brings its own image waits for that image** (step 2).
  *Superseded 2026-12-21 with that step (section 14): every session starts from the workbench.*
- *Found while building:* a network for each live session uses up Docker's own stock of network
  addresses, which by default is about thirty networks. A factory with more sessions alive at once
  than that needs Docker's `default-address-pools` made larger.

### The evidence browser

**Decided 2026-12-21, by the owner. Built 2026-12-21.** An agent, at any time, in any session that
may run code, may want a picture of the web pages it is serving: to show the owner something, or
as evidence before its change is opened. It asks through the `factory` command (section 9), and
the Engine takes the picture in a browser of the factory's own.

**A picture of the work comes from three places and ends the same way.** The guide tells every
agent this, in general words, so that it knows which way fits.

| What is shown | Where it runs | How the picture is taken |
|---|---|---|
| Web pages the session serves | In the agent's session, on the server | The evidence browser: `factory screenshot`, `factory record`, `factory browser` |
| A desktop program | On a connected Windows or Mac machine | The desktop's picture (section 10): `desktop_screenshot` inside a desktop job, `factory desktop screenshot` outside one |
| A program on a phone | In a simulator on a connected Mac | The simulator's own screenshot command, run by the agent inside a plain job and brought back with `--get`. The factory has no feature for it: the machine's notes or the repository's instructions name the command |

Each ends as a file in the working copy, attached with `factory evidence add`, shown on the
ticket in the Console and listed on the change (section 7).

- **A third image, the browser image** (`deploy/browser.Dockerfile`), beside the Engine's and the
  workbench. It holds Chromium, the fonts pages are drawn with, and one capture script
  (`deploy/browser/capture.py`). It is an image of its own so that the workbench stays small, and
  so that nothing a repository brings for its own sessions (section 14) has to carry a browser.
  It is built from the same base as the
  other two, not from anybody's ready-made browser image; that proved workable. The install
  script and the checks workflow build it as they build the other two, and the Engine is told its
  name as it is told the workbench's (`FACTORY_BROWSER_IMAGE`).
- **The driver is Playwright, in that image only**, pinned to one exact version (1.66.1), which
  also decides which Chromium is installed. It is not in the Engine, the workbench or the
  Console. It is the only dependency this brought.
- **Started on demand.** The Engine starts a session's browser the first time that session asks.
  It is a container of its own, named after the session's: `factory-s12-browser`, labelled as the
  factory's with the kind `browser`. It is removed with the session's container; whenever that
  container is stopped or made afresh, since the browser shared its network; when nothing has
  asked for it through `factory` for 15 minutes; and when the Engine starts, since an Engine
  remembers only the browsers it started itself. It is made afresh when the browser image or its
  memory limit has changed, or the session's container has started again since.
- **It shares the session's container's network** (`--network container:<the session's>`), and
  is on no other. So `localhost:<port>` in the browser is the dev server the agent started, which
  listens on localhost by default. It can reach what the session can reach, and nothing more.
- **Hardened as a session's container is:** the Engine's own user id, never root; every
  capability dropped; no gaining of new ones; at most 1024 processes and threads, which is not a
  setting. **Its memory limit is a setting of its own**, `browser_memory_mb`, 1024 unless the
  owner changes it, with no swap beyond it; 0 is no limit. It is limited by default, where a
  session is not, because a page can ask for any amount and nothing is lost when a browser is
  stopped.
- **It is given nothing:** no working copy, no account folder, no Docker socket, no environment.
  The Engine runs the capture script inside it, with the request on its standard input, and takes
  the picture's bytes from its answer. *Decided while building:* the Engine then hands the bytes
  to the `factory` command, which writes the file inside the session's own container, as it does
  for a desktop's picture. The owner's design said the Engine writes the file into the working
  copy; this way the Engine, which holds the store, never writes to a path an agent named.
- **A failure is the failure of one command, never of a turn.** A page that does not open, a step
  that fails and a browser out of memory each come back as words the agent can act on. For
  memory, the Engine reads from Docker that a process in the browser's container was killed, says
  so with the limit, and removes the container, so the next ask starts a fresh one.
- **Chromium's own sandbox is switched off in that container.** It needs to make user namespaces.
  A container with every capability dropped, no new privileges and Docker's default system-call
  filter may not: run under that filter, Chromium with its sandbox on refused to start
  ("Chromium sandboxing failed"), and with it off took the picture. What holds a page in is the
  container: an ordinary user, no capabilities, its limits, and nothing of the factory's inside.
- **Which kinds of session:** ship, plan, and an idea being explored, which may make a prototype.
  A run review reads the factory's record and runs nothing, so all three commands are closed to
  it. Every kind of session has a working copy, so there is always somewhere to put the file.
- **Without Docker** (the Engine run from a checkout, its tests, development mode with no
  socket) there is no browser. `factory screenshot` then gives a plain grey picture of the size
  asked for, and `factory record` a second of plain grey as a real recording, each saying that it
  is a stand-in, as a stand-in machine's desktop does. `factory browser` is refused there.
- **A missing browser image** is a line of readiness that never blocks a ticket, in one sentence
  that names the image and gives the command that builds it. The agent that asks is refused in
  words that name nothing of the install: only that the owner must put it right, and that Setup
  says how. What Docker itself says when a browser fails goes to the Engine's log, not to the
  agent: what an agent is told may end up in text it writes elsewhere. The Engine looks again
  once a minute and when next asked: nothing needs restarting.

**The three commands.**

- `factory screenshot <address>`: one picture, as a PNG. `--size` takes `phone` (390x844),
  `tablet` (820x1180), `desktop` (1440x900, the default) or a width and height; the first two are
  drawn at two dots to a point and tell the page it is on a touch screen. `--full-page` takes the
  whole page. `--wait-until` says when the page counts as open (`load`, `domcontentloaded`,
  `networkidle`, `commit`), and `--wait-for` waits for something on the page. `--to` says where
  to save it.
- `factory record`: a recording of a short flow, as a WebM. The steps are `open <address>`,
  `click <selector>`, `type <selector> <text>`, `press <key>`, `hover <selector>`,
  `wait <seconds>` and `wait-for <selector>`, given with `--step`, or one to a line in a file.
  At most 40 steps and 80 seconds, so that the call stays under what an agent program allows.
  When a step fails the command says which and exits 1, and what was recorded up to there is
  still saved: it is evidence of what does not work.
- `factory browser`: prints `http://127.0.0.1:9222`, where a browser started for the purpose
  takes connections over the DevTools protocol that Chromium speaks (CDP), on the session's own
  network. It is for the agent's own test script, for a flow too involved for a few steps. The
  script needs a library that connects to a running browser that way, and no browser of its own.
  That protocol was chosen over Playwright's own server because it does not tie the repository's
  test library to the version in the image.

**Run for real**, on a desktop Docker (Engine 25.0.2, arm64): the image builds; a picture of a
page served on another container's localhost; a recording, and one cut short by a failed step; a
script in the session's container connecting to the address; a browser at a 90 MB limit, which
failed the picture with the out-of-memory message and left the session's container running; and
one ticket's session in a container from the workbench image asking for all three through the
`factory` command. **Never run:** on a Linux server; by a real agent; with a real project's dev
server; the image built on x86-64, which is what a server usually is.

### How a page learns that something changed

**Decided 2026-12-20, by the owner: server-sent events.** Built 2026-12-20.

A page of the Console does not ask the Engine over and over. It keeps one stream open
(`GET /api/stream`), and the Engine sends a **hint** down it when something changes. A hint names
what changed and never carries the data: `tickets`, or `ticket` with an id. The page then loads
what the hint names through the routes it already uses, so there is still one way of loading data.

- **Server-sent events, not WebSockets.** One direction is all that is needed. It is plain HTTP, so
  it passes whatever the Console passes. It uses the Console's own sign-in cookie. A browser
  reconnects by itself. Neither side needs a library for it.
- **Hints come from one place: the store's write path.** After a transaction is saved, the store
  says which tables it wrote, and one table in the code turns each of the store's tables into the
  topics that are shown from it. No feature publishes anything, so none can forget to. A table
  added to the store without saying its topics fails a test. A transaction that was not saved
  sends nothing.
- **Two topics may say which one**: `ticket` and `session`. The writers that know say the id: the
  ones that move a ticket, record its phase or add a comment, and the one that records a
  session's events. A write that says nothing sends the topic with no id, which means "whichever
  one you show". A transaction that names some ids is trusted to name every one it touches.
- **Every hint has a number that only grows**, across restarts too: numbering starts from the
  clock when the Engine starts. A page that reconnects says the last number it saw and is sent
  what it missed, out of the last thousand hints, which the Engine remembers and never stores. A
  number too far back, or from before a restart, is answered with one hint that means "load
  everything again".
- **A busy session costs one hint a second for each thing**: the first at once, and one more when
  the second is up if anything came in between.
- **A quiet stream is kept open** by a comment every fifteen seconds, and is sent with the headers
  that stop anything in between from keeping it or holding it back. A browser that goes away is
  noticed on the connection itself, and its place is freed at once. One owner may have sixteen
  streams open; one more closes the oldest. Stopping the Engine ends every stream first, so
  stopping does not wait on them.

| Topic | What a page loads again |
|---|---|
| `tickets` | The list of tickets, of any kind, and the run reviews |
| `ticket`, with an id or none | That ticket's page |
| `session`, with an id or none | That session's events, after the last one the page has |
| `sessions` | The list of sessions |
| `overview` | The overview. Activity and cost have no topic of their own and follow this one |
| `notifications` | The owner's notifications |
| `builds` | The list of builds, and a build |
| `after_merge` | What ran after each merge. A change to one record also sends `ticket`, `tickets` and `overview`, so a ticket's page and the lists need nothing more |
| `projects` | The projects, where an idea can be built, and the ideas repository |
| `connections` | The connections, the public address and its checks, and health |
| `accounts` | The accounts, and health |
| `machines` | The connected machines, and health |
| `settings` | The settings and their history, the owner's devices, and the public address |
| `readiness` | Readiness |
| `all` | Everything the page shows. Sent to a page that reconnects when what it missed is not known |
| `hello` | Nothing. Sent when a stream opens with nothing missed |

Health also shows things no hint covers, such as when the Engine's loop last ran, so its page
loads again by itself as well.

*Superseded 2026-12-21:* the topics `deployments` and `apps` are `after_merge` and `projects`.

## 6. Where each fact lives

**Decided: each fact has one writer.**

| Fact | Lives in | The factory's part |
|---|---|---|
| What the owner wants: ticket text, comments, and labels such as `ready`, `approval`, `priority`, and the pick | The ticket source | Reads it. Writes there only what an owner did in the Console, as the owner's. Its own copy is a cache, never trusted over the source |
| What the factory is doing: which session is working, parked, waiting, held | The Engine's store | Writes it. Also shows it on the ticket (a label, a status) and never reads that back |
| The code and its checks | The code host | Reads; writes only through the gates |

This keeps what works about labels: the owner sets them from a phone, they survive losing the
server, and every ticketing system has them. It removes what did not work: the factory reading
back, as its own state, labels it wrote itself, and the two copies drifting. A label the factory
writes for an owner who set something in the Console is the owner's, and is read as theirs; the
label that shows the factory's own state is never read as state.

A page of the Console holds no fact either. A hint (section 5) says only that something changed,
and an incoming notification (section 7) says only where to look. Neither is ever taken for the
fact itself.

A design goal follows. **If the store is lost, only sessions in flight are lost.** Everything
the owner decided is still on the tickets, and the store can be started fresh.

Ideas and their decision history (section 12) are the owner's words too. **Decided 2026-12-20:**
an idea belongs to the ideas repository, not to a project. Where that repository takes issues, an
idea is an issue there, whichever side it was written on, as a ticket is (below), and the factory
reads it as it reads any ticket source. Rounds and the owner's answers are kept in the store and
shown on the issue, never read back from it. *Partly replaced 2026-12-26 (decision 94):* an idea
may belong to a project. Such an idea lives in the store alone and is never an issue, whether or
not its repository's issues are taken. Ideas with no project are as above.

### As built for GitHub Issues, 2026-12-20

**Where a repository's issues are taken as tickets, every ticket that works in that repository is
an issue**, whichever side it was written on. The same holds for ideas where the ideas repository
takes issues. So the rule for the owner's side is one sentence: for a ticket that has an issue,
the issue's text and labels are what the owner wants, whichever side they were set from.

**Since 2026-12-21, whether issues are taken is a repository's own setting**, kept with how far
its issues have been read. A ticket read from an issue belongs to that repository's project and
works in that repository. An issue's number is its repository's, so two tickets of one project
can both have the key `#5`: every ticket carries its repository's name for the Console to show
beside the key where a project has
several. *This supersedes what was built on 2026-12-20, where the setting was the app's and only
the first repository of each app was read: a ticket now names its repository.*

**The labels.** Two sets, told apart at a glance by the `state:` prefix, by one colour, and by a
description that starts with whose label it is.

| Whose | Labels | The factory's part |
|---|---|---|
| The owner's | `ready`: work on this. `approval`, `priority`, `prototype`: the ticket's settings. `agent:<name>`, `model:<id>`, `level:<level>`: its pick (section 8) | Reads them at every look. Writes one only for an owner who set it in the Console |
| The factory's | One of `state:up-next`, `state:working`, `state:needs-owner`, `state:checks`, `state:approval`, `state:done`, `state:shelved` | Writes it. Decides nothing by it |

- **The state label is one label at a time.** A draft shows none, since the factory is doing
  nothing with it. A closed ticket shows none: its issue is closed, which says it. A shelved idea
  shows `state:shelved`.
- **It is kept in step through the outbox.** Each move of a ticket saves one write in the same
  transaction as the move. When the write is sent it reads the ticket's state again, takes any
  other `state:` label off the issue and puts the right one on. So sending it twice changes
  nothing, the newest state is what lands, it is tried again while GitHub cannot be reached, and
  a failure never holds the move up.
- **It is never read back as state.** At each look at an issue the factory compares the `state:`
  labels it shows with the state the store holds, and when they differ it saves that same write.
  A label somebody changed or removed by hand is therefore put right at the next look, and nothing
  else happens. That comparison is the only use made of a `state:` label.
- **`ready` and the state label sit together.** `ready` is the owner saying "work on this". The
  state label is the factory saying how far it has got. Both are on the issue at once. The factory
  never takes `ready` off by itself, and never decides anything by its own label.
- **The labels are made on the repository** when its issues are first read: the ones above, and
  an `agent:`, `model:` and `level:` label for everything the agent programs offer, each with a
  colour and a description. So the owner chooses them from GitHub's own list instead of typing
  them. A label that is missing later is made when it is next needed. *Not asked for; added while
  building.*
- **The pick labels** go through the same check as a pick set in the Console. No pick label means
  no pick of its own, which is the default pick when the ticket starts. A pick its agent does not
  offer, or more than one `agent:`, `model:` or `level:` label, leaves the ticket with no pick of
  its own and says why on the ticket, and so on the issue: once for each change of the labels,
  never at every look. They are read at every look until the ticket is finished; a session that
  has started keeps the pick it started with, and a change applies to the next session.
- **`approval`, `priority`, `prototype` and the pick count whoever set them**, with one
  exception: `approval` taken off by someone who is not an owner still holds, the label is put
  back, and the ticket says so. Taking it off is the one change among these that lets a change
  merge by itself. *Not asked for; added while building.*

**Which side wins.** The store's copy of the owner's side is a cache. Beside it the store keeps
what it last saw on the issue, or last wrote there: a digest of the title and text, and the
owner's labels.

- At each look, a setting or the text is taken from the issue only when it differs from what was
  last seen there. It was then changed on the issue, and the issue wins.
- What is the same as last time says nothing. So a change made in the Console that has not reached
  the issue yet is not undone by a look that still shows the old label, and a label the factory
  wrote for the owner is not read back as a fresh change.
- A change made in the Console is saved in the store and written to the issue through the outbox.
  The write names the setting, and sends what the store holds for it at that moment, so the newer
  of two Console changes is what lands. What it wrote becomes what was last seen.
- When the same setting is changed on both sides in the same moment, one of the two changes holds
  on both sides afterwards: the one made on the issue, if a look reads it before the Console's
  write is sent, and the Console's otherwise. The two sides do not stay apart.
- A write that GitHub refuses for an hour is given up, as every outgoing write is. The store then
  holds what the Console set and the issue does not, until that setting is next changed on either
  side. Health says that writing to the repository's issues is failing while the write is being
  tried.

**A ticket written in the Console** that works in a repository whose issues are taken is made an
issue there, through the outbox: its title and text as the owner wrote them, what done looks like
under a heading of its own, a last line saying it was written in the factory's Console and by whom
(the owner's name in the Console), and its labels: `ready` if it was started, its settings, its
pick, and its state. From then on it is read like any issue: the same comments, labels and
closing. The same holds for an idea written in the Console, for the draft tickets a plan files,
and for the tickets a run review suggests; the last line of those says which plan, or that a run
review suggested it.

- **It keeps its key.** `T-12` stays `T-12`, since changing a key the owner has seen is worse
  than showing two. The Console shows the issue's number beside it, as a link, as soon as the
  issue exists, and "being created on GitHub" in the moment before.
- **One issue, one ticket.** The write carries the ticket's own idempotency key, and the issue's
  number is kept in the store at once, with nothing awaited in between. If GitHub made the issue
  and its answer never arrived, the write that is sent again first looks for an issue the factory
  wrote with that title and text that is no ticket's yet, and takes that one. An issue is found by
  its number, so the one the factory made is never taken a second time as a new ticket; and while
  an issue is being made, one the factory wrote that the store does not know yet is left for the
  next look.
- **Start in the Console is the owner's `ready`.** The factory puts the label on the issue, as
  its App. A `ready` label counts when an owner put it on, or when the factory's own App did: the
  factory puts `ready` on in that one case only, and nothing but the factory can act as its App.
  The rule is unchanged for everyone else, other bots included. While the store lives the question
  does not even arise, because the ticket is already queued there by the owner; it matters to a
  store that was lost, which has no other record of who pressed Start.
- **`ready` taken off on the issue** takes the ticket back out of the queue, before a session has
  started, whichever side queued it. A ticket queued in the Console whose label has not reached
  the issue yet is not touched: the label was never seen there.
- **An edit in the Console** is saved, shown at once, and written to the issue. In the moment
  between, the Console shows the new words and the issue the old ones; a look at the issue in that
  moment changes nothing, because the issue is as it was last seen. An edit made on the issue
  itself is read while the ticket is a draft or up next, as before; all of the issue's text is
  then what is wanted, without the factory's last line.
- **Closing a ticket in the Console closes its issue**, as not planned. Taking a finished ticket
  up again in the Console (a follow-up, or Start on a closed one) opens the issue again. Both are
  the owner's decisions, so they belong where those live. *Not asked for; added while building:
  a fresh store would otherwise queue a ticket the owner had closed.*
- **Shelving an idea in the Console takes `ready` off its issue**, and resuming it puts it back,
  for the same reason.
- **Tickets written in the Console before this was built**, and those of a repository whose issues
  are turned on later, get an issue at the next look if they are still open: a draft, up next,
  working, waiting, or a shelved idea. Finished and closed ones are left alone. A ticket that
  already had an issue has its state shown, and what was set on it in the Console written as
  labels, once.
- **Turning a repository's issues off** leaves the issues that exist as they are. Nothing more is
  read from them or written to them, comments included.

**The store is lost.** A factory started on an empty store and connected to the same repositories
finds these tickets again from their issues: an open issue labelled `ready`, any open issue in
the ideas repository, and any open issue the factory itself wrote, labelled or not. Each comes
back with its text, its settings and its pick, queued if it was queued and a draft if it was not.
What is lost is what the store alone held: sessions in flight, the timeline, rounds, and the key
`T-12`, which is the issue's own number from then on. A draft a plan filed comes back without its
plan and without the order it was to be worked in.

**What still lives only in the store**, said plainly:

- A ticket that works in a repository whose issues are not taken, or in a stand-in kept on the
  server. For those the Console is the ticket source and the store is where they live.
- A plan and a run review. They are the factory's own steps, made by it from the owner's "build
  it" and from the daily review, and not written by the owner. What they produce, a spec as a
  change and tickets, is on the code host.

## 7. Ticket sources and code hosts

**Decided:** these are two separate parts, because they vary independently. One project may take
tickets from Jira and keep code on GitHub; another may use Jira with Bitbucket.

Only GitHub is built first for each. The code is modelled for more from the start.

### Ticket source

A ticket source must be able to:

- tell the Engine about new and changed tickets, by notifying it or by being asked;
- give a ticket's text, comments, labels, and who wrote each;
- say whether a person is an owner for that project;
- post a comment as the factory;
- show the factory's state on the ticket, in whatever way suits that system.

The Console is itself a ticket source: the owner can write a ticket there with no outside
system. This gives the model a second implementation from day one, which keeps it from taking
GitHub's shape. Where a repository's issues are also taken as tickets, a ticket written in the
Console that works in it is made an issue there, and the issue is where it lives (section 6).

**As built for GitHub Issues, 2026-12-20.** What an issue says is followed for as long as that is
safe to do:

- **Who is an owner.** Each connection carries a list of user names that count as owners, set in
  the Console. With none listed, the owner is the account the App is installed on. An organisation
  is not a person, so an App installed on one has no owner until some are listed, and the
  connection says so.
- **Only an owner's `ready` label queues work.** Who put the label on is read from the issue's own
  events, the newest time it was put on. When that was someone else, a bot, or the events do not
  say, the ticket is kept as a draft and says why, on the ticket and so on the issue. The
  factory's own App counts as the owner here and nowhere else: it puts `ready` on only for an
  owner who queued the ticket in the Console (section 6). `approval`, `priority`, `prototype` and
  the pick labels count whoever set them: they add a wait, reorder, or choose how the work is
  done. `approval` taken off counts only from an owner.
- **`ready` taken off again takes the ticket out of the queue**, back to a draft, when the label
  was seen on the issue and no session has started. A ticket queued from the Console is not
  touched by a label that was never there.
- **Closing an issue closes its ticket**, and stops its session the way closing it in the Console
  does. The factory closes an issue for a ticket that is done, and for one the owner closed in
  the Console.
- **A new title or body is read** while the ticket is a draft or up next. Once an agent has
  started, the owner comments instead.
- **A `prototype` label** marks the ticket as asking for a prototype first (section 12).
- **The pick labels** `agent:<name>`, `model:<id>` and `level:<level>` are the ticket's pick
  (section 8).
- **One `state:` label** shows the factory's state (section 6).

### Code host

A code host must be able to:

- give the Engine credentials to fetch and push;
- open a change, edit its description, and comment on it;
- report the checks for a given commit, with their logs;
- merge a change only if it is still at one named commit, by the best means that host has;
- tell the Engine when a change or its checks move.

### What this rules out in shared code

- A ticket's identity is opaque: `#12` on GitHub, `PROJ-123` on Jira. It is never assumed to be
  a number, or to belong to the same system as the code.
- Conventions such as "Closes #12" in a change, or a branch named after an issue number, belong
  inside the GitHub implementation.
- The factory's states map to each system's own notion. On GitHub that is a label. On Jira it
  is likely a label and a status, since people expect a ticket's status to move.
- Agents' instructions name no host. An agent asks the Engine for a ticket or a check log
  (section 9); it does not call a host's own command-line tool.

### Identity

**Decided:** the factory acts under its own identity on every system, never as the owner.
"The owner said this" and "an agent said this" must always be told apart.

On GitHub the identity is a GitHub App, created during setup. What it is on Jira and Bitbucket
is decided when those are built.

### Incoming notifications

**Decided 2026-12-20, by the owner. Built for GitHub 2026-12-20.** A ticket source or a code host
may tell the factory that something changed, where the owner has brought a public address for
that (section 12). Asking on a timer stays a full equal: a factory with no public address loses
nothing but a little time.

- **One path for every system.** A delivery arrives at `/hooks/{kind}/{connection}`: the kind of
  system, and the connection it belongs to. Jira and Bitbucket will arrive at the same path.
- **Each kind of system says two things about its own deliveries**, both plain functions of the
  request that ask nothing of anyone: whether a delivery was signed with the connection's
  secret, and where it says to look, which is a repository and one or more of three looks:
  tickets, changes, and what ran after a merge. *The third was "deployments" until 2026-12-21.*
- **A notification says where to look, never what is true.** The Engine checks the signature,
  keeps when the delivery arrived, and answers at once. It then asks the system for the current
  state with the same code its timers use: a notification only makes one of the timers' looks due
  now. Nothing else in the delivery is acted on. A forged or repeated delivery can therefore do
  nothing but cause a look, and one about something the factory does not know is accepted and
  ignored.
- **A burst causes one look.** A look waits two seconds for more deliveries about the same thing,
  and never more than ten after the first.
- **The timers stay on, slower.** While a connection's notifications are arriving and its checks
  pass (section 12), the timers that ask it run at a slower pace, so a tunnel that breaks later
  costs delay and never work. With no public address, with a check that fails, or before the first
  notification has arrived, they run as they always did. The first two checks are run again every
  ten minutes, which is how a broken tunnel is noticed.

| Timer | Usual pace | While notified |
|---|---|---|
| A repository's issues | Every minute | Every ten minutes |
| The checks of changes that are waiting | Every twenty seconds | Every two minutes |
| What ran after a merge, for each record that is being watched | Every thirty seconds | Every five minutes |

*Superseded 2026-12-21:* the third timer looked at an app's main branch and its deployments, every
five minutes (thirty while notified), sooner while a deployment was expected. Nothing is read on
the main branch now but what ran for a merge that is being watched (section 19).

On GitHub a delivery is signed with HMAC-SHA256 of its body (section 18). These are the events the
factory asks for, chosen from what the timers read, each with the look it makes due:

| GitHub's event | Makes due |
|---|---|
| `issues`, `issue_comment` | The read of that repository's issues |
| `pull_request` | The look at the checks of the changes that are waiting |
| `check_run`, `check_suite`, `workflow_run` | That look, and the read of what ran after that repository's merges |
| `push` | The read of what ran after that repository's merges |

### What the design must allow for

Jira and Bitbucket are not being built yet. Their public documentation was read on 2026-12-20,
and nothing was tested. These are the ways they differ from GitHub that the shared code and the
Console must allow for from the start:

| Difference | What the design does about it |
|---|---|
| The factory's identity is not always an app. On Jira it is an account an administrator creates; on Bitbucket it is an access token that shows as its own user | "Connect a system" is a step written per kind of system. Some create the identity for the owner; some ask the owner to paste one made elsewhere |
| Jira comments are a structured document, not Markdown, and attaching an image is a separate upload | The Engine keeps every comment in one neutral form. Each connector turns it into what its system takes |
| Bitbucket's merge has no "only if still at this commit" setting, and may finish later | The connector re-reads the change just before merging and waits for the result. The Engine's own gate is the one that counts |
| Requiring passing checks before a merge depends on the paid plan | The Engine never relies on the host to hold a change back |
| A token identity on Jira cannot register for notifications | Asking on a timer is a full equal of being notified, never a fallback path with fewer features |
| Request budgets are much smaller than GitHub's, with no cheap "anything new?" request | Each connector has its own budget and pace, shown in the Console |
| Jira's "changed since" search is exact only to the minute and can lag | The Engine asks with an overlap and ignores what it has already seen |
| A Jira status moves only by an allowed transition | Showing the factory's state is "best effort": a refused transition is reported, and never blocks work |
| Personal tokens are being withdrawn on Jira and Bitbucket | No connector is built on a person's own token |

### Evidence on the change

**Decided 2026-12-21, by the owner. Built 2026-12-21, for GitHub.** The owner wants a ticket's
evidence to appear on the pull request itself, in its Evidence section, with nothing stored in
the repository.

- **The Engine writes the list itself.** The text a code host is given for a change is the
  agent's own, as the store holds it, with one part added: a list of the ticket's evidence, each
  piece with its caption, placed at the end of the section the agent wrote under `## Evidence`.
  A text with no such heading gets one at its end. The part sits between two comment marks, so
  one left in a text from an earlier time is taken out first. The store keeps the agent's words
  without it.
- **When.** When the change is opened; when the agent sends a new title or description
  (`factory change open` again, which until now changed only the store's copy and never reached
  the code host); and when evidence is added to a ticket whose change is open. Each is an
  outgoing write through the outbox (`open_change`, `change_text`), sent at once and tried again
  like any other. Sending one twice changes nothing: it sends what the store holds at that moment.
- **One writer.** The text on the code host is the factory's to write (section 6). An edit made
  there by hand lasts until the next of those three.
- **A picture or a recording is uploaded to the code host** and shown in the list: a picture in
  place, a recording as its address alone in a paragraph, which GitHub shows as a player. Each
  file is uploaded once, and the address it was given is kept with the evidence. A text file of
  output is listed and never uploaded. A picture over 10 MB is listed and not uploaded: GitHub
  takes no larger image.
- **How GitHub is asked: this is not in its API documentation.** The request is the one GitHub's
  own command-line client makes for its `--attach` flag, read from that client's source on
  2026-12-21 (`internal/attachments/client.go` in `cli/cli`): one `POST` to
  `https://uploads.github.com/user-attachments/assets`, with the file's name, its type and the
  repository's numeric id in the query, the token as `Authorization: token …`, the type
  `application/octet-stream`, and the file's bytes as the body. The answer is JSON whose `url` is
  the address to put in the text. There is no second step. GitHub may change it without notice.
- **Which sign-in works.** That source, GitHub's own page about the flag, and the client's issue
  14309 agree: the account behind the token needs push access to the repository, and the endpoint
  answers 404, not 403, both to an account without it and to a GitHub App's installation token,
  whatever the App may do. The client stopped refusing an App's token itself in October 2026
  (its pull requests 14804 and 14805) and leaves it to the endpoint, which still answered 404 to
  one in reports from November and December. A person's token works.
- **So the owner may give a GitHub connection one upload token**: a personal access token that
  the Engine uses only to upload evidence. It is kept as the connection's other secrets are,
  never shown back, and never given to an agent. This is the one place the factory uses a
  person's token; everything else it does on GitHub it does as its App (Identity, above).
- **Two sign-ins are tried at every pass, in this order:** the App's own, then the upload token
  where there is one. So uploads carry on by themselves on the day GitHub takes an App's token.
  Within one pass an App that was just refused is not asked again for the next file.
- **With no token, or when both are refused,** every piece is still listed with its caption, and
  the list says that the pictures are on the ticket in the Console, naming the ticket by its key
  ("on ticket T-12 in the Console"). **It never carries the Console's address.** A change's text
  can be read by whoever can read the repository, and where an install's Console is belongs to
  that install. The Engine keeps no such address. **Nothing is ever stored in the repository.**
- **A failed upload never holds a change up.** The change is opened, or its text sent, without
  the picture; what the last upload came to is kept on the connection and shown with it; and the
  next pass tries again. A pass that was refused stops there, since what refused one file would
  refuse the next.
- **Setting the token.** The Engine asks GitHub whose the token is, which shows that GitHub
  accepts it, and says the account's name. It does not check that the account may push to a
  repository, nor that the endpoint takes an upload from this token: the only way to find out is
  to upload a file, which cannot be undone. Which scope of a classic token, or which permission
  of a fine-grained one, the endpoint asks for is not in GitHub's documentation and was not
  established. Changes that were open and waiting for a token are sent again when one is set.

**For the Console:** each GitHub connection's view carries
`evidence_upload: {token_set, ok, message, at}`, the last upload's outcome, with `ok` null while
none has been tried; `POST /api/connections/{id}/evidence-token` with `{token}` sets the token
and answers with the connection and a `message` saying what was and was not checked; `DELETE` on
the same path removes it. Both write the connection, so a hint is sent. **The Console's page for
it is not built.**

**Never run against GitHub:** the upload, with either sign-in; a recording shown as a player; and
reading a repository's numeric id. All of it is tested against a stand-in. A code host that takes
no uploads, such as development mode's own, gets the list with every piece on the ticket.

### In the Console

**Decided in principle; the details are proposed.** The owner sees one factory, whatever
systems are behind it.

- **Connections.** One page lists every ticket source and code host, with whether it is
  notifying or being asked on a timer, when it was last heard from, and its remaining request
  budget. As built 2026-12-20: a connection says whether it is notifying, when its last
  notification arrived, when it last answered or notified, and the pace its timers run at, in a
  sentence. The request budget is not shown yet. The public address and its checks were on this
  page, and since 2026-12-21 have a page of their own in Setup, because they belong to the whole
  factory (section 12).
- **Projects.** A project is one or more repositories on a code host, plus any number of ticket
  sources. The Console itself is always one of them. **Decided 2026-12-21:** no project is made
  by hand. The owner adds repositories of a connection, and a project is made for each, named
  after it; a project can then be renamed, and a repository moved into another project
  (section 14). **Decided 2026-12-20:** where the code host has issues, a newly added
  repository's issues are also taken as tickets unless the owner says no when adding it. A
  repository that is already added keeps the choice it has: turning this on starts reading and
  writing real issues, so it is never done behind the owner's back.
- **Tickets.** One list across all sources. Each row shows the ticket's own key (`#12`,
  `PROJ-123`) and links out to it. The state shown is the factory's, in the same words for
  every source.
- **Changes.** One list across code hosts, with the same evidence, checks and Approve button.
- **Answering.** The owner may answer in the Console or in the source system; both reach the
  session.

**Decided: an answer given in the Console is posted to the ticket by the factory, marked as
the owner's.** The first factory posted it as the owner, using the owner's personal token. That
needs a personal token for every owner on every system, and Jira and Bitbucket are withdrawing them. The
Engine knows who is signed in to the Console, so it records the answer as that owner's and
posts it under the factory's identity with the owner's name on it. Only the factory can write
such a comment, so it can be trusted when read back.

## 8. Agents, providers and accounts

**Decided:** an owner can add many accounts, across providers, including several for the same
provider.

**Decided: no login-swapping tool is needed.** An agent program keeps its sign-in in a folder
in the user's home directory. One folder means one sign-in, so the first factory had one active
account per machine, every session shared it, and a separate tool swapped it.

Here each subscription account gets its own folder on the server, and the Engine starts each
session with that program's setting for where its folder is. An account that is an API key
needs no folder: the key is handed to the session when it starts. A session's container holds
the folder of its own account and of no other (section 5).

The folder also holds the session's history, so a session cannot move to another account
partway. If its account runs out, it waits for the reset, or a fresh session on another account
continues from the branch.

- Two accounts of one provider can run sessions at the same time.
- A usage limit holds only the account that hit it. New work goes to another account with room.
- A session keeps its account for its whole life.

### What an agent adapter does

One adapter per agent program. It:

- starts a turn in a working copy with a message, and resumes an earlier session with a reply;
- reports what happens as typed events: turn started, tool used, message, usage limit reached
  (with its reset time), turn ended (with the reason, and what the turn used: section 19);
- stops a turn safely;
- signs an account in, and says whether a sign-in is still good;
- says which models and reasoning levels it offers (see "Picks" below);
- states what it cannot do, so the Engine never assumes.

The Engine learns an agent's state from these events. It does not read an agent's private
files or its terminal screen.

Each adapter picks the interface of its program that gives typed events, and these differ
(section 18). Two rules follow from what the programs actually offer:

- **A limit may come without a reset time.** The Engine then holds that account and tries it
  again at growing intervals, and says so in the Console. It never guesses a time from words.
- **Each session starts with a clean environment.** A stray API key in the environment
  overrides a subscription sign-in in at least one program, so the Engine passes only what the
  chosen account needs.

### Picks

**Decided 2026-12-20: an agent, a model and a reasoning level are chosen together, as one pick.**
A model or a level left out means the agent program's own default.

- Each adapter says what it offers. Claude Code offers its model aliases and its effort levels.
  Codex offers its reasoning-effort levels and cannot list its models cheaply, so it takes any
  model name. A pick that names something its agent does not offer is refused, and the refusal
  names the part at fault and lists what the agent does offer.
- The level is passed to the agent program on every turn, in that program's own way.
- A ticket carries its own pick or none. None means "whatever the default is when the ticket
  starts": a ticket never holds a copy of the default.
- **A ticket's pick is the owner's intent, so it lives on the ticket source.** On an issue it is
  up to three labels, `agent:<name>`, `model:<id>` and `level:<level>`, read through the same
  check. A pick set in the Console on a ticket that has an issue is written to the issue as those
  labels (section 6). GitHub does not tell a label's capitals apart, so a model is read in lower
  case for an agent that lists its models, and as it is written for one that takes any model's
  name. A label holds fifty characters: a model's name too long for one stays in the store, and
  the ticket says so.
- A session keeps the pick it started with for its whole life, as it keeps its account. Changing
  a ticket's pick, or the default, affects the next session and never a running one.
- **There is one default pick for now**, in Setup under General. It may be empty, which means
  any agent that has an account, on that agent's own default model and level. It is one setting
  for the whole factory: a default pick for each project is not built (2026-12-21).
- **Later, not built:** the owner means to replace the one default with a table from the
  complexity of a piece of work to a pick. It slots in at the single place where a ticket with
  no pick of its own is given one, when it starts. Tickets do not change when it arrives, because
  they hold either their own pick or nothing.

### Choosing an account

A pure function picks the account for a session from: the agent in the ticket's pick or in the
default pick, which accounts have room, and the owner's order of preference. Its reasons are
recorded. If the pick names an agent that has no account with room, the ticket waits and says
why.

### Sign-in

**Decided:** an API key is the simplest way to add an account and works unattended. A
subscription sign-in is also supported, using the provider's own sign-in flow, with the
credentials kept in that account's folder on the server.

Each provider's terms decide whether a subscription may be used unattended. The Console says so
when an owner adds one; the choice is theirs. For subscription accounts the factory always
drives the provider's own unmodified program, signed in by the account's holder. Anthropic's
published terms, for one, say subscription sign-in is for ordinary use of Claude Code, that
developers building products should use API keys, and that a third party may not route
subscription credentials on behalf of its users
(https://code.claude.com/docs/en/legal-and-compliance). A company install should expect to use
API keys or its own cloud model access.

## 9. How an agent talks to the factory

**Decided:** every session gets a `factory` command and a key that identifies the session. The
agent uses it for everything it tells or asks the Engine. Nothing is inferred from comment text.

| Need | Command (names not final) |
|---|---|
| See what this session has, as it is now | `factory help` |
| Read the ticket and the owner's comments | `factory ticket show` |
| Ask the owner a question or offer a choice, blocking or not | `factory ask` |
| Report progress, or the final result | `factory report` |
| Attach evidence | `factory evidence add` |
| Open or update the change | `factory change open` |
| Read the checks and their logs | `factory change checks` (not built) |
| Run a step on a connected machine, over SSH or inside its desktop session | `factory run --on <machine> [--desktop] [--get <path>]... -- <command>` |
| Wait for, look at, fetch from or cancel such a step | `factory job wait`, `job show`, `job get`, `job cancel` |
| See what is on a connected machine's desktop | `factory desktop screenshot --on <machine>` |
| Take a picture of a web page the session is serving | `factory screenshot <address> [--size <size>] [--full-page] [--to <file>]` |
| Record a short flow through it | `factory record --step "<step>"... [--to <file>]` |
| Get an address the session's own test script can connect a browser library to | `factory browser` |
| See the connected machines open to this project | `factory machines` |
| Publish a discovery round | `factory round publish` |
| Publish a prototype | `factory preview publish <folder>` |
| File a draft ticket: a plan's piece of work, or a run review's suggestion for a project | `factory ticket draft [--project <name>] [--repo <name>]` |

A refused command says what was wrong and what would pass, so the agent's next call can
succeed.

A draft works in one repository. `--project` names the draft's project, for a session whose own
ticket belongs to none (a run review); `--repo` names the repository, where the project has
several. *Until 2026-12-21 the flag was `--app`, and there was no `--repo`.*

**Built 2026-12-20: every session is told what the factory offers it.** Decided by the owner:
every agent is told what the factory offers and may consider it, as a guide to the `factory`
command. As built:

- **One guide, the same for every kind of session.** `engine/factory/prompts/guide.md` gives each
  thing the command offers in a line or two, with when it is worth using: reading the ticket,
  asking the owner and leaving a choice that does not block, reporting, opening the change,
  attaching evidence, publishing a prototype (worth considering on any kind of ticket, before
  building, whenever look or feel matters), a step on a connected machine and following its job,
  a desktop job and a picture of the desktop, filing a draft ticket, and publishing a round. For
  a machine it also says which of three places holds what (section 10), and to put a whole
  sequence into one job. It is the last part of every kind's prompt.
- **It replaced what was scattered.** The two prompt files that described a repository's commands
  and the connected machines are gone. The kind prompts and the shared rules keep their rules (what
  counts as evidence, how a question is written, how a prototype is made, what an exploring agent
  may not do) and no longer describe a command. The rules for a prototype now also reach ship and
  plan sessions, since any of them may publish one.
- **The facts of one session come from one function, used twice.** `engine/factory/guide.py`
  works out from the store: the session's ticket and kind; its project and the one repository it
  works in, with the project's other repositories by name; what a session of that kind may not
  do; and the connected machines open to its project, each with what it offers, whether it
  answered, whether desktop jobs can run on it and the owner's notes about it. A machine that is
  not open to the project is left out. This is written into the session's first message, after
  the guide, and it is what `factory help` prints. *Superseded 2026-12-21:* the facts also held
  the setup and checks commands from `factory.toml`, and which machines fit what that file said
  was needed. Both went with the file (section 14).
- **Built 2026-12-21: how to set up and check a repository is the repository's to say.** The
  factory names no command for it. Every prompt tells the agent to read the repository's own
  instructions for agents and to follow them: its agents file first (`AGENTS.md` or `CLAUDE.md`),
  its README second. A ship session is told to open each in full before any other file of the
  repository and, where they do not say, to work it out from the repository and say in its report
  what it ran.
- **A ticket works in one repository, and its session is told so.** Its working copy, its branch
  and its change are of that repository. Where the project has others, the facts name them and
  say that work which cannot be done without a change in another is to be raised with
  `factory ask`. A plan files such work as two drafts, one for each repository, the second
  depending on the first.
- **Why both.** A session lasts many turns, and a machine can be registered or go away in the
  middle, so only a command stays true. An agent that never runs the command still needs the
  essentials, so they are in its first message too, marked as true when the session started. One
  function makes both, so the two cannot differ in anything but the moment.
- **`factory help` answers for the session that asks.** It lists the commands open to it, each
  with how it is typed and what it is for; what is closed to its kind, each with the refusal it
  gives; and the facts above as they are at that moment. `factory --help` still lists every
  command there is.
- **The commands have one source, `cli.py`.** `factory help` takes its list, how each command is
  typed and its one line from the command's own parser, so it cannot miss one. The guide's words
  are written by hand: words that steer an agent are a prompt and stay under `prompts/`, on the
  safety floor, and `cli.py` is copied alone into the workbench, where it could not read them.
  `tests/test_prompts.py` holds the two together both ways: every command and flag a prompt names
  exists in `cli.py`, and every command in `cli.py` is described in the guide. So a command
  cannot be added without the agents being told.
- **What a kind may not do is one table** in `guide.py`, holding the Engine's own refusals.
  `tests/test_guide.py` tries each as each kind of session and holds the table to what the Engine
  answers, both ways. The first message names the closed commands, and `factory help` gives each
  refusal's words. *The words are not in the first message* because one of them names another
  kind of session, and the stand-in agent in the tests tells a run review from other work by
  those two words in its first message.
- **Built 2026-12-21: a picture of the work, wherever it runs.** The guide gives the one idea in
  general words (web pages the session serves by the evidence browser, a desktop program by a
  desktop job, a program on a phone by a plain job that runs the simulator's own screenshot
  command; each a file in the working copy, attached and never committed), then
  `factory screenshot`, `factory record` and `factory browser` (section 5). The facts of a
  session say how its evidence browser stands:
  ready, a stand-in, or not there and why. The guide also says that the factory lists what was
  attached on the change by itself (section 7), so an agent attaches before it opens the change
  and pastes no picture into the description.
- **To be added to the guide when built**, and not mentioned to an agent until then: a live copy
  of what a session is running that the owner can open. The place is marked at the top of
  `guide.py`.

`factory` is a small command-line program the factory ships and puts on each session's path. It
holds no logic and no credentials. Each call is one request to the Engine on the same server,
carrying the session's key; the Engine does the work and talks to the outside systems.

**Built 2026-12-20: where a session finds the Engine.** A session runs in a container of its own
(section 5), so the Engine is no longer at the session's own machine. The Engine joins the
container's network under the name `factory-engine`, and the `factory` command and git are given
that address. The address a working copy pushes to is set again at the start of every turn, so a
working copy made before sessions had containers follows. The command is one file that needs only
Python's own library. In the workbench image it sits with a Python of its own and the agent
programs under one folder, `/opt/factory`, so that the same folder can be given to an image that
knows nothing about the factory (section 14).

**Built 2026-12-20: a call never outlasts what an agent program allows.** Agent programs cut off
a tool call that runs long, so a command that may wait a long time waits a bounded time instead:
`factory run` waits 110 seconds unless `--wait` says otherwise, which is under the two minutes
the most common agent program allows by default. If its job is not over by then it says so, gives
the job's key, and exits with a code of its own (75). The job carries on, and
`factory job wait <key>` picks it up as often as it takes. A job that failed exits 3, so it can be
told apart from a refusal (1).

It is a command-line program and not a set of tools registered with each agent, because every
agent program can run a shell command, in the foreground or the background, with no per-agent
setup. The same operations can be offered as registered tools later, since both would be thin
layers over the Engine.

Its cost is that agents already know each host's own tool well and do not know this one. Its
help text and the agents' instructions must teach it, and it must cover what agents really use
today, such as reading the log of a failed check. A read-only way to ask the code host anything
else may be needed.

Pushing goes through the Engine too, at a **push gate**: an address the Engine serves, which
takes the session's key and forwards to the code host. A prototype confirmed the design
(section 18). Its rules:

- A session may push only its ticket's own branch. Any other branch, the main branch and tags
  are refused, including when sent in the same push as an allowed one.
- It may not delete the branch or rewrite its history.
- A session's working copy is its own clone whose only remote is the gate. It is not a
  worktree of a clone the Engine owns: a worktree shares that clone's files, so the session
  could change them and go round the gate.
- The gate runs as the Engine's user. The gate's files are not in a session's container at all.
- If forwarding to the code host fails, the push is kept at the gate, the session is told, and
  the Engine retries.

## 10. Connected machines

**Decided:** the requirement is single steps on other machines, not sessions. An agent working
on one project sometimes needs another computer for extra steps: one project builds a program
for a phone on a Mac, another tests against a desktop program on Windows. The agent needs
access, must be told that it has it, and must be told when to use it. Full development on those
machines is not required, and the agent's session stays on the server throughout.

A connected machine is registered in the Console with:

- a name, and how the server reaches it: SSH, and nothing else;
- what it offers, as plain facts: its operating system and the tools on it;
- which projects may use it;
- how many jobs it runs at once;
- notes for the agents that use it.

`factory run --on <machine>` does what the first factory's hand-written wrappers did:

1. copies the ticket's working copy to that ticket's own folder on the machine;
2. waits its turn, saying what holds the machine and how many are ahead;
3. runs the command and returns its output and exit code;
4. brings back named result files (screenshots, recordings, logs).

While a step waits its turn, the session holds no slot and the wait does not count toward its
working time. When the ticket closes, the Engine removes its folder on the machine.

Agents hold no keys to a connected machine. The `factory` command is the only way in.

A job says where it runs: a machine by name (`--on`), or any machine that offers what it names
(`--needs`). *Superseded 2026-12-21:* an app said which machines it needed in its own config
file. No file of a repository says it now (section 14).

### As built

Built on 2026-12-20. Access per project, notes, jobs at once as a number, jobs on Windows,
desktop jobs, the picture of a desktop and the lines of a check were added on 2026-12-21.

The Engine knows how to copy, queue, run and fetch, on `sh` and on PowerShell, over SSH and
inside a desktop session. It knows nothing about any build tool, simulator, phone or desktop
program: those are scripts in a project's own repository, or helper scripts the owner keeps on
the machine, run through `factory run`.

**A machine** has a name; a kind (`ssh`, with a host, a port and a user); its operating system
(`linux`, `macos` or `windows`); what it offers, as short lower-case words such as `xcode`; a
folder where tickets' folders are made; how many jobs it runs at once; notes; and the projects it
is open to. Its operating system counts as one of the things it offers. In development mode there
is also kind `local`: a stand-in machine that is a folder on the server, so the whole path can
be tried with no second computer. Its commands run as the agent: in an install, in a container of
the machine's own that holds that folder and nothing else (section 5).

**The folder** is `factory-work` unless set. It is inside the machine user's home folder, unless
it starts with `/` (on Windows: unless it is a full path, such as `C:/factory-work`). The Engine
says so wherever it describes the folder.

**Access is per project, and the owner gives it.** The owner chooses, per machine, which projects
may use it. The choice is kept in the store and set from the Console, and never in a file of a
repository, because an agent can change such a file. A session of a project the machine is not
open to is not told that it exists: not in its first message, not by `factory help`, not by
`factory machines`. If it names the machine it is refused in the words a machine that does not
exist gets: no machine of that name is open to this project. `--needs` looks only at the machines
open to the project. An idea and a run review belong to no project, so no machine is open to
them, and their sessions are told that `factory run` is closed to them. A new machine is open to
no project until the owner chooses. A repository that moves into another project has the
machines of the project it joins, and no other: a move opens no machine (section 14). *Machines
that existed before this was built were opened to every project that existed then, so that
nothing changed for an install that had them.* A job whose machine is closed to its project
while it waits fails when its turn comes, saying so. *Superseded 2026-12-21:* `needs` in
`factory.toml`, and the warning on an app that no machine open to it offered what it needed, went
with the file. Nothing replaces the warning.

**Notes for agents** are free text on a machine, shown to the sessions of the projects it is open
to, in their first message and by `factory help`. They hold facts about that one machine: where
a program is installed, the helper scripts kept on it, what not to touch. Three places say how
to work on a machine, each its own part, and the guide tells the agents which is which: the
guide says how the factory's commands work; the notes say what is true of one machine; and how
a repository's code is built or tested on such a machine stays in that repository's own
instructions for agents.

**The factory's key.** One ed25519 key pair per factory, made with `ssh-keygen` the first time it
is needed and kept in a folder only the Engine's user can read. The Console shows its public half
and the line to add to a machine's `authorized_keys`; that line starts with `restrict`, so the key
can run commands and move files over SFTP, and nothing else: no forwarding, no terminal. Agents
never hold it.

**The machine's host key** is read and pinned the first time the machine is checked: trust on
first use. It is kept with the machine, shown as fingerprints, and must match from then on. A
machine that answers with another key is refused, with words that say so, until the owner checks
it again and says to forget the pinned key. A machine whose host or port is changed loses its pin,
its last check and the picture kept from it, since it may be another computer.

**Nothing of the Engine user's own SSH setup is used:** no config file, no agent, no other key,
no question asked. A connection that cannot be made in ten seconds fails.

**A job** is one script run on a machine for a ticket. It is a record in the store: machine,
ticket, session, command, whether it is a desktop job, state (`waiting`, `running`, `done`,
`failed`, `cancelled`), when it was queued, started and ended, its exit code, and its output kept
as a log. A log keeps its first megabyte and its last; what lies between is left out, and the log
says how many bytes were cut. A job that runs longer than a set time (an hour unless changed in
Setup, under Limits) is stopped.

**Two kinds of job, on every machine.** A *plain job* runs over SSH and has no desktop. A
*desktop job*, asked for with `factory run --desktop`, runs inside the desktop session of the
machine's signed-in user, for a step that needs a screen. Both take the same steps, wait in the
same queue, and are followed, fetched from and cancelled the same way.

**What `factory run` does**, in order:

1. The `factory` command asks the Engine whether the job would be taken, so a refusal comes
   before anything is packed. It then packs the session's working copy (the files git knows, and
   new files git does not ignore; never `.git`) and sends it to the Engine as a stream.
2. The job waits its turn (see the queue, below).
3. When its turn comes, the Engine puts the working copy in that ticket's own folder on the
   machine. The folder is named from the ticket's id and never from anything an agent types.
   Files the copy before put there are replaced, and files deleted since are removed. Anything
   else in the folder is kept, such as build output git ignores, so a second build is quicker
   than the first.
4. The script runs in that folder, and its output and exit code come back. It is a script for
   `sh`, run in a login shell; on Windows it is a PowerShell script, whose exit code is the one it
   gives to `exit`, or else that of the last program it ran.
5. Result files named with `--get` are brought back into the working copy.

*The copy is made when the job's turn has come, in step 3, not before the wait as the list above
has it.* Made before, a copy could change a ticket's folder under a job of that same ticket that
was still running in it. The cost is that a machine is held while a copy arrives.

**The queue: jobs at once, as a number.** A machine runs as many jobs at once as the owner set
for it: one unless they chose more, and never fewer. Jobs start in the order they arrived.
Desktop jobs run one at a time on a machine whatever the number, because there is one desktop.
Two jobs of one ticket never run together on a machine, because they share a folder. A job that
cannot start holds what it waits for, so nothing behind it takes it first; a plain job may start
while a desktop job ahead of it waits for the desktop. *An agent cannot hold a machine across
jobs:* another ticket's job may run between two of its own. So the guide tells agents to put a
whole sequence (start, test, take the screenshot, shut down) into one job's script. *The number
replaced a switch, "only one job at a time". A machine that had the switch on runs one. A
machine that had it off had no limit, and now runs four at once.*

**What a job is told.** Every job finds the ticket's key in `FACTORY_TICKET` and the project's
name in `FACTORY_PROJECT`, on every system and for both kinds of job, so that a helper script
kept on the machine can name what it makes per ticket. *Until 2026-12-21 the second was
`FACTORY_APP`, which is no longer set: a helper script that reads it has to be changed.*

**What an agent types never reaches a command line.** On `sh`, its script, the names of result
files, and the two values above are sent on standard input. On Windows they travel as files over
SFTP, and the two values are written into the Engine's own script as encoded data. The scripts
the Engine runs are fixed; only names the Engine made (a ticket's folder, a job's number) are
written into them. A result file is named by its path inside the ticket's folder: an absolute
path, or one holding `..`, is refused before anything runs. What comes back in one fetch is at
most 200 MB, and a working copy at most 2 GB.

**Plain jobs on Windows** take the same five steps (copy, run, stop, fetch, remove), written for
PowerShell over the machine's OpenSSH server.

- Each step is one PowerShell script handed to
  `powershell.exe -NoProfile -NonInteractive -EncodedCommand …`, named outright. So it does not
  matter whether the machine's default SSH shell is `cmd` or PowerShell, and the line holds
  nothing either would read as its own. A script is kept short enough to fit the one command
  line `cmd` takes.
- Files travel as tar archives, packed and unpacked with the `tar` Windows ships. *They are moved
  through the SFTP subsystem, with the same key and the same pinned host key, and not through a
  shell's pipe:* sending binary through a Windows shell's pipe is where such things go wrong, and
  SFTP passes through no shell. `restrict` on the key allows it: it rules out forwarding and
  terminals, not subsystems.
- The agent's script is put in the ticket's folder as a file and run there by PowerShell, whose
  process number is written down. Stopping a job ends that process and the whole tree under it.

**Desktop jobs on Windows.** Nothing of the factory's is installed on the machine. Per job, the
Engine:

1. writes the script into the ticket's folder, with a small wrapper that sends all output to a
   log file and writes the exit code to another;
2. registers a scheduled task for that one job, set to run as the signed-in user in their own
   interactive session, and starts it. The task is named `factory-job-<the job's number>`;
3. follows the log over SSH and hands it on as any job's output;
4. on the exit code, removes the task, and fetches the files named.

It is not a second connection: SSH carries all of it. Cancelling a job, or its time limit, ends
the script and everything it started, and removes the task. The SSH connection only follows the
job and does not hold it: when it is cut, the job is looked for again and its log is picked up
from where it stopped.

*A desktop job may be long and quiet,* and nothing assumes otherwise: a program may take minutes
to open, and a dialog may wait for an answer nobody gives. The connection that follows the log
is kept alive by `ssh` itself, a log that says nothing for minutes is simply followed, and the
only limit is the job's own time limit. The script is asked nothing: it has no keyboard, so a
command that waits for an answer gets none at once. Its output is written to the log as UTF-8,
whatever the machine's own code page.

*When a desktop job ends, what it started ends with it.* The wrapper holds everything the script
starts in a job object, which Windows closes when the wrapper exits: so a program the script
left open is closed with the job, however the job ended. This is why a whole sequence has to be
one job. *When the machine restarts under a job,* the task is found not running
with no exit code, and the job is marked failed with that reason. A machine that does not answer
again is given up after a few minutes, with that reason. A task left behind by a job the Engine
lost sight of is told by its name, and cleared before the next desktop job on that machine and
at the machine's next check.

**Desktop jobs on macOS** are the same through a launch agent: a definition made for that one
job, labelled `factory.job.<the job's number>`, bootstrapped into the user's GUI domain
(`launchctl bootstrap gui/<uid>`), kicked off (`launchctl kickstart`), and booted out afterwards
(`launchctl bootout`). The same wrapper, log and exit-code file. When the wrapper exits,
`launchd` ends what is left of its process group.

**Linux** takes no desktop job: one is refused, saying that desktop jobs are built for Windows
and macOS only. **Development mode's stand-in** has no desktop: it runs a desktop job as a plain
one and says so, so that the flow can be tried.

**A picture of the desktop, two ways.**

- *Inside a desktop job,* the job's own script calls `desktop_screenshot <path>`: a function its
  wrapper gives it, under that one name on Windows and on macOS, which saves a PNG at that path
  in the ticket's folder. Named with `--get`, the picture comes back into the working copy like
  any other result file. This is the way to a picture at a known point of a script: after the
  program has opened, say. It has to be part of the job, since a program does not outlive the
  job that started it.
- *Outside any job,* `factory desktop screenshot --on <machine>` saves a picture of the desktop,
  as it is at that moment, into the agent's working copy. It does not wait for the queue, so an
  agent can see the very dialog that holds its own job up. It is open to the sessions
  `factory run` is open to, and refused the same way. It is taken inside the desktop session by
  the same means as a desktop job.

*How a picture reaches the owner:* the agent attaches it to the ticket with
`factory evidence add`, as any evidence, and never commits it. The guide says so. *It is not called `factory screenshot`:* that name
is for a picture of a web page in the evidence browser (section 5). On macOS, a picture
taken by a launch agent may need the Screen Recording permission; the check says so where the
owner reads it.

**Checking a machine verifies by doing**, one line for each thing, in this order:

| Line | What is done |
|---|---|
| SSH answers | A connection is made and a trivial command run: the key is accepted and the host key matches |
| Tools and folder | The tools a job needs are there (`tar`; on Windows, PowerShell and the `tar` it ships), and the folder can be written |
| Signed in to a desktop | The machine's user is signed in to a desktop that is not locked |
| A desktop job runs | A tiny desktop job really runs inside the desktop session, says where it ran, and is removed |
| A picture of the desktop | A picture is taken, and kept for the machine's page |

A line is not run when one it depends on failed, and says so. A line that fails says what was
found and what to do about it, so that a fault can be placed, at SSH or at the desktop, before
any agent is involved. A line takes a few seconds when all is well and is given up after 45, so a
whole check is over within four minutes at the very worst. The last three do not apply to a
Linux machine. **"It answers"** is the first two, and is what a plain job needs. **"Desktop
ready"** is the next two. The owner checks from the Console. A plain job also asks whether the
machine answers, when the last check failed or is more than five minutes old. *Before every
desktop job the Engine asks the machine again whether its user is signed in,* once when the job
is asked for and again when its turn comes, and refuses at once with the reason if not, telling
the agent to ask the owner: only the owner can sign in.

**Setting a Windows machine up.** The Console shows a short PowerShell snippet to paste into an
elevated window on the machine. It turns the OpenSSH server on, sets it to start with Windows,
opens port 22 (the server's own default), and adds the factory's key where that server reads it:
for a user in the Administrators group that is `administrators_authorized_keys` under ProgramData, with the strict
permissions the server demands, and not the user's own file. Signing in by itself, no lock and
no sleep stay manual steps, described beside the snippet.

`--needs <offer,offer>` takes any machine open to the project that offers all of them, the least
busy first. With neither `--on` nor `--needs` the job is refused, in words that say to name one
or the other. When no machine fits, or the one that fits does not answer, the refusal says
exactly that. Each of these refusals lists the machines open to the project. *Superseded
2026-12-21:* with neither flag, an app whose config file named exactly one need used that.

**Waiting costs nothing.** While a session's `factory` command waits for a machine, the session
is marked as waiting. A waiting session is not counted when the Engine counts working sessions
against the slots, so another session may start, and its turn's clock is stopped, so the wait is
not counted toward the turn's time limit. Both count again as soon as the job runs. When the wait
ends the session is working again at once: it does not queue for a slot, so for a while more
sessions may be working than there are slots, and no new one starts until that has passed.

**Cleanup.** When a ticket is done or closed, its waiting jobs are cancelled, a job of it that is
still running is stopped, and its folder is removed from every machine it used. The removal is an
outgoing write, so a machine that cannot be reached is tried again. After a restart of the Engine,
a job that was running is marked failed with that reason, and waiting jobs keep their place.

**A ticket that ends with no change to the code** is not built for, and is recorded here because
a step on a machine makes it likely: "open the program on that machine and show me a picture of
it" changes nothing in the code. As built, a ship session cannot report such work done:
`factory report --done` is refused until a change is open, and a change cannot be opened with
nothing pushed. The agent attaches the picture as evidence and tells the owner the result with
`factory ask`; the ticket then waits on the owner, who reads it and closes the ticket. The guide
tells agents to end this way and never to commit something only to have a change. Whether such a
ticket should be able to end as done by itself is not decided (section 16).

**Recorded, not built:**

- *Release builds through a code host's own runner on the same Mac stay outside the factory's
  queue.* A machine may also run a code host's runner, which builds a release when a change
  merges. The factory neither starts those builds nor counts them: its "jobs at once" is about
  its own jobs only, so a release build and a job may run together.
- *An agent gets a script on the desktop, and pictures of it; not a live view with a mouse and a
  keyboard.* What drives a desktop program is the script the agent wrote. Watching the screen and
  steering it by hand, as a person at a remote desktop would, is not offered.

Not run: any of this over SSH to a real machine, on any system. No Windows machine and no Mac
was reachable where this was built, and PowerShell could not be run there. The Windows and
desktop paths are tested as the scripts the Engine composes, and against a stand-in that answers
as a machine would. Section 8 of the plan says how each part was checked, and what is most likely
to need fixing on a real machine.

## 11. Gates and security

**Decided.** The first factory's gates were lists of commands an agent was told not to run. The
gates here are things an agent has no credential to do.

1. **The agent holds no code-host credential.** It reaches the code host only through the
   `factory` command and the Engine's push address.
2. **The Engine decides merges.** A change merges only when all of these hold:
   - its checks passed on its current commit;
   - it touches nothing on the safety floor;
   - its ticket is not marked for approval (the checkbox in the Console, or the `approval` label
     on the ticket's source);
   - it is open, and not a draft.
3. **Approval is tied to a commit.** When the owner approves, the Engine merges the commit they
   saw. A later commit needs approval again, except one the Engine made itself by merging the main
   branch in cleanly after the approval, once its checks pass.
4. **The safety floor** covers: pipelines and check definitions, weakened or deleted tests, how
   the code is deployed, new or upgraded dependencies, AI prompts and model settings, secrets
   and config, a repository's instructions for agents (`AGENTS.md`, `CLAUDE.md`), and the files a
   repository keeps for the factory (`.factory/**`). Each project has patterns of its own, which
   the owner adds in the Console and which hold for every repository of the project. The floor
   is worked out from the files a change touches, read from the push gate's own copy of the
   repository. *Superseded 2026-12-21:* `factory.toml` is no longer on the floor, no pattern
   comes from it, and the rule that a faulty one held every change is gone (section 14).
5. **Whether a change merges by itself is decided per ticket, never per project.** Decided
   2026-12-20. A change merges by itself once its checks pass, unless its ticket is marked for
   approval or the change touches the safety floor. The safety floor overrides everything. There
   is no setting on a project that turns auto-merge on or off; an earlier draft had one, and it is
   gone. **A code host's own rules still apply**, always: a company that needs a person's approval
   on every change gets that from its code host's rules. The factory's policy adds to those and
   never replaces them.
6. **A session's container is the boundary for an agent.** Decided 2026-12-20, replacing "the
   server is the boundary, and there is no sandbox per ticket". A session holds its own working
   copy and its own account's folder. The store, the Engine's secrets, the push gate's files,
   other sessions and other accounts are not in its container (section 5). It runs as a user that
   is not root, with every capability dropped and no way to gain one.
   - **What a session can reach:** the Engine's session routes and push gate, with its turn's key;
     and the internet. It cannot reach another session's container.
   - **What it can still reach, which the factory does not close:** the server's own addresses,
     and whatever else is on the server's network. A container is not a firewall. An owner should
     still not put the server on a network holding things an agent must not reach.
   - **The Engine holds the server's Docker socket, and is therefore as trusted as root on the
     server.** It needs the socket to start a container for each session. Whoever holds it can
     start a container that does anything on the server. The owner accepted this cost. The Engine
     runs as a user that is not root, and the install script gives it the socket's group.
   - **An agent never gets the socket, in any form:** it is not mounted in a session's container,
     nothing passes its address on, and the workbench image holds no Docker client. So an agent
     cannot run Docker commands.
   - A turn's environment, which holds its key and its account's credential, is passed into the
     container by name. No value of it is on a command line.
   - **A session's evidence browser is a second container, and holds nothing** (section 5). It
     opens pages an agent names, so it is given no folder, no key and no socket, and the same
     lack of privileges as the session's own container, with a memory limit. It reaches what the
     session reaches. Chromium's own sandbox is off there, because it cannot start; the container
     is what holds a page in. A picture leaves it as bytes the Engine reads, never as a file the
     Engine is told to write somewhere.
   - **The upload token is a person's token, kept by the Engine** (section 7). It is the one
     credential of the owner's own that the factory holds for a code host. It is used for one
     request, to one address, and reaches no session. It is in the store with the other secrets,
     which are not encrypted, so whoever has the server's data has it: the owner should give it
     no more than the upload needs, and an expiry date.
7. **Previews is served under the Console's own address, and every prototype page is shut in a
   sandbox**, because agents write its pages. Decided 2026-12-20, replacing a separate web
   origin. Each file is sent with headers that give the page an origin of its own: it can run
   its scripts, but it cannot read the Console's sign-in, call the Engine as the owner, send a
   form, or reach another site. This holds inside the Console and in a tab of its own. A
   prototype's address cannot be guessed, and is open to whoever holds it (section 12).
   **Decided 2026-12-20, by the owner:** prototypes stay on the factory's own address, and are
   not reachable through the public address of item 9.
8. **The Console requires sign-in.** The setup code claims the install and creates a local
   owner account with a password. Sign-in through a connected system, or a company's single
   sign-on, comes later.

9. **One path may be public, and it can do one thing.** Decided 2026-12-20: the owner may bring a
   public address for incoming notifications only (section 12). Built 2026-12-20:
   - The path is `/hooks/`. It needs no sign-in, because everything under it is one of three
     things: a delivery whose signature is checked, the Engine's own self-test, or nothing. The
     Console's pages and files are not served under it, and no route of the Console lies under it.
   - A delivery is refused unless it was signed with its connection's secret, compared in
     constant time. A refusal never says why: an unknown system, an unknown connection, a
     connection with no secret and a wrong signature all get the same answer.
   - A delivery that passes can only make the timers' own looks due, and is recorded only as the
     time it arrived. So a stolen secret, or a replayed delivery, buys a request to the code host
     and nothing else, and no more than one per thing every two seconds.
   - A delivery's body is read up to 5 MB and never further; a larger one is refused. GitHub
     sends up to 25 MB, and a delivery that large is lost as a notification and found by a timer.
   - The self-test path answers only a value the Engine itself sent out a moment ago. To anyone
     else there is nothing there.
   - The secret is made by the Engine, or by GitHub when it creates the App, and kept with the
     factory's other secrets. It is sent to the code host and nowhere else.
   - **What this does not do.** Nothing limits how often the path may be called. The Console
     stays on a private address and must not be made public along with it. Its only guard
     against guessing a password is small: after five wrong passwords for one name, that name
     waits 60 seconds, and the count is kept in memory, so a restart clears it.

Moving merge policy into the Engine has one cost: when the Engine is down, nothing merges by
itself. The owner can always merge on the code host directly.

## 12. Setup, updates and discovery

### Setup

**Decided.** Install is one command on the server. It starts the Engine and prints an address
and a one-time setup code. The rest happens in the Console.

The factory ships as two container images (section 5): the Engine's, and the workbench that each
session's container is started from. The install script builds both, gives the Engine the
server's Docker socket and the group that may use it, and tells the Engine its own container's
name, its data volume's and the workbench image's. It says in its output that the Engine is given
the socket. An install from before sessions had containers is moved over by the usual update:
pull, remove the container, run the script. The data is kept.

There is no "setup complete" flag. The Console works out readiness from facts, each time it is
asked, and shows the one thing missing with how to fix it:

| Fact | Blocks the first ticket? |
|---|---|
| An owner has claimed the install with the setup code | Yes |
| At least one agent account answers | Yes |
| A code host is connected and a repository is added, which makes a project | Yes |
| A ticket source beyond the Console is connected | No |
| A public address is set, it leads to this factory, and a code host gets through to it | No, never: asking on a timer is a full equal |
| A connected machine is registered | No. As built, a machine is never required. *Superseded 2026-12-21:* an app showed which of its needs no machine open to it offered; that warning went with `factory.toml` |
| The Engine can start a container for a session | Yes. Listed only while it cannot, with why and what to do. With development mode's fake agent there, it does not block |

Two more things are chosen in Setup and block nothing: the default pick (section 8), and the
ideas repository (below). Without an ideas repository an idea with no project cannot be recorded,
and the Console says so and where to choose one. An idea of a project needs none.

The last-but-one row matters. Ticket sources and code hosts notify the Engine when something
changes, if the server can be reached from outside. Where it cannot, such as inside a company
network or on a laptop, the Engine asks them for changes on a timer, sending only when
something changed. Both paths feed the same event handling.

### A public address, for notifications only

**Decided 2026-12-20, by the owner.** The factory stays on a private address. The owner may bring
a public https address, a tunnel or a reverse proxy they set up themselves, and point it at one
path of the factory: `/hooks/`. The Console stays private. The factory makes no tunnel.

**Decided 2026-12-20, by the owner: prototypes are not served there either.** The public address
is for incoming notifications only, as built. A prototype is reached where the Console is, on the
factory's own address, and nowhere else (Previews, below).

**Built 2026-12-20.**

- **One setting**: the base address, to which the Engine adds the path. It must be https, and may
  hold no user name, password, query or fragment. It is kept with the other settings, with its
  history. Clearing it turns notifications off and puts the timers back to their usual pace.
- **Three checks say whether it works.** Each is one line: whether it passes, or is not known
  yet; one sentence; and when it was looked at.

  1. **The address leads to this factory.** The Engine calls its own public address with a
     one-time value. The check passes only if that same request came in at the Engine's own
     door, and the answer carries a proof only this running Engine can make. An answer that
     merely repeats the value proves nothing, since any server could send it. When it fails, the
     sentence names the fault: the name does not resolve, the certificate is not valid, a
     different server answered, a login page answered instead (a redirect, or a web page where
     the factory's own answer was expected), it answered with an error, or it timed out.
  2. **The code host can get through.** The first check cannot prove that: a login wall in front
     of a tunnel may let the server in and keep the code host out. So the Engine sets the address
     and a secret on the GitHub App, as the App, and then reads GitHub's own record of its newest
     deliveries: delivered, refused and with which status, or not answered. The check passes when
     the newest delivery sent since the address was set got through.
  3. **Notifications are arriving.** When the last one arrived, as the Engine recorded it.

- **What GitHub's API cannot do** (section 18): switch an App's notifications on, or choose its
  events. Both are tick boxes on the App's settings page. So for an App that is not subscribed to
  every event the factory uses, the second check says exactly what to tick (Active, under
  Webhook; and the events, under Permissions & events) and gives the address of that page.
- **GitHub has no test delivery for an App.** The check says that the first real event will show.
  The owner may also have GitHub send one of its recorded deliveries again, which is the nearest
  thing it offers; what arrives is a notification like any other.
- **An App created while a public address is set is described already subscribed** to the events
  the factory uses, with its notifications switched on and sent to that address. *Not run against
  GitHub.* An App created with no public address is described as it always was, with no events
  and no notification settings, because that description has been run and works from a private
  address; GitHub does not document whether an App may be described with events while its
  notifications are off, and creating the App is the one step a new install cannot do without.
  An owner who brings an address later ticks Active and chooses the events on the App's settings
  page, which the Console links to, naming the events that are missing.
- **The first two checks are run again every ten minutes** while an address is set. Clearing the
  address does not tell GitHub: it goes on sending to the old address until the owner unticks
  Active on the App's settings page, and nothing arrives.
- **Readiness** counts the address as reachable when it is set and the first two checks pass. It
  never blocks.

### Updates

**Decided.** The Engine keeps all state in the store, so it can restart at any time. Before an
update it stops starting new turns and asks each running turn to stop safely: a tool call in
progress finishes, later ones are refused, and the turn ends. The wait has a fixed limit. After
the update each stopped session is resumed and told to check what took effect before repeating
a step. A failed start rolls back to the previous version.

**As built, 2026-12-20, with a container per session.** An update replaces the Engine's container
and leaves every session's container alone. A session that was waiting, on the owner or on its
checks, keeps its container, and its next turn runs there. A session that was working has its turn
cut off: its container is removed when the new Engine starts, and it is picked up again, once,
told that it was cut off. Stopping turns safely first is still not built. Going back after a
failed start was built the day after, and is described next.

**As built, 2026-12-21: seeing a newer version, and updating with one command or one button.**
A version is the factory's code at one commit, named by that commit's short form, and baked into
the Engine's image with when the commit was made.

- **Published images.** On every push to `main`, once the checks pass, the pipeline publishes
  the three images to GitHub's container registry under the repository's owner, each under the
  commit and under the tag `main`: the workbench and the browser first, the Engine last. They
  are for linux/amd64 only. The Engine's image carries, as a label, the subjects of the last 50
  commits. The images are public while the repository stays private, so that label is how an
  install learns what changed. An install may pull the three (`FACTORY_PUBLISHED=1`) or build
  them from a clone, as before.
- **Looking.** Once a day, and when the owner asks, the Engine asks the registry, without
  signing in and saying nothing about the install, whether the image at `main` is another
  version than its own. The Console shows the newer version and what changed. A setting turns
  the daily look off. A factory built from a clone looks too.
- **One routine.** The update's steps are written once, in the Engine's package, and run in a
  short-lived helper container started from the new Engine image, with the Docker socket, the
  factory's data, and the Engine's user and group. It reads the running container back from
  Docker (ports, mounts, groups, restart policy, and the environment it was started with, less
  what its image set), stops it and keeps it whole under another name, copies the store, starts
  the new version the same way, and waits a minute for it to answer. **A failed start goes
  back:** the new container is removed, the store's copy is put back, and the kept container is
  started under its own name. How it went is written to a file in the data, which the Engine
  that comes up shows. The newest three copies of the store are kept.
- **Two ways to start it.** `deploy/update.sh` on the server, which takes no settings and works
  for both kinds of install; and a button in the Console, for an install from published images
  only, where the Engine pulls the new image and starts the helper. No `factory` command and no
  session route reaches either: an agent holds nothing here.

**Still not built:**

- **Stopping turns safely before an update.** An update cuts off a working turn, as before. The
  Console says how many sessions are working before the owner confirms.
- **Updating by itself when nothing is working.** Later, and off unless the owner turns it on.
- **Images for other kinds of server** than linux/amd64. They build from a clone.

None of this has run against a real registry or on a real server.

**Not built: a turn that carries on through an update.** Its container already outlives the
Engine. What is missing:

1. A turn started apart from the Engine's own process, writing what it prints, and how it ended,
   to files in a folder of the session that the Engine can read.
2. The three adapters reading a turn from such a file, from a place they can find again, and not
   from the program they started.
3. The store keeping, for a running turn, how far its output has been read, and its key staying
   valid across the restart. Today a restart ends the key.
4. The new Engine joining the session's network before it reads on, and the `factory` command
   trying again while the Engine is away. Today a call made then fails, and the agent sees it.
5. The turn's time limit, and the wait for a connected machine, worked out again from the store.

### Discovery

The first factory has a working path from an idea to a plan, and it carries over:

1. The owner records an idea. It names no project, or since 2026-12-26 one project (below).
2. An agent explores it in **rounds**. Each round ends in a finding or in one **decision card**
   for the owner: options, what each gains and loses, and a recommendation. A card keeps its
   identity across revisions, and only a choice on the newest revision settles it.
3. A round may carry a prototype, served by Previews.
4. When the idea is ready, the owner commits to it and says which repository to build it in. A
   second agent interviews the owner on what is still open and writes a spec as a change needing
   approval, plus draft tickets, in that repository's project.
5. Merging the spec is the owner's yes to the plan. The draft tickets can then be queued.

What changes is the transport: an agent publishes a round with `factory round publish`, and the
Engine checks its shape. Rounds are no longer structured data hidden in comments.

### The ideas repository

**Decided 2026-12-20: an idea belongs to an ideas repository, not to a project.** Ideas therefore
stay out of every project's backlog and never ship. An idea is shown with no project.
*Partly replaced 2026-12-26 by decision 94: an idea may belong to a project* (Ideas of a project,
below). What follows still holds for an idea with no project.

- **There is one ideas repository**, chosen in Setup from the repositories a connected code host
  can reach. A repository that is in a project cannot be chosen, and the ideas repository is
  never listed among the projects: it is not one. (The store keeps its row in the projects'
  table, told apart by a flag. That is how it is kept, and nothing calls it a project.)
  Development mode makes a stand-in on the server, so ideas work there from the start.
- **An exploring session works in a copy of the ideas repository**, through the push gate like
  any session, though an exploration pushes nothing. It does not see any project's code. The
  planning session, which comes after "build it", works in the repository the owner chose.
- **Another can be chosen at any time.** Ideas already explored in the one before stay there,
  with their sessions, so nothing is refused because an idea is being explored. New ideas go to
  the new one.
- **Ideas also come from the ideas repository's issues**, where its code host has issues. This
  is on from the moment such a repository is chosen. It uses the same reading and writing as
  the issues of a project's repository (section 7), with one difference: there, every open issue
  is an idea. It is a
  draft until it is labelled `ready`, which starts exploring it. The owner's comments on the
  issue reach the exploring session as the owner's words. Each round is shown on the issue as a
  comment anyone can read, and the issue is closed when the idea is built. *This was decided by
  reading the owner's answer, "do it as the first factory did", and not confirmed in so many
  words. It is one switch on the ideas repository, in Setup, so it is easy to turn off.*
- **An idea written in the Console is made an issue in the ideas repository**, where that takes
  issues, as a ticket written in the Console is in its repository's (section 6). With issues
  turned off there, or in a stand-in kept on the server, it lives in the store.
- **"Build it" asks for a repository.** *Proposed, not confirmed by the owner:* the choices are
  every repository of every project, and every repository a code host connection can reach that
  is in no project yet and is not the ideas repository. Choosing one that is in no project adds
  it at that moment, as a project named after it. The plan ticket is made in that project, to
  work in that repository.

### Ideas of a project

**Decided 2026-12-26, by the owner (decision 94): an idea may belong to a project, so that it is
explored against the project's real code.** It replaces the part of decision 16 that said an idea
belongs to the ideas repository and not to a project. Its reason still holds: ideas stay out of
every project's backlog. Ideas with no project work as before.

- **Where it comes from.** Choosing Idea on Bench while a project is open keeps that project, and
  the New idea page has an optional project. Where the project has several repositories the owner
  is asked which one: an idea is explored in one repository. An idea of a project needs no ideas
  repository.
- **It is not one of the project's tickets.** It names the project and the repository, and the
  Console shows the project on the idea's page and in the list of ideas. It is in none of the
  project's lists of tickets or their counts, as the API gives it: its `project` and `repo` stay
  empty there, and the place is given apart, as `in_project`. Its record (tokens and time) stays
  under "Exploring ideas", not under the project.
- **It lives in the factory only.** It is never made an issue, whether or not the repository's
  issues are taken, and the issue intake does not wait for one before it starts.
- **Exploring reads the project's code.** The session works in a copy of the idea's repository,
  started from that repository's own image where it has a setup script. Each round starts from the
  newest main branch, even when the owner's reply comes days later: the copy is put back at it,
  and what the agent tried in it before is thrown away (ignored files are kept). A turn that
  carries on the same round, after a usage limit or a restart, keeps what it had.
- **An exploring session cannot push at all,** with a project or without one. The push gate
  refuses every push it makes and says why. Before, only its instructions stopped it.
- **Its own instructions.** The first round covers how things work today (naming the files
  read), what limits the options, and where it could go. Exploring settles the broad approach,
  technical direction included when that is the real question; the detailed design is left to
  the plan. An idea with no project keeps the instructions it had.
- **Nothing settled is lost.** `factory ticket show` on an idea, of a project or not, prints the
  newest brief and every decision with the owner's answer, so that an agent taking over partway
  (another program, another session) has it.
- **Exploring sessions get no connected machine**, whether or not their idea has a project. They
  are refused in words of their own.
- **Ways to finish.** *Make a plan* (the button was called "Build it" on the idea's page) as
  before, opened with the idea's own project and repository chosen. *Make one ticket*, once the
  idea has a round: one draft ticket in the idea's repository, carrying the brief and the owner's
  decisions, linked to the idea, and started by nothing. *Close*, when the answer was all the owner
  wanted; the rounds and the brief stay readable. Shelve and Resume are as they were. Making a plan
  or a ticket ends the idea as done.
- **Plan now.** Beside Explore and Save for later, an idea of a project that has not been explored
  has Plan now: no round, and the planning agent starts from the owner's words, told that the
  idea was not explored, so it interviews the owner on whatever is open. One line under the
  buttons says when to use each: Explore when you are not sure what to do, Plan now when you know
  what you want.
- **Not in this:** reading more than one repository while exploring, issues for ideas of a
  project, planning from a spec already merged, approving a spec and starting its tickets in one
  step, and connected machines for exploring sessions.

### Previews

**Decided 2026-12-20.** As built:

- An agent publishes a prototype with `factory preview publish <folder>`: a folder of static
  files with an `index.html`. The agent holds no credential for this, as for everything else.
- The Engine unpacks and checks the folder, then saves it in a git repository of its own that
  holds only prototypes, on one branch called `prototypes`. Each prototype is a folder named
  after its ticket and revision, such as `T-12/r1`. A folder that exists is never written again;
  a new revision takes the next free name.
- Prototypes are served from that repository's files. A prototype's address holds a name that
  cannot be guessed, and the store keeps which name is which folder. The address is open to
  whoever holds it, so a prototype can be opened from any device.
- When there is an ideas repository, the branch is also pushed there by the Engine, with its own
  credential, as an outgoing write. Saving comes first: a prototype is served whether or not the
  push has worked, and the push is tried again. Before a push, whatever the ideas repository
  already has on that branch is fetched and built on. So an ideas repository chosen later
  receives every prototype saved before it, and one that already holds prototypes loses none.
- With no ideas repository, prototypes are kept and served on the server and nothing is pushed.
- Previews is served on the Console's own port and under its address. What keeps a prototype
  from acting as the Console is the sandbox every page is served in (section 11).
- **Decided 2026-12-20, by the owner: prototypes stay on the factory's own address.** They are
  reachable where the Console is, and not through the public address, which is for incoming
  notifications only. So a prototype opens on any device that can reach the Console.
- **A session's container changes nothing here. Checked 2026-12-20, by reading the code.** The
  `factory` command packs the folder where the session runs and sends it to the Engine in one
  request, with the session's key; it names no path. The Engine unpacks, checks, keeps and serves
  the files from its own data, which no session's container holds. The answer gives the
  prototype's path, not an address. The adjustments script is the Engine's own file, which the
  owner's browser loads from the address the prototype was opened at; nothing of it is in the
  session. Nothing assumed the session shared the Engine's container, and nothing was changed.

**A ticket that asks for a prototype first. Built 2026-12-20.** A ship ticket can be marked
"prototype first": when it is written, in its settings, or by a `prototype` label on its issue.
It is one flag on the ticket and a paragraph added to its session's first message: publish a
prototype, ask the owner with `factory ask`, and write none of the repository's code until they
answer. Nothing else
enforces it: it is the prompt's job, as asking a question is. A session that is already going was
told or not when it started.

**The owner's adjustments travel back with their reply. Built 2026-12-20.**

- A prototype may include one script, served at a fixed address beside the prototypes
  (`/previews/factory.js`) with the same sandbox headers. It gives the page `stage(name, value)`,
  which records a setting the owner changed, and `onApply(fn)`, which registers the page's own
  function for applying a value.
- The script passes what is staged to the page that frames it, with `postMessage`:
  `{source: "factory-prototype", type: "staged", adjustments: {…}, name, value}`, and
  `{source: "factory-prototype", type: "ready", adjustments: {}}` when it loads. The Console can
  send values back with `{source: "factory-console", type: "apply", adjustments: {…}}`. A prototype
  page has an origin of its own that nothing can name, so these messages are sent to any origin
  and carry nothing but the settings; the Console tells them by the frame they came from.
- The owner's reply (a comment on a ticket, an answer to a round, resuming a shelved idea) may
  carry `adjustments`: an object of plain names and values, 4 KB at most. They are kept with the
  comment, and also written out in words at its end, in the owner's voice ("Settings I changed
  while trying the prototype"). So they reach the agent, the ticket's thread and the ticket's
  source by the one path the owner's words already take, and there is no second channel to keep
  in step.
- The prompts that mention prototypes tell the agent about the script.

## 13. Behaviours to keep

The first factory's tests record these, each from a real failure. They are the acceptance spec
for the session lifecycle. The rewrite has no duty to match how the first factory was installed
and run, but it must pass these.

**Slots and time**

- A session whose turn ended while its checks run holds no slot. When the checks finish it is
  given the result and resumes ahead of new tickets.
- A session waiting on the owner holds no slot. Unanswered for a day, it is closed; the owner's
  later answer starts a fresh one that continues the work.
- A session queued for a connected machine's lock holds no slot, and the wait is not working
  time.
- Working time is capped per session. Time the factory was down is not counted.

**Limits and accounts**

- A usage limit is read only from the agent's structured event, never from words in its output.
- A limit already answered is never counted again, and one whose reset has passed starts no
  hold.
- If a session told to continue starts no turn, it is closed and a fresh one takes over.

**Ending**

- A session is done when its turn has ended and its change is open with checks reported, or
  merged since the session started.
- A session still marked busy, whose change merged and which has been silent for ten minutes,
  is done: a background program it left running is keeping it busy.
- A session that ends by itself without a change has its work committed and pushed, and is
  restarted once. A second time, the owner is asked.
- An agent that never started (never seen working, changed nothing, used no tool) pauses the
  queue, so tickets do not fail one after another.

**The owner's words**

- A comment from the owner is an answer; no label is needed. It goes to the open session, or
  starts a fresh one if none is open.
- Only an owner's comments and actions count. A label that queues work counts only when an
  owner put it on, or the factory itself did for an owner who queued the ticket in the Console.
  A label that would lift the owner's approval counts only when an owner took it off.
- What the owner set lives on the ticket's source and is read from there, whichever side it was
  set from. What the factory shows there of its own state is never read back as state.
- Each comment is delivered once, including across a restart.
- A reopened ticket whose change already merged is a follow-up: only the comments since the
  merge are the work, on a new branch.

**Conflicts**

- A change that conflicts with the main branch is sent back to an agent once per commit.
- A change still waiting for approval is not updated each time the main branch moves. It is
  updated when the owner approves or comments, or when queued work waits on it and a slot is
  free.

**Cleanup**

- A working copy is removed only when its ticket is closed and all its work is on the code
  host. Unpushed work is kept and reported.
- Programs and containers a session left running are stopped before its working copy goes.

**Routing**

- A ticket naming an agent or model that is unavailable waits and says why.
- A ticket's kind (ship, plan, explore) decides which instructions its session gets. An
  ambiguous ticket is refused; it never defaults to shipping.

**Evidence**

- Every change carries the agent's claim (done, partly, not done), what it saw, the commands it
  ran, and what it could not check. This holds even when the work failed.
- Existing behaviour is shown before and after. A change with no screen shows the same command
  or measurement before and after.
- The owner sees it where they look: on the ticket in the Console, and listed on the change, with
  the pictures themselves where the code host takes them (section 7). A picture is never stored
  in the repository.
- An agent can take a picture of what it is working on wherever that runs: web pages served in
  its session, a desktop program on a connected machine, a program on a phone in a simulator
  (section 5).

## 14. What a repository provides

*Until 2026-12-21 this section was "What an app provides".*

**Decided 2026-12-21. Built 2026-12-21.** A repository provides its own instructions for agents,
and nothing made for the factory. **The factory reads no file from a repository.**

- **How to set up a working copy, how to run the checks, how to run what the code builds and how
  to capture what that does** are the repository's to say, in the form repositories already
  have: its agents file first (`AGENTS.md` or `CLAUDE.md`), its README second. Every prompt
  tells the agent to read them and to follow them (section 9). The Engine names no command for
  any of it, tells a session none, and runs none.
- **The agents file is the place for what an agent must follow.** It is on the safety floor
  (section 11), so a change to it waits for the owner. A change to the README does not.
- **A repository needs its own checks on its code host.** It needs no factory-specific pipelines:
  the Engine holds the merge policy. What runs on its main branch after a merge is watched with
  nothing to set up (section 19).
- **Files a repository keeps for the factory** go under `.factory/`, which is on the safety
  floor. The factory reads none of them today.
- **A repository that still has a `factory.toml` is not at fault.** The file is ignored.

Adding a repository is: connect the code host, and pick it. Nothing has to be added to the
repository first.

Settings about the factory's side live in the Console. For the whole factory: limits, the default
pick, the ideas repository, and how long what runs after a merge is watched. For a project: its
name, its own safety-floor patterns, and which connected machines are open to it. For a
repository: whether its issues are taken as tickets. Whether a change needs the owner's approval
is set on the ticket, not on the project.

### Projects and their repositories

**Decided 2026-12-21. Built 2026-12-21.** A project is what the factory works on: one or more
repositories. It replaces the app.

| Belongs to | What |
|---|---|
| A project | Its name; its own safety-floor patterns, which hold for every repository of it; which connected machines are open to it; its part of the record and of the usage |
| A repository | Where it is on the code host, and its main branch; whether its issues are a ticket source, and how far they were read; its changes; what ran on its main branch after each merge |

- **No project is made by hand.** The owner adds repositories of one connection, as many as
  fifty at once, and a project is made for each. All of them are added, or none. A repository
  that is already in a project, or is the ideas repository, is refused by name.
- **A project is named after its repository:** the repository's own name. When a project has
  that name already, the name with its owner (`owner/name`); when that is taken too, `name 2`,
  `name 3` and so on.
- **A project can be renamed.** A name is one line of 1 to 60 characters, and no two projects
  have the same name, whatever the capitals. Nothing on the code host changes, and no ticket's
  key changes.
- **A project gets a second repository by a move.** The owner moves a repository into another
  project, and these rules hold:
  - Its tickets go with it, with their sessions, their changes and what ran after their merges.
    Their keys do not change.
  - The project it joins decides from then on. That project's own safety-floor patterns apply.
  - The patterns of the project it leaves are added to those of the project it joins, under a
    comment line that names where they came from, so nothing becomes less guarded. They then
    hold for every repository of that project. A move that would make the list longer than
    5000 characters is refused, and says to shorten one of the two.
  - Only the machines open to the project it joins are open to its tickets. A move opens no
    machine, and its answer names the machines those tickets can no longer use.
  - Whether its issues are taken stays as it was: that is the repository's own setting.
  - A project left with no repository is removed.
  - It is refused while a session is working on one of that repository's tickets, and names the
    tickets. A session that waits on the owner or on its checks does not count.
- **A ticket belongs to a project and names the one repository it works in.** Its session's
  working copy, the push gate it pushes to and its change are of that repository. A ticket read
  from an issue works in that issue's repository. One written in the Console says which, and may
  leave it out only where the project has one repository: with several and none named it is
  refused, in words that list them.
- **The ideas repository is not a project** (section 12), and neither is the small repository
  run reviews work in (section 19).
- **An idea of a project is not one of its tickets** (section 12, decision 94). It names the
  project and one of its repositories, and is shown apart from the project's tickets: it is in
  none of their lists or counts, nor in the record's figures for the project.
- **Development mode** adds repositories of its stand-in code host the same way, with no
  connection named. A name the stand-in does not have yet is made there, so a repository can
  exist with no account anywhere.

**The names that changed with it.** In the store, the table `apps` is `projects`,
`machine_apps` is `machine_projects`, and every `app_id` is `project_id`; `tickets.repo_id` is
new; `repos.issues` and `repos.issues_cursor` moved there from the project. A job's
`FACTORY_APP` is `FACTORY_PROJECT` (section 10). In what the Console reads, `app`, `app_id` and
`apps` are `project`, `project_id` and `projects`; what belongs to GitHub's own App keeps its
name. `factory ticket draft --app` is `--project`, with a new `--repo` (section 9). One migration
(`014_projects.sql`) renames in place, so every row keeps its id.

**Not built:**

- *A ticket that spans repositories.* One ticket, one repository. A plan files work that needs
  two as two drafts, the second depending on the first.
- *A default pick for each project.* The default pick is one setting for the whole factory
  (section 8).

### A setup script for each repository, and its image: as built 2026-12-21

**Decided 2026-12-21, by the owner:** a repository that needs tools the workbench does not hold
says so with a setup script, which the owner picks. Adding project tools to the workbench, and
using a repository's own Dockerfiles, were both decided against: such files say how to run the
product, not how to develop it.

**The script.**

- One path in the repository, kept with the repository in the store. The owner chooses it from
  what a look at the main branch offers, or types it. The look reads the Engine's own copy of
  the repository, after fetching its main branch, and offers: `.factory/setup.sh` first, any
  other shell script under `.factory/`, and a file called `setup`, `bootstrap`, `provision`,
  `install-tools` or `setup-tools`, with `.sh` or with no ending, at the top or in `script`,
  `scripts`, `bin`, `tools`, `dev`, `ci` or `.devcontainer`. A file with no ending is offered
  only when its first line says it is a shell script. A typed path must be a file on the main
  branch, at most 256 KB.
- It installs tools only, and runs once, as root, while an image is built. Sessions never run as
  root. A repository's own packages stay with the agent, in each session.
- It stands alone: the build is given the script and nothing else of the repository.
- It is read from the main branch only, never from a ticket's branch. The trial build is the one
  exception, and no session runs from its image.
- The chosen path is on that repository's safety floor, as a rule of its own ("This
  repository's setup script"), taken as a path and never as a pattern. `.factory/**` was on the
  built-in floor already.
- The build is given no secret, and may reach the network.
- A repository with no script works as before, from the workbench.

**The image.**

- It is built from a folder that holds two files, the script and a recipe: the workbench, the
  user set to root, the script copied into a folder of its own and run there, that folder
  removed, then the workbench's own folder and user again, read from the workbench image. So a
  session's container starts from it exactly as from the workbench.
- **The fingerprint** is the first sixteen characters of a hash of four things: a number for the
  recipe, the hash of the script's content, the id of the workbench image, and the repository's
  rebuild count. The image is named `<factory>-repository-<repository's number>`, tagged with
  its fingerprint, and labelled as the factory's containers are, with the kind `repository`, its
  fingerprint, and the workbench image it was built on.
- **When a session's turn starts,** the Engine works out the fingerprint and uses the image with
  that tag when it is there and carries the factory's labels. Otherwise it builds it, and the
  session waits, holding no slot, with the wait kept on the session for the ticket to show. A
  first turn fetches the main branch before this; a later turn reads the copy as it is.
- **A build may take 20 minutes** (the setting `image_build_minutes`, from 1 to 240), and is
  stopped then. One build runs at a time. Two that ask for the same image wait for one build.
- **Beside the loop,** so that the next session rarely waits: after the owner chooses a script;
  after every merge the factory makes in a repository that has one, once its main branch is
  fetched; and once when the Engine starts and can use Docker, for every repository that has a
  script. The last is what follows an update of the factory.
- **A build that fails** is kept with the last lines of its output, and is not tried again by
  itself for the same fingerprint. Sessions run on the last image of the repository that built
  when it is still there, and on the workbench when there is none; the session keeps which, and
  the ticket gets one comment that says so. The owner is told once for each fingerprint, by a
  notification of the kind `image`, and the repository's line in the Console shows the reason.
- **Rebuild** raises the repository's rebuild count and builds without Docker's cache.
- **A trial build** is made for a change that touches the repository's script, or
  `.factory/setup.sh` where it has none: the script as the change's commit has it, once for each
  commit, begun while the change's checks are watched. The change goes on to approval only when
  the trial is over, and the words the owner gets say how it went. The image is removed when
  the build ends. A failed trial does not stop an approval.
- **Without Docker,** where sessions are processes or the Engine cannot use the socket, nothing
  is built. The choice is saved, the repository's line says why, and a trial is recorded as not
  tried.

**"Prepare this repository".** An owner's action on a repository with no script and no such
ticket open. It makes an ordinary ticket in that repository, queued unless the owner says
otherwise, with fixed words kept with the prompts: read the repository, work out which tools
its setup, tests and checks need beyond what a session has, write `.factory/setup.sh` that
stands alone and installs only those tools as root, and say in the agents file how to set the
repository up and how to check it. The change touches the floor, so it waits for the owner, with
its trial build on the ticket. When the owner approves it and it merges, and the repository has
no script chosen, `.factory/setup.sh` becomes its script. A merge the factory made by itself
never does that.

**What agents are told.** The guide says that a session has git, Node and Python and what the
repository's setup script installed, that an agent never runs the script and never tries to
become root, and that a missing tool is reported on the ticket with the command that could not
run. The facts of a session say which image it runs on. Where a repository has a script, the
right fix for a missing tool is a change to it, which waits for the owner.

**A known cost.** A repository's image is built on the workbench image, so an update of the
factory that brings a new workbench image builds every repository's image again, once, beside
the loop. Keeping a repository's part across updates would need the workbench split into a base
that rarely changes and a top that the factory's own tools are in. *Not built.*

**Not built:** services beside a session, such as a database; a script for the ideas
repository; building for more than one kind of processor.

### The cleanup: as built 2026-12-21

Until 2026-12-21 a working copy was never removed, and the images of each earlier version
stayed on the server. One sweep now runs once a day, at an hour the owner sets, and when the
owner asks.

- **Working copies.** A session's working copy goes when the session ended more than
  `cleanup_days` days ago (seven unless changed), its ticket is done or closed with no session
  of it alive, and every commit in the working copy is on the code host: each of its branches
  is held by the main branch as the Engine last fetched it, or by a branch at the push gate
  whose newest push was sent on. Files that were never committed go with it. The Engine reads
  only the refs of a working copy and never asks git about its files, which could run programs
  the repository names.
- **Images.** Only images the factory can prove are its own: one it built for a repository,
  known by its labels together with the exact name the factory gives it, when it is neither the
  repository's current image nor the last that built; every trial image; and the Engine,
  workbench and browser images of earlier versions, known because the Engine writes down the
  exact images it runs with each time it starts. An image a container uses is kept, as is one
  being built, and one that has another name. While an update is running or left a container
  behind, no image of an earlier version is removed. Each image is removed by its own name, or
  by its id when it has none, and never with force. No command that prunes is ever run.
- **Docker's build cache** is shared with everything else on the server: its size is reported,
  and it is never cleared.
- **The report** says what was removed, what was kept and why, and how much room the working
  copies, the factory's images, the store's copies and the build cache take.

### What was decided before, and is superseded

**The app config file. Decided 2026-12-20; built 2026-12-20 as `factory.toml`, at the top of the
repository; superseded 2026-12-21 by the repository's own instructions for agents.** An app's
repository carried one config file, itself on the safety floor, in which every setting could be
left out:

| Setting | What it was | Superseded by |
|---|---|---|
| `setup` | The command that prepares a working copy. The Engine never ran it: a session's first message told the agent | The repository's instructions for agents |
| `checks` | The command that runs the checks locally, told to the agent the same way | The repository's instructions for agents |
| `floor` | More safety-floor patterns, joined with those set in the Console | The project's own patterns, set in the Console, which remain |
| `needs` | The machines the app needed, by what they offer and never by name. It gave no access. The app's page warned of a need that no machine open to it offered | Nothing. A job says where it runs, with `--on` or `--needs` (section 10) |
| `deploy` | The name of the one pipeline the factory watched as the app's deploy | After the merge, which watches every run with nothing to set up (section 19) |

It was read from the push gate's own copy of the main branch, never from a working copy: when a
session started, when the safety floor was worked out, after a merge, when the owner asked, and
on a regular look every five minutes. A file that did not parse was reported with every fault
named and treated as absent, and *while it was broken every change of that app waited for
approval.* That rule is gone with the file: nothing is read, so nothing can be faulty.

### A repository's own image: step 2, superseded

*Until 2026-12-21 this part was "The app's own image: step 2, not built".*

**Decided 2026-12-20, by the owner; never built.** `factory.toml` was to name a Dockerfile in the
repository, and the Engine was to build it and run that repository's sessions from it, in place
of the default workbench.

**Superseded 2026-12-21: a setup script for each repository replaces it, built 2026-12-21
(above).** The script may be kept anywhere in the repository; `.factory/setup.sh` is where an
agent writes one. A repository with no script still starts every session from the workbench
image, and an agent prepares its working copy as the repository's instructions say.

What was worked out for the image, kept as it stood:

- **How the factory's own tools reach an image that knows nothing about the factory.** *Proposed
  then.* As a layer the Engine adds on top of that image: it copies the one folder,
  `/opt/factory`, from the workbench image, and adds the user and its home folder. That folder
  holds the agent programs, the Node and the Python they and the `factory` command run on, and
  the command, and needs nothing else of the workbench but git and the C library. A volume of
  tools mounted into the image was the other way, and was not favoured: a session also needs a
  user that is not root with a home it can write to, which a layer can add and a volume cannot.
- **The first session waits for its image to be built.** The owner accepted this.
- Services started beside a session, such as a database, were considered and dropped from the
  plan. Nothing is built for them.

## 15. Status of the proposals

| # | Proposal | Section | Status |
|---|---|---|---|
| 1 | One Engine program with one SQLite file, replacing a separate scheduler and web UI | 5 | Decided 2026-12-20 |
| 2 | Merge policy and merge credentials held by the Engine, not by pipelines in each repository | 11 | Decided 2026-12-20 |
| 3 | Agents talk to the Engine through a `factory` command and hold no code-host credential | 9, 11 | Decided 2026-12-20 |
| 4 | One folder per subscription account, with API keys as the simplest path | 8 | Decided 2026-12-20 |
| 5 | Changes from outside arrive by notification where the server is reachable, and by timed asking where it is not | 12 | Decided 2026-12-20 |
| 6 | Readiness worked out from facts; only an owner, one agent account and one added repository block the first ticket | 12 | Decided 2026-12-20 |
| 7 | A config file in each repository, saying what it provides | 14 | Decided 2026-12-20. Superseded 2026-12-21 by 74 |
| 8 | Python and React, so proven parts of the first factory can be ported with their tests | 17 | Decided 2026-12-20 |

| 9 | An answer given in the Console is posted to the ticket by the factory, marked as the owner's | 7 | Decided 2026-12-20 |
| 10 | Safe updates: stop running turns safely, update, resume, roll back on a failed start | 12 | Decided 2026-12-20 |
| 11 | Console sign-in: the setup code, then a local owner account with a password | 11 | Decided 2026-12-20 |
| 12 | One container image holding the Engine and agent sessions; sessions run as an unprivileged user inside it | 12 | Replaced 2026-12-20 by 62 |
| 13 | Whether a change merges by itself is decided per ticket, never per project | 11 | Decided 2026-12-20 |
| 14 | Previews served under the Console's own address, each page in a sandbox, not on a separate origin | 11, 12 | Decided 2026-12-20 |
| 15 | An agent, a model and a reasoning level chosen together as a pick, with one default pick for now | 8 | Decided 2026-12-20 |
| 16 | An idea belongs to an ideas repository, not to a project | 12 | Decided 2026-12-20. Partly replaced 2026-12-26 by 94: an idea may belong to a project |
| 17 | A newly added repository's issues are taken as tickets unless the owner says no | 7 | Decided 2026-12-20 |
| 18 | Ideas also come from the ideas repository's issues | 12 | Decided 2026-12-20 by reading the owner's answer; one switch turns it off |
| 19 | Prototypes saved in a repository of their own and pushed to the ideas repository | 12 | Decided 2026-12-20 |
| 20 | The Console's design system is shadcn/ui | 17 | Decided 2026-12-20 |
| 21 | "Build it" offers every repository of every project and every reachable repository that is in no project yet, and adds the chosen one as a project named after it | 12 | Proposed; built this way, not confirmed |
| 22 | The config file is `factory.toml` at the top of the repository, in TOML | 14 | Built this way 2026-12-20; the design gave no name. Superseded 2026-12-21 by 74 |
| 23 | While the config file on the main branch is broken, every change to that repository waits for approval | 14 | Proposed; built that way. Superseded 2026-12-21 by 74: no file is read |
| 24 | A job's working copy is put on the machine under the machine's lock, not before the wait | 10 | Proposed; built this way, not confirmed |
| 25 | A session whose wait for a machine ends is working again at once, so more sessions than slots may work for a while | 10 | Proposed; built this way, not confirmed |
| 26 | Jobs on a Windows machine run as PowerShell scripts over its OpenSSH server, with files moved over SFTP | 10 | Built this way 2026-12-21; never run against a real machine. It replaced "registered and checked, and jobs refused" |
| 27 | A connected machine never blocks readiness | 12 | Built this way 2026-12-20. Its second half, a warning of the needs no machine open to it offers, is superseded 2026-12-21 by 74 |
| 28 | Only an owner's `ready` label queues work; otherwise the ticket is a draft that says why | 7 | Built 2026-12-20, as the owner asked |
| 29 | Owners on a ticket source are a list of user names per connection; with none listed, the account the App is installed on, unless that is an organisation | 7 | Built 2026-12-20, as the owner asked |
| 30 | What a turn used is what its agent program reported. Money is shown only where a program reported it; the Engine multiplies no tokens by a price | 19 | Built this way 2026-12-20 |
| 31 | A day, for cost and activity, is a calendar day in the time zone the Engine's process runs in | 19 | Proposed; built this way, not confirmed |
| 32 | Which tickets went out with a deployment is asked of git: the run's commit must hold the commit the main branch stood at just after the change merged | 19 | Proposed; built that way. Superseded 2026-12-21 by 75: a record is of one merged change |
| 33 | A deployment that failed or is stuck needs the owner, and tells them, only while it is the newest | 19 | Proposed; built that way. Superseded 2026-12-21 by 75, which keeps the rule for what ran after a merge |
| 34 | A cancelled run counts as failed; a skipped one is not a deployment | 19 | Proposed; built that way. Superseded 2026-12-21 by 75: a cancelled run still counts as failed, and a skipped one as not failed |
| 35 | A run review is a ticket of a kind of its own that belongs to no project, and its session works in a small repository the factory keeps on the server | 19 | Proposed; built this way, not confirmed |
| 36 | A run review looks back three days, files ten drafts at most, and is passed over on a day with no work or with a review still going | 19 | Proposed; built this way, not confirmed |
| 37 | The owner's adjustments to a prototype are kept with their comment and also written into it in words | 12 | Proposed; built this way, not confirmed |
| 38 | A `prototype` label on an issue marks its ticket as asking for a prototype first | 7, 12 | Proposed; built this way, not asked for |
| 39 | The config file is also read on the regular look at deployments, so a newly added file is read within minutes | 14 | Proposed; built that way. Superseded 2026-12-21 by 74 and 75: neither the file nor that look remains |

| 40 | A page of the Console learns of changes by server-sent events: hints that name what changed, never the data | 5 | Decided 2026-12-20, by the owner |
| 41 | A public address the owner brings, for incoming notifications only. The Console stays private, and the factory makes no tunnel | 7, 11, 12 | Decided 2026-12-20, by the owner |
| 42 | A notification says only where to look: it makes one of the timers' looks due, and the timers stay on at a slower pace | 7 | Built 2026-12-20, as the owner asked |
| 43 | Hints come from the store's write path, by table. Only `ticket` and `session` may say an id, and a transaction that names some is trusted to name all it touches | 5 | Proposed; built this way, not confirmed |
| 44 | The slower paces (issues every ten minutes, checks every two, what ran after a merge every five), taken up only once a notification has arrived since the address was set; the first two checks run again every ten minutes | 7, 12 | Proposed; built this way, not confirmed. Until 2026-12-21 the third pace was deployments, every thirty |
| 45 | A new GitHub App is described subscribed to the factory's events, with notifications on, only when a public address is already set; with none it is described as before, with no events | 12 | Proposed; built this way, the description with events never run against GitHub |
| 46 | A delivery larger than 5 MB is refused, though GitHub sends up to 25 MB | 11 | Proposed; built this way, not confirmed |
| 47 | One owner may have sixteen streams of hints open; one more closes the oldest | 5 | Proposed; built this way, not confirmed |

| 48 | The factory's state is shown on a ticket's issue as one label, written through the outbox and never read back as state | 6 | Decided 2026-12-20; built 2026-12-20 |
| 49 | The state labels are `state:up-next`, `state:working`, `state:needs-owner`, `state:checks`, `state:approval`, `state:done` and `state:shelved`. A draft and a closed ticket show none | 6 | Built 2026-12-20, with the names and the exceptions the owner suggested |
| 50 | A ticket's pick is read from its issue's labels `agent:<name>`, `model:<id>`, `level:<level>`, and a pick set in the Console is written there | 6, 8 | Built 2026-12-20, as the owner asked |
| 51 | For a ticket with an issue, the issue's labels are the owner's settings, whichever side they were set from: `approval`, `priority` and `prototype` set in the Console are written to the issue too | 6 | Built 2026-12-20, as the owner asked |
| 52 | Which side wins: a setting, or the text, is taken from the issue only when it differs from what the factory last saw or wrote there | 6 | Proposed; built this way, not confirmed |
| 53 | A ticket written in the Console is made an issue where its repository's issues are taken, and so are an idea, a plan's draft tickets and a run review's suggested tickets | 6 | Built 2026-12-20, as the owner asked |
| 54 | Such a ticket keeps its key, and the Console shows the issue's number beside it as a link. A store that was lost knows it by the issue's number | 6 | Proposed; built this way, not confirmed |
| 55 | A `ready` label put on by the factory's own App counts as an owner's, since the factory puts it on only for an owner who queued the ticket in the Console | 6, 7 | Proposed; built this way, not confirmed |
| 56 | An open issue the factory itself wrote is a ticket for a store that has not seen it, labelled `ready` or not, so a draft written in the Console is found again | 6 | Proposed; built this way, not confirmed |
| 57 | Tickets written in the Console before this, and those of a repository whose issues are turned on later, get an issue at the next look if they are still open. Turning issues off stops every read and write, comments included | 6 | Built 2026-12-20, as the owner suggested |
| 58 | A plan and a run review are not made issues: they live in the store | 6 | Proposed; built this way, not confirmed |
| 59 | Closing a ticket in the Console closes its issue as not planned; taking a finished one up again there opens it again; shelving an idea there takes `ready` off and resuming puts it back | 6 | Proposed; built this way, not asked for |
| 60 | `approval` taken off an issue by someone who is not an owner still holds, and the label is put back | 6, 7 | Proposed; built this way, not asked for |
| 61 | The labels the factory reads and writes are made on a repository whose issues it takes, with one for every agent, model and level the agent programs offer | 6 | Proposed; built this way, not asked for |

| 62 | Each session runs in a container of its own, started by the Engine from a workbench image. Three steps: session containers, a repository's own image, live copies | 3, 5, 17 | Decided 2026-12-20, by the owner. Step 1 built 2026-12-20. Step 2 superseded 2026-12-21 by 76 |
| 63 | The Engine holds the server's Docker socket, and so is as trusted as root on the server. An agent never gets the socket and cannot run Docker commands | 11 | Decided 2026-12-20, by the owner, as costs accepted |
| 64 | A session's folders are sub-folders of the one data volume (`volume-subpath`, Docker Engine 26.0 or newer), or of a folder of the server | 5 | Proposed; built this way. The volume form was never run |
| 65 | A session's container runs as the Engine's own user id, never root; an existing install's working copies and account folders are handed to that user once | 5 | Proposed; built this way, not confirmed |
| 66 | A network for each session, which the Engine joins as `factory-engine` | 5, 11 | Proposed; built this way, not confirmed |
| 67 | Without Docker, no real agent's session runs and nothing falls back to the shared way: readiness says why, tickets wait and say why. Development mode's fake agent runs in the Engine's container | 5, 12 | Built 2026-12-20, as the owner asked |
| 68 | Memory and processor limits for a session are settings, off unless set; a limit of 4096 processes is always on | 5 | Built 2026-12-20, as the owner asked; the defaults are proposed |
| 69 | A waiting session's container keeps running. It is made afresh at the next turn when the workbench image or the limits changed, and removed when the Engine starts if its turn was cut off | 5 | Proposed; built this way, not confirmed |
| 70 | A running turn carries on through an update of the Engine | 12 | The owner's goal; not built. What it needs is in section 12 |
| 71 | Step 2: `factory.toml` names a Dockerfile in the repository, and the factory's tools reach that image as a layer the Engine adds on top | 14 | Decided by the owner 2026-12-20; the layer was proposed. Never built. Superseded 2026-12-21 by 76 |
| 72 | Step 3: a session exposes a port, and the Engine serves it at an address that cannot be guessed | 17 | Decided by the owner. Not built |
| 73 | Secrets a project needs while it is worked on: set per project in the Console, passed into that project's sessions, development keys only | 16 | Proposed. Not built |

| 74 | A repository provides its own instructions for agents, and the factory reads no file from it. An agent finds how to set up and check a repository in its agents file first (`AGENTS.md` or `CLAUDE.md`), its README second. A `factory.toml` that is still there is ignored | 9, 14 | Decided 2026-12-21; built 2026-12-21. Supersedes 7, 22, 23 and 39 |
| 75 | After the merge: the factory watches everything the code host reports as run for the commit a merge made on the main branch, with nothing to set up, and keeps one record per merged change: `watching`, then `passed`, `failed`, `nothing` or `gave_up`. It does not know which run is a deploy. The `deployed` phase is gone | 19 | Decided 2026-12-21; built 2026-12-21. Supersedes deployments, and with them 32, 33 and 34 |
| 76 | A setup script for each repository, in place of a repository's own image. The owner picks it; the factory runs it once, as root, in a build that sees nothing else of the repository | 14 | Decided 2026-12-21; built 2026-12-21. Supersedes step 2 of 62, and 71 |
| 77 | What the factory works on is a project: one or more repositories. It replaces the app. A project has its name, its own safety-floor patterns, the machines open to it, its record and its usage; a repository has its place on the code host, whether its issues are taken, its changes, and what ran after its merges | 14 | Decided 2026-12-21; built 2026-12-21 |
| 78 | No project is made by hand. Adding repositories of a connection makes one project for each, named after the repository | 7, 14 | Decided 2026-12-21; built 2026-12-21 |
| 79 | A project can be renamed, and a repository can be moved into another project, which is how a project comes to have several | 14 | Decided 2026-12-21; built 2026-12-21 |
| 80 | The rules of a move: the repository's tickets, changes and after-merge records go with it; the settings of the project it joins apply; the safety-floor patterns of the project it leaves are added to those of the project it joins, so nothing becomes less guarded; only the machines open to the project it joins are open to it, never more; a project left with no repository is removed; and it is refused while a session is working on one of that repository's tickets | 14 | Decided 2026-12-21; built 2026-12-21 |
| 81 | A ticket belongs to a project and names the one repository it works in; its session's working copy, push gate and change are of that repository. Whether issues are taken is each repository's own setting | 6, 14 | Decided 2026-12-21; built 2026-12-21. Supersedes one repository read per app |
| 82 | A ticket that spans repositories | 14, 16 | Not built, 2026-12-21. One ticket, one repository |
| 83 | A default pick for each project | 8, 16 | Not built, 2026-12-21. The default pick is one setting for the whole factory |
| 84 | After the merge, the timing: five minutes' grace before saying that nothing ran; three quiet minutes after everything seen is over before the outcome is taken; the watch stops `after_merge_minutes` after the merge (a setting, 60 unless changed, in place of `deploy_minutes`); a record that is watched is read every thirty seconds, or every five minutes while notifications arrive, each of which makes the read due at once; a record that ended without passing is read once more on a notification for a day, and when the owner asks | 19 | Built this way 2026-12-21 |
| 85 | The owner is told once of what failed after a merge, when a failed run is first seen. The record waits in "needs you" while it failed or was given up on and is its repository's newest | 19 | Built this way 2026-12-21 |
| 86 | The script is any path the owner chooses, from what a look at the main branch offers or typed; `.factory/setup.sh` is offered first and is where an agent writes one. The chosen path is on that repository's safety floor | 14 | The path was the owner's decision; what the look offers was proposed, and built this way 2026-12-21 |
| 87 | A repository image is named by a fingerprint of its script, the workbench image and a rebuild count. It is used when it is there, built first when it is not while the session waits and holds no slot, and built beside the loop after a merge and when the Engine starts | 14 | Decided by the owner 2026-12-21 in outline; built 2026-12-21 |
| 88 | A build may take 20 minutes, which is a setting. One build runs at a time | 14 | Proposed; built this way 2026-12-21 |
| 89 | A build that failed is not tried again by itself for the same fingerprint. Sessions run on the last image that built, or on the workbench, and the ticket says which. The owner is told once | 14 | The fallback was decided by the owner; not trying again was proposed. Built 2026-12-21 |
| 90 | A trial build for a change that touches the script, made while its checks are watched, shown before the owner approves, and its image removed at once. A failed trial does not stop an approval | 14 | Decided by the owner 2026-12-21; that it does not stop an approval was proposed. Built 2026-12-21 |
| 91 | "Prepare this repository": a ticket with fixed words, made only when the owner asks. Its script becomes the repository's when the owner approves the change and it merges | 14 | Decided by the owner 2026-12-21; built 2026-12-21 |
| 92 | The cleanup: once a day and when the owner asks. Working copies of sessions over for seven days, whose ticket is finished and whose every commit is on the code host; the factory's own images that nothing needs; the build cache only reported | 14 | Decided by the owner 2026-12-21; the seven days, the hour and "every commit, not every file" were proposed. Built 2026-12-21 |
| 93 | An image is the factory's own only when it carries the factory's labels and the exact name the factory gives it, or is one the Engine wrote down as started with. Nothing is removed with force, and nothing is pruned | 14 | Proposed; built this way 2026-12-21 |
| 94 | An idea may belong to a project, and is then explored in a copy of one of its repositories, from the newest main branch at every round. It is never one of the project's tickets nor an issue. Exploring sessions push nothing, enforced at the push gate. Such an idea is finished by Make a plan, Make one ticket, Close, or Plan now before any round | 6, 12 | Decided 2026-12-26, by the owner; built 2026-12-26 |

Thirty-two proposals are open, in whole or in part: numbers 21, 24, 25, 31, 35 to 38, 43 to 47, 52, 54 to 56, 58 to
61, 64 to 66, 69, 73, 86, 88 to 90, 92 and 93. What is still undecided is in section 16.

## 16. Not decided

- **Single sign-on for the Console.** The first version has local accounts only. A company
  install will want its own single sign-on.
- **More than one owner.** The model allows a list of owners per project. What several people
  answering the same question means is not designed.
- **The table from complexity of work to a pick** that is to replace the one default pick
  (section 8): what the complexities are, and who or what says which one a ticket is.
- **What "build it" may target** (section 12): built on an assumption the owner has not
  confirmed.
- **Secrets a project needs while it is being worked on.** *Proposed, not built:* set per project
  in the Console, kept with the factory's other secrets, and passed into that project's sessions
  in their environment. Development keys only, never the keys of anything live: an agent can
  read whatever its session is given.
- **How a repository's checks get Docker.** A session's container holds no Docker socket and no
  client (section 11), so an agent cannot run Docker commands. What, if anything, a repository
  that needs them is given instead is not decided.
- **A ticket that spans repositories** (section 14). *Not built, 2026-12-21:* one ticket, one
  repository. A plan files work that needs two as two drafts, the second depending on the
  first. Whether one piece of work may ever change two repositories together, and what its
  checks, its approval and its merge would then mean, is not designed.
- **Keeping a repository's image across an update of the factory** (section 14). *Not built.*
  An update that brings a new workbench image builds every repository's image again. Splitting
  the workbench into a base and a top would avoid it.
- **Two factories on one server.** They share images, and the cleanup of one can remove an
  image the other still needs (section 14). What, if anything, should guard against that is
  not decided.
- **A default pick for each project** (section 8). *Not built, 2026-12-21:* the default pick is
  one setting for the whole factory.
- **More sessions alive at once than Docker has networks for** (section 5): whether the factory
  should give each network a small range of its own, or let go of a waiting session's network.
- **How the owner watches or takes over a live session.**
- **Secrets at rest**, and backup of the store.
- **Notifications** beyond the Console's own push.
- **Push to a phone** still needs the Console on https. A public address does not give that: it
  is for one path, and the Console stays private.
- **Whether GitHub takes an App described with events while its notifications are off**, and with
  an address that never resolves (section 12). Not documented; it needs one live test.
- **A limit on how often the public path may be called** (section 11).
- **Notifications from Jira and Bitbucket.** The path and the two things a connector says are
  built; how each system signs, and what it can be asked to send, is read when they are built.
- **Prices.** Cost is reported as tokens and time, with money only where an agent program gives
  it (section 19). Whether the factory should ever hold prices of its own is not decided.
- **Putting a "needs you" item off until later** (section 19): not designed.
- **A ticket that ends with no change to the code** (section 10). Today its session cannot
  report it done, so it ends by asking the owner, who closes the ticket. Whether a ship ticket
  may end as done with no change, and what then stands in for the checks and the merge that
  "done" means everywhere else, is not decided.

## 17. How it gets built

**Decided.** A new repository with a clean history, private until it is ready. A secret
scanner runs on every change. Nothing about any one install is ever committed.

Python and React were chosen because the first factory's best parts are written in them and
come with tests: the outgoing-write queue, the decision-card rules, the GitHub client that
sends a request only when something changed, and a stand-in GitHub for tests. They are ported
deliberately, one at a time, into the new shape. The first factory keeps running untouched
until this one can take over its apps.

**Decided 2026-12-20, by the owner:** the Console's design system is shadcn/ui. That means Radix
primitives for behaviour, class-variance-authority, clsx and tailwind-merge for styling, lucide-react
for icons and vaul for drawers, with the components kept in the Console's own code.

**Decided 2026-12-20, by the owner:** the Console is styled as a dense tool for scanning state, not
as a typical website. Navigation is a sidebar (a bar of tabs at the bottom of a phone), which
replaces the earlier header with its row of pages. Lists use the screen's width as one-line rows
with aligned columns. The greys are neutral and colour is kept for state: amber waits on the
owner, red failed, green is done, blue is working. Controls and text are smaller on a wide screen
and stay phone-sized on a phone.

**Decided 2026-12-21, by the owner:** Setup has a menu of its own in place of a row of tabs, in a
column beside the page from the width where the sidebar shows, and as a screen of its own on a
phone. Its pages are under three headings: Works on (Projects, Ideas), Works with (Accounts,
Connections, Machines) and Factory (General, Limits, Notifications, Public address, History). A
setting is one row, its name and one line about it at the left and its control at the right, and
it saves when it is changed: there is no Save button. A form that adds or changes a whole thing
opens over the page, in a dialog, and keeps a button of its own.

**Decided 2026-12-20, by the owner: a container per session, in three steps.** All three come
before anything is moved over from the first factory (milestone 11).

1. **Session containers**, from a default workbench image. Built 2026-12-20 (section 5).
2. **A repository's own image**: `factory.toml` was to name a Dockerfile in the repository, and
   the Engine was to build it and run that repository's sessions from it. Never built.
   *Superseded 2026-12-21: a setup script for each repository replaces it, built 2026-12-21
   (section 14).*
3. **Live copies**: a session exposes a port, and the Engine serves it at an address that cannot
   be guessed. Not built.

Services started beside a session, such as a database, were dropped from the plan.

### Milestones

Each is checked on a fresh server with a throwaway repository.

| # | Milestone | Done when |
|---|---|---|
| 1 | Skeleton | One command installs it; the setup code claims it; the Console shows what is missing |
| 2 | First ticket | One agent account and one GitHub repository added from the Console; a ticket written in the Console becomes a change |
| 3 | Lifecycle | The behaviours in section 13 pass against stand-in ticket sources and code hosts |
| 4 | Gates | A session has no code-host credential; the Engine merges on green and holds safety-floor changes for approval |
| 5 | GitHub Issues | Tickets arrive from GitHub Issues, with and without an outside address |
| 6 | Accounts | Two accounts of one provider and one of another; a limit on one holds only that one |
| 7 | Connected machine | A step runs on a Mac through `factory run`, with a lock and returned files |
| 8 | Discovery | An idea goes through rounds to a spec and draft tickets |
| 9 | Updates | An update during a running turn stops it safely, resumes it, and rolls back on a failed start |
| 10 | Second systems | Jira as a ticket source and Bitbucket as a code host |
| 11 | Move over | The first factory's apps run on this one |

**Order changed, 2026-12-20.** Milestones 1 and 2 are built, with parts of 3 and 4. The owner set
the order for the rest, by what each gives them: what makes the factory safe to leave alone (the
rest of 3 and 4); the phone workflow (5, with notifications and evidence); more agents (6);
discovery (8); connected machines (7); then the record. Discovery now comes before connected
machines. The numbers in the table are kept, so that references to them elsewhere stay valid.

Section 19 adds four pieces of work this table does not have yet: the owner's view, Previews,
the record, and the run review. Each needs a milestone, and all four come before "Move over".
Their numbers and order are set when the milestones after 2 are planned. The Engine's side of all
four is built as of 2026-12-20; section 19 says how, and the plan's progress section says what
was and was not run.

### Checks before committing to the design

- ~~Does each agent program give a turn that can be resumed, reports typed events, and reports
  a usage limit with its reset time?~~ Checked 2026-12-20: yes, with two gaps (section 18).
- ~~Does each agent program accept a credential folder per account? Can a session that hit a
  limit continue on another account?~~ Checked 2026-12-20: every program accepts a folder; no
  session can change account (section 18).
- Can a GitHub App be created during setup on a server with no outside address, with its
  notifications turned on later? Read 2026-12-20: working without notifications is fully
  supported; creating the App from a private address is not documented either way and needs
  one live test (section 18). Read again 2026-12-20 for turning notifications on later: the
  address and the secret can be set through GitHub's API; switching them on, and choosing the
  events, cannot (section 18, check 6).
- ~~Can the Engine's push address restrict a session to its own branch without slowing
  pushes?~~ Tested 2026-12-20: yes (section 18).
- ~~What do Jira and Bitbucket offer for a factory identity, and for notifying of changes?~~
  Read 2026-12-20 and set aside until they are built. What the design must allow for is in
  section 7.

## 18. Check results (2026-12-20)

The five checks from section 17. "Ran" means the program was run on a test machine. "Docs" and "Source" mean it was read in the vendor's documentation or public
source and not run. Versions: Claude Code 2.1.332 and Codex 0.172.0 were run; Gemini CLI was
read at 0.76.0-nightly and was not installed.

### Check 1: a resumable turn with typed events

| | Claude Code | Codex | Gemini CLI |
|---|---|---|---|
| One turn, no terminal | `claude -p --output-format stream-json` (ran) | `codex exec --json` (ran) | `gemini -p -o stream-json` (source) |
| Typed events | start, message, result; a failed turn carries a named error such as `authentication_failed` (ran) | thread started, turn started, items, turn completed or failed (ran) | init, message, tool use, tool result, error, result (source) |
| Resume with a reply | `--resume <id>` (ran) | `codex exec resume <id>` (ran) | `-r <id>` with `-p` (source) |
| Limit as a typed event | Yes: a rate-limit event and a `rate_limit` error (docs) | No in `exec`: a message only. Yes through `codex app-server` (source) | No: a message only (source) |
| Reset time a program can read | Yes, a timestamp (docs; also seen in the first factory's records) | Yes through `app-server` or the saved session record; a clock time in words through `exec` (source) | No (source) |
| Stop a running turn | An interrupt signal (docs) | `turn/interrupt` through `app-server` (source) | Not checked |

What this means:

- **Claude Code** fits as designed.
- **Codex** fits if its adapter uses `codex app-server`, which also gives the account's limits
  on request and a way to steer a running turn. `exec` alone would leave the Engine reading a
  time out of a sentence, or reading Codex's saved session file.
- **Gemini CLI** gives no reset time at all. Its adapter reports a limit with no time, and the
  Engine holds and retries (section 8). With automatic model choice it can also switch to a
  smaller model silently, so the adapter must always name the model.

### Check 2: a folder per account

| | Claude Code | Codex | Gemini CLI |
|---|---|---|---|
| Setting | `CLAUDE_CONFIG_DIR` | `CODEX_HOME` (the folder must exist first) | `GEMINI_CLI_HOME` |
| Sign-in kept in the folder | Yes (ran: an empty folder reports "Not logged in" and does not use the default sign-in) | Yes by default (ran: an empty folder reports "Not logged in") | Yes by default (source) |
| Session history kept in the folder | Yes (ran) | Yes (ran) | Yes (source) |
| Resume a session from another account's folder | No: "No conversation found" (ran) | No: a session is looked up only in its own folder (source) | Not checked |
| Sign in on a server with no browser | A long-lived token made once on a machine with a browser, or an API key (docs) | A device code (beta, must be enabled on the account), or an API key (source) | An API key or cloud credentials; the Google sign-in needs a terminal to paste a code into (source) |

What this means:

- One folder per account works for all three, so no login-swapping tool is needed.
- A session cannot move to another account. When an account runs out, the session waits, or a
  fresh session on another account continues from the branch. Section 8 already says this.
- Subscription sign-in on a server differs for each program and each needs a person once.
  The Console's "add an account" step must be written per program.

### Check 3: the push gate

A prototype was built and run: a stand-in code host, a gate repository with two hooks, and a
small web server that maps a session's key to the one branch it may push.

| Push, using one session's key | Result |
|---|---|
| Its own branch | Accepted, and forwarded to the code host |
| The main branch | Refused |
| Another ticket's branch | Refused |
| A new branch with another name | Refused |
| A tag | Refused |
| Its own branch and the main branch in one push | Refused as a whole |
| A rewritten history of its own branch | Refused |
| Deleting its own branch | Refused |
| A second, ordinary push to its own branch | Accepted |
| Any push with no key | Refused |

Each refusal told the session which branch it may push.

The gate's own cost, measured with no network involved (median of 3 to 7 pushes):

| Push size | Straight to the code host stand-in | Through the gate | Added |
|---|---|---|---|
| 1 KB | 0.16 s | 0.38 s | 0.22 s |
| 5 MB | 0.37 s | 0.79 s | 0.42 s |
| 40 MB | 1.88 s | 3.77 s | 1.90 s |

The gate stores the push and then sends it on, so it adds about one more local copy. Against a
session that runs for minutes, this is not a slowdown that matters.

A session's own clone took 0.6 s for a 7.6 MB repository, or 0.3 s and 152 KB when it borrowed
the Engine's stored objects.

Two limits of the test:

- The small web server written for it failed on pushes over about 1 MB, so the larger sizes
  were timed without it. The real gate needs a proper server in front of git; this is ordinary
  work, not a design risk.
- GitHub cannot do this by itself for most owners. A token cannot be limited to a branch, and
  rules that protect a branch are not available on private repositories on the free plan
  (docs). Where an owner does have them, they are a second layer.

### Check 4: a GitHub App on a server with no outside address

Read in GitHub's documentation. Nothing was created on GitHub.

| Question | Answer |
|---|---|
| Can the factory work with no notifications at all? | Yes. Tickets, comments, changes, checks and pipeline runs can all be asked for, most with "changed since". A request that finds nothing new does not count against the hourly allowance of 5,000 |
| Can the App merge only if the change is still at a named commit? | Yes; a mismatch is refused |
| Can the App be created with notifications off? | Not documented. The setting exists, but the documentation does not say whether creation accepts it without an address |
| Can setup return to a private address after the owner approves the App? | Not documented |
| Can notifications be turned on later without visiting GitHub? | The address and secret can be set by the Engine. Switching them on is documented only as a tick box on GitHub's settings page. Read again in check 6: the same holds for choosing the events |
| Can the Engine catch up on notifications it missed? | Only failed ones from the last 3 days, and GitHub does not resend them by itself. After a longer gap the Engine must ask for what changed |
| Can owners sign in to the Console through the App without an outside address? | Yes, with a code entered on GitHub. It must be switched on once on GitHub's settings page |

What this means: the design holds, and asking on a timer is enough to run a factory. Two
setup steps need one live test with a real GitHub account before milestone 2. If creating the
App from a private address does not work, the fallback is that the owner creates the App on
GitHub from a link the Console prepares, then pastes its id and key into the Console.

### Check 5: Jira and Bitbucket

Read in public documentation and set aside until they are built. What the design must allow
for is in section 7.

### Check 6: notifications for a GitHub App

Read in GitHub's documentation on 2026-12-20, for the public address (section 12). Nothing was
run against GitHub. The pages read: the REST API for an App's webhooks and for Apps, registering
an App from a manifest, using webhooks with an App, changing an App's registration, webhook
events and payloads, and validating deliveries.

| Question | Answer |
|---|---|
| Which route sets where an App's notifications are sent? | `PATCH /app/hook/config`, asked as the App itself. It takes four fields and no others: `url`, `content_type` (`json` or `form`; `form` unless given), `secret` and `insecure_ssl`. `GET /app/hook/config` returns the same four |
| Can the API switch an App's notifications on, or choose its events? | No. Neither is a field of that route, and no other route for Apps changes them. Both are on the App's settings page: Active, under Webhook; and Subscribe to events, under Permissions & events, which the documentation says to do after activating |
| Can the Engine see which events an App is subscribed to? | Yes. `GET /app` returns `events` and `permissions`, with the App's `slug`, `html_url` and `owner`. It does not say whether notifications are switched on |
| What is GitHub's record of what it sent? | `GET /app/hook/deliveries`, newest first, up to 100 a page, which can be asked for only the successes or only the failures. Each has `id`, `guid`, `delivered_at`, `redelivery`, `duration`, `status`, `status_code`, `event`, `action`, `installation_id`, `repository_id` and `throttled_at`. `GET /app/hook/deliveries/{id}` adds the request and the answer. The words `status` may hold are not listed |
| Can the Engine ask for a test delivery? | Not as such: there is no ping for an App. `POST /app/hook/deliveries/{id}/attempts` has one recorded delivery sent again, and answers 202 |
| How is an App described with notifications when it is created? | In the manifest: `hook_attributes` holds `url`, required within it, and `active`, true unless given; `default_events` lists the events. Not stated: whether `hook_attributes` may be left out when there are events, whether an App may have events while `active` is false, and whether the `url` must resolve |
| Which permission does each event need? | `issues` and `issue_comment`: Issues. `pull_request`: Pull requests. `check_run` and `check_suite`: Checks. `workflow_run`: Actions. `push`: Contents. Read access is enough for each. The factory's App already asks for all five |
| Does choosing events later need the approval of whoever installed the App? | Not stated. New permissions do; the events above need none the App lacks |
| How is a delivery signed? | `X-Hub-Signature-256` holds `sha256=` and the HMAC-SHA256 of the body with the secret, in hex, to be compared in constant time. `X-GitHub-Event` names the event and `X-GitHub-Delivery` the delivery; one that is sent again keeps its id |
| What are the limits? | A payload is 25 MB at most. A delivery must be answered within 10 seconds, or GitHub counts it as failed |

What this means: an App created with no events, as the factory's were until now, needs the owner
on its settings page once, to tick Active and the events. The Engine can tell which events are
missing, so it can say exactly what to tick; it cannot tell whether Active is ticked, so it
judges that by whether deliveries arrive. An App described with the events from the start needs
at most the one tick for Active.

Two things here are not from the pages' own words. The permission for `workflow_run` was read
from a summary of a long page. The address of an App's settings page
(`https://github.com/settings/apps/<slug>`, or under `/organizations/<name>/` for an
organisation's App, with `/permissions` for the events) is not given on the pages read: it is
the form GitHub uses.

### Not verified

- Anything about notifications against GitHub: setting the address on an App, reading its
  deliveries, having one sent again, and a signed delivery arriving.
- Creating a GitHub App from a server on a private address, and with notifications off.
- No program was driven into a real usage limit, so the exact events at that moment are from
  documentation and source. The first factory has seen Claude Code's in practice, never
  Codex's.
- Nothing about Gemini CLI was run.
- Uploading evidence to GitHub (section 7). The request is not in GitHub's documentation: it was
  read from the source of GitHub's own command-line client and never sent from the factory.
- Claude Code's documentation does not say which error and end reason a subscription limit
  produces in a single-turn run.
- Codex's documentation points automation at its SDK and describes `app-server` as the
  interface for building Codex into a product. Which of the two the adapter should use is open.

## 19. What carries over from the first factory's web UI

**Decided 2026-12-20.** The first factory's web UI is where its owner sees and steers
everything. The rewrite builds the same functionality in the Console, taking the good parts.
It need not use the same code or look the same. A feature is left out only when the owner has
agreed to that, and the agreed list is at the end of this section.

"Arrives with" names the milestone in section 17 that a feature belongs to, or one of four
pieces of work that have no milestone yet:

- **The owner's view:** what needs the owner, and telling them.
- **Previews:** prototypes an agent can publish and the owner can open from any device.
- **The record:** what was built, what ran after each merge, what happened each day, and what it
  cost.
- **The run review:** an agent looking back over recent work for waste.

### Kept

| Feature | What it gives the owner | Arrives with |
|---|---|---|
| Tickets | One list of every ticket and its state. Write, edit, start and close a ticket | 2, then 3 |
| The ticket's page | The thread of everything said, a box to answer the agent, and the session's activity as it happens | 2 |
| Phases of a ticket | A timeline of the phases one ticket has passed through and when: draft, up next, working, checks running, waiting for approval, merged. Each move is recorded when it happens, never worked out afterwards. *Superseded 2026-12-21:* the last phase was "deployed"; the ticket's after-merge record says what ran instead | 3 for working and checks, 4 for approval and merge. All built 2026-12-20 |
| Evidence | The images, recordings and output an agent attached to its change, viewable on the ticket | 4 |
| The agent's last word | The agent's newest words on a ticket, shown at the top of its page | 3 |
| A choice left for the owner | Something the agent leaves the owner to decide at the end of its work, with a button per option. It does not block the work | 3 |
| Approve and merge | The owner approves a change in the Console, and the commit they saw is the one merged. Marking a ticket for approval or as a priority, on one ticket or several | 4 |
| Follow-ups | Reopen a ticket whose change merged and say what to change | 3 |
| Overview | One page across all projects: what needs the owner, what is being worked on, what is up next, what shipped today | The owner's view |
| Needs you | Everything waiting on the owner, most pressing first, each with its next step in one line. An item can be put off until later | The owner's view. Built, except putting an item off |
| Notifications | A push to the owner's phone that opens the page it is about. One when the factory is idle only because it waits on them | The owner's view |
| Ideas | Record an idea, in the Console or as an issue in the ideas repository. It belongs to no project, or since 2026-12-26 to one, whose code it is explored against (decision 94). An agent explores it in rounds, each ending in a finding or one decision card. Pictures in a round. A brief of where the idea stands. Shelve and resume. Choose the pick that explores | 8 |
| From idea to build | The owner commits to an idea after a confirm step, and says which repository to build it in. What the idea settled is handed over, so the interview asks only what is still open | 8 |
| Plans | A page per plan: its spec, its draft tickets and their progress, and one button to start them all. Tickets that depend on each other, including work stacked on an open change | 8, with dependencies in 3 |
| Prototypes | An agent publishes a prototype and gets a link. It opens from any device on the network and is shown inside the Console. It is saved in the ideas repository. The owner's adjustments travel back with their reply. A ticket can ask for a prototype before any code | Previews. The Engine's side was built 2026-12-20 (section 12) |
| Agents | Every session now and past, with how it ended and the model and level it ran with. Problems. How much of each account's allowance is used and when it resets. Choose the agent, model and reasoning level for a ticket together, as one pick, and one default pick. A default for each complexity of work comes later (section 8) | 6 |
| Builds | Every run of a project's checks, and every job on a connected machine, with its ticket, how long it took and its log | 4 and 7. The Engine's side was built 2026-12-20 (see below) |
| After the merge | For each merged change: what ran on its repository's main branch for the commit the merge made, and how it ended, with what failed. *Superseded 2026-12-21:* this was "Deployments", which the first factory showed per app: what is live and since when, which tickets went out, failed and stuck deploys, and whether the main branch's checks are passing. It was built that way on 2026-12-20 and replaced | The record. The Engine's side was built 2026-12-21 (see below) |
| Activity | What happened on a given day, across all projects | The record. The Engine's side was built 2026-12-20 (see below) |
| Cost | Tokens and time by ticket, project and kind of work | The record. The Engine's side was built 2026-12-20 (see below) |
| Settings | Limits such as slots and working time, pausing the queue, the owner's devices for notifications, and the history of every change to a setting. Since 2026-12-21 they are four pages of Setup: General, Limits, Notifications and History | 3 and 6 |
| Trying a build on a phone | A ticket's own build of a program for a phone, installed on the owner's phone, updated each round, removed when the ticket closes | 7 |
| Run review | An agent looks back over recent work each day for waiting, slow checks, missing context and waste, and suggests tickets where a fix would help. The owner starts the ones they want | The run review. The Engine's side was built 2026-12-20 (see below) |

Approve and merge, follow-ups and trying a build on a phone were not in the list the owner
looked at when agreeing this. They are kept because the rule keeps everything not agreed out.

### Changed

| Feature | In the first factory | Here |
|---|---|---|
| Health | A fixed list of that owner's machines | The health of what this install has: the Engine, each connection, each account, each connected machine, and the server's disk and memory. Arrives with the record. The Engine's side was built 2026-12-20 (see below) |
| Writing to the ticketing system | As the owner, with the owner's personal token | By the factory, marked as the owner's (section 7) |
| Where an idea is kept | An issue in a separate private repository | In the ideas repository, chosen in Setup: as an issue there, whichever side it was written on, and in the store alone where that repository takes no issues. Either way it belongs to no project (section 12). Since 2026-12-26 an idea may belong to a project instead, and lives in the store alone (decision 94) |
| Prototype files | A folder on one machine, served at one fixed address | Saved on a branch of their own in a repository the Engine keeps, pushed to the ideas repository, and served by Previews under the Console's address, whatever address this install has (section 12) |

### Out of scope, agreed by the owner on 2026-12-20

| Feature | Why |
|---|---|
| The switch that turned writing from the Console on or off | The Console writes natively, so there is nothing to switch |
| Listening to an outside notification service | Replaced by the Console's own push notifications |
| Health as a fixed list of machines | Replaced by the health described above |
| A small real AI call after each deploy, and scheduled checks of a live app | Both were already retired in the first factory |

### What this asks of the design now

- **Phases are recorded, not derived.** Every move of a ticket between phases is an event in
  the store, written in the same transaction as the move. The timeline reads those events. The
  first factory rebuilt its history from label changes, and the history could disagree with
  itself.
- **"Needs you" is one list with one rule per kind of item.** A question, a change waiting for
  approval, a failed session, a choice left for the owner, a plan to start: each kind says what
  its next step is. The first factory grew this logic one case at a time into its largest and
  least readable function.
- **Previews has its own section now** (section 12): where prototype files are kept, the
  `factory` command that publishes one, how a page is kept from acting as the Console
  (section 11), how a ticket asks for a prototype first, and how the owner's adjustments travel
  back.
- **Notifications are part of the product**, not an add-on: every notification opens the page
  it is about, and each kind can be turned off.

### Builds, as built 2026-12-20

Jobs on connected machines and runs of a project's checks are one list in the store, with the same
states, so the Console reads them one way: waiting, running, done, failed, cancelled. Each has
its ticket, when it was queued, started and ended, and how it ended.

- **A job's log** is its command's output (section 10). A job says whether it is a desktop job.
- **A checks run** is one commit of a change being watched. It starts when the Engine starts
  watching that commit and ends when the checks conclude: passed, failed, or still running after
  an hour. A new push ends the run before it as cancelled and starts a new one. The Engine keeps
  no log for it: it keeps the link to the change on its code host and the name, result and link
  of each check that failed, which is what it reads itself.
- **A machine's health** (whether it answered when last checked, why not, and when) is kept with
  the machine, and is one line of the health described below. The lines of its last check, and
  whether desktop jobs can run on it, are kept with it too (section 10).

### The record, as built 2026-12-20

The Engine's side: what is kept, and the routes the Console reads. The Console's pages follow.

**Cost.** Each agent program prints what a turn used when the turn ends, and its adapter reports
that as part of the turn's end: tokens in, tokens out, tokens read from a cache, and a cost in
money when the program gives one. Claude Code's result is read for all four, and Codex's for
tokens and no money; neither has been seen in a real turn here yet. The numbers are kept with the
turn.

- "Tokens in" is everything sent to the model, and "cached" is the part of it read from a cache.
  The two programs count differently (one leaves cached tokens out of its input count, the other
  leaves them in), so each adapter turns its own numbers into these.
- **Money is shown only where a program reported it.** The Engine holds no prices and multiplies
  nothing. Every total says how many of its turns reported no cost, and has no cost at all when
  none did.
- **Working time** is a turn's length less what it spent waiting for a connected machine, which
  is now kept with the turn.
- A turn counts toward the day it started on. Totals are grouped by ticket, project, kind of
  work, agent or day, for a run of days: the last thirty unless asked otherwise. An idea and a
  run review belong to no project, so each of those kinds is a row of its own there. A ticket's
  page carries its own totals.
- The fake agent reports small made-up numbers, so development mode shows something.

**Days.** The store keeps every time in UTC. A day, for cost and for activity, is a calendar day
in the time zone the Engine's process runs in (its `TZ`; UTC in the image unless set), because
"today" means the owner's today. Each answer names the zone.

**After the merge. Decided 2026-12-21; built 2026-12-21, in place of deployments.** The factory
does not deploy, and it does not know which pipeline of a repository is its deploy. Here it only
reads. It never starts, stops or repeats a run, and it undoes no merge.

- **What is watched.** When the Engine merges a change, the merge makes one commit on the main
  branch, and the Engine watches everything the code host reports as run for that commit: every
  pipeline, with nothing to set up. The commit is the one the code host named when it merged;
  where it named none, the main branch is fetched and the commit it then stands at is taken,
  which holds the change. Only a merge the Engine made begins a watch: a change merged by hand
  on the code host has no record, and "Look again" on its ticket says that there is nothing to
  look at.
- **What is read** is what the checks of a change are read from: the code host's report of the
  checks of one commit (section 7). On GitHub that is the commit's check runs, which is every job
  of every workflow and anything else that reports a check there. Nothing new is asked of the
  GitHub App: it already asks to read checks.
- **One record per merged change**: its repository, the commit, when it merged, what ran (each
  run's name, status, conclusion and link), and where it stands. It is `watching`, and then one
  of four:

  | State | Meaning |
  |---|---|
  | `passed` | Everything that ran is over, and nothing failed |
  | `failed` | Everything that ran is over, and something failed |
  | `nothing` | Nothing was reported for the commit |
  | `gave_up` | Something was still running when the factory stopped watching |

  A run failed when its conclusion is a failure, a timeout, a cancellation, a start that failed,
  or one that waits for somebody to act. A skipped run did not fail.
- **The timing.** A run can start some time after the merge, and one pipeline may start another
  when it ends. So with nothing reported yet, the watch waits five minutes after the merge
  before it says that nothing ran. Once everything seen is over, it waits three more minutes
  with nothing new before it takes the outcome. It stops `after_merge_minutes` after the merge,
  a setting of 5 to 1440 minutes, 60 unless changed, in Setup under Limits.
- **How often it is read.** A record that is being watched is read every thirty seconds. While
  its connection's notifications are arriving, each one about the repository makes the read due
  at once, and the timer slows to every five minutes (section 7). A read that failed is tried
  again after a minute; why it failed is kept with the repository, and shown on the list and in
  Health.
- **A run the owner ran again.** For a day after its merge, a notification about the repository
  has a record that ended without passing read once more. The owner can ask for the same at any
  time from the ticket ("Look again"), and what is read then is taken as it stands. A record
  found running again is watched afresh.
- **The owner is told once**, the first time a failed run is seen, which may be while others are
  still running. It is a kind of notification of its own, which can be turned off, and it opens
  the ticket.
- **"Needs you".** A record that failed or was given up on waits there, with its ticket and its
  next step: open what failed on the code host, then fix it or run it again there. It waits only
  while it is the newest record of its repository: a later merge says how the main branch is
  now.
- **The ticket stays `done`**, whatever ran. The Engine gives its page the record in one
  sentence, and what failed, each run by name with its link.
- **In development mode** the stand-in code host cannot merge, so a ticket is done when its
  change is open. The watch begins at that moment, for the change's own commit, and a route
  says that a stand-in run of some name is running, passed or failed. Nothing runs.
- **Out of scope:** the deployment records a code host keeps of its own, such as GitHub's. They
  are not read.

**For the Console:** `GET /api/after-merge` lists the records, newest first, by project,
repository and state, with each repository whose runs could not be read;
`POST /api/tickets/{id}/after-merge/look` is "Look again"; the hint topic is `after_merge`
(section 5); the notification kind is `after_merge`.

**Superseded 2026-12-21: deployments, as built 2026-12-20.** Each app named one deploy pipeline
in `factory.toml`, and the factory watched that pipeline alone. In one line each, what that was:

- A regular look at each app read its config file, the checks of the main branch's newest
  commit, and the newest twenty runs of the deploy pipeline. *Superseded by:* a read of what ran
  for one merge's commit, only while that merge is watched.
- A deployment was one run of that pipeline, `running`, `done`, `failed`, or `stuck` after
  `deploy_minutes`. *Superseded by:* the record above, and `after_merge_minutes`.
- Which tickets went out with a run was asked of git. *Superseded by:* one record per merged
  change, which needs no such question.
- A ticket whose change went out got a `deployed` phase. *Superseded by:* the ticket's
  after-merge record. No phase follows `done`.
- "What is live", and the main branch's own checks at its newest commit, were shown per app.
  *Superseded by:* nothing. The factory no longer says what is live.
- `GET /api/deployments`, the hint topic `deployments` and the notification kind `deploy`.
  *Superseded by:* `GET /api/after-merge`, `after_merge` and `after_merge`.

**Past records** are converted when an install is updated (`014_projects.sql`). Each change that
went out with a deployment, or was to go out with one that failed, gets one after-merge record
from the newest such deployment that had ended, with that one pipeline as the only run: `passed`
where it succeeded, `failed` otherwise. A deployment that had not ended, or held no change, is
dropped. `deployed` phases are removed from tickets' timelines. A change that merged in the hour
before the update and has no outcome is watched from then on.

**Activity.** What happened on one day, newest first, from facts already recorded: phase moves,
sessions starting and ending and why, changes opened and merged, what ran after a merge (once,
when the outcome is taken), jobs, questions asked and answered, choices left, usage limits, and
settings changed. Each item says when, the project, the ticket if there is one, one sentence,
and the Console page that shows it. Nothing new is written to make this list.

**Health.** One answer for the owner, apart from the open health route an installer polls: the
Engine (version, running since, when its loop last ran, outgoing writes waiting, given up on and
dropped), each connection (and, for one that can notify, when its last notification arrived and
the pace its timers run at; and, since 2026-12-21, when what ran after a merge could not be read
for one of its repositories), each agent account (and until when it is held, and why), each
connected machine, and the server's disk and memory. Every line has whether it is well, one
sentence, and when it was last looked at. It reads what is recorded and starts no check: a
connection's line is as old as the last time the Engine asked it anything. Memory is read from
`/proc/meminfo`; where there is none, it says it is not known.

### The run review, as built 2026-12-20

- **Off unless turned on**, since it spends tokens. Three settings hold whether it is on, the hour
  of the day it runs (by the server's clock), and a pick for it; with no pick it uses the default
  pick. They are changed on the Run review page, beside the reviews. The owner can also run one now, whether or not the daily one is on.
- **A review is a ticket** of a kind of its own, `review`, titled with its date. It belongs to no
  project. Its session is a session like any other: it waits for a slot, and it is stopped by the
  same limits.
- **Where it works.** A session needs a working copy and a push gate, and a review has no
  repository. The factory keeps a small repository of its own on the server, holding one commit,
  and a hidden row beside the projects that owns it, as the ideas repository has. The review's
  session works in a copy of that. Neither is listed as a project or as a connection.
- **What it reads.** The Engine writes a report into that working copy as a file, from the store
  alone: for each ticket that moved or was worked on in the last three days, the time it spent in
  each phase, how long it waited on the owner, its checks (runs, rounds sent back, what failed),
  restarts, usage-limit holds, jobs and time waiting for a machine, its turns and tokens, how each
  session ended, and what ran after its merge. Also the factory's limits, the projects, each
  with its repositories, and what earlier reviews suggested. It holds facts and no judgement.
- **What it writes.** Its findings, with `factory report`, and a draft ticket for each fix it
  suggests, with `factory ticket draft --project <name>`, and `--repo <name>` where the project
  has several repositories: ten at most. The drafts are children of the review. It opens no
  change.
- **It never starts work.** A suggested ticket is a draft, and only the owner starts a draft. The
  overview lists the suggestions the owner has neither started nor closed.
- **One at a time.** A review is refused, or the daily one is passed over, while another is not
  over. A day with no work to look at is passed over too. Why the daily one was passed over is
  kept and shown.
