/* What every list in the Console is made of: one-line rows with aligned columns inside a hairline frame, in place of
   stacked cards.

     <SectionHeader title="Needs you" count={3} />
     <List label="Needs you">
       <ListRow tone="warning" state="Question" mark="T-41" title="…" sub="…" project="shop" age={<Age at={…} />}
                end={<Tag>…</Tag>} to="/tickets/41" />
     </List>

   A row reads left to right: a status dot, a key in monospace, the title with its secondary line beside it in muted
   text, the project, the age, and a small action or a tag at the far right. From 640px it is one line and the
   columns line up row under row. On a phone it may wrap to two lines, and the project column is dropped.

   A list in groups is a `ListBox` holding a `ListGroup` heading and `Rows` for each group. Something with real
   controls or a lot to say keeps them, in the same language: a `Panel` of hairline-separated `PanelSection`s. */
import { ChevronDownIcon, type LucideIcon } from "lucide-react";
import * as React from "react";
import { Link } from "../../lib/router";
import { ago, cn, when } from "../../lib/utils";
import { coded } from "../code";
import { Badge, type Tone } from "./badge";

/* What a dot says by its colour: blue is working, amber waits on the owner, red failed, green is done, grey is
   neither. The names are the badge's, so one table of states serves both. */
const FILLED: Record<Tone, string> = {
  default: "bg-info",
  secondary: "bg-muted-foreground",
  success: "bg-ok",
  warning: "bg-warn",
  destructive: "bg-destructive",
  outline: "bg-muted-foreground",
};
const HOLLOW: Record<Tone, string> = {
  default: "border-info",
  secondary: "border-muted-foreground",
  success: "border-ok",
  warning: "border-warn",
  destructive: "border-destructive",
  outline: "border-muted-foreground",
};
const WORDS: Partial<Record<Tone, string>> = { destructive: "text-destructive", warning: "text-warn" };

/** A state as a dot. `hollow`: not begun yet. `label` is the state in words, for a screen reader and on hover; leave
    it out where the words are written beside the dot. */
function StatusDot({ tone = "secondary", hollow, label, className }: {
  tone?: Tone; hollow?: boolean; label?: string; className?: string;
}) {
  return (
    <span data-slot="status-dot" title={label} aria-hidden={label ? undefined : true}
          className={cn("inline-block size-2 shrink-0 rounded-full",
            hollow ? cn("border-[1.5px]", HOLLOW[tone]) : FILLED[tone], className)}>
      {label && <span className="sr-only">{label}</span>}
    </span>
  );
}

/** A state in words, in a column of its own: the dot beside it carries the colour, so only what failed or waits on
    the owner is coloured here too. */
function StateWord({ tone = "secondary", className, ...props }: React.ComponentProps<"span"> & { tone?: Tone }) {
  return (
    <span data-slot="state-word"
          className={cn("min-w-0 truncate text-sm", WORDS[tone] ?? "text-muted-foreground", className)} {...props} />
  );
}

/** A small bordered tag. */
function Tag({ variant = "secondary", ...props }: React.ComponentProps<typeof Badge>) {
  return <Badge variant={variant} {...props} />;
}

/** How many there are, beside a heading. `of`: what is counted, for a screen reader ("tickets"). */
function CountPill({ of, className, children, ...props }: React.ComponentProps<"span"> & { of?: string }) {
  return (
    <span data-slot="count-pill"
          className={cn("shrink-0 rounded-full border border-border px-1.5 text-xs leading-[1.125rem] font-normal text-muted-foreground",
            className)}
          {...props}>
      {children}{of && <span className="sr-only"> {of}</span>}
    </span>
  );
}

/** The heading over a part of a page: its name, how many, and then its filters and choices (`children`). Put
    `className="ml-auto"` on the one that goes to the far right, such as a segmented control. */
function SectionHeader({ title, count, of, id, level = 2, className, children }: {
  title: React.ReactNode; count?: number; of?: string; id?: string; level?: 2 | 3; className?: string;
  children?: React.ReactNode;
}) {
  const Heading = level === 2 ? "h2" : "h3";
  return (
    <div data-slot="section-header" className={cn("mb-1.5 flex min-h-6 flex-wrap items-center gap-2", className)}>
      <Heading id={id} className="min-w-0 text-sm font-semibold break-words">{title}</Heading>
      {count !== undefined && <CountPill of={of}>{count}</CountPill>}
      {children}
    </div>
  );
}

/** The frame of a list: a hairline round it, and one between its parts. */
function ListBox({ className, ...props }: React.ComponentProps<"div">) {
  return (
    <div data-slot="list-box"
         className={cn("divide-y divide-border overflow-hidden rounded-md border border-border bg-card", className)}
         {...props} />
  );
}

/** The rows themselves, as a list a screen reader counts. `ordered`: the order is part of what it says. */
function Rows({ label, ordered, className, children }: {
  label: string; ordered?: boolean; className?: string; children: React.ReactNode;
}) {
  const El = ordered ? "ol" : "ul";
  /* role="list": some browsers stop calling an unstyled list a list */
  return <El role="list" aria-label={label} data-slot="rows" className={cn("divide-y divide-border", className)}>{children}</El>;
}

/** A list with nothing in it but rows. */
function List({ label, ordered, className, children }: {
  label: string; ordered?: boolean; className?: string; children: React.ReactNode;
}) {
  return <ListBox className={className}><Rows label={label} ordered={ordered}>{children}</Rows></ListBox>;
}

/** The slim heading row of a group inside a `ListBox`: a phase, a day. */
function ListGroup({ title, count, of, tone, hollow, level = 3, className, children }: {
  title: React.ReactNode; count?: number; of?: string; tone?: Tone; hollow?: boolean; level?: 2 | 3;
  className?: string; children?: React.ReactNode;
}) {
  const Heading = level === 2 ? "h2" : "h3";
  return (
    <Heading data-slot="list-group"
             className={cn("flex items-center gap-2 bg-background px-3 py-1.5 text-sm font-semibold sm:py-1", className)}>
      {tone && <StatusDot tone={tone} hollow={hollow} />}
      <span className="min-w-0 break-words">{title}</span>
      {count !== undefined && <CountPill of={of}>{count}</CountPill>}
      {children}
    </Heading>
  );
}

/** The last line of a list or a group that is cut short. */
function ListMore({ className, ...props }: React.ComponentProps<"div">) {
  return (
    <div data-slot="list-more"
         className={cn("flex flex-wrap items-center justify-between gap-2 px-3 py-1.5 text-sm text-muted-foreground", className)}
         {...props} />
  );
}

const rowLine = "flex flex-wrap items-start gap-x-2.5 gap-y-1 px-3 py-2.5 sm:flex-nowrap sm:items-center sm:py-1.5";
const ringInside = "outline-none focus-visible:ring-[3px] focus-visible:ring-ring/50 focus-visible:ring-inset";
const stretched = "outline-none after:absolute after:inset-0 focus-visible:after:ring-[3px] focus-visible:after:ring-ring/50 focus-visible:after:ring-inset";

/** One row.
    `tone`, `hollow`, `state`: the dot, and the state in words for a screen reader. `dot` false: no dot.
    `mark`: the key, in monospace. `title`, with `sub` beside it in muted text; `hint` is the whole of both, shown on
    hover where the line is cut short. `wrap`: the words are what the row is for, so they wrap and are never cut.
    `stacked`: keep the secondary text below the title on every screen.
    `project`, `age`, `end`: the columns at the right; give `project` an empty string to keep its column in a row
    with none.
    `to`: the whole row is a link, and nothing in it may be pressed by itself.
    `open`: the title opens something and its area is stretched over the row, for a row with controls of its own.
    A link inside `sub` takes `className="relative"` to stay above that area; `end` and `below` are above it already.
    `below`: more of the same thing under the line, such as the Engine's sentence on why it failed, or its buttons.
    `as` "div": the row is not one of a list, such as the line that heads a framed thing. */
function ListRow({
  tone, hollow, state, dot, mark, markClass, title, sub, hint, wrap, stacked, strong, project, age, ageClass, end, endClass, to, open,
  below, className, tabIndex, as: El = "li",
}: {
  as?: "li" | "div"; tabIndex?: number;
  tone?: Tone; hollow?: boolean; state?: string; dot?: false;
  mark?: React.ReactNode; markClass?: string;
  title: React.ReactNode; sub?: React.ReactNode; hint?: string; wrap?: boolean; stacked?: boolean; strong?: boolean;
  project?: React.ReactNode; age?: React.ReactNode; ageClass?: string;
  end?: React.ReactNode; endClass?: string;
  to?: string; open?: { to: string } | { onClick: () => void };
  below?: React.ReactNode; className?: string;
}) {
  const name = !open ? title
    : "to" in open ? <Link to={open.to} className={stretched}>{title}</Link>
    : <button type="button" onClick={open.onClick} className={cn("text-left", stretched)}>{title}</button>;
  const line = (
    <>
      {dot !== false && <StatusDot tone={tone} hollow={hollow} label={state} className="mt-2 sm:mt-0" />}
      {mark !== undefined && (
        <span className={cn("mt-0.5 shrink-0 font-mono text-sm text-muted-foreground sm:mt-0 sm:truncate", markClass ?? "sm:w-16")}>
          {mark}
        </span>
      )}
      <span title={hint} className={cn("min-w-[50%] flex-1 break-words sm:min-w-0", !wrap && "sm:truncate")}>
        <span className={cn("block sm:inline", strong && "font-semibold")}>{name}</span>
        {sub !== undefined && sub !== null && sub !== false && sub !== "" && (
          <>
            {!stacked && <span aria-hidden className="hidden text-muted-foreground sm:inline"> · </span>}
            {/* Often the Engine's own sentence: what it holds in backticks shows as code. With no copy button,
                since the row may be pressed as a whole. */}
            <span className={cn("block text-sm text-muted-foreground", !stacked && "sm:inline")}>{coded(sub, false)}</span>
          </>
        )}
      </span>
      {project !== undefined && (
        <span className="hidden w-28 shrink-0 truncate text-sm text-muted-foreground sm:block">{project}</span>
      )}
      {age !== undefined && (
        <span className={cn("mt-0.5 shrink-0 text-right text-sm text-muted-foreground sm:mt-0", ageClass ?? "sm:w-12")}>{age}</span>
      )}
      {end !== undefined && (
        <span className={cn("relative ml-auto flex max-w-full min-w-0 shrink-0 items-center justify-end gap-1.5 sm:ml-0", endClass ?? "sm:w-28")}>
          {end}
        </span>
      )}
    </>
  );
  return (
    <El data-slot="list-row" tabIndex={tabIndex} className={cn("relative", tabIndex === 0 && ringInside, open && "hover:bg-accent/50", className)}>
      {to ? <Link to={to} className={cn(rowLine, ringInside, "hover:bg-accent/50")}>{line}</Link>
        : <div className={rowLine}>{line}</div>}
      {below !== undefined && below !== null && below !== false && (
        <div className="relative space-y-1.5 px-3 pb-2.5 pl-[1.875rem] sm:pb-2">{below}</div>
      )}
    </El>
  );
}

/** The parts of a row's muted line, with a dot between those that are there. */
function dotted(...parts: React.ReactNode[]) {
  const there = parts.filter((part) => part !== undefined && part !== null && part !== false && part !== "");
  if (there.length === 0) return undefined;
  return there.map((part, n) => <React.Fragment key={n}>{n > 0 && " · "}{part}</React.Fragment>);
}

/** What a row does when it is pressed, said at its far right in the look of a small button. The row is the link, so
    this is for the eye alone. */
function RowAction({ className, ...props }: React.ComponentProps<"span">) {
  return (
    <span data-slot="row-action" aria-hidden
          className={cn("inline-flex h-6 shrink-0 items-center rounded-md border border-border bg-card px-2 text-sm font-medium whitespace-nowrap",
            className)}
          {...props} />
  );
}

/** How long ago, in a few characters, with the whole time on hover. `says` goes before that time ("Updated"). */
function Age({ at, says }: { at: string | null | undefined; says?: string }) {
  if (!at) return null;
  const short = ago(at);
  if (!short) return null;
  return <time dateTime={at} title={says ? `${says} ${when(at)}` : when(at)}>{short}</time>;
}

/** A time from the Engine on the reader's own clock. */
function When({ at }: { at: string | null | undefined }) {
  if (!at) return null;
  return <time dateTime={at}>{when(at)}</time>;
}

/** What a list shows when it has nothing in it. */
function Empty({ title, className, children }: { title: React.ReactNode; className?: string; children?: React.ReactNode }) {
  return (
    <div data-slot="empty" className={cn("rounded-md border border-dashed border-border px-4 py-6 text-center", className)}>
      <p className="font-medium">{title}</p>
      {children}
    </div>
  );
}

/** A framed part of a page that is not a list: a form, a thing's settings. Its parts are separated by hairlines. */
function Panel({ className, ...props }: React.ComponentProps<"div">) {
  return (
    <div data-slot="panel"
         className={cn("divide-y divide-border rounded-md border border-border bg-card text-card-foreground", className)}
         {...props} />
  );
}

function PanelSection({ className, ...props }: React.ComponentProps<"div">) {
  return <div data-slot="panel-section" className={cn("px-3 py-2.5", className)} {...props} />;
}

/** A thing's facts, a name and its value on each line: a ticket's state, its project, its pick. */
function Facts({ className, ...props }: React.ComponentProps<"dl">) {
  return (
    <dl data-slot="facts"
        className={cn("grid grid-cols-[auto_minmax(0,1fr)] items-baseline gap-x-4 gap-y-1.5", className)} {...props} />
  );
}

function Fact({ name, children }: { name: string; children: React.ReactNode }) {
  return (
    <>
      <dt className="text-sm text-muted-foreground">{name}</dt>
      <dd className="min-w-0 break-words">{children}</dd>
    </>
  );
}

/** The small muted name over one part of a panel. */
function PanelTitle({ className, ...props }: React.ComponentProps<"h3">) {
  return <h3 data-slot="panel-title" className={cn("text-sm font-medium text-muted-foreground", className)} {...props} />;
}

export function Fold({ id, title, icon: Icon, count, initial, detailsRef, children }: {
  id?: string; title: string; icon: LucideIcon; count?: number; detailsRef?: React.Ref<HTMLDetailsElement>; initial?: boolean; children: React.ReactNode;
}) {
  return (
    <details ref={detailsRef} id={id} className="group/fold scroll-mt-14" open={initial}>
      <summary className="flex min-h-12 cursor-pointer items-center gap-2.5 px-3.5 text-sm font-medium before:hidden! hover:bg-background">
        <Icon className="size-4 text-muted-foreground" />
        <span className="flex-1">{title}</span>
        {count !== undefined && <span className="text-xs text-muted-foreground">{count}</span>}
        <ChevronDownIcon className="size-4 text-muted-foreground group-open/fold:rotate-180" />
      </summary>
      <div className="px-3 pb-3">{children}</div>
    </details>
  );
}

export {
  Age, CountPill, dotted, Empty, Fact, Facts, List, ListBox, ListGroup, ListMore, ListRow, Panel, PanelSection, PanelTitle, RowAction, Rows,
  SectionHeader, StateWord, StatusDot, Tag, When,
};
