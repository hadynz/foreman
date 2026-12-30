import * as React from "react";
import { api, ApiError, notSignedIn, type Session, type SessionEvent, type Ticket, type Turn } from "./api";
import { keepFresh, pace } from "./live";

/** How long after one answer the next is asked for while the stream of hints is down, in milliseconds; 0 is no
    faster than anything else. A ticket is in flight while it waits for an agent or one is working on it, and it can
    change by itself while its checks run. Checks arrive slowly. */
export const every = (ticket: Ticket) =>
  ticket.state === "ready" || ticket.state === "working" ? 1000 : ticket.state === "checks" ? 5000 : 0;

export type TicketActivity = Record<number, { events: SessionEvent[]; turns: Turn[]; finished: boolean }>;

/** One ticket and what all its sessions did. The ticket is read again when the Engine hints at it, and what the
    session did is asked for from where the page left off when the Engine hints at the session. Both are asked for
    on a slow timer besides. While the stream of hints is down the timer is as fast as it was before there were
    hints: about once a second while the ticket is in flight, and every five seconds otherwise. `change` runs a
    request of the owner's that answers with the ticket (start it, comment on it, approve it) and puts the answer on
    the page. */
export function useTicket(id: number, onSignedOut: () => void) {
  const [ticket, setTicket] = React.useState<Ticket | null>(null);
  const [activity, setActivity] = React.useState<TicketActivity>({});
  const [error, setError] = React.useState<string | null>(null);
  const [moduleOff, setModuleOff] = React.useState(false);
  const [missing, setMissing] = React.useState(false); // the Engine has no such ticket
  const asked = React.useRef(0);   // how many times the ticket has been asked for
  const shown = React.useRef(0);   // which of those answers is on the page
  const latest = React.useRef<Ticket | null>(null); // the ticket on the page
  const seen = React.useRef(activity);
  const open = React.useRef(true); // the page is still on the screen
  React.useEffect(() => {
    open.current = true;
    return () => { open.current = false; };
  }, []);

  /** Put an answer on the page, unless one asked for later is already there. */
  const show = React.useCallback((n: number, answer: Ticket) => {
    if (!open.current || n < shown.current) return;
    shown.current = n;
    latest.current = answer;
    setTicket(answer);
    setError(null);
    setMissing(false);
    setModuleOff(false);
  }, []);

  // Final sessions are read once. On a handover, finish reading the old session as well as
  // starting the new one. A session hint needs only that session's incremental events.
  const more = React.useCallback(async (session: Session) => {
    const id = session.id;
    const before = seen.current[id];
    if (before?.finished) return;
    const { events, turns, state } = await api.sessionEvents(id, before?.events.at(-1)?.id ?? 0);
    if (!open.current || !latest.current) return;
    const have = seen.current[id];
    const added = events.filter((event) => event.id > (have?.events.at(-1)?.id ?? 0));
    // A newer session read may have finished while this one was in flight.
    if (have !== before && !added.length) return;
    seen.current = { ...seen.current, [id]: {
      events: [...(have?.events ?? []), ...added], turns: turns ?? session.turns ?? [],
      finished: state === "done" || state === "failed",
    } };
    setActivity(seen.current);
  }, []);

  const refresh = React.useCallback(async () => {
    const n = ++asked.current;
    try {
      const { ticket: answer } = await api.ticket(id);
      if (!open.current) return;
      show(n, answer);
      if (shown.current === n) await Promise.all(answer.sessions.map(more));
    } catch (e) {
      if (!open.current || n < shown.current) return;
      if (notSignedIn(e)) return onSignedOut();
      if (e instanceof ApiError && (e.code === "module_off" || e.code === "module_missing") && n >= shown.current) {
        shown.current = n;
        latest.current = null;
        seen.current = {};
        setActivity(seen.current);
        setTicket(null);
        setModuleOff(true);
      }
      setMissing(e instanceof ApiError && e.status === 404);
      setError(e instanceof Error ? e.message : String(e));
    }
  }, [id, onSignedOut, show, more]);

  const change = React.useCallback(async (request: () => Promise<{ ticket: Ticket }>) => {
    const n = ++asked.current;
    show(n, (await request()).ticket);
  }, [show]);

  React.useEffect(() => {
    // A generic ticket link can name an idea, plan or review. A refusal stops both the ticket timer
    // and the session listener. Only a module change or a reconnect can make this link work again.
    if (moduleOff) return keepFresh(["modules"], refresh, { first: false, every: () => 0 });
    const stopTicket = keepFresh(["ticket", "settings", "accounts"], refresh, {
      wants: (hint) => hint.topic !== "ticket" || hint.id === null || hint.id === id,
      every: () => pace((latest.current && every(latest.current)) || undefined),
    });
    // A session that is working says so about once a second: only what it did is asked for then, not the ticket.
    // If that fails, nothing is lost: the next hint, or the ticket's own timer, asks from the same place.
    const stopSession = keepFresh(["session"], async () => {
      const session = latest.current?.sessions.at(-1);
      if (session) await more(session).catch((e) => {
        if (open.current && notSignedIn(e)) onSignedOut();
      });
    }, {
      wants: (hint) => hint.topic === "session" && (hint.id === null || hint.id === latest.current?.sessions.at(-1)?.id),
      every: () => 0,
      first: false,
    });
    return () => {
      stopTicket();
      stopSession();
    };
  }, [id, refresh, more, onSignedOut, moduleOff]);

  return { ticket, activity, error, missing, moduleOff, refresh, change };
}
