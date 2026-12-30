/* Why a ticket in Up next has not started: the mark a ticket in Up next carries in a list, and the ticket's time in
   Up next split by reason on its page. The Engine says the reasons and the times on the factory's clock; lengths
   come in whole minutes already rounded so that the parts add up to what they make. */
import * as React from "react";
import type { QueueReason, QueueWait, TicketState, UpNext, UpNextSummary } from "../lib/api";
import { cn } from "../lib/utils";
import { ticketStateLabel } from "./ticket-state";

/* Each reason's colour: one per kind of wait, the same on a mark, a bar and a table. */
const TONE: Record<QueueReason, { text: string; fill: string }> = {
  prerequisite: { text: "text-primary", fill: "bg-primary" },
  slots: { text: "text-info", fill: "bg-info" },
  repository: { text: "text-destructive", fill: "bg-destructive" },
  other: { text: "text-warn", fill: "bg-warn" },
  ready: { text: "text-ok", fill: "bg-ok" },
  unknown: { text: "text-muted-foreground", fill: "bg-muted-foreground/40" },
};

/** Whole minutes as a person reads them: "<1m", "18m", "1h 12m". */
export function minutesText(minutes: number) {
  if (minutes < 1) return "<1m";
  if (minutes < 60) return `${minutes}m`;
  return `${Math.floor(minutes / 60)}h ${String(minutes % 60).padStart(2, "0")}m`;
}

/** A reason as a small outlined mark. A held repository's mark is short; what holds it is said beside it. */
export function ReasonMark({ reason, label }: { reason: QueueReason; label: string }) {
  const [head] = label.split(": ");
  return (
    <span className={cn("inline-flex shrink-0 items-center rounded-full border border-current px-2 text-xs font-medium",
      TONE[reason].text, reason === "unknown" && "border-dashed")}>
      {head}
    </span>
  );
}

/** The rest of a label after its mark: for a held repository, "checks of shop-web cannot run". */
function besides(label: string) {
  return label.split(": ").slice(1).join(": ");
}

/** What holds a ticket in Up next now, and since when, for a row of a list. */
export function QueueWaitMark({ wait }: { wait: QueueWait }) {
  const lasted = wait.since ? Math.max(0, Math.floor((Date.now() - new Date(wait.since).getTime()) / 60000)) : null;
  const more = besides(wait.label);
  return (
    <span className="inline-flex min-w-0 flex-wrap items-center gap-x-1.5 gap-y-0.5">
      <ReasonMark reason={wait.reason} label={wait.label} />
      <span className="text-xs text-muted-foreground">
        {more && `${more} · `}
        {wait.since_clock && `since ${wait.since_clock}`}
        {lasted !== null && ` · ${minutesText(lasted)}`}
      </span>
    </span>
  );
}

function Bar({ parts, total }: { parts: { reason: QueueReason; seconds: number }[]; total: number }) {
  return (
    <div className="my-2 flex h-2.5 overflow-hidden rounded-full border border-border" aria-hidden>
      {parts.filter((p) => p.seconds > 0).map((p) => (
        <span key={p.reason} className={cn("h-full min-w-[3px]", TONE[p.reason].fill)}
              style={{ width: `${(p.seconds * 100) / Math.max(total, 1)}%` }} />
      ))}
    </div>
  );
}

function ended(state: TicketState | null) {
  if (state === null) return "still in Up next";
  if (state === "working") return "started · moved to Working";
  return `moved to ${ticketStateLabel(state)}`;
}

/** A ticket's time in Up next: the whole, by reason, then each visit with its periods in order. */
export function UpNextTime({ up }: { up: UpNext }) {
  const unknown = up.by_reason.find((r) => r.reason === "unknown");
  return (
    <div className="space-y-3 text-sm" aria-label="Time in Up next">
      <div>
        <p className="text-2xl font-semibold tabular-nums">{minutesText(up.minutes)}</p>
        <Bar parts={up.by_reason} total={up.seconds} />
        <p className="text-xs text-muted-foreground">
          {up.explained_share !== null && `${Math.floor(up.explained_share)}% explained`}
          {unknown && ` · ${minutesText(unknown.minutes)} unknown`}
          {` · times on the factory's clock, ${up.zone}`}
        </p>
      </div>
      {up.visits.map((visit, n) => (
        <section key={visit.start} aria-label={`Visit ${n + 1}`}>
          <h3 className="mb-1 text-xs font-medium tracking-wide text-muted-foreground uppercase">
            {up.visits.length > 1 ? `Visit ${n + 1}` : "In Up next"}{visit.day && `, ${visit.day}`} · {minutesText(visit.minutes)}
          </h3>
          <ol role="list" className="divide-y divide-border rounded-md border border-border">
            {visit.parts.map((part, i) => (
              <React.Fragment key={part.start + i}>
                {part.reason === "unknown" && part.after_record && (
                  <li className="px-2.5 py-1.5 pl-24 text-xs text-muted-foreground">{part.start_clock} the factory restarted</li>
                )}
                <li className="grid grid-cols-[5.5rem_1fr_auto] items-start gap-2 px-2.5 py-2">
                  <time dateTime={part.start} className="text-xs whitespace-nowrap text-muted-foreground tabular-nums">
                    {part.start_clock}
                  </time>
                  <span className="min-w-0">
                    <ReasonMark reason={part.reason} label={part.label} />
                    {besides(part.label) && <span className="block text-xs text-muted-foreground">{besides(part.label)}</span>}
                    {part.reason === "unknown" && (
                      <span className="block text-xs text-muted-foreground">
                        {part.after_record ? "The factory was not running, so nothing was seen." : "No reason was recorded."}
                      </span>
                    )}
                  </span>
                  <span className="font-medium whitespace-nowrap tabular-nums">{minutesText(part.minutes)}</span>
                </li>
              </React.Fragment>
            ))}
            <li className="px-2.5 py-1.5 pl-24 text-xs text-muted-foreground">
              {visit.ended_by ? `${visit.end_clock} ${ended(visit.ended_by)}` : ended(null)}
            </li>
          </ol>
        </section>
      ))}
      <ByReason rows={up.by_reason} total={up.minutes} caption="Adds up to its Up next time" />
    </div>
  );
}

function ByReason({ rows, total, caption, shares }: {
  rows: { reason: QueueReason; label: string; minutes: number; share?: number | null }[];
  total: number; caption: string; shares?: boolean;
}) {
  return (
    <table className="w-full text-sm tabular-nums">
      <tbody>
        {rows.map((row) => (
          <tr key={row.reason} className="border-t border-border">
            <td className="py-1.5"><ReasonMark reason={row.reason} label={row.label} /></td>
            <td className="py-1.5 text-right">{minutesText(row.minutes)}</td>
            {shares && <td className="w-16 py-1.5 text-right text-muted-foreground">{row.share ?? 0}%</td>}
          </tr>
        ))}
        <tr className="border-t-2 border-foreground font-medium">
          <td className="pt-1.5">{caption}</td>
          <td className="pt-1.5 text-right">{minutesText(total)}</td>
          {shares && <td />}
        </tr>
      </tbody>
    </table>
  );
}

/** Why tickets waited in Up next over the days the next run review looks at: the share with a known reason against
    the target, the ready time, and the time by reason. */
export function UpNextSummaryCard({ summary }: { summary: UpNextSummary }) {
  if (!summary.seconds) {
    return <p className="text-sm text-muted-foreground">No ticket was in Up next in the last {summary.days} days.</p>;
  }
  const met = summary.explained_share !== null && summary.explained_share >= summary.target;
  return (
    <div className="space-y-3 text-sm">
      <div>
        <p className="text-xs text-muted-foreground">
          Last {summary.days} days · {summary.tickets} ticket{summary.tickets === 1 ? "" : "s"} were in Up next
        </p>
        <p className="flex items-baseline justify-between gap-2">
          <span>Time in Up next with a known reason</span>
          <span className="text-2xl font-semibold tabular-nums">{summary.explained_share ?? 0}%</span>
        </p>
        <p className="text-xs text-muted-foreground">
          Target {summary.target}% · <span className={met ? "font-medium text-ok" : "font-medium text-warn"}>{met ? "met" : "not met"}</span>.
          {" "}Unknown {minutesText(summary.unknown_minutes)} of {minutesText(summary.minutes)}.
        </p>
        <Bar parts={summary.by_reason} total={summary.seconds} />
      </div>
      <ByReason rows={summary.by_reason.filter((r) => r.seconds > 0)} total={summary.minutes} caption="All time in Up next" shares />
      <p className="text-xs text-muted-foreground">
        <span className="font-medium text-foreground">Ready time</span>: {minutesText(summary.ready_minutes)}
        {summary.ready_share !== null && ` (${summary.ready_share}%)`}. Tickets could have started but for a free slot,
        or nothing known held them. That is the part more slots could shorten. The next run review is given these figures.
      </p>
    </div>
  );
}
