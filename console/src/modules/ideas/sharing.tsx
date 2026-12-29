import * as React from "react";
import { Button } from "../../components/ui/button";
import { Input } from "../../components/ui/input";
import { adjustmentSays, AdjustmentList } from "../../components/adjustments";
import { Alert } from "../../components/ui/alert";
import { useRequest } from "../../lib/use-request";
import type { Change_ } from "../../pages/ticket";
import { request, type Adjustments, type Preview, type Ticket } from "../../lib/api";

/** The owner can copy a signed-in ticket link without exposing a preview file token.
    A shared link is a separate credential. It is returned only on creation. */
export function Sharing({ item, children }: { item: Preview; children: React.ReactNode }) {
  const [link, setLink] = React.useState("");
  const [busy, setBusy] = React.useState(false);
  const [error, setError] = React.useState("");
  const [shared, setShared] = React.useState(!!item.shared);
  const [posted, setPosted] = React.useState(!!item.posted);
  const [loaded, setLoaded] = React.useState(false);
  const [confirm, setConfirm] = React.useState(false);
  React.useEffect(() => {
    setShared(!!item.shared);
    if (!item.shared) setLink("");
  }, [item.shared]);
  React.useEffect(() => setPosted(!!item.posted), [item.posted]);
  const target = location.origin + location.pathname + "?prototype=" + item.id;
  async function send(action: "share" | "snapshot" | "selection", remove = false) {
    setError("");
    setBusy(true);
    try {
      const result = await request<{ path?: string }>(remove ? "DELETE" : "POST", `/api/prototypes/${item.id}/${action}`);
      if (action === "share") {
        setShared(!remove);
        setLink(result.path ? location.origin + result.path : "");
      }
      if (action === "snapshot") setPosted(true);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className="border-t border-border px-3 py-2 text-sm">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <a className="text-primary underline" href={target}>Private link to revision {item.rev}</a>
        <Button size="sm" variant="outline" busy={busy} onClick={() => send("selection", !!item.selected)}>
          {item.selected ? "Clear selection" : "Select revision " + item.rev}
        </Button>
      </div>
      <p className="mt-1 text-xs text-muted-foreground">Selection records a preference. Reply separately to continue the work.</p>
      {children}
      <details className="mt-2">
        <summary className="cursor-pointer font-medium">Sharing</summary>
        <div className="mt-2 space-y-2">
          <p>Anyone with a shared link who can reach this Console can open this revision without signing in.</p>
          {link && <Input aria-label="Shared link" value={link} readOnly onFocus={(e) => e.target.select()} />}
          {shared && !link && <p>A shared link exists. Replacing it disables the old link.</p>}
          <div className="flex flex-wrap gap-2">
            <Button size="sm" variant="outline" busy={busy} onClick={() => send("share")}>
              {shared ? "Replace shared link" : "Create shared link"}
            </Button>
            {shared && <Button size="sm" variant="destructive" busy={busy} onClick={() => send("share", true)}>Revoke link</Button>}
          </div>
          {!!item.has_thumbnail && !!item.issue && (posted ? <p>Snapshot added to the ticket for issue sync.</p> : (
            confirm ? (
              <div className="space-y-2">
                <img alt="Snapshot to upload" src={`/api/prototypes/${item.id}/thumbnail`} className="max-h-64 max-w-full"
                     onLoad={() => setLoaded(true)} onError={() => {
                       setLoaded(false);
                       setError("The snapshot could not be displayed. It cannot be posted.");
                     }} />
                <p>Upload this picture to the repository and post it on issue #{item.issue}? Revoking links will not remove the picture.</p>
                <Button size="sm" busy={busy} disabled={!loaded} onClick={() => send("snapshot")}>Upload and post</Button>
                <Button size="sm" variant="ghost" disabled={busy} onClick={() => setConfirm(false)}>Cancel</Button>
              </div>
            ) : <Button size="sm" variant="outline" onClick={() => { setLoaded(false); setConfirm(true); }}>Review snapshot for issue #{item.issue}</Button>
          ))}
        </div>
      </details>
      {error && <p role="alert" className="mt-2 text-destructive">{error}</p>}
    </div>
  );
}

/** Freeze what the owner sees when confirmation opens. A new reply must not change that choice. */
export function Agreement({ ticket, change, item, staged }: {
  ticket: Ticket; change: Change_; item?: Preview; staged?: Adjustments;
}) {
  const save = useRequest();
  const prior = ticket.designs?.[0];
  const current = prior?.preview_id ? prior : undefined;
  const chosen = !item || current?.preview_id === item.id;
  const [review, setReview] = React.useState<{ clear: boolean; settings: Adjustments; expected: number | null }>();
  const [omit, setOmit] = React.useState<string[]>([]);
  const [failed, setFailed] = React.useState(false);
  function begin(clear: boolean) {
    const reply = [...ticket.comments].reverse().find(c => c.who === "owner" && c.preview_id === item?.id && c.adjustments);
    setReview({ clear, settings: { ...reply?.adjustments, ...(chosen && current?.adjustments), ...staged }, expected: prior?.id ?? null });
    setOmit([]);
    save.setError(null);
  }
  const clearing = review?.clear;
  const label = clearing ? "Confirm clearing" : current ? "Replace agreed design" : "Confirm design";
  function confirm() {
    if (!review) return;
    const adjustments = clearing ? {} : Object.fromEntries(Object.entries(review.settings).filter(([k]) => !omit.includes(k)));
    void save.run(async () => {
      await change(() => request("POST", `/api/tickets/${ticket.id}/design`, {
        expected: review.expected, preview_id: clearing ? null : item?.id, adjustments,
      }));
      setReview(undefined);
    }, clearing ? "Agreement cleared." : `Revision ${item?.rev} saved as the agreed design.`);
  }
  return (
    <div className="mt-2 space-y-2 border-t border-border pt-2 text-sm [overflow-wrap:anywhere]">
      {chosen && current && <AdjustmentList adjustments={current.adjustments} />}
      {!review ? <div className="flex flex-wrap gap-2">
        {item && <Button size="sm" variant="outline" onClick={() => begin(false)}>
          {chosen ? "Review adjustments" : "Use as agreed design"}
        </Button>}
        {chosen && <Button size="sm" variant="outline" onClick={() => begin(true)}>Clear agreement</Button>}
      </div> : <div className="space-y-2 rounded-md bg-primary/5 p-3">
        <strong>{clearing ? `Clear revision ${current?.rev} as the agreed design?`
          : chosen ? `Update adjustments for revision ${item?.rev}?`
          : current ? `Replace the agreement for revision ${current.rev} with revision ${item?.rev}?`
          : `Use revision ${item?.rev} as the agreed design?`}</strong>
        {!clearing && item && <>
          {!!item.has_thumbnail && !failed
            ? <img alt={`Original snapshot of revision ${item.rev}`} src={`/api/prototypes/${item.id}/thumbnail`}
                   className="max-h-32 max-w-full rounded border border-border" onError={() => setFailed(true)} />
            : <p>Snapshot unavailable. You can still agree on this revision.</p>}
          {Object.keys(review.settings).length ? <>
            <p>Choose which settings to include. The original snapshot predates these changes.</p>
            {Object.entries(review.settings).map(([key, value]) => (
              <label key={key} className="flex min-h-11 items-center gap-2">
                <input type="checkbox" disabled={save.busy} checked={!omit.includes(key)}
                       onChange={e => setOmit(e.target.checked ? omit.filter(k => k !== key) : [...omit, key])} />
                {key} · {adjustmentSays(value)}
              </label>
            ))}
          </> : <p>No adjustments.</p>}
        </>}
        <p className="text-xs text-muted-foreground">{clearing ? "The previous decision stays in Earlier evidence." : "Private to this work. Nothing will be posted."}</p>
        <div className="flex flex-wrap gap-2">
          <Button size="sm" busy={save.busy} onClick={confirm}>{save.busy ? "Saving…" : label}</Button>
          <Button size="sm" variant="ghost" disabled={save.busy} onClick={() => setReview(undefined)}>Cancel</Button>
        </div>
        {save.error && <Alert variant="destructive">{save.error}</Alert>}
      </div>}
    </div>
  );
}
