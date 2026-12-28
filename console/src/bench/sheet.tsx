import * as React from "react";
import { XIcon } from "lucide-react";

/* On a phone every step of writing on the Bench takes the whole screen, as one sheet: a bar at the top says what is
   being written and which step it is, and the main button sits at the bottom, just above the keyboard. A sheet
   opens when its field takes focus and closes only through its own buttons, never because focus moved: on an iPhone
   a tapped button takes no focus, so closing on blur moved the button away before the tap landed. */

/** Where the Bench writes in sheets. Wider screens keep their cards as they are. */
export const PHONE = "(max-width: 767px)";

export const onPhone = () => window.matchMedia(PHONE).matches;

/** A phone's keyboard covers the bottom of a fixed box, so a sheet takes the size of what is left visible. */
export function useViewportFit(ref: React.RefObject<HTMLElement | null>, active: boolean) {
  React.useLayoutEffect(() => {
    const el = ref.current, view = window.visualViewport;
    if (!active || !el || !view) return;
    const fit = () => {
      el.style.setProperty("--bc-top", view.offsetTop + "px");
      el.style.setProperty("--bc-height", view.height + "px");
    };
    fit();
    view.addEventListener("resize", fit);
    view.addEventListener("scroll", fit);
    return () => {
      view.removeEventListener("resize", fit);
      view.removeEventListener("scroll", fit);
      el.style.removeProperty("--bc-top");
      el.style.removeProperty("--bc-height");
    };
  }, [ref, active]);
}

/** The top of a sheet: a way out on the left, then what is being written and the step. Shown on a phone only. */
export function SheetBar({ leading, title, step, trailing }: {
  leading?: React.ReactNode; title: React.ReactNode; step?: React.ReactNode; trailing?: React.ReactNode;
}) {
  return (
    <div className="bc-sheetbar">
      <span className="bc-sheetbar-side">{leading}</span>
      <p><b>{title}</b>{step && <span>{step}</span>}</p>
      <span className="bc-sheetbar-side">{trailing}</span>
    </div>
  );
}

/** An answer or a reply typed into a card. On a phone, the field opens a sheet with what is being answered pinned
    above it and the send button above the keyboard; elsewhere it stays in the card as it was. */
export function ReplySheet({ title, context, pinned, hint, send, children }: {
  title: string; context?: string; pinned?: React.ReactNode; hint?: React.ReactNode; send: React.ReactNode;
  children: React.ReactNode;
}) {
  const [open, setOpen] = React.useState(false);
  const sheet = React.useRef<HTMLDivElement>(null);
  useViewportFit(sheet, open);
  function close() {
    setOpen(false);
    (document.activeElement as HTMLElement | null)?.blur();
  }
  // Sending closes the sheet; the card behind it says whether the words were sent.
  const sent = React.useEffectEvent(() => { if (open) close(); });
  React.useEffect(() => {
    const form = sheet.current?.closest("form");
    if (!form) return;
    const listener = () => sent();
    form.addEventListener("submit", listener);
    return () => form.removeEventListener("submit", listener);
  }, []);
  return (
    <div className="bc-reply" ref={sheet} data-open={open || undefined}
         onFocus={(e) => { if ((e.target as Element).matches("textarea") && onPhone()) setOpen(true); }}
         onKeyDown={(e) => { if (e.key === "Escape" && open) { e.stopPropagation(); close(); } }}>
      {open && <SheetBar title={title} step={context} leading={
        <button type="button" aria-label="Close answer" title="Close" onClick={close}><XIcon size={20} aria-hidden /></button>
      } />}
      {open && pinned && <blockquote className="bc-pinned">{pinned}</blockquote>}
      {children}
      {open && <div className="bc-dock">
        {hint && <p>{hint}</p>}
        {send}
      </div>}
    </div>
  );
}
