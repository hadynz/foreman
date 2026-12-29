/* New idea: what to call it, the idea in the owner's own words, and optionally the project it is about. An idea of a
   project is explored against that project's code, in one of its repositories, and needs no ideas repository; an
   idea with no project is kept in the ideas repository, apart from the projects. Explore starts an agent on it; Plan
   now (an idea of a project only) skips exploring and starts planning; Save for later keeps it as a draft. */
import * as React from "react";
import { api, ApiError, ticketPath, type NewTicket, type Project, type TicketChoice } from "../../lib/api";
import { Link, navigate, useLocation } from "../../lib/router";
import { useLoaded } from "../../lib/use-loaded";
import { useRequest } from "../../lib/use-request";
import { Field, SelectField, TextField } from "../../components/fields";
import { Loaded } from "../../components/loaded";
import { automatic, TicketPicker } from "../../components/pick";
import { asOwner, Shell, type Signed } from "../../components/shell";
import { Alert } from "../../components/ui/alert";
import { Button } from "../../components/ui/button";

/** Where an idea is explored: a project and, where it has several, one of its repositories. None: the ideas repository. */
export type IdeaPlace = { project_id: number; repo_id?: number } | null;

export function ideaRequest(title: string, wanted: string, choice: TicketChoice, start: boolean,
                            place: IdeaPlace = null): NewTicket {
  const { pick, difficulty, routing_agent } = choice;
  return {
    kind: "idea", title, wanted, done_when: "", approval: false, start, pick, difficulty, routing_agent, ...place,
  };
}

/** The one line under the buttons that says when to use each. */
export const WHICH_BUTTON = "Explore when you are not sure what to do. Plan now when you know what you want.";
/** What becomes of an idea with no project, and what each button does then. */
export const NO_PROJECT_BUTTONS = "Explore starts an agent. Save for later keeps a draft.";

/** Save the idea, then plan it at once: the plan's page opens. A refused plan leaves the saved idea open instead. */
export async function planNow(body: NewTicket) {
  const { ticket: idea } = await api.addTicket({ ...body, start: false });
  try {
    const { ticket: plan } = await api.planNow(idea.id);
    navigate(ticketPath(plan.kind, plan.id));
  } catch (e) {
    navigate(ticketPath(idea.kind, idea.id)); // the idea is kept, and its page offers Plan now again
    throw e;
  }
}

const NONE = "none";

export function NewIdea({ signed }: { signed: Signed }) {
  const ideas = useLoaded(api.ideasRepository, signed.onSignedOut);
  const projects = useLoaded(api.projects, signed.onSignedOut, ["projects"]);
  return (
    <Shell title="New idea" signed={signed} form crumbs={[{ label: "Ideas", to: "/ideas" }, { label: "New idea" }]}>
      <div>
        <Loaded from={ideas}>
          {({ repository }) => (
            <Loaded from={projects}>
              {({ projects }) => repository === null && projects.length === 0 ? (
                <p>
                  An idea is explored in a project's code, or kept in an ideas repository. There is neither yet.{" "}
                  <Link to="/setup/projects?add" className="text-primary underline">Add a project</Link>, or{" "}
                  <Link to="/setup/ideas" className="text-primary underline">choose an ideas repository under Settings → Modules → Ideas and prototypes</Link>.
                </p>
              ) : (
                <IdeaForm signed={signed} projects={projects} ideasRepository={repository !== null} />
              )}
            </Loaded>
          )}
        </Loaded>
      </div>
    </Shell>
  );
}

function IdeaForm({ signed, projects, ideasRepository }: { signed: Signed; projects: Project[]; ideasRepository: boolean }) {
  const asked = useLocation().search.get("project"); // opened from a project: it is chosen already
  const first = projects.find((p) => String(p.id) === asked) ?? (ideasRepository ? null : projects[0] ?? null);
  const [projectId, setProjectId] = React.useState(first ? String(first.id) : NONE);
  const [repoId, setRepoId] = React.useState(""); // asked for only where the project has several repositories
  const project = projects.find((p) => String(p.id) === projectId) ?? null;
  const repos = project && project.repos.length > 1 ? project.repos : [];
  const repo = repos.find((r) => String(r.id) === repoId);
  const [title, setTitle] = React.useState("");
  const [wanted, setWanted] = React.useState("");
  const [choice, setChoice] = React.useState(automatic);
  const [refused, setRefused] = React.useState<string | null>(null); // the Engine's words on a pick it will not take
  const [pressed, setPressed] = React.useState<"explore" | "plan" | "save">("save"); // the button in flight
  const form = React.useRef<HTMLFormElement>(null);
  const save = useRequest();
  const place: IdeaPlace = project ? { project_id: project.id, ...(repo ? { repo_id: repo.id } : {}) } : null;

  function send(button: "explore" | "plan" | "save") {
    setPressed(button);
    setRefused(null);
    save.run(() => asOwner(signed, async () => {
      const body = ideaRequest(title, wanted, choice, button === "explore", place);
      try {
        if (button === "plan") {
          await planNow(body);
          return;
        }
        const { ticket } = await api.addTicket(body);
        navigate(`/ideas/${ticket.id}`);
      } catch (e) {
        if (!(e instanceof ApiError && ["bad_pick", "bad_routing"].includes(e.code))) throw e;
        setRefused(e.message); // said at the picker
      }
    }));
  }
  const busy = (button: typeof pressed) => save.busy && pressed === button;

  return (
    <>
      {/* Enter in a field saves for later: only pressing Explore or Plan now starts an agent. */}
      <form ref={form} onSubmit={(e) => { e.preventDefault(); send("save"); }} className="space-y-4">
        {projects.length > 0 && (
          <SelectField label="Project" note={ideasRepository ? "optional" : undefined} value={projectId}
                       onChange={(value) => { setProjectId(value); setRepoId(""); }}
                       hint={ideasRepository
                         ? "The project whose code the agent reads while it explores. With none, the idea is kept in the ideas repository."
                         : "The project whose code the agent reads while it explores. Choose an ideas repository under Settings for ideas with no project."}
                       search="projects" placeholder="Choose a project"
                       options={[
                         ...(ideasRepository ? [{ value: NONE, label: "No project" }] : []),
                         ...projects.map((p) => ({ value: String(p.id), label: p.name })),
                       ]} />
        )}
        {repos.length > 0 && (
          <SelectField label="Repository" value={repo ? repoId : ""} onChange={setRepoId} required
                       hint="The one repository of this project whose code the agent reads. An idea is explored in one."
                       search="repositories" placeholder="Choose a repository"
                       options={repos.map((r) => ({ value: String(r.id), label: r.host_ref }))} />
        )}
        <Field label="Name" hint="A short name for the idea, as lists show it." value={title}
               onChange={(e) => setTitle(e.target.value)} required maxLength={200} autoComplete="off" />
        <TextField label="The idea, in your own words" value={wanted} onChange={(e) => setWanted(e.target.value)}
                   hint="What you have in mind, as roughly as you like. An agent explores it with you in rounds, and builds nothing."
                   required rows={6} />
        <TicketPicker agents={signed.meta.agents} value={choice} error={refused} disabled={save.busy}
                      hint="Let Foreman choose the difficulty, select one yourself or choose an exact model."
                      onChoose={(next) => { setChoice(next); setRefused(null); }} />
        {save.error && <Alert variant="destructive">{save.error}</Alert>}
        <div className="flex flex-col gap-3 sm:flex-row sm:gap-2">
          <Button size="lg" busy={busy("explore")} disabled={save.busy}
                  onClick={() => { if (form.current?.reportValidity()) send("explore"); }}>
            {busy("explore") ? "Starting…" : "Explore"}
          </Button>
          {project && (
            <Button variant="outline" size="lg" busy={busy("plan")} disabled={save.busy}
                    onClick={() => { if (form.current?.reportValidity()) send("plan"); }}>
              {busy("plan") ? "Starting…" : "Plan now"}
            </Button>
          )}
          <Button variant="outline" type="submit" size="lg" busy={busy("save")} disabled={save.busy}>
            {busy("save") ? "Saving…" : "Save for later"}
          </Button>
        </div>
        <p className="text-sm text-muted-foreground">{project ? WHICH_BUTTON : NO_PROJECT_BUTTONS}</p>
      </form>
    </>
  );
}
