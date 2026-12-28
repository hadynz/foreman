/* What the Console says about a repository's image, wherever it shows: the last lines of a build's output, folded
   away; a session that waits while its repository's image is built; which image a session ran on; and the trial
   build of a change that touches a setup script. The sentences are the Engine's own wherever it gives one. */
import { HammerIcon } from "lucide-react";
import type { Session, TrialBuild } from "../lib/api";
import { cn, when } from "../lib/utils";
import { coded } from "./code";
import { Badge, type Tone } from "./ui/badge";

/** The last lines a build of an image said, folded away, in a fixed-width block that scrolls. Nothing when the
    build said nothing. */
export function BuildOutput({ text, className }: { text: string; className?: string }) {
  if (!text.trim()) return null;
  return (
    <details className={cn("min-w-0", className)}>
      <summary className="flex h-11 cursor-pointer items-center text-sm font-medium text-foreground sm:h-7">
        Show the last lines of the build's output
      </summary>
      <pre tabIndex={0} aria-label="The last lines of the build's output"
           className="max-h-72 overflow-auto rounded-md border border-border bg-background p-3 font-mono text-xs whitespace-pre text-foreground outline-none focus-visible:ring-[3px] focus-visible:ring-ring/50">
        {text}
      </pre>
    </details>
  );
}

/* A working session that waits while its repository's image is built. `since` is the session's `build_wait_since`:
   set only while it waits. It holds no slot meanwhile. */

/** The small mark, for a card or a row. Nothing when the session does not wait. */
export function BuildWaitMark({ since, className }: { since: string | null | undefined; className?: string }) {
  if (!since) return null;
  return (
    <Badge title={`Building this repository's image since ${when(since)}`} className={className}>
      <HammerIcon aria-hidden />
      Building its image
    </Badge>
  );
}

/** The same as a line of its own, saying since when. `explain`: it also says what that means for the session. */
export function BuildWaitLine({ since, explain, className }: {
  since: string | null | undefined; explain?: boolean; className?: string;
}) {
  if (!since) return null;
  return (
    <p className={className ?? "text-sm break-words text-info"}>
      Building this repository's image since <time dateTime={since}>{when(since)}</time>
      {explain && ". The session waits for it, and holds no slot meanwhile."}
    </p>
  );
}

type Ran = Pick<Session, "state" | "image" | "image_kind" | "image_note" | "copy_removed_at">;

/** Whether there is anything to say of the image a session ran on, or of its working copy. */
export const saysOfImage = (session: Ran) => session.image_kind != null || session.copy_removed_at != null;

/** Which image a session ran on, in one quiet line. It is a warning, with the Engine's sentence on why, when the
    session did not run on its repository's current image: on an earlier one, or on the workbench although the
    repository has a setup script. Under it, when the cleanup removed the session's working copy. */
export function SessionImage({ session, className }: { session: Ran; className?: string }) {
  if (!saysOfImage(session)) return null;
  const { image_kind: kind, image_note: note } = session;
  const ran = session.state === "done" || session.state === "failed" ? "Ran" : "Runs";
  const fellBack = kind === "earlier" || Boolean(note);
  const on = kind === "repository" ? "on this repository's image"
    : kind === "earlier" ? "on an earlier image of this repository"
    : note ? "on the workbench, without this repository's tools"
    : "on the workbench";
  return (
    <div className={cn("space-y-0.5 text-sm break-words", className)}>
      {kind != null && (
        <p title={session.image ?? undefined} className={fellBack ? "font-medium text-warn" : "text-muted-foreground"}>
          {ran} {on}
        </p>
      )}
      {note && <p className="text-warn">{coded(note)}</p>}
      {session.copy_removed_at && (
        <p className="text-muted-foreground">
          Working copy removed <time dateTime={session.copy_removed_at}>{when(session.copy_removed_at)}</time>
        </p>
      )}
    </div>
  );
}

const TRIAL: Record<TrialBuild["state"], { label: string; tone: Tone }> = {
  waiting: { label: "Waiting its turn", tone: "secondary" },
  building: { label: "Being built", tone: "default" },
  built: { label: "Built", tone: "success" },
  failed: { label: "Failed", tone: "destructive" },
  not_tried: { label: "Not made", tone: "secondary" },
};

/** The trial build of a change that touches its repository's setup script: how it went, in the Engine's sentence,
    and the last lines of its output when it failed. It is what the owner approves a script on, so it sits with the
    approval. A failed trial stops nothing. */
export function TrialBuildPanel({ trial }: { trial: TrialBuild }) {
  const { label, tone } = TRIAL[trial.state] ?? { label: trial.state, tone: "secondary" as Tone };
  const failed = trial.state === "failed";
  return (
    <section aria-labelledby="trial-build"
             className={cn("rounded-md border bg-card p-4 sm:p-3", failed ? "border-destructive/40" : "border-border")}>
      <div className="flex items-center justify-between gap-3">
        <h2 id="trial-build" className="text-sm font-semibold">Trial build</h2>
        <Badge variant={tone} role="status">{label}</Badge>
      </div>
      <p className={cn("mt-1 text-sm break-words", failed && "text-destructive")}>{coded(trial.words)}</p>
      {!trial.current && (
        <p className="mt-1 text-sm break-words text-warn">
          The change has moved since this trial build. A new one follows.
        </p>
      )}
      {failed && <BuildOutput text={trial.output} className="mt-1" />}
      <p className="mt-1 text-sm break-words text-muted-foreground">
        The factory builds the setup script once, as this change leaves it, so that you see whether it builds before
        you approve. No session runs from that image.{failed && " A failed trial does not stop you from approving: it says what would happen if you did."}
      </p>
    </section>
  );
}
