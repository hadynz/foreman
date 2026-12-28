import { HourglassIcon } from "lucide-react";
import { when } from "../../lib/utils";
import { Badge } from "../../components/ui/badge";

/* A working session that waits for a connected machine's turn. `since` is the session's `job_wait_since`: set only
   while it waits. */

/** The small mark: "Waiting for a machine". Nothing when the session does not wait. */
export function MachineWaitMark({ since, className }: { since: string | null | undefined; className?: string }) {
  if (!since) return null;
  return (
    <Badge variant="warning" title={`Waiting for a machine since ${when(since)}`} className={className}>
      <HourglassIcon aria-hidden />
      Waiting for a machine
    </Badge>
  );
}

/** The same as a line of its own, saying since when. */
export function MachineWaitLine({ since, className }: { since: string | null | undefined; className?: string }) {
  if (!since) return null;
  return (
    <p className={className ?? "text-sm break-words text-warn"}>
      Waiting for a machine since <time dateTime={since}>{when(since)}</time>
    </p>
  );
}
