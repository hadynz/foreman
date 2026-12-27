/* Builds: every job on a connected machine and every run of a repository's checks, newest first. A row opens the build's
   details, and so does an address that names one (`?id=`). The list keeps itself fresh. */
import * as React from "react";
import { api, type Build, type BuildFilter, type BuildState } from "../../lib/api";
import { navigate, useLocation } from "../../lib/router";
import { useLoaded } from "../../lib/use-loaded";
import { BUILD_STATES, BuildOpened, BuildRows } from "./build-rows";
import { Loaded } from "../../components/loaded";
import { Shell, type Signed } from "../../components/shell";
import { Button } from "../../components/ui/button";
import { Empty } from "../../components/ui/list";
import { Segmented, SegmentedItem } from "../../components/ui/segmented";
import { SearchSelect } from "../../components/ui/search-select";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "../../components/ui/select";

const ALL = "all";   // no choice made, in a filter
const PAGE = 50;     // how many builds "Load more" adds
const MOST = 200;    // the most the Engine gives in one answer

/** The newest `count` builds that pass the filter, asked for a page at a time: each page after the first is asked
    for with the `next_before` of the one before. `next_before` in the answer is null when there are no more. */
async function newest(filter: BuildFilter, count: number) {
  const builds: Build[] = [];
  let before: number | undefined;
  let next: number | null;
  do {
    const page = await api.builds({ ...filter, before, limit: Math.min(MOST, count - builds.length) });
    builds.push(...page.builds);
    next = page.next_before;
    before = next ?? undefined;
  } while (next !== null && builds.length < count);
  return { builds, next_before: next, count };
}

export function Builds({ signed }: { signed: Signed }) {
  const projects = useLoaded(api.projects, signed.onSignedOut, ["projects"]);
  const [project, setProject] = React.useState(ALL);
  const [kind, setKind] = React.useState(ALL);
  const [state, setState] = React.useState(ALL);
  const filter = React.useMemo<BuildFilter>(() => ({
    project_id: project === ALL ? undefined : Number(project),
    kind: kind === "job" || kind === "checks" ? kind : undefined,
    state: state === ALL ? undefined : state as BuildState,
  }), [project, kind, state]);
  const named = projects.data?.projects ?? []; // if the projects cannot be read, the builds are shown without that filter
  const asked = useLocation().search.get("id"); // one build to open, named in the address
  return (
    <Shell title="Builds" signed={signed}>
      {asked !== null && /^\d+$/.test(asked) && (
        <BuildOpened id={Number(asked)} signed={signed} onClose={() => navigate("/builds", true)} />
      )}
      <p className="text-sm text-muted-foreground">
        Every job on a connected machine and every run of a repository's checks, newest first.
      </p>
      <div className="mt-3 mb-2 flex flex-wrap items-center gap-2">
        <Segmented aria-label="Kind" value={kind} onValueChange={setKind}>
          <SegmentedItem value={ALL}>All</SegmentedItem>
          <SegmentedItem value="job">Jobs</SegmentedItem>
          <SegmentedItem value="checks">Checks</SegmentedItem>
        </Segmented>
        {named.length > 0 && (
          <SearchSelect size="chip" title="Project" search="Search projects" value={project} onChange={setProject}
                        options={[{ value: ALL, label: "All projects" }, ...named.map((p) => ({ value: String(p.id), label: p.name }))]} />
        )}
        <Select value={state} onValueChange={setState}>
          <SelectTrigger size="chip" aria-label="State"><SelectValue /></SelectTrigger>
          <SelectContent>
            <SelectItem value={ALL}>Any state</SelectItem>
            {Object.entries(BUILD_STATES).map(([name, { label }]) => <SelectItem key={name} value={name}>{label}</SelectItem>)}
          </SelectContent>
        </Select>
      </div>
      {/* A new choice starts the list again from its top. */}
      <Listed key={`${project} ${kind} ${state}`} filter={filter} filtered={project !== ALL || kind !== ALL || state !== ALL}
              signed={signed} />
    </Shell>
  );
}

function Listed({ filter, filtered, signed }: { filter: BuildFilter; filtered: boolean; signed: Signed }) {
  const [count, setCount] = React.useState(PAGE);
  const read = React.useCallback(() => newest(filter, count), [filter, count]);
  const list = useLoaded(read, signed.onSignedOut, ["builds"]);
  return (
    <Loaded from={list}>
      {({ builds, next_before, count: shown }) => builds.length === 0 ? (
        <Empty title={filtered ? "No builds match." : "No builds yet."}>
          {!filtered && (
            <p className="mt-1 text-sm text-muted-foreground">
              A build appears when an agent runs a job on a connected machine, or when a change's checks start.
            </p>
          )}
        </Empty>
      ) : (
        <>
          <BuildRows builds={builds} label="Builds" signed={signed} onChanged={list.reload} />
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
    </Loaded>
  );
}
