/* Live: the one stream of hints this tab keeps open to the Engine (`GET /api/stream`, server-sent events).

   A hint names what changed and never carries it: whoever shows that thing reads it again through the route it
   already uses. So nothing here loads data. It opens the stream once the owner is signed in, tells the listeners of a
   topic when a hint for it arrives, and says whether the stream is up, because what is read falls back to a timer:
   slow while hints arrive, and as fast as before there were hints while the stream is known to be down. */
import * as React from "react";
import { api, notSignedIn } from "./api";

/** What a hint can name. Each topic stands for the routes that the Engine's `factory.stream` lists for it. */
export type Topic =
  | "tickets" | "ticket" | "session" | "sessions" | "overview" | "notifications" | "builds" | "after_merge"
  | "projects" | "connections" | "accounts" | "machines" | "settings" | "modules" | "readiness" | "cleanup";
/** `all`: read everything shown again. `id` says which ticket or session; null is whichever one is shown. */
export type Hint = { topic: Topic | "all"; id: number | null };

const SLOW = 60000;      // how often something is read again while hints arrive: only so that nothing stays stale
const FAST = 5000;       // ...and while the stream is known to be down
const SETTLE = 100;      // how long a hint waits for the others of its burst, so that they cause one read
const GREETING = 10000;  // how long a new stream may say nothing before it counts as down: something holds it back
const NOTICE = 5000;     // how long the stream is down before the header says so
const RETRY = [3000, 6000, 12000, 30000]; // how long to wait before opening a stream the browser gave up on
const EVERYTHING: Hint = { topic: "all", id: null };

/* `down`: an error, or silence, and no hint since. `not-live`: down for long enough to say so. */
type Health = "up" | "down" | "not-live";

type Listener = { topics: readonly Topic[]; heard: (hint: Hint) => void };
const listeners = new Set<Listener>();
const watchers = new Set<() => void>(); // told when `health` changes

let source: EventSource | null = null;
let signedOut: (() => void) | null = null; // set for as long as the stream should be open
let opened = 0;                 // how many times `open` was called: what a late answer checks before it acts
let last: number | null = null; // the number of the newest hint seen, which a new stream says it is after
let tries = 0;                  // streams opened in a row that the browser gave up on
let health: Health = "up";
let greeting = 0;
let notice = 0;
let retry = 0;

function tell() {
  for (const watcher of [...watchers]) watcher();
}

function wentDown() {
  if (health !== "up") return;
  health = "down";
  notice = window.setTimeout(() => {
    health = "not-live";
    tell();
  }, NOTICE);
  tell();
}

function cameUp() {
  window.clearTimeout(notice);
  if (health === "up") return;
  health = "up";
  tell();
}

/** Tell whoever shows what the hint names. A hidden tab is told nothing: it reads everything once when it is seen
    again, however many hints came meanwhile. */
function publish(hint: Hint) {
  if (document.hidden) return;
  for (const listener of [...listeners]) {
    if (hint.topic === "all" || listener.topics.includes(hint.topic)) listener.heard(hint);
  }
}

document.addEventListener("visibilitychange", () => publish(EVERYTHING));

function connect() {
  if (!signedOut) return;
  if (typeof EventSource === "undefined") return wentDown(); // a browser with no streams: the timers do all of it
  const stream = new EventSource(last === null ? "/api/stream" : `/api/stream?after=${last}`);
  source = stream;
  window.clearTimeout(greeting);
  greeting = window.setTimeout(wentDown, GREETING);

  stream.onmessage = (event) => {
    if (source !== stream) return;
    window.clearTimeout(greeting);
    tries = 0;
    cameUp();
    let said: { topic?: unknown; id?: unknown; n?: unknown };
    try {
      said = JSON.parse(event.data);
    } catch {
      return;
    }
    if (typeof said?.topic !== "string") return;
    const first = last === null; // the first thing this page ever heard
    if (typeof said.n === "number") last = said.n;
    if (said.topic === "hello") {
      // Nothing was missed since the stream opened. What the page read before that may have changed since, and no
      // hint will say so: read it once more.
      if (first) publish(EVERYTHING);
      return;
    }
    publish({ topic: said.topic as Hint["topic"], id: typeof said.id === "number" ? said.id : null });
  };

  stream.onerror = () => {
    if (source !== stream) return;
    window.clearTimeout(greeting);
    wentDown();
    if (stream.readyState !== EventSource.CLOSED) return; // the browser opens it again by itself, saying where it was
    stream.close();
    source = null;
    refused(opened);
  };
}

/** The browser gave the stream up, which it does when the Engine answers with anything but a stream, and it does
    not say what the answer was. So ask who is signed in: a 401 there is a 401 here, and the sign-in page takes
    over. Anything else is worth another try, a little later each time. */
async function refused(at: number) {
  let out = false;
  try {
    await api.me();
  } catch (e) {
    out = notSignedIn(e);
  }
  if (at !== opened || !signedOut || source) return; // closed, or opened again, meanwhile
  if (out) {
    const leave = signedOut;
    close();
    leave();
    return;
  }
  retry = window.setTimeout(connect, RETRY[Math.min(tries++, RETRY.length - 1)]);
}

/** Open the tab's stream: once, when the owner is signed in. `onSignedOut` is called if the Engine refuses the
    stream because the sign-in has ended; nothing is opened again after that. */
export function open(onSignedOut: () => void) {
  close();
  opened += 1;
  signedOut = onSignedOut;
  connect();
}

/** Close the tab's stream: the owner signed out. */
export function close() {
  signedOut = null;
  window.clearTimeout(greeting);
  window.clearTimeout(retry);
  source?.close();
  source = null;
  last = null;
  tries = 0;
  cameUp(); // nothing is known to be down when nothing is open
}

/** Hear the hints for these topics, and `all`. Returns what stops it. */
export function listen(topics: readonly Topic[], heard: (hint: Hint) => void) {
  const listener = { topics, heard };
  listeners.add(listener);
  return () => { listeners.delete(listener); };
}

/** How long after one answer to ask again with no hint, in milliseconds. `fast` is the pace while the stream is
    known to be down. */
export const pace = (fast = FAST) => (health === "up" ? SLOW : fast);

/** Keep something fresh: `read` runs now, again when a hint for one of `topics` arrives, and again on the fallback
    timer after each answer. A burst of hints causes one read. A read is never started while one is in flight: one
    more runs when that one ends. `read` deals with its own failures. Returns what stops it.
    `wants`: which of the hints matter, for a topic that says which ticket or session.
    `every`: the timer's own pace; 0 is no timer.
    `first` false: do not read now. */
export function keepFresh(topics: readonly Topic[], read: () => Promise<unknown>, options: {
  wants?: (hint: Hint) => boolean; every?: () => number; first?: boolean;
} = {}) {
  let on = true;
  let busy = false;
  let again = false;
  let soon = 0;
  let timer = 0;
  let pause = 0; // what the timer was last set to

  const wait = () => {
    window.clearTimeout(timer);
    pause = (options.every ?? pace)();
    if (pause > 0) timer = window.setTimeout(run, pause);
  };
  const run = async () => {
    if (!on) return;
    if (busy) {
      again = true;
      return;
    }
    busy = true;
    window.clearTimeout(timer);
    window.clearTimeout(soon);
    soon = 0;
    try {
      await read();
    } catch {
      // `read` shows what it wants shown; the next hint or the timer asks again
    }
    busy = false;
    if (!on) return;
    if (again) {
      again = false;
      run();
    } else {
      wait();
    }
  };
  const unlisten = listen(topics, (hint) => {
    if (options.wants && !options.wants(hint)) return;
    if (soon) return;
    soon = window.setTimeout(() => {
      soon = 0;
      run();
    }, SETTLE);
  });
  // The stream went down or came back: the timer takes its new pace now, not after the old one runs out.
  const paced = () => { if (!busy && (options.every ?? pace)() !== pause) wait(); };
  watchers.add(paced);

  if (options.first === false) wait();
  else run();
  return () => {
    on = false;
    window.clearTimeout(timer);
    window.clearTimeout(soon);
    unlisten();
    watchers.delete(paced);
  };
}

const watch = (changed: () => void) => {
  watchers.add(changed);
  return () => { watchers.delete(changed); };
};

/** Whether the stream has been down long enough to tell the owner. */
export function useNotLive() {
  return React.useSyncExternalStore(watch, () => health === "not-live");
}

/** Treat the first snapshot after losing the stream as a baseline for motion. */
export function useLiveConnection() {
  return React.useSyncExternalStore(watch, () => health === "up");
}
