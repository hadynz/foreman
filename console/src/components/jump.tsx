/* The jump box: "Search or jump to", in the bar over every page and under ⌘K (Ctrl K elsewhere). It goes to a page
   by its name or by a word for what is on it, or to a ticket by its key or its title. The tickets are read once,
   when it opens, through the route the Tickets page uses. A ticket says its project, and its repository where the
   project has several. The arrow keys move the choice and Enter goes there. */
import * as React from "react";
import { SearchIcon } from "lucide-react";
import { ticketEnabled } from "../lib/modules";
import { api, ticketPath, type Meta, type TicketKind, type TicketRow } from "../lib/api";
import { repoName, useSeveralRepos } from "../lib/projects";
import { navigate } from "../lib/router";
import { useLoaded } from "../lib/use-loaded";
import { cn } from "../lib/utils";
import { Dialog, DialogContent, DialogTitle } from "./ui/dialog";

const NAME = "Search or jump to";
const MOST = 30; // how many tickets are listed at once
const KINDS: Record<TicketKind, string> = { ship: "Ticket", plan: "Plan", idea: "Idea", review: "Run review" };
const onAMac = () => /Mac|iPhone|iPad/.test(navigator.platform);

/** Somewhere the box can go. `words`: what else finds it, in lower case, such as the settings on a page. */
export type Place = { to: string; label: string; words?: string };
type Found = Place & { mark?: string; note: string };

/** The tickets a query finds: by key or by title, a key that matches whole first, then one that starts with it.
    `several` says whether a project has several repositories. */
function matching(tickets: TicketRow[], q: string, several: (projectId: number | null) => boolean): Found[] {
  if (!q) return [];
  const rank = (t: TicketRow) => {
    const key = t.key.toLowerCase();
    return key === q || key === `#${q}` ? 0 : key.startsWith(q) ? 1 : key.includes(q) ? 2 : 3;
  };
  return tickets
    .filter((t) => t.key.toLowerCase().includes(q) || t.title.toLowerCase().includes(q))
    .sort((a, b) => rank(a) - rank(b))
    .slice(0, MOST)
    .map((t) => ({
      to: ticketPath(t.kind, t.id), label: t.title, mark: t.kind === "idea" ? undefined : t.key,
      note: [KINDS[t.kind] ?? t.kind, t.project, several(t.project_id) && t.repo ? repoName(t.repo) : null]
        .filter(Boolean).join(" · "),
    }));
}

/** The button in the bar that opens the box, and the box. `places`: the pages it can go to. */
export function Jump({ modules, places, onSignedOut, className }: { modules: Meta["modules"]; places: Place[]; onSignedOut: () => void; className?: string }) {
  const [open, setOpen] = React.useState(false);
  React.useEffect(() => {
    const pressed = (e: KeyboardEvent) => {
      if (!(e.metaKey || e.ctrlKey) || e.altKey || e.shiftKey || e.key.toLowerCase() !== "k") return;
      e.preventDefault();
      setOpen((was) => !was);
    };
    window.addEventListener("keydown", pressed);
    return () => window.removeEventListener("keydown", pressed);
  }, []);
  return (
    <>
      <button type="button" onClick={() => setOpen(true)} aria-keyshortcuts="Meta+K Control+K"
              className={cn(
                "h-7 w-56 shrink items-center gap-2 rounded-md border border-border bg-card px-2 text-sm text-muted-foreground outline-none",
                "hover:bg-accent/50 focus-visible:border-ring focus-visible:ring-[3px] focus-visible:ring-ring/50",
                className)}>
        <SearchIcon className="size-3.5 shrink-0" aria-hidden />
        <span className="min-w-0 truncate">{NAME}</span>
        <kbd aria-hidden className="ml-auto shrink-0 rounded-sm border border-border px-1 font-mono text-xs">
          {onAMac() ? "⌘K" : "Ctrl K"}
        </kbd>
      </button>
      <Dialog open={open} onOpenChange={setOpen}>
        <DialogContent showCloseButton={false} aria-describedby={undefined}
                       className="top-[12%] translate-y-0 gap-0 overflow-hidden p-0 sm:max-w-xl sm:p-0">
          <DialogTitle className="sr-only">{NAME}</DialogTitle>
          <Finder modules={modules} places={places} onSignedOut={onSignedOut} onDone={() => setOpen(false)} />
        </DialogContent>
      </Dialog>
    </>
  );
}

/** What is inside the box. It is made when the box opens, so every opening starts empty and reads the tickets. */
function Finder({ modules, places, onSignedOut, onDone }: { modules: Meta["modules"]; places: Place[]; onSignedOut: () => void; onDone: () => void }) {
  const tickets = useLoaded(api.tickets, onSignedOut);
  const several = useSeveralRepos(onSignedOut);
  const [query, setQuery] = React.useState("");
  const [at, setAt] = React.useState(0); // which of the found is chosen
  const list = React.useRef<HTMLUListElement>(null);
  const id = React.useId();

  const q = query.trim().toLowerCase();
  const found: Found[] = React.useMemo(() => [
    ...places.filter((place) => !q || place.label.toLowerCase().includes(q) || place.words?.includes(q))
      .map((place) => ({ ...place, note: "Page" })),
    ...matching(tickets.data?.tickets.filter((t) => ticketEnabled(modules, t.kind)) ?? [], q, several),
  ], [modules, places, tickets.data, q, several]);
  const chosen = Math.min(at, found.length - 1);

  // The chosen one stays in view as the arrow keys move it.
  React.useEffect(() => {
    list.current?.querySelector('[aria-selected="true"]')?.scrollIntoView({ block: "nearest" });
  }, [chosen, found]);

  function go(place: Place | undefined) {
    if (!place) return;
    onDone();
    navigate(place.to);
  }

  function pressed(e: React.KeyboardEvent) {
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      if (found.length === 0) return;
      setAt((chosen + (e.key === "ArrowDown" ? 1 : found.length - 1)) % found.length);
    } else if (e.key === "Enter") {
      e.preventDefault();
      go(found[chosen]);
    }
  }

  return (
    <div className="flex max-h-[70dvh] flex-col">
      <label className="flex h-12 shrink-0 items-center gap-2 border-b border-border px-3 text-muted-foreground sm:h-10">
        <SearchIcon className="size-4 shrink-0" aria-hidden />
        <input role="combobox" aria-label={NAME} aria-expanded aria-controls={`${id}-found`} aria-autocomplete="list"
               aria-activedescendant={found.length > 0 ? `${id}-${chosen}` : undefined}
               autoComplete="off" autoCapitalize="none" autoCorrect="off" spellCheck={false}
               placeholder="A page, or a ticket's key or title" value={query}
               onChange={(e) => { setQuery(e.target.value); setAt(0); }} onKeyDown={pressed}
               className="h-full min-w-0 flex-1 bg-transparent text-base text-foreground outline-none placeholder:text-muted-foreground" />
      </label>
      <ul ref={list} id={`${id}-found`} role="listbox" aria-label="Found" className="min-h-0 flex-1 overflow-y-auto p-1">
        {found.map((place, n) => (
          <li key={place.to} id={`${id}-${n}`} role="option" aria-selected={n === chosen}
              onMouseMove={() => { if (n !== chosen) setAt(n); }} onClick={() => go(place)}
              className={cn("flex min-h-11 cursor-default items-center gap-2.5 rounded-sm px-2 py-1 sm:min-h-8",
                n === chosen && "bg-accent")}>
            {place.mark && <span className="shrink-0 font-mono text-sm text-muted-foreground">{place.mark}</span>}
            <span className="min-w-0 flex-1 truncate">{place.label}</span>
            <span className="shrink-0 text-sm text-muted-foreground">{place.note}</span>
          </li>
        ))}
      </ul>
      <p role="status" className="shrink-0 border-t border-border px-3 py-1.5 text-sm text-muted-foreground">
        {tickets.error ? tickets.error
          : found.length === 0 ? (tickets.data ? "Nothing matches." : "Loading the tickets…")
          : !q ? "Type to find a ticket by its key or its title."
          : !tickets.data ? "Loading the tickets…"
          : `${found.length} found`}
      </p>
    </div>
  );
}
