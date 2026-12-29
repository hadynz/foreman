/* Prototypes the agent published, opened on demand in one full-screen viewer. They run in a sandbox
   without the Console's own origin: a prototype cannot reach the owner's sign-in.

   A prototype may send back adjustments: named settings the owner changed while trying it. The page that shows the
   frames keeps them (`useAdjustments`), shows them beside its reply boxes (`StagedAdjustments`), and sends them with
   the owner's next reply. */
import * as React from "react";
import { ArrowLeftIcon, ExpandIcon, XIcon } from "lucide-react";
import type { Adjusting } from "../../components/adjustments";
import type { TicketPrototypes } from "../../lib/modules";
import { Revision, Thumbnail } from "./rounds";
import type { Adjustments, Preview } from "../../lib/api";
import { useLocation } from "../../lib/router";
import type { Change_ } from "../../pages/ticket";
import type { Ticket } from "../../lib/api";
import { Agreement, Sharing } from "./sharing";
import { when } from "../../lib/utils";

type Value = Adjustments[string];
const plain = (value: unknown): value is Value =>
  typeof value === "boolean" || (typeof value === "number" && Number.isFinite(value)) ||
  (typeof value === "string" && !value.includes("\n"));

/** Optional on tickets. The viewer stays mounted across changes to the question and discussion. */
type Controls = { ticket: Ticket; change: Change_; adjusting: Adjusting };

export function Previews({ adjusting, ticket, change, children }: Controls & {
  children: (views: TicketPrototypes) => React.ReactNode;
}) {
  const { show, viewer } = useIdeaViewer(adjusting);
  const items = adjusting.previews;
  const asked = items.find((item) => item.id === adjusting.questionId);
  return (
    <>
      {children({
        list: <PrototypeList ticket={ticket} adjusting={adjusting} change={change} show={show} />,
        thumbnail: asked && <Thumbnail key={asked.id} item={asked} show={show} />,
        revision: (id) => {
          const item = items.find((p) => p.id === id);
          return item && <Revision item={item} show={show} />;
        },
      })}
      {viewer}
    </>
  );
}

export function PrototypeList({ ticket, adjusting, change, show }: Controls & { show: (id: number) => void }) {
  const items = ticket.previews;
  const current = ticket.designs?.[0];
  return (
    <ul className="space-y-2">
      {!!current?.preview_id && current.ticket_id !== ticket.id && (
        <li className="rounded-md border border-border p-3 text-sm">
          Agreed design from {current.kind} · Revision {current.rev} · {current.title}
          <Agreement ticket={ticket} change={change} />
        </li>
      )}
      {[...items].reverse().map((item) => (
        <li key={item.id} id={`prototype-${item.id}`} className="rounded-md border border-border">
          <button type="button" onClick={() => show(item.id)}
                  className="flex min-h-11 w-full items-center gap-2 p-3 text-left text-sm hover:bg-background">
            <span className="min-w-0 flex-1 break-words">
              <span className="font-semibold">Rev {item.rev}{item.selected ? " · Selected" : ""}</span> · {item.title}
            </span>
            <ExpandIcon className="size-4 shrink-0" />
          </button>
          <p className="px-3 pb-2 text-xs text-muted-foreground">
            {item.id === current?.preview_id ? "Agreed design" : "Prototype only"}
          </p>
          <details>
            <summary className="cursor-pointer px-3 py-2 text-xs text-muted-foreground">Links and sharing</summary>
            <div className="space-y-1 px-3 pb-2 text-sm">
              <p>Published {when(item.created_at)}</p>
              <a href={item.path} target="_blank" rel="noreferrer" className="text-primary underline">Open in a new tab</a>
            </div>
            <Sharing item={item}>
              <Agreement key={current?.id ?? 0} item={item} ticket={ticket} change={change}
                         staged={adjusting.staged[item.id]} />
            </Sharing>
          </details>
        </li>
      ))}
    </ul>
  );
}

type Viewer = Pick<Adjusting, "previews" | "frame" | "frameOf" | "heard"> & { restore?: Adjustments };

function usePrototypeMessages(adjusting?: Viewer) {
  const restore = adjusting?.restore;
  const frameOf = adjusting?.frameOf;
  const heard = adjusting?.heard;
  React.useEffect(() => {
    if (!frameOf || !heard) return;
    const listen = (event: MessageEvent) => {
      // A prototype's origin is "null", which says nothing: it is told by the frame the message came from.
      const preview = frameOf(event.source);
      const data: unknown = event.data;
      if (preview === null || typeof data !== "object" || data === null) return;
      const { source, type, adjustments } = data as Record<string, unknown>;
      if (source !== "factory-prototype" || (type !== "ready" && type !== "staged")) return;
      if (typeof adjustments !== "object" || adjustments === null) return;
      if (type === "ready" && restore && event.source) {
        (event.source as Window).postMessage({ source: "factory-console", type: "apply", adjustments: restore }, "*");
        return;
      }
      // Only plain names and values are kept, whatever the prototype sent.
      heard(preview, Object.fromEntries(Object.entries(adjustments).filter(([, value]) => plain(value))) as Adjustments);
    };
    window.addEventListener("message", listen);
    return () => window.removeEventListener("message", listen);
  }, [frameOf, heard, restore]);
}

/** A ticket or idea opens a revision from several places. Mount it only on first use, then keep
    that one frame so closing it preserves its navigation and independently staged settings. */
export function useIdeaViewer(adjusting: Viewer) {
  usePrototypeMessages(adjusting);
  const linked = Number(useLocation().search.get("prototype"));
  const target = adjusting.previews.find((p) => p.id === linked)?.id;
  const [opened, setOpened] = React.useState<number[]>([]);
  const [current, setCurrent] = React.useState<number>();
  function show(id: number) {
    setOpened((ids) => ids.includes(id) ? ids : [...ids, id]);
    setCurrent(id);
  }
  React.useEffect(() => { if (target) show(target); }, [target]);
  const close = React.useCallback(() => setCurrent(undefined), []);
  const viewer = adjusting.previews.filter((p) => opened.includes(p.id)).map((item) => (
    <div key={item.id} hidden={current !== item.id}>
      <PrototypePanel item={item} frame={adjusting.frame} viewer={{ active: current === item.id, close }} />
    </div>
  ));
  return { show, viewer, active: current !== undefined };
}

function PrototypePanel({ item, frame, viewer }: {
  item: Preview; frame?: Adjusting["frame"]; viewer: { active: boolean; close: () => void };
}) {
  const src = location.origin + item.path;
  const { active: full, close } = viewer;
  const el = React.useRef<HTMLIFrameElement | null>(null);
  React.useEffect(() => {
    if (!full) return;
    const key = (e: KeyboardEvent) => { if (e.key === "Escape") close(); };
    window.addEventListener("keydown", key);
    const previous = document.activeElement;
    const overflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => {
      window.removeEventListener("keydown", key);
      document.body.style.overflow = overflow;
      if (previous instanceof HTMLElement) previous.focus({ preventScroll: true });
    };
  }, [full, close]);
  // The prototype's own script (factory.js) steps back through its screens when told to. One without it ignores this.
  const back = () => el.current?.contentWindow?.postMessage({ source: "factory-console", type: "back" }, "*");
  return (
    <>
      <PrototypeFrame id={item.id} src={src} title={`Prototype: ${item.title}`} frame={frame} el={el} />
      {full && (
        <>
          <div role="dialog" aria-label={`Prototype: ${item.title}`} data-testid="prototype-banner"
               className="fixed inset-x-0 top-0 z-50 flex items-center gap-2 px-2 pt-[max(0.375rem,env(safe-area-inset-top))] pb-1.5 text-[#1a1300] [background:repeating-linear-gradient(-45deg,#f5b301_0_14px,#e0a200_14px_28px)]">
            <button type="button" onClick={back} aria-label="Back to the previous screen"
                    className="flex h-11 min-w-11 items-center gap-1 rounded-lg bg-[#1a1300] px-3 text-sm font-semibold text-[#fff]">
              <ArrowLeftIcon className="size-4" /> Back
            </button>
            <p className="min-w-0 flex-1 text-sm leading-tight font-semibold">
              PROTOTYPE · not the real thing
              <small className="block truncate text-xs font-medium">{item.title} · revision {item.rev}</small>
            </p>
            <button type="button" onClick={close} aria-label="Close the prototype"
                    className="flex size-11 items-center justify-center rounded-lg bg-[#1a1300] text-[#fff]"><XIcon className="size-5" /></button>
          </div>
          <div aria-hidden className="pointer-events-none fixed inset-0 z-[51] border-[6px] border-[#f5b301]" />
        </>
      )}
    </>
  );
}

function PrototypeFrame({ id, src, title, frame, el }: {
  id: number; src: string; title: string; frame?: Adjusting["frame"]; el: React.MutableRefObject<HTMLIFrameElement | null>;
}) {
  const ref = React.useCallback((node: HTMLIFrameElement | null) => { el.current = node; frame?.(id, node); }, [frame, id, el]);
  return (
    /* Never add allow-same-origin: it would let the prototype act as this page. */
    <iframe ref={ref} src={src} title={title} sandbox="allow-scripts"
            className="fixed inset-x-0 top-[calc(3.5rem+env(safe-area-inset-top))] bottom-0 z-50 block h-[calc(100%-3.5rem-env(safe-area-inset-top))] w-full border-0 bg-background" />
  );
}
