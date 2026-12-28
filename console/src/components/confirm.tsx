import * as React from "react";
import { useRequest } from "../lib/use-request";
import { Button } from "./ui/button";
import {
  ResponsiveDialog, ResponsiveDialogContent, ResponsiveDialogDescription, ResponsiveDialogFooter, ResponsiveDialogHeader,
  ResponsiveDialogTitle, ResponsiveDialogTrigger,
} from "./ui/responsive-dialog";

/** Something that cannot be taken back, asked twice: the button opens a dialog (a sheet on a phone), and only its
    "yes" does it. `request` is the caller's, so it can show the Engine's refusal where it fits; the dialog closes
    either way. */
export function Confirm({ trigger, destructiveTrigger, title, description, yes, yesBusy, no, calm, done, request, onConfirm, disabled, size, open: shown, onOpenChange }: {
  destructiveTrigger?: boolean;
  trigger?: string | React.ReactElement;   // left out where the caller opens it with `open`
  size?: "default" | "sm";   // the button's size: small in a row of a list
  title: string;             // the question
  description?: string;
  yes: string; yesBusy: string; no: string;
  done?: string;             // what the page says once it is done ("Change merged.")
  calm?: boolean;            // "yes" removes nothing, so it is the main button and not a red one
  request: ReturnType<typeof useRequest>;
  onConfirm: () => Promise<void>;
  disabled?: boolean;
  open?: boolean; onOpenChange?: (open: boolean) => void;   // for a caller that opens it from somewhere else
}) {
  const [own, setOwn] = React.useState(false);
  const open = shown ?? own;
  const setOpen = (next: boolean) => { setOwn(next); onOpenChange?.(next); };
  return (
    <ResponsiveDialog open={open} onOpenChange={(next) => { if (!request.busy) setOpen(next); }}>
      {trigger !== undefined && (
        <ResponsiveDialogTrigger asChild>
          {typeof trigger === "string"
            ? <Button variant={destructiveTrigger ? "destructive" : "outline"} size={size} disabled={disabled}>{trigger}</Button>
            : trigger}
        </ResponsiveDialogTrigger>
      )}
      <ResponsiveDialogContent {...(description ? {} : { "aria-describedby": undefined })}>
        <ResponsiveDialogHeader>
          <ResponsiveDialogTitle>{title}</ResponsiveDialogTitle>
          {description && <ResponsiveDialogDescription>{description}</ResponsiveDialogDescription>}
        </ResponsiveDialogHeader>
        <ResponsiveDialogFooter>
          <Button variant="outline" size="lg" disabled={request.busy} onClick={() => setOpen(false)}>{no}</Button>
          <Button variant={calm ? "default" : "destructive"} size="lg" busy={request.busy}
                  onClick={() => request.run(async () => {
                    try {
                      await onConfirm();
                    } finally {
                      setOpen(false);
                    }
                  }, done)}>
            {request.busy ? yesBusy : yes}
          </Button>
        </ResponsiveDialogFooter>
      </ResponsiveDialogContent>
    </ResponsiveDialog>
  );
}
