/* Builds as rows: jobs on connected machines and runs of a repository's checks, each opening its details over the page (a
   dialog, or a sheet on a phone). The Builds page and a ticket's page both show them this way. */
import * as React from "react";
import { api, ApiError, type Build, type BuildDetails, type BuildState } from "../../lib/api";
import { Link } from "../../lib/router";
import { useLoaded } from "../../lib/use-loaded";
import { useRequest } from "../../lib/use-request";
import { lasted, when } from "../../lib/utils";
import { Runs } from "../../components/after-merge";
import { coded } from "../../components/code";
import { asOwner, type Signed } from "../../components/shell";
import { Mark, type MarkStatus } from "../../components/status-mark";
import { Alert } from "../../components/ui/alert";
import { Badge, type Tone } from "../../components/ui/badge";
import { Button } from "../../components/ui/button";
import { dotted, List, ListRow, StateWord, Tag, When } from "../../components/ui/list";
import {
  ResponsiveDialog, ResponsiveDialogBody, ResponsiveDialogContent, ResponsiveDialogDescription, ResponsiveDialogFooter,
  ResponsiveDialogHeader, ResponsiveDialogTitle,
} from "../../components/ui/responsive-dialog";

/* The words the owner sees for a build's state. */
export const BUILD_STATES: Record<BuildState, { label: string; tone: Tone; mark: MarkStatus }> = {
  waiting: { label: "Waiting", mark: "Waiting", tone: "secondary" },
  running: { label: "Running", mark: "Running", tone: "default" },
  done: { label: "Done", mark: "Completed", tone: "success" },
  failed: { label: "Failed", mark: "Failed", tone: "destructive" },
  cancelled: { label: "Cancelled", mark: "Cancelled", tone: "secondary" },
};

/** A build that can still change by itself: it waits for its turn, or it is running. */
export const isLive = (build: Build) => build.state === "waiting" || build.state === "running";

const EVERY = 2000; // how often an open job that is still going is read again, in milliseconds: for its log
const link = "text-primary underline";
const web = (url: string | null | undefined): url is string => !!url && /^https?:\/\//.test(url);
const commit = (build: Build) => (build.head_commit ?? "").slice(0, 7);

function diagnosticsResult(build: Build) {
  if (build.diagnostics_exit_code != null) return `Diagnostics exited ${build.diagnostics_exit_code}`;
  if (build.diagnostics_error) return "Diagnostics stopped";
  if (!isLive(build)) return "Diagnostics did not run";
  return build.exit_code == null ? "Diagnostics pending" : "Diagnostics running";
}

function StateBadge({ state, className }: { state: BuildState; className?: string }) {
  const { label, tone } = BUILD_STATES[state] ?? { label: state, tone: "secondary" as Tone };
  return <Badge variant={tone} className={className}>{label}</Badge>;
}

/** How long it waited and how long it ran, in a few words. A checks run never waits. */
function timing(build: Build) {
  if (build.state === "waiting") return "waiting for its turn";
  const parts: string[] = [];
  if (build.kind === "job" && build.waited_seconds !== null) parts.push(`waited ${lasted(build.waited_seconds)}`);
  if (build.seconds !== null) parts.push(`${build.state === "running" ? "running for" : "ran"} ${lasted(build.seconds)}`);
  return parts.length > 0 ? parts.join(" · ") : "never started";
}

/** Builds, one a row, in the order given. A row opens the build's details. `ticket`: name each build's ticket, with
    a link to it. `onChanged` is called when the owner changed a build, so the caller can read its list again. */
export function BuildRows({ builds, label, signed, ticket = true, onChanged }: {
  builds: Build[]; label: string; signed: Signed; ticket?: boolean; onChanged?: () => void;
}) {
  // The build that is open stays open if the list is read again without it, such as a list of running builds.
  const [opened, setOpened] = React.useState<Build | null>(null);
  const open = opened && (builds.find((build) => build.id === opened.id) ?? opened);
  return (
    <>
      <List label={label}>
        {builds.map((build) => <BuildRow key={build.id} build={build} ticket={ticket} onOpen={() => setOpened(build)} />)}
      </List>
      {open && <BuildSheet key={open.id} row={open} signed={signed} onClose={() => setOpened(null)} onChanged={onChanged} />}
    </>
  );
}

/** One build opened by its id alone, as a link from another page asks: its details over the page, or why it could
    not be read. */
export function BuildOpened({ id, signed, onClose }: { id: number; signed: Signed; onClose: () => void }) {
  const read = React.useCallback(() => api.buildDetails(id), [id]);
  const found = useLoaded(read, signed.onSignedOut);
  if (found.error) return <Alert variant="destructive" className="mb-3">{found.error}</Alert>;
  if (!found.data) return null;
  return <BuildSheet key={id} row={found.data.build} signed={signed} onClose={onClose} />;
}

/** One build on a line: its key or commit, what it ran, its ticket, when, and how it stands, with a tag on a job that
    uses its machine's desktop. The title's own area is stretched over the whole row, so the row opens wherever it is
    pressed; the links sit above it. */
function BuildRow({ build, ticket, onOpen }: { build: Build; ticket: boolean; onOpen: () => void }) {
  const job = build.kind === "job";
  const { label, tone, mark } = BUILD_STATES[build.state] ?? { label: build.state, tone: "secondary", mark: "Unknown" };
  const command = (build.command ?? "").split("\n")[0];
  return (
    <ListRow dot={false} markClass="flex gap-2 sm:w-22"
             mark={<><Mark status={mark} /><span className="truncate">{job ? build.key : commit(build)}</span></>}
             title={job ? <span className="font-mono">{command}</span> : "Checks"} hint={job ? command : undefined}
             open={{ onClick: onOpen }}
             sub={dotted(
               ticket && (
                 <Link to={`/tickets/${build.ticket_id}`} className="relative hover:underline">
                   <span className="font-mono">{build.ticket_key}</span> {build.ticket_title}
                 </Link>
               ),
               job && build.desktop === true && <Tag className="align-middle">desktop</Tag>,
               job ? build.machine && <>on {build.machine}</>
                 : web(build.url) && <a href={build.url} target="_blank" rel="noreferrer" className={`relative ${link}`}>Open the change</a>,
               job && build.diagnostics && (build.diagnostics_error || build.diagnostics_exit_code)
                 ? <span className="text-warn">{diagnosticsResult(build)}</span> : null,
               timing(build),
             )}
             project={ticket ? build.project ?? "" : undefined} age={<When at={build.queued_at} />} ageClass="sm:w-28"
             endClass="sm:w-20" end={<StateWord tone={tone}>{label}</StateWord>} />
  );
}

/** One build's details, over the page. It opens with what its row says, then reads the build itself, and again when
    the Engine hints that a build changed. A job's log grows with no hint to say so, so a job that is still going is
    read on a timer of its own as well. */
function BuildSheet({ row, signed, onClose, onChanged }: {
  row: Build; signed: Signed; onClose: () => void; onChanged?: () => void;
}) {
  const read = React.useCallback(() => api.buildDetails(row.id), [row.id]);
  const [live, setLive] = React.useState(isLive(row));
  const loaded = useLoaded(read, signed.onSignedOut, ["builds"], live && row.kind === "job" ? EVERY : undefined);
  const details: BuildDetails | null = loaded.data?.build ?? null;
  const build: Build = details ?? row;
  const going = isLive(build);
  React.useEffect(() => setLive(going), [going]);
  const cancel = useRequest();
  const job = build.kind === "job";
  const failed = build.failed ?? [];
  const gets = build.gets ?? [];

  return (
    <ResponsiveDialog open onOpenChange={(next) => { if (!next && !cancel.busy) onClose(); }}>
      <ResponsiveDialogContent className="sm:max-w-2xl">
        <ResponsiveDialogHeader>
          <ResponsiveDialogTitle>
            {job ? <>Job <span className="font-mono">{build.key}</span></> : <>Checks <span className="font-mono">{commit(build)}</span></>}
          </ResponsiveDialogTitle>
          <ResponsiveDialogDescription className="break-words">
            <span className="font-mono">{build.ticket_key}</span> {build.ticket_title}{build.project && ` · ${build.project}`}
          </ResponsiveDialogDescription>
        </ResponsiveDialogHeader>
        <ResponsiveDialogBody className="space-y-3">
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
            <StateBadge state={build.state} />
            {job && build.desktop === true && <Tag>desktop</Tag>}
            <p className="text-sm text-muted-foreground">
              <time dateTime={build.queued_at}>{when(build.queued_at)}</time> · {timing(build)}
            </p>
          </div>
          {build.reason && <p className="text-sm break-words">{coded(build.reason)}</p>}
          {loaded.error && <Alert variant="destructive">{loaded.error}</Alert>}
          {cancel.error && <Alert variant="destructive">{cancel.error}</Alert>}

          {job ? (
            <>
              <dl className="space-y-2 text-sm">
                <div>
                  <dt className="text-muted-foreground">Command</dt>
                  <dd className="font-mono text-xs break-all whitespace-pre-wrap">{build.command}</dd>
                </div>
                <div className="flex flex-wrap gap-x-6 gap-y-2">
                  <div>
                    <dt className="text-muted-foreground">Connected machine</dt>
                    <dd className="break-words">{build.machine ?? "None"}</dd>
                  </div>
                  <div>
                    <dt className="text-muted-foreground">Exit code</dt>
                    <dd className="font-mono">{build.exit_code ?? "None"}</dd>
                  </div>
                </div>
                {build.diagnostics && (
                  <div>
                    <dt className="text-muted-foreground">{diagnosticsResult(build)}</dt>
                    <dd className="font-mono text-xs break-all whitespace-pre-wrap">{build.diagnostics}</dd>
                    {build.diagnostics_error && <dd className="text-warn break-words">{build.diagnostics_error}</dd>}
                  </div>
                )}
                <div>
                  <dt className="text-muted-foreground">Files requested</dt>
                  {gets.length === 0 ? <dd>None</dd>
                    : gets.map((path) => <dd key={path} className="font-mono text-xs break-all">{path}</dd>)}
                </div>
              </dl>
              <div>
                <h3 className="text-sm text-muted-foreground">Log</h3>
                {build.log_cut && (
                  <p className="text-sm text-warn">
                    The log was cut: only its beginning and its end were kept. A line in it says where.
                  </p>
                )}
                {details === null ? (
                  !loaded.error && <p className="text-sm text-muted-foreground">Loading…</p>
                ) : details.log === "" ? (
                  <p className="text-sm text-muted-foreground">
                    {build.state === "waiting" ? "Nothing yet. The job has not started." : going ? "Nothing yet." : "The command printed nothing."}
                  </p>
                ) : (
                  <Log text={details.log} />
                )}
              </div>
            </>
          ) : (
            <>
              {web(build.url) && (
                <p className="text-sm">
                  <a href={build.url} target="_blank" rel="noreferrer" className={link}>Open the change on its code host</a>
                </p>
              )}
              <div>
                <h3 className="text-sm text-muted-foreground">Failed checks</h3>
                {failed.length === 0 ? (
                  <p className="text-sm">{going ? "None so far." : "None."}</p>
                ) : (
                  <Runs runs={failed} label="Failed checks" />
                )}
              </div>
            </>
          )}
        </ResponsiveDialogBody>
        <ResponsiveDialogFooter>
          {job && going && (
            <Button variant="destructive" size="lg" className="sm:mr-auto" busy={cancel.busy}
                    onClick={() => cancel.run(async () => {
                      try {
                        await asOwner(signed, async () => { await api.cancelJob(build.id); });
                      } catch (e) {
                        if (!(e instanceof ApiError && e.status === 409)) throw e; // already over: just show how it ended
                      } finally {
                        loaded.reload();
                        onChanged?.();
                      }
                    })}>
              {cancel.busy ? "Cancelling…" : "Cancel job"}
            </Button>
          )}
          <Button variant="outline" size="lg" disabled={cancel.busy} onClick={onClose}>Close</Button>
        </ResponsiveDialogFooter>
      </ResponsiveDialogContent>
    </ResponsiveDialog>
  );
}

/** A job's output in a box that scrolls. It opens at the end, where a failure says why, and stays at the newest line
    as more arrives unless the reader has scrolled up to read. */
function Log({ text }: { text: string }) {
  const box = React.useRef<HTMLPreElement>(null);
  const atEnd = React.useRef(true);
  React.useLayoutEffect(() => {
    const el = box.current;
    if (el && atEnd.current) el.scrollTop = el.scrollHeight;
  }, [text]);
  return (
    <pre ref={box} tabIndex={0} aria-label="Log"
         onScroll={(e) => {
           const el = e.currentTarget;
           atEnd.current = el.scrollHeight - el.scrollTop - el.clientHeight < 24;
         }}
         className="mt-1 max-h-72 overflow-auto rounded-md border border-border bg-background p-3 font-mono text-xs whitespace-pre outline-none focus-visible:ring-[3px] focus-visible:ring-ring/50">
      {text}
    </pre>
  );
}
