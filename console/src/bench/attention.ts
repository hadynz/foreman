import type { Station } from "./line";

export type Location = {
  project: number | null;
  ideasPage?: number;
  projectsPage: number;
  piecesPage: number;
  station?: Station;
  draftsOnly?: boolean;
  // Search travels with browser history, never with saved Home preferences.
  query?: string;
  // An inspected ticket can move to another page on resize.
  piece?: number;
  trigger: string;
};
export type Peek = {
  id: number;
  origin: Location;
  pinned: boolean;
  idea?: boolean;
  decision?: string;
  related?: boolean;
};
export const CLOSE_MS = 12_000,
  FOLD_MS = 30_000;
export function deadlines(ms: number, inspecting: boolean, held: boolean) {
  return { close: !held && inspecting && ms >= CLOSE_MS, fold: !held && ms >= FOLD_MS };
}
