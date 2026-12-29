/* The ticket preview and list open the same gallery. Each comparison occupies one
   place. Keep its files fixed until close, even if the ticket refreshes underneath. */
import * as React from "react";
import * as DialogPrimitive from "@radix-ui/react-dialog";
import { ChevronLeftIcon, ChevronRightIcon, XIcon } from "lucide-react";
import type { Evidence } from "../lib/api";
import { type GalleryEntry, sourceLabel } from "../lib/evidence";
import { EvidenceComparison } from "./evidence-comparison";

type OpenGallery = { entries: GalleryEntry[]; start: number; trigger: HTMLElement };

export function useEvidenceViewer(entries: GalleryEntry[]) {
  const [gallery, setGallery] = React.useState<OpenGallery | null>(null);
  function open(start: number, trigger: HTMLElement) {
    history.pushState({ ...history.state, evidence: true }, "");
    setGallery({ entries, start, trigger });
  }
  React.useEffect(() => {
    if (!gallery) return;
    const close = () => setGallery(null);
    window.addEventListener("popstate", close);
    return () => window.removeEventListener("popstate", close);
  }, [gallery]);
  return { open, viewer: gallery && <EvidenceViewer {...gallery} /> };
}

const round = "flex size-11 shrink-0 items-center justify-center rounded-full outline-none hover:bg-[#ffffff26] focus-visible:ring-2 disabled:opacity-30";

function EvidenceViewer({ entries, start, trigger }: OpenGallery) {
  const track = React.useRef<HTMLDivElement>(null);
  const [at, setAt] = React.useState(start);
  const [labels, setLabels] = React.useState(false);
  const { item, comparison } = entries[at];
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
          onCloseAutoFocus={e => { e.preventDefault(); trigger.focus({ preventScroll: true }); }}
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
                {entry.comparison
                  ? i === at && <EvidenceComparison comparison={entry.comparison} />
                  : <SingleFile item={entry.item} active={i === at} toggle={() => setLabels(on => !on)} />}
              </div>
            ))}
          </div>
          {!comparison && <>
            {entries.length > 1 && (
              <div className={"pointer-events-none absolute inset-x-0 z-10 flex justify-center gap-1.5 " + (labels ? "bottom-24" : "bottom-3")} aria-hidden>
                {entries.map(({ item }, i) => <i key={item.id} className={"size-1.5 rounded-full " + (i === at ? "bg-[#fff]" : "bg-[#ffffff59]")} />)}
              </div>
            )}
            <div data-testid="evidence-label" hidden={!labels}
                 className="absolute inset-x-0 bottom-0 z-10 max-h-1/2 overflow-auto bg-gradient-to-t from-[#000d] to-transparent px-4 pt-8 pb-[max(1rem,env(safe-area-inset-bottom))] text-[15px] break-words">
              {item.caption || item.name}
              <span className="mt-0.5 block text-sm text-[#ffffffb3]">{[item.name, sourceLabel(item)].filter(Boolean).join(" · ")}</span>
            </div>
            {!labels && <p className="pointer-events-none absolute inset-x-0 bottom-8 text-center text-xs text-[#fff9]">Tap the picture for its caption</p>}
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
