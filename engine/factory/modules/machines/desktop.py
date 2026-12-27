"""Desktop jobs: a job's script run inside the desktop session of the machine's signed-in user.

Some steps need a desktop: a test that drives a desktop program, a build tool that opens a window.
A command run over SSH has none. So a job asked for with `factory run --desktop` is started by the
machine's own means of running something in the signed-in user's session, and SSH stays the only
connection there is:

- **Windows:** a scheduled task, registered for that one job, set to run as the signed-in user in
  their interactive session, and started at once.
- **macOS:** a launch agent, made for that one job, bootstrapped into the user's GUI domain
  (`gui/<uid>`) and kicked off.
- **Linux:** not built. A desktop job on a Linux machine is refused.
- **Development mode's stand-in** has no desktop: it runs a desktop job as a plain one, and says so.

On a Mac, Check installs Foreman Desktop for screenshots. Per job, the Engine writes the command into
the ticket's folder with a small wrapper that sends all output to a log file and writes the exit
code to another; starts it; follows the log over SSH and hands it on as any job's output; and, on
the exit code, removes the task or agent. Whatever is left behind by a job the Engine lost sight
of carries a name that starts with `factory-job-` (a task) or `factory.job.` (an agent), and is
cleared before the next desktop job on that machine and at its next check.

A desktop job may run for a long time and say nothing for minutes: a program that is slow to
open, a dialog nobody answers. Nothing here assumes otherwise. The connection that follows the
log is kept alive by `ssh` itself and only follows the job; when it is cut, the job is looked
for again and its log is picked up from the byte it had reached.

**When a desktop job ends, what it started ends with it.** On Windows the wrapper holds
everything the script starts in a job object that is closed when the wrapper exits; on macOS
`launchd` ends what is left of the agent's process group. So "start the program, wait, take the
picture, close it" has to be one job's script: a program cannot be left open for the next job.

**A picture of the desktop, two ways.** Inside a desktop job, the script calls
`desktop_screenshot <path>`, a function its wrapper gives it under that one name on Windows and
on macOS; the picture is a file in the ticket's folder, and comes back with `--get` like any
other. Outside any job, the same means run two small things that wait for no queue: the proof,
at a check, that a script really runs inside the desktop session; and a picture of the desktop
as it is now, for a check and for an agent that wants to see what holds its job up.
"""

from __future__ import annotations

import asyncio
import io
import re
import secrets
import shlex
import tarfile
import time
from collections.abc import Callable

from factory.pictures import PNG, placeholder

from . import mac_capture, reach
from .reach import KILL, LOST, PS_ABOUT, PS_HEAD, PS_KILL, PS_THERE, Reach, Trouble, last_line

FUNCTION = "desktop_screenshot"  # what a desktop job's script calls to take a picture, on every system
WITHIN = 30  # seconds one small question to a machine may take
ONCE_WAIT = 25  # seconds a proof or a picture may take inside the desktop session
PAUSE = 5.0  # seconds before a job whose connection was cut is looked for again; longer each time
TRIES = 8  # how many times in a row it may fail to answer before the job is given up
BOM = b"\xef\xbb\xbf"

STAND_IN = "{name} is a stand-in machine with no desktop: a desktop job runs on it as a plain one."
NO_DESKTOP = (
    "{name} is a Linux machine, and desktop jobs are built for Windows and macOS only, so neither a desktop job nor "
    "a picture of its desktop can be had there. A plain job, factory run without --desktop, still runs on it."
)
NOBODY = (
    "Nobody is signed in to a desktop as {user} on {name}. Sign in there, and set the machine to sign that user "
    "in by itself when it starts."
)
LOCKED = "The desktop of {user} on {name} is locked. Unlock it, and turn its lock off."
SIGNED_IN = "{user} is signed in to a desktop on {name}, and it is not locked."
GONE = (
    "The job's script is no longer running on {name} and left no exit code. The machine restarted, its user "
    "signed out, or the script was ended there."
)
SILENT = "{name} stopped answering while the job ran, and did not answer again. It may have restarted."


def task_of(job_id: int) -> str:
    """The name of the scheduled task of one desktop job on a Windows machine."""
    return f"factory-job-{int(job_id)}"


def label_of(job_id: int) -> str:
    """The label of the launch agent of one desktop job on a Mac."""
    return f"factory.job.{int(job_id)}"


# --- Windows: a scheduled task ----------------------------------------------------------------------

# Register a task that runs one script of the folder as the signed-in user, in their own session,
# and start it. `Interactive` is what puts it on the desktop: it runs only while that user is signed in.
PS_REGISTER = (
    "$run = '-NoProfile -NonInteractive -WindowStyle Hidden -ExecutionPolicy Bypass -File \"' + "
    "(Join-Path $d '{file}') + '\"'\n"
    "$a = New-ScheduledTaskAction -Execute 'powershell.exe' -Argument $run -WorkingDirectory $d\n"
    "$me = [Security.Principal.WindowsIdentity]::GetCurrent().Name\n"
    "$p = New-ScheduledTaskPrincipal -UserId $me -LogonType Interactive -RunLevel Limited\n"
    "$s = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries "
    "-ExecutionTimeLimit ([TimeSpan]::Zero)\n"
    "Register-ScheduledTask -TaskName '{task}' -Action $a -Principal $p -Settings $s -Force | Out-Null\n"
    "Start-ScheduledTask -TaskName '{task}'\n"
)


def _ps_sweep(names: str) -> str:
    """End and remove the factory's tasks of those names, but for the ones in {keep}."""
    return (
        "$keep = '{keep}'.Split(',')\n"
        f"Get-ScheduledTask -TaskName {names} -ErrorAction SilentlyContinue | "
        "Where-Object { $keep -notcontains $_.TaskName } | ForEach-Object {\n"
        "  Stop-ScheduledTask -TaskName $_.TaskName -ErrorAction SilentlyContinue\n"
        "  Unregister-ScheduledTask -TaskName $_.TaskName -Confirm:$false -ErrorAction SilentlyContinue\n"
        "}\n"
    )


PS_SWEEP = PS_HEAD + _ps_sweep("'factory-job-*','factory-once-*'") + "exit 0\n"
# Take a picture of every screen, at the screen's own size whatever its scaling, and save it as $full.
PS_CAPTURE = (
    "Add-Type -AssemblyName System.Windows.Forms, System.Drawing\n"
    "Add-Type -Namespace Factory -Name Screen -MemberDefinition "
    "'[DllImport(\"user32.dll\")] public static extern bool SetProcessDPIAware();'\n"
    "[void][Factory.Screen]::SetProcessDPIAware()\n"
    "$b = [System.Windows.Forms.SystemInformation]::VirtualScreen\n"
    "$bmp = New-Object System.Drawing.Bitmap $b.Width, $b.Height\n"
    "$g = [System.Drawing.Graphics]::FromImage($bmp)\n"
    "$g.CopyFromScreen($b.Location, [System.Drawing.Point]::Empty, $b.Size)\n"
    "$bmp.Save($full, [System.Drawing.Imaging.ImageFormat]::Png)\n"
    "$g.Dispose()\n"
    "$bmp.Dispose()\n"
)
# What runs a desktop job's command: it gives the script `desktop_screenshot <path>`, runs it, and
# ends with its exit code, as a plain job's script does.
PS_RUNNER = (
    "function " + FUNCTION + "([string]$Path) {\n"
    "  if (-not $Path) { throw '" + FUNCTION + ": give the path of the picture, such as out\\desktop.png' }\n"
    "  $full = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($Path)\n"
    "  New-Item -ItemType Directory -Force -Path (Split-Path -Parent $full) | Out-Null\n"
    + "".join(f"  {line}\n" for line in PS_CAPTURE.splitlines())
    + "}\n"
    "$global:LASTEXITCODE = 0\n"
    '& (Join-Path $PSScriptRoot ".factory-job.ps1")\n'
    "exit $LASTEXITCODE\n"
)
# Hold this process, and everything it starts from here on, in a job object that Windows closes
# when this process exits: so what a job's script started ends with the job, however it ends.
PS_HOLD = (
    "try {\n"
    "  Add-Type -TypeDefinition @'\n"
    "using System;\n"
    "using System.Runtime.InteropServices;\n"
    "public static class FactoryJob {\n"
    '  [DllImport("kernel32.dll", CharSet = CharSet.Unicode)]\n'
    "  static extern IntPtr CreateJobObject(IntPtr attributes, string name);\n"
    '  [DllImport("kernel32.dll")]\n'
    "  static extern bool SetInformationJobObject(IntPtr job, int kind, IntPtr info, uint size);\n"
    '  [DllImport("kernel32.dll")]\n'
    "  static extern bool AssignProcessToJobObject(IntPtr job, IntPtr process);\n"
    '  [DllImport("kernel32.dll")]\n'
    "  static extern IntPtr GetCurrentProcess();\n"
    "  public static bool Hold() {\n"
    "    IntPtr job = CreateJobObject(IntPtr.Zero, null);\n"
    "    int size = IntPtr.Size == 8 ? 144 : 112;  // JOBOBJECT_EXTENDED_LIMIT_INFORMATION\n"
    "    IntPtr info = Marshal.AllocHGlobal(size);\n"
    "    for (int i = 0; i < size; i++) Marshal.WriteByte(info, i, 0);\n"
    "    Marshal.WriteInt32(info, 16, 0x2000);  // LimitFlags: JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE\n"
    "    bool held = SetInformationJobObject(job, 9, info, (uint)size) && "
    "AssignProcessToJobObject(job, GetCurrentProcess());\n"
    "    Marshal.FreeHGlobal(info);\n"
    "    return held;\n"
    "  }\n"
    "}\n"
    "'@\n"
    "  [void][FactoryJob]::Hold()\n"
    "} catch { }\n"
)
# The wrapper a desktop job's task runs. The command runs in a PowerShell of its own, so that all
# it writes, errors included, goes to the log as plain UTF-8 text. It reads nothing: a script that
# waits for an answer on standard input gets none, at once.
PS_WRAPPER = (
    "$ErrorActionPreference = 'Continue'\n"
    "Set-Location -LiteralPath $PSScriptRoot\n"
    + PS_ABOUT
    + PS_HOLD
    + "Set-Content -LiteralPath .factory-job.pid -Value $PID\n"
    "$code = 1\n"
    "try {\n"
    "  & cmd.exe /d /c 'chcp 65001 >NUL & powershell.exe -NoProfile -NonInteractive -ExecutionPolicy Bypass "
    "-OutputFormat Text -File .factory-desktop-run.ps1 > .factory-desktop.log 2>&1 < NUL'\n"
    "  $code = $LASTEXITCODE\n"
    "} finally {\n"
    "  Set-Content -LiteralPath .factory-desktop.exit -Value $code\n"
    "  Remove-Item -LiteralPath .factory-job.pid -Force -ErrorAction SilentlyContinue\n"
    "}\n"
    "exit $code\n"
)
# The command and the wrapper are already in the folder, put there over SFTP. Desktop jobs run one
# at a time on a machine, so any other job's task found here was left behind.
PS_TASK_START = (
    PS_THERE
    + PS_KILL
    + _ps_sweep("'factory-job-*'")
    + "Remove-Item -LiteralPath .factory-desktop.log, .factory-desktop.exit -Force -ErrorAction SilentlyContinue\n"
    + PS_REGISTER
    + "Write-Output factory-started\nexit 0\n"
)
# Hand over the log from byte {after} on, as it grows, for as long as the job takes and however
# long it says nothing, until the exit code is there or the task has not been running for ten seconds.
PS_FOLLOW = (
    PS_THERE + "$o = [Console]::OpenStandardOutput()\n"
    "$b = New-Object byte[] 65536\n"
    "$pos = {after}\n"
    "$idle = 0\n"
    "while ($true) {\n"
    "  $done = Test-Path -LiteralPath .factory-desktop.exit\n"
    "  if (Test-Path -LiteralPath .factory-desktop.log) {\n"
    "    $f = [IO.File]::Open((Join-Path $d '.factory-desktop.log'), 'Open', 'Read', 'ReadWrite,Delete')\n"
    "    [void]$f.Seek($pos, 'Begin')\n"
    "    while (($n = $f.Read($b, 0, $b.Length)) -gt 0) { $o.Write($b, 0, $n); $pos += $n }\n"
    "    $f.Close()\n"
    "    $o.Flush()\n"
    "  }\n"
    "  if ($done) { break }\n"
    "  $t = Get-ScheduledTask -TaskName '{task}' -ErrorAction SilentlyContinue\n"
    "  if ($t -and ($t.State -eq 'Running' -or $t.State -eq 'Queued')) { $idle = 0 } else { $idle++ }\n"
    "  if ($idle -ge 20) { break }\n"
    "  Start-Sleep -Milliseconds 500\n"
    "}\n"
    "exit 0\n"
)
# How the job ended: its exit code, or that it is still running, or that it is gone with none.
# Unless it is still running, its task and its wrapper are removed.
PS_FINISH = (
    PS_THERE + "$t = Get-ScheduledTask -TaskName '{task}' -ErrorAction SilentlyContinue\n"
    "if (Test-Path -LiteralPath .factory-desktop.exit) {\n"
    "  Write-Output ('factory-exit ' + (Get-Content -LiteralPath .factory-desktop.exit | Select-Object -First 1))\n"
    "} elseif ($t -and ($t.State -eq 'Running' -or $t.State -eq 'Queued')) {\n"
    "  Write-Output factory-running\n"
    "  exit 0\n"
    "} else {\n"
    "  Write-Output factory-gone\n"
    "}\n"
    "if ($t) { Unregister-ScheduledTask -TaskName '{task}' -Confirm:$false -ErrorAction SilentlyContinue }\n"
    "Remove-Item -LiteralPath .factory-desktop.ps1, .factory-desktop-run.ps1, .factory-desktop.exit, "
    ".factory-job.pid -Force -ErrorAction SilentlyContinue\n"
    "exit 0\n"
)
# End the job's script and everything it started: the wrapper and the tree under it, which closes
# the job object that holds whatever else the script started, and then the task itself.
PS_TASK_STOP = (
    PS_THERE + PS_KILL + "Stop-ScheduledTask -TaskName '{task}' -ErrorAction SilentlyContinue\n"
    "Unregister-ScheduledTask -TaskName '{task}' -Confirm:$false -ErrorAction SilentlyContinue\n"
    "Remove-Item -LiteralPath .factory-desktop.ps1, .factory-desktop-run.ps1, .factory-desktop.exit -Force "
    "-ErrorAction SilentlyContinue\n"
    "exit 0\n"
)
# Whether the machine's user has a desktop: an Explorer of their own, and no lock screen in its session.
PS_SIGNED_IN = (
    PS_HEAD + "$me = [Security.Principal.WindowsIdentity]::GetCurrent().Name\n"
    "$s = $null\n"
    "foreach ($e in Get-CimInstance Win32_Process -Filter \"Name='explorer.exe'\") {\n"
    "  $o = Invoke-CimMethod -InputObject $e -MethodName GetOwner\n"
    "  if ($o.ReturnValue -eq 0 -and ($o.Domain + '\\' + $o.User) -eq $me) { $s = $e.SessionId }\n"
    "}\n"
    "if ($null -eq $s) { Write-Output factory-desktop-none; exit 0 }\n"
    "if (Get-CimInstance Win32_Process -Filter \"Name='LogonUI.exe' and SessionId=$s\") {\n"
    "  Write-Output factory-desktop-locked\n"
    "  exit 0\n"
    "}\n"
    "Write-Output factory-desktop-ok\n"
    "exit 0\n"
)
# Run one small script ({name}.ps1, already in the machine's folder) inside the desktop session,
# wait for it, and remove its task. What it made is fetched afterwards, over SFTP.
PS_ONCE = (
    PS_THERE + PS_REGISTER + "$n = 0\n"
    "while (-not (Test-Path -LiteralPath '{name}.done') -and $n -lt ({wait} * 2)) "
    "{ Start-Sleep -Milliseconds 500; $n++ }\n"
    "Stop-ScheduledTask -TaskName '{task}' -ErrorAction SilentlyContinue\n"
    "Unregister-ScheduledTask -TaskName '{task}' -Confirm:$false -ErrorAction SilentlyContinue\n"
    "if ((Test-Path -LiteralPath '{name}.done') -and (Test-Path -LiteralPath '{name}.out')) "
    "{ Write-Output factory-once-ok; exit 0 }\n"
    "if (Test-Path -LiteralPath '{name}.done') {\n"
    "  Write-Output factory-once-failed\n"
    "  if (Test-Path -LiteralPath '{name}.log') { Get-Content -LiteralPath '{name}.log' }\n"
    "} else {\n"
    "  Write-Output factory-once-timeout\n"
    "}\n"
    "Remove-Item -Path (Join-Path $d '{name}.*') -Force -ErrorAction SilentlyContinue\n"
    "exit 0\n"
)
PS_ONCE_WRAPPER = (
    "$ErrorActionPreference = 'Stop'\n"
    "Set-Location -LiteralPath $PSScriptRoot\n"
    "try {\n{body}} catch { ($_ | Out-String) | Set-Content -LiteralPath '{name}.log' }\n"
    "Set-Content -LiteralPath '{name}.done' -Value done\n"
)
# Proof of where a script runs: its session's number, which is 0 for anything that is not on a desktop.
PS_PROOF = (
    "$where = 'session ' + [Diagnostics.Process]::GetCurrentProcess().SessionId + ' interactive ' + "
    "[Environment]::UserInteractive\n"
    "Set-Content -LiteralPath '{name}.out' -Value $where\n"
)
PS_PICTURE = "$full = Join-Path $PSScriptRoot '{name}.out'\n" + PS_CAPTURE

# --- macOS: a launch agent --------------------------------------------------------------------------
# Each is one line for `sh` with no single quote in it. "$1" is the ticket's folder, or the machine's.

PLIST = (
    '<?xml version="1.0" encoding="UTF-8"?>\n'
    '<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">\n'
    '<plist version="1.0"><dict>\n'
    "<key>Label</key><string>{label}</string>\n"
    "<key>ProgramArguments</key><array><string>/bin/sh</string><string>{file}</string></array>\n"
    "<key>WorkingDirectory</key><string>/</string>\n"  # set on the machine, to the folder as it is there
    "<key>RunAtLoad</key><false/>\n"
    "<key>LimitLoadToSessionType</key><string>Aqua</string>\n"
    "<key>ProcessType</key><string>Interactive</string>\n"
    "</dict></plist>\n"
)
# What runs a desktop job's command: it gives the script `desktop_screenshot <path>`, then runs it.
SH_RUNNER = (
    FUNCTION + "() {\n"
    '  [ -n "$1" ] || { echo "' + FUNCTION + ': give the path of the picture" >&2; return 2; }\n'
    + mac_capture.CAPTURE
    + '  mkdir -p "$(dirname "$1")" && foreman_capture capture > "$1"\n'
    "}\n"
    ". ./.factory-job.sh\n"
)
# The wrapper a desktop job's agent runs: the command in a login shell, as a plain job's is. When
# it exits, `launchd` ends whatever is left of its process group.
SH_WRAPPER = (
    "export FACTORY_TICKET={ticket} FACTORY_PROJECT={project}\n"
    "echo $$ > .factory-desktop.pid\n"
    '{ ps -o pgid= -p $$ 2> /dev/null || echo $$; } | tr -d " " > .factory-job.pgid\n'
    "{sh} .factory-desktop-run.sh > .factory-desktop.log 2>&1 < /dev/null\n"
    "echo $? > .factory-desktop.exit.part && mv .factory-desktop.exit.part .factory-desktop.exit\n"
    "rm -f .factory-desktop.pid .factory-job.pgid\n"
)
# End and remove the factory's agents in the user's GUI domain, but for the ones in {keep}.
AGENT_SWEEP = (
    "U=$(id -u); "
    'for L in $(launchctl print gui/$U 2> /dev/null | grep -o "factory[.][a-z]*[.][0-9a-f]*" | sort -u); do '
    'case " {keep} " in *" $L "*) ;; *) launchctl bootout gui/$U/$L 2> /dev/null;; esac; done; true'
)
# The command, the wrapper and the agent's definition arrive as a tar archive on standard input.
AGENT_START = (
    f'cd "$1" && {KILL} && tar -xf - && rm -f .factory-desktop.log .factory-desktop.exit .factory-desktop.pid && '
    'plutil -replace WorkingDirectory -string "$PWD" .factory-desktop.plist > /dev/null && U=$(id -u) && '
    "{ launchctl bootout gui/$U/{label} 2> /dev/null; true; } && "
    'launchctl bootstrap gui/$U "$PWD/.factory-desktop.plist" && launchctl kickstart gui/$U/{label} && '
    "echo factory-started"
)
# Hand over the log from byte {after} on, as it grows, until the exit code is there or the
# wrapper has not been running for five seconds.
AGENT_FOLLOW = (
    'cd "$1" && : >> .factory-desktop.log && { tail -c +{after} -f .factory-desktop.log & T=$!; N=0; '
    "while [ ! -f .factory-desktop.exit ] && [ $N -lt 5 ]; do sleep 1; "
    "if [ -f .factory-desktop.pid ] && kill -0 $(cat .factory-desktop.pid) 2> /dev/null; then N=0; "
    "else N=$((N+1)); fi; done; sleep 1; kill $T 2> /dev/null; wait $T 2> /dev/null; true; }"
)
AGENT_FINISH = (
    'cd "$1" && U=$(id -u) && if [ -f .factory-desktop.exit ]; then echo "factory-exit $(cat .factory-desktop.exit)"; '
    "elif [ -f .factory-desktop.pid ] && kill -0 $(cat .factory-desktop.pid) 2> /dev/null; then "
    "echo factory-running; exit 0; else echo factory-gone; fi; "
    "{ launchctl bootout gui/$U/{label} 2> /dev/null; true; }; "
    "rm -f .factory-desktop.sh .factory-desktop-run.sh .factory-desktop.plist .factory-desktop.exit "
    ".factory-desktop.pid .factory-job.pgid"
)
AGENT_STOP = (
    f'cd "$1" && U=$(id -u) && {{ {KILL}; true; }}; '
    "{ launchctl bootout gui/$U/{label} 2> /dev/null; true; }; "
    "rm -f .factory-desktop.sh .factory-desktop-run.sh .factory-desktop.plist .factory-desktop.exit "
    ".factory-desktop.pid"
)
# Whether the machine's user has a desktop: a GUI domain of their own, the screen theirs, not locked.
AGENT_SIGNED_IN = (
    "U=$(id -u); "
    'if ! launchctl print gui/$U > /dev/null 2>&1 || [ "$(stat -f %Su /dev/console)" != "$(id -un)" ]; then '
    "echo factory-desktop-none; "
    'elif ioreg -n Root -d1 | grep -q "CGSSessionScreenIsLocked.=Yes"; then echo factory-desktop-locked; '
    "else echo factory-desktop-ok; fi"
)
# Run one small script inside the desktop session, wait for it, remove its agent, and send back
# what it made. The script and the agent's definition arrive as a tar archive on standard input.
AGENT_ONCE = (
    'mkdir -p "$1" && cd "$1" && tar -xf - && '
    'plutil -replace WorkingDirectory -string "$PWD" {name}.plist > /dev/null && U=$(id -u) && '
    'launchctl bootstrap gui/$U "$PWD/{name}.plist" && launchctl kickstart gui/$U/{label} > /dev/null || '
    "{ launchctl bootout gui/$U/{label} 2> /dev/null; rm -f {name}.*; exit 5; }; "
    "N=0; while [ ! -f {name}.done ] && [ $N -lt {wait} ]; do sleep 1; N=$((N+1)); done; "
    "{ launchctl bootout gui/$U/{label} 2> /dev/null; true; }; "
    "if [ -f {name}.done ] && [ -s {name}.out ]; then cat {name}.out; R=0; "
    "elif [ -f {name}.done ]; then cat {name}.log >&2; R=3; "
    'else echo "It did not finish within {wait} seconds." >&2; R=4; fi; rm -f {name}.*; exit $R'
)
SH_ONCE_WRAPPER = "{ {body}; } > {name}.log 2>&1\n: > {name}.done\n"
SH_PROOF = "launchctl managername > {name}.out"  # `Aqua` inside a desktop session, and nowhere else


# --- composing ---------------------------------------------------------------------------------------


def packed(files: dict[str, bytes]) -> bytes:
    """A few small files as a tar archive, for a machine that takes them on standard input."""
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w") as tar:
        for name, data in files.items():
            info = tarfile.TarInfo(name)
            info.size, info.mode, info.mtime = len(data), 0o600, int(time.time())
            tar.addfile(info, io.BytesIO(data))
    return out.getvalue()


def task_files(command: str, about: dict[str, str]) -> list[tuple[bytes, str]]:
    """What a desktop job puts in its ticket's folder on Windows: the command, what runs it, and
    the wrapper the task starts."""
    wrapper = reach.fill(PS_WRAPPER, ticket=reach.encoded(about["ticket"]), project=reach.encoded(about["project"]))
    return [
        (reach.as_script(command), ".factory-job.ps1"),
        (reach.as_script(PS_RUNNER), ".factory-desktop-run.ps1"),
        (reach.as_script(wrapper), ".factory-desktop.ps1"),
    ]


def agent_files(command: str, about: dict[str, str], job_id: int, shell: str) -> dict[str, bytes]:
    """What a desktop job puts in its ticket's folder on a Mac: the command, what runs it, the
    wrapper the agent starts, and the definition of the launch agent."""
    ticket, project = (shlex.quote(" ".join(about[name].splitlines())) for name in ("ticket", "project"))
    wrapper = SH_WRAPPER.replace("{ticket}", ticket).replace("{project}", project).replace("{sh}", shell)
    plist = reach.fill(PLIST, label=label_of(job_id), file=".factory-desktop.sh")
    return {
        ".factory-job.sh": command.encode() + b"\n",
        ".factory-desktop-run.sh": SH_RUNNER.encode(),
        ".factory-desktop.sh": wrapper.encode(),
        ".factory-desktop.plist": plist.encode(),
    }


def stand_in_command(command: str) -> str:
    """A desktop job's command as a stand-in machine runs it: as a plain job, with a
    `desktop_screenshot` that saves a plain grey picture, so that the flow can be tried."""
    picture = "".join(f"\\{byte:03o}" for byte in placeholder())
    function = f"{FUNCTION}() {{ mkdir -p \"$(dirname \"$1\")\" && printf '{picture}' > \"$1\"; }}"
    return f"{function}\n{command}"


# --- asking a machine --------------------------------------------------------------------------------


async def signed_in(there: Reach) -> tuple[str, str]:
    """Whether the machine's user is signed in to a desktop that is not locked: `ok`, `none`,
    `locked`, or `silent` when it could not be found out, each with words that say so."""
    names = {"name": there.name, "user": there.user or "the machine's user"}
    if there.desktop is None:
        return "none", NO_DESKTOP.format(**names)
    if there.desktop == "plain":
        return "ok", STAND_IN.format(**names)
    try:
        if there.desktop == "task":
            asked = there.say(PS_SIGNED_IN)
        else:
            asked = there.say(AGENT_SIGNED_IN, there.root)
        code, said = await asyncio.wait_for(asked, WITHIN)
    except TimeoutError:
        late = f"{there.name} did not say within {WITHIN} seconds whether anybody is signed in."
        return "silent", f"{late} Check it again."
    found = re.search(r"factory-desktop-(ok|none|locked)", said)
    if not found:
        why = last_line(said, code)
        return "silent", f"{there.name} could not say whether anybody is signed in: {why}. Check it again."
    words = {"ok": SIGNED_IN, "none": NOBODY, "locked": LOCKED}[found.group(1)]
    return found.group(1), words.format(**names)


async def sweep(there: Reach, keep: list[int]) -> None:
    """Clear what desktop jobs left behind on the machine, but for the jobs that are running now."""
    if there.desktop == "task":
        await asyncio.wait_for(there.say(PS_SWEEP, keep=",".join(task_of(job) for job in keep)), WITHIN)
    elif there.desktop == "agent":
        kept = " ".join(label_of(job) for job in keep)
        await asyncio.wait_for(there.say(AGENT_SWEEP, there.root, keep=kept), WITHIN)


async def _once(there: Reach, windows: str, mac: str, what: str) -> bytes:
    """Run one small script inside the desktop session and bring back what it made."""
    token = secrets.token_hex(6)
    name = f".factory-once-{token}"
    if there.desktop == "task":
        script = reach.fill(PS_ONCE_WRAPPER.replace("{body}", windows), name=name)
        await reach.send_bytes(there, [(reach.as_script(script), f"{name}.ps1")], there.root, what)
        values = {"task": f"factory-once-{token}", "file": f"{name}.ps1", "name": name, "wait": ONCE_WAIT}
        asked = there.say(PS_ONCE, there.root, **values)
        code, said = await asyncio.wait_for(asked, ONCE_WAIT + WITHIN)
        if "factory-once-ok" not in said:
            late = f"It did not finish within {ONCE_WAIT} seconds."
            why = late if "factory-once-timeout" in said else last_line(said, code)
            raise Trouble(f"{what} could not be made on {there.name}: {why}", lost=code == LOST)
        with reach.held(there, b"") as into:
            code, said = await there.bring(f"{name}.out", there.root, into, [f"{name}.{end}" for end in ENDS])
            if code != 0:
                raise Trouble(f"{what} could not be fetched from {there.name}: {last_line(said, code)}")
            return into.read_bytes()
    files = {
        f"{name}.sh": reach.fill(SH_ONCE_WRAPPER.replace("{body}", mac), name=name).encode(),
        f"{name}.plist": reach.fill(PLIST, label=f"factory.once.{token}", file=f"{name}.sh").encode(),
    }
    out: list[bytes] = []
    values = {"name": name, "label": f"factory.once.{token}", "wait": ONCE_WAIT}
    asked = there.say(AGENT_ONCE, there.root, stdin=packed(files), on_output=out.append, apart=True, **values)
    code, said = await asyncio.wait_for(asked, ONCE_WAIT + WITHIN)
    if code != 0:
        why = last_line(said, code)
        if why in mac_capture.ERRORS:
            raise Trouble(mac_capture.ERRORS[why])
        raise Trouble(f"{what} could not be made on {there.name}: {why}", lost=code == LOST)
    return b"".join(out)


ENDS = ("ps1", "out", "done", "log")


async def proof(there: Reach) -> str:
    """Run a tiny script as a desktop job would be run, and say where it ran. `Trouble` when it
    did not run inside the desktop session."""
    if there.desktop == "plain":
        return STAND_IN.format(name=there.name)
    said = (await _once(there, PS_PROOF, SH_PROOF, "The proof")).decode(errors="replace").strip()
    if there.desktop == "task":
        found = re.search(r"session (\d+) interactive (\w+)", said)
        if not found or found.group(1) == "0" or found.group(2) != "True":
            raise Trouble(f"A script started on {there.name} did not run inside the desktop session: {said[:200]}")
        return f"A script ran inside the desktop session (session {found.group(1)}), and its task was removed."
    if said != "Aqua":
        raise Trouble(f"A script started on {there.name} did not run inside the desktop session: {said[:200]}")
    return "A script ran inside the desktop session, and its launch agent was removed."


async def screenshot(there: Reach, *, check: bool = False) -> tuple[bytes, str]:
    """A picture of the machine's desktop as it is now, as a PNG, and words about it."""
    if there.desktop == "plain":
        return placeholder(), f"{STAND_IN.format(name=there.name)} This is a plain grey picture in its place."
    picture = await _once(there, PS_PICTURE, mac_capture.picture(check), "A picture of the desktop")
    if not picture.startswith(PNG):
        raise Trouble(f"What {there.name} sent back is not a picture.")
    if there.desktop == "agent":
        return picture, "Foreman Desktop took a picture."
    return picture, "A picture of the desktop was taken."


# --- a desktop job -----------------------------------------------------------------------------------


async def _begin(there: Reach, folder: str, job_id: int, command: str, about: dict[str, str]) -> None:
    if there.desktop == "task":
        await reach.send_bytes(there, task_files(command, about), folder, "The command")
        values = {"task": task_of(job_id), "file": ".factory-desktop.ps1", "keep": ""}
        code, said = await there.say(PS_TASK_START, folder, **values)
    else:
        files = packed(agent_files(command, about, job_id, there.shell))
        code, said = await there.say(AGENT_START, folder, stdin=files, label=label_of(job_id))
    if "factory-started" not in said:
        why = last_line(said, code)
        raise Trouble(f"The job could not be started on the desktop of {there.name}: {why}", lost=code == LOST)


async def _follow(there: Reach, folder: str, job_id: int, after: int, on_output: Callable[[bytes], None]) -> None:
    if there.desktop == "task":
        await there.say(PS_FOLLOW, folder, on_output=on_output, task=task_of(job_id), after=after)
    else:
        await there.say(AGENT_FOLLOW, folder, on_output=on_output, apart=True, after=after + 1)


async def _finish(there: Reach, folder: str, job_id: int) -> tuple[str, int | None]:
    """How the job stands there: (`exit`, its code), `running`, `gone`, or `silent` when the
    machine did not say."""
    try:
        if there.desktop == "task":
            asked = there.say(PS_FINISH, folder, task=task_of(job_id))
        else:
            asked = there.say(AGENT_FINISH, folder, label=label_of(job_id))
        _, said = await asyncio.wait_for(asked, WITHIN)
    except TimeoutError:
        return "silent", None
    found = re.search(r"factory-(exit|running|gone)\s*(-?\d+)?", said)
    if not found or (found.group(1) == "exit" and found.group(2) is None):
        return "silent", None
    return found.group(1), int(found.group(2)) if found.group(1) == "exit" else None


async def run(
    there: Reach, folder: str, job_id: int, command: str, about: dict[str, str], on_output: Callable[[bytes], None]
) -> int:
    """Run a job's command inside the desktop session, handing over its output as it arrives.
    Returns the command's exit code. `Trouble` when it ended with none: the machine restarted
    under it, or stopped answering for good.

    The connection only follows the job; it does not hold it. So when the connection is cut, the
    job is looked for again, and its log is picked up from where it stopped."""
    await _begin(there, folder, job_id, command, about)
    sent, silent = 0, 0

    def count(chunk: bytes) -> None:
        nonlocal sent
        if sent == 0 and chunk.startswith(BOM):  # some PowerShells start what they write with this mark
            sent, chunk = len(BOM), chunk[len(BOM) :]
        sent += len(chunk)
        if chunk:
            on_output(chunk)

    while True:
        await _follow(there, folder, job_id, sent, count)
        state, code = await _finish(there, folder, job_id)
        if state == "exit":
            return int(code)
        if state == "gone":
            raise Trouble(GONE.format(name=there.name))
        silent = 0 if state == "running" else silent + 1
        if silent >= TRIES:
            raise Trouble(SILENT.format(name=there.name), lost=True)
        await asyncio.sleep(PAUSE * max(1, silent))


async def stop(there: Reach, folder: str, job_id: int) -> None:
    """End a desktop job's script and everything it started, and remove its task or agent."""
    if there.desktop == "task":
        await there.say(PS_TASK_STOP, folder, task=task_of(job_id))
    else:
        await there.say(AGENT_STOP, folder, label=label_of(job_id))
