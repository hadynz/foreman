/* Outbound events and API tokens. Only the form that made a secret sees it, until that form closes. */
import * as React from "react";
import { api, type ApiToken, type EventAddresses } from "../lib/api";
import { useLoaded } from "../lib/use-loaded";
import { useRequest } from "../lib/use-request";
import { Link } from "../lib/router";
import { when } from "../lib/utils";
import { Code, coded } from "../components/code";
import { Loaded } from "../components/loaded";
import { RowInput, RowSelect, SettingRow, SettingRows } from "../components/setting-row";
import { AddButton, DialogForm, FormDialog, Remove, Setup, useAdding } from "../components/setup";
import { INTEGRATIONS, TOKENS } from "../components/setup-pages";
import { asOwner, type Signed } from "../components/shell";
import { Alert } from "../components/ui/alert";
import { dotted, List, ListRow, SectionHeader } from "../components/ui/list";
import { Switch } from "../components/ui/switch";

const ACCESS = { read: "Read", write: "Read and write tickets" };

function Entry({ name, details, remove, signed, onChanged }: {
  name: string; details: React.ReactNode; remove: () => Promise<unknown>; signed: Signed; onChanged: () => void;
}) {
  const request = useRequest();
  return (
    <ListRow dot={false} title={name} sub={details} wrap endClass="sm:w-auto"
             end={<Remove what={name} request={request} onRemove={() => asOwner(signed, async () => {
               await remove();
               onChanged();
             })} />}
             below={request.error && <Alert variant="destructive">{request.error}</Alert>} />
  );
}

type Form = { signed: Signed; onMade: (value: string) => void; onClose: () => void };

/** Keep the value above the responsive dialog so a change from phone to desktop, or a failed list refresh, cannot
    lose it. On close it is discarded, including when the owner presses Escape or clicks outside. */
function Make({ title, signed, onChanged, help, children, ready = true }: {
  title: string; signed: Signed; onChanged: () => void; help: string; children: (form: Form) => React.ReactNode;
  ready?: boolean;
}) {
  const [open, setOpen] = useAdding();
  const [value, setValue] = React.useState("");
  function onClose() {
    setOpen(false);
    setValue("");
  }
  function onMade(secret: string) {
    setValue(secret);
    onChanged();
  }
  return (
    <>
      <AddButton disabled={!ready} onClick={() => setOpen(true)}>{title}</AddButton>
      <FormDialog open={open && (ready || Boolean(value))} onOpenChange={(next) => next ? setOpen(true) : onClose()}
                  title={title}>
        {value ? (
          <DialogForm onClose={onClose}>
            <p role="status" className="font-medium">Copy this now. It is only shown once.</p>
            <Code copy>{value}</Code>
            <p className="text-sm text-muted-foreground">{coded(help)}</p>
          </DialogForm>
        ) : children({ signed, onMade, onClose })}
      </FormDialog>
    </>
  );
}

export function Integrations({ signed, tokens }: { signed: Signed; tokens: boolean }) {
  return (
    <Setup page="Integrations" lead="Connect external tools to Foreman. Built-in modules work without these integrations.">
      <nav aria-label="Integrations" className="flex gap-5 border-b border-border">
        {[[INTEGRATIONS, "Outgoing webhooks"], [TOKENS, "API tokens"]].map(([to, label]) => (
          <Link key={to} to={to} aria-current={(to === TOKENS) === tokens ? "page" : undefined}
                className="border-b-2 border-transparent py-2 text-sm font-medium text-muted-foreground hover:text-foreground aria-[current=page]:border-action aria-[current=page]:text-foreground">
            {label}
          </Link>
        ))}
      </nav>
      {tokens ? <ApiTokens signed={signed} /> : <OutboundEvents signed={signed} />}
    </Setup>
  );
}

function ApiTokens({ signed }: { signed: Signed }) {
  const tokens = useLoaded(api.tokens, signed.onSignedOut, ["settings"]);
  return (
    <section className="space-y-3">
      <p className="max-w-160 text-sm text-muted-foreground">
        Give a dashboard read access or let a script write tickets. Tokens cannot approve, merge or administer the
        factory. Revoke access by removing the token.
      </p>
      <SectionHeader title="API tokens" count={tokens.data?.tokens.length} of="tokens">
        <Make title="Make a token" signed={signed} onChanged={tokens.reload}
              help="Keep the token private. Send it in the `Authorization` header as `Bearer` followed by a space and the token.">
          {(props) => <MakeToken {...props} />}
        </Make>
      </SectionHeader>
      <Loaded from={tokens}>
        {({ tokens: all }) => all.length === 0 ? (
          <p className="text-sm text-muted-foreground">No tokens yet.</p>
        ) : (
          <List label="API tokens">
            {all.map((token) => (
              <Entry key={token.id} name={token.name} signed={signed} onChanged={tokens.reload}
                     remove={() => api.removeToken(token.id)}
                     details={dotted(ACCESS[token.scope], token.last_used_at
                       ? <>last used <time dateTime={token.last_used_at}>{when(token.last_used_at)}</time></>
                       : "never used")} />
            ))}
          </List>
        )}
      </Loaded>
    </section>
  );
}

function MakeToken({ signed, onMade, onClose }: Form) {
  const [name, setName] = React.useState("");
  const [scope, setScope] = React.useState<ApiToken["scope"]>("read");
  const make = useRequest();
  return (
    <DialogForm submit="Make token" submitting="Making…" busy={make.busy} cannot={!name.trim()} onClose={onClose}
                onSubmit={() => make.run(() => asOwner(signed, async () => {
                  onMade((await api.makeToken(name.trim(), scope)).token);
                }))}>
      <SettingRows>
        <RowInput label="Name" hint="A name to recognise the script that uses this token." value={name}
                  onChange={(e) => setName(e.target.value)} required maxLength={80} autoComplete="off" disabled={make.busy} />
        <RowSelect label="Access" value={scope} onChange={(next) => setScope(next === "write" ? "write" : "read")}
                   options={Object.entries(ACCESS).map(([value, label]) => ({ value, label }))} disabled={make.busy} drop
                   hint={scope === "read" ? "Read tickets, projects and the record."
                     : "Also write tickets, comment, answer questions, and start or stop work."} />
      </SettingRows>
      <p className="text-sm text-muted-foreground">
        Neither choice lets a script approve or merge a change, or manage the factory.
      </p>
      {make.error && <Alert variant="destructive">{make.error}</Alert>}
    </DialogForm>
  );
}

function OutboundEvents({ signed }: { signed: Signed }) {
  const events = useLoaded(api.eventAddresses, signed.onSignedOut, ["settings"]);
  return (
    <section className="space-y-3">
      <p className="max-w-160 text-sm text-muted-foreground">
        Foreman sends a signed POST to each address when a selected event happens. For example, a receiver can
        notify your team when a ticket merges.
      </p>
      <SectionHeader title="Webhook addresses" count={events.data?.addresses.length} of="addresses">
        <Make title="Add an address" signed={signed} onChanged={events.reload} ready={Boolean(events.data)}
              help="Give this signing secret to the receiver. The `X-Foreman-Signature` header holds `sha256=` followed by the HMAC-SHA256 of the raw request body in lowercase hex.">
          {(props) => events.data && <AddAddress {...props} events={events.data} />}
        </Make>
      </SectionHeader>
      <Loaded from={events}>
        {({ addresses }) => addresses.length === 0 ? (
          <p className="text-sm text-muted-foreground">No addresses yet.</p>
        ) : (
          <List label="Event addresses">
            {addresses.map((address) => (
              <Entry key={address.id} name={address.url} signed={signed} onChanged={events.reload}
                     remove={() => api.removeEventAddress(address.id)}
                     details={dotted(address.kinds.join(", "), address.last_at
                       ? <>{address.last_outcome} <time dateTime={address.last_at}>{when(address.last_at)}</time></>
                       : "nothing sent yet")} />
            ))}
          </List>
        )}
      </Loaded>
    </section>
  );
}

function AddAddress({ events, signed, onMade, onClose }: Form & { events: EventAddresses }) {
  const [url, setUrl] = React.useState("");
  const [selected, setKinds] = React.useState<string[]>([]);
  const kinds = selected.filter((kind) => kind in events.kinds && (kind !== "review" || signed.meta.modules.reviews));
  const add = useRequest();
  const id = React.useId();
  return (
    <DialogForm submit="Add address" submitting="Adding…" busy={add.busy} cannot={!url.trim() || !kinds.length}
                onClose={onClose} onSubmit={() => {
                  if (!kinds.length) return;
                  add.run(() => asOwner(signed, async () => {
                    onMade((await api.addEventAddress(url.trim(), kinds)).secret);
                  }));
                }}>
      <SettingRows>
        <RowInput label="Address" hint="Use HTTPS. HTTP works only on the factory server's loopback address. Leave out credentials and fragments."
                  type="url" placeholder="https://example.com/events" value={url} required disabled={add.busy}
                  autoComplete="off" onChange={(e) => setUrl(e.target.value)} />
      </SettingRows>
      <section>
        <SectionHeader title="Events" count={kinds.length} of="selected" level={3} />
        <p className="mb-2 text-sm text-muted-foreground">
          Choose at least one event. Each selection shows an example of the JSON sent in one signed POST.
          Ticket titles go to this address. Credentials, session output and the Console address stay here.
        </p>
        <SettingRows>
          {Object.entries(events.kinds).map(([kind, sentence]) => {
            if (kind === "review" && !signed.meta.modules.reviews) return null;
            const field = id + kind;
            const checked = kinds.includes(kind);
            return (
              <div key={kind}>
                <SettingRow id={field} htmlFor={field} label={sentence} hint={<Code copy={false}>{kind}</Code>}>
                  <Switch id={field} checked={checked} aria-describedby={field + "-hint"} disabled={add.busy}
                          onCheckedChange={(next) => setKinds(next ? [...kinds, kind] : kinds.filter((k) => k !== kind))} />
                </SettingRow>
                {checked && (
                  <pre aria-label={sentence} className="mx-3 mb-3 rounded-md bg-muted p-2 text-xs break-all whitespace-pre-wrap">
                    {JSON.stringify(events.previews[kind], null, 2)}
                  </pre>
                )}
              </div>
            );
          })}
        </SettingRows>
      </section>
      {add.error && <Alert variant="destructive">{add.error}</Alert>}
    </DialogForm>
  );
}
