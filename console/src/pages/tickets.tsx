import * as React from "react";
import { api } from "../lib/api";
import { ticketEnabled } from "../lib/modules";
import { repoName, useManyRepos } from "../lib/projects";
import { useLoaded } from "../lib/use-loaded";
import { IssueInbox } from "../components/issue-inbox";
import { Loaded } from "../components/loaded";
import { BarAction, Shell, type Signed } from "../components/shell";
import { CountPill, Empty } from "../components/ui/list";
import { useWorkList, WorkRows } from "../components/work-list";

export function Tickets({ signed }: { signed: Signed }) {
  const tickets = useLoaded(api.tickets, signed.onSignedOut, ["tickets"]);
  const projects = useLoaded(api.projects, signed.onSignedOut, ["projects"]);
  const allProjects = projects.data?.projects ?? [];
  const several = useManyRepos(allProjects);
  const sync = allProjects.some((p) => p.repos.some((r) => r.issues && r.can_take_issues));
  const [open, setOpen] = React.useState(false);
  const [message, setMessage] = React.useState("");
  const rows = (tickets.data?.tickets ?? []).filter((t) => t.kind === "ship" ||
    (t.kind === "plan" && ticketEnabled(signed.meta.modules, t.kind)));
  const list = useWorkList(rows, { assignment: sync });
  return (
    <Shell title="Tickets" signed={signed} views={tickets.data && <CountPill>{list.visible.length}</CountPill>}
           action={sync && !list.selected && <BarAction variant="outline" onClick={() => setOpen(true)}>Import issues</BarAction>}>
      {open && <IssueInbox signed={signed} projects={allProjects} done={(summary) => {
        setOpen(false);
        if (summary) {
          tickets.reload();
          list.change({ Status: [], Project: [], Assignee: [] });
          setMessage(summary);
        }
      }} />}
      {message && <p className="pb-2 text-sm text-muted-foreground" role="status">{message}</p>}
      <Loaded from={tickets}>
        {() => rows.length ? (
          <WorkRows name="Tickets" list={list} flush={!message} reload={tickets.reload} onSignedOut={signed.onSignedOut}
                    repoOf={(t) => several(t.project_id) && t.repo ? repoName(t.repo) : null} />
        ) : (
          <Empty title="No tickets yet.">
            <p className="mt-1 text-sm text-muted-foreground">A ticket says what you want and what done looks like.</p>
          </Empty>
        )}
      </Loaded>
    </Shell>
  );
}
