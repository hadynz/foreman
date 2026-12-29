import * as React from "react";
import { XIcon } from "lucide-react";
import type { Adjustments, Preview, Ticket } from "../lib/api";
import { useLocation } from "../lib/router";
import { cn } from "../lib/utils";

type Value = Adjustments[string];

/** An adjustment's value as the owner reads it. */
export const adjustmentSays = (value: Value) => (typeof value === "boolean" ? (value ? "yes" : "no") : String(value));

/** A reply targets one revision. Settings in other frames stay staged independently. */
export type Adjusting = {
  previews: Preview[];
  previewId?: number;
  questionId?: number;
  choose: (id: number) => void;
  stagedIds: number[];
  staged: Record<number, Adjustments>;
  sending: Adjustments | undefined;
  /** Take one back: the prototype is told, and answers with what is left. */
  takeBack: (preview: number, name: string) => void;
  /** The owner's reply went out with them: the list starts empty again. */
  sent: () => void;
  /** For `Previews` alone: a frame of the page, and what a prototype said it has staged. */
  frame: (preview: number, el: HTMLIFrameElement | null) => void;
  frameOf: (source: MessageEventSource | null) => number | null;
  heard: (preview: number, adjustments: Adjustments) => void;
};

/** The adjustments of one page's prototypes. Give the answer to `Previews`, and to each reply box on the page. */
export function useAdjustments(ticket: Ticket | null): Adjusting {
  const previews = ticket?.previews ?? [];
  const session = ticket?.sessions.at(-1);
  const latest = ticket?.kind === "idea" ? ticket.rounds.at(-1) : undefined;
  const roundPreview = latest?.kind === "decision" && !latest.answer ? latest.preview_id : undefined;
  const questionId = (session?.state === "needs_owner" ? session.question_preview_id : roundPreview) ?? undefined;
  const linked = Number(useLocation().search.get("prototype"));
  const [chosen, choose] = React.useState<number>();
  const [byPreview, setByPreview] = React.useState<Record<number, Adjustments>>({});
  const frames = React.useRef(new Map<number, HTMLIFrameElement>());

  const frame = React.useCallback((preview: number, el: HTMLIFrameElement | null) => {
    if (el) frames.current.set(preview, el);
    else frames.current.delete(preview);
  }, []);
  const frameOf = React.useCallback((source: MessageEventSource | null) => {
    for (const [preview, el] of frames.current) if (source !== null && el.contentWindow === source) return preview;
    return null;
  }, []);
  const heard = React.useCallback((preview: number, adjustments: Adjustments) => {
    setByPreview((now) => ({ ...now, [preview]: adjustments }));
  }, []);
  const takeBack = React.useCallback((preview: number, name: string) => {
    // The frame's origin is opaque, so the message can be addressed to no origin by name. It carries only the name.
    frames.current.get(preview)?.contentWindow?.postMessage(
      { source: "factory-console", type: "apply", adjustments: { [name]: null } }, "*");
    // Gone from the list at once; the prototype's answer says the same.
    setByPreview((now) => ({
      ...now, [preview]: Object.fromEntries(Object.entries(now[preview] ?? {}).filter(([staged]) => staged !== name)),
    }));
  }, []);
  const stagedIds = previews.filter(({ id }) => Object.keys(byPreview[id] ?? {}).length > 0).map(({ id }) => id);
  const target = chosen ?? questionId ?? (previews.some(({ id }) => id === linked) ? linked : stagedIds[0]);
  const previewId = previews.find(({ id }) => id === target)?.id;
  const sending = previewId && stagedIds.includes(previewId) ? byPreview[previewId] : undefined;
  function sent() {
    // A response for one revision must not reset the owner's next selection.
    choose((current) => current === chosen ? undefined : current);
    if (previewId && sending) {
      // Preserve any edits that arrived while the request was in flight.
      setByPreview((now) => now[previewId] === sending ? { ...now, [previewId]: {} } : now);
    }
  }
  return { staged: byPreview, previews, previewId, questionId, choose, stagedIds, sending, takeBack, sent, frame, frameOf, heard };
}

/** Choose the revision even for a text-only reply. No ticket-wide default to the newest revision. */
export function StagedAdjustments({ adjusting, className }: { adjusting?: Adjusting; className?: string }) {
  if (!adjusting?.previews.length) return null;
  const { previews, previewId, questionId, choose, stagedIds, sending } = adjusting;
  return (
    <div className={cn("space-y-1.5", className)}>
      <label className="block text-sm font-medium">
        Feedback for
        <select className="mt-1 block w-full rounded-md border border-input bg-background px-2 py-2 text-sm"
                value={previewId ?? 0} onChange={(event) => choose(Number(event.target.value))}>
          {!questionId && <option value={0}>General comment</option>}
          {previews.map(({ id, rev, title }) => (
            <option key={id} value={id}>
              Revision {rev} · {title}{questionId === id ? " (asked about)" : ""}{stagedIds.includes(id) ? " · settings" : ""}
            </option>
          ))}
        </select>
      </label>
      {stagedIds.some((id) => id !== previewId) && (
        <p className="text-sm text-muted-foreground">Settings for other revisions stay here. Send each revision separately.</p>
      )}
      {sending && previewId && (
        <ul role="list" aria-label="Adjustments sent with your reply" className="flex flex-wrap gap-1.5">
          {Object.entries(sending).map(([name, value]) => (
            <li key={name} className="flex max-w-full items-center rounded-sm border border-border bg-card pl-2 text-sm">
              <span className="min-w-0 break-words">{name}: {adjustmentSays(value)}</span>
              <button type="button" aria-label={`Take back ${name}`} onClick={() => adjusting.takeBack(previewId, name)}
                      className={cn("flex size-9 shrink-0 items-center justify-center rounded-sm text-muted-foreground outline-none",
                        "hover:text-foreground focus-visible:ring-[3px] focus-visible:ring-ring/50 focus-visible:ring-inset")}>
                <XIcon className="size-4" aria-hidden />
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

/** Adjustments that came with words already said, as a small list. */
export function AdjustmentList({ adjustments, className }: { adjustments: Adjustments; className?: string }) {
  const entries = Object.entries(adjustments);
  if (entries.length === 0) return null;
  return (
    <ul role="list" aria-label="Adjustments" className={cn("flex flex-wrap gap-1.5 text-sm", className)}>
      {entries.map(([name, value]) => (
        <li key={name} className="max-w-full rounded-sm border border-border bg-card px-2 py-0.5 break-words">
          {name}: {adjustmentSays(value)}
        </li>
      ))}
    </ul>
  );
}
