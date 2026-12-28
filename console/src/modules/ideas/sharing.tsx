import * as React from "react";
import { Button } from "../../components/ui/button";
import { Input } from "../../components/ui/input";
import { request, type Preview } from "../../lib/api";

/** The owner can copy a signed-in ticket link without exposing a preview file token.
    A shared link is a separate credential. It is returned only on creation. */
export function Sharing({ item }: { item: Preview }) {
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
