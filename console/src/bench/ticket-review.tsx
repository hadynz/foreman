import * as React from "react";
import { ChevronDownIcon, PencilIcon } from "lucide-react";
import { CheckField } from "../components/fields";
import { TicketPicker } from "../components/pick";
import type { Signed } from "../components/shell";
import { SearchSelect } from "../components/ui/search-select";
import type { Project, TicketChoice } from "../lib/api";
import { shipRequest, titleFor, validWords } from "../lib/creation";
import { installed } from "../lib/modules";
import { Link } from "../lib/router";
import { MERGES_BY_ITSELF, PRIORITY, TICKET_SAYS } from "../pages/new-ticket";
import { CardFooter } from "./card";
import { onPhone } from "./sheet";
import { isContinue } from "./shortcut";
import { type Draft, type Mode, useDraft } from "./drafts";

/** A new selection may take the sole repository. A reviewed pair must remain an exact match. */
export function chooseProject(projects: Project[], id: number | null): Partial<Draft> {
  const project = projects.find((p) => p.id === id);
  if (!project) return { step: "project", candidate: null };
  if (project.repos.length !== 1) return { step: "repository", candidate: project.id };
  return { step: "review", projectId: project.id, repoId: project.repos[0].id, candidate: null };
}

export function destination(projects: Project[], draft: Draft) {
  const project = projects.find((p) => p.id === draft.projectId);
  const repo = project?.repos.find((r) => r.id === draft.repoId);
  return project && repo ? { project, repo } : null;
}

export function Destination({ projects, onProject, back }: {
  projects: Project[]; onProject: (id: number) => void; back: React.ReactNode;
}) {
  const { draft, setDraft, resetError } = useDraft();
  const candidate = projects.find((p) => p.id === draft.candidate);
  const canCancel = !!destination(projects, draft);
  return (
    <>
      <div className="bench-summary">
        {!projects.length || candidate?.repos.length === 0 ? (
          <p>Add a repository to start a ticket. <Link to="/setup/projects?add">Add a project</Link></p>
        ) : candidate ? (
          <>
            <h3>Which repository in {candidate.name}?</h3>
            <SearchSelect title="Repository" search="Search repositories" placeholder="Choose a repository" value=""
                          options={candidate.repos.map((r) => ({ label: r.host_ref, value: String(r.id) }))}
                          onChange={(id) => {
                            resetError();
                            setDraft({ ...draft, step: "review", projectId: candidate.id, repoId: Number(id), candidate: null });
                          }} />
          </>
        ) : (
          <>
            <h3>Which project is this for?</h3>
            <SearchSelect title="Project" search="Search projects" placeholder="Choose a project" value=""
                          options={projects.map((p) => ({ label: p.name, value: String(p.id) }))}
                          onChange={(id) => onProject(Number(id))} />
          </>
        )}
      </div>
      <CardFooter leading={back} actions={(candidate || canCancel) && (
        <>
          {candidate && <button type="button" onClick={() => setDraft({ ...draft, step: "project", candidate: null })}>
            Change project
          </button>}
          {canCancel && <button type="button" onClick={() => setDraft({ ...draft, step: "review", candidate: null })}>
            Cancel
          </button>}
        </>
      )} />
    </>
  );
}

type Field = NonNullable<Draft["edit"]>["field"];

/** What a field of a draft is called: above it while it is edited, and in a phone's sheet bar. */
export function editLabel(field: Field, mode: Mode) {
  return field === "title" ? mode === "idea" ? "Idea name" : "Ticket title"
    : field === "wanted" ? "Description" : "What done looks like";
}

export function EditLine({ mode }: { mode: Mode }) {
  const { draft, setDraft } = useDraft();
  const edit = draft.edit!;
  const { field, value } = edit;
  const title = field === "title";
  const label = editLabel(field, mode);
  const limit = title ? 200 : 20000;
  const tooLong = [...value].length > limit;
  const valid = !tooLong && (field === "doneWhen" || value.trim().length > 0);
  const cancel = () => setDraft({ ...draft, edit: null });
  const selected = React.useRef(false);
  const area = React.useRef<HTMLTextAreaElement | null>(null);
  function apply() {
    if (!valid) return;
    if (field === "title") setDraft({ ...draft, [mode]: { ...draft[mode], title: value }, edit: null });
    else if (field === "wanted") setDraft({
      ...draft, [mode]: { ...draft[mode], title: draft[mode].title ?? titleFor(draft.wanted) }, wanted: value, selection: [value.length, value.length, "none"], edit: null });
    else setDraft({ ...draft, doneWhen: value, edit: null });
  }
  const props = {
    autoFocus: true, "aria-label": label, value,
    onChange: (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) =>
      setDraft({ ...draft, edit: { field, value: e.target.value } }),
    onKeyDown: (e: React.KeyboardEvent) => {
      if (e.nativeEvent.isComposing) return;
      if (e.key === "Escape") { e.stopPropagation(); cancel(); }
      if (isContinue(e) || (title && e.key === "Enter" && !e.shiftKey)) { e.preventDefault(); apply(); }
    },
  };
  return (
    <>
      <div className="bench-summary">
        <h3>{label}</h3>
        {title ? <input {...props} autoComplete="off" /> : (
          <textarea {...props} rows={3} ref={(el) => {
            area.current = el;
            if (!el || field !== "wanted" || selected.current) return;
            selected.current = true;
            // On a phone the first key would replace a selection the owner cannot see whole: start at the end.
            if (onPhone()) el.setSelectionRange(el.value.length, el.value.length);
            else el.select();
          }} />
        )}
        {field === "wanted" && value && (
          <button type="button" aria-label="Clear description" title="Clear description"
                  onClick={() => { setDraft({ ...draft, edit: { field, value: "" } }); area.current?.focus(); }}>Clear text</button>
        )}
        <p className="bc-hint">{mode === "ship" ? TICKET_SAYS[field] : title ? "A short name for your idea." : "Your idea, in your own words."}</p>
        {tooLong && <p role="alert">Use at most {limit.toLocaleString()} characters.</p>}
      </div>
      <CardFooter actions={
        <>
          <button type="button" className="bc-cancel" onClick={cancel}>Cancel</button>
          <button type="button" className="primary" disabled={!valid} onClick={apply}>Apply</button>
        </>
      } />
    </>
  );
}

export type RoutingProps = {
  signed: Signed; choice: TicketChoice; busy: boolean; error: string | null; onChoice: (choice: TicketChoice) => void;
};

export function Routing({ signed, busy, error, choice, onChoice }: RoutingProps) {
  const picker = React.useRef<HTMLDivElement>(null);
  React.useEffect(() => {
    if (error && !busy) picker.current?.querySelector("button")?.focus();
  }, [error, busy]);
  return (
    <div ref={picker} className="bc-picker">
      <TicketPicker agents={signed.meta.agents} value={choice} onChoose={onChoice} error={error} disabled={busy} />
    </div>
  );
}

export function DraftReview({ back, busy, actions, children }: {
  back: React.ReactNode; busy: boolean; actions?: React.ReactNode; children: React.ReactNode;
}) {
  const { draft, setDraft } = useDraft();
  return (
    <>
      <div className="bench-summary">
        <p className="bc-label" aria-hidden>Description</p>
        <button type="button" className="bc-prose" disabled={busy} aria-label="Edit description"
                aria-description={draft.wanted} data-edit="wanted"
                onClick={() => setDraft({ ...draft, edit: { field: "wanted", value: draft.wanted } })}>
          <span>{draft.wanted}</span><PencilIcon size={13} aria-hidden />
        </button>
        {children}
      </div>
      <CardFooter leading={back} actions={actions} />
    </>
  );
}

export function SubmitActions({ save, start, busy, ready = true, onSubmit }: {
  save: string; start: string; busy: boolean; ready?: boolean; onSubmit: (start: boolean) => void;
}) {
  return (
    <>
      <button type="button" disabled={busy} onClick={() => onSubmit(false)}>{save}</button>
      <button type="button" className="primary" aria-keyshortcuts="Meta+Enter Control+Enter" disabled={busy || !ready} onClick={() => onSubmit(true)}>
        {start}
      </button>
    </>
  );
}

export function TicketReview({ title, ready, target, back, ...routing }: RoutingProps & {
  back: React.ReactNode;
  title: string; ready: boolean; target: NonNullable<ReturnType<typeof destination>>;
}) {
  const { draft, setDraft, send } = useDraft();
  const [options, setOptions] = React.useState(false);
  const { signed, busy } = routing;
  const { project, repo } = target;
  function submit(start: boolean) {
    const body = shipRequest({
      title, wanted: draft.wanted, done_when: draft.doneWhen, project_id: project.id, repo_id: repo.id,
      approval: draft.approval, priority: draft.priority, prototype_first: draft.prototypeFirst, ...draft.ship.choice,
    }, start, Boolean(signed.meta.modules.ideas));
    if ((!start || ready) && validWords(body)) send(signed, body);
  }
  return (
    <DraftReview back={back} busy={busy} actions={
      <SubmitActions save="Save as draft" start="Start" busy={busy} ready={ready} onSubmit={submit} />
    }>
      <p className="bc-label" aria-hidden>What done looks like · optional</p>
      <button type="button" data-edit="doneWhen" className={draft.doneWhen ? "bc-prose" : "bc-add"} disabled={busy}
              onClick={() => setDraft({ ...draft, edit: { field: "doneWhen", value: draft.doneWhen } })}>
        <span>{draft.doneWhen ? "Done when · " + draft.doneWhen : "+ Add what done looks like"}</span>
        {draft.doneWhen && <PencilIcon size={13} aria-hidden />}
      </button>
      <p className="bc-label" aria-hidden>Agent and merging</p>
      <div className="bc-options">
        <Routing {...routing} />
        <button type="button" disabled={busy} aria-description="Require my approval before merging" aria-pressed={draft.approval}
                onClick={() => setDraft({ ...draft, approval: !draft.approval })}>
          {draft.approval ? "My approval" : "Auto-merge"} <ChevronDownIcon size={13} aria-hidden />
        </button>
        <button type="button" disabled={busy} aria-expanded={options} onClick={() => setOptions(!options)}>
          {options ? "Fewer options" : [draft.priority && "Priority", signed.meta.modules.ideas && draft.prototypeFirst && "Prototype first"]
            .filter(Boolean).join(" · ") || "More options"}
        </button>
      </div>
      <p className="bc-hint">{draft.approval ? "You approve the change before it merges." : MERGES_BY_ITSELF}</p>
      {options && (
        <div className="bc-checks">
          <CheckField label="Priority" hint={PRIORITY} disabled={busy} checked={draft.priority}
                      onChange={(priority) => setDraft({ ...draft, priority })} />
          <CheckField label="I want to approve this change myself" disabled={busy} checked={draft.approval}
                      onChange={(approval) => setDraft({ ...draft, approval })} />
          {installed.map(({ name, PrototypeFirst }) => PrototypeFirst && signed.meta.modules[name] && (
            <PrototypeFirst key={name} checked={draft.prototypeFirst} disabled={busy}
                            onChange={(prototypeFirst) => setDraft({ ...draft, prototypeFirst })} />
          ))}
        </div>
      )}
      {!ready && <p className="bc-hint">Finish setup before starting this ticket. You can still save a draft.</p>}
    </DraftReview>
  );
}
