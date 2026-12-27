/* Tickets in progress, on By stage: every ship and plan ticket in the phase it is in, as a board (a column per phase)
   or, on a phone, as a list (a section per phase). A ticket's phase is the factory's fact, so nothing here moves a ticket: each one
   is a link to its own page. The view, the phases shown and the project are the owner's choices, kept on the
   device. Where a project has several repositories, a ticket also says which one it works in. */
import * as React from "react";
import { ChevronDownIcon } from "lucide-react";
import { api, ticketPath, type TicketRow, type TicketState } from "../lib/api";
import { DONE_FIRST, DONE_MORE, byPhase, inProgress, projectsOf, useBoardPrefs, workingOn, type PhaseGroup } from "../lib/board";
import { repoName, useManyRepos } from "../lib/projects";
import { Link } from "../lib/router";
import { useMedia } from "../lib/use-media";
import { useLoaded } from "../lib/use-loaded";
import { ago, cn, when } from "../lib/utils";
import { AfterMergeMark, afterMergeSays } from "./after-merge";
import { Loaded } from "./loaded";
import { BuildWaitMark } from "./image";
import { ModelLabel } from "./model-label";
import { installed, ticketEnabled } from "../lib/modules";
import { type Signed } from "./shell";
import { IssueMark, issueSays, ticketStateLabel, ticketStateSays } from "./ticket-state";
import { Button } from "./ui/button";
import {
  DropdownMenu, DropdownMenuCheckboxItem, DropdownMenuContent, DropdownMenuLabel, DropdownMenuTrigger,
} from "./ui/dropdown-menu";
import { CountPill, Empty, ListBox, ListGroup, ListMore, ListRow, Rows, SectionHeader, StatusDot, Tag } from "./ui/list";
import { SearchSelect } from "./ui/search-select";

const ALL = "all"; // every project, in the list of projects
const readLive = () => api.sessions(true);

/** A phase's name: the ticket state's own words, as everywhere in the Console. Only drafts are named as the many. */
const phaseName = (state: TicketState) => (state === "draft" ? "Drafts" : ticketStateLabel(state));

/** The agent working on a ticket right now: its model label and since when its session has waited
    for a connected machine, or for its repository's image to be built (null: it does not). Null when nothing is
    working on it. */
type Running = (ticket: TicketRow) => {
  label: React.ReactNode; machineWait: string | null; buildWait: string | null;
} | null;
/** The repository a ticket works in, where its project has several: as its code host calls it. Null elsewhere. */
type RepoOf = (ticket: TicketRow) => string | null;
type Shown = { groups: PhaseGroup[]; running: Running; repoOf: RepoOf; onMore: () => void };

export function useHomeWork(signed: Signed) {
  const tickets = useLoaded(api.tickets, signed.onSignedOut, ["tickets"]);
  // Which agent is working on what. If this cannot be read, the tickets are shown without it.
  const live = useLoaded(readLive, signed.onSignedOut, ["sessions"]);
  const repositories = useLoaded(api.projects, signed.onSignedOut, ["projects"]);
  const [prefs, change] = useBoardPrefs();
  const columns = useMedia("(min-width: 640px)");
  return { tickets, live, repositories, prefs, change, columns };
}

export type HomeWork = ReturnType<typeof useHomeWork>;

/** Which phases are shown. `bench`: on the Bench, where Done holds the last day's tickets only. */
export function PhaseOptions({work: {prefs, change}, count, bench = false}: {
  work: HomeWork; count: (state: TicketState) => number; bench?: boolean;
}) {
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button variant="outline" size="sm" className="h-11 border-dashed font-normal text-muted-foreground sm:h-6">
          {bench ? "Show" : "Columns"}
          <ChevronDownIcon aria-hidden />
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="start" className="w-48">
        <DropdownMenuLabel className="font-normal text-muted-foreground">Show</DropdownMenuLabel>
        {/* The menu stays open after a choice, so both can be set in one visit. */}
        <DropdownMenuCheckboxItem checked={prefs.drafts} onCheckedChange={(drafts) => change({ drafts })}
                                  onSelect={(e) => e.preventDefault()}>
          {phaseName("draft")}
          <span className="ml-auto text-xs text-muted-foreground">{count("draft")}</span>
        </DropdownMenuCheckboxItem>
        <DropdownMenuCheckboxItem checked={prefs.done} onCheckedChange={(done) => change({ done })}
                                  onSelect={(e) => e.preventDefault()}>
          {phaseName("done")}{bench && " · last 24h"}
          <span className="ml-auto text-xs text-muted-foreground">{count("done")}</span>
        </DropdownMenuCheckboxItem>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}

export function TicketsInProgress({ signed, canWrite, work }: { signed: Signed; canWrite: boolean; work: HomeWork }) {
  const { tickets, live, repositories, prefs, change } = work;
  const several = useManyRepos(repositories.data?.projects);
  const [doneShown, setDoneShown] = React.useState(DONE_FIRST);

  if (!tickets.data && !tickets.error) return null; // Home says "Loading…" once, at its top
  if (tickets.error || !tickets.data) {
    return (
      <section className="mt-5">
        <SectionHeader title="Tickets in progress" />
        <Loaded from={tickets}>{() => null}</Loaded>
      </section>
    );
  }

  const all = inProgress(tickets.data.tickets.filter((t) => ticketEnabled(signed.meta.modules, t.kind)));
  const projects = projectsOf(all);
  // A project that is gone: all of them.
  const project = projects.length > 1 && projects.some((p) => p.id === prefs.project) ? prefs.project : null;
  const mine = project === null ? all : all.filter((t) => t.project_id === project);
  const count = (state: TicketState) => mine.filter((t) => t.state === state).length;
  const drafts = all.filter((t) => t.state === "draft").length;
  // Nothing past draft anywhere, and no drafts to show either.
  const nothing = drafts === all.length && !(prefs.drafts && drafts > 0);

  const working = workingOn(live.data?.sessions ?? []);
  const shown: Shown = {
    groups: byPhase(mine, prefs, doneShown),
    running: (ticket) => {
      const session = working.get(ticket.id);
      return session ? {
        label: <ModelLabel pick={session} agents={signed.meta.agents} agentLabel={session.agent_label} className="text-xs" />,
        machineWait: signed.meta.modules.machines ? session.job_wait_since : null, buildWait: session.build_wait_since,
      } : null;
    },
    repoOf: (ticket) => (several(ticket.project_id) && ticket.repo ? ticket.repo : null),
    onMore: () => setDoneShown((n) => n + DONE_MORE),
  };

  return (
    <section className="mt-5">
      <SectionHeader title="Tickets in progress" count={nothing ? undefined : shown.groups.reduce((n, group) => n + group.total, 0)}
                     of="tickets">
        {all.length > 0 && (
          <>
            <PhaseOptions work={work} count={count} />
            {projects.length > 1 && (
              <SearchSelect size="chip" title="Project" search="Search projects" value={project === null ? ALL : String(project)}
                            onChange={(value) => change({ project: value === ALL ? null : Number(value) })}
                            options={[{ value: ALL, label: "All projects" }, ...projects.map((p) => ({ value: String(p.id), label: p.name }))]} />
            )}
          </>
        )}
      </SectionHeader>
      {nothing ? (
        <Empty title={<>No tickets are in progress.{drafts > 0 && ` ${drafts} ${drafts === 1 ? "draft is" : "drafts are"} not shown.`}</>}>
          {canWrite && <Button asChild className="mt-3"><Link to="/tickets/new">New ticket</Link></Button>}
        </Empty>
      ) : work.columns ? <Board {...shown} /> : <List {...shown} />}
    </section>
  );
}

/** A column per phase, left to right in the order a ticket travels. On a phone the columns scroll sideways, one nearly
    filling the screen and each stopping at the screen's edge; a column with nothing in it is kept, slim. On a wider
    screen they share the width, and a very long one scrolls by itself. A card says its key and age on one line, then
    its title, then its small tags. Beside the key is the project, and after it the repository's own name where the
    project has several. */
export function Board({ groups, running, repoOf, onMore }: Shown) {
  return (
    <div className="-mx-4 flex snap-x snap-mandatory scroll-px-4 items-start gap-2 overflow-x-auto px-4 pb-2 sm:snap-none">
      {groups.map((group) => (
        <section key={group.state}
                 className={cn("shrink-0 snap-start rounded-md border border-border bg-background p-1.5 sm:w-auto sm:min-w-40 sm:flex-1",
                   group.total === 0 ? "w-36" : "w-[85%]")}>
          <PhaseHeading group={group} className="px-1.5 py-1" />
          {group.total > 0 && (
            <div className="mt-1 sm:max-h-[70dvh] sm:overflow-y-auto">
              <ul role="list" aria-label={`${phaseName(group.state)} tickets`} className="space-y-1.5">
                {group.tickets.map((ticket) => {
                  const repo = repoOf(ticket);
                  return (
                    <li key={ticket.id}>
                      <Link to={ticketPath(ticket.kind, ticket.id)}
                            className={cn("block rounded-md border border-border bg-card p-2 outline-none hover:border-muted-foreground/60",
                              "focus-visible:ring-[3px] focus-visible:ring-ring/50 focus-visible:ring-inset")}>
                        <span className="flex items-baseline justify-between gap-2 text-sm text-muted-foreground">
                          <span className="min-w-0 truncate" title={repo ?? undefined}>
                            <span className="font-mono">{ticket.key}</span><IssueMark ticket={ticket} />
                            {ticket.project && <> · {ticket.project}</>}
                            {repo && <> / {repoName(repo)}</>}
                          </span>
                          <Ago at={ticket.phase_since ?? ticket.updated_at} />
                        </span>
                        <span className="mt-0.5 line-clamp-3 text-sm font-medium break-words sm:text-base">{ticket.title}</span>
                        <Marks ticket={ticket} running={running} className="mt-1.5" />
                      </Link>
                    </li>
                  );
                })}
              </ul>
              <NotShown group={group} onMore={onMore} className="px-1.5 pt-1.5" />
            </div>
          )}
        </section>
      ))}
    </div>
  );
}

/** The same tickets as rows, under the same phases in the same order: each phase a slim heading row with its count. */
export function List({ groups, running, repoOf, onMore }: Shown) {
  return (
    <ListBox>
      {groups.map((group) => {
        const { tone, hollow } = ticketStateSays(group.state);
        return (
          <section key={group.state} className="divide-y divide-border">
            <ListGroup title={phaseName(group.state)} tone={tone} hollow={hollow} count={group.total}
                       of={group.total === 1 ? "ticket" : "tickets"} />
            {group.total > 0 && (
              <Rows label={`${phaseName(group.state)} tickets`}>
                {group.tickets.map((ticket) => {
                  const agent = ticket.state === "working" ? running(ticket) : null;
                  const waiting = ticket.state === "ready" ? ticket.waiting_on ?? [] : [];
                  const notes = [
                    repoOf(ticket),
                    issueSays(ticket),
                    waiting.length > 0 && `waiting on ${waiting.join(", ")}`,
                    agent?.machineWait && `waiting for a machine since ${when(agent.machineWait)}`,
                    ticket.state === "done" && afterMergeSays(ticket.after_merge_state),
                  ].filter(Boolean).join(" · ");
                  return (
                    <ListRow key={ticket.id} to={ticketPath(ticket.kind, ticket.id)} tone={tone} hollow={hollow}
                             mark={ticket.key} title={ticket.title} sub={notes} hint={ticket.title}
                             project={ticket.project ?? ""} age={<Ago at={ticket.phase_since ?? ticket.updated_at} />}
                             endClass="flex-wrap sm:w-56"
                             end={(
                               <>
                                 {ticket.kind === "plan" && <Tag>Plan</Tag>}
                                 {ticket.priority && <Tag variant="warning">Priority</Tag>}
                                 {ticket.approval && <Tag>Approval</Tag>}
                                 {agent?.label}
                               </>
                             )} />
                  );
                })}
              </Rows>
            )}
            {group.total > group.tickets.length && (
              <ListMore>
                <span>{group.total - group.tickets.length} not shown</span>
                <Button variant="outline" size="sm" onClick={onMore}>Show more</Button>
              </ListMore>
            )}
          </section>
        );
      })}
    </ListBox>
  );
}

/** A phase's name and how many tickets are in it, with the dot of the colour the phase has everywhere. */
function PhaseHeading({ group, className }: { group: PhaseGroup; className?: string }) {
  const { tone, hollow } = ticketStateSays(group.state);
  return (
    <h3 className={cn("flex items-center gap-2 text-sm font-semibold", className)}>
      <StatusDot tone={tone} hollow={hollow} />
      <span className="min-w-0 break-words">{phaseName(group.state)}</span>
      <CountPill of={group.total === 1 ? "ticket" : "tickets"}>{group.total}</CountPill>
    </h3>
  );
}

/** The small tags on a card: a plan, a priority, marked for approval, what it waits on, the agent working on it,
    whether that agent's session waits for a connected machine or for its repository's image to be built, and on a
    done ticket how what ran after its merge ended. */
function Marks({ ticket, running, className }: { ticket: TicketRow; running: Running; className?: string }) {
  const agent = ticket.state === "working" ? running(ticket) : null;
  const waiting = ticket.state === "ready" ? ticket.waiting_on ?? [] : [];
  const afterMerge = ticket.state === "done" ? ticket.after_merge_state : null;
  if (ticket.kind !== "plan" && !ticket.priority && !ticket.approval && !agent && !waiting.length && !afterMergeSays(afterMerge)) return null;
  return (
    <span className={cn("flex min-w-0 flex-wrap gap-1", className)}>
      {ticket.kind === "plan" && <Tag>Plan</Tag>}
      {ticket.priority && <Tag variant="warning">Priority</Tag>}
      {ticket.approval && <Tag>Approval</Tag>}
      {waiting.length > 0 && <Tag className="min-w-0 shrink"><span className="min-w-0 truncate">Waiting on {waiting.join(", ")}</span></Tag>}
      {agent?.label}
      {agent?.machineWait && installed.map(({ name, WaitMark }) => WaitMark && <WaitMark key={name} since={agent.machineWait} />)}
      <BuildWaitMark since={agent?.buildWait} />
      <AfterMergeMark state={afterMerge} />
    </span>
  );
}

/** How long the ticket has been in its phase, in a few characters. The whole time is there on hover. */
function Ago({ at, className }: { at: string; className?: string }) {
  const short = ago(at);
  if (!short) return null;
  return (
    <time dateTime={at} title={`In this phase since ${when(at)}`} className={cn("shrink-0", className)}>
      <span className="sr-only">in this phase for </span>{short}
    </time>
  );
}

/** Under a column that is cut short: how many of its tickets are not shown, and a button to show more of them. */
function NotShown({ group, onMore, className }: { group: PhaseGroup; onMore: () => void; className?: string }) {
  const hidden = group.total - group.tickets.length;
  if (hidden <= 0) return null;
  return (
    <div className={cn("flex flex-wrap items-center justify-between gap-2", className)}>
      <p className="text-xs text-muted-foreground">{hidden} not shown</p>
      <Button variant="outline" size="sm" onClick={onMore}>Show more</Button>
    </div>
  );
}
