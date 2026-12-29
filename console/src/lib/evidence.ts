import type { Design, Evidence } from "./api";

export type Comparison = {
  title: string;
  sides: [Evidence, Evidence];
  labels: [string, string];
};
export type GalleryEntry = { item: Evidence; comparison?: Comparison; design?: Comparison };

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
export function evidenceEntries(items: Evidence[], designs: Design[] = []) {
  const byId = new Map(items.map(item => [item.id, item]));
  const used = new Set<number>();
  const entries = [...byId.values()].map((item): GalleryEntry => {
    const design = designComparison(item, designs);
    const r = item.review;
    const before = r?.role === "after" && r.before_id ? byId.get(r.before_id) : undefined;
    if (!before || before.review?.role !== "before" || before.review.ticket_round !== r?.ticket_round ||
        before.review.scenario !== r?.scenario) return { item, design };
    used.add(before.id);
    return { item, design, comparison: {
      title: r.scenario || `Comparison #${before.id} and #${item.id}`,
      sides: [before, item], labels: ["Before", "After"],
    } };
  });
  const gallery = entries.filter(({ item, comparison }) => !used.has(item.id) && (comparison || isViewable(item)));
  const files = entries.filter(({ item, comparison }) => !used.has(item.id) && !comparison && !isViewable(item));
  return { gallery, files };
}

export const distinctFiles = (items: Evidence[]) => [...new Map(items.map(item => [item.id, item])).values()];

export const unclassified = (file: Evidence) => !file.review?.role || file.review.role === "unspecified";
export const historical = (file: Evidence) =>
  file.freshness?.status === "different" || file.freshness?.status === "earlier_round";
export const rank = (file: Evidence) => file.freshness?.status === "match" ? 0 : file.freshness?.status === "reused" ? 1 : 2;

/** Share the same ordering on the ticket and Bench. Use a recent file only to break a tie. */
export function leadEvidence(items: Evidence[]) {
  const files = distinctFiles(items);
  const results = files.filter(file => file.review?.role === "after" || file.review?.role === "verification")
    .reverse().sort((a, b) => rank(a) - rank(b) ||
      Number(b.review?.role === "after") - Number(a.review?.role === "after") ||
      Number(isViewable(b)) - Number(isViewable(a)));
  const legacy = files.filter(unclassified).reverse();
  const implementation = results.find(item => item.review?.role === "after");
  const lead = implementation ?? results[0] ?? legacy.find(isViewable) ?? legacy[0];
  const note = !results.length ? legacy.length ? "Unclassified files · No identified result." : "No implementation result attached."
    : rank(lead) === 2 ? "No current capture confirmed for this result." : "";
  const visuals = results.length ? [lead].filter(isViewable) : legacy.filter(isViewable);
  return { lead, visuals, note };
}

export function designComparison(item: Evidence, designs: Design[]): Comparison | undefined {
  const link = item.design;
  if (!link?.has_thumbnail || !item.media_type.startsWith("image/")) return;
  const decision = designs.find(d => d.id === link.decision_id && d.preview_id === link.preview_id);
  const settings = Object.entries(decision?.adjustments ?? {}).map(([key, value]) => key + ": " + value);
  const caption = [
    decision ? decision === designs[0] ? "Agreed design" : "Earlier agreement" : "Prototype only",
    "Revision " + link.rev, link.title,
    settings.length ? "Snapshot predates adjustments · " + settings.join(", ") : "",
  ].filter(Boolean).join(" · ");
  // A virtual side uses a separate ID range and never enters the attachment list.
  const snapshot: Evidence = {
    id: -link.preview_id, name: `Revision ${link.rev}`, caption, media_type: "image/png",
    url: `/api/prototypes/${link.preview_id}/thumbnail`, on_change: false, size: 0,
    created_at: decision?.created_at ?? "",
  };
  return { sides: [snapshot, item], title: item.review?.scenario || item.caption || item.name,
    labels: [decision ? decision === designs[0] ? "Design" : "Earlier design" : "Prototype", "Built"] };
}
