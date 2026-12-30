/* The ticket preview and list open the same gallery. Each comparison occupies one
   place. Keep the open file in place while the ticket refreshes its labels. */
import * as React from "react";
import * as DialogPrimitive from "@radix-ui/react-dialog";
import { ChevronLeftIcon, ChevronRightIcon, XIcon } from "lucide-react";
import { EvidenceVersion } from "./evidence-version";
import type { Evidence } from "../lib/api";
import { type GalleryEntry, sourceLabel } from "../lib/evidence";
import { EvidenceComparison, Output } from "./evidence-comparison";

type OpenGallery = {
  entries: GalleryEntry[]; start: number; design: boolean; restore: () => void;
};

export function useEvidenceViewer(entries: GalleryEntry[], revision?: string) {
  const [gallery, setGallery] = React.useState<OpenGallery | null>(null);
  function open(start: number, trigger: HTMLElement, design = false) {
    history.pushState({ ...history.state, evidence: true }, "");
    const row = trigger.closest<HTMLElement>("[data-criterion]");
    const page = trigger.closest<HTMLElement>("[data-page-scroll]");
    const top = page?.scrollTop;
    const viewport = window.scrollY;
    const restore = () => {
      // A new assessment can replace the original file link while its viewer is open.
      const target = trigger.isConnected ? trigger : row?.isConnected ? row : document.querySelector<HTMLElement>('[role="tab"][aria-selected="true"]');
      target?.focus({ preventScroll: true });
      if (page && top !== undefined) page.scrollTop = top;
      window.scrollTo({ top: viewport, behavior: "instant" });
    };
    setGallery({ entries, start, restore, design });
  }
  React.useEffect(() => {
    if (!gallery) return;
    const close = () => setGallery(null);
    window.addEventListener("popstate", close);
    return () => window.removeEventListener("popstate", close);
  }, [gallery]);
  if (!gallery) return { open, viewer: null };
  // A new After may consume a previously standalone Before. Preserve the original
  // positions for this visit, refreshing labels by ID and appending new entries.
  const latest = new Map(entries.map(entry => [entry.item.id, entry]));
  const updated = gallery.entries.map(entry => {
    const current = latest.get(entry.item.id);
    latest.delete(entry.item.id);
    return current ?? entry;
  });
  return { open, viewer: <EvidenceViewer {...gallery} entries={updated.concat([...latest.values()])} revision={revision} /> };
}

const round = "flex size-11 shrink-0 items-center justify-center rounded-full outline-none hover:bg-[#ffffff26] focus-visible:ring-2 disabled:opacity-30";

function EvidenceViewer({ entries, start, restore, revision, design }: OpenGallery & { revision?: string }) {
  const track = React.useRef<HTMLDivElement>(null);
  const [at, setAt] = React.useState(start);
  const [labels, setLabels] = React.useState(false);
  const [showDesign, selectDesign] = React.useState(design ? start : -1);
  const { item, comparison: baseline, design: reference } = entries[at];
  const comparison = reference && (showDesign === at || !baseline) ? reference : baseline;
  const output = !comparison && item.media_type === "text/plain";
  const video = item.media_type.startsWith("video/");
  const go = (n: number) => {
    if (n < 0 || n >= entries.length) return;
    const el = track.current!;
    el.scrollLeft = n * el.clientWidth;
    setAt(n);
  };
  React.useLayoutEffect(() => {
    const el = track.current!;
    el.scrollLeft = start * el.clientWidth;
  }, [start]);
  const closing = React.useRef(false);
  const arrows = entries.length > 1 && <>
    <button type="button" aria-label="Previous" disabled={at === 0} onClick={() => go(at - 1)}
            className={round + (comparison ? "" : " absolute top-1/2 left-3 z-10 hidden -translate-y-1/2 bg-[#ffffff26] sm:flex")}><ChevronLeftIcon /></button>
    <button type="button" aria-label="Next" disabled={at === entries.length - 1} onClick={() => go(at + 1)}
            className={round + (comparison ? "" : " absolute top-1/2 right-3 z-10 hidden -translate-y-1/2 bg-[#ffffff26] sm:flex")}><ChevronRightIcon /></button>
  </>;
  return (
    <DialogPrimitive.Root open onOpenChange={(open) => {
      if (!open && !closing.current) {
        closing.current = true;
        history.back();
      }
    }}>
      <DialogPrimitive.Portal>
        <DialogPrimitive.Overlay className="fixed inset-0 z-50 bg-[#000]" />
        <DialogPrimitive.Content
          aria-describedby={undefined}
          data-slot="evidence-viewer"
          className="fixed inset-0 z-50 flex flex-col bg-[#000] text-[#fff] outline-none"
          onCloseAutoFocus={e => { e.preventDefault(); restore(); }}
          onKeyDown={e => {
            if ((e.target as HTMLElement).closest('input,video,[role="slider"],pre')) return;
            if (e.key === "ArrowRight" || e.key === "ArrowLeft") {
              e.preventDefault();
              go(at + (e.key === "ArrowRight" ? 1 : -1));
            }
          }}
        >
          <DialogPrimitive.Title className="sr-only">Evidence viewer</DialogPrimitive.Title>
          <div className={"flex items-center gap-1 px-2 py-1 pt-[max(0.375rem,env(safe-area-inset-top))] " +
            (comparison ? "border-b border-[#ffffff26]" : "absolute inset-x-0 top-0 z-10 bg-gradient-to-b from-[#000c] to-transparent")}>
            {comparison && <strong className="min-w-0 flex-1 truncate pl-2 text-[15px]" title={comparison.title}>{comparison.title}</strong>}
            <span className="mr-auto px-2 text-sm" aria-live="polite">{at + 1} of {entries.length}</span>
            {comparison && arrows}
            <DialogPrimitive.Close className={round} aria-label="Close the viewer"><XIcon /></DialogPrimitive.Close>
          </div>
          {revision && <span role="status" className={"z-10 self-center rounded-md bg-[#000c] px-2 py-1 text-sm " +
              (comparison ? "" : "absolute top-3")}>New revision <code>{revision.slice(0, 8)}</code></span>}
          {!comparison && arrows}
          <div ref={track} data-testid="evidence-track"
               onScroll={e => {
                 const el = e.currentTarget;
                 if (el.clientWidth) setAt(Math.max(0, Math.min(entries.length - 1, Math.round(el.scrollLeft / el.clientWidth))));
               }}
               className={"flex min-h-0 flex-1 snap-x snap-mandatory [scrollbar-width:none] [&::-webkit-scrollbar]:hidden " +
                 (comparison ? "overflow-x-hidden" : "overflow-x-auto")}>
            {entries.map((entry, i) => (
              <div key={entry.item.id} inert={i !== at} className="relative flex h-full w-full shrink-0 snap-center items-center justify-center">
                {entry.comparison || entry.design
                  ? i === at && comparison && <div className="flex h-full w-full flex-col">
                    {reference && baseline && <div className="flex justify-center gap-1 pt-2 text-sm">
                      {[baseline, reference].map((option, j) => (
                        <button type="button" key={j} aria-pressed={comparison === option}
                                className="min-h-11 rounded-md px-3 aria-pressed:bg-[#333]"
                                onClick={() => selectDesign(j ? at : -1)}>{option.labels.join(" vs ")}</button>
                      ))}
                    </div>}
                    <div className="min-h-0 flex-1"><EvidenceComparison key={comparison.sides[0].id} comparison={comparison} /></div>
                  </div>
                  : entry.item.media_type === "text/plain" ? i === at && (
                    <div className="max-h-full w-full max-w-3xl space-y-3 overflow-y-auto px-5 py-16 text-sm [overflow-wrap:anywhere]">
                      <strong>{item.caption || item.name}</strong>
                      <EvidenceVersion item={item} className="block text-[#fff]" />
                      <Output file={item} />
                      <a className="inline-block py-2 underline" href={item.url} download={item.name}>Original · {item.name}</a>
                    </div>
                  ) : <SingleFile item={entry.item} active={i === at} toggle={() => setLabels(on => !on)} />}
              </div>
            ))}
          </div>
          {!comparison && !output && <>
            <div className={"pointer-events-none z-10 flex max-h-1/2 flex-col gap-3 pb-3 " +
              (video ? "shrink-0" : "absolute inset-x-0 bottom-0")}>
              {entries.length > 1 && (
                <div className="flex justify-center gap-1.5" aria-hidden>
                  {entries.map(({ item }, i) => <i key={item.id} className={"size-1.5 rounded-full " + (i === at ? "bg-[#fff]" : "bg-[rgb(255_255_255/0.35)]")} />)}
                </div>
              )}
              <div data-testid="evidence-label" hidden={!labels && !video}
                   className="pointer-events-auto min-h-0 overflow-auto bg-[rgb(0_0_0/0.85)] px-4 py-2 pb-[max(0.5rem,env(safe-area-inset-bottom))] text-[15px] break-words">
                {item.caption || item.name}
                <EvidenceVersion item={item} className="mt-1 block text-[#fff] [&_strong]:text-[#fff]" />
                <span className="mt-0.5 block text-sm text-[rgb(255_255_255/0.70)]">{[item.name, sourceLabel(item)].filter(Boolean).join(" · ")}</span>
              </div>
            </div>
            {!labels && item.media_type.startsWith("image/") && <p className="pointer-events-none absolute inset-x-0 bottom-8 text-center text-xs text-[rgb(255_255_255/0.60)]">Tap the picture for its caption</p>}
          </>}
        </DialogPrimitive.Content>
      </DialogPrimitive.Portal>
    </DialogPrimitive.Root>
  );
}

function SingleFile({ item, active, toggle }: { item: Evidence; active: boolean; toggle: () => void }) {
  const [missing, setMissing] = React.useState(false);
  const video = React.useRef<HTMLVideoElement>(null);
  React.useEffect(() => {
    const player = video.current;
    return () => player?.pause();
  }, [active]);
  if (missing) return <p role="status">File unavailable. <a className="underline" href={item.url} download={item.name}>{item.name}</a></p>;
  return (
    <div className="flex h-full w-full items-center justify-center" onClick={toggle}>
      {item.media_type.startsWith("image/")
        ? <img src={item.url} alt={item.caption || item.name} onError={() => setMissing(true)} className="max-h-full max-w-full object-contain" />
        : <video ref={video} src={item.url} controls preload="metadata" onClick={e => e.stopPropagation()}
                 onError={() => setMissing(true)} className="max-h-full max-w-full" />}
    </div>
  );
}
