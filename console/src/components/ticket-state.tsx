import * as React from "react";
import type { TicketKind, TicketRow, TicketState } from "../lib/api";
import { Badge, type Tone } from "./ui/badge";

/* The words the owner sees for a ticket's state. */
const STATES: Record<TicketState, { label: string; tone: Tone }> = {
  draft: { label: "Draft", tone: "secondary" },
  ready: { label: "Up next", tone: "secondary" },
  working: { label: "Working", tone: "default" },
  needs_owner: { label: "Needs you", tone: "warning" },
  checks: { label: "Checks running", tone: "default" },
  approval: { label: "Waiting for approval", tone: "warning" },
  done: { label: "Done", tone: "success" },
  closed: { label: "Closed", tone: "secondary" },
  shelved: { label: "Shelved", tone: "secondary" },
};

export const ticketStateLabel = (state: TicketState) => STATES[state]?.label ?? state;
export const ticketStateTone = (state: TicketState): Tone => STATES[state]?.tone ?? "secondary";

type WithIssue = Pick<TicketRow, "key" | "issue" | "url" | "issue_pending">;
const onTheWeb = (url?: string) => /^https?:\/\//.test(url ?? "");

/** The small mark in a list that says a ticket is an issue too: its number, or that it is being made. A ticket
    read from an issue already shows that number as its key, so it gets no mark. Text only: the row is the link. */
export function IssueMark({ ticket }: { ticket: WithIssue }) {
  if (ticket.issue_pending) return <> · being created on GitHub</>;
  if (!ticket.issue || ticket.key === `#${ticket.issue}`) return null;
  return <> · <span className="font-mono">#{ticket.issue}</span></>;
}

/** The same mark as words alone, for the muted line of a row: "#12", or that it is being made. Null: no mark. */
export function issueSays(ticket: WithIssue) {
  if (ticket.issue_pending) return "being created on GitHub";
  if (!ticket.issue || ticket.key === `#${ticket.issue}`) return null;
  return `#${ticket.issue}`;
}

/** The link to a ticket's issue, on its own page: as soon as the issue exists, and a word in the moment before. */
export function IssueLink({ ticket }: { ticket: WithIssue }) {
  if (ticket.issue_pending) return <span className="text-muted-foreground">Being created on GitHub</span>;
  if (!onTheWeb(ticket.url)) return null;
  const named = ticket.issue && ticket.key !== `#${ticket.issue}` ? `Issue #${ticket.issue} on GitHub` : "Open on GitHub";
  return <a href={ticket.url} target="_blank" rel="noreferrer" className="text-primary underline">{named}</a>;
}

/** An idea that is done is being built. */
const BUILT = { label: "Being built", tone: "success" as Tone };

/** A ticket's state as a row says it: the words, the colour of its dot, and whether the dot is hollow, which is a
    ticket no agent has begun. */
export function ticketStateSays(state: TicketState, kind?: TicketKind): { label: string; tone: Tone; hollow: boolean } {
  const { label, tone } = kind === "idea" && state === "done" ? BUILT : STATES[state] ?? { label: state, tone: "secondary" as Tone };
  return { label, tone, hollow: state === "draft" || state === "ready" };
}

export function TicketStateBadge({ state, kind, ...props }:
  React.ComponentProps<typeof Badge> & { state: TicketState; kind?: TicketKind }) {
  const { label, tone } = kind === "idea" && state === "done" ? BUILT : STATES[state] ?? { label: state, tone: "secondary" };
  return <Badge variant={tone} {...props}>{label}</Badge>;
}
