/* Providers: the sign-ins and API keys the agents work with, and the result of each check. One is added in a form
   that opens over the page. */
import * as React from "react";
import { RefreshCwIcon } from "lucide-react";
import { api, type Account, type AccountKind, type ModelsUpdate } from "../lib/api";
import { useLoaded } from "../lib/use-loaded";
import { useRequest } from "../lib/use-request";
import { coded } from "../components/code";
import { ProviderAccountRow } from "../components/account-limits";
import { Loaded } from "../components/loaded";
import { DescribedDrawer } from "../components/described-drawer";
import { AddButton, Remove, Setup, useAdding } from "../components/setup";
import { asOwner, type Signed } from "../components/shell";
import { Alert } from "../components/ui/alert";
import { Button } from "../components/ui/button";
import { RowButton } from "../components/ui/row-button";
import { List, SectionHeader } from "../components/ui/list";

export function Providers({ signed, provider }: { signed: Signed; provider?: string }) {
  const accounts = useLoaded(api.accounts, signed.onSignedOut, ["accounts"]);
  const screen = signed.meta.screens.accounts;
  const form = provider ? {
    ...screen,
    fields: screen.fields.map((field) => field.name === "agent"
      ? { ...field, options: field.options?.filter((option) => option.value === provider) } : field),
  } : screen;
  const [adding, setAdding] = useAdding();
  const update = useRequest();
  const [found, setFound] = React.useState<ModelsUpdate[] | null>(null);
  return (
    <Setup page="Providers" lead={provider ? "Manage sign-ins and API keys for this provider."
      : "Manage each provider's sign-ins and API keys."}
           action={(
             <>
               <AddButton onClick={() => setAdding(true)}>Add an account</AddButton>
               <Button variant="outline" disabled={update.busy || !accounts.data?.accounts.length}
                       title="Check each account of this provider so it lists the newest models. This uses some allowance."
                       onClick={() => update.run(() => asOwner(signed, async () => {
                         setFound((await api.updateModels(provider)).agents);
                         accounts.reload();
                       }))}>
                 <RefreshCwIcon aria-hidden className={update.busy ? "animate-spin" : undefined} />
                 {update.busy ? "Updating models…" : "Update models"}
               </Button>
             </>
           )}>
      {update.error && <Alert variant="destructive">{update.error}</Alert>}
      {found && <ModelsFound found={found} />}
      <Loaded from={accounts}>
        {({ accounts: items }) => {
          const all = provider ? items.filter((account) => account.agent === provider) : items;
          return (
            <>
              <section>
                <SectionHeader title="Provider accounts" count={all.length} />
                {all.length === 0 ? (
                  <p className="text-sm text-muted-foreground">No accounts yet.</p>
                ) : (
                  <List label="Provider accounts">
                    {all.map((account) => (
                      <AccountRow key={account.id} account={account} signed={signed} onChanged={accounts.reload} />
                    ))}
                  </List>
                )}
              </section>
              <DescribedDrawer signed={signed} screen={form} open={adding} onOpenChange={setAdding}
                               submit={async ({ agent, kind, label, secret }) => {
                                 const named = label.trim();
                                 const { account } = await api.addAccount({
                                   agent, kind: kind as AccountKind, secret, ...(named ? { label: named } : {}),
                                 });
                                 accounts.reload();
                                 if (!account.ok) return <CheckFailed account={account} />;
                               }} />
            </>
          );
        }}
      </Loaded>
    </Setup>
  );
}

/** What an update of the model lists found, in one line for each provider. */
function ModelsFound({ found }: { found: ModelsUpdate[] }) {
  if (found.length === 0) return <Alert>No account to check yet. Add one first.</Alert>;
  return (
    <Alert>
      <ul className="space-y-1">
        {found.map((item) => (
          <li key={item.agent}>
            <span className="font-semibold">{item.label}:</span>{" "}
            {item.failed === item.accounts
              ? "no account answered, so the model list is as it was. Check the account's message below."
              : <>
                {item.models} {item.models === 1 ? "model" : "models"} offered
                {item.source === "bundled" ? " (the built-in list: the program saved none)" : ""}.{" "}
                {item.added.length ? `New: ${item.added.join(", ")}.` : "Nothing new."}
                {item.failed > 0 && ` ${item.failed} of ${item.accounts} accounts did not answer.`}
              </>}
          </li>
        ))}
      </ul>
    </Alert>
  );
}

function AccountRow({ account, signed, onChanged }: { account: Account; signed: Signed; onChanged: () => void }) {
  const check = useRequest();
  const remove = useRequest();
  const wrong = !account.ok && account.message;
  return (
    <ProviderAccountRow
      account={account}
      actions={(
        <>
          <RowButton action="check" label={"Check " + account.label} busy={check.busy} disabled={remove.busy}
                     hint="Check sign-in with a small model turn and read its model list again. This uses some allowance."
                     onClick={() => check.run(() => asOwner(signed, async () => {
                       await api.checkAccount(account.id);
                       onChanged();
                     }))} />
          <Remove disabled={check.busy} what={account.label} request={remove} onRemove={() => asOwner(signed, async () => {
            await api.removeAccount(account.id);
            onChanged();
          })} />
        </>
      )}
      errors={Boolean(wrong || check.error || remove.error) && (
        <>
          {wrong && <p className="text-sm break-words text-destructive">{coded(account.message)}</p>}
          {check.error && <Alert variant="destructive">{check.error}</Alert>}
          {remove.error && <Alert variant="destructive">{remove.error}</Alert>}
        </>
      )}
    />
  );
}

/** An account may be saved even when its first check fails. */
function CheckFailed({ account }: { account: Account }) {
  return (
    <>
      <Alert variant="warning">
        <p className="font-semibold">{account.label} was added, but the account check failed.</p>
        {account.message && <p className="break-words">{coded(account.message)}</p>}
      </Alert>
      <p className="text-sm text-muted-foreground">
        Fix the problem and press the pulse icon to check again, or remove the account and add it again.
      </p>
    </>
  );
}
