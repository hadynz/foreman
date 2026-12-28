import * as React from "react";
import { useConfirm } from "../components/confirmation";

/** One request at a time for a button or a form: `busy` while it runs, `error` holding what to show if it fails.
    A second `run` while one is in flight does nothing, so nothing is sent twice. `run(work, said)`: once `work`
    has worked, `said` is shown as the page's confirmation ("Comment sent."), so that nobody has to infer it. */
export function useRequest(initialError: string | null = null) {
  const [busy, setBusy] = React.useState(false);
  const [error, setError] = React.useState<string | null>(initialError);
  const running = React.useRef(false);
  const confirm = useConfirm();
  async function run(work: () => Promise<void>, said?: string) {
    if (running.current) return;
    running.current = true;
    setBusy(true);
    setError(null);
    try {
      await work();
      if (said) confirm(said);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      running.current = false;
      setBusy(false);
    }
  }
  return { busy, error, setError, run };
}
