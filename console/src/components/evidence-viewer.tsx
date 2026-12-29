/* Evidence at the full size of the screen: one picture or recording at a time on black, swiped sideways like a
   photo gallery, its caption laid over it. Tapping the picture shows or hides the caption. */
import * as React from "react";
import * as DialogPrimitive from "@radix-ui/react-dialog";
import { ChevronLeftIcon, ChevronRightIcon, XIcon } from "lucide-react";
import { EvidenceVersion } from "./evidence-version";
import type { Evidence } from "../lib/api";

/** What the viewer can show: pictures and recordings. Other files stay links. */
export const isViewable = (item: Evidence) => item.media_type.startsWith("image/") || item.media_type.startsWith("video/");

const round = "flex size-11 items-center justify-center rounded-full bg-[rgb(255_255_255/0.15)] text-[#fff] outline-none hover:bg-[rgb(255_255_255/0.25)] focus-visible:ring-[3px] focus-visible:ring-[rgb(255_255_255/0.6)]";

/** `items`: what can be viewed, in the order shown. `start`: the index it opens on. `onClose`: it is shown while this is called for. */
export function EvidenceViewer({ items, start, revision, onClose }: { items: Evidence[]; start: number; revision?: string; onClose: () => void }) {
  const track = React.useRef<HTMLDivElement>(null);
  const [at, setAt] = React.useState(start);
  const [labels, setLabels] = React.useState(false); // the caption starts out of the way: a tap on the picture brings it
  const go = React.useCallback((n: number) => {
    const el = track.current;
    if (!el) return;
    const to = Math.max(0, Math.min(items.length - 1, n));
    el.scrollTo({ left: to * el.clientWidth, behavior: window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" });
  }, [items.length]);
  React.useLayoutEffect(() => {
    if (track.current) track.current.scrollLeft = start * track.current.clientWidth;
  }, [start]);
  const item = items[at];
  return (
    <DialogPrimitive.Root open onOpenChange={(open) => { if (!open) onClose(); }}>
      <DialogPrimitive.Portal>
        <DialogPrimitive.Content
          aria-describedby={undefined}
          data-slot="evidence-viewer"
          className="fixed inset-0 z-50 flex flex-col bg-[#000] text-[#fff] outline-none"
          onKeyDown={(e) => {
            if (e.key === "ArrowRight") go(at + 1);
            if (e.key === "ArrowLeft") go(at - 1);
          }}
        >
          <DialogPrimitive.Title className="sr-only">Evidence viewer</DialogPrimitive.Title>
          <div className="absolute inset-x-0 top-0 z-10 flex items-center justify-between gap-2 bg-gradient-to-b from-[rgb(0_0_0/0.8)] to-transparent p-2 pt-[max(0.5rem,env(safe-area-inset-top))]">
            <span className="pl-2 text-sm" aria-live="polite">{at + 1} of {items.length}</span>
            {revision && <span role="status" className="rounded-md bg-[rgb(0_0_0/0.75)] px-2 py-1 text-sm">
              New revision <code>{revision.slice(0, 8)}</code>
            </span>}
            <DialogPrimitive.Close className={round} aria-label="Close the viewer"><XIcon /></DialogPrimitive.Close>
          </div>
          {items.length > 1 && (
            <>
              <button type="button" aria-label="Previous" disabled={at === 0} onClick={() => go(at - 1)}
                      className={round + " absolute top-1/2 left-3 z-10 hidden -translate-y-1/2 disabled:opacity-30 sm:flex"}><ChevronLeftIcon /></button>
              <button type="button" aria-label="Next" disabled={at === items.length - 1} onClick={() => go(at + 1)}
                      className={round + " absolute top-1/2 right-3 z-10 hidden -translate-y-1/2 disabled:opacity-30 sm:flex"}><ChevronRightIcon /></button>
            </>
          )}
          <div ref={track} data-testid="evidence-track"
               onScroll={(e) => { const el = e.currentTarget; setAt(Math.round(el.scrollLeft / el.clientWidth)); }}
               className="flex min-h-0 flex-1 snap-x snap-mandatory overflow-x-auto [scrollbar-width:none] [&::-webkit-scrollbar]:hidden">
            {items.map((one, i) => (
              <div key={one.id} className="relative flex h-full w-full shrink-0 snap-center items-center justify-center"
                   aria-hidden={i !== at} onClick={() => setLabels((on) => !on)}>
                {one.media_type.startsWith("image/") ? (
                  <img src={one.url} alt={one.caption || one.name} className="max-h-full max-w-full object-contain" />
                ) : (
                  <video src={one.url} controls preload="metadata" onClick={(e) => e.stopPropagation()}
                         className="max-h-full max-w-full" />
                )}
              </div>
            ))}
          </div>
          <div className="pointer-events-none absolute inset-x-0 bottom-0 z-10 flex max-h-1/2 flex-col gap-3 pb-3">
            {items.length > 1 && (
              <div className="flex justify-center gap-1.5" aria-hidden>
                {items.map((one, i) => <i key={one.id} className={"size-1.5 rounded-full " + (i === at ? "bg-[#fff]" : "bg-[rgb(255_255_255/0.35)]")} />)}
              </div>
            )}
            <div data-testid="evidence-label" hidden={!labels}
                 className="pointer-events-auto min-h-0 overflow-auto bg-[rgb(0_0_0/0.85)] px-4 py-2 pb-[max(0.5rem,env(safe-area-inset-bottom))] text-[15px] break-words">
              {item.caption || item.name}
              <EvidenceVersion item={item} className="mt-1 block text-[#fff] [&_strong]:text-[#fff]" />
              <span className="mt-0.5 block text-sm text-[rgb(255_255_255/0.70)]">{item.name}</span>
            </div>
          </div>
          {!labels && <p className="pointer-events-none absolute inset-x-0 bottom-8 text-center text-xs text-[rgb(255_255_255/0.60)]">Tap the picture for its caption</p>}
        </DialogPrimitive.Content>
      </DialogPrimitive.Portal>
    </DialogPrimitive.Root>
  );
}
