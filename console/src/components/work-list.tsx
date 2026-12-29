import * as React from "react";
import { ChevronDownIcon, SquareCheckBigIcon, XIcon } from "lucide-react";
import type { TicketRow } from "../lib/api";
import { PHASES } from "../lib/board";
import { useMedia } from "../lib/use-media";
import { cn } from "../lib/utils";
import { BulkActions, type BulkAction } from "./bulk-actions";
import { ConfirmationSlot, useDismissConfirmation } from "./confirmation";
import { ticketStateSays } from "./ticket-state";
import { projectOf, statusOf, WorkRow } from "./work-row";
import { Alert } from "./ui/alert";
import { Button } from "./ui/button";
import { Empty, Rows } from "./ui/list";
import {
  ResponsiveDialog, ResponsiveDialogBody, ResponsiveDialogClose, ResponsiveDialogContent, ResponsiveDialogFooter,
  ResponsiveDialogHeader, ResponsiveDialogTitle, ResponsiveDialogTrigger,
} from "./ui/responsive-dialog";
import { Segmented, SegmentedItem } from "./ui/segmented";

type Field = "Status" | "Project" | "Assignee";
type Filters = Record<Field, string[]>;
const clear: Filters = { Status: [], Project: [], Assignee: [] };
const all = { Status: "All statuses", Project: "All projects", Assignee: "All assignments" };
const projectId = (t: TicketRow) => String(t.in_project?.project_id ?? t.project_id ?? "none");
const assignment = (t: TicketRow) => t.mine ? "Mine" : t.assignees?.length === 0 ? "Unassigned" : "";

/** The filter choices and counts come from the same rows, across all visible groups. */
export function useListFilters<T>(rows: T[], options: {
  noun: string; status: (row: T) => string; projectId: (row: T) => string; projectName: (row: T) => string;
  assignment?: (row: T) => string; statuses?: string[]; initial?: Partial<Filters>; onChange?: (next: Filters) => void;
}) {
  const [filters, setFilters] = React.useState<Filters>({ ...clear, ...options.initial });
  const values = { Status: options.status, Project: options.projectId, Assignee: options.assignment ?? (() => "") };
  const fields: Field[] = ["Status", "Project"];
  if (options.assignment) fields.push("Assignee");
  const matches = (t: T, omit?: Field) =>
    fields.every((key) => key === omit || !filters[key].length || filters[key].includes(values[key](t)));
  const visible = rows.filter((t) => matches(t));
  function change(next: Filters) {
    setFilters(next);
    options.onChange?.(next);
  }
  const statuses = options.statuses ?? [...new Set(rows.map(options.status))];
  const projects = new Map(rows.map((t) => [options.projectId(t), options.projectName(t)]));
  const choices = {
    Status: statuses, Project: [...projects.keys()].sort((a, b) => projects.get(a)!.localeCompare(projects.get(b)!)),
    Assignee: ["Mine", "Unassigned"],
  };
  const filtering = fields.some((field) => filters[field].length);
  return { rows, fields, filters, filtering, change, matches, values, choices, projects, visible, noun: options.noun };
}
type FilterList<T> = ReturnType<typeof useListFilters<T>>;

export function useWorkList(rows: TicketRow[], options: {
  assignment?: boolean; stages?: boolean; initial?: Partial<Filters>; onChange?: (next: Filters) => void;
} = {}) {
  const [selected, select] = React.useState<Set<number> | null>(null);
  const [errors, setErrors] = React.useState<string[]>([]);
  const list = useListFilters(rows, {
    noun: rows[0]?.kind === "idea" ? "idea" : "ticket", projectId, projectName: projectOf,
    status: options.stages ? (t) => ticketStateSays(t.state).label : statusOf,
    statuses: options.stages ? PHASES.map((s) => ticketStateSays(s).label) : undefined,
    assignment: options.assignment ? assignment : undefined, initial: options.initial,
    onChange(next) {
      select(null);
      options.onChange?.(next);
    },
  });
  function toggle(id: number) {
    select((before) => {
      const next = new Set(before);
      if (next.has(id)) next.delete(id); else next.add(id);
      return next;
    });
  }
  return { ...list, selected, select, toggle, errors, setErrors };
}
export type WorkList = ReturnType<typeof useWorkList>;

function Filter<T>({ list, field }: { list: FilterList<T>; field: Field }) {
  const [open, setOpen] = React.useState(false);
  const { filters, choices, projects, rows, values, matches, change } = list;
  const current = filters[field];
  const [draft, setDraft] = React.useState(current);
  const label = (v: string) => field === "Project" ? projects.get(v) ?? "Missing project" : v;
  const text = current.length === 1 ? label(current[0]) : field + (current.length ? " · " + current.length : "");
  const available = rows.filter((t) => matches(t, field));
  const counts = new Map<string, number>();
  for (const t of available) {
    const v = values[field](t);
    counts.set(v, (counts.get(v) ?? 0) + 1);
  }
  const total = draft.length ? draft.reduce((n, v) => n + (counts.get(v) ?? 0), 0) : available.length;
  const { noun } = list;
  function toggle(v: string) {
    if (!v) setDraft([]);
    else if (draft.includes(v)) setDraft(draft.filter((x) => x !== v));
    else setDraft(field === "Assignee" ? [v] : [...draft, v]);
  }
  return (
    <ResponsiveDialog open={open} onOpenChange={(next) => { if (next) setDraft(current); setOpen(next); }}>
      <ResponsiveDialogTrigger asChild>
        <Button size="sm" variant="outline" aria-label={current.length ? field + " filter, " + current.map(label).join(", ") : field}
                className={cn("h-9 max-w-full min-w-0 shrink gap-1 rounded-full bg-background px-2 text-xs min-[370px]:text-sm sm:h-7",
                  current.length && "border-primary/40 bg-primary/10 text-primary")}>
          <span className="truncate">{text}</span><ChevronDownIcon className="size-3.5" />
        </Button>
      </ResponsiveDialogTrigger>
      <ResponsiveDialogContent aria-describedby={undefined}>
        <ResponsiveDialogHeader className="flex-row items-center justify-between">
          <ResponsiveDialogTitle>{field}</ResponsiveDialogTitle>
          <ResponsiveDialogClose asChild><Button variant="ghost" size="icon" aria-label="Cancel"><XIcon /></Button></ResponsiveDialogClose>
        </ResponsiveDialogHeader>
        <ResponsiveDialogBody>
          {["", ...new Set([...choices[field], ...current])].map((v) => {
            const on = v ? draft.includes(v) : !draft.length;
            const name = v ? label(v) : all[field];
            return (
              <label key={v} className={cn("flex min-h-12 cursor-pointer items-center gap-3 rounded-md px-2 py-1 hover:bg-accent sm:min-h-9",
                                            on && "bg-primary/10 text-primary")}>
                <input type="checkbox" className="size-5 shrink-0 sm:size-4" aria-label={name} checked={on} onChange={() => toggle(v)} />
                <span className="wrap-anywhere">{name}</span>
                <span className="ml-auto text-sm text-muted-foreground">{v ? counts.get(v) ?? 0 : available.length}</span>
              </label>
            );
          })}
        </ResponsiveDialogBody>
        <ResponsiveDialogFooter className="flex-row">
          <Button className="flex-1" variant="outline" onClick={() => setDraft([])}>Reset</Button>
          <Button className="flex-1" onClick={() => { change({ ...filters, [field]: draft }); setOpen(false); }}>
            Show {total} {noun}{total === 1 ? "" : "s"}
          </Button>
        </ResponsiveDialogFooter>
      </ResponsiveDialogContent>
    </ResponsiveDialog>
  );
}

const filterBarStyle = cn(
  "sticky top-12 z-10 -mx-4 flex min-h-15 items-center gap-2 border-b border-border bg-card px-4 py-2",
  "sm:top-10 sm:mx-0 sm:min-h-13 sm:border-0 sm:px-0",
  "in-data-paused:top-19 sm:in-data-paused:top-17",
);

export function FilterBar<T>({ list, shown = list.visible, flush, children }: {
  list: FilterList<T>; shown?: T[]; flush?: boolean; children?: React.ReactNode;
}) {
  const { fields, filters, change } = list;
  const desktop = useMedia("(min-width: 640px)");
  return (
    <div className={cn(filterBarStyle, flush && "-mt-4")}>
      <div className="flex min-w-0 flex-wrap items-center gap-2">
        {fields.map((key) => key === "Assignee" && desktop ? (
          <Segmented key={key} aria-label="Assignment" value={filters.Assignee[0] ?? "All"}
                     onValueChange={(v) => change({ ...filters, Assignee: v === "All" ? [] : [v] })}>
            {["All", "Mine", "Unassigned"].map((v) => <SegmentedItem key={v} value={v}>{v}</SegmentedItem>)}
          </Segmented>
        ) : <Filter key={key} list={list} field={key} />)}
        {!!shown.length && list.filtering && (
          <Button size="icon" variant="ghost" className="size-9 sm:size-7" aria-label="Clear filters" onClick={() => change(clear)}><XIcon /></Button>
        )}
      </div>
      {children}
    </div>
  );
}

type Tools = {
  list: WorkList; reload: () => void; onSignedOut: () => void; actions?: BulkAction[];
  shown?: TicketRow[]; // By stage can limit how many completed tickets it renders.
  flush?: boolean;      // The first thing on the page: the row meets the bar over the page, with no gap above it.
};

export function WorkTools({ list, reload, onSignedOut, actions, shown = list.visible, flush }: Tools) {
  const { selected, select, errors, setErrors } = list;
  const dismiss = useDismissConfirmation();
  const checked = shown.filter((t) => selected?.has(t.id));
  const start = React.useRef<HTMLDivElement>(null);
  function finish(failures: string[]) {
    select(null);
    setErrors(failures);
    reload();
    start.current?.scrollIntoView({ block: "start" });
  }
  return (
    <>
      <div ref={start} className={cn(flush && "-mt-4", "scroll-mt-12 sm:scroll-mt-10 in-data-paused:scroll-mt-19 sm:in-data-paused:scroll-mt-17")} />
      {selected ? (
        <div className={filterBarStyle}>
          <div className="flex w-full flex-wrap items-center justify-between gap-1 text-sm font-medium max-[365px]:text-xs">
            <label className="flex min-h-10 cursor-pointer items-center gap-1.5 sm:min-h-7">
              <input type="checkbox" className="size-5 sm:size-4" disabled={!shown.length}
                     ref={(box) => { if (box) box.indeterminate = !!checked.length && checked.length < shown.length; }}
                     checked={!!shown.length && checked.length === shown.length}
                     onChange={(e) => select(new Set(e.target.checked ? shown.map((t) => t.id) : []))} />
              All shown
            </label>
            <span aria-live="polite" className="text-muted-foreground">{checked.length} selected</span>
            <div className="flex items-center gap-1">
              <Button size="sm" variant="link" aria-label="Cancel" className="px-1" onClick={() => select(null)}>
                <XIcon className="min-[366px]:hidden" /><span className="max-[365px]:hidden">Cancel</span>
              </Button>
              <BulkActions rows={checked} actions={actions} onSignedOut={onSignedOut} finish={finish} />
            </div>
          </div>
        </div>
      ) : (
        <FilterBar list={list} shown={shown}>
          {!!shown.length && (
            <Button size="sm" variant="link" className="ml-auto gap-1 px-0" onClick={() => { dismiss(); select(new Set()); setErrors([]); }}>
              <SquareCheckBigIcon className="max-[359px]:hidden" />Select
            </Button>
          )}
        </FilterBar>
      )}
      <ConfirmationSlot className="my-2" />
      {!!errors.length && <Alert className="my-2" variant="destructive">
        <p>Could not update {errors.length} {errors.length === 1 ? "item" : "items"}.</p>
        <ul>{errors.map((error, i) => <li key={i}>{error}</li>)}</ul>
      </Alert>}
    </>
  );
}

export function WorkRows({ name, repoOf, flush = true, ...tools }: Tools & { name: string; repoOf?: (ticket: TicketRow) => string | null }) {
  const { list } = tools;
  return (
    <>
      <WorkTools flush={flush} {...tools} />
      {list.visible.length ? (
        <Rows label={name} className="-mx-4 sm:mx-0 sm:rounded-md sm:border sm:border-border">
          {list.visible.map((ticket) => <WorkRow key={ticket.id} ticket={ticket} list={list} repo={repoOf?.(ticket)} />)}
        </Rows>
      ) : <NoMatches list={list} />}
    </>
  );
}

export function NoMatches({ list }: { list: Pick<WorkList, "change"> }) {
  return (
    <Empty title="No matches" className="mt-3">
      <Button variant="link" onClick={() => list.change(clear)}>Clear filters</Button>
    </Empty>
  );
}
