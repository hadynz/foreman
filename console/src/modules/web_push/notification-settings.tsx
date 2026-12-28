/* Notifications, in Setup: whether this device is told, which kinds of notification are pushed at all, and the
   devices that are told. Each row saves itself. The notifications themselves are a page of their own
   (`pages/notifications`). */
import * as React from "react";
import { api, type PushDevice, type SettingsAnswer } from "../../lib/api";
import { Link } from "../../lib/router";
import { useLoaded } from "../../lib/use-loaded";
import { useRequest } from "../../lib/use-request";
import { when } from "../../lib/utils";
import { Loaded } from "../../components/loaded";
import { SavedSwitch, SettingGroup, SettingRow } from "../../components/setting-row";
import { Remove, SavesItself, Setup } from "../../components/setup";
import { asOwner, type Signed } from "../../components/shell";
import { Button } from "../../components/ui/button";
import { Switch } from "../../components/ui/switch";

const TOPICS = ["settings"] as const;

export function NotificationSettings({ signed }: { signed: Signed }) {
  const answer = useLoaded(api.settings, signed.onSignedOut, TOPICS);
  return (
    <Setup page="Notifications"
           lead={(
             <>
               What the factory tells you, and where. Everything it has told you is listed under{" "}
               <Link to="/notifications" className="text-primary underline">Notifications</Link>, whatever is
               switched off here.
             </>
           )}>
      <Loaded from={answer}>{(data) => <Telling data={data} signed={signed} onSaved={answer.reload} />}</Loaded>
    </Setup>
  );
}

/* What each kind of notification is about, as the row for it says under its name. A kind this Console does not
   know yet gets the last line. */
const ABOUT: Record<string, string> = {
  question: "Its session waits until you answer.",
  choice: "The work carries on without it.",
  approval: "The change merges only once you approve it.",
  stopped: "The ticket waits until you start it again.",
  merged: "The ticket is done.",
  limit: "The factory holds the account until the limit resets, and uses another meanwhile.",
  after_merge: "The factory watches what runs on the main branch after a merge. It never starts, stops or repeats any of it.",
  review: "Its findings and the tickets it suggests are on the Run review page.",
  image: "Its sessions keep the last image that built, or the workbench. You are told once for each version of a setup script that fails.",
};
const ABOUT_ANY = "Pushed to your devices when it happens.";

/** Whether this browser can take pushed messages at all. */
const canPush = () =>
  window.isSecureContext && "serviceWorker" in navigator && "PushManager" in window && "Notification" in window;

/** A name for this browser, to tell devices apart. */
function browserName() {
  const ua = navigator.userAgent;
  const name = /Edg\//.test(ua) ? "Edge" : /OPR\//.test(ua) ? "Opera" : /Firefox\//.test(ua) ? "Firefox"
    : /Chrome\//.test(ua) ? "Chrome" : /Safari\//.test(ua) ? "Safari" : "Browser";
  const os = /iPhone|iPad/.test(ua) ? "iPhone" : /Android/.test(ua) ? "Android" : /Mac/.test(ua) ? "Mac"
    : /Windows/.test(ua) ? "Windows" : /Linux/.test(ua) ? "Linux" : "";
  return os ? `${name} on ${os}` : name;
}

/** The key the Engine gives, as the bytes the browser wants. */
function keyBytes(key: string) {
  const base64 = (key + "=".repeat((4 - (key.length % 4)) % 4)).replace(/-/g, "+").replace(/_/g, "/");
  const raw = atob(base64);
  return Uint8Array.from(raw, (c) => c.charCodeAt(0));
}

function Telling({ data, signed, onSaved }: { data: SettingsAnswer; signed: Signed; onSaved: () => void }) {
  const devices = useLoaded(api.pushDevices, signed.onSignedOut, TOPICS);
  const [endpoint, setEndpoint] = React.useState<string | null>(null); // this browser's subscription, if it has one
  const supported = canPush();

  React.useEffect(() => {
    if (!supported) return;
    navigator.serviceWorker.getRegistration("/sw.js")
      .then((reg) => reg?.pushManager.getSubscription())
      .then((sub) => setEndpoint(sub?.endpoint ?? null))
      .catch(() => setEndpoint(null));
  }, [supported]);

  const on = endpoint !== null && (devices.data?.devices ?? []).some((d) => d.endpoint === endpoint);

  async function turnOn() {
    const key = (await api.pushKey()).key;
    if ((await Notification.requestPermission()) !== "granted") {
      throw new Error("This browser did not allow notifications. Allow them in its settings, then try again.");
    }
    const reg = await navigator.serviceWorker.register("/sw.js");
    await navigator.serviceWorker.ready;
    const sub = (await reg.pushManager.getSubscription())
      ?? await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: keyBytes(key) });
    await api.addPushDevice(sub.toJSON(), browserName());
    setEndpoint(sub.endpoint);
    devices.reload();
  }

  async function turnOff() {
    const reg = await navigator.serviceWorker.getRegistration("/sw.js");
    const sub = await reg?.pushManager.getSubscription();
    if (sub) {
      await api.removePushDevice(sub.endpoint);
      await sub.unsubscribe();
    }
    setEndpoint(null);
    devices.reload();
  }

  /* The kinds that are switched off are saved as one list. Two rows changed one straight after the other must not
     each start from the list as the page last read it, so the changes go one at a time, each from the list the
     Engine answered the one before with. */
  const muted = React.useRef(data.settings.muted_kinds);
  const waiting = React.useRef(0);
  const line = React.useRef<Promise<unknown>>(Promise.resolve());
  React.useEffect(() => {
    if (waiting.current === 0) muted.current = data.settings.muted_kinds;
  }, [data.settings.muted_kinds]);
  function tell(kind: string, on: boolean) {
    waiting.current += 1;
    const mine = line.current.catch(() => undefined).then(() => asOwner(signed, async () => {
      const rest = muted.current.filter((k) => k !== kind);
      muted.current = (await api.saveSettings({ muted_kinds: on ? rest : [...rest, kind] })).settings.muted_kinds;
      onSaved();
    })).finally(() => { waiting.current -= 1; });
    line.current = mine;
    return mine;
  }

  return (
    <>
      <SettingGroup title="This device">
        {supported ? (
          <SavedSwitch label="Tell me on this device"
                       hint={`Pushes the factory's notifications to this browser. ${on ? "On" : "Off"} for this browser now.`}
                       value={on} onSave={(next) => asOwner(signed, next ? turnOn : turnOff)} />
        ) : (
          <SettingRow label="Tell me on this device" hint="This needs the Console to be opened over https.">
            <Switch checked={false} disabled aria-label="Tell me on this device" />
          </SettingRow>
        )}
      </SettingGroup>
      <SettingGroup title="Tell me about">
        {data.kinds.filter((k) => k.kind !== "review" || signed.meta.modules.reviews).map((k) => (
          <SavedSwitch key={k.kind} label={k.label} hint={ABOUT[k.kind] ?? ABOUT_ANY}
                       value={!data.settings.muted_kinds.includes(k.kind)}
                       onSave={(next) => tell(k.kind, next)} />
        ))}
      </SettingGroup>
      <Loaded from={devices}>
        {({ devices: list }) => (
          <SettingGroup title="Devices" count={list.length} of="devices">
            {list.length === 0 ? (
              <p className="px-3 py-2 text-sm text-muted-foreground">No device is told yet.</p>
            ) : <TestRow count={list.length} signed={signed} onSent={devices.reload} />}
            {list.map((device) => (
              <Device key={device.id} device={device} here={device.endpoint === endpoint} signed={signed}
                      onRemoved={async () => {
                        if (device.endpoint === endpoint) {
                          const reg = await navigator.serviceWorker.getRegistration("/sw.js");
                          await (await reg?.pushManager.getSubscription())?.unsubscribe();
                          setEndpoint(null);
                        }
                        devices.reload();
                      }} />
            ))}
          </SettingGroup>
        )}
      </Loaded>
      <SavesItself />
    </>
  );
}

/** One device that is told, with Remove. `here`: it is the browser the page is open in. */
function Device({ device, here, signed, onRemoved }: {
  device: PushDevice; here: boolean; signed: Signed; onRemoved: () => Promise<void>;
}) {
  const remove = useRequest();
  return (
    <SettingRow label={<>{device.label}{here && " (this device)"}</>} error={remove.error}
                hint={<>Added <time dateTime={device.created_at}>{when(device.created_at)}</time></>}>
      <Remove what={device.label + (here ? " (this device)" : "")} request={remove} onRemove={() => asOwner(signed, async () => {
        await api.removePushDevice(device.endpoint);
        await onRemoved();
      })} />
    </SettingRow>
  );
}

/** What a test push came to, in words. */
function testResult({ sent, failed, expired }: { sent: number; failed: number; expired: number }) {
  const plural = (n: number) => `${n} ${n === 1 ? "device" : "devices"}`;
  const parts = [sent && `Sent to ${plural(sent)}.`, failed && `${plural(failed)} did not take it.`,
    expired && `${plural(expired)} no longer exist${expired === 1 ? "s" : ""} and ${expired === 1 ? "was" : "were"} removed.`];
  return parts.filter(Boolean).join(" ") || "Nothing was sent.";
}

/** Send a test notification to every device, to see that one arrives. */
function TestRow({ count, signed, onSent }: { count: number; signed: Signed; onSent: () => void }) {
  const test = useRequest();
  const [result, setResult] = React.useState<string | null>(null);
  return (
    <SettingRow label="Send a test notification" error={test.error}
                hint={result ?? `Pushes a test message to ${count === 1 ? "the device" : `all ${count} devices`} below.`}>
      <Button variant="outline" busy={test.busy} aria-label="Send a test notification"
              onClick={() => test.run(() => asOwner(signed, async () => {
                setResult(testResult(await api.testPush()));
                onSent();
              }))}>
        Send test
      </Button>
    </SettingRow>
  );
}
