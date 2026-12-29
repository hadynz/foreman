import type { Evidence } from "../lib/api";
import { cn } from "../lib/utils";

const version = (id: string) => <code title={id}>{id.slice(0, 8)}</code>;

/** The Engine decides how the capture relates to this work. A base describes only where edits started. */
export function EvidenceVersion({ item, className }: { item: Evidence; className?: string }) {
  const { freshness: result, review } = item;
  const capture = review?.state === "changed"
    ? <>Changed working copy{review.base_commit && <> · Based on {version(review.base_commit)}</>}</>
    : review?.commit_id ? <>Clean capture · {version(review.commit_id)}</> : <>Unknown origin</>;
  function label() {
    if (!result) {
      if (review?.role === "before") return <>Before · {capture}</>;
      if (review?.role === "prototype") return <>Prototype{review.preview_rev && <> · Revision {review.preview_rev}</>}</>;
      return <>Unclassified{review?.state && <> · {capture}</>}</>;
    }
    const { status, reason, source, target } = result;
    const reviewing = target && <>Reviewing {version(target)}</>;
    switch (status) {
      case "match":
        return <><strong>Matches {target && version(target)}</strong> · {reason}</>;
      case "reused":
        return <><strong>Agent confirmed reuse</strong><br />Captured on {source && version(source)} for {target && version(target)}
          <span className="block">{reason}</span></>;
      case "different":
        return <><strong className="text-warn">{reason}</strong> · Captured on {source && version(source)}<br />{reviewing}</>;
      case "unknown":
        return <><strong>Unknown origin</strong> · {reason}<br />{reviewing}</>;
      case "changed":
        return <>{capture}<br />{reviewing}</>;
      case "no_target":
      case "earlier_round":
        return <>{capture}<br />{reason} {reviewing ?? (status === "earlier_round" && "No change open yet.")}</>;
    }
  }
  return <span className={cn("text-sm break-words text-muted-foreground", className)}>{label()}</span>;
}
