import { BanIcon, CheckIcon, CircleHelpIcon, CircleMinusIcon, CircleXIcon, ClockIcon, LoaderCircleIcon } from "lucide-react";
import { cn } from "../lib/utils";

const marks = {
  Completed: { icon: CheckIcon, colour: "text-ok" },
  Running: { icon: LoaderCircleIcon, colour: "text-warn motion-safe:animate-spin" },
  Failed: { icon: CircleXIcon, colour: "text-destructive" },
  Waiting: { icon: ClockIcon, colour: "text-warn" },
  Skipped: { icon: CircleMinusIcon, colour: "text-muted-foreground" },
  Cancelled: { icon: BanIcon, colour: "text-muted-foreground" },
  Unknown: { icon: CircleHelpIcon, colour: "text-muted-foreground" },
};

export type MarkStatus = keyof typeof marks;

export function Mark({ status }: { status: MarkStatus }) {
  const { icon: Icon, colour } = marks[status];
  return <Icon role="img" aria-label={status} className={cn("mt-0.5 size-4 shrink-0", colour)} />;
}
