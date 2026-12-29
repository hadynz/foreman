---
title: Connected machines
terms:
  - Connected machine
  - Offer
  - Notes
  - Job
  - Plain job
  - Desktop job
  - Jobs at once
  - Machine check
  - Answers
  - Desktop ready
covers:
  - engine/factory/modules/machines/
---

# Connected machines

## What it is

A **connected machine** is another computer the server can run single steps on, such as a Mac or
a Windows PC. An agent's session never moves to one. A machine is open to the projects you chose
for it, and to no other.

- An **offer** is one plain fact about a machine, as a short word: its operating system, or a
  tool on it. An agent can ask for a machine by what it must offer, instead of by its name.
- **Notes** are your own words about one machine, for the agents of the projects it is open to:
  facts about that machine, such as where a program is installed.
- A **job** runs a command and optionally collects diagnostics in a ticket's folder on a
  machine. It waits its turn, runs, and ends done, failed or cancelled.
- A **plain job** is a job run over SSH. It has no desktop.
- A **desktop job** is a job run inside the desktop session of the machine's signed-in user, for
  a step that needs a screen.
- **Jobs at once** is how many jobs a machine runs at the same time. One, unless you chose more.
- A **machine check** is you asking whether a machine can be used. The factory answers by doing
  each thing a job needs of it, and shows a line for each. It is not the same as checks, the
  tests of a repository's changes.
- A machine **answers** when its last check reached it over SSH and found the tools and the
  folder a job needs.
- A machine is **desktop ready** when its last check found its user signed in to a desktop that
  is not locked, and ran a tiny desktop job there.

## Why it exists

An agent sometimes needs another computer for a few extra steps. One repository's code builds
into a program for a phone, on a Mac. Another's is tested against a desktop program on Windows.
The server cannot do either.

Full development on those machines is not the aim. The session stays on the server, in its own
container, and sends single steps over. So the agent needs three things: access, to be told that
it has it, and to be told when to use it.

Access must not become a way round the gates. So the agent holds no key to any machine. The
server reaches a machine over SSH and nothing else, with a key of the factory's own, and the
`factory` command is the agent's only way in.

Which projects may use a machine is your choice, and it is kept in the Console. It is never in a
file of a repository, because an agent can change such a file.

## How it works

### One way in

- **The factory's key.** The factory has one SSH key of its own. You add its public line to the
  machine's `authorized_keys`. The line starts with `restrict`, so the key can run commands and
  move files, and nothing else: no forwarding and no terminal.
- **The machine's host key** is pinned at setup or when the machine is first checked. It must
  match from then on. A machine that answers with another key is refused until you check it
  again and say to trust the new key.
- **Nothing of anyone's own SSH setup is used:** no config file, no other key, no question asked.
  A connection that cannot be made in ten seconds fails.

### Optional password setup

Only a signed-in owner using HTTPS can ask the Engine to install the key. The machine never
needs to call back. A scan shows one SSH fingerprint. Confirm it against a trusted source
before entering a password. The Engine binds confirmation to the owner, machine, address,
port, user, system and pinned key for five minutes. A changed key stops setup.

For this one sign-in the Engine uses OpenSSH’s `SSH_ASKPASS` with a private, temporary
socket. It supplies the password once to the SSH prompt, outside the command line and
environment. The password is absent from machine settings, replies and job logs. A refused
sign-in requires you to enter it again. The Console starts a separate, key-only check after
installation. Jobs never use a password. [Add a machine](../guides/add-a-machine.md) covers
the Windows administrator file, account limits and manual fallback.

### Optional Windows quick setup

A new Windows PC needs one local action because OpenSSH Server is an optional feature.
For quick setup only, the PC contacts the private Console. Password and manual setup need no
connection in that direction. After setup the server starts every job over SSH.

Only an owner can create a command. The Engine remembers a hash of its code in memory for
15 minutes. The PC posts the code in the request body to download the script once. A separate
one-use secret in the script allows one report before the same deadline. A restart discards both.
Only the public half of the factory key goes to Windows. The owner’s choice of project stays on
the server. Keep the command private and prefer HTTPS. HTTP allows anyone in a position to
alter traffic to replace the administrator script or the reported host key.

Quick setup pins the reported Ed25519 host key before the first SSH login. The PC puts its route
to the Console first when it can. The server tries up to six distinct usable IP addresses on
port 22, ignoring loopback and link-local addresses. It saves the first that proves possession
of the reported key and accepts the factory login, then runs the usual check. An existing pin
is never silently replaced. A proxy's address is no evidence of the PC's address.

### Which projects may use a machine

- Set access on each project under **Settings → Projects**. Registering a machine there gives
  that project access. Registering one under **Settings → Machines** grants no access by default.
- A session of a project the machine is not open to is never told that it exists. If it names
  the machine anyway, it is refused in the words a machine that does not exist gets.
- A run review belongs to no project, so no machine is open to it. No machine is open to an
  idea either, even one of a project: exploring reads the code and runs nothing elsewhere.
- If an owner moves a repository through the API, it inherits the destination project’s
  machines. The API response lists any machines its tickets can no longer use.

### What an agent is told, in three places

| Where | What it says | Who writes it |
| --- | --- | --- |
| The guide | How the factory's commands for machines work | The factory. It is the same for every session |
| The notes on a machine | Facts about that one machine: where a program is installed, the helper scripts you keep on it, what not to touch | You, in the Console |
| The repository's instructions for agents | How this repository's code is built or tested on such a machine, and which commands to run there | Whoever writes the repository |

A session's first message lists the machines open to its project, each with what it offers,
whether it answers, whether it is desktop ready, and your notes. `factory help` says it again as
it is at that moment. The factory itself knows nothing of any build tool, device or desktop
program.

### A job, step by step

1. **The agent asks for a job** with `factory run --on <machine>`, naming a machine, or with
   `--needs`, naming what a machine must offer. Then any machine open to the project that offers
   all of it is taken. A job that would be refused is refused here, before anything is sent.
2. **The session's working copy is packed and sent to the Engine:** the files git knows, and new
   files git does not ignore.
3. **The job waits its turn.** See the queue, below.
4. **When its turn comes, the working copy is put in the ticket's own folder on the machine.**
   Files the copy before put there are replaced, and files deleted since are removed. Anything
   else in the folder is kept, such as build output that git ignores, so a second build is
   quicker than the first.
5. **The script runs in that folder.** It is a script for `sh`, and for PowerShell on a Windows
   machine. It finds the ticket's key in `FACTORY_TICKET` and the project's name in
   `FACTORY_PROJECT`.
6. **The command's exit code decides the result.** The agent can give `--diagnostics` a
   second script. After the command exits, even on failure, this script runs in the same
   folder in a fresh shell. It shares the job's time limit and place in the queue. Builds shows
   both outcomes and one log for each attempt, so a retry leaves the earlier failure visible.
7. **The files named with `--get` are brought back** into the working copy after diagnostics,
   including when the command failed.

For example, this job exports reports even if the tests fail.

```sh
factory run --on mac --diagnostics './collect-results' --get reports -- 'make test | tail'
```

On Unix, the shell stops on unhandled failures (`set -e`). Pipelines use `pipefail`, so a
failing test followed by a successful `tail` still fails the job. A machine whose `sh` lacks
`pipefail` needs Bash for pipelines. Handle an expected failure with `if` or `||`. Scripts
that need to inspect the status themselves can use `set +e`, save the result immediately and
exit with it. A nested script has to return its own failures. On Windows, use
`exit $LASTEXITCODE` immediately after the program that determines the result. The factory
never infers an exit code from printed output.

A job that runs long outlasts one call of the command. The agent is given the job's key, does
other work, and picks the job up again later. A job is stopped after an hour, unless you change
`job_minutes` under Settings, Limits ([Settings](../reference/settings.md)).

### Plain jobs and desktop jobs

- A plain job runs over SSH. It has no screen at all. It runs on Linux, macOS and Windows.
- A desktop job runs inside the desktop of the machine's signed-in user. The agent asks for one
  with `factory run --desktop`. It runs on Windows and macOS. A Linux machine refuses one.
- A desktop job is refused at once when nobody is signed in to the desktop, or the desktop is
  locked. The agent is told to ask you, since only you can sign in.
- A desktop job's script has no keyboard. A program that waits for an answer waits until the
  job's time limit.
- **When a desktop job ends, what it started ends with it.** A program the script left open is
  closed, however the job ended.

### The queue

- A machine runs as many jobs at once as you set for it: its jobs at once. Jobs start in the
  order they arrived.
- Desktop jobs run one at a time on a machine, whatever that number. There is one desktop.
- Two jobs of one ticket never run together on a machine. They share a folder.
- **A session whose job waits holds no slot.** Another session may start meanwhile. The waiting
  turn's clock is paused, so the wait does not count toward the turn's time limit.
- **One sequence is one job.** An agent cannot hold a machine between two jobs: another ticket's
  job may run in between, and a program does not outlive the desktop job that started it. So
  "start the program, wait for it, test, take the picture, close it" is one script.

### A picture of the desktop, two ways

- **Inside a desktop job.** The job's script calls `desktop_screenshot` with a path. The picture
  is saved in the ticket's folder and comes back like any other result file. This is the way to
  a picture at a known point: after the program has opened, say.
- **Outside any job.** `factory desktop screenshot --on <machine>` saves a picture of the desktop
  as it is at that moment. It waits for no queue, so an agent can see the very dialog that holds
  its own job up.

Either way, the agent attaches the picture to the ticket as evidence. You see it on the ticket's
page. The agent does not commit it, unless the ticket asks for the file.

### What is put on the machine, and when it is removed

On a Mac, both ways of taking a picture use **Foreman Desktop**. The first desktop check
builds and signs this app locally for the SSH user. The app exits after each request.
Only an owner’s check asks for permission. Jobs report missing access and leave it to you
to allow it. No additional network service runs on the Mac.

| What | When it appears | When it goes |
| --- | --- | --- |
| `~/Applications/Foreman Desktop.app` on macOS | At the first screenshot check | Remove its Screen Recording access and move it to the Trash when retiring the machine |
| The factory's key line | When you install it by hand or through the Console | When you take it out, by hand |
| The machine's folder, `factory-work` unless you chose another | At the first check | Never, by the factory |
| A ticket's folder inside it, such as `factory-work/t12` | When that ticket's first job runs there | When the ticket is done or closed |
| What starts a desktop job: a scheduled task on Windows, a launch agent on macOS, made for that one job | When the job starts | When the job ends |

When a ticket is done or closed, its waiting jobs are cancelled, a job of it that is still
running is stopped, and its folder is removed from every machine it used. A machine that cannot
be reached then is tried again.

### The machine check

**Settings → Machines** and each project's **Machines** section show the last connection result
and its time. A machine can go offline after it was checked. The project switch controls only
permission to use it. To check again, select the pulse icon beside the machine under **Settings → Machines**.

Expand **Diagnostics** for the individual results. It opens automatically for a machine that
has never been checked, a failed or incomplete check, or a check you just requested. A quick
check before a job can update the connection time without repeating the desktop checks.

A full check does each thing a job needs, in this order, and shows a line for each:

| Line | What is done |
| --- | --- |
| SSH answers | A connection is made and a trivial command run: the key is accepted and the host key matches |
| Tools and folder | The tools a job needs are there, and the folder can be written |
| Signed in to a desktop | The machine's user is signed in to a desktop that is not locked |
| A desktop job runs | A tiny desktop job really runs inside the desktop session, and is removed |
| A picture of the desktop | A picture is taken, and shown on the machine's page |

The first two make "Answers". The next two make "Desktop ready". The last three do not apply to
a Linux machine. A line is not run when one it depends on failed. A line that fails says what
was found and what to do about it. A whole check usually takes under a minute, and four at the
very worst.

Before a plain job, the factory asks again whether the machine answers, when its last check
failed or is more than five minutes old. Before every desktop job, it asks the machine whether
its user is signed in.

## What you set up

Turn on **Connected machines** in [Settings → Modules](modules.md) before adding a machine.
Turning it off keeps machine settings and project permissions.

- The machine itself: an SSH server, a user for the factory, and the factory's key line. For
  desktop jobs, that user signed in, with no lock and no sleep.
- The machine in the Console, under Settings, Machines, in three groups: what it is (its name, its
  operating system, what it offers), how to reach it (its address, user and folder), and how it
  is used (its jobs at once and your notes).
- Under **Settings → Projects**, choose each project that needs access and turn on the machine.
  Adding a machine directly from a project also grants that project access.
- In each repository whose work needs a machine, the commands to run there, in the repository's
  own instructions for agents. No file of a repository says which machine it needs: the agent
  names the machine, or what it must offer, for each job.

[Add a machine](../guides/add-a-machine.md) takes you through it.

## What can go wrong

- **An agent can reach whatever the machine's user can.** A job's script is the agent's own. It
  runs as the user you named, with that user's files, programs and network. Give the factory a
  user of its own on the machine, with nothing in its reach that an agent must not touch. On
  Windows a desktop job runs with that user's ordinary rights, also when the user is an
  administrator.
- **Nobody is signed in, or the desktop is locked.** No desktop job runs. A restart of the
  machine, a sign-out, the lock after a time, and disconnecting a remote desktop session all do
  this. Set the machine to sign the user in by itself, and turn off its lock and its sleep.
- **The machine restarts under a desktop job.** The job is marked failed, with that reason.
- **A ticket that changes no code cannot end as done.** "Open the program and show me a picture"
  changes nothing in the repository, and a ticket to ship ends as done only through a change. The
  agent attaches the picture as evidence and asks you, and you close the ticket.
- **A machine closed to a project keeps that project's folders** until their tickets end.
- **Two factories on one machine** need different folders there, and would still clear each
  other's desktop jobs.
- **On a Mac, pictures need Screen Recording permission.** [Allow Foreman Desktop and retry
  the check](../guides/add-a-machine.md). Changing the app or the signed-in user may require
  granting access again.
- **On Windows, a plain job whose connection is cut has failed.** Only a desktop job is looked
  for again and picked up. A plain job that is stopped ends its own programs, and not one that
  broke away from it.
- **A working copy that holds a symbolic link may fail to copy to a Windows machine.**
- **A working copy may be 2 GB at most**, and one fetch of result files 200 MB.
- **The picture on a machine's page is the last check's only.** There is no history.
- **In development mode, the stand-in machine is a folder on the server.** It has no desktop: a
  desktop job runs on it as a plain one, and says so.
- **Test coverage.** Password setup and the key-only check ran through OpenSSH against a
  local SSH test server on Linux. Windows quick setup ran in PowerShell on Linux with
  simulated Windows services and SSH replies. The Windows key installer was checked as
  generated PowerShell. No separate machine, Windows PC or Mac was used. No scheduled
  task or launch agent was started.
