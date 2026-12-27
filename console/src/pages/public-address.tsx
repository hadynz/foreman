/* The public address, a page of Setup: an https address the owner brings and points at one path of the factory, so
   that GitHub can say when something changes and the factory need not ask as often. It belongs to the whole
   factory, not to one connection. The factory makes no tunnel, and the Console is never served there. Three checks
   say whether it works: the address leads to this factory, GitHub gets through, and notifications are arriving.
   Every sentence about a check, a delivery or a refusal is the Engine's own, shown as written. */
import * as React from "react";
import { CheckIcon, CircleCheckIcon, CircleDashedIcon, CircleXIcon, CopyIcon } from "lucide-react";
import { api, type AddressCheck, type Delivery, type NotifyingConnection, type PublicAddress } from "../lib/api";
import { useLoaded } from "../lib/use-loaded";
import { useRequest } from "../lib/use-request";
import { cn, when } from "../lib/utils";
import { Code, coded } from "../components/code";
import { Confirm } from "../components/confirm";
import { Loaded } from "../components/loaded";
import { SavedText, SettingGroup, SettingRow } from "../components/setting-row";
import { Setup } from "../components/setup";
import { asOwner, type Signed } from "../components/shell";
import { Alert } from "../components/ui/alert";
import { type Tone } from "../components/ui/badge";
import { Button } from "../components/ui/button";
import { RowButton } from "../components/ui/row-button";
import { dotted, List, ListRow, SectionHeader, StateWord } from "../components/ui/list";

const TOPICS = ["connections", "settings"] as const; // what the Engine hints at when any of this changes
const FIRST = 5; // how many deliveries are listed before "Show all"
const link = "text-primary underline";
const web = (url: string | null | undefined) => (url && /^https?:\/\//.test(url) ? url : null);

export function PublicAddressPage({ signed }: { signed: Signed }) {
  const view = useLoaded(api.publicAddress, signed.onSignedOut, TOPICS);
  return (
    <Setup page="Public address"
           lead={(
             <>
               Optional. Without one, the factory asks GitHub for changes on a timer and everything works, only a
               little slower. With one, GitHub tells the factory the moment something changes.
             </>
           )}>
      <Loaded from={view}>{(data) => <Address data={data} signed={signed} onChanged={view.reload} />}</Loaded>
    </Setup>
  );
}

function Address({ data, signed, onChanged }: { data: PublicAddress; signed: Signed; onChanged: () => void }) {
  const check = useRequest();
  const clear = useRequest();
  return (
    <>
      <div className="space-y-1.5">
        <SettingGroup title="Address">
          <SavedText label="Public address" wide required value={data.address ?? ""} inputMode="url" autoComplete="off"
                     autoCapitalize="none" autoCorrect="off" spellCheck={false}
                     placeholder="https://factory.example.com" saving="Saving and checking…"
                     hint={`The https address alone: the factory adds \`${data.path}\` itself. It is saved when you leave `
                       + "the field or press Enter, and then checked, which can take ten seconds."}
                     onSave={(address) => asOwner(signed, async () => {
                       await api.savePublicAddress(address);
                       onChanged();
                     })} />
          {data.public_url && <PointAt url={data.public_url} />}
          {data.address && (
            <SettingRow label="Clear the address" error={clear.error}
                        hint="The factory goes back to asking on a timer.">
              <Confirm trigger="Clear" title="Clear the public address?"
                       description={"The factory goes back to asking on a timer. GitHub is not told: it keeps sending to "
                         + "this address until notifications are switched off on the App's settings page on GitHub."}
                       yes="Yes, clear it" yesBusy="Clearing…" no="Keep it" request={clear}
                       onConfirm={() => asOwner(signed, async () => {
                         await api.savePublicAddress(null);
                         onChanged();
                       })} />
            </SettingRow>
          )}
        </SettingGroup>
        <p className="max-w-160 text-sm text-muted-foreground">
          The factory does not make a tunnel. Bring an https address you have already pointed at this factory, such
          as a tunnel or a reverse proxy of your own.{" "}
          <span className="font-medium text-foreground">
            Only one path needs to be public: <Code>{data.path}</Code>
          </span>
          . The Console itself should stay private.
        </p>
      </div>

      <section className="max-w-4xl">
        <SectionHeader title="Checks">
          {data.address && (
            <RowButton action="check" label="Check public address again" className="ml-auto" busy={check.busy}
                       onClick={() => check.run(() => asOwner(signed, async () => {
                         try {
                           await api.checkPublicAddress();
                         } finally {
                           onChanged(); // a refusal changed nothing, but what it is about may have
                         }
                       }))} />
          )}
        </SectionHeader>
        {check.error && <Alert variant="destructive" className="mb-2">{check.error}</Alert>}
        <Checks label="Checks of the public address" checks={[data.check]} />
        {data.address && data.connections.length === 0 && (
          <p className="mt-3 text-sm text-muted-foreground">
            GitHub is not connected yet. Once it is, the checks of what it sends show here.
          </p>
        )}
      </section>

      {data.address && data.connections.map((connection) => (
        <Notifying key={connection.id} connection={connection} signed={signed} onChanged={onChanged} />
      ))}
    </>
  );
}

/** The whole address that has to reach the factory, to copy into the tunnel's or the proxy's own settings. */
function PointAt({ url }: { url: string }) {
  const [copied, setCopied] = React.useState<boolean | null>(null); // null: not tried yet
  async function copy() {
    try {
      await navigator.clipboard.writeText(url);
      setCopied(true);
    } catch {
      setCopied(false); // no clipboard here, such as a Console not opened over https
    }
  }
  return (
    <SettingRow label="What must lead here" wide
                hint="This address, and everything under it, must lead to this factory.">
      <div className="space-y-2">
        <p aria-label="The address to make public"
           className="rounded-md border border-border bg-background px-2.5 py-1.5 font-mono text-xs break-all select-all">
          {url}
        </p>
        <Button variant="outline" onClick={copy}>
          {copied ? <CheckIcon aria-hidden /> : <CopyIcon aria-hidden />}
          {copied ? "Copied" : "Copy the address"}
        </Button>
        {copied === false && (
          <p role="status" className="text-sm text-warn">
            This browser did not allow copying. Select the address and copy it yourself.
          </p>
        )}
      </div>
    </SettingRow>
  );
}

/* How a check stands, as an icon, a colour and a word. */
const STANDS = {
  passed: { Icon: CircleCheckIcon, colour: "text-ok", says: "Passed" },
  failed: { Icon: CircleXIcon, colour: "text-destructive", says: "Failed" },
  unknown: { Icon: CircleDashedIcon, colour: "text-muted-foreground", says: "Not known yet" },
};

function Checks({ label, checks }: { label: string; checks: AddressCheck[] }) {
  return (
    <ul role="list" aria-label={label} className="divide-y divide-border rounded-md border border-border">
      {checks.map((check) => <CheckLine key={check.key} check={check} />)}
    </ul>
  );
}

/** One check on a line of its own: how it stands, its name, the Engine's sentence, and when it was looked at. */
function CheckLine({ check }: { check: AddressCheck }) {
  const { Icon, colour, says } = STANDS[check.ok === true ? "passed" : check.ok === false ? "failed" : "unknown"];
  return (
    <li className="flex gap-2.5 px-3 py-2">
      <Icon className={cn("mt-0.5 size-5 shrink-0 sm:size-4", colour)} aria-hidden />
      <div className="min-w-0">
        <p className="font-medium break-words">{check.title}</p>
        <p className="text-sm break-words">{coded(check.message)}</p>
        <p className="mt-0.5 text-xs text-muted-foreground">
          <span className={cn("font-medium", colour)}>{says}</span>
          {check.at && (
            <>
              {/* The third check's time is when the last notification arrived. */}
              {check.key === "arriving" ? " · last arrived " : " · looked at "}
              <time dateTime={check.at}>{when(check.at)}</time>
            </>
          )}
        </p>
      </div>
    </li>
  );
}

/* The words the owner sees for what GitHub got back. */
const OUTCOMES: Record<Delivery["outcome"], { label: string; tone: Tone }> = {
  delivered: { label: "Delivered", tone: "success" },
  refused: { label: "Refused", tone: "destructive" },
  no_answer: { label: "No answer", tone: "warning" },
};

/** One GitHub connection's side of it: whether its notifications are arriving, its own two checks, what is still to
    be done on GitHub, and what GitHub recorded of its newest deliveries. */
function Notifying({ connection, signed, onChanged }: {
  connection: NotifyingConnection; signed: Signed; onChanged: () => void;
}) {
  const setUp = useRequest();
  const again = useRequest();
  const [all, setAll] = React.useState(false);
  const { events, deliveries } = connection;
  // The first check is the same for every connection, and is said once, above.
  const checks = connection.checks.filter((check) => check.key !== "address");
  const through = connection.checks.find((check) => check.key === "host")?.ok === true;
  const missing = events.read ? events.missing : [];
  const settingsUrl = web(connection.settings_url);
  const eventsUrl = web(connection.events_url);
  const onGitHub = (settingsUrl || eventsUrl) && (
    <p className="flex flex-wrap gap-x-4 gap-y-1">
      {settingsUrl && <a href={settingsUrl} target="_blank" rel="noreferrer" className={link}>Open the App's settings</a>}
      {eventsUrl && <a href={eventsUrl} target="_blank" rel="noreferrer" className={link}>Open its permissions and events</a>}
    </p>
  );
  /** Ask the Engine for something on this connection, then read everything again: a refusal may have changed it too. */
  const ask = (request: ReturnType<typeof useRequest>, work: () => Promise<unknown>) =>
    request.run(() => asOwner(signed, async () => {
      try {
        await work();
      } finally {
        onChanged();
      }
    }));

  return (
    <section aria-label={connection.label} className="max-w-4xl">
      <SectionHeader title={connection.label} />
      <p className={cn("text-sm font-medium", connection.notifying ? "text-ok" : "text-muted-foreground")}>
        {connection.notifying ? "Notifications are arriving" : "Notifications are not arriving"}
        {connection.notified_at && (
          <span className="font-normal text-muted-foreground">
            {" "}· the last one <time dateTime={connection.notified_at}>{when(connection.notified_at)}</time>
          </span>
        )}
      </p>
      <p className="text-sm break-words text-muted-foreground">{coded(connection.pace)}</p>
      {connection.hook_url && (
        <p className="mt-1 text-xs text-muted-foreground">
          Its notifications arrive at <span className="font-mono break-all select-all">{connection.hook_url}</span>
        </p>
      )}

      <div className="mt-2"><Checks label={`Checks of ${connection.label}`} checks={checks} /></div>

      {missing.length > 0 && (
        <Alert variant="warning" role="note" className="mt-3 space-y-1.5">
          <p className="font-semibold">The App is not subscribed to every event the factory uses. Still to choose:</p>
          <ul role="list" className="list-disc pl-5">
            {missing.map((event) => <li key={event}>{events.names[event] ?? event}</li>)}
          </ul>
          <p>
            Events are chosen on the App's settings page on GitHub, and the Active box under Webhook on that page must
            be ticked too. The factory cannot do either for you.
          </p>
          {onGitHub}
        </Alert>
      )}

      {setUp.error && <Alert variant="destructive" className="mt-3">{setUp.error}</Alert>}
      {again.error && <Alert variant="destructive" className="mt-3">{again.error}</Alert>}
      {(connection.can_set_up || connection.can_redeliver) && (
        <div className="mt-3 flex flex-wrap gap-2">
          {connection.can_set_up && (
            <Button variant={through ? "outline" : "default"} busy={setUp.busy} disabled={again.busy}
                    onClick={() => ask(setUp, () => api.setUpNotifications(connection.id))}>
              {setUp.busy ? "Setting up…" : "Set up on GitHub"}
            </Button>
          )}
          {connection.can_redeliver && (
            <Button variant="outline" busy={again.busy} disabled={setUp.busy}
                    onClick={() => ask(again, () => api.redeliver(connection.id))}>
              {again.busy ? "Sending…" : "Send the newest again"}
            </Button>
          )}
        </div>
      )}
      {missing.length === 0 && onGitHub && <div className="mt-3 text-sm">{onGitHub}</div>}

      <h3 className="mt-4 text-sm font-semibold">Recent deliveries</h3>
      <p className="text-xs text-muted-foreground">
        What GitHub sent, and what it got back, as GitHub records it
        {connection.deliveries_read_at && (
          <> (read <time dateTime={connection.deliveries_read_at}>{when(connection.deliveries_read_at)}</time>)</>
        )}
        .{deliveries.some((delivery) => !delivery.since_set) && " The dimmed ones were sent before the address was set."}
      </p>
      {deliveries.length === 0 ? (
        <p className="mt-2 text-sm text-muted-foreground">
          {connection.deliveries_read_at ? "GitHub has recorded none." : "GitHub's record has not been read yet."}
        </p>
      ) : (
        <>
          <List label={`Recent deliveries of ${connection.label}`} className="mt-2">
            {(all ? deliveries : deliveries.slice(0, FIRST)).map((delivery, n) => (
              <DeliveryRow key={delivery.id ?? `n${n}`} delivery={delivery} />
            ))}
          </List>
          {!all && deliveries.length > FIRST && (
            <Button variant="outline" size="sm" className="mt-2" onClick={() => setAll(true)}>Show all {deliveries.length}</Button>
          )}
        </>
      )}
    </section>
  );
}

/** One delivery on a line: the event, what GitHub got back, and when. One from before the address was set is dimmed. */
function DeliveryRow({ delivery }: { delivery: Delivery }) {
  const { label, tone } = OUTCOMES[delivery.outcome] ?? { label: delivery.outcome, tone: "secondary" as Tone };
  return (
    <ListRow tone={tone} wrap className={delivery.since_set ? undefined : "opacity-60"}
             title={<><span className="font-mono">{delivery.event}</span>{delivery.action && <> · {delivery.action}</>}</>}
             sub={dotted(
               coded(delivery.message),
               delivery.status_code !== null && `status ${delivery.status_code}`,
               delivery.redelivery && "sent again",
               !delivery.since_set && "before the address was set",
             )}
             age={delivery.at ? <time dateTime={delivery.at}>{when(delivery.at)}</time> : null} ageClass="sm:w-28"
             endClass="sm:w-20" end={<StateWord tone={tone}>{label}</StateWord>} />
  );
}
