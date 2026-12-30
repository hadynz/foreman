import * as React from "react";
import { CirclePlayIcon, Columns2Icon, HistoryIcon, ImageIcon, LayersIcon, PencilIcon, TerminalIcon } from "lucide-react";
import { api, type Assessment, type CriteriaReview, type Criterion, type Design, type Evidence, type Ticket } from "../lib/api";
import { distinctFiles, evidenceEntries, historical, rank, unclassified } from "../lib/evidence";
import { useRequest } from "../lib/use-request";
import { cn, when } from "../lib/utils";
import { useEvidenceViewer } from "./evidence-viewer";
import { EvidenceVersion } from "./evidence-version";
import { asOwner, type Signed } from "./shell";
import { Alert } from "./ui/alert";
import { Button } from "./ui/button";

const results = { demonstrated: "Demonstrated", partly_demonstrated: "Partly demonstrated", unverified: "Unverified" };
const reasons = { earlier_round: "Earlier round", earlier_revision: "Earlier revision",
  earlier_wording: "Earlier wording", superseded: "Superseded report" };
const link = "inline-flex min-h-9 items-center gap-1 text-[13px] font-semibold text-primary hover:underline sm:min-h-7";
const detail = "block text-xs font-normal text-muted-foreground";
const commit = (id: string) => <code title={id}>{id.slice(0, 8)}</code>;

export type ReviewTab = "Criteria" | "Evidence" | "Checks";
export type ReviewPage = ReviewTab | "wording";

export function ReviewTabs({ page, select, ticket, count, summary, revision }: {
  page: ReviewPage; select: (tab: ReviewTab) => void; ticket: Ticket; count: number;
  summary: React.ReactNode; revision?: string;
}) {
  const change = ticket.change;
  const earlier = change && ticket.criteria_review?.target_commit === null;
  const tabs: ReviewTab[] = ["Criteria", "Evidence", "Checks"];
  const counts = [count, distinctFiles(ticket.evidence).length, change?.checks.length ?? 0];
  const selected = page === "wording" ? "Criteria" : page;
  return (
    <div className="sticky top-12 z-10 border-y border-border bg-card px-3 sm:top-10 in-[[data-paused]]:top-19 sm:in-[[data-paused]]:top-17">
      <div className="flex flex-wrap items-center justify-between gap-1 pt-2 text-[13px]">
        <span className="flex items-center gap-2">
          <strong>{earlier ? "Previous change" : "Change"}{change?.host_number ? " #" + change.host_number : ""}</strong>
          {change ? <span className="rounded-sm bg-background px-1 text-xs">{commit(change.head_commit)}</span> : "Not open yet"}
        </span>
        {earlier ? <span className={detail}>No change open in this round.</span> : summary}
      </div>
      {revision && <p role="status" className="pt-1 text-xs text-info">New revision {commit(revision)} · Evidence labels updated.</p>}
      <div role="tablist" aria-label="Review" className="flex justify-start gap-4 overflow-x-auto">
        {tabs.map((tab, i) => (
          <button key={tab} id={"review-" + tab} type="button" role="tab" aria-selected={selected === tab}
                  aria-controls="review-panel" tabIndex={selected === tab ? 0 : -1} onClick={() => select(tab)}
                  onKeyDown={event => {
                    const next = { ArrowLeft: (i + 2) % 3, ArrowRight: (i + 1) % 3, Home: 0, End: 2 }[event.key];
                    if (next === undefined) return;
                    event.preventDefault();
                    select(tabs[next]);
                    document.getElementById("review-" + tabs[next])?.focus();
                  }}
                  className="flex min-h-10 shrink-0 items-center gap-1.5 border-b-2 border-transparent text-sm font-semibold text-muted-foreground outline-offset-[-3px] aria-selected:border-primary aria-selected:text-primary">
            {tab} <span className="rounded-full bg-muted px-1.5 text-xs">{counts[i]}</span>
          </button>
        ))}
      </div>
    </div>
  );
}

/** Build one gallery from explicit links. A report can also cite a consumed baseline on its own. */
export function useReviewFiles(items: Evidence[], designs: Design[] = [], revision?: string) {
  const { gallery, files } = evidenceEntries(items, designs);
  const entries = [...gallery, ...files.filter(({ item }) => item.media_type === "text/plain")];
  const positions = new Map(entries.map(({ item }, i) => [item.id, i]));
  const byId = new Map(items.map(file => [file.id, file]));
  const { open, viewer } = useEvidenceViewer(entries, revision);
  const fileRank = (id: number) => {
    const file = byId.get(id);
    return file ? rank(file) : 3;
  };
  function links(ids: number[], showVersion = true) {
    if (!ids.length) return <span className={detail}>No file</span>;
    const ordered = [...new Set(ids)].sort((a, b) => fileRank(a) - fileRank(b));
    return <div className="flex flex-wrap items-start gap-x-3">
      {ordered.map(id => {
        const file = byId.get(id);
        if (!file) return <span className="text-warn" key={id}>File #{id} unavailable</span>;
        const index = positions.get(id) ?? -1;
        const entry = entries[index];
        const movie = file.media_type.startsWith("video/");
        const output = file.media_type === "text/plain";
        const [name, Icon] = entry?.comparison ? ["Compare", Columns2Icon] : movie ? ["Recording", CirclePlayIcon]
          : output ? ["Output", TerminalIcon] : ["Picture", ImageIcon];
        const status = file.freshness;
        const action = (design: boolean, label: string, Symbol: typeof Icon) => (
          <button type="button" className={cn(link, "min-h-8 max-w-full text-left sm:min-h-6")}
                  onClick={e => open(index, e.currentTarget, design)}
                  aria-label={label + " · " + (file.caption || file.name) + " · #" + id}>
            <Symbol className="hidden size-3.5 shrink-0 min-[385px]:block" />{label}
          </button>
        );
        const repeated = ordered.some(other => other !== id && byId.get(other)?.media_type === file.media_type);
        return <React.Fragment key={id}>
          <div className="min-w-0 sm:max-w-full">
            {entry ? action(false, name, Icon)
              : <a href={file.url} download={file.name} className={link}>{file.name}</a>}
            {repeated && <span className={detail}>#{id} · {file.caption || file.name}</span>}
            {showVersion && (status?.status === "match" && status.target
              ? <span className={detail}>{commit(status.target)}</span>
              : status?.status === "reused" && status.source
                ? <span className={detail}>Reused from<br />{commit(status.source)}</span>
                : <EvidenceVersion item={file} className="block text-xs" />)}
            {file.design && !entry?.design && <span className={detail}>Snapshot unavailable</span>}
          </div>
          {entry?.design && <div className="min-w-0">
            {action(true, entry.design.labels[0], LayersIcon)}
            <span className={detail}>Revision {file.design?.rev}</span>
          </div>}
        </React.Fragment>;
      })}
    </div>;
  }
  return { links, viewer, byId };
}

export type ReviewFiles = ReturnType<typeof useReviewFiles>;

function Claim({ report, limited }: { report: Assessment; limited?: boolean }) {
  return <>
    <strong className={report.result === "demonstrated" && !limited && report.target_commit ? "text-ok" : "text-warn"}>
      {results[report.result]}
    </strong>
    <span className={detail}>{report.target_commit ? commit(report.target_commit) : "No target revision"}</span>
    <p className="mt-1 whitespace-pre-wrap">{report.explanation}</p>
    {report.gaps && <p className="mt-1 whitespace-pre-wrap text-warn">{report.gaps}</p>}
    {report.not_applicable_reason && <p className="mt-1">Evidence does not apply · {report.not_applicable_reason}</p>}
  </>;
}

export function CriteriaTable({ review, files, wording, earlier, hasPast }: {
  review: CriteriaReview; files: ReviewFiles; wording: () => void; earlier: () => void; hasPast: boolean;
}) {
  return <>
    <table aria-label="Criteria" className="w-full table-fixed text-left text-[13px] leading-snug [overflow-wrap:anywhere] [&_th]:font-semibold [&_th]:px-2 [&_td]:px-2 sm:[&_th]:px-3 sm:[&_td]:px-3">
      <thead className="bg-background text-xs text-muted-foreground [&_th]:py-1.5">
        <tr><th className="w-[32%]">Criterion</th><th className="w-[39%]">Agent says</th><th>Evidence</th></tr>
      </thead>
      <tbody className="[&_tr]:border-b [&_tr]:border-border [&_tr]:align-top [&_td]:py-2 [&_th]:py-2">
        {review.criteria.map(item => {
          const previous = review.history.find(r => r.criterion_id === item.id && r.version === item.version);
          const report = item.assessment ?? previous;
          const old = !item.assessment && previous;
          const limited = report && report.file_ids.length > 0 && !report.file_ids.some(id => {
            const file = files.byId.get(id);
            return file && !unclassified(file) && rank(file) < 2;
          });
          return <tr key={item.id} data-criterion={item.id} tabIndex={-1}
                     className="scroll-mt-32 focus:bg-primary/5 focus:outline-2 focus:-outline-offset-2 focus:outline-primary">
            <th scope="row">{item.wording}
              {item.authority === "proposed" && <span className="mt-1 block w-fit rounded-sm bg-warn/10 px-1 text-xs text-warn">Proposed</span>}
              {item.version > 1 && <span className={detail}>Wording v{item.version}</span>}
            </th>
            <td>
              {!item.assessment && <strong className="block text-warn">Unassessed</strong>}
              {old && <p className="mt-1 font-medium">{reasons[old.reason]} only · Round {old.ticket_round}</p>}
              {report && <Claim report={report} limited={!!old || limited} />}
              {limited && <p className="mt-1 text-warn">No current or reused result.</p>}
            </td>
            <td>{files.links(report?.file_ids ?? [])}</td>
          </tr>;
        })}
      </tbody>
    </table>
    <div className="flex flex-wrap items-center justify-between gap-1 px-3 py-1">
      <button type="button" className={link} onClick={wording}><PencilIcon className="size-3.5" /> Review wording</button>
      {hasPast && <button type="button" className={link} onClick={earlier}><HistoryIcon className="size-3.5" /> Earlier evidence</button>}
    </div>
  </>;
}

export function hasEarlier(review: CriteriaReview, items: Evidence[], designs?: Design[]) {
  return !!(review.history.length || review.earlier_versions.length || designs?.some(d => d !== designs[0] || !d.preview_id)
    || items.some(file => historical(file) || (file.review && !unclassified(file) && file.review.ticket_round < review.ticket_round)));
}

export function earlierReports(review: CriteriaReview, files: ReviewFiles) {
  const versions = [...review.criteria, ...review.earlier_versions];
  const reports = review.history.map(r => {
    const item = versions.find(v => v.id === r.criterion_id && v.version === r.version);
    return { at: r.created_at, key: "r" + r.id, row: <div className="space-y-1 text-sm [overflow-wrap:anywhere]">
      <strong>{item?.wording}</strong>
      <p className={detail}>{reasons[r.reason]} · Wording v{r.version} · Round {r.ticket_round} · {when(r.created_at)}</p>
      <Claim report={r} limited />
      {files.links(r.file_ids)}
    </div> };
  });
  for (const v of review.earlier_versions) {
    if (!review.history.some(r => r.criterion_id === v.id && r.version === v.version)) {
      reports.push({ at: v.created_at, key: "v" + v.id + "-" + v.version, row: <p className="break-words text-sm">
        Earlier wording v{v.version} · {v.wording} · Unassessed
      </p> });
    }
  }
  return reports;
}

export function ReviewWording({ ticket, review, signed, refresh, done }: {
  ticket: Ticket; review: CriteriaReview; signed: Signed; refresh: () => Promise<void>; done: () => void;
}) {
  const [editing, setEditing] = React.useState<Criterion | "new">();
  const [text, setText] = React.useState("");
  const save = useRequest();
  const start = (item?: Criterion) => {
    save.setError(null);
    setEditing(item ?? "new");
    setText(item?.wording ?? "");
  };
  const version = (item: Criterion) => ({ criterion_id: item.id, version: item.version });
  const submit = (confirm?: Criterion) => save.run(() => asOwner(signed, async () => {
    if (confirm) await api.confirmCriterion(ticket.id, version(confirm));
    else await api.saveCriterion(ticket.id, text.trim(), editing && editing !== "new" ? version(editing) : undefined);
    setEditing(undefined);
    await refresh();
  }), confirm ? "Wording confirmed." : "Criterion saved. A fresh assessment is needed.");
  const form = <form className="space-y-2" onSubmit={event => { event.preventDefault(); void submit(); }}>
    <label className="block font-medium">{editing === "new" ? "New criterion" : "Correct criterion"}
      <textarea required autoFocus maxLength={2000} value={text} rows={3} onChange={e => setText(e.target.value)}
                className="mt-1 block w-full rounded-md border border-border bg-card p-2 text-base font-normal" />
    </label>
    <p className={detail}>Saved as your private clarification.</p>
    <div className="flex flex-wrap gap-2">
      <Button type="submit" busy={save.busy} disabled={!text.trim() || (editing !== "new" && text.trim() === editing?.wording)}>Save wording</Button>
      <Button variant="outline" disabled={save.busy} onClick={() => setEditing(undefined)}>Cancel</Button>
    </div>
  </form>;
  return <div className="space-y-2 p-3 text-sm [overflow-wrap:anywhere]">
    <div className="flex items-center justify-between"><h2 className="font-semibold">Review wording</h2>
      <Button variant="outline" size="sm" onClick={done}>Done</Button></div>
    <p>Private to the factory. Saving leaves the ticket unchanged and won’t post a comment or wake the agent.</p>
    <p className="text-warn">A correction needs a fresh assessment. The previous result stays in Earlier evidence.</p>
    {save.error && <Alert variant="destructive">{save.error}</Alert>}
    <div className="grid gap-4 sm:grid-cols-[2fr_3fr]">
      <div><h3 className="font-semibold">Original · What done looks like</h3>
        <p className="mt-1 whitespace-pre-wrap">{ticket.done_when || "No original text."}</p>
      </div>
      <div className="min-w-0 divide-y divide-border">
        {review.criteria.map(item => <div key={item.id} className="pb-2 not-first:pt-2">
          {editing && editing !== "new" && editing.id === item.id ? form : <>
            <strong>{item.wording}</strong>
            <p className={detail}>{item.authority === "proposed" && "Proposed · "}Wording v{item.version}</p>
            {item.source_words !== item.wording && <p className="mt-1 border-l-2 border-border pl-2">{item.source_words}</p>}
            <div className="flex flex-wrap gap-4">
              {item.authority === "proposed" && <button className={link} disabled={!!editing || save.busy}
                  aria-label={"Confirm " + item.wording} onClick={() => submit(item)}>Confirm</button>}
              <button className={link} disabled={!!editing || save.busy} aria-label={"Correct " + item.wording}
                      onClick={() => start(item)}>Correct</button>
            </div>
          </>}
        </div>)}
        {editing === "new" ? form : <button className={link} disabled={!!editing || save.busy} onClick={() => start()}>+ Add criterion</button>}
      </div>
    </div>
  </div>;
}
