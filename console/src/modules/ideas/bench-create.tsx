import type { BenchIdeaProps } from "../../bench/composer";
import { useDraft } from "../../bench/drafts";
import { DraftReview, Routing, SubmitActions } from "../../bench/ticket-review";
import { Loaded } from "../../components/loaded";
import { asOwner } from "../../components/shell";
import { SearchSelect } from "../../components/ui/search-select";
import { api } from "../../lib/api";
import { Link, useIsBehind } from "../../lib/router";
import { useLoaded } from "../../lib/use-loaded";
import { ideaRequest, NO_PROJECT_BUTTONS, planNow, WHICH_BUTTON, type IdeaPlace } from "./new-idea";

const NONE = "none";

/** Only mounted for an idea review. Returning from Setup must verify its repository again. The idea is of the project
    open on Bench when Idea was chosen, until the owner picks another project or none here; a project with several
    repositories is asked which. An idea of a project needs no ideas repository. */
export function BenchIdea({ title, wanted, onSubmit, back, projects, projectId, ...routing }: BenchIdeaProps) {
  const behind = useIsBehind();
  const ideas = useLoaded(behind ? null : api.ideasRepository, routing.signed.onSignedOut, ["projects"]);
  const { draft, setDraft, request, clear } = useDraft();
  const chosen = draft.idea.place; // what the owner picked here; until then, the project open on Bench
  const project = projects.find((p) => p.id === (chosen ? chosen.projectId : projectId)) ?? null;
  const repoId = project?.repos.length === 1 ? project.repos[0].id : chosen?.repoId ?? null;
  const repo = project?.repos.find((r) => r.id === repoId) ?? null;
  const hasRepository = !!ideas.data?.repository && !ideas.error;
  const ready = project ? !!repo : hasRepository;
  const place: IdeaPlace = project && repo ? { project_id: project.id, repo_id: repo.id } : null;
  const choose = (projectId: number | null, repoId: number | null = null) =>
    setDraft({ ...draft, idea: { ...draft.idea, place: { projectId, repoId } } });
  const plan = () => request.run(() => asOwner(routing.signed, async () => {
    await planNow(ideaRequest(title, wanted, routing.choice, false, place));
    clear();
  }));

  return (
    <DraftReview back={back} busy={routing.busy} actions={ideas.data && ready && (
      <>
        {project && <button type="button" disabled={routing.busy} onClick={plan}>Plan now</button>}
        <SubmitActions save="Save for later" start="Explore" busy={routing.busy}
                       onSubmit={(start) => onSubmit(ideaRequest(title, wanted, routing.choice, start, place))} />
      </>
    )}>
      <Loaded from={ideas}>
        {({ repository }) => (
          <>
            <p className="bc-label" aria-hidden>Project and agent</p>
            <div className="bc-options">
              {(projects.length > 0) && (
                <SearchSelect title="Project" search="Search projects" disabled={routing.busy} className="w-fit max-w-full"
                              value={project ? String(project.id) : repository ? NONE : ""} placeholder="Choose a project"
                              onChange={(value) => choose(value === NONE ? null : Number(value))}
                              options={[
                                ...(repository ? [{ value: NONE, label: "No project" }] : []),
                                ...projects.map((p) => ({ value: String(p.id), label: `In ${p.name}` })),
                              ]} />
              )}
              {project && project.repos.length > 1 && (
                <SearchSelect title="Repository" search="Search repositories" disabled={routing.busy} className="w-fit max-w-full"
                              value={repo ? String(repo.id) : ""} placeholder="Which repository?"
                              onChange={(value) => choose(project.id, Number(value))}
                              options={project.repos.map((r) => ({ value: String(r.id), label: r.host_ref }))} />
              )}
              <Routing {...routing} />
            </div>
            {project && !repo ? (
              <p className="bc-hint">{project.name} has {project.repos.length} repositories. Choose the one whose code the agent reads.</p>
            ) : !project && repository === null ? (
              <p>Ideas with no project need a repository. Choose a project, or <Link to="/setup/ideas">choose an ideas repository</Link>.</p>
            ) : (
              <p className="bc-hint">{project ? WHICH_BUTTON : NO_PROJECT_BUTTONS}</p>
            )}
          </>
        )}
      </Loaded>
    </DraftReview>
  );
}
