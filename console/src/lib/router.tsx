/* A small router over the History API. No dependency: the Console has a handful of routes.

   Most addresses are a page. Setup's open over the page the owner is on, in place of none: that page stays behind,
   and leaving Setup returns to it. The page behind is kept with the history entry, so it is still known after the
   tab is loaded again. Among themselves Setup's addresses replace one another, so Setup is one step of the
   browser's history however many of its screens were looked at. */
import * as React from "react";

type Loc = { path: string; search: URLSearchParams };
const pathOf = (to: string) => to.split(/[?#]/)[0].replace(/\/+$/, "") || "/";
const read = (): Loc => ({ path: pathOf(location.pathname), search: new URLSearchParams(location.search) });
const listeners = new Set<() => void>();

/** Whether an address opens over the page the owner is on, and not in place of it. */
export const opensOver = (path: string) => path === "/setup" || path.startsWith("/setup/");

export function navigate(to: string, replace = false, state: unknown = null) {
  if (to === location.pathname + location.search + location.hash) return;
  if (opensOver(pathOf(to))) {
    // The window is not scrolled: the page behind stays where it was.
    if (opensOver(pathOf(location.pathname))) history.replaceState(history.state, "", to);
    else if (replace) history.replaceState(null, "", to);
    else history.pushState({ behind: location.pathname + location.search }, "", to);
  } else {
    history[replace ? "replaceState" : "pushState"](state, "", to);
    if (!replace) {
      window.scrollTo(0, 0);
      document.querySelector("[data-page-scroll]")?.scrollTo(0, 0);
    }
  }
  listeners.forEach((l) => l());
}

let leaving = false; // a step back has been asked for and has not happened yet

window.addEventListener("popstate", () => {
  leaving = false;
  listeners.forEach((l) => l());
});

/** The page an address that opens over one was opened from, or null when it was opened directly: typed, followed
    from a link outside the Console, or come back to from another site. */
export function behind(): string | null {
  const kept = history.state as { behind?: unknown } | null;
  return typeof kept?.behind === "string" ? kept.behind : null;
}

/** Leave what is open over a page: back to the page it was opened from, or to Home when there is none. */
export function leave() {
  if (behind() === null) return navigate("/", true);
  if (leaving) return; // asked twice, as by Escape pressed twice: one step back, not two
  leaving = true;
  history.back();
}

/** An address as a place: its path, and what follows the "?". */
export function placeOf(to: string): Loc {
  const [before] = to.split("#");
  const at = before.indexOf("?");
  return { path: pathOf(before), search: new URLSearchParams(at < 0 ? "" : before.slice(at + 1)) };
}

const Fixed = React.createContext<Loc | null>(null);

/** What is inside reads this place as the address, whatever the browser's says: the page behind Setup. With null,
    the browser's own address is read. */
export function At({ place, children }: { place: Loc | null; children: React.ReactNode }) {
  return <Fixed value={place}>{children}</Fixed>;
}

/** Whether this is the page behind something that is open over it. */
export function useIsBehind() {
  return React.use(Fixed) !== null;
}

export function useLocation(): Loc {
  const fixed = React.use(Fixed);
  const [loc, setLoc] = React.useState(read);
  React.useEffect(() => {
    const l = () => setLoc(read());
    listeners.add(l);
    return () => void listeners.delete(l);
  }, []);
  return fixed ?? loc;
}

/** Match `/tickets/:id` against a path; returns the params or null. */
export function match(pattern: string, path: string): Record<string, string> | null {
  const p = pattern.split("/").filter(Boolean);
  const s = path.split("/").filter(Boolean);
  if (p.length !== s.length) return null;
  const out: Record<string, string> = {};
  for (let i = 0; i < p.length; i++) {
    if (p[i].startsWith(":")) out[p[i].slice(1)] = decodeURIComponent(s[i]);
    else if (p[i] !== s[i]) return null;
  }
  return out;
}

/** A link to another page of the Console, without a page load. */
export function Link({ to, state, ...props }: Omit<React.ComponentPropsWithRef<"a">, "href" | "onClick"> & { to: string; state?: unknown }) {
  return (
    <a href={to}
       onClick={(e) => {
         if (e.metaKey || e.ctrlKey || e.shiftKey || e.button !== 0) return;
         e.preventDefault();
         navigate(to, false, state);
       }}
       {...props} />
  );
}
