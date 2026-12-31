import { ChevronLeft, ChevronRight, MessageSquareText, ListChecks } from "lucide-react";
import type { NeedsYou } from "../lib/api";

export const needLabels = {
  question: "Question",
  choice: "Choice",
  verification: "Verification on hold",
  stopped: "Stopped",
  approval: "Review change",
  after_merge: "After the merge",
  draft: "Suggested draft",
};

// Several independent choices can belong to one ticket. Never resolve a click by list position.
export function needKey(n: NeedsYou) {
  return n.kind === "choice" && n.choice ? "choice-" + n.choice.id : n.kind.replace("_", "-") + "-" + n.ticket_id;
}

export function Pager({
  index,
  total,
  noun,
  onChange,
}: {
  index: number;
  total: number;
  noun: string;
  onChange: (index: number) => void;
}) {
  if (total < 2) return null;
  return (
    <div className="bench-step">
      <button
        type="button"
        id={noun === "decision" || noun === "ticket" ? "bench-previous-" + noun : undefined}
        aria-label={"Previous " + noun}
        disabled={index === 0}
        onClick={() => onChange(index - 1)}
      >
        <ChevronLeft size={16} />
      </button>
      <span>
        {index + 1} / {total}
      </span>
      <button
        type="button"
        id={noun === "decision" || noun === "ticket" ? "bench-next-" + noun : undefined}
        aria-label={"Next " + noun}
        disabled={index + 1 >= total}
        onClick={() => onChange(index + 1)}
      >
        <ChevronRight size={16} />
      </button>
    </div>
  );
}

export function Decisions({
  items,
  page,
  onPage,
  onSelect,
}: {
  items: NeedsYou[];
  page: number;
  onPage: (n: number) => void;
  onSelect: (n: NeedsYou) => void;
}) {
  if (!items.length) return null;
  const pages = Math.ceil(items.length / 2),
    current = Math.min(page, pages - 1);
  return (
    <section className="bench-queue" aria-label={"Needs you " + items.length}>
      <div className="bench-queue-title">
        <i />
        Needs you <span>{items.length}</span>
        <Pager noun="needs page" index={current} total={pages} onChange={onPage} />
      </div>
      <div className="bench-requests">
        {items.slice(current * 2, current * 2 + 2).map((n) => {
          const title = n.kind === "choice" && n.choice ? n.choice.question : n.title;
          const context =
            n.project || (n.ticket_kind === "idea" ? "Idea" : n.ticket_kind === "review" ? "Run review" : n.key);
          const Icon = n.kind === "choice" || n.kind === "question" ? MessageSquareText : ListChecks;
          return (
            <button
              type="button"
              key={needKey(n)}
              id={"bench-request-" + needKey(n)}
              onClick={() => onSelect(n)}
              title={n.key + " · " + n.title + " · " + title}
            >
              <span>
                <small>
                  <Icon size={14} />
                  {context} · {needLabels[n.kind]}
                </small>
                <strong>{title}</strong>
              </span>
              <ChevronRight size={16} />
            </button>
          );
        })}
      </div>
    </section>
  );
}
