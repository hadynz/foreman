/* New ticket: what is wanted, for which project, and in which of its repositories when it has several. Start queues
   it at once; a draft waits until the owner starts it. */
import * as React from "react";
import { api, ApiError, type Project } from "../lib/api";
import { shipRequest } from "../lib/creation";
import { installed } from "../lib/modules";
import { Link, navigate } from "../lib/router";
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
  const projects = useLoaded(api.projects, signed.onSignedOut, ["projects"]);
  return (
    <Shell title="New ticket" signed={signed} form
           crumbs={[{ label: "Tickets", to: "/tickets" }, { label: "New ticket" }]}>
      <div>
        <Loaded from={projects}>
          {({ projects }) => projects.length === 0 ? (
            <p>
              There are no projects yet, and a ticket is work in a project's repository. Add a repository, and it
              becomes a project.{" "}
              <Link to="/setup/projects?add" className="text-primary underline">Go to Projects</Link>
            </p>
          ) : (
            <TicketForm projects={projects} signed={signed} />
          )}
        </Loaded>
      </div>
    </Shell>
  );
}

function TicketForm({ projects, signed }: { projects: Project[]; signed: Signed }) {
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
        const { ticket } = await api.addTicket(shipRequest({
          project_id: Number(projectId), ...(repo ? { repo_id: repo.id } : {}),
          title, wanted, done_when: doneWhen, approval, ...choice, priority, prototype_first: prototypeFirst,
        }, start, Boolean(signed.meta.modules.ideas)));
        navigate(`/tickets/${ticket.id}`);
      } catch (e) {
        if (!(e instanceof ApiError && ["bad_pick", "bad_routing"].includes(e.code))) throw e;
        setRefused(e.message); // said at the picker
      }
    }));
  }

  return (
    <>
      {/* Enter in a field saves a draft: only pressing Start puts work in the queue. */}
      <form ref={form} onSubmit={(e) => { e.preventDefault(); send(false); }} className="space-y-4">
        <SelectField label="Project" hint="The project this work is for." value={projectId} required
                     onChange={(value) => { setProjectId(value); setRepoId(""); }}
                     search="projects" placeholder="Choose a project"
                     options={projects.map((p) => ({ value: String(p.id), label: p.name }))} />
        {repos.length > 0 && (
          <SelectField label="Repository" value={repo ? repoId : ""} onChange={setRepoId} required
                       hint="The one repository of this project the ticket works in. A ticket works in one repository."
                       search="repositories" placeholder="Choose a repository"
                       options={repos.map((r) => ({ value: String(r.id), label: r.host_ref }))} />
        )}
        <Field label="Title" hint={TICKET_SAYS.title} value={title} onChange={(e) => setTitle(e.target.value)} required
               maxLength={200} autoComplete="off" />
        <TextField label="What is wanted" hint={TICKET_SAYS.wanted} value={wanted}
                   onChange={(e) => setWanted(e.target.value)} required rows={5} />
        <TextField label="What done looks like" note="optional" hint={TICKET_SAYS.doneWhen} value={doneWhen}
                   onChange={(e) => setDoneWhen(e.target.value)} rows={3} />
        <TicketPicker agents={signed.meta.agents} value={choice} error={refused} disabled={save.busy}
                      hint="Let Foreman choose the difficulty, select one yourself or choose an exact model."
                      onChoose={(next) => { setChoice(next); setRefused(null); }} />
        <CheckField label="Priority" hint={PRIORITY} checked={priority} onChange={setPriority} />
        <CheckField label="I want to approve this change myself" hint={MERGES_BY_ITSELF} checked={approval}
                    onChange={setApproval} />
        {installed.map(({ name, PrototypeFirst }) => PrototypeFirst && signed.meta.modules[name] && (
          <PrototypeFirst key={name} checked={prototypeFirst} onChange={setPrototypeFirst} />
        ))}
        {save.error && <Alert variant="destructive">{save.error}</Alert>}
        <div className="flex flex-col gap-3 sm:flex-row sm:gap-2">
          <Button size="lg" busy={save.busy && starting} disabled={save.busy}
                  onClick={() => { if (form.current?.reportValidity()) send(true); }}>
            {save.busy && starting ? "Starting…" : "Start"}
          </Button>
          <Button variant="outline" type="submit" size="lg" busy={save.busy && !starting} disabled={save.busy}>
            {save.busy && !starting ? "Saving…" : "Save as draft"}
          </Button>
        </div>
      </form>
    </>
  );
}
