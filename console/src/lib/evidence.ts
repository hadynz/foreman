import type { Evidence } from "./api";

export type Comparison = {
  title: string;
  sides: [Evidence, Evidence];
  labels: [string, string];
};
export type GalleryEntry = { item: Evidence; comparison?: Comparison };

export const isViewable = (item: Evidence) => item.media_type.startsWith("image/") || item.media_type.startsWith("video/");

export function sourceLabel({ review }: Evidence) {
  if (!review) return "";
  const source = review.source === "browser" ? "Browser"
    : review.source === "machine" ? review.machine : review.source === "external" ? review.external
    : review.source === "unknown" ? "Unknown source" : "";
  const version = review.state === "changed"
    ? "Changed copy" + (review.base_commit ? " from " + review.base_commit.slice(0, 8) : "")
    : review.commit_id?.slice(0, 8);
  return [source, !source && version, review.preview_rev && "Prototype " + review.preview_rev].filter(Boolean).join(" · ");
}

export function comparisonKind({ sides }: Comparison) {
  if (sides.every(item => item.media_type.startsWith("image/"))) return "Pictures";
  if (sides.every(item => item.media_type.startsWith("video/"))) return "Recordings";
  if (sides.every(item => item.media_type === "text/plain")) return "Text output";
  return "Files";
}

/** Only an explicit link consumes a baseline. Keep each result in its own place, even when
 * two results use the same Before. The original attachment list still owns the file count. */
export function evidenceEntries(items: Evidence[]) {
  const byId = new Map(items.map(item => [item.id, item]));
  const used = new Set<number>();
  const entries = items.map((item): GalleryEntry => {
    const r = item.review;
    const before = r?.role === "after" && r.before_id ? byId.get(r.before_id) : undefined;
    if (!before || before.review?.role !== "before" || before.review.ticket_round !== r?.ticket_round ||
        before.review.scenario !== r?.scenario) return { item };
    used.add(before.id);
    return { item, comparison: {
      title: r.scenario || `Comparison #${before.id} and #${item.id}`,
      sides: [before, item], labels: ["Before", "After"],
    } };
  });
  const gallery = entries.filter(({ item, comparison }) => !used.has(item.id) && (comparison || isViewable(item)));
  const files = entries.filter(({ item, comparison }) => !used.has(item.id) && !comparison && !isViewable(item));
  return { gallery, files };
}
