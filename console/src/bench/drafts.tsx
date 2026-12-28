import * as React from "react";
import { automatic } from "../components/pick";
import { asOwner, type Signed } from "../components/shell";
import { api, ApiError, type NewTicket, type Picture, type Ticket, type TicketChoice } from "../lib/api";
import { validWords } from "../lib/creation";
import { useRequest } from "../lib/use-request";

export type Mode = "idea" | "ship";
export type Range = [number, number, "forward" | "backward" | "none"];
// `place` is the project an idea is for, and which of its repositories, once the owner picked it in the review; until
// then an idea is for the project open on Bench. A null project: the ideas repository.
type ModeDraft = { title: string | null; choice: TicketChoice; place?: { projectId: number | null; repoId: number | null } };
type Edit = { field: "title" | "wanted" | "doneWhen"; value: string };
export type Draft = {
  mode: Mode | null; wanted: string; selection: Range;
  pictures: Picture[]; // pasted into the words, already kept by the Engine
  ship: ModeDraft; idea: ModeDraft; doneWhen: string;
  projectId: number | null; repoId: number | null;
  priority: boolean; approval: boolean; prototypeFirst: boolean;
  step: "words" | "project" | "repository" | "review"; edit: Edit | null;
  // Don't replace a reviewed destination until both project and repository are known.
  candidate: number | null;
  // The owner was asked for a project on the way to the review: on a phone, the steps are counted with it.
  asked: boolean;
};

function emptyDraft(): Draft {
  return {
    mode: null, wanted: "", selection: [0, 0, "none"], pictures: [],
    ship: { title: null, choice: automatic }, idea: { title: null, choice: automatic }, doneWhen: "",
    projectId: null, repoId: null, priority: false, approval: false, prototypeFirst: false,
    step: "words", candidate: null, edit: null, asked: false,
  };
}

/** Lives with the signed-in owner, even while Home is closed. One write may outlive its controls. */
function useDraftValue() {
  const [draft, setDraft] = React.useState(emptyDraft);
  const [receipt, setReceipt] = React.useState<Ticket | null>(null);
  const [uncertain, setUncertain] = React.useState<NewTicket | null>(null);
  const [refused, setRefused] = React.useState<string | null>(null);
  const request = useRequest();
  const dirty = Boolean(draft.wanted || draft.pictures.length || draft.ship.title || draft.idea.title || draft.doneWhen || draft.edit?.value);
  React.useEffect(() => {
    if (!dirty) return;
    const warn = (event: BeforeUnloadEvent) => { event.preventDefault(); event.returnValue = true; };
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [dirty]);

  function resetError() {
    request.setError(null);
    setRefused(null);
  }

  function clear() {
    resetError();
    setUncertain(null);
    setDraft(emptyDraft());
  }

  function send(signed: Signed, sent: NewTicket) {
    // The pictures pasted into the words go with whatever the review made of them.
    const body = draft.pictures.length ? { ...sent, pictures: draft.pictures.map((p) => p.id) } : sent;
    if (uncertain || !validWords(body) || (body.kind === "idea" && !signed.meta.modules.ideas)) return;
    return request.run(() => asOwner(signed, async () => {
      setRefused(null);
      try {
        const { ticket } = await api.addTicket(body);
        if (!Number.isInteger(ticket?.id) || ticket.id <= 0 || !ticket.key || !ticket.state || ticket.kind !== body.kind) {
          throw new Error("Foreman did not confirm which record was created.");
        }
        setReceipt(ticket);
        clear();
      } catch (error) {
        if (!(error instanceof ApiError) || !error.status || error.status >= 500 || error.code === "unexpected_answer") {
          setUncertain(body);
        } else {
          setRefused(error.code);
          if (["no_such_repo", "no_such_project", "no_repository", "which_repository"].includes(error.code)) {
            setDraft((d) => ({ ...d, projectId: null, repoId: null, step: "project" }));
          }
        }
        throw error;
      }
    }));
  }

  return {
    draft, setDraft, dirty, clear, request, send, receipt, setReceipt, refused, resetError,
    uncertain, allowRetry() { setUncertain(null); resetError(); },
  };
}

const Drafts = React.createContext<ReturnType<typeof useDraftValue> | null>(null);

export function DraftProvider({ children }: { children: React.ReactNode }) {
  return <Drafts value={useDraftValue()}>{children}</Drafts>;
}

export function useDraft() {
  const value = React.use(Drafts);
  if (!value) throw new Error("The Bench requires a signed-in owner.");
  return value;
}
