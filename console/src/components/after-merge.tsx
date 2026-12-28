/* After the merge, as every page says it: what ran on a repository's main branch for the commit a merged change made,
   and how it ended. The factory watches it; it never starts, stops or repeats any of it, and it does not know what
   any run is for. Here are the words for how it stands, the mark a done ticket carries in a list, the runs as a
   list, and the panel on a ticket's own page, with Look again. */
import * as React from "react";
import { api, type AfterMergeState, type Run, type Ticket } from "../lib/api";
import { useRequest } from "../lib/use-request";
import { cn, when } from "../lib/utils";
import { coded } from "./code";
import { Field } from "./fields";
import { asOwner, type Signed } from "./shell";
import { Mark, type MarkStatus } from "./status-mark";
import { Alert } from "./ui/alert";
import { Badge, type Tone } from "./ui/badge";
import { Button } from "./ui/button";
import { StateWord, StatusDot } from "./ui/list";

/* The words the owner sees for how what ran after a merge stands. */
export const AFTER_MERGE_STATES: Record<AfterMergeState, { label: string; tone: Tone }> = {
  watching: { label: "Watching", tone: "default" },
  passed: { label: "Passed", tone: "success" },
  failed: { label: "Failed", tone: "destructive" },
  nothing: { label: "Nothing ran", tone: "secondary" },
  gave_up: { label: "Stopped watching", tone: "warning" },
};

export const afterMergeStands = (state: AfterMergeState) =>
  AFTER_MERGE_STATES[state] ?? { label: state, tone: "secondary" as Tone };

/* What a done ticket carries in a list. While it is watched, and when nothing ran, there is nothing to say there. */
const MARKS: Partial<Record<AfterMergeState, { label: string; tone: Tone; says: string }>> = {
  passed: {
    label: "Passed after the merge", tone: "success",
    says: "Everything that ran on the main branch after its merge passed.",
  },
  failed: {
    label: "Failed after the merge", tone: "destructive",
    says: "Something that ran on the main branch after its merge failed.",
  },
  gave_up: {
    label: "Still running after the merge", tone: "warning",
    says: "Something was still running on the main branch when the factory stopped watching.",
  },
};

/** The same as words alone, for the muted line of a row: "failed after the merge". Null: nothing to say. */
export const afterMergeSays = (state: AfterMergeState | null | undefined) =>
  (state && MARKS[state]?.label.toLowerCase()) || null;

/** The small mark on a done ticket in a list. Nothing while there is nothing to say. Where there is little room it
    is cut short, and the whole sentence is there on hover. */
export function AfterMergeMark({ state, className }: { state: AfterMergeState | null | undefined; className?: string }) {
  const mark = state ? MARKS[state] : undefined;
  if (!mark) return null;
  return (
    <Badge variant={mark.tone} title={mark.says} className={cn("min-w-0 shrink", className)}>
      <span className="min-w-0 truncate">{mark.label}</span>
    </Badge>
  );
}

const web = (url: string | null | undefined): url is string => !!url && /^https?:\/\//.test(url);

/** A queued check has not started. Only a host report of work in progress gets a spinner. A run cancelled for a
    newer commit stands as the run that replaced it, and says which commit that was. */
export function runStands({ status, conclusion, replaced_by }: Pick<Run, "status" | "conclusion" | "replaced_by">,
  watching = true): { label: string; mark: MarkStatus } {
  if (replaced_by && status === "completed" && conclusion === "cancelled") {
    const after = runStands(replaced_by, watching);
    return { label: `Cancelled for ${replaced_by.commit.slice(0, 7)}: ${after.label.toLowerCase()}`, mark: after.mark };
  }
  if (status === "in_progress" || status === "running") {
    return watching ? { label: "Running", mark: "Running" } : { label: "Last seen running", mark: "Unknown" };
  }
  if (["queued", "pending", "waiting", "requested"].includes(status)) {
    if (!watching) return { label: "Last seen waiting", mark: "Unknown" };
    return { label: status === "queued" ? "Queued" : "Waiting", mark: "Waiting" };
  }
  if (status !== "completed") return { label: "Unknown", mark: "Unknown" };
  switch (conclusion) {
    case "success": return { label: "Passed", mark: "Completed" };
    case "failure": return { label: "Failed", mark: "Failed" };
    case "timed_out": case "action_required": case "startup_failure":
      return { label: `Failed: ${conclusion.replace(/_/g, " ")}`, mark: "Failed" };
    case "cancelled": return { label: "Cancelled", mark: "Cancelled" };
    case "skipped": case "neutral": return { label: "Skipped", mark: "Skipped" };
    default: return { label: conclusion?.replace(/_/g, " ") || "Unknown", mark: "Unknown" };
  }
}

/** Build details supply only failed checks, with the host's conclusion but no status. */
type FailedCheck = Omit<Run, "status">;
function failedCheckStands(check: FailedCheck): { label: string; mark: MarkStatus } {
  return {
    label: (check.conclusion ?? "failed").replace(/_/g, " "),
    mark: check.conclusion === "cancelled" ? "Cancelled" : "Failed",
  };
}

/** Runs or checks, one on a line, with a link when the code host gives one.
    When the factory stopped watching, a last report of activity is no longer live. */
export function Runs({ runs, label, watching = true, className }: {
  runs: (Run | FailedCheck)[]; label: string; watching?: boolean; className?: string;
}) {
  return (
    <ul role="list" aria-label={label} className={cn("space-y-1 text-sm", className)}>
      {runs.map((run, n) => {
        const { label: stands, mark } = "status" in run ? runStands(run, watching) : failedCheckStands(run);
        const colour = mark === "Completed" ? "text-ok" : mark === "Failed" ? "text-destructive"
          : mark === "Running" ? "text-warn" : "text-muted-foreground";
        return (
          <li key={`${run.name} ${n}`} className="flex gap-2">
            <Mark status={mark} />
            {web(run.url) ? (
              <a href={run.url} target="_blank" rel="noreferrer" className="min-w-0 break-words text-primary underline">
                {run.name}
              </a>
            ) : (
              <span className="min-w-0 break-words">{run.name}</span>
            )}
            <span className={cn("ml-auto max-w-1/2 shrink-0 text-right font-medium break-words", colour)}>{stands}</span>
          </li>
        );
      })}
    </ul>
  );
}

type Change_ = (request: () => Promise<{ ticket: Ticket }>) => Promise<void>;

/** After the merge, on a ticket's page: the Engine's sentence on what ran and how it ended, the runs that failed with
    their links, everything that ran, and Look again, which reads it from the code host now. Nothing at all when
    nothing of the ticket has merged, or its merge was not watched. The ticket stays done whatever ran. */
export function AfterMergePanel({ ticket, signed, change }: { ticket: Ticket; signed: Signed; change: Change_ }) {
  const look = useRequest();
  const record = ticket.after_merge;
  if (!record) return null;
  const { label, tone } = afterMergeStands(record.state);
  const failed = record.state === "failed";
  const gaveUp = record.state === "gave_up";
  return (
    <section aria-labelledby="after-the-merge"
             className={cn("rounded-md border p-4 sm:p-3",
               failed ? "border-destructive/40 bg-destructive/5" : gaveUp ? "border-warn/40 bg-warn/5" : "border-border bg-card")}>
      <div className="flex items-center gap-2">
        <h2 id="after-the-merge" className="mr-auto text-sm font-semibold">After the merge</h2>
        <StatusDot tone={tone} hollow={record.state === "nothing"} />
        <StateWord tone={tone} className="font-medium">{label}</StateWord>
      </div>
      <p className={cn("mt-1 break-words", failed && "font-medium")}>{coded(record.summary)}</p>
      {record.failed.length > 0 && <Runs runs={record.failed} label="What failed after the merge" className="mt-2" />}
      {record.runs.length > record.failed.length && (
        <details className="mt-1">
          <summary className="flex h-11 cursor-pointer items-center text-sm font-medium sm:h-7">
            Everything that ran ({record.runs.length})
          </summary>
          <Runs runs={record.runs} watching={!gaveUp} label="Everything that ran after the merge" className="pb-1" />
        </details>
      )}
      <p className="mt-2 text-sm break-words text-muted-foreground">
        On the main branch, for the commit <span className="font-mono text-foreground">{record.commit.slice(0, 7)}</span>,
        merged <time dateTime={record.merged_at}>{when(record.merged_at)}</time>. The factory watches what runs there.
        It never starts, stops or repeats any of it.
      </p>
      {(failed || gaveUp) && (
        <p className="mt-1 text-sm break-words">
          The ticket stays done: the factory undoes no merge. Open what {failed ? "failed" : "was still running"} on
          the code host, then fix it or run it again there.
        </p>
      )}
      {look.error && <Alert variant="destructive" className="mt-2">{look.error}</Alert>}
      {record.state !== "watching" && (
        <div className="mt-3 flex flex-wrap items-center gap-x-3 gap-y-1.5">
          <Button variant="outline" busy={look.busy}
                  onClick={() => look.run(() => asOwner(signed, () => change(() => api.lookAfterMerge(ticket.id))), "Looked again. What ran is up to date.")}>
            {look.busy ? "Looking…" : "Look again"}
          </Button>
          <p className="min-w-0 text-sm text-muted-foreground">
            Reads what ran from the code host now, such as after you ran something again there.
          </p>
        </div>
      )}
      {signed.meta.dev && ticket.state === "done" && <StandInRun ticket={ticket} signed={signed} change={change} />}
    </section>
  );
}

/** Development mode only: have the stand-in code host say that a run, for this ticket's commit, is running, passed
    or failed. Nothing is run. Said again of the same name, it is that run that moves. A refusal is the Engine's own
    sentence. */
function StandInRun({ ticket, signed, change }: { ticket: Ticket; signed: Signed; change: Change_ }) {
  const say = useRequest();
  const [name, setName] = React.useState("Pipeline");
  const [saying, setSaying] = React.useState<string | null>(null); // which button the request in flight belongs to
  const states = [["running", "Running"], ["passed", "Passed"], ["failed", "Failed"]] as const;
  return (
    <div className="mt-3 space-y-2 border-t border-border pt-3">
      <div>
        <h3 className="text-sm font-medium">Stand-in run</h3>
        <p className="text-sm text-muted-foreground">
          Development mode only: say how a run on the main branch stands for this ticket's commit. Nothing is run.
        </p>
      </div>
      <Field label="The run's name" value={name} onChange={(e) => setName(e.target.value)} maxLength={80}
             autoComplete="off" disabled={say.busy} className="sm:max-w-64"
             hint="What the stand-in run is called, such as `Release`. Say it again of the same name to move that run." />
      {say.error && <Alert variant="destructive">{say.error}</Alert>}
      <div className="flex flex-wrap gap-2">
        {states.map(([state, label]) => (
          <Button key={state} variant="outline" size="sm" busy={say.busy && saying === state}
                  disabled={say.busy || name.trim() === ""}
                  onClick={() => {
                    setSaying(state);
                    say.run(() => asOwner(signed, () => change(() => api.standInRun(ticket.id, name.trim(), state))), "Run noted.");
                  }}>
            {label}
          </Button>
        ))}
      </div>
    </div>
  );
}
