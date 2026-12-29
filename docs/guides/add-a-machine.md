---
title: Add a machine
covers:
  - engine/factory/modules/machines/
  - console/src/modules/machines/
---

# Add a machine

Some steps need another computer: a program for a phone is built on a Mac, a test drives a
desktop program on Windows. This guide connects such a computer, opens it to a project, and tries
it with a first ticket. [Connected machines](../concepts/connected-machines.md) explains how they
work.

## Before you start

- The server can reach the machine over the network, on the port of its SSH server. Only Windows quick
  setup also needs a connection from the PC to the Console, during setup. Manual setup works
  when the server is the only one that can start a connection.
- You may change settings on the machine, as an administrator.
- The machine has `tar`. Linux and macOS do. Windows ships one from Windows 10, version 1803.
- Add the repository before granting its project access. You can register a machine first.
  See [Connect a repository](connect-a-repository.md).

Decide two things first:

- **Which user the factory signs in as.** An agent's script runs as that user and can reach
  whatever that user can. Make a user for the factory alone, with nothing in its reach that an
  agent must not touch.
- **Whether you need desktop jobs.** A step that opens a window needs one. Desktop jobs run on
  Windows and macOS, and only while that user is signed in to a desktop that is not locked.

## Steps

### 1. Give the machine the factory's key

In **Settings → Machines**, select **Add a machine**. To grant a project access at the same time,
open that project under **Settings → Projects** and select **Add a machine** there instead.

#### Windows quick setup

1. Open the private Console at an address the PC can reach. Select **Add a Windows machine**.
   The command uses the address in your browser, including its port. If you used localhost or
   a port forward, reopen the Console at its network address first. Behind a proxy, allow the
   PC to post to `/join` and `/join/report` without a browser login. Keep these paths private.
   The public address for GitHub notifications is separate.
2. **Prefer HTTPS with a certificate Windows trusts.** On HTTP, someone on the network could
   read the code, change the script that runs as administrator or impersonate the PC.
   Continue over HTTP only if you trust the network. A short expiry cannot prevent tampering.
3. On Windows 10 (1809 or later) or Windows 11, sign in as the user Foreman should use.
   Choose a local account with a simple sign-in name, such as `builder`. Open PowerShell,
   type the one line shown and accept the administrator prompt. The original user stays
   the SSH user even if someone else approves. The script starts OpenSSH Server, enables it
   at startup, opens TCP port 22 and adds the factory's public key. As with manual setup,
   Windows uses a shared key file for administrators.
4. Watch the Console. The PC sends its name, user, addresses and public host key. Foreman
   verifies the key and login over SSH, registers the PC and shows the normal check results.
   There is no form to fill in. A locked desktop can fail its own check even when SSH passes.
   Follow step 2 for desktop jobs, skip step 3, then continue with project access in step 4.

Keep the command private. It works once and setup must report back within 15 minutes.
A new command replaces your previous one. Restarting Foreman or turning off Connected machines
also cancels pending commands. If you need to repeat setup, use a fresh command. For the same
address, account and host key it rechecks the saved PC and preserves its settings and grants.
Starting from another project also grants that project access.

- **The PC cannot reach the Console.** Choose **Use manual setup**. This cancels the pending
  command and opens the Windows form below. Use this option too if the server needs a different
  address or forwarded port to reach the PC.
- **Windows cannot install OpenSSH Server.** Existing installations are reused. If the optional
  feature is missing, use Windows Update or ask the administrator for matching offline Windows
  Features on Demand media. Respect installation policy. Restart if Windows asks, then get a
  new command. Manual setup also needs the server feature.
- **A saved machine conflicts.** Check its address and host key before editing it. Quick setup
  will never replace a saved key on a different PC.

#### Use a password once

This works even if the machine cannot reach Foreman. The server must be able to reach the
machine over SSH. SSH must allow both password and public key sign-in, and the user must
be allowed to update the default key file. A custom key location, an interactive challenge
or an extra sign-in factor may require manual setup.

Open the Console over **HTTPS**. With the default HTTP address, add the key by hand instead.
Keep the Console private. If you use a reverse proxy, terminate HTTPS there, preserve the
Host header, replace any incoming `X-Forwarded-Proto` with the actual scheme and protect the
connection to the Engine. The Engine must see HTTPS. Configure Uvicorn’s `FORWARDED_ALLOW_IPS`
to trust only your proxy’s source address. Keep direct access to the Engine closed to clients.
Disable request body logging and disk buffering for password requests.

1. Fill in the fields in step 3 and choose **Use a password once**. On Windows, expand
   **Is SSH off on Windows?** for the PowerShell commands to start it on the PC.
2. Select **Add and verify**. This saves the machine. Compare the complete SHA256 fingerprint
   with a trusted copy or run the command under **Where can I find it?** on the machine itself.
   If it differs, cancel. Check the address and who controls the machine.
3. Select **The fingerprints match** and **Continue**. Only now can you enter the machine
   user’s password. Select **Add key and check**. Foreman installs its restricted public key
   and runs the normal check using that key alone. It does not save the password.
4. For an existing machine that has not answered, open **Settings → Machines → Diagnostics**
   and select **Use a password once**. You can also resume here after cancelling.

On Windows, use a dedicated standard local account with a password. A Microsoft-linked
account may work with its local username and actual password if SSH accepts them. A PIN,
Windows Hello, a blank password or a Microsoft Entra account cannot be used here. Windows
OpenSSH can support Active Directory, but Foreman accepts simple usernames only, without
a domain prefix or an email address. Administrators normally share a key file, so adding
the key there can allow access as other administrators too.

#### Add the key by hand

In **How to reach it** on HTTPS, select **Add the key by hand**. On HTTP the instructions are already visible.
Leave the form open while you set up the machine.

**On Linux or macOS.** Make sure the machine's SSH server is on. Then sign in on the machine as
the user you chose, and add the line the form shows under "The factory's key" to that user's
`authorized_keys`:

```sh
mkdir -p ~/.ssh && chmod 700 ~/.ssh
echo 'PASTE THE LINE FROM THE CONSOLE HERE' >> ~/.ssh/authorized_keys
chmod 600 ~/.ssh/authorized_keys
```

The line starts with `restrict`: the key can run commands and move files, and nothing else.

**On Windows.** Choose Windows as the operating system in the form, and "How to reach it" shows a
setup snippet in place of the line. On the machine, signed in as the user you chose, open a PowerShell
window with "Run as administrator" and paste the snippet. The snippet takes the user from the
window it is pasted into: change its first line if that is not the user you chose. It does four
things:

1. turns the OpenSSH server on;
2. sets it to start with Windows;
3. opens port 22 in the firewall;
4. adds the factory's key where that server reads it. For a user in the Administrators group
   that is one file for all administrators, `administrators_authorized_keys`, and not the user's
   own file.

### 2. Do by hand what keeps a desktop there

Skip this step if you need plain jobs only.

On Windows and on a Mac alike, in the machine's own settings:

1. Set the machine to sign that user in by itself when it starts, so a desktop is there after a
   restart.
2. Turn off everything that locks the desktop: the lock after a time, the screen saver's
   password, and asking to sign in again after sleep.
3. Turn off sleep, and hibernation where there is one.
4. Leave the desktop as it is when you are done. Signing out ends it. On Windows, disconnecting a
   remote desktop session locks it.

On a Mac, stay at the desktop for the first check. Foreman uses the Mac’s own tools to
build and sign **Foreman Desktop** in the SSH user’s `~/Applications` folder. It runs only
when a picture is requested. No administrator password is needed for this installation.

### 3. Add the machine

Fill in the form's three groups:

| Group | Field | What to enter |
| --- | --- | --- |
| What it is | Name | A short name the agents will use, such as `mac` or `win` |
| | Operating system | Linux, macOS or Windows |
| | Offers | What an agent can ask this machine for, as short lower-case words separated by commas, such as a tool on it. Its operating system already counts as one |
| How to reach it | Host and port | The machine's name or address, as the server reaches it, and the port of its SSH server |
| | User | The user you chose |
| | Folder | Where each ticket's folder is made. It is inside the user's home folder, unless it starts with `/`. On Windows: unless it is a full path, such as `C:/factory-work` |
| How it is used | Jobs at once | How many jobs it may run at the same time, from 1 to 20. Leave it at one unless you know the machine can take more. Desktop jobs run one at a time whatever you enter |
| | Notes for agents | See step 5. You can leave it empty for now |

If you used the password option, the machine is already saved. For manual setup, press
**Add and check**. The Console adds the machine and checks it at once, and the form says how
the check went. The check can take a few minutes. You may close the form meanwhile: the check
carries on, and the machine's row in the list shows the result.

### 4. Open it to a project

Open **Settings → Projects**, select the project and turn on the machine under **Machines**.
A machine registered here is already linked to this project. A machine registered under
**Settings → Machines** has no project access until you grant it. Turn the switch off to revoke
access for this project. Other projects keep their own settings.

Every repository in a project shares that project’s machines. An idea explored in one of
them does not: exploring uses no machine. On a ticket, open the build
to see the status of each machine job. A clock means queued and a spinner means running.

Nothing in a repository says which machine its work needs. The agent names the machine for each
job, or says what the machine must offer. So say in the repository's instructions for agents
which steps belong on a connected machine.

### 5. Write notes for the agents

Select the pencil icon. In "Notes for agents", write what is true of this one machine, in 4000 characters
at most:

- where a program is installed;
- the helper scripts you keep on it, and what each does;
- what not to touch.

Keep to facts about the machine. How a repository's code is built or tested there belongs in
that repository's own instructions for agents.

### 6. Check the machine and read the five lines

In **Settings → Machines**, select the pulse icon beside the machine. It usually takes under a minute.
**Diagnostics** opens to show the results. When you return to this page, successful checks
start folded. Failed or incomplete checks stay in view. Read the lines from the top. If a step
fails, the factory skips any that depend on it.

| Line | It passed when |
| --- | --- |
| SSH answers | The factory's key was accepted, and the machine's host key matches. Quick setup pins the reported key before login. Password setup pins it when you confirm the fingerprint. Manual setup pins it on the first check |
| Tools and folder | `tar` is there, and the folder can be written |
| Signed in to a desktop | The user is signed in to a desktop that is not locked |
| A desktop job runs | A tiny desktop job really ran inside that desktop |
| A picture of the desktop | A picture was taken |

A Linux machine has the first two lines only.

The machine row and the project’s access switch show the last connection result and its time.
A machine can go offline after the check. The switch grants the project permission to use it.

- **Reachable at last check** means the first two lines passed.
- **Desktop ready** means the next two passed at the last desktop check.
- **The picture** shows the machine's desktop as it was at the check. Open it larger, and make
  sure it is the desktop you expect, with its windows.

A line that failed says what was found and what to do. Put it right on the machine, then select
the pulse icon again.

### 7. Try it with a first ticket

Write a ticket for the project the machine is open to. Word it for your own machine and program.
For example:

> **Open a desktop program on the connected machine and add a picture of it**
>
> On the connected machine, in one desktop job: start the program the machine's notes name, wait
> until its window is shown, take a picture of the desktop, and close the program.
>
> Add the picture to this repository as the file `docs/first-desktop-job.png`. Attach it to
> this ticket as evidence too.
>
> Done when: the change adds that one file, and the picture shows the program's window.

Press Start, and watch the ticket's page.

**Why the ticket asks for a file.** A ticket to ship ends as done only through a change. "Open
the program and show me a picture" changes nothing in the repository, so on its own it cannot end
as done: the agent attaches the picture as evidence and asks you, and you close the ticket.
Asking for the picture as a file gives the ticket a change. That also tries the rest of the
path: the push, the change, its checks and the merge. An agent does not commit a picture unless
the ticket asks for it.

## Check that it worked

- The Builds page lists the job on your machine, with its log.
- The ticket's page shows the picture as evidence, and the picture shows the program's window.
- The change adds the one file, and merges once its checks pass.
- On the machine, the program is closed again, and the ticket's folder is gone once the ticket
  is done.

## What can go wrong

- **Sign-in refused.** Check the user and password, then try again. The same refusal can
  mean the account is restricted. After five minutes, check the fingerprint again.
- **SSH did not offer password sign-in.** Use the manual option or check the server’s
  authentication policy. Foreman cannot enable password sign-in remotely.
- **SSH did not answer.** Check the address and port, SSH service and firewall, then retry.
- **The SSH host key changed.** Password setup stops. Check the computer independently.
  For a known replacement, run the ordinary check in Diagnostics, review the warning and
  explicitly trust the replacement before starting password setup again.
- **"SSH answers" fails.** The line says why. The machine may be off or asleep, its SSH server
  may not be running, the port may be closed, or the key line may be in the wrong file or for the
  wrong user.
- **The machine answers with another host key.** The factory refuses it. If you reinstalled or
  replaced the machine, choose "Trust the new key and check again". If you did not, something
  else is answering at its address.
- **"Tools and folder" fails.** The machine has no `tar`, or the user may not make or write the
  folder. Select the pencil icon and choose another folder.
- **"Signed in to a desktop" fails.** Nobody is signed in as that user, or the desktop is locked.
  Sign in at the machine itself, and go through step 2 again.
- **"A desktop job runs" fails.** On Windows, make sure the user may register scheduled tasks and
  that the Task Scheduler is running. On a Mac, make sure the user is the one signed in at the
  Mac's own screen. Sign out and in again there, then check again.
- **The Mac asks for Screen Recording access or the picture fails.** On the Mac, open
  **System Settings → Privacy & Security → Screen & System Audio Recording**. Enable
  **Foreman Desktop** in the top list. If it is missing, press **+**, press **Shift-Command-G**
  and enter `~/Applications/Foreman Desktop.app`. Return to Machines and select the pulse icon to retry the check.
  Terminal’s permission is separate. If no display is available, enable a virtual display
  in the VM or connect a monitor. You can use plain jobs without allowing screen capture.
- **A picture fails on Windows.** A picture cannot be taken of a locked desktop or a
  disconnected remote desktop session.
- **The agent says no machine is open to its project.** Turn on the machine in that project’s **Machines** section.
- **The agent's desktop job is refused.** Nobody is signed in, or the desktop is locked. The
  agent asks you. Put it right on the machine and answer.
- **The job hangs until its time limit.** The program waits for an answer, and a desktop job has
  no keyboard. The agent can take a picture of the desktop to see the dialog.
- **You change the machine's host or port.** It then counts as another computer: its pinned host
  key, its last check and its picture are forgotten. Check it again.
- **A machine cannot be removed.** A job is waiting or running on it. Cancel the job or wait for
  it.
- **What was tried.** The Console password flow used the OpenSSH client and a local test
  SSH server running shell commands on Linux. The Windows key installer was checked as
  generated PowerShell. Windows quick setup ran in PowerShell on Linux with stand-ins
  for Windows and SSH. No Windows PC, Mac, separate computer or real desktop was used.
