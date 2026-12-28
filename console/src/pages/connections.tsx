/* Connections: the code hosts and ticket sources the factory is connected to. GitHub is connected through an App the
   factory makes there, which the owner then installs on their account or organisation. Connecting starts in a form
   that opens over the page, leaves for GitHub, and comes back to this page, which says how it went. Under a GitHub
   connection are its own two settings: who counts as an owner there, and its upload token. */
import * as React from "react";
import { api, type Connection, type EvidenceUpload } from "../lib/api";
import { navigate, useLocation } from "../lib/router";
import { useLoaded } from "../lib/use-loaded";
import { useRequest } from "../lib/use-request";
import { when } from "../lib/utils";
import { Advanced } from "../components/advanced";
import { Code, coded } from "../components/code";
import { Loaded } from "../components/loaded";
import { Confirm } from "../components/confirm";
import { DescribedDrawer } from "../components/described-drawer";
import { SavedSelect, SavedText, SettingRow, SettingRows } from "../components/setting-row";
import { AddButton, Remove, Setup, useAdding } from "../components/setup";
import { asOwner, type Signed } from "../components/shell";
import { Alert } from "../components/ui/alert";
import { Button } from "../components/ui/button";
import { RowButton } from "../components/ui/row-button";
import { Input } from "../components/ui/input";
import { List, ListRow, StateWord, StatusDot } from "../components/ui/list";

const link = "text-primary underline";
const web = (url?: string) => (url && /^https?:\/\//.test(url) ? url : null);

export function Connections({ signed, kind }: { signed: Signed; kind?: string }) {
  const connections = useLoaded(api.connections, signed.onSignedOut, ["connections"]);
  const [adding, setAdding] = useAdding();
  // GitHub sends the owner back here saying how making the App went. It is said once, then leaves the address.
  const { search } = useLocation();
  const [back] = React.useState(() => ({ created: search.has("created"), error: search.get("error") }));
  React.useEffect(() => {
    if (back.created || back.error) navigate("/setup/connections", true);
  }, [back]);
  // GitHub is the one kind there is to connect so far, and one connection of it is all the factory takes.
  const canAdd = connections.data !== null && !connections.data.connections.some((c) => c.kind === "github");

  return (
    <Setup page="Connections" lead={kind === "github" ? "Connect a GitHub App to work with repositories and issues."
      : "The code hosts and ticket sources the factory is connected to."}
           count={connections.data?.connections.length} of="connections"
           action={canAdd && <AddButton onClick={() => setAdding(true)}>Add a connection</AddButton>}>
      {back.created && <Alert variant="success">The GitHub App is made. One step is left: install it, below.</Alert>}
      {back.error && (
        <Alert variant="destructive">
          <p className="font-semibold">GitHub was not connected.</p>
          <p className="break-words">{back.error}</p>
        </Alert>
      )}
      <Loaded from={connections}>
        {({ connections: items }) => {
          const all = kind ? items.filter((connection) => connection.kind === kind) : items;
          return (
            <section>
              {all.length === 0 ? (
                <p className="text-sm text-muted-foreground">No connections yet.</p>
              ) : (
                <List label="Connections">
                  {all.map((connection) => (
                    <ConnectionRow key={connection.id} connection={connection} signed={signed} onChanged={connections.reload} />
                  ))}
                </List>
              )}
            </section>
          );
        }}
      </Loaded>
      <DescribedDrawer signed={signed} screen={signed.meta.screens.connections} open={adding && canAdd}
                       onOpenChange={setAdding}
                       submit={async () => {
                         const { action, manifest } = await api.startGitHub(window.location.origin);
                         sendToGitHub(action, manifest);
                       }}
                       alternative={async ({ app_id, private_key }) => {
                         await api.pasteGitHub(app_id.trim(), private_key);
                         connections.reload();
                       }} />
    </Setup>
  );
}

/** One connection: a line saying whether its App is installed, with Check again and Remove, and under it what the
    connection says of itself, the step still to take, and who counts as an owner on it. */
function ConnectionRow({ connection, signed, onChanged }: { connection: Connection; signed: Signed; onChanged: () => void }) {
  const check = useRequest();
  const remove = useRequest();
  const { details } = connection;

  if (connection.kind === "local") {
    return (
      <ListRow tone="secondary" title={connection.label} wrap
               sub="Development mode keeps repositories on this server in place of a code host." />
    );
  }

  const appUrl = web(details.app_url);
  const installUrl = web(details.install_url);
  const again = () => check.run(() => asOwner(signed, async () => {
    await api.checkConnection(connection.id);
    onChanged();
  }));
  const tone = details.installed ? "success" : "warning";
  const more = connection.heard_at || (connection.can_notify && connection.pace) || (!connection.ok && connection.message)
    || !details.installed || connection.can_set_owners || connection.evidence_upload || check.error || remove.error;
  return (
    <ListRow tone={tone} title={connection.label} strong
             sub={details.app_name && (
               <>
                 App:{" "}
                 {appUrl ? <a href={appUrl} target="_blank" rel="noreferrer" className={link}>{details.app_name}</a> : details.app_name}
                 {details.installed && details.account && <> · installed on {details.account}</>}
               </>
             )}
             endClass="sm:w-auto"
             end={(
               <>
                 <StateWord tone={tone}>{details.installed ? "Installed" : "Not installed"}</StateWord>
                 {details.installed && (
                   <RowButton action="check" label={"Check " + connection.label + " again"}
                              busy={check.busy} disabled={remove.busy} onClick={again} />
                 )}
                 <Remove disabled={check.busy} what={connection.label} request={remove} onRemove={() => asOwner(signed, async () => {
                   await api.removeConnection(connection.id);
                   onChanged();
                 })} />
               </>
             )}
             below={more && (
               <>
                 {connection.heard_at && (
                   <p className="text-sm break-words text-muted-foreground">
                     Last answered the factory <time dateTime={connection.heard_at}>{when(connection.heard_at)}</time>
                   </p>
                 )}
                 {/* Whether it tells the factory of changes or is asked on a timer, in the Engine's own sentence. */}
                 {connection.can_notify && connection.pace && (
                   <p className="text-sm break-words text-muted-foreground">
                     {coded(connection.pace)}
                     {connection.notified_at && (
                       <> The last notification arrived <time dateTime={connection.notified_at}>{when(connection.notified_at)}</time>.</>
                     )}
                   </p>
                 )}
                 {!connection.ok && connection.message && (
                   <p className="text-sm break-words text-destructive">{coded(connection.message)}</p>
                 )}
                 {!details.installed && (
                   <div className="max-w-160 rounded-md border border-warn/40 bg-warn/5 p-3">
                     <p className="text-sm font-semibold text-warn">Next step</p>
                     <p className="mt-0.5">
                       {installUrl ? (
                         <a href={installUrl} target="_blank" rel="noreferrer" className={link}>Install it on your account or organisation</a>
                       ) : "Install it on your account or organisation"}
                     </p>
                     <p className="mt-1 text-sm text-muted-foreground">GitHub opens in a new tab. When you have installed it, come back and check again.</p>
                     <Button className="mt-2" variant="outline" size="sm" busy={check.busy} disabled={remove.busy} onClick={again}>
                       {check.busy ? "Checking…" : "Check again"}
                     </Button>
                   </div>
                 )}
                 {(connection.can_set_owners || connection.evidence_upload) && (
                   <div className="max-w-160 space-y-2 pt-1">
                     {connection.can_set_owners && connection.owners_needed && (
                       <Alert variant="warning">
                         This App is installed on an organisation, which has no owner of its own. Until you list some
                         owners under Advanced, comments and <Code>ready</Code> labels on GitHub are ignored.
                       </Alert>
                     )}
                     {connection.can_set_owners && connection.owners.length > 1 && !connection.worker && (
                       <Alert variant="warning">
                         Choose My GitHub login under Advanced before this factory can run assigned issues.
                       </Alert>
                     )}
                     <Advanced>
                       <SettingRows>
                         {connection.can_set_owners && <Owners connection={connection} signed={signed} onChanged={onChanged} />}
                         {connection.evidence_upload && (
                           <UploadToken connection={connection} upload={connection.evidence_upload} signed={signed}
                                        onChanged={onChanged} />
                         )}
                       </SettingRows>
                     </Advanced>
                   </div>
                 )}
                 {check.error && <Alert variant="destructive">{check.error}</Alert>}
                 {remove.error && <Alert variant="destructive">{remove.error}</Alert>}
               </>
             )} />
  );
}

/** The GitHub user names that count as owners on this connection: only their comments and `ready` labels direct the
    factory. With none listed, the account the App is installed on is the owner; an organisation is nobody's own
    account, so there nobody is an owner until some are listed. The row saves when its field is left. */
function Owners({ connection, signed, onChanged }: { connection: Connection; signed: Signed; onChanged: () => void }) {
  return (
    <>
      <SavedText label="Owners" wide value={connection.owners.join(", ")} autoComplete="off" autoCapitalize="none"
                 autoCorrect="off" spellCheck={false} placeholder="octocat, hubot"
                 hint={"GitHub user names, separated by commas. Only their comments and `ready` labels direct the "
                   + "factory. Leave it empty for the account the App is installed on. Saved when you leave the field or "
                   + "press Enter."}
                 onSave={(names) => asOwner(signed, async () => {
                   await api.connectionOwners(connection.id, names.split(",").map((name) => name.trim()).filter(Boolean));
                   onChanged();
                 })} />
      {connection.owners.length > 1 && (
        <SavedSelect label="My GitHub login" value={connection.worker} placeholder="Choose your login" drop
                     hint="Only issues assigned to this login run here. Choose a different login for each engineer’s factory."
                     options={connection.owners.map((name) => ({ value: name, label: "@" + name }))}
                     onSave={(name) => asOwner(signed, async () => {
                       await api.connectionOwners(connection.id, connection.owners, name);
                       onChanged();
                     })} />
      )}
    </>
  );
}

/** A GitHub connection's upload token: a token of the owner's own, which the Engine uses for one thing, to upload
    evidence so that the pull request can show it. With none set, a field that takes one, on Enter or with Set. With
    one set, that it is set, what the last upload came to in the Engine's words, and Remove, which asks first. The
    token is never shown back. */
function UploadToken({ connection, upload, signed, onChanged }: {
  connection: Connection; upload: EvidenceUpload; signed: Signed; onChanged: () => void;
}) {
  const [token, setToken] = React.useState("");
  const [answered, setAnswered] = React.useState<EvidenceUpload | null>(null); // the Engine's answer to a change made here
  React.useEffect(() => setAnswered(null), [upload]); // the page has read the connection again since
  const set = useRequest();
  const remove = useRequest();
  const id = React.useId();
  const { token_set: isSet, ok, message, at } = answered ?? upload;
  const typed = token.trim();

  const save = () => {
    if (!typed) return;
    set.run(() => asOwner(signed, async () => {
      setAnswered((await api.setEvidenceToken(connection.id, typed)).connection.evidence_upload ?? null);
      setToken("");
      onChanged();
    }));
  };

  return (
    <SettingRow id={id} htmlFor={isSet ? undefined : id} label="Upload token" wide error={set.error ?? remove.error}
                hint={"Lets pictures and recordings show on the pull request itself. GitHub's upload refuses the App's own "
                  + "sign-in, so the Engine uses this token for uploads only. No agent sees it. Without it, evidence is "
                  + "listed on the pull request and shown on the ticket here."}>
      {isSet ? (
        <div className="flex items-start justify-between gap-3">
          <div className="min-w-0 text-sm">
            <p className="flex items-center gap-1.5 font-medium">
              <StatusDot tone={ok === null ? "secondary" : ok ? "success" : "destructive"} hollow={ok === null} />
              Set
            </p>
            {message && (
              <p className={ok === false ? "break-words text-destructive" : "break-words text-muted-foreground"}>
                {coded(message)}
                {at && <span className="text-muted-foreground"> · <time dateTime={at}>{when(at)}</time></span>}
              </p>
            )}
          </div>
          <Confirm trigger={<RowButton action="remove" label={"Remove upload token for " + connection.label} />}
                   title="Remove the upload token?"
                   description={"Evidence is then listed on the pull request and shown on the ticket here. Pictures "
                     + "already uploaded stay on GitHub. Delete the token on GitHub as well."}
                   yes="Yes, remove" yesBusy="Removing…" no="Keep" request={remove}
                   onConfirm={() => asOwner(signed, async () => {
                     setAnswered((await api.removeEvidenceToken(connection.id)).connection.evidence_upload ?? null);
                     onChanged();
                   })} />
        </div>
      ) : (
        <div className="flex items-center gap-1.5">
          <Input id={id} type="password" value={token} autoComplete="new-password" aria-describedby={`${id}-hint`}
                 aria-invalid={set.error ? true : undefined} disabled={set.busy} className="min-w-0 flex-1 sm:h-7"
                 placeholder="A personal access token of your own"
                 onChange={(e) => { setToken(e.target.value); if (set.error) set.setError(null); }}
                 onKeyDown={(e) => { if (e.key === "Enter") save(); }} />
          <Button variant="outline" busy={set.busy} disabled={!typed} onClick={save}>
            {set.busy ? "Checking…" : "Set"}
          </Button>
        </div>
      )}
    </SettingRow>
  );
}

/** Send the browser to GitHub with the App's description. A real page load: GitHub takes it from a form. */
function sendToGitHub(action: string, manifest: string) {
  const form = document.createElement("form");
  form.method = "post";
  form.action = action;
  const input = document.createElement("input");
  input.type = "hidden";
  input.name = "manifest";
  input.value = manifest;
  form.append(input);
  document.body.append(form);
  form.submit();
}
