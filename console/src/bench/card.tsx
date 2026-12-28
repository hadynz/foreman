import type { ComponentProps, ReactNode } from "react";
import { useContext } from "react";
import { CardStack, Deck } from "./stack";
import { ArrowLeftRight, ArrowUpRight, Maximize, Minimize, X } from "lucide-react";
import { ticketPath, type TicketRow } from "../lib/api";
import { Link } from "../lib/router";

export type CardControls = {
  onClose: () => void;
  nav?: ReactNode;
  epoch?: number;
  timed?: boolean;
};

/** One dock and reading order for unsaved drafts, saved work and decisions. */
export function CardFrame({
  kind, title, context, status, nav, head, children, className = "", ...props
}: Omit<ComponentProps<"div">, "title"> & {
  kind: "draft" | "work" | "decision";
  title: ReactNode;
  context: ReactNode;
  status: string;
  nav?: ReactNode;
  head?: ReactNode; // above the title: a draft's bar when it is a sheet on a phone
}) {
  return (
    <div {...props} className={("bench-preview " + className).trim()} role="group" data-card={kind}>
      {head}
      <div className="bench-card-title">
        <h2>{title}</h2>
        {nav && <div className="bench-card-nav">{nav}</div>}
      </div>
      <div className="bench-meta">
        <span>{context}</span>
        <span className={kind === "decision" ? "attention" : kind === "work" ? "mint" : undefined}>{status}</span>
      </div>
      {children}
    </div>
  );
}

export function CardFooter({ leading, info, actions }: {
  leading?: ReactNode;
  info?: ReactNode;
  actions?: ReactNode;
}) {
  return (
    <div className="bench-footer">
      {leading}
      {info && <div className="bench-info">{info}</div>}
      {actions && <div className="bench-actions">{actions}</div>}
    </div>
  );
}

export function BenchCard({
  row,
  status,
  waiting,
  nav,
  children,
  actions,
  info,
  onClose,
  epoch,
  timed,
  className,
}: CardControls & {
  className?: string;
  row: TicketRow;
  status: string;
  waiting?: boolean;
  children: ReactNode;
  actions?: ReactNode;
  info?: ReactNode;
}) {
  const idea = row.kind === "idea";
  const { full, setFull, stack } = useContext(CardStack);
  const round = className === "idea-round";
  const label = full ? "Restore card" : "Maximize card";
  return (
    <Deck active={!!nav} round={round}>
    <CardFrame
      className={className}
      kind={waiting ? "decision" : "work"}
      aria-label={idea ? "Idea preview" : "Ticket preview"}
      title={row.title}
      context={<>{idea ? "Idea" : row.project}{row.repo && row.repo !== row.project ? " / " + row.repo : ""} · {row.key}</>}
      status={status}
      nav={
        <>
          {idea ? (
            <Link className="flex min-h-10 items-center gap-1 mint" to={ticketPath(row.kind, row.id)} state={{ fromCard: row.id }}>
              Open idea <ArrowUpRight aria-hidden size={15} />
            </Link>
          ) : nav}
          {stack && nav && <span className="bench-swipe"><ArrowLeftRight size={16} />Swipe</span>}
          <button type="button" className="bench-max" title={label} aria-label={label} onClick={() => setFull(!full)}>
            {full ? <Minimize size={17} /> : <Maximize size={17} />}
          </button>
          <button type="button" onClick={() => { setFull(false); onClose(); }} aria-label="Close preview">
            {timed && (
              <svg aria-hidden width="26" height="26" viewBox="0 0 26 26" className="absolute">
                <circle
                  key={epoch}
                  className="bench-clock"
                  cx="13"
                  cy="13"
                  r="11"
                  fill="none"
                  stroke="currentColor"
                  pathLength="1"
                  strokeDasharray="1"
                  transform="rotate(-90 13 13)"
                />
              </svg>
            )}
            <X size={16} />
          </button>
        </>
      }
    >
      <div className="bench-summary" aria-live="polite">{children}</div>
      <CardFooter
        leading={idea ? nav : (
          <Link to={ticketPath(row.kind, row.id)}>
            Open ticket <ArrowUpRight aria-hidden size={15} />
          </Link>
        )}
        info={info}
        actions={actions}
      />
    </CardFrame>
    </Deck>
  );
}
