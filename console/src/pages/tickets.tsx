import * as React from "react";
import { api } from "../lib/api";
import { ticketEnabled } from "../lib/modules";
import { Link } from "../lib/router";
import { useLoaded } from "../lib/use-loaded";
import { AfterMergeMark } from "../components/after-merge";
import { IssueInbox } from "../components/issue-inbox";
import { Loaded } from "../components/loaded";
import { BarAction, Shell, type Signed } from "../components/shell";
import { issueSays, ticketStateSays } from "../components/ticket-state";
import { Age, dotted, Empty, List, ListRow, StateWord, Tag } from "../components/ui/list";
import { Segmented, SegmentedItem } from "../components/ui/segmented";

export function Tickets({ signed }: { signed: Signed }) {
  const tickets = useLoaded(api.tickets, signed.onSignedOut, ["tickets"]);
  const projects = useLoaded(api.projects, signed.onSignedOut, ["projects"]);
  const allProjects = projects.data?.projects ?? [];
  const several = new Set(allProjects.filter((p) => p.repos.length > 1).map((p) => p.id));
  const sync = allProjects.some((p) => p.repos.some((r) => r.issues && r.can_take_issues));
  const [open, setOpen] = React.useState(false);
  const [filter, setFilter] = React.useState("All");
  const [message, setMessage] = React.useState("");
  return (
    <Shell title="Tickets" signed={signed}
           action={<BarAction asChild><Link to="/tickets/new">New ticket</Link></BarAction>}>
      {sync && (
        <div className="flex flex-wrap items-center justify-between gap-2 px-4 py-3">
          <Segmented aria-label="Assignment" value={filter} onValueChange={setFilter}>
            {["All", "Mine", "Unassigned"].map((name) => <SegmentedItem key={name} value={name}>{name}</SegmentedItem>)}
          </Segmented>
          <BarAction variant="outline" onClick={() => setOpen(true)}>Import issues</BarAction>
        </div>
      )}
      {open && <IssueInbox signed={signed} projects={allProjects} done={(summary) => {
        setOpen(false);
        if (summary) { tickets.reload(); setFilter("All"); setMessage(summary); }
      }} />}
      {message && <p className="px-4 pb-2 text-sm text-muted-foreground" role="status">{message}</p>}
      <Loaded from={tickets}>
        {({ tickets: all }) => {
          const rows = all.filter((t) => t.kind === "ship" || (t.kind === "plan" && ticketEnabled(signed.meta.modules, t.kind)));
          const visible = rows.filter((t) => !sync || filter === "All" || (filter === "Mine" ? t.mine : t.assignees?.length === 0));
          if (!rows.length) return (
            <Empty title="No tickets yet.">
              <p className="mt-1 text-sm text-muted-foreground">A ticket says what you want and what done looks like.</p>
            </Empty>
          );
          if (!visible.length) return <Empty title="No tickets match this filter." />;
          return (
            <List label="Tickets">
              {visible.map((ticket) => {
                const { label, tone, hollow } = ticketStateSays(ticket.state, ticket.kind);
                const assigned = ticket.assignees?.map((a) => "@" + a).join(", ");
                const waiting = ticket.state === "draft" && ticket.issue_ready && !ticket.mine;
                const status = !waiting ? label : !ticket.worker ? "Needs login"
                  : ticket.assignees?.length === 1 ? "Assigned elsewhere" : "Needs one assignee";
                return (
                  <ListRow key={ticket.id} to={`/tickets/${ticket.id}`} tone={tone} hollow={hollow} mark={ticket.key}
                           title={ticket.title} hint={ticket.title} project={ticket.project ?? ""}
                           sub={dotted(ticket.project_id && several.has(ticket.project_id) && ticket.repo, issueSays(ticket),
                             assigned || (ticket.assignees && !ticket.issue_pending ? "Unassigned" : null))}
                           age={<Age at={ticket.phase_since ?? ticket.updated_at} says={ticket.phase_since ? "In this phase since" : "Changed"} />}
                           endClass="sm:w-64"
                           end={(
                             <>
                               {ticket.kind === "plan" && <Tag>Plan</Tag>}
                               {ticket.priority && <Tag variant="warning">Priority</Tag>}
                               <AfterMergeMark state={ticket.state === "done" ? ticket.after_merge_state : null} />
                               <StateWord tone={tone}>{status}</StateWord>
                             </>
                           )} />
                );
              })}
            </List>
          );
        }}
      </Loaded>
    </Shell>
  );
}
