/* The factory's own version: which one is running, whether a newer one exists, and an update while it runs.

   The sidebar, mobile menu, Setup menu and About page share one answer. The Engine sends no hint for it,
   so the signed-in shell refreshes it every minute. A manual check or setting change updates every view.

   An update takes the Engine away for about a minute, and the Console's own files change with it. So while one
   runs, this asks the Engine every few seconds whether it is there, whatever page is open, and loads the page again
   once it answers as another build. No answer, or a refusal, means it is still restarting: nothing asked from here
   ever sends the owner to sign in. */
import * as React from "react";
import { api, ApiError, type Version } from "./api";

// This reads the Engine’s cached result. Only the Engine contacts the registry.
export const REFRESH_VERSION = 60_000;

export function versionLabel(release: string, build?: string) {
  const name = /^\d/.test(release) ? `v${release}` : release;
  return build ? `${name} · ${build}` : name;
}

const ASK_EVERY = 3000;        // how often the Engine is asked whether it is back, in milliseconds
const GIVE_UP = 5 * 60 * 1000; // how long an update is followed before the Console stops asking

const NOT_UPDATED = "The update did not go through. The factory is still on this version.";
const TOO_LONG = "The update has taken more than five minutes. Load this page again to see where it stands.";

/** `version`: undefined until it is first read; null: the Engine is from before it could say its version.
    `updating`: an update is running, as far as this tab knows.
    `problem`: how the update this tab followed ended, when the Engine has no sentence of its own for it. */
export type VersionState = { version: Version | null | undefined; updating: boolean; problem: string | null };

let state: VersionState = { version: undefined, updating: false, problem: null };
let reading: Promise<{ version: Version | null }> | null = null;
let answers = 0; // how many answers have been kept: what a read checks, so that an older answer never replaces a newer
const watchers = new Set<() => void>();

function set(next: Partial<VersionState>) {
  state = { ...state, ...next };
  for (const watcher of [...watchers]) watcher();
}

/** Keep an answer from the Engine: one that was read, or its answer to a change. An update it says is running is
    followed from here on. */
export function sawVersion(version: Version | null) {
  answers += 1;
  set({ version });
  if (version?.update.running && !state.updating) void follow(version);
}

/** The Engine has started an update, and this is its answer. It is followed whether or not the answer says so. */
export function updateStarted(version: Version) {
  answers += 1;
  set({ version });
  if (!state.updating) void follow(version);
}

/** Read the version. Two reads at once are one request. An Engine from before it could say answers with null. */
export function readVersion() {
  if (reading) return reading;
  const asked = answers;
  reading = api.version()
    .catch((e: unknown) => {
      if (e instanceof ApiError && e.status === 404) return null;
      throw e;
    })
    .then((version) => {
      if (asked === answers) sawVersion(version);
      return { version };
    })
    .finally(() => { reading = null; });
  return reading;
}

/** Follow an update until the Engine is back. `before` is what it said as the update started.
    A build other than that one: the page loads again, because the Console's own files have changed.
    The same build, and no update running any more: it did not go through. If the Engine recorded how it ended, the
    row shows that sentence; if not, `problem` says so. */
async function follow(before: Version) {
  set({ updating: true, problem: null });
  const recorded = before.update.last?.at ?? null;
  const until = Date.now() + GIVE_UP;
  while (Date.now() < until) {
    await new Promise((resolve) => window.setTimeout(resolve, ASK_EVERY));
    let now: Version | null;
    try {
      const health = await api.health();
      if (typeof health.build === "string" && health.build !== before.build) return window.location.reload();
      now = (await readVersion()).version;
    } catch {
      continue; // away, or not ready to answer yet: still restarting
    }
    if (now === null || now.build !== before.build) return window.location.reload();
    if (now.update.running) continue;
    const last = now.update.last;
    return set({ updating: false, problem: last !== null && last.at !== recorded ? null : NOT_UPDATED });
  }
  set({ updating: false, problem: TOO_LONG });
}

const watch = (changed: () => void) => {
  watchers.add(changed);
  return () => { watchers.delete(changed); };
};

/** The version as last read, and whether an update is running. */
export function useVersion() {
  return React.useSyncExternalStore(watch, () => state);
}
