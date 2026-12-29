import * as React from "react";
import { ChevronDownIcon, ChevronRightIcon, FlagIcon, XIcon, type LucideIcon } from "lucide-react";
import { api, notSignedIn, type TicketRow } from "../lib/api";
import { useRequest } from "../lib/use-request";
import { useConfirm } from "./confirmation";
import { identity } from "./work-row";
import { Button } from "./ui/button";
import {
  ResponsiveDialog, ResponsiveDialogBody, ResponsiveDialogClose, ResponsiveDialogContent, ResponsiveDialogDescription,
  ResponsiveDialogFooter, ResponsiveDialogHeader, ResponsiveDialogTitle, ResponsiveDialogTrigger,
} from "./ui/responsive-dialog";

export type BulkAction = {
  name: string; icon: LucideIcon; description: string; done: string;
  skip: (ticket: TicketRow) => string | null;
  apply: (id: number) => Promise<unknown>;
};

const priorityActions: BulkAction[] = [true, false].map((priority) => ({
  name: priority ? "Mark as priority" : "Remove priority", icon: FlagIcon,
  description: priority ? "Priority tickets go first in the queue." : "These tickets will return to normal priority.",
  done: priority ? "marked as priority" : "returned to normal priority",
  skip: (t) => t.state === "done" || t.state === "closed" ? "finished" :
    t.priority === priority ? (priority ? "already priority" : "normal priority") : null,
  apply: (id) => api.ticketSettings(id, { priority }),
}));

export function BulkActions({ rows, actions = priorityActions, onSignedOut, finish }: {
  rows: TicketRow[]; actions?: BulkAction[]; onSignedOut: () => void; finish: (errors: string[]) => void;
}) {
  const [open, setOpen] = React.useState(false);
  const [action, choose] = React.useState<BulkAction | null>(null);
  const request = useRequest();
  const say = useConfirm();
  const noun = rows[0]?.kind === "idea" ? "idea" : "ticket";
  const howMany = (n: number) => n + " " + noun + (n === 1 ? "" : "s");
  const eligible = (a: BulkAction) => rows.filter((t) => !a.skip(t));
  const batch = action ? eligible(action) : [];
  function close() {
    setOpen(false);
    choose(null);
  }
  // Fix the targets at confirmation. A live refresh can change the list while the requests run.
  function apply(change: BulkAction) {
    request.run(async () => {
      const errors: string[] = [];
      for (const ticket of batch) {
        try {
          await change.apply(ticket.id);
        } catch (e) {
          if (notSignedIn(e)) { onSignedOut(); return; }
          errors.push(identity(ticket, ticket.repo) + " · " + ticket.title + " — " + (e instanceof Error ? e.message : String(e)));
        }
      }
      const changed = batch.length - errors.length;
      const skipped = rows.length - batch.length;
      if (changed) say(howMany(changed) + " " + change.done + "." + (skipped ? " " + skipped + " skipped." : ""));
      close();
      finish(errors);
    });
  }
  return (
    <ResponsiveDialog open={open} onOpenChange={(next) => { if (!request.busy) { if (next) setOpen(true); else close(); } }}>
      <ResponsiveDialogTrigger asChild>
        <Button size="sm" disabled={!rows.length}>Actions <ChevronDownIcon /></Button>
      </ResponsiveDialogTrigger>
      <ResponsiveDialogContent>
        <ResponsiveDialogHeader>
          <div className="flex items-center justify-between">
            <ResponsiveDialogTitle>{action ? action.name + "?" : howMany(rows.length) + " selected"}</ResponsiveDialogTitle>
            <ResponsiveDialogClose asChild><Button disabled={request.busy} size="icon" variant="ghost" aria-label="Cancel"><XIcon /></Button></ResponsiveDialogClose>
          </div>
          <ResponsiveDialogDescription>
            {action?.description ?? "Only eligible items will change. Review your selection before applying."}
          </ResponsiveDialogDescription>
        </ResponsiveDialogHeader>
        <ResponsiveDialogBody>
          {action ? (
            <ul className="divide-y divide-border">
              {rows.map((ticket) => {
                const reason = action.skip(ticket);
                return (
                  <li key={ticket.id} className="py-2 wrap-anywhere">
                    <p className="text-sm text-muted-foreground">
                      {identity(ticket, ticket.repo)}{reason && <span className="text-warn"> · Skipped — {reason}</span>}
                    </p>
                    {ticket.title}
                  </li>
                );
              })}
            </ul>
          ) : actions.map((item) => {
            const n = eligible(item).length;
            return (
              <Button key={item.name} variant="ghost" className="w-full justify-start px-1 sm:h-9" disabled={!n} onClick={() => choose(item)}>
                <item.icon />{item.name}<span className="ml-auto text-muted-foreground">{n} of {rows.length}</span><ChevronRightIcon />
              </Button>
            );
          })}
        </ResponsiveDialogBody>
        <ResponsiveDialogFooter className="flex-row">
          {action && <>
            <Button variant="outline" className="flex-1" disabled={request.busy} onClick={() => choose(null)}>Back</Button>
            <Button className="flex-1" busy={request.busy} disabled={!batch.length} onClick={() => apply(action)}>
              {request.busy ? "Applying…" : "Apply to " + howMany(batch.length)}
            </Button>
          </>}
        </ResponsiveDialogFooter>
      </ResponsiveDialogContent>
    </ResponsiveDialog>
  );
}
