/* After the merge: what ran on a repository's main branch for the commit each merged change made, and how it ended,
   newest first. The factory watches it; it never starts, stops or repeats any of it. The list can be narrowed to one
   project, one repository or one outcome, and the address keeps the choice. One that failed stands out, with what
   failed and its links. The list keeps itself fresh. */
import * as React from "react";
import {
  api, ticketPath, type AfterMergeFilter, type AfterMergeProblem, type AfterMergeRecord, type AfterMergeState,
} from "../lib/api";
import { Link, navigate, useLocation } from "../lib/router";
import { useLoaded } from "../lib/use-loaded";
import { cn, when } from "../lib/utils";
import { AFTER_MERGE_STATES, afterMergeStands, Runs } from "../components/after-merge";
import { coded } from "../components/code";
import { Loaded } from "../components/loaded";
import { Shell, type Signed } from "../components/shell";
import { Alert } from "../components/ui/alert";
import { Button } from "../components/ui/button";
import { dotted, Empty, List, ListRow, StateWord, When } from "../components/ui/list";
import { SearchSelect } from "../components/ui/search-select";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "../components/ui/select";

const ALL = "all";   // no choice made, in a filter
const PAGE = 50;     // how many records "Load more" adds
const MOST = 200;    // the most the Engine gives in one answer
const link = "text-primary underline";
const STILL_RUNNING = "Still running when the factory stopped watching"; // the outcome a row calls "Stopped watching"
const web = (url: string | null | undefined): url is string => !!url && /^https?:\/\//.test(url);

/** The newest `count` records that pass the filter, asked for a page at a time: each page after the first is asked
    for with the `next_before` of the one before, which is null when there are no more. `problems` are the same on
    every page. */
async function newest(filter: AfterMergeFilter, count: number) {
  const records: AfterMergeRecord[] = [];
  let problems: AfterMergeProblem[] = [];
  let before: number | undefined;
  let next: number | null;
  do {
    const page = await api.afterMerge({ ...filter, before, limit: Math.min(MOST, count - records.length) });
    records.push(...page.records);
    problems = page.problems;
    next = page.next_before;
    before = next ?? undefined;
  } while (next !== null && records.length < count);
  return { records, problems, next_before: next, count };
}

type Chosen = { project: string; repo: string; state: string };

/** The page's own address for a choice of filters. With nothing chosen it is the page's plain address. */
function address({ project, repo, state }: Chosen) {
  const query = new URLSearchParams();
  if (project !== ALL) query.set("project_id", project);
  if (repo !== ALL) query.set("repo_id", repo);
  if (state !== ALL) query.set("state", state);
  const asked = query.toString();
  return asked ? `/after-merge?${asked}` : "/after-merge";
}

export function AfterMergePage({ signed }: { signed: Signed }) {
  const { search } = useLocation();
  const projects = useLoaded(api.projects, signed.onSignedOut, ["projects"]);
  const named = projects.data?.projects ?? null; // if the projects cannot be read, the list is shown without them
  const id = (name: string) => {
    const asked = search.get(name);
    return asked !== null && /^\d+$/.test(asked) ? asked : ALL;
  };
  // A project or a repository that is gone, such as one named in a link kept from before: all of them.
  const project = named && !named.some((p) => String(p.id) === id("project_id")) ? ALL : id("project_id");
  const within = (named ?? []).filter((p) => project === ALL || String(p.id) === project);
  const repos = within.flatMap((p) => p.repos.map((repo) => ({ ...repo, project: p.name })));
  const repo = named && !repos.some((r) => String(r.id) === id("repo_id")) ? ALL : id("repo_id");
  const askedState = search.get("state") ?? ALL;
  const state = Object.hasOwn(AFTER_MERGE_STATES, askedState) ? askedState : ALL;
  const chosen: Chosen = { project, repo, state };
  const go = (change: Partial<Chosen>) => navigate(address({ ...chosen, ...change }), true);
  const filter = React.useMemo<AfterMergeFilter>(() => ({
    project_id: project === ALL ? undefined : Number(project),
    repo_id: repo === ALL ? undefined : Number(repo),
    state: state === ALL ? undefined : state as AfterMergeState,
  }), [project, repo, state]);

  return (
    <Shell title="After the merge" signed={signed}>
      <p className="max-w-160 text-sm text-muted-foreground">
        What ran on a repository's main branch after each merge, and how it ended. The factory watches it. It never
        starts, stops or repeats any of it, and it undoes no merge.
      </p>
      <div className="mt-3 mb-2 flex flex-wrap items-center gap-2">
        {named !== null && named.length > 1 && (
          <SearchSelect size="chip" title="Project" search="Search projects" value={project}
                        onChange={(value) => go({ project: value, repo: ALL })}
                        options={[{ value: ALL, label: "All projects" }, ...named.map((p) => ({ value: String(p.id), label: p.name }))]} />
        )}
        {repos.length > 1 && (
          <SearchSelect size="chip" title="Repository" search="Search repositories" value={repo}
                        onChange={(value) => go({ repo: value })}
                        options={[
                          { value: ALL, label: "All repositories" },
                          ...repos.map((r) => ({ value: String(r.id), label: r.host_ref, note: project === ALL ? r.project : undefined })),
                        ]} />
        )}
        <Select value={state} onValueChange={(value) => go({ state: value })}>
          <SelectTrigger size="chip" aria-label="Outcome"><SelectValue /></SelectTrigger>
          <SelectContent>
            <SelectItem value={ALL}>Any outcome</SelectItem>
            {Object.entries(AFTER_MERGE_STATES).map(([name, { label }]) => (
              <SelectItem key={name} value={name}>{name === "gave_up" ? STILL_RUNNING : label}</SelectItem>
            ))}
          </SelectContent>
        </Select>
      </div>
      {/* A new choice starts the list again from its top. */}
      <Listed key={`${project} ${repo} ${state}`} filter={filter} signed={signed}
              filtered={project !== ALL || repo !== ALL || state !== ALL} />
    </Shell>
  );
}

function Listed({ filter, filtered, signed }: { filter: AfterMergeFilter; filtered: boolean; signed: Signed }) {
  const [count, setCount] = React.useState(PAGE);
  const read = React.useCallback(() => newest(filter, count), [filter, count]);
  const list = useLoaded(read, signed.onSignedOut, ["after_merge"]);
  return (
    <Loaded from={list}>
      {({ records, problems, next_before, count: shown }) => (
        <>
          {problems.length > 0 && (
            <div className="mb-3 space-y-2">
              {problems.map((problem) => (
                <Alert key={problem.repo_id} variant="warning" role="note">
                  <span className="font-medium">{problem.repo}</span>: what ran after its merges could not be read the
                  last time{problem.looked_at && <>, <time dateTime={problem.looked_at}>{when(problem.looked_at)}</time></>}.{" "}
                  {problem.problem}
                </Alert>
              ))}
            </div>
          )}
          {records.length === 0 ? (
            <Empty title={filtered ? "Nothing matches." : "Nothing has merged yet."}>
              {!filtered && (
                <p className="mt-1 text-sm text-muted-foreground">
                  A line appears here when a ticket's change merges. The factory then watches what runs on the main
                  branch for that merge. <Link to="/tickets" className={link}>Go to Tickets</Link>
                </p>
              )}
            </Empty>
          ) : (
            <>
              <List label="After each merge">
                {records.map((record) => <RecordRow key={record.id} record={record} />)}
              </List>
              {next_before !== null && (
                <div className="mt-3 flex justify-center">
                  <Button variant="outline" className="w-full sm:w-auto" busy={shown !== count}
                          onClick={() => setCount(shown + PAGE)}>
                    {shown !== count ? "Loading…" : "Load more"}
                  </Button>
                </div>
              )}
            </>
          )}
        </>
      )}
    </Loaded>
  );
}

/** One merge on a line: its ticket, which opens wherever the row is pressed, the repository and a link to the change,
    the project, when it merged and how what ran stands. Under it, the Engine's sentence on what ran, and the runs
    that failed, each a link. One that failed or was still running, and is its repository's newest, waits on the
    owner: it stands out, and says what to do. */
function RecordRow({ record }: { record: AfterMergeRecord }) {
  const { label, tone } = afterMergeStands(record.state);
  const failed = record.state === "failed";
  return (
    <ListRow tone={tone} hollow={record.state === "nothing"} mark={record.ticket_key} title={record.ticket_title}
             hint={record.ticket_title} open={{ to: ticketPath(record.ticket_kind, record.ticket_id) }}
             sub={dotted(
               record.repo,
               web(record.change_url) && (
                 <a href={record.change_url} target="_blank" rel="noreferrer" className={`relative ${link}`}>
                   {record.change_number ? `Change ${record.change_number}` : "Open the change"}
                 </a>
               ),
             )}
             project={record.project}
             age={<><span className="sr-only">merged </span><When at={record.merged_at} /></>} ageClass="sm:w-28"
             endClass="sm:w-32" end={<StateWord tone={tone} className={cn(failed && "font-semibold")}>{label}</StateWord>}
             className={record.needs_you ? (failed ? "bg-destructive/5" : "bg-warn/5") : undefined}
             below={(
               <>
                 <p className={cn("text-sm break-words",
                   failed ? "text-destructive" : record.state === "gave_up" ? "text-warn" : "text-muted-foreground")}>
                   {coded(record.summary)}
                 </p>
                 {record.failed.length > 0 && (
                   <Runs runs={record.failed} label={`What failed after the merge of ${record.ticket_key}`} className="max-w-160" />
                 )}
                 {record.needs_you && (
                   <p className="text-sm font-medium break-words">
                     This needs you: open what {failed ? "failed" : "was still running"} on the code host, then fix it
                     or run it again there. Then press Look again on the ticket.
                   </p>
                 )}
               </>
             )} />
  );
}
