import { when } from "../lib/utils";

/** The line for an account that is waiting out a usage limit; nothing when it is not. */
export function Held({ until, className }: { until: string | null; className?: string }) {
  if (!until) return null;
  return (
    <p className={className ?? "mt-1.5 text-sm break-words text-warn"}>
      Waiting out a usage limit until <time dateTime={until}>{when(until)}</time>
    </p>
  );
}
