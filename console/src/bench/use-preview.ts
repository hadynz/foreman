import { useEffect, useState } from "react";
import { api, ApiError, notSignedIn, type Ticket } from "../lib/api";
import { keepFresh } from "../lib/live";

export function usePreview(id: number | null, signOut: () => void, removed: () => void) {
  const [data, setData] = useState<Ticket | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [rev, retry] = useState(0);
  useEffect(() => {
    setData((previous) => (previous?.id === id ? previous : null));
    setError(null);
    if (id === null) return;
    let current = true;
    const stop = keepFresh(
      ["ticket", "tickets", "sessions"],
      async () => {
        try {
          const { ticket } = await api.ticket(id);
          if (current && ticket.id === id) {
            setData(ticket);
            setError(null);
          }
        } catch (e) {
          if (!current) return;
          if (notSignedIn(e)) return signOut();
          if (e instanceof ApiError && (e.status === 404 || ["module_off", "module_missing"].includes(e.code)))
            return removed();
          setError(e instanceof Error ? e.message : String(e));
        }
      },
      { wants: (h) => h.topic !== "ticket" || h.id === null || h.id === id },
    );
    return () => {
      current = false;
      stop();
    };
  }, [id, signOut, removed, rev]);
  return { data, error, reload: () => retry((n) => n + 1) };
}
