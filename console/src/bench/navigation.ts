import { onPhone } from "./sheet";
import { stations } from "./line";
import * as React from "react";
import { populatedPages, slots, windowOf } from "./projection";
import type { Location, Peek } from "./attention";

type Nav = { place: Location; peek: Peek | null };
const home: Location = { project: null, projectsPage: 0, piecesPage: 0, trigger: "bench-field" };
const id = (n: unknown) => typeof n === "number" && Number.isSafeInteger(n) && n > 0;
function valid(p: Location) {
  return (
    p &&
    (p.project === null || id(p.project)) &&
    (p.station === undefined || stations.includes(p.station)) &&
    (p.draftsOnly === undefined || typeof p.draftsOnly === "boolean") &&
    (p.query === undefined || typeof p.query === "string") &&
    (p.piece === undefined || id(p.piece)) &&
    [p.projectsPage, p.piecesPage, p.ideasPage ?? 0].every((n) => Number.isSafeInteger(n) && n >= 0) &&
    typeof p.trigger === "string" &&
    /^bench-[a-z0-9-]+$/.test(p.trigger)
  );
}
function restore(): Nav {
  const state = history.state?.bench;
  if (
    state &&
    valid(state.place) &&
    (!state.peek ||
      (id(state.peek.id) &&
        valid(state.peek.origin) &&
        typeof state.peek.pinned === "boolean" &&
        (state.peek.decision === undefined || typeof state.peek.decision === "string") &&
        (state.peek.idea === undefined || typeof state.peek.idea === "boolean") &&
        (state.peek.related === undefined || typeof state.peek.related === "boolean")))
  )
    return id(state.idea)
      ? { place: state.place, peek: { id: state.idea, idea: true, origin: state.place, pinned: false } }
      : state;
  return { place: home, peek: null };
}

export function useNavigation() {
  const [nav, set] = React.useState(restore);
  const [notice, tell] = React.useState("");
  const focus = React.useRef<string | null>(nav.peek ? nav.place.trigger : null);
  React.useLayoutEffect(() => {
    if (location.pathname === "/") history.replaceState({ ...history.state, bench: nav }, "", location.href);
  }, [nav]);
  React.useLayoutEffect(() => {
    if (!focus.current || location.pathname !== "/") return;
    const card = nav.peek && document.querySelector<HTMLButtonElement>(".bench-preview button:enabled");
    const trigger =
      document.querySelector<HTMLElement>("#" + CSS.escape(focus.current) + ":not(:disabled)") ??
      (nav.peek ? null : document.getElementById(nav.place.station ? "bench-search" : "bench-field"));
    // Each request mounts a fresh card. Keep the same arrow focused while it can
    // still advance, and fall back to the card when the end of the queue is reached.
    const el = nav.peek?.decision && !trigger?.matches(".bench-preview .bench-step button:enabled") ? card : (trigger ?? card);
    if (el) {
      // Restoring focus to the phone editor opens a full-screen sheet over the line.
      const target = el.id === "bench-field" && onPhone() ? el.closest<HTMLElement>(".bench") : el;
      target?.focus({ preventScroll: true });
      focus.current = null;
    }
  });
  const close = React.useCallback((missing = false) => {
    set((n) => {
      if (!n.peek) return n;
      const place = n.peek.origin;
      focus.current = missing ? "bench-field" : n.peek.origin.trigger;
      return { place, peek: null };
    });
    if (missing) tell("That item is no longer available here.");
  }, []);
  const removed = React.useCallback(() => close(true), [close]);
  function go(patch: Partial<Location> = {}) {
    tell("");
    set({ place: { ...nav.place, piece: undefined, ...patch }, peek: null });
  }
  function inspect(
    ticket: number,
    place: Location,
    origin: Location = place,
    options: Pick<Peek, "idea" | "decision" | "related"> = {},
  ) {
    tell("");
    set({ place, peek: { id: ticket, origin, pinned: false, ...options } });
  }
  // Changing the camera never remounts a preview or drops a reply.
  function reframe(place: Location) {
    tell("");
    set((n) => ({ place, peek: n.peek ? { ...n.peek, origin: place } : null }));
  }
  function reset() {
    focus.current = null;
    tell("");
    set({ place: home, peek: null });
  }
  return {
    ...nav,
    go,
    reframe,
    inspect,
    close,
    removed,
    tell,
    notice,
    focus,
    reset,
    pin: () => set((n) => (n.peek ? { ...n, peek: { ...n.peek, pinned: !n.peek.pinned } } : n)),
  };
}

/** Keep settled positions until a deliberate change of scope. A deleted page cannot strand the owner. */
export function useSlots(key: string, ids: number[], requested: number, size: number, selected?: number) {
  const prev = React.useRef({ key, ids: [] as (number | null)[] });
  const all = slots(prev.current.key === key ? prev.current.ids : [], ids);
  React.useLayoutEffect(() => {
    prev.current = { key, ids: all };
  });
  const populated = populatedPages(all, size);
  const index = selected === undefined ? -1 : all.indexOf(selected);
  const wanted = index >= 0 ? Math.floor(index / size) : requested;
  const page = populated.find((p) => p >= wanted) ?? populated[populated.length - 1];
  const ordinal = populated.indexOf(page);
  return {
    all,
    page,
    ordinal,
    pages: populated.length,
    prior: populated[ordinal - 1],
    next: populated[ordinal + 1],
    visible: windowOf(all, page, size),
    locate: (id: number) => Math.max(0, Math.floor(all.indexOf(id) / size)),
  };
}
