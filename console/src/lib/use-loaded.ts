import * as React from "react";
import { notSignedIn } from "./api";
import { keepFresh, type Topic } from "./live";

export type Loaded<T> = { stale?: boolean; data: T | null; error: string | null; reload: () => void };

/** Something a page reads from the Engine when it opens: `data` once it arrives, or `error` holding what to show.
    `reload` reads it again and keeps what is on the page until the new answer arrives. `read` must be the same
    function on every render. If the sign-in has ended, `onSignedOut` is called instead of showing an error.

    `on` names the topics it is shown from. It is then read again when the Engine hints at one of them, and on a slow
    timer besides, which is faster while the stream of hints is down (`lib/live`). A read of that kind that fails
    leaves the page as it is and is tried again; only the first read, and `reload`, show an error.
    `every`: the timer's own pace in milliseconds, for something that changes with no hint to say so. */
export function useLoaded<T>(
  read: (() => Promise<T>) | null, onSignedOut: () => void, on?: readonly Topic[], every?: number,
): Loaded<T> {
  const [data, setData] = React.useState<T | null>(null);
  const [error, setError] = React.useState<string | null>(null);
  const [stale, setStale] = React.useState(false);
  const [reads, setReads] = React.useState(0);
  const topics = on?.join(" ") ?? ""; // as one value, so that a list written in place is the same on every render

  React.useEffect(() => {
    // An unavailable module has no reads, hint listeners or fallback timer.
    if (!read) {
      setData(null);
      setStale(false);
      setError(null);
      return;
    }
    let current = true;
    let first = true;
    const ask = () => {
      const quiet = !first;
      first = false;
      return read().then(
        (answer) => {
          if (!current) return;
          setStale(false);
          setData(answer);
          setError(null);
        },
        (e) => {
          if (!current) return;
          if (notSignedIn(e)) onSignedOut();
          else if (quiet) setStale(true);
          else setError(e instanceof Error ? e.message : String(e));
        },
      );
    };
    setError(null);
    if (!topics && !every) {
      ask();
      return () => { current = false; };
    }
    const stop = keepFresh(topics ? topics.split(" ") as Topic[] : [], ask, every ? { every: () => every } : {});
    return () => {
      current = false;
      stop();
    };
  }, [reads, read, onSignedOut, topics, every]);

  const reload = React.useCallback(() => setReads((n) => n + 1), []);
  return { data, error, reload, stale };
}
