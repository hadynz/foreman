import * as React from "react";
import { api, type BuiltInModule } from "../lib/api";
import { installed, type ConsoleModule } from "../lib/modules";
import { Link } from "../lib/router";
import { useLoaded } from "../lib/use-loaded";
import { coded } from "../components/code";
import { Loaded } from "../components/loaded";
import { SavedSwitch, SettingGroup, SettingRow } from "../components/setting-row";
import { EmbeddedSetup, FormDialog, SavesItself, settingSaver, Setup } from "../components/setup";
import { asOwner, type Signed } from "../components/shell";
import { Button } from "../components/ui/button";
import { RowButton } from "../components/ui/row-button";
import { ResponsiveDialogBody, ResponsiveDialogFooter } from "../components/ui/responsive-dialog";
import { Providers } from "./accounts";

const categories = ["Agent providers", "Code and tickets", "Execution and evidence",
  "Discovery and improvement", "Notifications", "Other"] as const;

function category(item: BuiltInModule) {
  if (item.provides.includes("agent")) return "Agent providers";
  if (item.provides.some((role) => role === "code_host" || role === "ticket_source")) return "Code and tickets";
  if (item.provides.includes("channel")) return "Notifications";
  return installed.find((module) => module.name === item.name)?.category ?? "Other";
}

/** Reuse the same settings, validations and live updates as the standalone screens. */
function ModuleLimits({ module: { TimeLimit, Limits }, signed }: { module: ConsoleModule; signed: Signed }) {
  const answer = useLoaded(api.settings, signed.onSignedOut, ["settings"]);
  const save = settingSaver(signed, answer.reload);
  return (
    <Loaded from={answer}>
      {({ settings }) => (
        <>
          {TimeLimit && <SettingGroup title="Time"><TimeLimit settings={settings} save={save} /></SettingGroup>}
          {Limits && <Limits settings={settings} save={save} />}
          <SavesItself typed />
        </>
      )}
    </Loaded>
  );
}

/** Return a description of the UI. Only the open dialog mounts it or reads its data. */
function configuration(item: BuiltInModule, signed: Signed) {
  if (!item.enabled) return null;
  if (item.provides.includes("agent")) {
    const field = signed.meta.screens.accounts.fields.find((field) => field.name === "agent");
    return field?.options?.some((option) => option.value === item.name)
      ? <Providers signed={signed} provider={item.name} /> : null;
  }
  const module = installed.find((m) => m.name === item.name);
  if (!module || !signed.meta.modules[item.name]) return null;
  const Screen = module.Configure ?? module.setup?.Screen;
  const limits = module.TimeLimit || module.Limits;
  if (!Screen && !limits) return null;
  return (
    <>
      {limits && <ModuleLimits module={module} signed={signed} />}
      {Screen && <Screen signed={signed} />}
    </>
  );
}

/** How many things are set up inside a module, beside its cog. Nothing set up shows no number. */
function SetUp({ count, of }: { count: number; of: string }) {
  const what = count === 1 ? of.replace(/s$/, "") : of;
  return (
    <span title={`${count} ${what}`} className="px-0.5 text-xs text-muted-foreground tabular-nums">
      {count}<span className="sr-only"> {what}</span>
    </span>
  );
}

const TOPICS = ["modules", "readiness", "sessions", "builds", "machines", "accounts", "connections"] as const;

export function Modules({ signed }: { signed: Signed }) {
  const list = useLoaded(api.modules, signed.onSignedOut, TOPICS);
  const [selected, select] = React.useState<string | null>(null);
  const rows = (list.data?.modules ?? []).map((item) => ({
    item, group: category(item), settings: configuration(item, signed),
  }));
  const current = rows.find(({ item, settings }) => item.name === selected && settings);
  const open = Boolean(current);
  // A toggle from another Console closes the dialog and leaves it closed if re-enabled.
  React.useEffect(() => {
    if (selected && !open) select(null);
  }, [selected, open]);
  // What was set up inside the dialog is counted again as it closes: not everything in one sends a hint.
  function close() {
    select(null);
    list.reload();
  }
  return (
    <Setup page="Modules" lead="Use the cog to configure a module. Turning a module off hides its screens and keeps its data.">
      <Loaded from={list}>
        {() => categories.map((group) => {
          const members = rows.filter((row) => row.group === group);
          if (!members.length) return null;
          return (
            <SettingGroup key={group} title={group}>
              {members.map(({ item, settings }) => {
                const action = settings && (
                  <>
                    {item.count ? <SetUp count={item.count} of={item.counted} /> : null}
                    <RowButton action="configure" label={"Configure " + item.label} onClick={() => select(item.name)} />
                  </>
                );
                const hint = (
                  <>
                    <p>{coded(item.description)}</p>
                    {item.needs.map((need) => <p key={need} className="mt-1">{coded(need)}</p>)}
                    {!item.permanent && item.locked && <p className="mt-1">{coded(item.locked)}</p>}
                  </>
                );
                if (item.permanent) return (
                  <SettingRow key={item.name} label={item.label} hint={hint}>
                    {action}<span className="whitespace-nowrap">Built in</span>
                  </SettingRow>
                );
                return (
                  <SavedSwitch key={item.name} label={item.label} hint={hint} action={action}
                               value={item.enabled} disabled={Boolean(item.locked)}
                               onSave={(enabled) => asOwner(signed, async () => {
                                 await api.setModule(item.name, enabled);
                                 signed.onModuleChanged(item.name, enabled);
                                 list.reload();
                               })} />
                );
              })}
            </SettingGroup>
          );
        })}
      </Loaded>
      <SavesItself />
      <FormDialog open={open} title={current?.item.label ?? "Module settings"} wide
                  onOpenChange={(open) => { if (!open) close(); }}>
        <ResponsiveDialogBody className="space-y-4">
          <EmbeddedSetup value>{current?.settings}</EmbeddedSetup>
        </ResponsiveDialogBody>
        <ResponsiveDialogFooter>
          <Button variant="outline" size="lg" onClick={close}>Close</Button>
        </ResponsiveDialogFooter>
      </FormDialog>
    </Setup>
  );
}

export function ModuleOff() {
  return (
    <div className="space-y-2">
      <h1 className="text-lg font-semibold">This module is off.</h1>
      <Link to="/setup/modules" className="text-primary underline">Go to Modules</Link>
    </div>
  );
}
