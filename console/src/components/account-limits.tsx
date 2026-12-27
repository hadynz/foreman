import type { Account, AccountKind, AccountWindow } from "../lib/api";
import { ago, cn, when } from "../lib/utils";
import { Held } from "./held";
import { hasProviderMark, ProviderIcon } from "./provider-icon";
import { dotted, ListRow } from "./ui/list";

const KINDS: Record<AccountKind, string> = { api_key: "API key", subscription: "Subscription" };

const resetTime = new Intl.DateTimeFormat(undefined, { weekday: "short", hour: "numeric", minute: "2-digit" });

function UsageRow({ reading, limiting }: { reading: AccountWindow; limiting: boolean }) {
  const { label } = reading;
  if (reading.remaining === null) return (
    <div className="flex items-center justify-between gap-2">
      <span>{label}</span>
      <span className="text-muted-foreground">Unavailable</span>
    </div>
  );

  // Drop floating-point noise, then truncate for display so 79.99% never reads as 80%.
  const used = Number((100 - reading.remaining).toFixed(10));
  const percent = used > 0 && used < 0.1 ? "<0.1" : Math.floor(used * 10) / 10;
  const full = used >= 100;
  const near = used >= 80;
  const warning = full ? "Limit reached" : near ? "Near limit" : null;
  const tone = full ? "text-destructive" : near ? "text-limit-warning" : "text-primary";
  const reset = reading.resets_at;
  return (
    <div className="grid grid-cols-[1fr_auto] items-center gap-x-3 gap-y-1 @min-[31rem]:grid-cols-[7rem_1fr_5rem_10rem]">
      <span>{label}</span>
      <div role="meter" aria-label={label} aria-valuenow={used}
           title={limiting ? "This window has the least allowance left" : undefined}
           aria-valuetext={percent + "% used" + (limiting ? ", limiting window" : "")}
           className={cn("col-span-2 row-start-2 h-1.5 overflow-hidden rounded-full bg-border @min-[31rem]:col-span-1 @min-[31rem]:row-auto", tone)}>
        <div className="h-full rounded-full bg-current" style={{ width: used + "%" }} />
      </div>
      <span className={cn("text-right font-medium", near && tone)}>{percent}% used</span>
      <span className="col-span-2 flex flex-wrap items-center justify-between gap-x-2 text-xs text-muted-foreground @min-[31rem]:col-span-1 @min-[31rem]:justify-end">
        <span className={near ? undefined : "provider-detail"}>Resets <time dateTime={reset} title={when(reset)}>{resetTime.format(new Date(reset))}</time></span>
        {warning && <span className={cn("font-medium", tone)}>{warning}</span>}
      </span>
    </div>
  );
}

/** The dot describes the sign-in check. A hold and a usage reading are independent of it. */
export function ProviderAccountRow({ account, actions, errors }: {
  account: Account; actions?: React.ReactNode; errors?: React.ReactNode;
}) {
  const { allowance, held_until, checked_at, ok } = account;
  const windows = allowance?.windows ?? [];
  const remaining = windows.flatMap((w) => w.remaining === null ? [] : [w.remaining]);
  const lowest = remaining.length > 0 && remaining.length === windows.length ? Math.min(...remaining) : null;
  const age = allowance && ago(allowance.observed_at);
  const check = checked_at ? `Check ${ok ? "passed" : "failed"} at ${when(checked_at)}` : "Not checked";
  const updated = age && "Usage updated " + (age === "now" ? "just now" : age + " ago");
  const state = updated ? check + " · " + updated : check;
  const details = (
    <span aria-hidden className="provider-detail">
      {dotted(checked_at ? "Checked " + when(checked_at) : "Not checked", updated)}
    </span>
  );
  const missing = ok && account.kind === "subscription" && !held_until && !windows.length;
  const provider = !hasProviderMark(account.agent) && account.agent_label !== account.label && account.agent_label;
  const name = (
    <span className="inline-flex max-w-full items-center gap-1.5 align-middle">
      <ProviderIcon name={account.agent} label={account.agent_label} />
      <span className="min-w-0 wrap-anywhere">{account.label}</span>
    </span>
  );
  return (
    <ListRow className="@container/provider provider-row" wrap tabIndex={actions ? undefined : 0}
             title={name} strong sub={dotted(provider, KINDS[account.kind])}
             hint={account.agent_label + " · " + account.label}
             tone={!checked_at ? "secondary" : ok ? "success" : "destructive"} hollow={!checked_at} state={state}
             age={details} ageClass="order-last w-full pl-[1.125rem] text-left text-xs sm:order-none sm:w-auto sm:max-w-[42%] sm:pl-0 sm:text-right"
             end={actions} endClass="sm:w-auto"
             below={(windows.length > 0 || held_until || missing || errors) && (
               <>
                 <Held until={held_until} className="text-sm font-medium text-destructive" />
                 {windows.length > 0 && (
                   <div className="@container space-y-2 text-sm break-words sm:space-y-1">
                     {windows.map((reading) => (
                       <UsageRow key={reading.window} reading={reading}
                                 limiting={lowest !== null && reading.remaining === lowest} />
                     ))}
                   </div>
                 )}
                 {missing && <p className="text-sm text-muted-foreground">Usage unavailable</p>}
                 {errors}
               </>
             )} />
  );
}
