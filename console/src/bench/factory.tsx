import { afterMergeSays } from "../components/after-merge";
import * as React from "react";
import type { HomeWork } from "../components/board";
import { ticketStateLabel } from "../components/ticket-state";
import type { Meta, Overview, TicketRow } from "../lib/api";
import { byPhase, inProgress, workingOn } from "../lib/board";
import { ticketEnabled } from "../lib/modules";
import type { Loaded } from "../lib/use-loaded";
import type { Location, Peek } from "./attention";
import { matching, projectLine, stableLine, stationPage, type Line, type Piece } from "./line";
import { needKey } from "./decisions";
import { useSlots } from "./navigation";
import type { Part } from "./draw";
import type { Tile } from "./stage";

const DAY_MS = 24 * 60 * 60 * 1000;
const palette = ["#80ecd2", "#b6a3fc", "#a2ddae", "#91bcff", "#c0afff", "#a1d9ff", "#8aeadc", "#baa1fa"];
export const tint = (id: number) => palette[(id - 1) % palette.length];

/** Build both levels from the same Home reads. Only an explicit inspection needs ticket details. */
export function useFactory(
  { tickets, repositories, live, prefs }: HomeWork,
  overview: Loaded<Overview>,
  { modules }: Meta,
  place: Location,
  peek: Peek | null,
  placing: boolean,
  connected: boolean,
  gallery: boolean,
  capacity: number,
) {
  const [clock, refreshClock] = React.useReducer((n) => n + 1, 0);
  const { projects, rows, ideas, needs, lit, running, all, visible, byProject, nextExpiry } = React.useMemo(() => {
    const projects = [...(repositories.data?.projects ?? [])].sort(
      (a, b) => a.name.localeCompare(b.name) || a.id - b.id,
    );
    const rows = (tickets.data?.tickets ?? []).filter((t) => ticketEnabled(modules, t.kind));
    const ideas = rows.filter((t) => t.kind === "idea" && t.state !== "closed" && t.state !== "shelved");
    const needs = (overview.data?.needs_you ?? []).filter((n) => ticketEnabled(modules, n.ticket_kind));
    if (modules.reviews) {
      for (const t of overview.data?.suggested ?? []) {
        if (t.state === "draft")
          needs.push({
            ...t,
            ticket_kind: "ship",
            ticket_id: t.id,
            kind: "draft",
            since: t.created_at,
            next_step: "Suggested by " + t.review_key + ". Start this draft or open it to edit the details.",
          });
      }
    }
    const lit = new Set(needs.map((n) => n.ticket_id));
    const running = workingOn(live.error || live.stale ? [] : (live.data?.sessions ?? []));
    // Only the Bench projection ages out. After-merge updates must not restart the clock.
    const now = Date.now();
    let nextExpiry = Infinity;
    const all = inProgress(rows).filter((t) => {
      if (t.state !== "done") return true;
      const expires = Date.parse(t.phase_since ?? t.updated_at) + DAY_MS;
      if (!(expires > now)) return false;
      nextExpiry = Math.min(nextExpiry, expires);
      return true;
    });
    const visible = byPhase(all, prefs, Number.MAX_SAFE_INTEGER).flatMap((g) => g.tickets);
    const byProject = new Map<number, TicketRow[]>();
    for (const row of visible) {
      if (row.project_id === null) continue;
      const group = byProject.get(row.project_id) ?? [];
      group.push(row);
      byProject.set(row.project_id, group);
    }
    return { projects, rows, ideas, needs, lit, running, all, visible, byProject, nextExpiry };
  }, [
    clock,
    repositories.data,
    tickets.data,
    live.data,
    live.error,
    live.stale,
    overview.data,
    modules,
    prefs.drafts,
    prefs.done,
  ]);
  // Quiet factories may receive no live events between completions.
  React.useEffect(() => {
    if (!Number.isFinite(nextExpiry)) return;
    const timer = setTimeout(refreshClock, Math.max(0, Math.min(DAY_MS, nextExpiry - Date.now())));
    return () => clearTimeout(timer);
  }, [nextExpiry, clock]);
  // Only a single configured project skips the overview. Filters must never zoom in.
  const sole = projects.length === 1 ? projects[0] : undefined;
  const project =
    placing || gallery ? undefined : place.project === null ? sole : projects.find((p) => p.id === place.project);
  const combined = !placing && !gallery && !project && projects.length > 1 && !prefs.groupByProject;
  const onLine = !!project || combined;
  const station = onLine ? place.station : undefined;
  const shownProjects = placing ? projects : projects.filter((p) => byProject.has(p.id));
  const platforms = useSlots(
    ["projects", placing, prefs.drafts, prefs.done].join("/"),
    shownProjects.map((p) => p.id),
    place.projectsPage,
    10,
  );
  const sketches = useSlots(
    "ideas",
    ideas.map((t) => t.id),
    place.ideasPage ?? 0,
    6,
    peek?.idea ? peek.id : undefined,
  );
  const fresh = connected && ![live, tickets, repositories, overview].some((s) => s.error || s.stale || !s.data);
  const groups = React.useMemo(() => {
    const working = new Set<number>();
    for (const t of visible) {
      const s = running.get(t.id);
      if (
        s &&
        !t.waiting_on?.length &&
        !t.job_wait_since &&
        !t.build_wait_since &&
        !s.job_wait_since &&
        !s.build_wait_since
      )
        working.add(t.id);
    }
    return projectLine(visible, lit, working, fresh);
  }, [visible, running, lit, fresh]);
  const line = React.useMemo(() => {
    if (!project) return groups;
    const result: Line = new Map();
    for (const [key, pieces] of groups)
      result.set(
        key,
        pieces.filter((p) => p.row.project_id === project.id),
      );
    return result;
  }, [groups, project]);
  const scope = [project?.id, combined, prefs.drafts, prefs.done].join("/");
  const prior = React.useRef<{ scope: string; line: Line } | null>(null);
  const drawing = React.useMemo(
    () => stableLine(prior.current?.scope === scope ? prior.current.line : new Map(), line),
    [line, scope],
  );
  React.useLayoutEffect(() => {
    prior.current = { scope, line: drawing };
  }, [scope, drawing]);

  // Resolve inspection from the full list. Search and rendering are only projections.
  const queue = station ? line.get(station)! : [...line.values()].flat();
  const pieces = station === "up-next" && place.draftsOnly ? queue.filter((p) => p.row.state === "draft") : queue;
  const results = matching(
    pieces.map((p) => p.row),
    station ? (place.query ?? "") : "",
  );
  const page = gallery
    ? sketches
    : !onLine
      ? platforms
      : stationPage(
          results,
          station ? place.piecesPage : 0,
          station ? capacity : Math.max(1, results.length),
          peek?.id ?? place.piece,
        );
  function part(p: Piece): Part {
    const { row: t, station, need, active } = p;
    return {
      id: t.id,
      kind: t.kind,
      state: t.state,
      project: t.project_id!,
      station,
      need,
      active,
      queued: fresh && station === "checks" && t.check_activity === "queued",
    };
  }
  function ticket(p: Piece): Tile {
    const { row: t, need } = p;
    const waiting = running.get(t.id);
    const outcome = t.state === "done" && t.after_merge_state !== "passed" && afterMergeSays(t.after_merge_state);
    let status = t.state === "checks" ? "Checks" : ticketStateLabel(t.state);
    if (need) status = "Needs you";
    else if (modules.machines && waiting?.job_wait_since) status = "Waiting for machine";
    else if (waiting?.build_wait_since) status = "Waiting for image";
    else if (t.waiting_on?.length) status = "Waiting";
    else if (outcome) status = "Done · " + outcome;
    else if (p.station === "checks" && fresh) {
      if (p.active) status = "Checks running";
      else if (t.check_activity === "queued") status = "Checks queued";
      else if (t.check_activity === "failed") status = "Checks failed";
    }
    return {
      id: t.id,
      name: t.title,
      label: "Inspect " + t.title,
      ticketKey: t.key,
      description: [t.project, t.key, status].join(" · "),
      color: tint(t.project_id!),
      need,
      parts: [part(p)],
      detail: status,
    };
  }
  const byId = new Map(pieces.map((p) => [p.row.id, p]));
  const platformParts = new Map<number, Piece[]>();
  if (!onLine && !gallery) {
    for (const group of groups.values())
      for (const piece of group) {
        const projectId = piece.row.project_id!;
        const list = platformParts.get(projectId) ?? [];
        list.push(piece);
        platformParts.set(projectId, list);
      }
  }
  const tiles = page.visible.map((id): Tile | null => {
    if (id === null) return null;
    if (onLine) return ticket(byId.get(id)!);
    if (gallery) {
      const t = ideas.find((t) => t.id === id);
      if (!t) return null;
      const need = lit.has(id);
      const status = need ? "Needs you" : ticketStateLabel(t.state);
      return {
        id,
        name: t.title,
        label: "Inspect idea " + t.title,
        description: t.key + " · " + status,
        color: "#a1d9ff",
        need,
        parts: [{ id, kind: t.kind, state: t.state, need, active: fresh && running.has(id) }],
        detail: status,
      };
    }
    const p = projects.find((p) => p.id === id);
    if (!p) return null;
    const group = platformParts.get(id) ?? [];
    const requests = new Set(needs.filter((n) => n.project_id === id).map(needKey)).size;
    const active = group.filter((p) => p.active).length;
    const summary = [active ? active + " active" : "", requests ? requests + " need you" : ""]
      .filter(Boolean)
      .join(" · ");
    const representatives: Part[] = [];
    for (const station of groups.keys()) {
      const local = group.filter((p) => p.station === station);
      representatives.push(
        ...local
          .sort((a, b) => Number(b.active) - Number(a.active))
          .slice(0, 2)
          .map(part),
      );
    }
    return {
      id,
      name: p.name,
      label: (placing ? "Choose " : "Open ") + p.name,
      count: group.length,
      description: group.length + " tickets" + (summary ? " · " + summary : ""),
      color: tint(id),
      need: requests > 0,
      parts: representatives,
      detail: summary,
    };
  });
  return {
    projects,
    shownProjects,
    rows,
    ideas,
    needs,
    all,
    byProject,
    project,
    platforms,
    page,
    tiles,
    onLine,
    combined,
    drawing,
    station,
  };
}
