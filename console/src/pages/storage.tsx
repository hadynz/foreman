/* Storage: how much room the factory takes on the server, and the cleanup, which removes what nothing needs any
   more: the working copies of sessions long over, and images of the factory's own that are no longer used. The page
   shows the sizes as they were last measured, what the last cleanup did, a button that runs one now, and the three
   settings of the daily one, each of which saves itself. Docker's build cache is shown and never cleared: it is
   shared with everything else on the server. */
import * as React from "react";
import { api, notSignedIn, type Cleanup, type CleanupReport, type Sizes } from "../lib/api";
import { keepFresh, pace } from "../lib/live";
import { useRequest } from "../lib/use-request";
import { lasted, sized, when } from "../lib/utils";
import { coded } from "../components/code";
import { SavedNumber, SavedSelect, SavedSwitch, SettingGroup, SettingRow } from "../components/setting-row";
import { SavesItself, settingSaver, Setup } from "../components/setup";
import { asOwner, type Signed } from "../components/shell";
import { OnTheClock } from "../components/time-zone";
import { Alert } from "../components/ui/alert";
import { Button } from "../components/ui/button";
import { StatusDot } from "../components/ui/list";

const TOPICS = ["cleanup"] as const;
const FOLLOW = 3000; // how often the cleanup is read again while one runs, in milliseconds

/** An hour of the day as a clock says it: 4 is "04:00". */
const hourSays = (hour: number) => `${String(hour).padStart(2, "0")}:00`;
const HOURS = Array.from({ length: 24 }, (_, hour) => ({ value: String(hour), label: hourSays(hour) }));

/* What each kind of image is, in words. */
const KINDS: Record<string, string> = {
  engine: "the Engine", workbench: "the workbench", browser: "the evidence browser",
  repository: "a repository's image", trial: "a trial build", earlier: "of an earlier version",
};

const quiet = "break-words text-muted-foreground";
const fold = "flex min-h-11 cursor-pointer items-center py-1 text-sm font-medium text-foreground sm:min-h-7";
const time = (at: string) => <time dateTime={at}>{when(at)}</time>;
const many = (n: number, one: string, more: string) => (n === 1 ? `1 ${one}` : `${n} ${more}`);

/** The cleanup as the Engine has it: read when the page opens, again when the Engine hints at it, and on a timer
    besides, which is fast while a cleanup runs. `change` runs a request of the owner's that answers with the cleanup
    (run one now, measure the sizes) and puts the answer on the page; an answer asked for earlier never replaces
    it. */
function useCleanup(onSignedOut: () => void) {
  const [view, setView] = React.useState<Cleanup | null>(null);
  const [error, setError] = React.useState<string | null>(null);
  const [reads, setReads] = React.useState(0);
  const asked = React.useRef(0);   // how many times the cleanup has been asked for
  const shown = React.useRef(0);   // which of those answers is on the page
  const latest = React.useRef<Cleanup | null>(null);
  const open = React.useRef(true); // the page is still on the screen
  React.useEffect(() => {
    open.current = true;
    return () => { open.current = false; };
  }, []);

  const show = React.useCallback((n: number, answer: Cleanup) => {
    if (!open.current || n < shown.current) return;
    shown.current = n;
    latest.current = answer;
    setView(answer);
    setError(null);
  }, []);

  React.useEffect(() => {
    let first = true;
    const read = async () => {
      const n = ++asked.current;
      const silent = !first; // only the first read shows an error: the others are tried again
      first = false;
      try {
        show(n, await api.cleanup());
      } catch (e) {
        if (!open.current) return;
        if (notSignedIn(e)) onSignedOut();
        else if (!silent) setError(e instanceof Error ? e.message : String(e));
      }
    };
    return keepFresh(TOPICS, read, { every: () => (latest.current?.running ? FOLLOW : pace()) });
  }, [reads, onSignedOut, show]);

  const change = React.useCallback(async (request: () => Promise<Cleanup>) => {
    const n = ++asked.current;
    show(n, await request());
  }, [show]);
  const reload = React.useCallback(() => {
    setError(null);
    setReads((n) => n + 1);
  }, []);
  return { view, error, reload, change };
}

export function Storage({ signed }: { signed: Signed }) {
  const { view, error, reload, change } = useCleanup(signed.onSignedOut);
  return (
    <Setup page="Storage"
           lead={"How much room the factory takes on the server, and the cleanup that removes what nothing needs any "
             + "more: the working copies of sessions long over, and images of its own that are no longer used."}>
      {view === null ? (error ? (
        <div className="space-y-3">
          <Alert variant="destructive">{error}</Alert>
          <Button variant="outline" onClick={reload}>Try again</Button>
        </div>
      ) : <p className="text-sm text-muted-foreground">Loading…</p>) : (
        <>
          <Room view={view} signed={signed} change={change} />
          <LastCleanup view={view} signed={signed} change={change} reload={reload} />
          <Daily view={view} signed={signed} onSaved={reload} />
          <SavesItself typed />
        </>
      )}
    </Setup>
  );
}

type Change = (request: () => Promise<Cleanup>) => Promise<void>;

/** A size and how many things it is the size of, for the far end of a row's name. */
function Size({ bytes, count }: { bytes: number; count?: string }) {
  return (
    <>
      <span className="font-medium text-foreground">{sized(bytes)}</span>
      {count && <span className="text-sm"> · {count}</span>}
    </>
  );
}

/** How much room each thing takes, as it was last measured, and a button that measures again. Nothing here removes
    anything. */
function Room({ view, signed, change }: { view: Cleanup; signed: Signed; change: Change }) {
  const measure = useRequest();
  const { sizes } = view;
  const not = <span className="text-sm">Not measured</span>;
  // Why the factory looks at no images here, or why they could not be measured the last time.
  const noImages = view.images_off || sizes?.images.problem || "";
  const cache = sizes?.build_cache;
  return (
    <SettingGroup title="Room taken">
      <SettingRow label="Working copies" aside={sizes ? <Size bytes={sizes.copies.bytes} count={many(sizes.copies.count, "copy", "copies")} /> : not}
                  hint={"Each session's own copy of its repository's code. The cleanup removes one once its session is "
                    + "long over, its ticket is finished and its work is on the code host."} />
      <SettingRow label="The factory's images" wide
                  aside={sizes && !noImages ? <Size bytes={sizes.images.bytes} count={many(sizes.images.count, "image", "images")} /> : not}
                  hint={"The Engine, the workbench, the evidence browser and each repository's image. Each is counted "
                    + "for what it adds: what a repository's image shares with the workbench is counted once."}>
        {noImages ? <p className={`text-sm ${quiet}`}>{coded(noImages)}</p>
          : sizes && sizes.images.listed.length > 0 ? <Images images={sizes.images} /> : null}
      </SettingRow>
      <SettingRow label="Copies of the store"
                  aside={sizes ? <Size bytes={sizes.store_copies.bytes} count={many(sizes.store_copies.count, "copy", "copies")} /> : not}
                  hint="The copies of the store that updates make before they start. An update keeps the newest three." />
      <SettingRow label="Docker's build cache" wide
                  aside={!cache ? not : cache.bytes !== null ? <Size bytes={cache.bytes} />
                    : cache.words ? <span className="font-medium text-foreground">{cache.words}</span> : <span className="text-sm">Not known</span>}
                  hint="Shared with everything else on this server. The factory never clears it.">
        {cache?.problem && cache.problem !== noImages ? <p className={`text-sm ${quiet}`}>{coded(cache.problem)}</p> : null}
      </SettingRow>
      <SettingRow label="Measured" error={measure.error}
                  hint={sizes ? <>The sizes as they were {time(sizes.at)}. They are measured after each cleanup, and when you ask.</>
                    : "Nothing has been measured yet. The sizes are measured after each cleanup, and when you ask."}>
        <Button variant="outline" size="sm" busy={measure.busy}
                onClick={() => measure.run(() => asOwner(signed, () => change(api.measureSizes)))}>
          {measure.busy ? "Measuring…" : "Measure now"}
        </Button>
      </SettingRow>
    </SettingGroup>
  );
}

/** The factory's own images, largest first, folded away: each by its name, what it is and what it adds. One that the
    next cleanup would remove says so. */
function Images({ images }: { images: Sizes["images"] }) {
  const rest = images.count - images.listed.length;
  return (
    <details className="min-w-0 text-sm">
      <summary className={fold}>Show the images</summary>
      <ul role="list" aria-label="The factory's images" className="space-y-1.5 pb-1">
        {images.listed.map((image, n) => (
          <li key={`${n} ${image.name}`} className="min-w-0">
            <span className="block font-mono text-xs break-all text-foreground">{image.name}</span>
            <span className={`block ${quiet}`} title={`Docker's size for it: ${sized(image.bytes)}`}>
              {KINDS[image.kind] ?? image.kind} · {sized(image.own_bytes)}
              {!image.needed && <span className="text-foreground"> · nothing needs it: the next cleanup removes it</span>}
            </span>
          </li>
        ))}
      </ul>
      {rest > 0 && <p className={quiet}>and {rest} more</p>}
    </details>
  );
}

/** What the last cleanup did, in the Engine's sentence, and the button that runs one now. Under it, what was old
    enough to go and was kept all the same, with the Engine's sentence on why, and what was removed, folded away.
    While a cleanup runs the row says so, and the page reads the cleanup again until it has ended. */
function LastCleanup({ view, signed, change, reload }: { view: Cleanup; signed: Signed; change: Change; reload: () => void }) {
  const run = useRequest();
  const { last, running } = view;
  const days = last?.days ?? view.settings.cleanup_days;
  const by = !last ? "" : last.by === "Factory" ? "the daily cleanup"
    : last.by === signed.owner.name ? "started by you" : `started by ${last.by}`;
  return (
    <SettingGroup title="Cleanup">
      <SettingRow label="Clean up now" wide error={run.error}
                  hint={`Removes the working copies of sessions that ended more than ${view.settings.cleanup_days} days ago, `
                    + "whose ticket is done or closed and whose every commit is on the code host, and the factory's own "
                    + "images that nothing needs any more. It never clears Docker's build cache, and never removes an "
                    + "image the factory did not make."}>
        <div className="flex items-start justify-between gap-3">
          <div className="min-w-0 text-sm">
            {running ? (
              <div role="status">
                <p className="flex items-center gap-1.5 font-medium text-foreground"><StatusDot tone="default" />A cleanup is running…</p>
                <p className={quiet}>It takes from a second to a few minutes. This page says what it did once it has ended.</p>
              </div>
            ) : last ? (
              <div role="status">
                <p className="break-words text-foreground">{coded(last.words)}</p>
                <p className={quiet}>{time(last.at)} · {by} · took {lasted(last.seconds)}</p>
              </div>
            ) : (
              <p className={quiet}>No cleanup has run yet.</p>
            )}
          </div>
          <Button variant="outline" size="sm" busy={run.busy} disabled={running}
                  onClick={() => run.run(() => asOwner(signed, async () => {
                    try {
                      await change(api.runCleanup);
                    } catch (e) {
                      reload(); // what the Engine refused over may be news, such as a cleanup that is running already
                      throw e;
                    }
                  }))}>
            {run.busy ? "Starting…" : "Clean up now"}
          </Button>
        </div>
        {last && !running && <Report last={last} days={days} imagesOff={view.images_off} />}
      </SettingRow>
    </SettingGroup>
  );
}

/** The lists of the last cleanup's report: the working copies it kept and why, the images it kept and why, and what
    it removed. The kept working copies are in sight, since they hold work that is nowhere else; the rest is folded
    away. Each list is the Engine's first 50, with how many more there were. */
function Report({ last, days, imagesOff }: { last: CleanupReport; days: number; imagesOff: string }) {
  const { copies, images } = last;
  const more = (count: number, listed: number) => count > listed && <p className={quiet}>and {count - listed} more</p>;
  if (!copies.problem && !images.problem && copies.kept_count + copies.removed_count + images.kept_count + images.removed_count === 0) {
    return null;
  }
  return (
    <div className="mt-2 min-w-0 space-y-1.5 text-sm">
      {copies.problem && <p className="break-words text-destructive">Working copies were not looked at. {coded(copies.problem)}</p>}
      {/* Where this factory builds no images, the sentence that says so is on the page already, with the sizes. */}
      {images.problem && images.problem !== imagesOff && (
        <p className="break-words text-destructive">Images were not looked at. {coded(images.problem)}</p>
      )}
      {copies.kept_count > 0 && (
        <div className="rounded-md border border-warn/40 bg-warn/5 px-3 py-2 sm:px-2.5 sm:py-1.5">
          <p className="font-medium break-words text-foreground">
            {copies.kept_count === 1 ? "1 working copy was kept" : `${copies.kept_count} working copies were kept`},
            though {copies.kept_count === 1 ? "its session" : "their sessions"} ended more than {days} days ago
            and {copies.kept_count === 1 ? "its ticket is" : "their tickets are"} finished.
          </p>
          <ul role="list" aria-label="Working copies that were kept" className="mt-1 space-y-0.5 break-words">
            {copies.kept.map((copy) => (
              <li key={copy.session_id}><span className="font-mono">{copy.ticket}</span> {coded(copy.why)}</li>
            ))}
          </ul>
          {more(copies.kept_count, copies.kept.length)}
        </div>
      )}
      {images.kept_count > 0 && (
        <details className="min-w-0">
          <summary className={fold}>Show the {many(images.kept_count, "image", "images")} it kept, and why</summary>
          <ul role="list" aria-label="Images that were kept" className="space-y-1.5 pb-1">
            {images.kept.map((image, n) => (
              <li key={`${n} ${image.name}`} className="min-w-0">
                <span className="block font-mono text-xs break-all text-foreground">{image.name}</span>
                <span className={`block ${quiet}`}>{KINDS[image.kind] ?? image.kind} · {sized(image.bytes)} · {coded(image.why)}</span>
              </li>
            ))}
          </ul>
          {more(images.kept_count, images.kept.length)}
        </details>
      )}
      {copies.removed_count > 0 && (
        <details className="min-w-0">
          <summary className={fold}>
            Show the {many(copies.removed_count, "working copy", "working copies")} it removed ({sized(copies.freed_bytes)})
          </summary>
          <ul role="list" aria-label="Working copies that were removed" className="space-y-0.5 pb-1">
            {copies.removed.map((copy) => (
              <li key={copy.session_id} className="flex justify-between gap-3">
                <span className="min-w-0 break-words">A session of <span className="font-mono">{copy.ticket}</span></span>
                <span className="shrink-0 text-muted-foreground">{sized(copy.bytes)}</span>
              </li>
            ))}
          </ul>
          {more(copies.removed_count, copies.removed.length)}
        </details>
      )}
      {images.removed_count > 0 && (
        <details className="min-w-0">
          <summary className={fold}>
            Show the {many(images.removed_count, "image", "images")} it removed (up to {sized(images.freed_bytes)})
          </summary>
          <ul role="list" aria-label="Images that were removed" className="space-y-1.5 pb-1">
            {images.removed.map((image, n) => (
              <li key={`${n} ${image.name}`} className="min-w-0">
                <span className="block font-mono text-xs break-all text-foreground">{image.name}</span>
                <span className={`block ${quiet}`}>{KINDS[image.kind] ?? image.kind} · {sized(image.bytes)}</span>
              </li>
            ))}
          </ul>
          {more(images.removed_count, images.removed.length)}
          <p className={quiet}>Images share layers, so the room that came free may be less.</p>
        </details>
      )}
    </div>
  );
}

/** The daily cleanup's three settings: whether it runs, at which hour, and how old a session must be before its
    working copy may go. Each saves itself. */
function Daily({ view, signed, onSaved }: { view: Cleanup; signed: Signed; onSaved: () => void }) {
  const save = settingSaver(signed, onSaved);
  const { settings } = view;
  return (
    <SettingGroup title="Daily cleanup">
      <SavedSwitch label="Clean up every day"
                   hint="Whether the cleanup runs by itself once a day. Turned off, it runs only when you start it."
                   value={settings.cleanup_on} onSave={(cleanup_on) => save({ cleanup_on })} />
      <SavedSelect label="Hour it runs" options={HOURS}
                   hint={<>The hour of the day the daily cleanup runs. <OnTheClock signed={signed} /></>}
                   value={String(settings.cleanup_hour)} onSave={(hour) => save({ cleanup_hour: Number(hour) })} />
      <SavedNumber label="Days before a working copy may go" unit="days" min={1} max={365} step={1}
                   hint={"How many days after a session ended the cleanup may remove its working copy. The ticket must "
                     + "be done or closed, and every commit of the working copy must be on the code host."}
                   value={settings.cleanup_days} onSave={(cleanup_days) => save({ cleanup_days })} />
    </SettingGroup>
  );
}
