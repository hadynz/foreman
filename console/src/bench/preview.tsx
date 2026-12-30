import { afterMergeSays } from "../components/after-merge";
import { ArrowUpRight, Layers, Pin, PinOff } from "lucide-react";
import { api, ticketPath, type Ticket, type TicketRow, type NeedsYou } from "../lib/api";
import { Link } from "../lib/router";
import { BenchCard, type CardControls } from "./card";
import { needLabels } from "./decisions";
import { QueueWaitMark } from "../components/up-next";
import { ids, PasteError, ReplyPictures, usePasteImages } from "../components/pictures";
import { useBenchReply } from "./reply";
import { ReplySheet } from "./sheet";
import * as React from "react";
import type { Signed } from "../components/shell";
import { ticketStateLabel } from "../components/ticket-state";
import { levelLabel, modelLabel } from "../lib/picks";
import { ProviderIcon } from "../components/provider-icon";
import { submitShortcut } from "./shortcut";
import { usage } from "./usage";
import { distinctFiles, leadEvidence } from "../lib/evidence";
import { EvidenceVersion } from "../components/evidence-version";
import { usePreview } from "./use-preview";

export function TicketUsage({ ticket, breakdown = false }: { ticket: Ticket; breakdown?: boolean }) {
  const cost = ticket.cost;
  const open = ticket.sessions.some((s) => s.turns.some((t) => !t.ended_at));
  const label = usage(cost, open);
  if (!label || !cost) return null;
  if (!breakdown) return <span>{label}</span>;
  return (
    <p className="mt-2 text-sm text-muted-foreground">
      Ticket usage · {label}
      {cost.turns > cost.turns_without_usage && (
        <>
          {" "}
          · {cost.input_tokens.toLocaleString()} input ({cost.cached_tokens.toLocaleString()} cached)
          {" · "}
          {cost.output_tokens.toLocaleString()} output
        </>
      )}
      {cost.turns_without_usage > 0 && (
        <>
          {" "}
          · {cost.turns_without_usage} of {cost.turns} turns without usage
        </>
      )}
    </p>
  );
}

const SHOWN = 4; // pictures on the card: the ticket has the rest

function EvidenceStrip({ ticket, to }: { ticket: Ticket; to: string }) {
  const items = distinctFiles(ticket.evidence);
  if (!items.length) return ticket.designs?.[0]?.preview_id ? (
    <Link to={to} className="bench-evidence">
      Agreed design · Rev {ticket.designs[0].rev} · No implementation attached.
    </Link>
  ) : null;
  const { lead, visuals, note } = leadEvidence(items);
  const design = ticket.designs?.[0];
  const output = lead && !visuals.includes(lead);
  return <>
    <Link to={to} className="bench-evidence" aria-label={"See the evidence, " + items.length}>
      {!output && visuals.slice(0, SHOWN).map(item => item.media_type.startsWith("image/")
        ? <img key={item.id} src={item.url} alt={item.caption || item.name} title={item.caption || item.name} />
        : <span key={item.id}>Recording · {item.caption || item.name}</span>)}
      <span>{items.length} {items.length === 1 ? "file" : "files"}</span>
      {lead?.freshness && <EvidenceVersion item={lead} />}
      {!!design?.preview_id && <span>Agreed design · Rev {design.rev}</span>}
      {note && <small>{note}</small>}
    </Link>
    {output && <a className="bench-evidence underline" href={lead.url} target="_blank" rel="noreferrer">Output · {lead.name}</a>}
  </>;
}

type Props = CardControls & {
  row: TicketRow;
  signed: Signed;
  need?: NeedsYou;
  pinned: boolean;
  onPin: () => void;
  onRemoved: () => void;
  onChanged: () => void;
  onIdea?: (id: number) => void;
  onDependency(id: number): void;
  onShowDrafts?: () => void;
  ready: boolean;
  stale: boolean;
  decision?: string;
  onNext?: () => void;
};

export function Preview({
  row,
  signed,
  need,
  pinned,
  onPin,
  onRemoved,
  onChanged,
  onIdea,
  onDependency,
  onShowDrafts,
  ready,
  stale,
  decision,
  onNext,
  ...card
}: Props) {
  const { data, error, reload } = usePreview(row.id, signed.onSignedOut, onRemoved);
  const current = data?.sessions.at(-1);
  const turn = current?.turns.at(-1);
  const agent = signed.meta.agents.find((a) => a.name === current?.agent);
  const build = current && row.state === "working" && current.state === "working";
  const hasUsage = data?.cost && data.cost.turns > data.cost.turns_without_usage;
  const report = [
    agent?.label ?? current?.agent,
    turn?.model_seen && modelLabel(agent, turn.model_seen),
    turn?.level_seen && levelLabel(turn.level_seen),
  ].filter(Boolean).join(" · ");
  const parent = data?.parent;
  const [result, confirm] = React.useState("");
  const [changing, change] = React.useState(false);
  const choice = need?.kind === "choice" ? need.choice : null;
  const awaiting = current?.state === "needs_owner" && data?.state === "needs_owner";
  const question = awaiting && (!need || need.kind === "question") ? current.question : null;
  const asked = data?.previews.find((p) => p.id === current?.question_preview_id);
  const approval = need?.kind === "approval" && data?.state === "approval";
  const key = choice
    ? "choice-" + choice.id
    : [current?.id, turn?.id, data?.state, data?.change?.head_commit].join("/");
  const answer = useBenchReply(signed, row.id, key, () => {
    reload();
    onChanged();
  });
  const paste = usePasteImages(answer.pictures, answer.setPictures, answer.busy);
  const blocked =
    stale || !!error || !data || answer.busy || !!result || !!(decision && !need) || !!(choice && answer.sent);
  const ticket = data ?? row;
  const showStart =
    (ticket.kind === "ship" || ticket.kind === "plan") &&
    (ticket.state === "draft" || (ticket.state === "needs_owner" && current?.state === "failed"));
  const assigned = !!ticket.assignees?.length;
  const startBlock = ticket.worker === ""
    ? "Choose your login in the ticket source’s settings under Settings → Modules."
    : assigned && !ticket.mine
      ? "This issue must be assigned only to @" + ticket.worker + " before you can start it."
      : ticket.prototype_first && !signed.meta.modules.ideas
        ? "Turn on Ideas and prototypes to start this ticket."
        : !ready
          ? "Finish setup to start this ticket."
          : null;
  const text = !!((question && !current?.question_preview_id) || (approval && changing));
  const input = React.useId();
  const waiting =
    signed.meta.modules.machines && current?.job_wait_since
      ? "Waiting for a connected machine"
      : current?.build_wait_since
        ? "Waiting for the repository image"
        : null;
  const message =
    choice?.question ||
    question ||
    (need?.kind === "after_merge"
      ? need.after_merge.summary
      : approval
        ? "Review the change and evidence on the ticket before approving a merge."
        : need?.next_step) ||
    (row.state === "done" && row.after_merge_state !== "passed" && afterMergeSays(row.after_merge_state)) ||
    waiting ||
    (row.state === "ready" && row.queue_wait && row.queue_wait.reason !== "prerequisite" &&
      <QueueWaitMark wait={row.queue_wait} />) ||
    (row.waiting_on?.length ? <>Waiting on {row.waiting_on.map((key, i) => {
      const dependency = data?.depends_on?.find(d => d.key === key);
      return <React.Fragment key={key}>{i > 0 && ", "}{dependency ?
        <button type="button" className="mint underline" aria-label={"Inspect dependency " + key}
          onClick={() => onDependency(dependency.id)}>{key}</button> : key}</React.Fragment>;
    })}</> : data?.last_word?.body || data?.wanted);
  function act(work: () => Promise<{ ticket: Ticket }>, success: string) {
    if (blocked) return;
    void answer.submit(async () => {
      const response = await work();
      if (response.ticket.id === row.id) confirm(success);
      return response;
    }, success);
  }
  const checks = !stale && row.check_activity && row.check_activity !== "unknown"
    ? "Checks " + row.check_activity : "Checks";
  const status = need && !result ? needLabels[need.kind] :
    row.state === "checks" ? checks : ticketStateLabel(row.state);
  const done = result || (decision && !need ? "This request is no longer pending." : "");
  const controls =
    !result &&
    <>
      {card.nav}
      {!need && !decision && !onShowDrafts && (
        <button
          type="button"
          title={pinned ? "Unpin preview" : "Pin preview"}
          aria-label={pinned ? "Unpin preview" : "Pin preview"}
          onClick={onPin}
        >
          {pinned ? <PinOff size={15} /> : <Pin size={15} />}
        </button>
      )}
    </>;
  const actions = done ? (
    onNext ? (
      <button className="primary" onClick={onNext}>
        Next decision
      </button>
    ) : (
      <button onClick={card.onClose}>Done</button>
    )
  ) : choice ? (
    <>
      {choice.options.map((value) => (
        <button
          key={value}
          disabled={blocked}
          onClick={() => act(() => api.answerChoice(choice.id, value), "Choice recorded.")}
        >
          {value}
        </button>
      ))}
      <button disabled={blocked} onClick={() => act(() => api.answerChoice(choice.id, null), "Choice dismissed.")}>
        Dismiss
      </button>
    </>
  ) : text ? (
    <>
      {changing && (
        <button disabled={blocked} onClick={() => change(false)}>
          Cancel
        </button>
      )}
      <button className="primary" aria-keyshortcuts="Meta+Enter Control+Enter" form={input} disabled={blocked || !answer.body.trim()}>
        {changing ? "Send changes" : "Answer"}
      </button>
    </>
  ) : approval ? (
    <button disabled={blocked} onClick={() => change(true)}>
      Request changes
    </button>
  ) : showStart ? (
    <>
      {onShowDrafts && <button disabled={answer.busy} onClick={onShowDrafts}>Show drafts</button>}
      <button className="primary" disabled={blocked || !!startBlock} onClick={() => act(() => api.startTicket(row.id), "Work queued.")}>
        Start
      </button>
    </>
  ) : null;
  return (
    <BenchCard
      {...card}
      row={row}
      status={status}
      waiting={!!need && !done}
      nav={controls}
      info={!actions && !done && data && (build || hasUsage) && (
        <>
          {build && <span className="bench-agent"><ProviderIcon name={current.agent} />{report}</span>}
          {hasUsage && <TicketUsage ticket={data} />}
        </>
      )}
      actions={
        actions ??
        (parent?.kind === "idea" && onIdea ? (
          <button onClick={() => onIdea(parent.id)}>View original idea</button>
        ) : null)
      }
    >
      {done ? (
        <p role="status">{done}</p>
      ) : (
        <>
          {onShowDrafts ? <p role="status">Draft saved. Drafts are hidden on the Bench.</p>
            : message && <p>{message}</p>}
          {showStart && !choice && (startBlock ? <p>{startBlock}</p> : ticket.worker && !assigned && (
            <p>Start assigns this issue to @{ticket.worker} and adds the ready label.</p>
          ))}
          {text && (
            <form
              id={input}
              onSubmit={(e) => {
                e.preventDefault();
                if (answer.body.trim())
                  act(() => api.comment(row.id, answer.body, undefined, undefined, ids(answer.pictures)), changing ? "Changes requested." : "Answer sent.");
              }}
            >
              <ReplySheet
                title={(changing ? "Request changes · " : "Answer · ") + row.key}
                context={[row.project, need ? needLabels[need.kind] : null].filter(Boolean).join(" · ")}
                pinned={changing ? row.title : message}
                hint={changing ? "The agent changes its work and shows you again." : "Your answer resumes the agent’s work."}
                send={<button type="submit" className="bc-send" disabled={blocked || !answer.body.trim()}>Send</button>}
              >
                <ReplyPictures reply={answer} paste={paste} className="pf-strip" />
                <textarea
                  onKeyDown={submitShortcut}
                  aria-label={changing ? "Requested changes" : "Your answer"}
                  placeholder={changing ? "What should change?" : "Your answer"}
                  rows={1}
                  readOnly={answer.busy}
                  value={answer.body}
                  onChange={(e) => answer.edit(e.target.value)}
                  {...paste.box}
                />
                <PasteError paste={paste} />
              </ReplySheet>
            </form>
          )}
          {question && asked && (
            <Link to={ticketPath(row.kind, row.id) + "?prototype=" + asked.id} state={{ fromCard: row.id }} className="bench-prototype">
              <Layers aria-hidden size={19} />
              <span><strong>Try prototype · Rev {asked.rev}</strong><small>{asked.title}</small></span>
              <ArrowUpRight aria-hidden size={18} />
            </Link>
          )}
          {question && current?.question_preview_id && !asked && <p>Open the ticket to review the prototype and reply.</p>}
          {answer.error && <p role="alert">{answer.error}</p>}
          {data && <EvidenceStrip ticket={signed.meta.modules.ideas ? data : { ...data, designs: undefined }} to={ticketPath(row.kind, row.id)} />}
        </>
      )}
      {error ? (
        <p role="status">
          Couldn’t refresh details. <button onClick={reload}>Retry</button>
        </p>
      ) : (
        !data && <p>Loading details…</p>
      )}
    </BenchCard>
  );
}
