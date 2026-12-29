import type { ComponentType, ReactNode } from "react";
import type { BenchIdeaProps } from "../bench/composer";
import type { Sketch } from "../bench/draw";
import type { Adjusting } from "../components/adjustments";
import type { Place } from "../components/jump";
import type { SetupPage } from "../components/setup-pages";
import type { Page, Signed } from "../components/shell";
import type { Meta, Overview, Project, Settings, Ticket, TicketKind, NeedsYou } from "./api";

export type TicketPrototypes = {
  list: ReactNode;
  thumbnail: ReactNode;
  revision: (id?: number | null) => ReactNode;
};

type Screen = ComponentType<{ signed: Signed }>;
type Limit = ComponentType<{ settings: Settings; save: (changes: Partial<Settings>) => Promise<void> }>;
type Wait = ComponentType<{ since: string | null | undefined; className?: string }>;

export type BenchSketchProps = {
  signed: Signed; ticket: Ticket; onChanged: () => void; onPlan: (plan: Ticket) => void;
  onNext?: () => void;
  onClose: () => void; nav?: ReactNode; onInspect: (id:number) => void; need?: NeedsYou; stale: boolean;
};

/** Trusted UI shipped with this build. The Engine can switch a contribution off, never supply code. */
export type ConsoleModule = {
  name: string;
  page?: Page & { group: "Work" | "Runs" | "Record"; Screen: Screen };
  setup?: SetupPage & { group: "Projects" | "Modules" | "Preferences" | "Connections"; Screen: Screen };
  category?: "Execution and evidence" | "Discovery and improvement";
  Configure?: Screen;
  create?: Place & { menuLabel: string; icon: Page["icon"]; Screen: Screen };
  Detail?: ComponentType<{ signed: Signed; id: number }>;
  Home?: ComponentType<{ signed: Signed; overview: Overview; onChanged: () => void }>;
  BenchIdea?: ComponentType<BenchIdeaProps>;
  BenchSketch?: ComponentType<BenchSketchProps>;
  drawSketch?: Sketch;
  TimeLimit?: Limit;
  Limits?: Limit;
  ProjectMachines?: ComponentType<{ signed: Signed; project: Project }>;
  TicketBuilds?: ComponentType<{ signed: Signed; ticket: Ticket; onChanged: () => void }>;
  Previews?: ComponentType<{ ticket: Ticket; change: (request: () => Promise<{ ticket: Ticket }>) => Promise<void>;
    adjusting: Adjusting; children: (views: TicketPrototypes) => ReactNode }>;
  PrototypeFirst?: ComponentType<{ checked: boolean; disabled?: boolean; onChange: (on: boolean) => void }>;
  WaitLine?: Wait;
  WaitMark?: Wait;
};

export const installed = Object.values(import.meta.glob<ConsoleModule>("../modules/*/index.tsx", {
  eager: true, import: "default",
}));

/** The signed-in Console can only show features present on both sides. */
export function available(modules: Meta["modules"]) {
  return Object.fromEntries(installed.map(({ name }) => [name, Boolean(modules[name])]));
}

/** Navigation, the jump box, historical links and direct visits share the same decision. */
export function pageEnabled(modules: Meta["modules"], address: string) {
  const path = address.split(/[?#]/)[0];
  const owner = installed.find(({ page, setup, create }) => setup?.to === path || create?.to === path ||
    (page && (page.to === path || path.startsWith(page.to + "/"))));
  return !owner || modules[owner.name];
}

export function ticketEnabled(modules: Meta["modules"], kind?: TicketKind) {
  if (kind === "idea" || kind === "plan") return modules.ideas;
  if (kind === "review") return modules.reviews;
  return true;
}
