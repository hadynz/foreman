import * as React from "react";
import { asOwner, type Signed } from "../components/shell";
import type { Adjustments, Picture, Ticket, Owner } from "../lib/api";

// Both the words and the in-flight lock belong to a signed-in owner and a work item.
// A page change can unmount and remount the editor before the POST completes.
function replyStore() {
  const empty = {
    body: "", option: null as string | null, settings: undefined as Adjustments | undefined,
    pictures: [] as Picture[],
  };
  let state = { ...empty, busy: false, sent: "", error: null as string | null };
  const listeners = new Set<() => void>();
  return {
    read: () => state,
    empty,
    subscribe(listener: () => void) {
      listeners.add(listener);
      return () => {
        listeners.delete(listener);
      };
    },
    update(change: Partial<typeof state>) {
      state = { ...state, ...change };
      listeners.forEach((notify) => notify());
    },
  };
}

const replies = new WeakMap<Owner, Map<string, ReturnType<typeof replyStore>>>();

function replyFor(owner: Owner, id: string) {
  let drafts = replies.get(owner);
  if (!drafts) {
    drafts = new Map();
    replies.set(owner, drafts);
  }
  let draft = drafts.get(id);
  if (!draft) {
    draft = replyStore();
    drafts.set(id, draft);
  }
  return draft;
}

export function useBenchReply(signed: Signed, ticketId: number, key: string, onChanged: () => void) {
  const draft = replyFor(signed.owner, ticketId + "/" + key);
  const state = React.useSyncExternalStore(draft.subscribe, draft.read);
  function edit(body: string) {
    if (!draft.read().busy) draft.update({ body, sent: "", error: null });
  }
  function pick(option: string | null) {
    if (!draft.read().busy) draft.update({ option, error: null });
  }
  // Pictures pasted into the box: kept with the words, so that they outlive the page like the words do.
  const setPictures = React.useCallback((change: (now: Picture[]) => Picture[]) => {
    draft.update({ pictures: change(draft.read().pictures) });
  }, [draft]);
  const stage = React.useCallback((settings?: Adjustments) => {
    if (!draft.read().busy) draft.update({ settings });
  }, [draft]);
  async function submit(action: () => Promise<{ ticket: Ticket }>, confirmation: string) {
    if (draft.read().busy) return;
    draft.update({ busy: true, error: null });
    try {
      await asOwner(signed, async () => {
        const { ticket } = await action();
        if (ticket.id !== ticketId) throw new Error("Open the item to check whether your action was accepted.");
        draft.update({ ...draft.empty, sent: confirmation });
        onChanged();
      });
    } catch (error) {
      draft.update({ error: error instanceof Error ? error.message : String(error) });
    } finally {
      draft.update({ busy: false });
    }
  }
  return { ...state, edit, pick, stage, submit, setPictures };
}
