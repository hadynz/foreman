/* Machines: the connected machines jobs run on, which projects may use each one, whether it answers and whether its
   desktop is ready, what its last check verified, and what is running on it. A machine is added, and changed, in a
   form that opens over the page, in three groups: what it is, how to reach it, how it is used. How to reach it
   holds the factory's own key, which lets the server in, or for Windows the snippet that sets the machine up. */
import * as React from "react";
import { CheckIcon, CopyIcon, MinusIcon, TerminalIcon, XIcon } from "lucide-react";
import {
  api, ApiError, machineScreenshot, type Machine, type MachineFingerprint, type MachineKey, type NewMachine, type Project,
} from "../../lib/api";
import { Link } from "../../lib/router";
import { useLoaded, type Loaded as Load } from "../../lib/use-loaded";
import { useRequest } from "../../lib/use-request";
import { cn, when } from "../../lib/utils";
import { coded } from "../../components/code";
import { Loaded } from "../../components/loaded";
import { RowInput, RowSelect, RowTextarea, SavedSwitch, SettingGroup, SettingRow } from "../../components/setting-row";
import { AddButton, DialogForm, FormDialog, Remove, Setup, useAdding } from "../../components/setup";
import { asOwner, type Signed } from "../../components/shell";
import { Alert } from "../../components/ui/alert";
import { type Tone } from "../../components/ui/badge";
import { Button } from "../../components/ui/button";
import { RowButton } from "../../components/ui/row-button";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "../../components/ui/dialog";
import { Input } from "../../components/ui/input";
import { List, ListRow, StatusDot, Tag } from "../../components/ui/list";

const TOPICS = ["machines", "builds"] as const; // a machine also says which jobs run and wait on it
const SYSTEMS: Record<string, string> = { linux: "Linux", macos: "macOS", windows: "Windows" };
const systemName = (os: string) => SYSTEMS[os] ?? os;
const KINDS: Record<string, string> = { ssh: "Another computer, over SSH", local: "A folder on this server" };
const LOCAL = "Development mode only. Jobs run in a folder on this server, so the whole path can be tried with no second computer.";
const REMOTE = "The server signs in to the machine over SSH and runs each job there.";
const SLOW = "This usually takes under a minute, and up to four when a machine is slow to answer.";
const fold = "flex h-11 cursor-pointer items-center text-sm font-medium sm:h-7"; // the line that opens a folded part
const link = "text-primary underline";

type Projects = Load<{ projects: Project[] }>; // the factory's projects, as the page read them
type SetupKey = Load<MachineKey>;              // the factory's key, and how a machine is set up to take it

/** The Engine has no word of its own for a host key that changed: it is a failed check of a machine whose key was
    pinned before, with a sentence about the host key. */
const keyChanged = (machine: Machine) =>
  machine.ok === false && machine.host_key_fingerprints.length > 0 && /host key/i.test(machine.message);

export function Machines({ signed }: { signed: Signed }) {
  const machines = useLoaded(api.machines, signed.onSignedOut, TOPICS);
  const setupKey = useLoaded(api.machinesKey, signed.onSignedOut, ["machines"]);
  const projects = useLoaded(api.projects, signed.onSignedOut, ["projects"]); // a machine is opened to projects by name
  const [adding, setAdding] = useAdding();
  return (
    <Setup page="Machines" count={machines.data?.machines.length} of="connected machines"
           lead={(
             <>
               Other computers the server runs single jobs on, such as a Mac or a Windows PC. An agent's session
               never moves to one. Manage access under <Link to="/setup/projects" className={link}>Projects</Link>.
             </>
           )}
           action={<AddButton onClick={() => setAdding(true)}>Add a machine</AddButton>}>
      <Loaded from={machines}>
        {({ machines: all, kinds, systems }) => (
          <>
            <section>
              {all.length === 0 ? (
                <p className="text-sm text-muted-foreground">No connected machines yet.</p>
              ) : (
                <List label="Connected machines">
                  {all.map((machine) => (
                    <MachineRow key={machine.id} machine={machine} systems={systems} projects={projects} setupKey={setupKey}
                                signed={signed} onChanged={machines.reload} />
                  ))}
                </List>
              )}
            </section>
            <FormDialog open={adding} onOpenChange={setAdding} title="Add a machine" wide>
              <AddMachine kinds={kinds} systems={systems} setupKey={setupKey} signed={signed}
                          onChanged={machines.reload} onClose={() => setAdding(false)} />
            </FormDialog>
          </>
        )}
      </Loaded>
    </Setup>
  );
}

/** A button that copies `text`, with anything else on its line (`children`), and what to do where the browser does
    not allow copying. `what` is the thing in words: "the line". */
function Copy({ text, what, children }: { text: string; what: string; children?: React.ReactNode }) {
  const [copied, setCopied] = React.useState<boolean | null>(null); // null: not tried yet
  async function copy() {
    try {
      await navigator.clipboard.writeText(text);
      setCopied(true);
    } catch {
      setCopied(false); // no clipboard here, such as a Console not opened over https
    }
  }
  return (
    <>
      <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
        <Button variant="outline" onClick={copy}>
          {copied ? <CheckIcon aria-hidden /> : <CopyIcon aria-hidden />}
          {copied ? "Copied" : `Copy ${what}`}
        </Button>
        {children}
      </div>
      {copied === false && (
        <p role="status" className="text-sm text-warn">
          This browser did not allow copying. Select {what} and copy it yourself.
        </p>
      )}
    </>
  );
}

/** The public half of the factory's own key, as the line a machine's `authorized_keys` takes, with a button that
    copies it and the key's fingerprint. A Windows machine takes a snippet in its place (`WindowsSetup`). */
function KeyLine({ setupKey }: { setupKey: SetupKey }) {
  return (
    <Loaded from={setupKey}>
      {({ authorized_keys_line: line, fingerprint }) => (
        <div className="space-y-2">
          <p aria-label="Line for authorized_keys"
             className="rounded-md border border-border bg-background px-2.5 py-1.5 font-mono text-xs break-all select-all">
            {line}
          </p>
          <Copy text={line} what="the line">
            {fingerprint && (
              <p className="min-w-0 text-xs break-all text-muted-foreground">
                Fingerprint <span className="font-mono">{fingerprint}</span>
              </p>
            )}
          </Copy>
        </div>
      )}
    </Loaded>
  );
}

/* What the key's line is for, as the row that holds it says. */
const KEY_HINT = "The server reaches the machine over SSH with this key. Add this line to the `authorized_keys` file "
  + "of the user it signs in as, on the machine. Agents never hold the key: it stays on the server.";

/** What a Windows machine takes in place of the `authorized_keys` line: a snippet for an elevated PowerShell window,
    and beside it what is still to do by hand. Both are the Engine's own words. */
function WindowsSetup({ setupKey }: { setupKey: SetupKey }) {
  return (
    <Loaded from={setupKey}>
      {({ windows_setup: { snippet, manual } }) => (
        <div className="grid gap-x-4 gap-y-3 sm:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
          <div className="min-w-0 space-y-2">
            <div>
              <p className="text-sm font-medium">Paste in an elevated PowerShell window on the machine</p>
              <p className="text-sm text-muted-foreground">Elevated: opened with "Run as administrator".</p>
            </div>
            <pre tabIndex={0} aria-label="Setup snippet for a Windows machine"
                 className="max-h-60 overflow-auto rounded-md border border-border bg-background p-3 font-mono text-xs whitespace-pre outline-none select-all focus-visible:ring-[3px] focus-visible:ring-ring/50">
              {snippet}
            </pre>
            <Copy text={snippet} what="the snippet" />
          </div>
          {manual.length > 0 && (
            <div className="min-w-0">
              <p className="text-sm font-medium">Still to do by hand</p>
              <ul role="list" aria-label="Still to do by hand" className="mt-1 list-disc space-y-1 pl-5 text-sm break-words">
                {manual.map((step, n) => <li key={n}>{coded(step)}</li>)}
              </ul>
            </div>
          )}
        </div>
      )}
    </Loaded>
  );
}

/** A successful connection can still leave desktop jobs or screenshots unavailable. A quick job
    check can refresh connectivity while keeping the older desktop results. */
function checkProblem(machine: Machine) {
  if (machine.ok === null) return "Never checked";
  if (!machine.ok) {
    const failed = machine.checks.find((line) => line.ok === false);
    return failed?.key === "tools" ? "Tools check failed" : "Connection failed";
  }
  if (machine.desktop.supported && machine.desktop.ok !== true) {
    return machine.desktop.ok === false ? "Desktop not ready" : "Desktop not checked";
  }
  if (machine.checks.some((line) => line.key === "screenshot" && line.ok === false)) return "Screenshot failed";
  if (!machine.checks.length || machine.checks.some((line) => line.ok !== true)) return "Check incomplete";
  return null;
}

/** The project switch grants access. Only a check says whether the machine was reachable, and when. */
function LastCheck({ machine }: { machine: Machine }) {
  const problem = checkProblem(machine);
  const tone: Tone = machine.ok === null ? "secondary" : !machine.ok ? "destructive" : problem ? "warning" : "success";
  return (
    <span className="inline-flex flex-wrap items-center gap-x-1.5 text-sm font-normal text-muted-foreground">
      <StatusDot tone={tone} hollow={machine.ok === null} />
      {machine.ok && <span>Reachable at last check</span>}
      {problem && (
        <span className={cn(tone === "destructive" && "text-destructive", tone === "warning" && "text-warn")}>
          {machine.ok && "· "}{problem}
        </span>
      )}
      {machine.checked_at && <time dateTime={machine.checked_at}>· {when(machine.checked_at)}</time>}
      {!problem && machine.desktop.supported && <span>· Desktop ready</span>}
    </span>
  );
}

/* How one line of a check stands, as a mark, a colour and a word: a tick, a cross, or a dash for not run. */
const MARKS = {
  passed: { Icon: CheckIcon, colour: "text-ok", says: "Passed" },
  failed: { Icon: XIcon, colour: "text-destructive", says: "Failed" },
  skipped: { Icon: MinusIcon, colour: "text-muted-foreground", says: "Not run" },
};

/** What the last check verified, a line for each thing, in the Engine's order and words. */
function CheckLines({ machine }: { machine: Machine }) {
  return (
    <ul role="list" aria-label={`What the last check of ${machine.name} verified`}
        className="max-w-160 divide-y divide-border rounded-md border border-border">
      {machine.checks.map((line, n) => {
        const { Icon, colour, says } = MARKS[line.ok === true ? "passed" : line.ok === false ? "failed" : "skipped"];
        const message = line.message || (line.ok === null ? "Not run." : "");
        return (
          <li key={`${line.key} ${n}`} className="flex gap-2 px-2.5 py-1.5 text-sm">
            <Icon className={cn("mt-0.5 size-4 shrink-0", colour)} aria-hidden />
            <p className="min-w-0 break-words">
              <span className="sr-only">{says}: </span>
              <span className="block font-medium sm:inline">{line.label}</span>
              {message && (
                <>
                  <span aria-hidden className="hidden text-muted-foreground sm:inline"> · </span>
                  <span className={cn("block sm:inline", line.ok === false ? "text-destructive" : "text-muted-foreground")}>
                    {coded(message)}
                  </span>
                </>
              )}
            </p>
          </li>
        );
      })}
    </ul>
  );
}

/** The picture of the desktop the last check took, with when: small, and larger over the page once it is pressed. */
function Desktop({ machine, at }: { machine: Machine; at: string }) {
  const [open, setOpen] = React.useState(false);
  const [failed, setFailed] = React.useState(false);
  const src = machineScreenshot(machine.id, at);
  const alt = `The desktop of ${machine.name} at its last check`;
  const taken = <>taken <time dateTime={at}>{when(at)}</time></>;
  if (failed) return <p className="text-sm text-muted-foreground">The picture of its desktop could not be loaded.</p>;
  return (
    <figure className="space-y-1">
      <button type="button" onClick={() => setOpen(true)}
              className="block max-w-full cursor-zoom-in overflow-hidden rounded-md border border-border outline-none focus-visible:ring-[3px] focus-visible:ring-ring/50">
        <img src={src} alt={alt} loading="lazy" onError={() => setFailed(true)}
             className="block h-auto max-h-44 w-auto max-w-full sm:max-w-72" />
        <span className="sr-only">Open it larger</span>
      </button>
      <figcaption className="text-xs text-muted-foreground">Its desktop, {taken}. Press the picture to see it larger.</figcaption>
      <Dialog open={open} onOpenChange={setOpen}>
        <DialogContent className="gap-2 p-3 sm:max-w-5xl sm:p-3">
          <DialogHeader className="pr-8">
            <DialogTitle className="text-base break-words">The desktop of {machine.name}</DialogTitle>
            <DialogDescription>
              As the last check saw it, {taken}.{" "}
              <a href={src} target="_blank" rel="noreferrer" className={link}>Open the picture by itself</a>
            </DialogDescription>
          </DialogHeader>
          <img src={src} alt={alt} className="mx-auto block h-auto max-h-[75dvh] w-auto max-w-full rounded-sm border border-border" />
        </DialogContent>
      </Dialog>
    </figure>
  );
}

/** Which projects may use the machine, in a line. Names are given once the projects are read; a count until then. */
function OpenTo({ machine, projects }: { machine: Machine; projects: Project[] | null }) {
  const count = machine.projects.length;
  if (count === 0) {
    return <Link to="/setup/projects" className="text-warn underline">No project access</Link>;
  }
  const names = (projects ?? []).filter((project) => machine.projects.includes(project.id)).map((project) => project.name);
  return (
    <span>Open to {names.length === count ? names.join(", ") : count === 1 ? "1 project" : `${count} projects`}</span>
  );
}

function macPictureFailed(machine: Machine) {
  return machine.os === "macos" && machine.checks.some((line) => line.key === "screenshot" && line.ok === false);
}

const secureConsole = window.location.protocol === "https:";
const HTTPS_HINT = "Password setup needs HTTPS. Open the Console over HTTPS or add the key by hand here.";

function StartSSH() {
  const commands = "Set-Service sshd -StartupType Automatic\nStart-Service sshd";
  return (
    <details className="text-sm">
      <summary className={fold}>Is SSH off on Windows?</summary>
      <div className="space-y-2">
        <p>Open PowerShell as administrator. If OpenSSH Server is missing, install it in Optional features first.</p>
        <pre className="overflow-x-auto rounded-md bg-background p-2 font-mono text-xs">{commands}</pre>
        <Copy text={commands} what="commands" />
        <p>Check that the firewall allows your SSH port.</p>
      </div>
    </details>
  );
}

/** Both an initial connection and a retry start with a fresh fingerprint. The password never joins a machine draft. */
function PasswordSetup({ machine, signed, onClose, onChanged }: {
  machine: Machine; signed: Signed; onClose: () => void; onChanged: () => void;
}) {
  const request = useRequest();
  const [identity, setIdentity] = React.useState<MachineFingerprint>();
  const [matches, setMatches] = React.useState(false);
  const [confirmation, setConfirmation] = React.useState("");
  const [installed, setInstalled] = React.useState(false);
  const [checked, setChecked] = React.useState<Machine>();
  const input = React.useRef<HTMLInputElement>(null);
  const id = machine.id;
  const scan = () => request.run(() => asOwner(signed, async () => {
    setMatches(false);
    setIdentity(undefined);
    setConfirmation("");
    const found = await api.machineFingerprint(id);
    if (found.host !== machine.host || found.port !== machine.port || found.user !== machine.user || found.os !== machine.os) {
      throw new Error("The machine settings changed. Close this window and reopen it to check the new address.");
    }
    setIdentity(found);
  }));
  React.useEffect(() => { void scan(); }, [id]);

  function submit() {
    if (!identity) return void scan();
    void request.run(() => asOwner(signed, async () => {
      if (!confirmation) {
        if (!matches) return;
        const { challenge, fingerprint } = identity;
        setConfirmation((await api.confirmMachine(id, challenge, fingerprint)).confirmation);
        onChanged();
        return;
      }
      if (!installed) {
        if (!input.current?.value) return;
        const installing = api.installMachineKey(id, confirmation, input.current.value);
        input.current.value = "";
        try {
          await installing;
        } catch (error) {
          if (!(error instanceof ApiError && ["password_refused", "bad_password"].includes(error.code))) {
            setIdentity(undefined);
            setConfirmation("");
          }
          throw error;
        }
        setInstalled(true);
      }
      try {
        setChecked((await api.checkMachine(id)).machine);
      } finally {
        onChanged();
      }
    }));
  }

  const windows = machine.os === "windows";
  const algorithm = identity?.fingerprint.split(" ")[0].toLowerCase();
  const folder = windows ? "$env:ProgramData\\ssh\\" : "/etc/ssh/";
  const submitLabel = installed ? "Retry check" : !identity ? "Check fingerprint" : !confirmation ? "Continue"
    : request.error ? "Try again" : "Add key and check";
  return (
    <DialogForm onClose={onClose} onSubmit={submit} submit={checked || (installed && request.busy) ? undefined : submitLabel}
                cannot={!!identity && !confirmation && !matches} busy={request.busy && !installed}
                submitting={!identity ? "Reading fingerprint…" : !confirmation ? "Confirming…" : "Adding key…"}>
      <div className="break-words">
        <p className="font-semibold">{machine.name}</p>
        <p className="text-sm text-muted-foreground">{systemName(machine.os)} · {machine.user} on {machine.host} · Port {machine.port}</p>
      </div>
      {checked ? (
        <>
          <Alert variant={checked.ok ? "success" : "warning"}>
            {checked.ok ? "The factory signed in with its key." : "The key was installed, but the check failed."}
          </Alert>
          <CheckLines machine={checked} />
        </>
      ) : installed ? (
        <p role="status">{request.busy ? "Key installed. Checking the machine now. You can close this window." : "Key installed."}</p>
      ) : !identity ? (
        <>
          <p role="status">{request.busy ? "Reading the SSH host key…" : "Check the fingerprint again before signing in."}</p>
          {windows && <StartSSH />}
        </>
      ) : !confirmation ? (
        <>
          <div className="space-y-2">
            <h3 className="font-medium">Is this the right machine?</h3>
            <p className="text-sm">Compare this fingerprint with the one on the machine or a copy you already trust.</p>
            <p className="rounded-md border border-border bg-background p-3 font-mono break-all select-all">{identity.fingerprint}</p>
            <details className="text-sm">
              <summary className={fold}>Where can I find it?</summary>
              <p>Run this on the machine in {windows ? "PowerShell" : "a terminal"} and compare the SHA256 value.</p>
              <p className="mt-1 font-mono break-all select-all">ssh-keygen -lf "{folder}ssh_host_{algorithm}_key.pub"</p>
            </details>
          </div>
          <p className="text-sm text-muted-foreground">If they differ, cancel and check the host and port. No password has been sent.</p>
          <label className="flex min-h-11 items-center gap-2 text-sm font-medium sm:min-h-7">
            <input type="checkbox" className="size-4" checked={matches} onChange={(e) => setMatches(e.target.checked)} />
            The fingerprints match
          </label>
        </>
      ) : (
        <>
          <p className="flex items-center gap-1.5 text-sm text-ok"><CheckIcon className="size-4" /> Fingerprint confirmed</p>
          <label className="block space-y-1.5">
            <span className="font-medium">Machine password</span>
            <Input type="password" ref={input} required autoComplete="off" disabled={request.busy} autoFocus />
          </label>
          <p className="text-sm text-muted-foreground">Foreman uses this once to install its public key, then discards it. Future checks and jobs use the key.</p>
          {windows && (
            <>
              <Alert variant="warning">Windows normally shares a key file across administrators. Use a dedicated standard user to limit access.</Alert>
              <p className="text-sm">Use a local username and password accepted by SSH. A Microsoft-linked account may work with its local name.
                PINs, blank passwords, Entra accounts and domain-qualified names are unsupported.</p>
            </>
          )}
        </>
      )}
      {request.error && <Alert variant="destructive">{request.error}</Alert>}
      {!checked && !installed && request.error && identity && (
        <Button variant="outline" onClick={scan}>Check fingerprint again</Button>
      )}
    </DialogForm>
  );
}

function Diagnostics({ machine, setupKey, checking, removing, onTrust, onConnect }: {
  machine: Machine; setupKey: SetupKey; checking: boolean; removing: boolean; onTrust: () => void; onConnect: () => void;
}) {
  const { desktop } = machine;
  const diagnostics = React.useRef<HTMLDetailsElement>(null);
  const problem = checkProblem(machine);
  // Keep a manual check's results visible, including the new screenshot after a retry.
  React.useEffect(() => {
    if ((problem || checking) && diagnostics.current) diagnostics.current.open = true;
  }, [problem, machine.checked_at, checking]);
  // The Engine's two sentences about the last check are said here only where no line of the check says the same.
  const said = new Set(machine.checks.map((line) => line.message));
  const answer = machine.ok !== null && machine.message && !said.has(machine.message) ? machine.message : "";
  const desktopSays = desktop.supported && desktop.message && desktop.message !== machine.message
    && !said.has(desktop.message) ? desktop.message : "";
  return (
    <details ref={diagnostics}>
      <summary className="flex min-h-11 cursor-pointer flex-wrap items-center gap-x-2 text-sm font-medium sm:min-h-7">
        <span>Diagnostics</span>
        <LastCheck machine={machine} />
      </summary>
      <div className="space-y-1.5 pt-1">
        {machine.ok === null && <p className="text-sm text-muted-foreground">Run a check to verify this machine.</p>}
        <div className="flex flex-wrap items-center gap-2">
          <ul role="list" aria-label="Offers" className="flex flex-wrap gap-1">
            {[machine.os, ...machine.offers.filter((offer) => offer !== machine.os)].map((offer) => (
              <li key={offer} className="flex"><Tag className="font-mono">{offer}</Tag></li>
            ))}
          </ul>
          <span className="text-sm text-muted-foreground">
            {machine.jobs_at_once === 1 ? "One job at a time" : `${machine.jobs_at_once} jobs at once`}
          </span>
        </div>

        {(answer || desktopSays) && <p className="text-sm break-words">
          {answer && <span className={machine.ok ? "text-muted-foreground" : "text-destructive"}>{coded(answer)} </span>}
          {desktopSays && (
            <span className={desktop.ok === false ? "text-destructive" : "text-muted-foreground"}>{coded(desktopSays)} </span>
          )}
        </p>}
        {machine.checks.length > 0 && <CheckLines machine={machine} />}
        {machine.screenshot_at && <Desktop key={machine.screenshot_at} machine={machine} at={machine.screenshot_at} />}
        {machine.kind === "ssh" && !machine.ok && !keyChanged(machine) && (
          secureConsole ? (
            <Button variant="outline" disabled={checking || removing} onClick={onConnect}>Use a password once</Button>
          ) : <p className="text-sm text-muted-foreground">{HTTPS_HINT}</p>
        )}
        {keyChanged(machine) && (
          <div className="max-w-160 rounded-md border border-warn/40 bg-warn/5 p-3">
            <p className="text-sm">Do this only if the machine was reinstalled or replaced.</p>
            <Button variant="outline" className="mt-2 h-auto min-h-11 py-1.5 whitespace-normal sm:min-h-7 sm:py-1" busy={checking}
                    disabled={removing} onClick={onTrust}>
              {checking ? "Checking…" : "Trust the new key and check again"}
            </Button>
          </div>
        )}
        {machine.host_key_fingerprints.length > 0 && (
          <div className="text-sm">
            <p className="text-muted-foreground">Pinned host key</p>
            {machine.host_key_fingerprints.map((print) => <p key={print} className="font-mono text-xs break-all">{print}</p>)}
          </div>
        )}

        {machine.notes.trim() !== "" && (
          <details>
            <summary className={fold}>Notes for agents</summary>
            <p className="max-w-160 pb-1 text-sm break-words whitespace-pre-wrap">{machine.notes}</p>
          </details>
        )}
        {/* How the machine lets the server in. Open until the machine answers: that is when the owner still
            has it to do. */}
        {machine.kind !== "local" && (machine.os === "windows" ? (
          <details open={machine.ok !== true}>
            <summary className={fold}>Windows setup</summary>
            <div className="max-w-4xl pb-1"><WindowsSetup setupKey={setupKey} /></div>
          </details>
        ) : (
          <details open={machine.ok !== true}>
            <summary className={fold}>The factory's key</summary>
            <div className="max-w-160 space-y-2 pb-1">
              <p className="text-sm text-muted-foreground">{coded(KEY_HINT)}</p>
              <KeyLine setupKey={setupKey} />
            </div>
          </details>
        ))}
      </div>
    </details>
  );
}

function MachineRow({ machine, systems, projects, setupKey, signed, onChanged }: {
  machine: Machine; systems: string[]; projects: Projects; setupKey: SetupKey; signed: Signed; onChanged: () => void;
}) {
  const check = useRequest();
  const remove = useRequest();
  const [connecting, setConnecting] = React.useState(false);
  const [editing, setEditing] = React.useState(false);
  const local = machine.kind === "local";
  const runCheck = (forgetHostKey: boolean) => check.run(() => asOwner(signed, async () => {
    await api.checkMachine(machine.id, forgetHostKey);
    onChanged();
  }));
  return (
    <ListRow dot={false} title={machine.name} strong wrap
             sub={(
               <>
                 {systemName(machine.os)} ·{" "}
                 {local ? "a folder on this server" : `${machine.user}@${machine.host}${machine.port === 22 ? "" : ` port ${machine.port}`}`}
                 {" · "}<OpenTo machine={machine} projects={projects.data?.projects ?? null} />
               </>
             )}
             endClass="sm:w-auto"
             end={(
               <>
                 <RowButton action="check" label={(macPictureFailed(machine) ? "Retry check for " : "Check ") + machine.name}
                            busy={check.busy} disabled={remove.busy} onClick={() => runCheck(false)} />
                 <RowButton action="edit" label={"Edit " + machine.name}
                            disabled={check.busy || remove.busy} onClick={() => setEditing(true)} />
                 <Remove disabled={check.busy} what={machine.name} request={remove} onRemove={() => asOwner(signed, async () => {
                   await api.removeMachine(machine.id);
                   onChanged();
                 })} />
               </>
             )}
             below={(
               <div className="-ml-[1.125rem] space-y-1.5">
                 {(machine.running.length > 0 || machine.waiting > 0) && (
                   <p className="text-sm break-words">
                     {machine.running.length === 0 ? <span className="text-muted-foreground">Nothing is running on it</span> : (
                       <>
                         Running:{" "}
                         {machine.running.map((job, n) => (
                           <span key={job.id}>
                             {n > 0 && ", "}
                             <span className="font-mono">{job.key}</span> for{" "}
                             <Link to={`/tickets/${job.ticket_id}`} className="font-mono text-primary underline">{job.ticket_key}</Link>
                             {" "}since <time dateTime={job.started_at}>{when(job.started_at)}</time>
                           </span>
                         ))}
                       </>
                     )}
                     <span className="text-muted-foreground">
                       {" · "}{machine.waiting === 0 ? "no job waits" : machine.waiting === 1 ? "1 job waits" : `${machine.waiting} jobs wait`}
                     </span>
                   </p>
                 )}
                 <Diagnostics machine={machine} setupKey={setupKey} checking={check.busy} removing={remove.busy}
                              onTrust={() => runCheck(true)} onConnect={() => setConnecting(true)} />
                 <FormDialog open={connecting} onOpenChange={setConnecting} title={`Connect ${machine.name}`}>
                   <PasswordSetup machine={machine} signed={signed} onChanged={onChanged} onClose={() => setConnecting(false)} />
                 </FormDialog>
                 {check.error && <Alert variant="destructive">{check.error}</Alert>}
                 {remove.error && <Alert variant="destructive">{remove.error}</Alert>}
                 {check.busy && <p className="text-sm text-muted-foreground">Checking the machine. {SLOW}</p>}
                 <FormDialog open={editing} onOpenChange={setEditing} title={`Edit ${machine.name}`} wide>
                   <EditMachine machine={machine} systems={systems} setupKey={setupKey} signed={signed}
                                onDone={(saved) => { setEditing(false); if (saved) onChanged(); }} />
                 </FormDialog>
               </div>
             )} />
  );
}

/* A machine as its form holds it: every field as typed. */
type Draft = {
  name: string; kind: string; os: string; host: string; user: string; port: string; folder: string;
  offers: string;            // words separated by commas
  notes: string;             // for the agents allowed to use it
  jobs: string;              // how many jobs at once
};

const draftOf = (machine: Machine): Draft => ({
  name: machine.name, kind: machine.kind, os: machine.os, host: machine.host, user: machine.user,
  port: String(machine.port), folder: machine.folder, offers: machine.offers.join(", "),
  notes: machine.notes, jobs: String(machine.jobs_at_once),
});

/** What the Engine is sent for a draft. A stand-in on this server has no address, user or folder of its own. An offer
    is a lower-case word, so capitals a phone's keyboard put in are taken out. */
function fieldsOf(draft: Draft): Omit<NewMachine, "kind"> {
  const said = {
    name: draft.name.trim(), os: draft.os,
    offers: draft.offers.split(/[\s,]+/).map((word) => word.toLowerCase()).filter(Boolean),
    notes: draft.notes.trim(), jobs_at_once: Number(draft.jobs),
  };
  if (draft.kind === "local") return said;
  return { ...said, host: draft.host.trim(), user: draft.user.trim(), port: Number(draft.port), folder: draft.folder.trim() };
}

/** Project access is changed one machine at a time, without rewriting another project's grants. */
export function ProjectMachines({ signed, project }: { signed: Signed; project: Project }) {
  const machines = useLoaded(api.machines, signed.onSignedOut, ["machines"]);
  const [adding, setAdding] = React.useState(false);
  const setupKey = useLoaded(adding ? api.machinesKey : null, signed.onSignedOut);
  return (
    <Loaded from={machines}>
      {({ machines: all, kinds, systems }) => (
        <>
          <SettingGroup title="Machines" note={<AddButton onClick={() => setAdding(true)}>Add a machine</AddButton>}>
            <SettingRow label="Machines open to this project"
                        hint="Turn on a machine to let agents run jobs on it for this project. New machines added here are linked automatically." />
            {all.map((machine) => (
              <SavedSwitch key={machine.id} label={machine.name}
                           hint={(
                             <>
                               {[systemName(machine.os), ...machine.offers].join(" · ")}
                               <span className="block"><LastCheck machine={machine} /></span>
                             </>
                           )}
                           value={machine.projects.includes(project.id)}
                           onSave={(allowed) => asOwner(signed, async () => {
                             await api.machineAccess(machine.id, project.id, allowed);
                             machines.reload();
                           })} />
            ))}
          </SettingGroup>
          <FormDialog open={adding} onOpenChange={setAdding} title="Add a machine" wide>
            <AddMachine kinds={kinds} systems={systems} project={project} setupKey={setupKey} signed={signed}
                        onChanged={machines.reload} onClose={() => setAdding(false)} />
          </FormDialog>
        </>
      )}
    </Loaded>
  );
}

/** The fields of a machine, for adding one and for changing one, in three groups: what it is, how to reach it, and
    how it is used. `kinds`: the kinds to choose from; the choice shows only when there is more than one, which is
    in development mode. `changing`: the machine is there already, and may have a pinned host key. */
function MachineFields({ draft, change, kinds, systems, setupKey, disabled, changing, password, setPassword }: {
  draft: Draft; change: (changes: Partial<Draft>) => void; kinds: string[]; systems: string[];
  setupKey: SetupKey; disabled: boolean; changing?: boolean; password?: boolean; setPassword?: (value: boolean) => void;
}) {
  const typed = { autoComplete: "off", autoCapitalize: "none", autoCorrect: "off", spellCheck: false, disabled } as const;
  const host = React.useId();
  const local = draft.kind === "local";
  const windows = draft.os === "windows";
  return (
    <>
      <SettingGroup title="What it is" level={3} className="max-w-none">
        <RowInput label="Name" hint="Letters, digits, dots and dashes." value={draft.name} required maxLength={40}
                  {...typed} onChange={(e) => change({ name: e.target.value })} />
        <RowSelect label="Operating system" value={draft.os} onChange={(os) => change({ os })} disabled={disabled}
                   hint="What the machine runs. It counts as one of the machine's offers. A desktop job needs macOS or Windows."
                   options={systems.map((os) => ({ value: os, label: systemName(os) }))} />
        <RowInput label="Offers" value={draft.offers} placeholder="xcode, docker" {...typed}
                  hint="Short words an agent can ask for a machine by, separated by commas. Its operating system already counts as one."
                  onChange={(e) => change({ offers: e.target.value })} />
      </SettingGroup>

      <SettingGroup title="How to reach it" level={3} className="max-w-none">
        {kinds.length > 1 ? (
          <RowSelect label="Kind" hint={local ? LOCAL : REMOTE} value={draft.kind} drop disabled={disabled}
                     onChange={(kind) => change({ kind })}
                     options={kinds.map((kind) => ({ value: kind, label: KINDS[kind] ?? kind }))} />
        ) : local && <SettingRow label="Kind" hint={LOCAL}><span>{KINDS.local}</span></SettingRow>}
        {!local && (
          <>
            <SettingRow id={host} htmlFor={host} label="Host and port" drop
                        hint={changing
                          ? "A name or an address. A new host or port may be another computer, so its host key is pinned afresh the next time it is checked."
                          : "A name or an address."}>
              <Input id={host} aria-describedby={`${host}-hint`} value={draft.host} required maxLength={250}
                     inputMode="url" className="min-w-0 flex-1 sm:h-7 sm:w-44 sm:flex-none" {...typed}
                     onChange={(e) => change({ host: e.target.value })} />
              <Input aria-label="Port" type="number" min={1} max={65535} inputMode="numeric" value={draft.port} required
                     disabled={disabled} className="w-20 shrink-0 text-right sm:h-7"
                     onChange={(e) => change({ port: e.target.value })} />
            </SettingRow>
            <RowInput label="User" hint="The user the server signs in as." value={draft.user} required maxLength={64}
                      {...typed} onChange={(e) => change({ user: e.target.value })} />
            <RowInput label="Folder" value={draft.folder} required {...typed}
                      hint={windows
                        ? "Where each ticket's folder is made. Inside the user's home folder, unless it is a full path."
                        : "Where each ticket's folder is made. Inside the user's home folder, unless it starts with `/`."}
                      onChange={(e) => change({ folder: e.target.value })} />
            {!changing && (
              <SettingRow label="How will you add the factory’s key?" wide>
                {secureConsole ? (
                  <div className="grid gap-2 sm:grid-cols-2">
                    {[true, false].map((once) => (
                      <label key={String(once)} className={cn("flex cursor-pointer items-start gap-2 rounded-md border p-3 text-sm",
                        once === password ? "border-primary bg-primary/5" : "border-border")}>
                        <input className="mt-0.5 size-4 shrink-0" type="radio" name="method" checked={once === password}
                               disabled={disabled} onChange={() => setPassword?.(once)} />
                        <span>
                          <span className="block font-medium">{once ? "Use a password once" : "Add the key by hand"}</span>
                          <span className="text-muted-foreground">{once ? "Verify the machine first. Foreman will add the key over SSH."
                            : windows ? "Run the setup script on the machine." : "Copy the public key to the machine."}</span>
                        </span>
                      </label>
                    ))}
                  </div>
                ) : <p className="text-sm text-muted-foreground">{HTTPS_HINT}</p>}
                {windows && password && <StartSSH />}
              </SettingRow>
            )}
            {password ? null : windows ? (
              <SettingRow label="Windows setup" wide
                          hint="The machine lets the server in once this is done on it. Agents never hold the factory's key: it stays on the server.">
                <WindowsSetup setupKey={setupKey} />
              </SettingRow>
            ) : (
              <SettingRow label="The factory's key" hint={KEY_HINT} wide><KeyLine setupKey={setupKey} /></SettingRow>
            )}
          </>
        )}
      </SettingGroup>

      {!local && draft.os === "macos" && (
        <Alert>
          Checking this Mac installs Foreman Desktop in the signed-in user’s Applications folder.
          Allow it to record the screen on the Mac to enable screenshots.
        </Alert>
      )}

      <SettingGroup title="How it is used" level={3} className="max-w-none">
        <RowInput label="Jobs at once" type="number" min={1} step={1} inputMode="numeric" value={draft.jobs} required
                  disabled={disabled} onChange={(e) => change({ jobs: e.target.value })}
                  hint="How many may run on it at the same time. Desktop jobs always run one at a time." />
        <RowTextarea label="Notes for agents" rows={3} value={draft.notes} disabled={disabled}
                     onChange={(e) => change({ notes: e.target.value })}
                     hint="Optional. Facts about this machine for the agents allowed to use it: where a program is installed, helper scripts kept on it, what not to touch. How a repository's code is built or tested belongs in that repository's own instructions for agents." />
      </SettingGroup>
    </>
  );
}

/** How a machine's first check went, in the Engine's words. */
function FirstCheck({ machine }: { machine: Machine }) {
  if (machine.ok && machine.desktop.supported && machine.desktop.ok === false) {
    return (
      <Alert variant="warning">
        <p className="font-semibold">{machine.name} was added and answers, but its desktop is not ready yet.</p>
        <p>{coded(machine.desktop.message)}</p>
      </Alert>
    );
  }
  if (macPictureFailed(machine)) {
    return <Alert variant="warning">{machine.name} was added. Its screenshot check needs attention.</Alert>;
  }
  if (machine.ok) return <Alert variant="success">{machine.name} was added. {machine.message}</Alert>;
  return (
    <Alert variant="warning">
      <p className="font-semibold">{machine.name} was added, but it does not answer yet.</p>
      <p>{coded(machine.message)}</p>
    </Alert>
  );
}

type Command = Awaited<ReturnType<typeof api.startWindowsJoin>>;

function WindowsJoin({ command, project, signed, retry, manual, onClose }: {
  command: Command; project?: Project; signed: Signed; retry: () => void; manual: () => void; onClose: () => void;
}) {
  const [result, setResult] = React.useState<Awaited<ReturnType<typeof api.windowsJoin>>>();
  const cancel = useRequest();
  const [offline, setOffline] = React.useState(false);
  React.useEffect(() => {
    let active = true;
    let timer: number;
    async function poll() {
      try {
        await asOwner(signed, async () => {
          const next = await api.windowsJoin(command.id);
          if (!active) return;
          setOffline(false);
          setResult(next);
          if (next.stage === "done" || next.stage === "failed") return;
          timer = window.setTimeout(poll, 1500);
        });
      } catch {
        if (!active) return;
        setOffline(true);
        timer = window.setTimeout(poll, 3000);
      }
    }
    void poll();
    return () => { active = false; window.clearTimeout(timer); };
  }, [command.id, signed]);
  function switchToManual() {
    void cancel.run(() => asOwner(signed, async () => {
      await api.cancelWindowsJoin(command.id);
      manual();
    }));
  }
  const waiting = !result || result.stage === "waiting";
  const machine = result?.machine;
  return (
    <DialogForm onClose={onClose}>
      <div className="space-y-1 text-sm">
        <h3 className="text-base font-semibold">Add a Windows machine</h3>
        <p>{project ? <>Agents working on <strong>{project.name}</strong> will be able to run jobs on this PC.</>
          : "New machines stay closed to all projects until you grant access."}</p>
      </div>
      {waiting && (
        <>
          {window.location.protocol === "http:" && (
            <Alert variant="warning">
              <strong>This connection uses HTTP.</strong> Someone on the network could change the script and run
              commands as administrator. Use HTTPS where possible. Only continue on a network you trust.
            </Alert>
          )}
          <div className="space-y-2 text-sm">
            <p>On the PC, sign in as the user Foreman should use. Run this line in PowerShell and approve
              the administrator prompt. It enables OpenSSH and opens port 22.</p>
            <code aria-label="Windows join command"
                  className="block rounded-md border border-border bg-muted/50 p-3 font-mono text-base break-all select-all">
              {command.command}
            </code>
            <Copy text={command.command} what="the command">
              <span className="text-xs text-muted-foreground">One use · Valid for 15 minutes · Keep private</span>
            </Copy>
          </div>
        </>
      )}
      {machine ? (
        <>
          <p className="text-sm"><strong>{machine.name}</strong> · {machine.user} @ {machine.host}</p>
          <CheckLines machine={machine} />
        </>
      ) : (
        <Alert variant={result?.stage === "failed" || offline ? "warning" : "default"}>
          {offline ? "Lost contact with Foreman. Retrying…" : result?.message ?? "Waiting for Windows…"}
        </Alert>
      )}
      {!machine && result?.stage !== "checking" && (
        <div className="space-y-2 text-sm">
          <p className="text-muted-foreground">
            {["127.0.0.1", "localhost", "[::1]"].includes(window.location.hostname)
              ? "This address only works on this computer." : "Can’t reach Foreman?"} Open this Console at a network address the PC can reach and get a new command,
            or use the manual script and form.
          </p>
          {cancel.error && <Alert variant="warning">{cancel.error}</Alert>}
          <div className="flex flex-wrap gap-2">
            <Button variant="outline" busy={cancel.busy} onClick={switchToManual}>Use manual setup</Button>
            {result?.stage === "failed" && <Button onClick={retry}>Get a new command</Button>}
          </div>
        </div>
      )}
    </DialogForm>
  );
}

/** Add a machine, then check it straight away and say how that went, all in the one dialog. The form cannot be
    closed while the machine is being added. The check that follows can take minutes, so the dialog may be closed
    during it: the check carries on, and the machine's row shows how it went. */
function AddMachine({ kinds, systems, project, setupKey, signed, onChanged, onClose }: {
  kinds: string[]; systems: string[]; project?: Project; setupKey: SetupKey; signed: Signed; onChanged: () => void;
  onClose: () => void;
}) {
  const [draft, setDraft] = React.useState<Draft>(() => ({
    name: "", kind: kinds[0] ?? "ssh", os: systems[0] ?? "linux", host: "", user: "", port: "22", folder: "factory-work",
    offers: "", notes: "", jobs: "1",
  }));
  const [password, setPassword] = React.useState(secureConsole);
  const usePassword = password && draft.kind === "ssh";
  const [added, setAdded] = React.useState<Machine | null>(null); // the machine, once it is added
  const [checked, setChecked] = React.useState(false);            // its first check is over, and `added` is how it left it
  const add = useRequest();
  const check = useRequest();

  const [command, setCommand] = React.useState<Command>();
  const start = useRequest();
  function joinWindows() {
    setCommand(undefined);
    void start.run(() => asOwner(signed, async () => {
      setCommand(await api.startWindowsJoin(project?.id));
    }));
  }

  if (command) {
    return <WindowsJoin key={command.id} command={command} signed={signed} project={project}
                        onClose={onClose} retry={joinWindows} manual={() => {
                          setPassword(false);
                          setDraft({ ...draft, kind: "ssh", os: "windows" });
                          setCommand(undefined);
                        }} />;
  }

  function checkAdded(id: number) {
    setChecked(false);
    void check.run(() => asOwner(signed, async () => {
      try {
        setAdded((await api.checkMachine(id)).machine);
        setChecked(true);
      } finally {
        onChanged();
      }
    }));
  }

  function submit() {
    add.run(() => asOwner(signed, async () => {
      const { machine } = await api.addMachine({ ...fieldsOf(draft), kind: draft.kind, projects: project ? [project.id] : [] });
      setAdded(machine);
      onChanged();
      if (!usePassword) checkAdded(machine.id);
    }));
  }

  if (added && usePassword) {
    return <PasswordSetup machine={added} signed={signed} onClose={onClose} onChanged={onChanged} />;
  }
  if (added) {
    return (
      <DialogForm onClose={onClose}>
        {check.error ? (
          <Alert variant="warning">
            <p className="font-semibold">{added.name} was added, but it could not be checked.</p>
            <p className="break-words">{coded(check.error)}</p>
          </Alert>
        ) : checked ? (
          <>
            <FirstCheck machine={added} />
            {added.checks.length > 0 && <CheckLines machine={added} />}
          </>
        ) : (
          <div role="status" className="space-y-1 text-sm">
            <p className="font-medium">{added.name} was added. Checking it now.</p>
            <p className="text-muted-foreground">
              {SLOW} You can close this: the check carries on, and the machine's row shows how it went.
            </p>
          </div>
        )}
        {checked && macPictureFailed(added) ? (
          <Button type="button" variant="outline" disabled={check.busy} onClick={() => checkAdded(added.id)}>
            Retry check
          </Button>
        ) : (checked || check.error) && (
          <p className="text-sm text-muted-foreground">
            In the list, use the pulse icon to check it again or the pencil to edit it.
          </p>
        )}
      </DialogForm>
    );
  }
  return (
    <DialogForm submit={usePassword ? "Add and verify" : "Add and check"} submitting="Adding…" busy={add.busy}
                holding={start.busy} onSubmit={submit} onClose={onClose}>
      <div className="flex flex-wrap items-center justify-between gap-2 rounded-md border bg-muted/40 p-3">
        <div className="text-sm">
          <p className="font-medium">Windows quick setup</p>
          <p className="text-muted-foreground">One PowerShell command fills in the details and checks SSH.</p>
        </div>
        <Button variant="outline" busy={start.busy} disabled={add.busy} onClick={joinWindows}>
          <TerminalIcon aria-hidden />Add a Windows machine
        </Button>
      </div>
      {start.error && <Alert variant="destructive">{start.error}</Alert>}
      {project && <p className="text-sm break-words">Agents working on <strong>{project.name}</strong> will be able to run jobs on this machine.</p>}
      <MachineFields draft={draft} change={(changes) => setDraft((had) => ({ ...had, ...changes }))} kinds={kinds}
                     systems={systems} setupKey={setupKey} disabled={add.busy} password={usePassword} setPassword={setPassword} />
      {usePassword && <p className="text-sm text-muted-foreground">This saves the machine first. You can finish setup later in Diagnostics.</p>}
      {add.error && <Alert variant="destructive">{add.error}</Alert>}
    </DialogForm>
  );
}

/** Change a machine. A new address forgets the pinned host key and the last check, so it reads "not checked yet"
    after. `onDone` is told whether anything was saved. */
function EditMachine({ machine, systems, setupKey, signed, onDone }: {
  machine: Machine; systems: string[]; setupKey: SetupKey; signed: Signed; onDone: (saved: boolean) => void;
}) {
  const [draft, setDraft] = React.useState(() => draftOf(machine));
  const save = useRequest();
  return (
    <DialogForm submit="Save" submitting="Saving…" busy={save.busy} onClose={() => onDone(false)}
                onSubmit={() => save.run(() => asOwner(signed, async () => {
                  await api.machineSettings(machine.id, fieldsOf(draft));
                  onDone(true);
                }))}>
      <MachineFields draft={draft} change={(changes) => setDraft((had) => ({ ...had, ...changes }))} kinds={[]}
                     systems={systems} setupKey={setupKey} disabled={save.busy} changing />
      {save.error && <Alert variant="destructive">{save.error}</Alert>}
    </DialogForm>
  );
}
