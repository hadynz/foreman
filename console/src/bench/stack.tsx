import * as React from "react";
import { onPhone } from "./sheet";

type Neighbour = { title: string; key: string; project: string | null; summary?: string };
type Stack = {
  index: number;
  total: number;
  item: (index: number) => Neighbour | undefined;
  onChange: (index: number) => void;
};

export const CardStack = React.createContext<{
  full: boolean;
  setFull: (full: boolean) => void;
  stack: Stack | null;
}>({ full: false, setFull: () => {}, stack: null });

// Only the front card owns a live subscription, form and focus. Reveal the
// neighbouring row from the Bench while dragging, then let normal navigation load it.
export function Deck({ children, active, round }: {
  children: React.ReactNode;
  active: boolean;
  round: boolean;
}) {
  const context = React.useContext(CardStack);
  const stack = active ? context.stack : null;
  const drag = React.useRef<{ id: number; x: number; y: number; offset: number } | null>(null);
  const [direction, setDirection] = React.useState(0);
  const neighbour = direction && stack ? stack.item(stack.index + direction) : null;
  const depth = Math.min(2, (stack?.total ?? 1) - 1);

  function start(e: React.PointerEvent<HTMLDivElement>) {
    if (!stack || !onPhone() || !e.isPrimary || e.button || e.currentTarget.hasAttribute("data-leaving") ||
        (e.target as Element).closest("a,button,input,textarea,select,[contenteditable],.bc-reply[data-open]")) return;
    drag.current = { id: e.pointerId, x: e.clientX, y: e.clientY, offset: 0 };
  }
  function move(e: React.PointerEvent<HTMLDivElement>) {
    const d = drag.current;
    if (!stack || !d || e.pointerId !== d.id) return;
    const el = e.currentTarget;
    const x = e.clientX - d.x;
    if (!el.hasAttribute("data-dragging")) {
      if (Math.abs(e.clientY - d.y) > Math.max(5, Math.abs(x))) {
        drag.current = null;
        return;
      }
      if (Math.abs(x) < 5) return;
      el.setPointerCapture(d.id);
      el.dataset.dragging = "";
    }
    const step = x < 0 ? 1 : -1;
    setDirection(step);
    const available = stack.index + step >= 0 && stack.index + step < stack.total;
    el.style.setProperty("--tilt", step > 0 ? "-2deg" : "2deg");
    d.offset = available ? x : x * 0.12;
    el.style.setProperty("--slide", d.offset + "px");
    el.style.setProperty("--lift", String(available ? Math.min(1, Math.abs(x) / (0.65 * el.clientWidth)) : 0));
  }
  async function finish(e: React.PointerEvent<HTMLDivElement>) {
    const d = drag.current;
    if (!d || d.id !== e.pointerId) return;
    drag.current = null;
    const el = e.currentTarget;
    delete el.dataset.dragging;
    const next = (stack?.index ?? 0) - Math.sign(d.offset);
    if (stack && e.type === "pointerup" && Math.abs(d.offset) >= el.clientWidth / 4 && stack.item(next)) {
      if (!matchMedia("(prefers-reduced-motion: reduce)").matches) {
        el.dataset.leaving = "";
        el.style.setProperty("--slide", Math.sign(d.offset) * (el.clientWidth + 28) + "px");
        el.style.setProperty("--lift", "1");
        const front = el.querySelector<HTMLElement>(".bench-preview")!;
        await Promise.allSettled(front.getAnimations().map(a => a.finished));
        if (!el.isConnected) return;
        el.dataset.leaving = "behind";
        el.style.setProperty("--slide", "0px");
        await Promise.allSettled(front.getAnimations().map(a => a.finished));
        if (!el.isConnected) return;
        delete el.dataset.leaving;
      }
      stack.onChange(next);
    }
    el.style.removeProperty("--slide");
    el.style.removeProperty("--lift");
    setDirection(0);
  }
  return (
    <div className="bench-deck" data-depth={depth} data-full={context.full || undefined}
      data-round={round || undefined} onPointerDown={start} onPointerMove={move}
      onPointerUp={finish} onPointerCancel={finish}>
      {depth > 0 && (
        <div className="bench-under" aria-hidden inert>
          {neighbour && <>
            <strong>{neighbour.title}</strong>
            <div className="bench-meta">{neighbour.project ?? "Idea"} · {neighbour.key}</div>
            <p>{neighbour.summary}</p>
          </>}
        </div>
      )}
      {children}
    </div>
  );
}
