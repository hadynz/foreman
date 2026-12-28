/* What says, on every page of a signed-in owner's Console, that the queue is paused: a slim amber bar at the very top
   with a Resume button, and a thin amber outline around the window that stays over everything, a full-screen sheet
   on the Bench included. Both go away by themselves once the queue runs again. */
import { api } from "../lib/api";
import { useRequest } from "../lib/use-request";
import { Button } from "./ui/button";
import { asOwner, type Signed } from "./shell";

/** The height of the bar, which the page's own bar sticks under. */
export const PAUSED_BAR = "1.75rem";

/** The slim bar. `onResumed`: read the setting again once the queue has been resumed. */
export function PausedBar({ signed, onResumed }: { signed: Signed; onResumed: () => void }) {
  const resume = useRequest();
  const onResume = () => resume.run(() => asOwner(signed, async () => {
    await api.saveSettings({ paused: false });
    onResumed();
  }));
  return (
    <div role="status" style={{ height: PAUSED_BAR }}
         className="sticky top-0 z-40 flex shrink-0 items-center gap-2 bg-paused px-4 text-xs text-paused-foreground">
      <p className="min-w-0 flex-1 truncate">
        <strong className="font-bold">Factory paused.</strong>{" "}
        <span className="max-sm:hidden">No new work starts. Work already going carries on.</span>
        <span className="sm:hidden">No new work starts.</span>
        {resume.error && <span className="ml-2 font-semibold">Could not resume: {resume.error}</span>}
      </p>
      <Button size="sm" busy={resume.busy} onClick={onResume}
              className="h-5 rounded-sm border-paused-foreground bg-paused-foreground px-2 text-xs text-paused hover:bg-paused-foreground/85 sm:h-5 sm:px-2">
        Resume
      </Button>
    </div>
  );
}

/** The outline around the window. It takes no presses. */
export function PausedOutline() {
  return <div aria-hidden className="pointer-events-none fixed inset-0 z-70 border-[3px] border-paused" />;
}
