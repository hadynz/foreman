import * as React from "react";
import {
  ActivityIcon, ArrowDownIcon, ArrowUpIcon, LoaderCircleIcon, PencilIcon, SettingsIcon, Trash2Icon, XIcon,
} from "lucide-react";
import { cn } from "../../lib/utils";
import { Button } from "./button";

const supportsPopover = typeof HTMLElement !== "undefined" && "showPopover" in HTMLElement.prototype;

const icons = {
  check: ActivityIcon, edit: PencilIcon, configure: SettingsIcon, remove: Trash2Icon,
  up: ArrowUpIcon, down: ArrowDownIcon, unlist: XIcon,
};

/** A repeated row action. Give it a name that still identifies the target outside the row.
    The native popover keeps its tooltip above scrolling lists and nested Setup dialogs. */
export function RowButton({ action, label, hint, busy, disabled, className, ...props }:
  React.ComponentProps<"button"> & { action: keyof typeof icons; label: string; hint?: string; busy?: boolean }) {
  const Icon = icons[action];
  const [anchor, setAnchor] = React.useState<HTMLButtonElement | null>(null);
  const tip = React.useRef<HTMLSpanElement>(null);
  const id = React.useId();
  const hide = () => setAnchor(null);
  React.useLayoutEffect(() => {
    const box = tip.current;
    if (!supportsPopover || !anchor || !box || busy || disabled) return;
    const timer = window.setTimeout(() => {
      const rect = anchor.getBoundingClientRect();
      box.showPopover();
      const left = rect.left + (rect.width - box.offsetWidth) / 2;
      box.style.left = Math.max(6, Math.min(left, innerWidth - box.offsetWidth - 6)) + "px";
      box.style.top = (rect.top > box.offsetHeight + 8 ? rect.top - box.offsetHeight - 5 : rect.bottom + 5) + "px";
    }, 300);
    window.addEventListener("scroll", hide, true);
    window.addEventListener("resize", hide);
    return () => {
      window.clearTimeout(timer);
      box.hidePopover();
      window.removeEventListener("scroll", hide, true);
      window.removeEventListener("resize", hide);
    };
  }, [anchor, busy, disabled, label, hint]);
  return (
    <>
      <Button {...props} variant="ghost" size="icon" busy={busy} disabled={disabled}
              aria-label={label} aria-describedby={hint ? id : undefined} title={supportsPopover ? undefined : hint ?? label}
              className={cn("text-muted-foreground", action === "remove" &&
                "hover:bg-destructive/10 hover:text-destructive focus-visible:text-destructive", className)}
              onPointerEnter={(e) => { if (e.pointerType === "mouse") setAnchor(e.currentTarget); }}
              onFocus={(e) => { if (e.currentTarget.matches(":focus-visible")) setAnchor(e.currentTarget); }}
              onPointerLeave={hide} onPointerDown={hide} onBlur={hide}>
        {busy ? <LoaderCircleIcon aria-hidden className="animate-spin" /> : <Icon aria-hidden />}
      </Button>
      <span ref={tip} id={id} role="tooltip" popover="manual" hidden={!supportsPopover}
            className="pointer-events-none fixed inset-auto m-0 max-w-[min(17rem,95vw)] rounded-md wrap-anywhere bg-foreground px-2 py-1 text-xs text-background shadow-sm">
        {hint ?? label}
      </span>
    </>
  );
}
