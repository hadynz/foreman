import type { EvidenceGap, Ticket } from "../lib/api";

const reasons: Record<EvidenceGap["reason"], string> = {
  missing_visual: "No picture or recording of the implementation",
  missing_before: "No linked Before",
  unsupported: "Demonstrated without supporting evidence",
  unassessed: "No assessment for this revision",
  unverified: "Unverified",
  partly_demonstrated: "Partly demonstrated",
  reported_gap: "Reported gap",
  different: "Evidence from another revision",
  earlier_round: "Evidence from an earlier round",
  changed: "Captured with local changes",
  unknown: "Capture version unknown",
  no_target: "No change open yet. There’s no revision to compare.",
};
const scopes = {
  "existing-visual": "", "new-visual": "", unknown: "Evidence scope unknown",
  "non-visual": "Non-visual change", "not-applicable": "Evidence does not apply",
};
const link = "min-h-8 text-left font-semibold text-primary underline underline-offset-2 sm:min-h-7";

/** The Engine owns the reasons. Resolve every destination against the same ticket response. */
export function EvidenceSummary({ ticket, visit }: {
  ticket: Ticket; visit: (page: "Criteria" | "Evidence", selector: string) => void;
}) {
  const summary = ticket.evidence_summary;
  if (!summary) return null;
  const { scope, explanation, gaps, reused } = summary;
  const files = new Map(ticket.evidence.map(f => [f.id, f]));
  const rows = new Map(ticket.criteria_review?.criteria.map(c => [c.id, c.wording]));
  const missingPair = gaps.some(g => g.reason === "missing_visual") && gaps.some(g => g.reason === "missing_before");
  const issues = gaps.filter(g => g.reason !== "no_target" && !(missingPair && g.reason === "missing_before"));
  const fileLink = (id: number) => {
    const f = files.get(id);
    if (!f) return <span key={id}>File #{id} unavailable</span>;
    return <button key={id} type="button" className={link} onClick={() => visit("Evidence", `[data-file="${id}"]`)}>
      {f.review?.scenario || f.name} · #{id}
    </button>;
  };
  if (!scopes[scope] && !explanation && !gaps.length && !reused.length) return null;
  return <aside aria-label="Evidence review" className="space-y-1 border-b border-border px-3 py-2 text-[13px] [overflow-wrap:anywhere]">
    {scopes[scope] && <p className={scope === "unknown" ? "text-muted-foreground" : "font-semibold"}>{scopes[scope]}</p>}
    {explanation && <p className="whitespace-pre-wrap">{explanation}</p>}
    {gaps.some(g => g.reason === "no_target") && <p className="text-muted-foreground">{reasons.no_target}</p>}
    {issues.map(({ reason, detail, criteria, files }, i) => <div key={i}>
      <p>{!i && <strong className="text-warn">{issues.length === 1 ? "Evidence gap" : "Evidence gaps"} · </strong>}
        {missingPair && reason === "missing_visual" ? "No implementation picture or recording and no linked Before" : reasons[reason]}</p>
      <div className="flex flex-wrap gap-x-3">
        {criteria.map(id => rows.has(id)
          ? <button key={id} type="button" className={link} onClick={() => visit("Criteria", `[data-criterion="${id}"]`)}>{rows.get(id)}</button>
          : <span key={id}>Criterion #{id} unavailable</span>)}
        {files.map(fileLink)}
        {!criteria.length && !files.length &&
          <button type="button" className={link} onClick={() => visit("Evidence", "[data-built]")}>What we built</button>}
      </div>
      {detail && <p className="whitespace-pre-wrap">{detail}</p>}
    </div>)}
    {reused.map(id => {
      const f = files.get(id);
      if (!f?.freshness) return <p key={id}>File #{id} unavailable</p>;
      const kind = f.media_type.startsWith("video/") ? "Recording" : f.media_type.startsWith("image/") ? "Picture" : "Output";
      return <details key={id}>
        <summary className="w-fit cursor-pointer py-1.5 text-muted-foreground">
          {kind} reused from <code>{f.freshness.source?.slice(0, 8)}</code>
        </summary>
        <p>{f.freshness.reason}</p>{fileLink(id)}
      </details>;
    })}
  </aside>;
}
