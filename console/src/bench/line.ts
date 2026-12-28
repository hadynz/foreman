import type { TicketRow, TicketState } from "../lib/api";

export const stations = ["up-next", "build", "question", "checks", "approval", "done"] as const;
export type Station = (typeof stations)[number];
export const stationName: Record<Station, string> = {
  "up-next": "Up next",
  build: "Build",
  question: "Question",
  checks: "Checks",
  approval: "Approval",
  done: "Done",
};
const location: Record<TicketState, Station | null> = {
  draft: "up-next",
  ready: "up-next",
  working: "build",
  needs_owner: "question",
  checks: "checks",
  approval: "approval",
  done: "done",
  closed: null,
  shelved: null,
};
export const stationOf = (state: TicketState) => location[state];
export type Piece = { row: TicketRow; station: Station; need: boolean; active: boolean; slot?: number };
export type Line = Map<Station, Piece[]>;

/** Work stays in queue order for navigation. Activity and attention are independent of where it sits. */
export function projectLine(
  rows: readonly TicketRow[],
  needs: ReadonlySet<number>,
  working: ReadonlySet<number>,
  fresh: boolean,
): Line {
  const groups: Line = new Map(stations.map((s) => [s, []]));
  const seen = new Set<number>();
  for (const row of rows) {
    const station = stationOf(row.state);
    if (!station || row.project_id === null || seen.has(row.id) || (row.kind !== "ship" && row.kind !== "plan"))
      continue;
    seen.add(row.id);
    const need = needs.has(row.id);
    const active =
      fresh &&
      ((station === "build" && row.kind === "ship" && working.has(row.id)) ||
        (station === "checks" && row.check_activity === "running"));
    groups.get(station)!.push({ row, station, need, active });
  }
  return groups;
}

/** Fill vacated positions first. A late response or a title change cannot reshuffle the rail. */
export function stableLine(previous: Line, groups: Line): Line {
  const next: Line = new Map();
  for (const [station, pieces] of groups) {
    const prior = new Map((previous.get(station) ?? []).map((p, i) => [p.row.id, p.slot ?? i]));
    const occupied = new Set<number>();
    const settled: Piece[] = [],
      arrivals: Piece[] = [];
    for (const piece of pieces) {
      const slot = prior.get(piece.row.id);
      if (slot === undefined) arrivals.push(piece);
      else {
        occupied.add(slot);
        settled.push({ ...piece, slot });
      }
    }
    const priority = (p: Piece) => Number(p.need) * 2 + Number(p.active);
    let slot = 0;
    for (const piece of arrivals.sort((a, b) => priority(b) - priority(a))) {
      while (occupied.has(slot)) slot++;
      settled.push({ ...piece, slot: slot++ });
    }
    next.set(
      station,
      settled.sort((a, b) => a.slot! - b.slot!),
    );
  }
  return next;
}

export function matching(rows: TicketRow[], query: string) {
  const term = query.trim().toLowerCase();
  return term
    ? rows.filter((t) => [t.key, t.title, t.project ?? ""].some((s) => s.toLowerCase().includes(term)))
    : rows;
}

export function stationPage(rows: TicketRow[], requested: number, size: number, selected?: number) {
  const all = rows.map((t) => t.id);
  const pages = Math.max(1, Math.ceil(all.length / size));
  const locate = (id: number) => Math.max(0, Math.floor(all.indexOf(id) / size));
  const page = selected !== undefined && all.includes(selected) ? locate(selected) : Math.min(requested, pages - 1);
  return {
    all,
    pages,
    page,
    ordinal: page,
    locate,
    prior: page > 0 ? page - 1 : undefined,
    next: page + 1 < pages ? page + 1 : undefined,
    visible: all.slice(page * size, (page + 1) * size),
  };
}
