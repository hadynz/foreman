/* Version: the group of rows on Setup's About page that says which version of the factory is running and whether a
   newer one exists, and holds the button that updates to it.

   An update stops the factory for about a minute, so the button asks first, saying what will happen. While it runs
   the row says so, and the page loads again by itself once the newer version answers (`lib/version`). If the
   factory comes back on the version it had, the row says why in the Engine's own sentence. */
import { api, type NewerVersion, type Version } from "../lib/api";
import { useLoaded } from "../lib/use-loaded";
import { useRequest } from "../lib/use-request";
import { when } from "../lib/utils";
import { readVersion, sawVersion, updateStarted, useVersion, versionLabel } from "../lib/version";
import { coded } from "./code";
import { Confirm } from "./confirm";
import { SavedSwitch, SettingGroup, SettingRow } from "./setting-row";
import { asOwner, type Signed } from "./shell";
import { Alert } from "./ui/alert";
import { Button } from "./ui/button";
import { RowButton } from "./ui/row-button";
import { dotted, SectionHeader, StatusDot } from "./ui/list";

const LISTED = 10;   // how many of a newer version's changes are listed

const quiet = "text-sm text-muted-foreground";
const headline = "flex items-center gap-1.5 font-medium";
const build = (name: string) => <span className="font-mono">{name}</span>;
const time = (at: string) => <time dateTime={at}>{when(at)}</time>;

export function VersionGroup({ signed }: { signed: Signed }) {
  const read = useLoaded(readVersion, signed.onSignedOut);
  const { version, updating, problem } = useVersion();

  if (!version) {
    return (
      <section className="max-w-160">
        <SectionHeader title="Version" />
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
  return (
    <SettingGroup title="Version">
      <Running version={version} release={signed.meta.version} />
      <Newer version={version} signed={signed} updating={updating} />
      <Update version={version} signed={signed} updating={updating} problem={problem} onRefused={read.reload} />
      <SavedSwitch label="Check automatically for updates" disabled={updating}
                   hint="Every 15 minutes, the factory checks for updates without sending any details about this install."
                   value={version.check.enabled}
                   onSave={(enabled) => asOwner(signed, async () => sawVersion(await api.setVersionCheck(enabled)))} />
    </SettingGroup>
  );
}

/** The version that is running: its build, when it was built, and how it got here. */
function Running({ version, release }: { version: Version; release: string }) {
  const { built_at: built } = version;
  return (
    <SettingRow label="This factory"
                hint={version.installed === "published"
                  ? <>Installed from published images.{built && <> Built {time(built)}.</>}</>
                  : <>Built from a clone{built && <>, {time(built)}</>}.</>}>
      {build(versionLabel(release, version.build))}
    </SettingRow>
  );
}

/** Whether a newer version exists: what the last look found and when it was, the newer version's changes by their
    subjects, and a button to look now. If the factory could not look, the Engine's sentence says why. */
function Newer({ version, signed, updating }: { version: Version; signed: Signed; updating: boolean }) {
  const look = useRequest();
  const { check, newer } = version;
  const failed = check.ok === false;
  const looked = check.at && time(check.at);
  // How many changes it is ahead by: the Engine's count, or the length of a list that was not cut short.
  const ahead = newer && (newer.behind ?? (newer.more ? null : newer.changes.length));

  return (
    <SettingRow label="Newer version" wide error={look.error}
                hint="Whether a version newer than the one running has been published.">
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0 text-sm">
          <p className={headline}>
            <StatusDot tone={failed ? "destructive" : newer ? "default" : check.ok ? "success" : "secondary"}
                       hollow={!newer && check.ok === null} />
            {failed ? "Update check failed" : newer ? "A newer version is available" : check.ok ? "Up to date" : "Not checked yet"}
          </p>
          {failed && check.successful_at && (
            <p className="text-muted-foreground">Last successful check {time(check.successful_at)}</p>
          )}
          {newer && (
            <>
              <p className="break-words text-muted-foreground">
                {dotted(build(newer.build), newer.built_at && <>built {time(newer.built_at)}</>,
                  ahead ? (ahead === 1 ? "1 change" : `${ahead} changes`) : null)}
              </p>
              <Changes newer={newer} />
            </>
          )}
          {failed ? (check.message || looked) && (
            <p className="break-words text-destructive">
              {coded(check.message)}
              {looked && <span className="text-muted-foreground">{check.message && " · "}{looked}</span>}
            </p>
          ) : looked ? (
            <p className="text-muted-foreground">Last checked {looked}</p>
          ) : !newer && (
            <p className="text-muted-foreground">
              {check.enabled ? "The factory checks every 15 minutes." : "Automatic checks are off. You can still check manually."}
            </p>
          )}
        </div>
        <RowButton action="check" label="Check for updates" busy={look.busy} disabled={updating}
                   onClick={() => look.run(() => asOwner(signed, async () => sawVersion(await api.lookForNewer())))} />
      </div>
    </SettingRow>
  );
}

/** The newer version's changes by their subjects: the first few, then how many more there are. */
function Changes({ newer }: { newer: NewerVersion }) {
  const listed = newer.changes.slice(0, LISTED);
  if (listed.length === 0) return null;
  const rest = (newer.behind ?? newer.changes.length) - listed.length;
  return (
    <>
      <ul role="list" aria-label="Changes in the newer version" className="mt-1 list-disc pl-5 break-words">
        {listed.map((change, n) => <li key={n}>{change.subject}</li>)}
      </ul>
      {newer.more ? <p className="mb-1 pl-5 text-muted-foreground">There are more changes than can be listed here.</p>
        : rest > 0 ? <p className="mb-1 pl-5 text-muted-foreground">and {rest} more</p>
        : null}
    </>
  );
}

/** The button that updates the factory, which asks first, and how the last update went. While the factory cannot
    update itself the button is off and the Engine's sentence says why. */
function Update({ version, signed, updating, problem, onRefused }: {
  version: Version; signed: Signed; updating: boolean; problem: string | null; onRefused: () => void;
}) {
  const update = useRequest();
  const { newer, update: { can, why_not: whyNot, running, working_sessions: working, last } } = version;
  const cutOff = working <= 0 ? ""
    : working === 1 ? " 1 session is working. Its turn will be cut off and picked up again once."
    : ` ${working} sessions are working. Their turns will be cut off and picked up again once.`;

  return (
    <SettingRow label="Update" wide error={update.error}
                hint="Stops the factory for about a minute and starts the newer version.">
      <div className="flex flex-col items-start justify-between gap-3 sm:flex-row">
        <div className="min-w-0 text-sm">
          {updating ? (
            <div role="status">
              <p className={headline}><StatusDot tone="default" />Updating…</p>
              <p className="text-muted-foreground">
                The factory is restarting. This page loads again by itself when the newer version is running.
              </p>
            </div>
          ) : (
            <>
              {!can ? (
                <p className="break-words text-muted-foreground">{coded(whyNot || "This factory cannot update itself.")}</p>
              ) : newer ? (
                <p className={headline}><StatusDot tone="default" /><span>Ready to update to {build(newer.build)}</span></p>
              ) : (
                <p className={headline}><StatusDot hollow />Nothing to update to</p>
              )}
              {problem && <p role="alert" className="break-words text-destructive">{coded(problem)}</p>}
              {last && (last.ok ? (
                <p className="break-words text-muted-foreground">Updated to {build(last.to)} · {time(last.at)}</p>
              ) : (
                <p className="break-words text-destructive">
                  {coded(last.message || "The last update failed.")}
                  <span className="text-muted-foreground"> · {time(last.at)}</span>
                </p>
              ))}
            </>
          )}
        </div>
        <Confirm trigger="Update" size="sm" calm disabled={!can || running || updating}
                 title={newer ? `Update to version ${newer.build}?` : "Update this factory?"}
                 description={"The factory stops for about a minute. The store is copied first. If the newer version "
                   + `does not start, the factory goes back to this one by itself.${cutOff}`}
                 yes="Update now" yesBusy="Starting…" no="Not now" request={update}
                 onConfirm={() => asOwner(signed, async () => {
                   try {
                     updateStarted((await api.update()).version);
                   } catch (e) {
                     onRefused(); // what the Engine refused over may be news, such as an update that is running already
                     throw e;
                   }
                 })} />
      </div>
    </SettingRow>
  );
}
