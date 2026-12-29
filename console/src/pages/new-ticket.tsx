/* New ticket: what is wanted, for which project, and in which of its repositories when it has several. Start queues
   it at once; a draft waits until the owner starts it. */
import * as React from "react";
import { ChevronDownIcon, FolderIcon, LinkIcon } from "lucide-react";
import { api, ApiError, type FollowUpContext, type Project, type Ticket } from "../lib/api";
import { shipRequest } from "../lib/creation";
import { installed } from "../lib/modules";
import { Advanced } from "../components/advanced";
import { Link, navigate, useLocation } from "../lib/router";
import { useLoaded } from "../lib/use-loaded";
import { useRequest } from "../lib/use-request";
import { CheckField, Field, SelectField, TextField } from "../components/fields";
import { Loaded } from "../components/loaded";
import { automatic, TicketPicker } from "../components/pick";
import { asOwner, Shell, type Signed } from "../components/shell";
import { Alert } from "../components/ui/alert";
import { Button } from "../components/ui/button";

/** What leaving "I want to approve this change myself" off means. A ticket decides it, never a project. */
export const MERGES_BY_ITSELF = "It merges automatically once checks pass unless a safety rule requires approval.";
/** What "Priority" does. */
export const PRIORITY = "Goes to the front of the queue.";
/** What each part of a ticket's own text is for, where it is written and where it is edited. */
export const TICKET_SAYS = {
  title: "A short name for the work, as lists show it.",
  wanted: "What you want, in your own words. The agent works from this.",
  doneWhen: "How to tell that the work is finished.",
};

export function NewTicket({ signed }: { signed: Signed }) {
  const from = useLocation().search.get("from");
  const projects = useLoaded(from === null ? api.projects : null, signed.onSignedOut, ["projects"]);
  return (
    <Shell title="New ticket" signed={signed} form
           crumbs={[{ label: "Tickets", to: "/tickets" }, { label: "New ticket" }]}>
      <div>
        {from !== null ? <LinkedTicket key={from} from={from} signed={signed} /> : <Loaded from={projects}>
          {({ projects }) => projects.length === 0 ? (
            <p>
              There are no projects yet, and a ticket is work in a project's repository. Add a repository, and it
              becomes a project.{" "}
              <Link to="/setup/projects?add" className="text-primary underline">Go to Projects</Link>
            </p>
          ) : (
            <TicketForm projects={projects} signed={signed} />
          )}
        </Loaded>}
      </div>
    </Shell>
  );
}

function LinkedTicket({ from, signed }: { from: string; signed: Signed }) {
  const read = React.useCallback(() => api.ticket(Number(from)), [from]);
  const source = useLoaded(read, signed.onSignedOut);
  return <Loaded from={source}>{({ ticket }) =>
    ticket.state === "done" && ticket.project_id && ticket.repo_id ? (
      <TicketForm projects={[]} signed={signed} source={ticket} />
    ) : <Alert variant="destructive">This ticket is no longer available for follow-up.</Alert>
  }</Loaded>;
}

/** The form previews the source. Once filed, show exactly the snapshot the agent receives. */
export function ContextFrom({ source, compact }: { source: FollowUpContext; compact?: boolean }) {
  const report = [...source.comments].reverse().find((c) => c.who === "agent");
  return (
    <details className="group/context rounded-lg border border-border">
      <summary className="flex cursor-pointer items-start gap-2 p-3 font-medium text-primary before:hidden!">
        <LinkIcon className="mt-0.5 size-4 shrink-0" />
        <span className="min-w-0 flex-1">
          <span>Context from {source.key}</span>
          {!compact && <span className="mt-0.5 block font-normal break-words text-foreground">{source.title}</span>}
        </span>
        <ChevronDownIcon className="mt-0.5 size-4 shrink-0 group-open/context:rotate-180" />
      </summary>
      <div className="space-y-3 border-t border-border p-3 text-sm whitespace-pre-wrap break-words">
        <p><strong className="block">Original request</strong><span>{source.wanted}</span></p>
        {source.done_when && <p><strong className="block">What done looks like</strong>{source.done_when}</p>}
        {source.comments.map((c, i) => (
          <p key={i}><strong className="block">{c === report ? "Final report"
            : c.who === "agent" ? "Agent" : c.who === "owner" ? "Owner" : "Factory"}</strong>{c.body}</p>
        ))}
      </div>
    </details>
  );
}

function TicketForm({ projects, signed, source }: { projects: Project[]; signed: Signed; source?: Ticket }) {
  const [projectId, setProjectId] = React.useState(projects.length === 1 ? String(projects[0].id) : "");
  const [repoId, setRepoId] = React.useState(""); // asked for only where the project has several repositories
  const project = projects.find((p) => String(p.id) === projectId);
  const repos = project && project.repos.length > 1 ? project.repos : [];
  const repo = repos.find((r) => String(r.id) === repoId); // one of the chosen project's, or none
  const [title, setTitle] = React.useState("");
  const [wanted, setWanted] = React.useState("");
  const [doneWhen, setDoneWhen] = React.useState("");
  const [approval, setApproval] = React.useState(false);
  const [choice, setChoice] = React.useState(automatic);
  const [refused, setRefused] = React.useState<string | null>(null); // the Engine's words on a pick it will not take
  const [priority, setPriority] = React.useState(false);
  const [prototypeFirst, setPrototypeFirst] = React.useState(false);
  const [starting, setStarting] = React.useState(false); // which button the request in flight belongs to
  const form = React.useRef<HTMLFormElement>(null);
  const save = useRequest();

  function send(start: boolean) {
    setStarting(start);
    setRefused(null);
    save.run(() => asOwner(signed, async () => {
      try {
        const request = shipRequest({
          project_id: source?.project_id ?? Number(projectId), repo_id: source?.repo_id ?? repo?.id,
          title, wanted, done_when: doneWhen, approval, ...choice, priority, prototype_first: prototypeFirst,
        }, start, Boolean(signed.meta.modules.ideas));
        const { ticket } = await api.addTicket({ ...request, follow_up_from: source?.id });
        navigate(`/tickets/${ticket.id}`, false, source ? { linked: start ? "queued" : "draft" } : null);
      } catch (e) {
        if (!(e instanceof ApiError && ["bad_pick", "bad_routing"].includes(e.code))) throw e;
        setRefused(e.message); // said at the picker
      }
    }));
  }

  const Options = source ? Advanced : React.Fragment;
  return (
    <>
      {/* Enter in a field saves a draft: only pressing Start puts work in the queue. */}
      <form ref={form} onSubmit={(e) => { e.preventDefault(); send(false); }} className="space-y-4">
        {source ? (
          <div className="space-y-2">
            <p className="flex items-center gap-2 text-sm break-all text-muted-foreground">
              <FolderIcon className="size-4 shrink-0" />{source.project}{source.repo !== source.project && ` · ${source.repo}`}
            </p>
            <ContextFrom source={source} />
            <p className="text-sm text-muted-foreground">
              The agent gets the request, what done looks like, comments and final report. {source.key} stays done.
            </p>
          </div>
        ) : <SelectField label="Project" hint="The project this work is for." value={projectId} required
                     onChange={(value) => { setProjectId(value); setRepoId(""); }}
                     search="projects" placeholder="Choose a project"
                     options={projects.map((p) => ({ value: String(p.id), label: p.name }))} />}
        {repos.length > 0 && (
          <SelectField label="Repository" value={repo ? repoId : ""} onChange={setRepoId} required
                       hint="The one repository of this project the ticket works in. A ticket works in one repository."
                       search="repositories" placeholder="Choose a repository"
                       options={repos.map((r) => ({ value: String(r.id), label: r.host_ref }))} />
        )}
        <Field label="Title" hint={source ? undefined : TICKET_SAYS.title} value={title} onChange={(e) => setTitle(e.target.value)} required
               maxLength={200} autoComplete="off" />
        <TextField label="What is wanted" hint={source ? undefined : TICKET_SAYS.wanted} value={wanted}
                   onChange={(e) => setWanted(e.target.value)} required rows={source ? 3 : 5} />
        <TextField label="What done looks like" note="optional" hint={source ? undefined : TICKET_SAYS.doneWhen} value={doneWhen}
                   onChange={(e) => setDoneWhen(e.target.value)} rows={source ? 2 : 3} />
        <Options>
          <TicketPicker agents={signed.meta.agents} value={choice} error={refused} disabled={save.busy}
                        hint="Let Foreman choose the difficulty, select one yourself or choose an exact model."
                        onChoose={(next) => { setChoice(next); setRefused(null); }} />
          <CheckField label="Priority" hint={PRIORITY} checked={priority} onChange={setPriority} />
          <CheckField label="I want to approve this change myself" hint={MERGES_BY_ITSELF} checked={approval}
                      onChange={setApproval} />
          {installed.map(({ name, PrototypeFirst }) => PrototypeFirst && signed.meta.modules[name] && (
            <PrototypeFirst key={name} checked={prototypeFirst} onChange={setPrototypeFirst} />
          ))}
        </Options>
        {source && refused && <Alert variant="destructive">{refused}</Alert>}
        {save.error && <Alert variant="destructive">{save.error}</Alert>}
        <div className={source ? "flex gap-2 [&>button]:flex-1 sm:[&>button]:flex-none" : "flex flex-col gap-3 sm:flex-row sm:gap-2"}>
          <Button size="lg" busy={save.busy && starting} disabled={save.busy}
                  onClick={() => { if (form.current?.reportValidity()) send(true); }}>
            {save.busy && starting ? "Starting…" : "Start"}
          </Button>
          <Button variant="outline" type="submit" size="lg" busy={save.busy && !starting} disabled={save.busy}>
            {save.busy && !starting ? "Saving…" : "Save as draft"}
          </Button>
        </div>
        {source && <Button variant="ghost" className="w-full sm:w-auto" disabled={save.busy}
                           onClick={() => navigate(`/tickets/${source.id}`)}>Cancel</Button>}
      </form>
    </>
  );
}
