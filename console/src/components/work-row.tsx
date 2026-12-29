import * as React from "react";
import {
  ArchiveIcon, CircleArrowRightIcon, CircleCheckIcon, CircleDashedIcon, CircleXIcon, ClockIcon, FlagIcon,
  FolderIcon, MessageCircleQuestionMarkIcon, UserIcon, type LucideIcon,
} from "lucide-react";
import { ticketPath, type TicketRow } from "../lib/api";
import { Link } from "../lib/router";
import { cn } from "../lib/utils";
import { AfterMergeMark } from "./after-merge";
import { issueSays, ticketStateSays } from "./ticket-state";
import type { Tone } from "./ui/badge";
import { Age, Tag } from "./ui/list";
import type { WorkList } from "./work-list";

const icons = {
  draft: CircleDashedIcon, ready: CircleArrowRightIcon, working: ClockIcon, needs_owner: MessageCircleQuestionMarkIcon,
  checks: ClockIcon, approval: CircleCheckIcon, done: CircleCheckIcon, closed: CircleXIcon, shelved: ArchiveIcon,
};

export function projectOf(ticket: TicketRow) {
  return ticket.in_project?.project ?? ticket.project ?? "No project";
}

/** Keep issue numbers distinct from local keys. An idea only has its issue number. */
export function identity(ticket: TicketRow, repo?: string | null) {
  const key = ticket.kind === "idea" ? "" : ticket.key;
  return [projectOf(ticket) + (repo ? " / " + repo : ""), key, issueSays({ ...ticket, key })].filter(Boolean).join(" · ");
}

export function statusOf(ticket: TicketRow) {
  if (ticket.state === "draft" && ticket.issue_ready && !ticket.mine) {
    return !ticket.worker ? "Needs login" : ticket.assignees?.length === 1 ? "Assigned elsewhere" : "Needs one assignee";
  }
  return ticketStateSays(ticket.state, ticket.kind).label;
}

/** The title has the width of the row. Only selection mode adds a leading control. */
export function WorkRow({ ticket, list, repo, grouped, card, children }: {
  ticket: TicketRow; list: WorkList; repo?: string | null; grouped?: boolean; card?: boolean; children?: React.ReactNode;
}) {
  const idea = ticket.kind === "idea";
  const { tone, label } = ticketStateSays(ticket.state, ticket.kind);
  const status = statusOf(ticket);
  const Icon = icons[ticket.state];
  const assigned = ticket.assignees?.map((a) => "@" + a).join(", ") ||
    (ticket.assignees && !ticket.issue_pending ? "Unassigned" : null);
  const at = idea ? ticket.updated_at : ticket.phase_since ?? ticket.updated_at;
  return (
    <WorkItem title={ticket.title} identity={identity(ticket, repo)} to={ticketPath(ticket.kind, ticket.id)}
              at={at} says={idea ? "Changed" : "In this phase since"} card={card}
              selected={list.selected?.has(ticket.id)} onToggle={() => list.toggle(ticket.id)}>
      {(!grouped || status !== label) && <StatusTag tone={tone} icon={Icon} label={status} />}
      {ticket.priority && <span className="inline-flex items-center gap-1 font-medium text-warn"><FlagIcon className="size-3.5" />Priority</span>}
      {ticket.kind === "plan" && <Tag>Plan</Tag>}
      {assigned && <span className="inline-flex min-w-0 items-center gap-1 wrap-anywhere"><UserIcon className="size-3.5 shrink-0" />{assigned}</span>}
      <AfterMergeMark state={ticket.state === "done" ? ticket.after_merge_state : null} />
      {children}
    </WorkItem>
  );
}

export function StatusTag({ tone, icon: Icon, label }: { tone: Tone; icon: LucideIcon; label: string }) {
  return (
    <Tag variant={tone} className="rounded-md border-0 bg-current/10 py-0.5 font-medium">
      <Icon aria-hidden />{label}
    </Tag>
  );
}

export function WorkItem({ identity, title, to, at, says, card, selected, onToggle, children, note }: {
  identity: string; title: string; to?: string; at?: string | null; says: string; card?: boolean;
  selected?: boolean; onToggle?: () => void; children: React.ReactNode; note?: React.ReactNode;
}) {
  const body = (
    <span className={cn("block min-w-0 flex-1", !card && "sm:grid sm:grid-cols-[minmax(0,1fr)_auto_auto] sm:items-center sm:gap-x-4")}>
      <span className="flex min-w-0 items-start gap-1.5 text-sm text-muted-foreground">
        {!card && <FolderIcon aria-hidden className="mt-0.5 size-4 shrink-0 sm:size-3.5" />}
        <span className="min-w-0 wrap-anywhere">{identity}</span>
        <span className={cn("ml-auto shrink-0 text-xs", !card && "sm:hidden")}>
          <Age at={at} says={says} />
        </span>
      </span>
      <span className="mt-0.5 block font-bold leading-snug wrap-anywhere sm:col-start-1">{title}</span>
      <span className={cn("mt-1.5 flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-muted-foreground empty:hidden",
                          !card && "sm:col-start-2 sm:row-span-2 sm:row-start-1 sm:mt-0 sm:max-w-64 sm:justify-end")}>
        {children}
      </span>
      {!card && <span className="hidden text-right text-sm text-muted-foreground sm:col-start-3 sm:row-span-2 sm:row-start-1 sm:block">
        <Age at={at} says={says} />
      </span>}
      {note && <span className="mt-1 block text-sm wrap-anywhere text-muted-foreground sm:col-span-3">{note}</span>}
    </span>
  );
  const style = cn("flex items-start gap-2.5",
    (to || onToggle) && "cursor-pointer hover:bg-accent/50 focus-within:ring-2 focus-within:ring-ring focus-within:ring-inset",
    card ? "rounded-md border border-border bg-card p-2" : "px-4 py-3 sm:px-3 sm:py-2",
    selected && "border-primary/50 bg-primary/10");
  return (
    <li data-slot="work-row">
      {selected !== undefined ? (
        <label className={style}>
          <input type="checkbox" className="size-5 shrink-0 sm:size-4" checked={selected}
                 onChange={onToggle} />
          {body}
        </label>
      ) : to ? <Link className={style} to={to}>{body}</Link> : <div className={style}>{body}</div>}
    </li>
  );
}
