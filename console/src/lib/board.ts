/* The tickets in progress on Home, worked out from the Engine's list of tickets: which phases there are and in what
   order, which tickets are in each, and what the owner chose to see. Nothing here draws anything. */
import * as React from "react";
import type { SessionRow, TicketRow, TicketState } from "./api";

/** The phases a ticket travels through, in order. Closed and shelved tickets are in none of them. */
export const PHASES: TicketState[] = ["draft", "ready", "working", "needs_owner", "checks", "approval", "done"];

export const DONE_FIRST = 10; // how many done tickets are shown to begin with
export const DONE_MORE = 20;  // how many more each "Show more" adds

/** `drafts` and `done` say whether those two phases are shown, on the Bench and By stage alike. `project` is the one
    project By stage shows, or null for all of them. `groupByProject` gives each project its own platform on the
    Bench. Home is always the Bench: a view saved by an older version, which chose between the Bench and the board,
    is ignored, and the board is its own page (By stage). */
export type BoardPrefs = { drafts: boolean; done: boolean; project: number | null; groupByProject: boolean };

const KEY = "factory.home.tickets"; // the one place on this device the choices are kept

/** What was saved: only the choices the owner made themselves. Anything else on the device is ignored. */
function saved(): Partial<BoardPrefs> {
  try {
    const raw: unknown = JSON.parse(localStorage.getItem(KEY) ?? "null");
    if (typeof raw !== "object" || raw === null) return {};
    const { drafts, done, project, groupByProject } = raw as Record<string, unknown>;
    return {
      ...(typeof groupByProject === "boolean" ? { groupByProject } : {}),
      ...(typeof drafts === "boolean" ? { drafts } : {}),
      ...(typeof done === "boolean" ? { done } : {}),
      ...(typeof project === "number" || project === null ? { project } : {}),
    };
  } catch {
    return {}; // no storage on this device, or something else's words under the key
  }
}

/** The owner's choices for the tickets in progress, remembered on the device. `change` takes the ones to change. */
export function useBoardPrefs(): [BoardPrefs, (change: Partial<BoardPrefs>) => void] {
  const [chosen, setChosen] = React.useState(saved);
  const prefs: BoardPrefs = {
    drafts: chosen.drafts ?? false,
    done: chosen.done ?? true,
    project: chosen.project ?? null,
    groupByProject: chosen.groupByProject ?? false,
  };
  function change(changes: Partial<BoardPrefs>) {
    const next = { ...chosen, ...changes };
    setChosen(next);
    try {
      localStorage.setItem(KEY, JSON.stringify(next));
    } catch {
      // a device that keeps nothing still shows the choice until the page is left
    }
  }
  return [prefs, change];
}

/** The tickets that can be in progress: ship and plan tickets in one of the phases. Ideas have a page of their own. */
export const inProgress = (tickets: TicketRow[]) =>
  tickets.filter((t) => (t.kind === "ship" || t.kind === "plan") && PHASES.includes(t.state));

/** The projects those tickets belong to, by name. */
export function projectsOf(tickets: TicketRow[]): { id: number; name: string }[] {
  const names = new Map<number, string>();
  for (const t of tickets) if (t.project_id !== null && t.project !== null) names.set(t.project_id, t.project);
  return [...names].map(([id, name]) => ({ id, name })).sort((a, b) => a.name.localeCompare(b.name));
}

/** One phase and its tickets. `tickets` are the ones to show; `total` counts the ones not shown too. */
export type PhaseGroup = { state: TicketState; tickets: TicketRow[]; total: number };

/** The phases to show, in order, each with its tickets. `tickets` come from the Engine newest first, and stay so,
    except up next: those are in the order the Engine starts them, priority ones and then the oldest. Of the done
    ones only the newest `doneShown` are given. */
export function byPhase(tickets: TicketRow[], show: { drafts: boolean; done: boolean }, doneShown: number): PhaseGroup[] {
  return PHASES.filter((state) => (state !== "draft" || show.drafts) && (state !== "done" || show.done)).map((state) => {
    const all = tickets.filter((t) => t.state === state);
    if (state === "ready") all.sort((a, b) => Number(b.priority) - Number(a.priority) || a.id - b.id);
    return { state, tickets: state === "done" ? all.slice(0, doneShown) : all, total: all.length };
  });
}

/** The session working on each ticket right now, by the ticket's id. `sessions` come newest first. */
export function workingOn(sessions: SessionRow[]): Map<number, SessionRow> {
  const by = new Map<number, SessionRow>();
  for (const s of sessions) if (s.state === "working" && !by.has(s.ticket_id)) by.set(s.ticket_id, s);
  return by;
}
