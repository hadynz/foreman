import * as React from "react";

/** One request at a time for a button or a form: `busy` while it runs, `error` holding what to show if it fails.
    A second `run` while one is in flight does nothing, so nothing is sent twice. */
export function useRequest(initialError: string | null = null) {
  const [busy, setBusy] = React.useState(false);
  const [error, setError] = React.useState<string | null>(initialError);
  const running = React.useRef(false);
  async function run(work: () => Promise<void>) {
    if (running.current) return;
    running.current = true;
    setBusy(true);
    setError(null);
    try {
      await work();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      running.current = false;
      setBusy(false);
    }
  }
  return { busy, error, setError, run };
}
