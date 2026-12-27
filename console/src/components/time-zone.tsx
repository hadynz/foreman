/* The factory's clock: the time zone its days, and the hours of its daily work, are counted in. The owner chooses it
   under Setup, General; until they do, it is the server's own clock, which is often UTC. Each row that sets an hour
   of the day says which clock it is on, and links to where it is chosen. */
import * as React from "react";
import { Link } from "../lib/router";
import { Button } from "./ui/button";
import { SavedSelect, SettingRow } from "./setting-row";
import { type Signed } from "./shell";

const SERVER = "server"; // the choice that means no zone of its own: the server's clock
export const SETUP_TIME_ZONE = "/setup/general";

/** The zone this device is set to, such as "Pacific/Auckland"; empty when the browser does not say. */
export function deviceZone() {
  try {
    return Intl.DateTimeFormat().resolvedOptions().timeZone ?? "";
  } catch {
    return "";
  }
}

/** A zone's distance from UTC now, such as "+13:00"; empty when the browser cannot say. */
function offset(zone: string) {
  try {
    const part = new Intl.DateTimeFormat("en-GB", { timeZone: zone, timeZoneName: "longOffset" })
      .formatToParts(new Date()).find((p) => p.type === "timeZoneName")?.value ?? "";
    return part === "GMT" ? "+00:00" : part.replace("GMT", "");
  } catch {
    return "";
  }
}

let zones: { value: string; label: string; note?: string }[] | null = null;
/** Every zone the browser knows, by name, with its distance from UTC now. Worked out once. */
function zoneOptions() {
  if (!zones) {
    const names = typeof Intl.supportedValuesOf === "function" ? Intl.supportedValuesOf("timeZone") : [];
    zones = [...new Set(["UTC", ...names])].map((name) => ({ value: name, label: name, note: offset(name) }));
  }
  return zones;
}

/** What an hour row says about its clock: the zone, and where to change it. */
export function OnTheClock({ signed }: { signed: Signed }) {
  return (
    <>
      On the factory's clock, {signed.meta.timezone}.{" "}
      <Link to={SETUP_TIME_ZONE} className="underline">Change the time zone</Link>
    </>
  );
}

/** The time zone row of Setup, General, and, when this device is in another zone, a row offering it. */
export function TimeZoneRows({ value, save }: { value: string | null; save: (zone: string | null) => Promise<unknown> }) {
  const device = deviceZone();
  const options = [{ value: SERVER, label: "The server's clock", note: "Often UTC" }, ...zoneOptions()];
  if (value && !options.some((option) => option.value === value)) options.push({ value, label: value });
  return (
    <>
      <SavedSelect label="Time zone" search="time zones" drop options={options} value={value ?? SERVER}
                   hint={"The hours of the daily review and the daily cleanup are on this clock, and so are the days "
                     + "in Activity. Changing it keeps them at the same moment, said in the new zone."}
                   onSave={(zone) => save(zone === SERVER ? null : zone)} />
      {device && device !== value && <UseThisDevice device={device} save={save} />}
    </>
  );
}

/** Choose this device's zone in one press. A refusal shows on the row in the Engine's words. */
function UseThisDevice({ device, save }: { device: string; save: (zone: string) => Promise<unknown> }) {
  const [busy, setBusy] = React.useState(false);
  const [error, setError] = React.useState<string | null>(null);
  const use = async () => {
    setBusy(true);
    setError(null);
    try {
      await save(device);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };
  const distance = offset(device);
  return (
    <SettingRow label="This device's time zone" hint={distance ? `${device} (${distance})` : device} error={error}>
      <Button variant="outline" size="sm" busy={busy} onClick={() => void use()}>Use it</Button>
    </SettingRow>
  );
}
