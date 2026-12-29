/* Settings → About. Keep the current build, the next action and the two update preferences
   visible together. The build details and list of changes open in place. */
import { ChevronRightIcon, CircleArrowUpIcon, CircleCheckIcon } from "lucide-react";
import foremanMark from "../foreman.svg?no-inline";
import { api, type NewerVersion, type Version } from "../lib/api";
import { useLoaded } from "../lib/use-loaded";
import { useRequest } from "../lib/use-request";
import { when } from "../lib/utils";
import { readVersion, sawVersion, updateStarted, useVersion, versionLabel } from "../lib/version";
import { coded } from "./code";
import { Confirm } from "./confirm";
import { SavedSwitch, SettingGroup, SettingRows } from "./setting-row";
import { asOwner, type Signed } from "./shell";
import { Alert } from "./ui/alert";
import { Button } from "./ui/button";
import { dotted, StatusDot } from "./ui/list";
import { RowButton } from "./ui/row-button";

const LISTED = 10;
const quiet = "text-sm text-muted-foreground";
const build = (name: string) => <span className="font-mono">{name}</span>;
const time = (at: string) => <time dateTime={at}>{when(at)}</time>;

export function VersionGroup({ signed }: { signed: Signed }) {
  const read = useLoaded(readVersion, signed.onSignedOut);
  const { version, updating, problem } = useVersion();

  if (!version) {
    return (
      <section className="max-w-160">
        {version === null ? (
          <p className={quiet}>This factory is on a version from before it could say which version it is.</p>
        ) : read.error ? (
          <div className="space-y-3">
            <Alert variant="destructive">{read.error}</Alert>
            <Button variant="outline" onClick={read.reload}>Try again</Button>
          </div>
        ) : <p className={quiet}>Loading…</p>}
      </section>
    );
  }
  const { check, update, newer } = version;
  const { automatic, supported, last } = update;
  return (
    <div className="max-w-160 space-y-5 max-md:-mt-4">
      <details className="group">
        <summary className="flex min-h-12 cursor-pointer items-center gap-3 before:hidden!">
          <img src={foremanMark} width="42" height="42" alt="" />
          <span className="min-w-0">
            <span className="block font-menu text-xl font-bold tracking-tight">Foreman</span>
            <span className="block font-mono text-sm break-all text-muted-foreground">{versionLabel(signed.meta.version, version.build)}</span>
          </span>
          <ChevronRightIcon aria-hidden className="ml-auto size-5 shrink-0 text-muted-foreground group-open:rotate-90" />
        </summary>
        <div className="mt-2 pl-13 text-sm text-muted-foreground">
          <p>{version.installed === "published" ? "Installed from published images." : "Built from a clone."}
            {version.built_at && <> Built {time(version.built_at)}.</>}</p>
          {last?.ok && <p>Updated to {build(last.to)} · {time(last.at)}</p>}
        </div>
      </details>
      <SettingRows>
        <Status version={version} signed={signed} updating={updating} />
        {!updating && newer && <Changes newer={newer} />}
        {!updating && <Update version={version} signed={signed} problem={problem} onRefused={read.reload} />}
      </SettingRows>
      <SettingGroup title={<span className="font-menu text-base font-bold">Automatic updates</span>}
                    className="[&_[data-slot=setting-row]]:py-3 [&_label]:font-menu [&_label]:font-semibold">
        <SavedSwitch label="Check for updates" disabled={updating || automatic}
                     hint={automatic ? "Every 15 minutes. Turn off automatic installs to stop checks."
                       : check.enabled ? "Every 15 minutes. No details about this install are sent."
                       : "Use the pulse button to check manually."}
                     value={check.enabled}
                     onSave={(enabled) => asOwner(signed, async () => sawVersion(await api.setVersionCheck(enabled)))} />
        <SavedSwitch label="Install automatically" disabled={updating || (!automatic && (!supported || !check.enabled))}
                     hint={!supported ? (newer ? "Automatic installs are unavailable on this factory." : update.why_not) : !check.enabled ? "Turn on automatic checks to use this setting."
                       : "Install new versions when no sessions are working. Foreman restarts for about a minute."}
                     value={automatic}
                     onSave={(enabled) => asOwner(signed, async () => {
                       await api.saveSettings({ version_auto_update: enabled });
                       sawVersion(await api.version());
                     })} />
      </SettingGroup>
    </div>
  );
}

function Status({ version, signed, updating }: { version: Version; signed: Signed; updating: boolean }) {
  const look = useRequest();
  const { check, newer } = version;
  const failed = check.ok === false;
  return (
    <div className="space-y-2 px-3.5 py-3">
      {updating ? (
        <div role="status">
          <p className="flex items-center gap-2 font-semibold"><StatusDot tone="default" />Updating…</p>
          <p className={quiet}>Foreman is restarting. This page will reload when the new version is running.</p>
        </div>
      ) : (
        <div className="flex items-center justify-between gap-2">
          <div className="min-w-0 space-y-1">
            <p role="status" className="flex items-center gap-2 font-menu text-lg font-bold">
              {failed ? <StatusDot tone="destructive" /> : newer ? <CircleArrowUpIcon aria-hidden className="size-5 text-info" />
                : check.ok ? <CircleCheckIcon aria-hidden className="size-5 text-ok" /> : <StatusDot hollow />}
              {failed ? "Update check failed" : newer ? "Update available" : check.ok ? "Up to date" : "Not checked yet"}
            </p>
            <p className="text-sm break-words text-muted-foreground">
              {dotted(newer && <>{failed ? "Last known build" : "Build"} {build(newer.build)}</>,
                check.at && <>{failed ? "Tried" : "Checked"} {time(check.at)}</>)}
            </p>
          </div>
          <RowButton action="check" label="Check for updates" busy={look.busy} className="border border-border text-foreground"
                     onClick={() => look.run(() => asOwner(signed, async () => sawVersion(await api.lookForNewer())))} />
        </div>
      )}
      {!updating && failed && (
        <div className="text-sm break-words">
          <p className="text-destructive">{coded(check.message)}</p>
          {check.successful_at && <p className={quiet}>Last successful check {time(check.successful_at)}</p>}
        </div>
      )}
      {look.error && <Alert variant="destructive">{look.error}</Alert>}
    </div>
  );
}

function Changes({ newer }: { newer: NewerVersion }) {
  const listed = newer.changes.slice(0, LISTED);
  if (listed.length === 0) return null;
  const count = newer.behind ?? newer.changes.length;
  return (
    <details className="px-3.5 text-sm">
      <summary className="flex min-h-12 cursor-pointer items-center font-menu text-base font-medium sm:min-h-9">
        What’s new
        <span className="ml-auto font-normal text-muted-foreground">{count}{newer.more && "+"} {count === 1 ? "change" : "changes"}</span>
      </summary>
      {newer.built_at && <p className={quiet}>Built {time(newer.built_at)}</p>}
      <ul role="list" aria-label="Changes in the newer version" className="list-disc space-y-1 pt-1 pb-3 pl-5 break-words">
        {listed.map((change, n) => <li key={n}>{change.subject}</li>)}
      </ul>
      {newer.more ? <p className="pb-3 text-muted-foreground">There are more changes than can be listed here.</p>
        : count > listed.length && <p className="pb-3 text-muted-foreground">and {count - listed.length} more</p>}
    </details>
  );
}

function Update({ version, signed, problem, onRefused }: {
  version: Version; signed: Signed; problem: string | null; onRefused: () => void;
}) {
  const update = useRequest();
  const { newer, update: { can, why_not: whyNot, working_sessions: working, last, automatic } } = version;
  const sessions = working === 1 ? "1 session is working" : `${working} sessions are working`;
  const cutOff = working === 0 ? "" : ` ${sessions}. The restart will interrupt active turns and retry each once.`;
  const failed = last && !last.ok;
  const pending = can && automatic && version.check.ok && !(failed && last.to === newer?.build);
  if (!newer && !problem && !failed && !update.error) return null;
  return (
    <div className="space-y-2 px-3.5 py-3 text-sm break-words">
      {problem && problem !== last?.message && <p role="alert" className="text-destructive">{coded(problem)}</p>}
      {failed && (
        <p className="text-destructive">{coded(last.message || "The last update failed.")} · {time(last.at)}</p>
      )}
      {newer && (
        <div className="flex flex-col justify-between gap-3 sm:flex-row sm:items-center">
          <p className={quiet}>
            {!can ? coded(whyNot) : pending ? (working
              ? `Waiting for ${working} working ${working === 1 ? "session" : "sessions"} to finish before installing automatically.`
              : "Foreman will install this update automatically.")
              : working ? `${sessions}. Updating now will interrupt ${working === 1 ? "it" : "them"}.`
              : "Foreman will restart for about a minute."}
          </p>
          <Confirm trigger={<Button size="lg" disabled={!can}>{pending ? "Update now" : "Update"}</Button>} calm
                   title={`Update to ${newer.build}?`}
                   description={"Foreman will restart for about a minute." + cutOff
                     + " Foreman copies the store first. If the new version does not start, Foreman restores the previous version."}
                   yes="Update now" yesBusy="Starting…" no="Not now" request={update}
                   onConfirm={() => asOwner(signed, async () => {
                     try {
                       updateStarted((await api.update()).version);
                     } catch (e) {
                       onRefused();
                       throw e;
                     }
                   })} />
        </div>
      )}
      {update.error && <Alert variant="destructive">{update.error}</Alert>}
    </div>
  );
}
