import * as React from "react";
import { CircleCheckIcon, XIcon } from "lucide-react";
import { useLocation } from "../lib/router";

/* What an action says once it has worked: one green box with a tick, in words ("Change merged."), on the page
   where the person did it. It stays until they dismiss it, do something else, or leave the page.

   An action says it by passing its words to `run` of `useRequest`, or to `done` of a `Confirm` dialog. Every
   confirmation is shown by `ConfirmationSlot`. A page puts one beside its main actions; a page that does not has
   one at the top of its content, put there by the frame. */

type Said = { words: string; n: number };
type Confirmations = {
  said: Said | null; say: (words: string) => void; dismiss: () => void;
  claim: () => () => void;   // a page's own slot is here: the frame's stands down
  claimed: boolean;
};

const Context = React.createContext<Confirmations | null>(null);

export function ConfirmationProvider({ children }: { children: React.ReactNode }) {
  const [said, setSaid] = React.useState<Said | null>(null);
  const [claims, setClaims] = React.useState(0);
  const { path } = useLocation();
  // A confirmation belongs to the page it was said on.
  React.useEffect(() => setSaid(null), [path]);
  const say = React.useCallback((words: string) => setSaid((was) => ({ words, n: (was?.n ?? 0) + 1 })), []);
  const dismiss = React.useCallback(() => setSaid(null), []);
  const claim = React.useCallback(() => { setClaims((n) => n + 1); return () => setClaims((n) => n - 1); }, []);
  const value = React.useMemo<Confirmations>(
    () => ({ said, say, dismiss, claim, claimed: claims > 0 }), [said, say, dismiss, claim, claims]);
  return <Context value={value}>{children}</Context>;
}

/** Say that something worked. Nothing happens where no page is there to show it. */
export function useConfirm() {
  return React.use(Context)?.say ?? NOTHING;
}
const NOTHING = () => {};

/** Starting another selection retires the result of the last one. */
export function useDismissConfirmation() {
  return React.use(Context)?.dismiss ?? NOTHING;
}

/** Where the confirmation shows. `frame`: the page frame's own slot, which stands down while a page has set one. */
export function ConfirmationSlot({ frame, className }: { frame?: boolean; className?: string }) {
  const confirmations = React.use(Context);
  const claim = confirmations?.claim;
  React.useEffect(() => (frame || !claim ? undefined : claim()), [frame, claim]);
  if (!confirmations?.said || (frame && confirmations.claimed)) return null;
  const { said, dismiss } = confirmations;
  return (
    <div key={said.n} role="status" data-slot="confirmation"
         className={"flex items-start gap-2 rounded-md border border-ok/40 bg-ok/5 px-3 py-2 text-sm text-ok sm:px-2.5 sm:py-1.5 "
           + (className ?? "")}>
      <CircleCheckIcon aria-hidden className="mt-0.5 size-4 shrink-0" />
      <p className="min-w-0 flex-1 font-medium break-words">{said.words}</p>
      <button type="button" aria-label="Dismiss" onClick={dismiss}
              className="-m-1.5 grid size-8 shrink-0 place-items-center rounded-md hover:bg-ok/10">
        <XIcon aria-hidden className="size-4" />
      </button>
    </div>
  );
}
