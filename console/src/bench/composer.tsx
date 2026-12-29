import * as React from "react";
import { ArrowLeftIcon, ArrowUpIcon, ChevronDownIcon, SparkleIcon, LayersIcon, PencilIcon, XIcon } from "lucide-react";
import { Loaded } from "../components/loaded";
import type { Signed } from "../components/shell";
import { api, ticketPath, type NewTicket, type Project, type Ticket, type TicketChoice } from "../lib/api";
import { titleFor } from "../lib/creation";
import { installed } from "../lib/modules";
import { Link } from "../lib/router";
import { useLoaded } from "../lib/use-loaded";
import { PasteError, PictureStrip, usePasteImages } from "../components/pictures";
import { useDraft, type Mode, type Range } from "./drafts";
import { chooseProject, destination, Destination, editLabel, EditLine, TicketReview, type RoutingProps } from "./ticket-review";
import { CardFooter, CardFrame } from "./card";
import { isContinue } from "./shortcut";
import { onPhone, SheetBar, useViewportFit } from "./sheet";
import "./composer.css";

export type BenchIdeaProps = RoutingProps & {
  title: string; wanted: string; back: React.ReactNode; onSubmit: (body: NewTicket) => void;
  projects: Project[]; projectId: number | null; // the project open on Bench: an idea is for it, unless changed
};

type Props = {
  signed: Signed; projects: Project[]; projectId: number | null; ready: boolean;
  // The project the owner opened. A sole project is shown without being opened: an idea is not put in it.
  opened: number | null;
  onCreated: (ticket: Ticket) => void;
  onStage: (stage: "idle" | "typing" | "place" | "writing", depth: number) => void;
  chosen: number | null; onChosen: () => void;
};

// What the full-screen sheet says about each kind of work. The label above the field asks the question, the
// placeholder shows what a good answer looks like, and the hint says what happens next.
const SAYS: Record<Mode, { example: (project?: string) => string; hint: string }> = {
  idea: {
    example: (project) => `Something you are curious about${project ? " in " + project : ""}, or not sure of yet. For example: “Should customers be able to pay by invoice, and what would it take?”`,
    hint: "An idea is explored first, over a few rounds. Nothing is built until you start a ticket from it.",
  },
  ship: {
    example: (project) => `The change you want${project ? " in " + project : ""}, and how you will know it works. For example: “Add a Reorder button to each past order. Tapping it fills the basket with the same items.”`,
    hint: "An agent builds the ticket from these words, so be as specific as you can.",
  },
};

const rangeOf = (field: HTMLTextAreaElement): Range =>
  [field.selectionStart, field.selectionEnd, field.selectionDirection];

export function Composer({ signed, projects, projectId, opened, ready, onCreated, onStage, chosen, onChosen }: Props) {
  const { draft, setDraft, dirty, clear, request, send, refused, resetError, receipt, setReceipt, uncertain, allowRetry } = useDraft();
  const Idea = installed.find((m) => m.BenchIdea && signed.meta.modules[m.name])?.BenchIdea;
  const mode = draft.mode ?? "ship";
  const interrupted = mode === "idea" && !Idea;
  const project = projects.find((p) => p.id === projectId);
  const openedProject = projects.find((p) => p.id === opened);
  const title = draft[mode].title ?? titleFor(draft.wanted);
  const target = destination(projects, draft);
  const placing = mode === "ship" && (draft.step === "project" || draft.step === "repository" ||
    (draft.step === "review" && !target));
  const words = draft.step === "words";
  // Where the owner will be asked for a project before the review. On a phone the sheet counts the steps.
  const initial = projectId ?? (projects.length === 1 ? projects[0].id : null);
  const reviewsNext = mode === "idea" || !!(target && (!project || target.project.id === project.id));
  const asksPlace = words ? !reviewsNext && chooseProject(projects, initial).step !== "review" : draft.asked;
  const steps = asksPlace ? 3 : 2;
  const noun = mode === "idea" ? "Idea" : "New ticket"; // a build without the Ideas module carries none of its labels
  const { busy, error } = request;
  const [typing, setTyping] = React.useState(false);
  // Focus is anywhere in the entry, including its buttons. On a phone the entry then takes the whole screen.
  const [inside, setInside] = React.useState(false);
  const entry = React.useRef<HTMLDivElement>(null);
  const field = React.useRef<HTMLTextAreaElement>(null);
  const paste = usePasteImages(draft.pictures, (change) => setDraft((d) => ({ ...d, pictures: change(d.pictures) })), request.busy);
  const focusField = React.useRef(false);
  const panel = React.useRef<HTMLDivElement>(null);
  const previousStep = React.useRef(draft.step);
  const previousEdit = React.useRef(draft.edit?.field);
  const tooLong = [...draft.wanted].length > 20000;
  const stage = interrupted || uncertain ? "writing" : words ? typing ? "typing" : "idle"
    : placing && !projects.some((p) => p.id === draft.candidate) ? "place" : "writing";
  const depth = Math.min(1, draft.wanted.trim().length / 54) * .75 + (draft.doneWhen && mode === "ship" ? .25 : 0);
  const report = React.useEffectEvent(onStage);
  React.useLayoutEffect(() => { report(stage, depth); }, [stage, depth]);

  // A successful write can arrive while another page or view is open. Consume its receipt once on return.
  const delivered = React.useRef<number | null>(null);
  React.useLayoutEffect(() => {
    if (!receipt || receipt.id === delivered.current) return;
    delivered.current = receipt.id;
    setReceipt(null);
    if (receipt.kind !== "idea" || Idea) onCreated(receipt);
  }, [receipt, Idea, setReceipt, onCreated]);

  // `inPlace`: the toggle was pressed on a phone with no sheet open. It switches there and then, and the sheet stays
  // shut: putting the cursor in the field would open it. Elsewhere there is no sheet, and the field takes the cursor.
  function changeMode(next: Mode, inPlace = false) {
    focusField.current = !inPlace;
    if (interrupted) allowRetry();
    else resetError();
    const wanted = draft.edit?.field === "wanted" ? draft.edit.value : draft.wanted;
    setDraft({ ...draft, wanted, mode: next, step: "words", edit: null, candidate: null,
      selection: field.current ? rangeOf(field.current) : draft.selection });
  }

  function advance() {
    if (!draft.wanted.trim() || tooLong) return;
    setTyping(false);
    setInside(false);
    const next = reviewsNext ? { step: "review" as const } : chooseProject(projects, initial);
    setDraft({ ...draft, mode, ...next, asked: next.step !== "review", selection: rangeOf(field.current!) });
  }

  function selectProject(id: number) {
    resetError();
    setDraft({ ...draft, ...chooseProject(projects, id) });
  }

  const pick = React.useEffectEvent((id: number) => {
    if (placing && !busy && !uncertain) selectProject(id);
    onChosen();
  });
  React.useEffect(() => { if (chosen !== null) pick(chosen); }, [chosen]);
  React.useLayoutEffect(() => {
    const el = field.current;
    if (el) {
      if (focusField.current) el.focus({ preventScroll: true });
      if (focusField.current || document.activeElement !== el) el.setSelectionRange(...draft.selection);
      focusField.current = false;
    } else if (previousEdit.current && !draft.edit) {
      panel.current?.querySelector<HTMLButtonElement>(`[data-edit="${previousEdit.current}"]`)?.focus();
    } else if (previousStep.current !== draft.step) {
      panel.current?.focus({ preventScroll: true });
      // Wait for the stage to shrink before clearing the phone's bottom navigation.
      const review = panel.current;
      requestAnimationFrame(() => {
        if (review && document.activeElement === review) review.scrollIntoView({ block: "nearest" });
      });
    }
    previousEdit.current = draft.edit?.field;
    previousStep.current = draft.step;
  }, [draft, interrupted]);

  const focused = inside && words;
  const sheet = focused && onPhone();
  const entryShown = !interrupted && words && !uncertain;
  useViewportFit(entry, focused);
  useViewportFit(panel, !entryShown);

  const routingError = refused === "bad_pick" || refused === "bad_routing";
  const routing = {
    signed, busy, choice: draft[mode].choice, error: routingError ? error : null,
    onChoice(choice: TicketChoice) {
      resetError();
      setDraft({ ...draft, [mode]: { ...draft[mode], choice } });
    },
  };

  function discard() {
    focusField.current = true;
    clear();
    if (Idea && mode === "idea") setDraft((d) => ({...d, mode}));
  }

  if (entryShown) {
    return (
      <div className="bc-entry" ref={entry} data-focused={focused || undefined}
           // The Ideation and Project buttons switch in place: pressing one does not open the sheet.
           onFocus={(e) => { if (inside || !(e.target as Element).closest(".bc-modes")) setInside(true); }}
           // On a phone the sheet closes only through its buttons: a tapped button there may take no focus.
           onBlur={(e) => { if (!e.currentTarget.contains(e.relatedTarget) && !onPhone()) setInside(false); }}>
        <div className="bc-field" data-mode={mode}>
          <SheetBar title={noun} step={`Step 1 of ${steps} · Describe`} leading={
            <button type="button" className="bc-close" aria-label="Close text entry" title="Close"
                    onClick={() => { setInside(false); (document.activeElement as HTMLElement | null)?.blur(); }}>
              <ChevronDownIcon size={20} aria-hidden />
            </button>
          } />
          <p className="bc-label" aria-hidden>{mode === "idea" ? "What would you like to explore?" : "What do you want built?"}</p>
          {Idea && <div className="bc-modes" role="group" aria-label="Work context">
            <button id="bench-ideas" type="button" onClick={() => changeMode("idea", !focused && onPhone())} aria-pressed={mode === "idea"}>
              <SparkleIcon size={15} aria-hidden /> Ideation
            </button>
            <button id="bench-projects" type="button" onClick={() => changeMode("ship", !focused && onPhone())} aria-pressed={mode === "ship"}>
              <LayersIcon size={15} aria-hidden /> Project
            </button>
          </div>}
          <div className="bc-input" data-pictures={draft.pictures.length || paste.uploading ? "" : undefined}>
            <PictureStrip className="bc-pictures" pictures={draft.pictures} uploading={paste.uploading} disabled={busy}
                          onRemove={(gone) => setDraft((d) => ({ ...d, pictures: d.pictures.filter((p) => p.id !== gone.id) }))} />
            <textarea id="bench-field" ref={field} rows={1} aria-label="Describe your work" autoComplete="off"
                      placeholder={sheet ? SAYS[mode].example(mode === "idea" ? openedProject?.name : project?.name)
                        : mode === "idea" ? openedProject ? `What would you like to explore in ${openedProject.name}?` : "What would you like to explore?"
                        : project ? `What should we build in ${project.name}?` : "What should we build?"}
                      onFocus={() => setTyping(true)} onBlur={() => setTyping(false)} onPaste={paste.onPaste}
                      value={draft.wanted} onChange={(e) => {
                        const wanted = e.target.value;
                        setDraft({ ...draft, mode, wanted, selection: rangeOf(e.target) });
                      }}
                      onSelect={(e) => {
                        const selection = rangeOf(e.currentTarget);
                        if (selection.some((value, i) => value !== draft.selection[i])) setDraft((d) => ({ ...d, selection }));
                      }}
                      onKeyDown={(e) => {
                        if (e.key === "Escape" && focused) {
                          setInside(false);
                          e.currentTarget.blur();
                        } else if (isContinue(e)) {
                          e.preventDefault();
                          advance();
                        }
                      }} />
            <p className="bc-hint-line">{SAYS[mode].hint}</p>
            {dirty && <button type="button" className="bc-clear" title="Clear" aria-label="Clear" onClick={discard}><XIcon size={15}/></button>}
            <button type="button" className="bc-go" aria-label="Continue" aria-keyshortcuts="Meta+Enter Control+Enter"
                    title="Continue" onClick={advance}
                    disabled={!draft.wanted.trim() || tooLong}>
              <ArrowUpIcon size={18} aria-hidden /><span>Next</span>
            </button>
          </div>
        </div>
        <PasteError paste={paste} />
        {tooLong && <p role="alert">Use at most 20,000 characters in your description.</p>}
      </div>
    );
  }

  const review = !interrupted && !uncertain && !draft.edit && !placing;
  const back = (
    <button type="button" className="bc-back" aria-label="Back to bench" disabled={busy} onClick={() => changeMode(mode)}>
      <ArrowLeftIcon size={15} aria-hidden /> Back
    </button>
  );
  const heading = review ? (
    <button type="button" className="bc-title" disabled={busy} aria-label="Edit title" aria-description={title} data-edit="title"
            onClick={() => setDraft({ ...draft, edit: { field: "title", value: title } })}>
      <span>{title}</span><PencilIcon size={14} aria-hidden />
    </button>
  ) : title || "Untitled";
  const destinationName = target && (target.repo.host_ref === target.project.name
    ? target.project.name : target.project.name + " / " + target.repo.host_ref);
  // An idea is for the project open on Bench, or the one picked in its review, and says so.
  const ideaProject = projects.find((p) => p.id === (draft.idea.place ? draft.idea.place.projectId : opened));
  const context = mode === "idea" ? (ideaProject ? `Idea · ${ideaProject.name}` : "Idea")
    : !destinationName || placing ? "New ticket" : (
    <button type="button" className="bc-target" disabled={busy || !review} aria-label="Change destination"
            aria-description={destinationName} onClick={() => setDraft({ ...draft, step: "project", asked: true })}>
      <span>{destinationName}</span>
      {review && <ChevronDownIcon size={14} aria-hidden />}
    </button>
  );

  // On a phone the card is a sheet: its bar says what is being written and the step, with Back or Cancel and Clear.
  const where = mode === "idea" ? ideaProject?.name : destinationName;
  const head = (
    <SheetBar
      title={draft.edit && !interrupted ? editLabel(draft.edit.field, mode) : uncertain ? "Check the save" : noun}
      step={draft.edit && !interrupted ? [noun, where].filter(Boolean).join(" · ")
        : interrupted || uncertain ? undefined
        : placing ? `Step 2 of ${steps} · Project` : `Step ${steps} of ${steps} · Review`}
      leading={interrupted || uncertain ? undefined : draft.edit ? (
        <button type="button" aria-label="Cancel" title="Cancel" onClick={() => setDraft({ ...draft, edit: null })}>
          <XIcon size={20} aria-hidden />
        </button>
      ) : (
        <button type="button" aria-label="Back to bench" title="Back" disabled={busy} onClick={() => changeMode(mode)}>
          <ArrowLeftIcon size={20} aria-hidden />
        </button>
      )}
      trailing={(!draft.edit || interrupted) && <button type="button" disabled={busy} onClick={discard}>Clear</button>}
    />
  );

  return (
    <CardFrame
      kind="draft"
      className="bc-review"
      head={head}
      data-mode={mode}
      data-step={interrupted || uncertain ? "other" : draft.edit ? "edit" : placing ? "place" : "review"}
      title={heading}
      context={context}
      status={uncertain ? "Check save" : "Draft"}
      nav={(!draft.edit || interrupted) && <button type="button" className="bc-clear" disabled={busy} onClick={discard}>Clear</button>}
      tabIndex={-1}
      ref={panel}
      aria-label={mode === "idea" ? "Review idea" : "New ticket"}
      aria-busy={busy}
      onKeyDown={(e) => {
        if (!isContinue(e) || e.defaultPrevented || draft.edit || !e.currentTarget.contains(e.target as Node)) return;
        if (e.target !== e.currentTarget && !(e.target as Element).matches(".bench-actions .primary")) return;
        e.preventDefault();
        e.currentTarget.querySelector<HTMLButtonElement>(".bench-actions .primary:enabled")?.click();
      }}
    >
      {!interrupted && !uncertain && error && !routingError && <p role="alert">{error}</p>}
      {busy && <p role="status">Saving…</p>}
      {interrupted ? (
        <>
          <div className="bench-summary">
            <p role="status">Ideas is off. Your words are still here.</p>
            {uncertain && <p>We couldn’t confirm whether your idea was saved. Check Ideas when it’s available again.</p>}
          </div>
          <CardFooter actions={
            <button type="button" disabled={busy} onClick={() => changeMode("ship")}>Use as ticket</button>
          } />
        </>
      ) : uncertain ? <Uncertain signed={signed} body={uncertain} />
        : draft.edit ? <EditLine mode={mode} />
        : placing ? <Destination projects={projects} onProject={selectProject} back={back} />
        : mode === "ship" && target ? <TicketReview {...routing} title={title} target={target} ready={ready} back={back} />
        : mode === "idea" && Idea && (
          <Idea {...routing} title={title} wanted={draft.wanted} back={back} projects={projects} projectId={opened}
                onSubmit={(body) => send(signed, body)} />
        )}
    </CardFrame>
  );
}

function Uncertain({ signed, body }: { signed: Signed; body: NewTicket }) {
  const { allowRetry } = useDraft();
  const read = React.useCallback(() => api.tickets(body.kind), [body.kind]);
  const records = useLoaded(read, signed.onSignedOut);
  return (
    <div className="bench-summary">
      <h3>We couldn’t confirm the save.</h3>
      <p>Check for a matching record before trying again. A second save could create a duplicate.</p>
      <Loaded from={records}>
        {({ tickets }) => {
          const matches = tickets.filter((row) => row.title === body.title.trim() && row.kind === body.kind &&
            (body.kind === "idea" || row.project_id === body.project_id));
          return (
            <>
              {matches.length ? matches.map((row) =>
                <Link key={row.id} to={ticketPath(row.kind, row.id)}>Open {row.kind === "idea" ? "idea" : "ticket"} {row.key} · {row.title}</Link>
              ) : <p>No matching titles found.</p>}
              <CardFooter actions={
                <>
                  <button type="button" onClick={records.reload}>Refresh</button>
                  <button type="button" onClick={allowRetry}>I checked, return to review</button>
                </>
              } />
            </>
          );
        }}
      </Loaded>
    </div>
  );
}
