import { ArrowLeft, Search, X } from "lucide-react";
import { stationName, type Station } from "./line";
import { Pager } from "./decisions";
import { shade } from "./mark";
import { useMedia } from "../lib/use-media";

type SearchProps = {
  name: string;
  query: string;
  total: number;
  start: number;
  end: number;
  page: number;
  pages: number;
  onQuery(value: string): void;
  onPage(page: number): void;
  back(): void;
};

export function StationTools({ name, query, total, start, end, page, pages, onQuery, onPage, back }: SearchProps) {
  return (
    <header className="bench-station-tools">
      <button type="button" id="bench-back" className="bench-back" aria-label="Back to line" onClick={back}>
        <ArrowLeft size={15} />
        <span>{name}</span>
      </button>
      <label className="bench-search">
        <Search size={14} />
        <input
          id="bench-search"
          aria-label="Search station"
          type="search"
          placeholder="Search station"
          value={query}
          onChange={(e) => onQuery(e.target.value)}
          onKeyDown={(e) => {
            if (e.key !== "Escape") return;
            e.preventDefault();
            if (query) onQuery("");
            else back();
          }}
        />
        {query && (
          <button
            type="button"
            aria-label="Clear search"
            onClick={() => {
              onQuery("");
              document.getElementById("bench-search")?.focus();
            }}
          >
            <X size={14} />
          </button>
        )}
      </label>
      <span role="status">{total ? start + "–" + end + " of " + total : "0 tickets"}</span>
      <Pager noun="tickets" index={page} total={pages} onChange={onPage} />
    </header>
  );
}

export function Follow({ station, follow }: { station: Station; follow(): void }) {
  return (
    <button type="button" className="bench-follow" onClick={follow}>
      Follow to {stationName[station]}
    </button>
  );
}

type KeyProps = {
  projects: { id: number; name: string; color: string; count: number }[];
  locked?: number;
  onLock(id?: number): void;
  onPreview(id?: number): void;
};

export function ProjectKey({ projects, locked, onLock, onPreview }: KeyProps) {
  // Each project's swatch is the hue its work is drawn in, on this plane.
  const light = useMedia("(prefers-color-scheme: light)");
  return (
    <div className="bench-key" role="group" aria-label="Highlight a project">
      {projects.map((p) => (
        <button
          key={p.id}
          type="button"
          aria-label={"Highlight " + p.name}
          aria-pressed={locked === p.id}
          aria-description={p.count + (p.count === 1 ? " ticket" : " tickets")}
          onPointerEnter={(e) => {
            if (e.pointerType === "mouse") onPreview(p.id);
          }}
          onPointerLeave={() => onPreview()}
          onFocus={(e) => {
            if (e.currentTarget.matches(":focus-visible")) onPreview(p.id);
          }}
          onBlur={() => onPreview()}
          onClick={() => {
            onPreview();
            onLock(locked === p.id ? undefined : p.id);
          }}
        >
          <i style={{ background: shade(p.color, light) }} />
          <span>{p.name}</span>
          <small>{p.count}</small>
        </button>
      ))}
    </div>
  );
}
