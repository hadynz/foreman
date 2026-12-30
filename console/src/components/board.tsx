/* Tickets in progress, on By stage: every ship and plan ticket in the phase it is in, as a board (a column per phase)
   or, on a phone, as a list (a section per phase). A ticket's phase is the factory's fact, so nothing here moves a ticket: each one
   is a link to its own page. The view, the phases shown and the project are the owner's choices, kept on the
   device. Where a project has several repositories, a ticket also says which one it works in. */
import * as React from "react";
import { ChevronDownIcon } from "lucide-react";
import { api, type TicketRow, type TicketState } from "../lib/api";
import { DONE_FIRST, DONE_MORE, PHASES, byPhase, inProgress, useBoardPrefs, workingOn } from "../lib/board";
import { repoName, useManyRepos } from "../lib/projects";
import { useMedia } from "../lib/use-media";
import { useLoaded } from "../lib/use-loaded";
import { Loaded } from "./loaded";
import { BuildWaitMark } from "./image";
import { QueueWaitMark } from "./up-next";
import { ModelLabel } from "./model-label";
import { installed, ticketEnabled } from "../lib/modules";
import { type Signed } from "./shell";
import { ticketStateLabel, ticketStateSays } from "./ticket-state";
import { Button } from "./ui/button";
import {
  DropdownMenu, DropdownMenuCheckboxItem, DropdownMenuContent, DropdownMenuLabel, DropdownMenuTrigger,
} from "./ui/dropdown-menu";
import { Empty, ListGroup, ListMore, Rows, SectionHeader, Tag } from "./ui/list";
import { NoMatches, useWorkList, WorkTools } from "./work-list";
import { WorkRow } from "./work-row";

const readLive = () => api.sessions(true);

/** A phase's name: the ticket state's own words, as everywhere in the Console. Only drafts are named as the many. */
const phaseName = (state: TicketState) => (state === "draft" ? "Drafts" : ticketStateLabel(state));

/** The agent working on a ticket right now: its model label and since when its session has waited
    for a connected machine, or for its repository's image to be built (null: it does not). Null when nothing is
    working on it. */
type Running = (ticket: TicketRow) => {
  label: React.ReactNode; machineWait: string | null; buildWait: string | null;
} | null;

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

export function TicketsInProgress({ signed, work }: { signed: Signed; work: HomeWork }) {
  return (
    <section className="mt-5">
      <Loaded from={work.tickets}>
        {({ tickets }) => (
          <Stages signed={signed} work={work}
                  all={inProgress(tickets.filter((t) => ticketEnabled(signed.meta.modules, t.kind)))} />
        )}
      </Loaded>
    </section>
  );
}

function Stages({ signed, work, all }: { signed: Signed; work: HomeWork; all: TicketRow[] }) {
  const { tickets, live, repositories, prefs, change, columns } = work;
  const several = useManyRepos(repositories.data?.projects);
  const [doneShown, setDoneShown] = React.useState(DONE_FIRST);
  const defaults = PHASES.filter((s) => (s !== "draft" || prefs.drafts) && (s !== "done" || prefs.done));
  const list = useWorkList(all, {
    stages: true,
    initial: {
      Status: defaults.length === PHASES.length ? [] : defaults.map(ticketStateLabel),
      Project: prefs.project !== null && all.some((t) => t.project_id === prefs.project) ? [String(prefs.project)] : [],
    },
    onChange: ({ Status, Project }) => {
      // A narrow filter (e.g. Working only) must not hide completions on the Bench.
      const includes = (s: TicketState) => !Status.length || Status.includes(ticketStateLabel(s));
      const wholeLine = PHASES.every((s) => s === "draft" || s === "done" || includes(s));
      change({
        project: Project.length === 1 && Project[0] !== "none" ? Number(Project[0]) : null,
        ...(wholeLine && { drafts: includes("draft"), done: includes("done") }),
      });
    },
  });
  const groups = byPhase(list.visible, { drafts: true, done: true }, doneShown)
    .filter((g) => g.total > 0);
  const working = workingOn(live.data?.sessions ?? []);
  const running: Running = (ticket) => {
    const session = working.get(ticket.id);
    return session ? {
      label: <ModelLabel pick={session} agents={signed.meta.agents} agentLabel={session.agent_label} className="text-xs" />,
      machineWait: signed.meta.modules.machines ? session.job_wait_since : null, buildWait: session.build_wait_since,
    } : null;
  };
  return (
    <>
      <SectionHeader title="Tickets in progress" count={list.visible.length} of="tickets" />
      {!all.length ? <Empty title="No tickets are in progress." /> : <>
        <WorkTools list={list} shown={groups.flatMap((g) => g.tickets)} reload={tickets.reload} onSignedOut={signed.onSignedOut} />
        {!groups.length ? <NoMatches list={list} /> : (
          <div className={columns ? "flex snap-x items-start gap-2 overflow-x-auto pb-2" : "-mx-4"}>
            {groups.map((group) => {
              const { tone, hollow } = ticketStateSays(group.state);
              const more = group.total - group.tickets.length;
              return (
                <section key={group.state} className={columns ? "min-w-44 flex-1 rounded-md border border-border bg-background p-1.5" : undefined}>
                  <ListGroup title={phaseName(group.state)} tone={tone} hollow={hollow} count={group.total} of="tickets"
                             className={columns ? "px-1.5" : "border-b border-border px-4"} />
                  <Rows label={phaseName(group.state) + " tickets"}
                        className={columns ? "mt-1 max-h-[70dvh] space-y-1.5 divide-y-0 overflow-y-auto" : "border-b border-border"}>
                    {group.tickets.map((t) => (
                      <WorkRow key={t.id} ticket={t} list={list} grouped card={columns}
                               repo={several(t.project_id) && t.repo ? repoName(t.repo) : null}>
                        <Marks ticket={t} running={running} />
                      </WorkRow>
                    ))}
                  </Rows>
                  {more > 0 && (
                    <ListMore>
                      <span>{more} not shown</span>
                      <Button variant="outline" size="sm" onClick={() => setDoneShown((n) => n + DONE_MORE)}>Show more</Button>
                    </ListMore>
                  )}
                </section>
              );
            })}
          </div>
        )}
      </>}
    </>
  );
}

/** Stage details in addition to the information shared with Tickets. */
function Marks({ ticket, running }: { ticket: TicketRow; running: Running }) {
  const agent = ticket.state === "working" ? running(ticket) : null;
  const waiting = ticket.state === "ready" ? ticket.waiting_on ?? [] : [];
  const held = ticket.state === "ready" ? ticket.queue_wait : null;
  return (
    <>
      {ticket.approval && <Tag>Approval</Tag>}
      {held ? <QueueWaitMark wait={held} />
        : waiting.length > 0 && <span className="wrap-anywhere">Waiting on {waiting.join(", ")}</span>}
      {agent?.label}
      {agent?.machineWait && installed.map(({ name, WaitMark }) => WaitMark && <WaitMark key={name} since={agent.machineWait} />)}
      <BuildWaitMark since={agent?.buildWait} />
    </>
  );
}
