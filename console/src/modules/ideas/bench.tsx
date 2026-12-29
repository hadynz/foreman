import * as React from "react";
import { ArrowUpIcon, ArrowUpRight, Check, ChevronRight, Layers, X } from "lucide-react";
import { submitShortcut } from "../../bench/shortcut";
import { BenchCard } from "../../bench/card";
import { useBenchReply } from "../../bench/reply";
import { PHONE, ReplySheet, useViewportFit } from "../../bench/sheet";
import { ticketStateSays } from "../../components/ticket-state";
import { adjustmentSays, useAdjustments } from "../../components/adjustments";
import { Markdown } from "../../components/markdown";
import { ids, PasteError, ReplyPictures, usePasteImages } from "../../components/pictures";
import { api, ApiError, ticketPath, type Adjustments, type Round } from "../../lib/api";
import { Link } from "../../lib/router";
import { useMedia } from "../../lib/use-media";
import { useIdeaViewer } from "./previews";
import type { BenchSketchProps } from "../../lib/modules";
import { BuildIt } from "./build-it";
import "./sketch.css";

export function BenchSketch(props: BenchSketchProps) {
  const { signed, ticket, onChanged, onClose, nav, onInspect, need, stale } = props;
  const plan = ticket.children.find((child) => child.kind === "plan");
  const latest = ticket.rounds.at(-1);
  const session = ticket.sessions.at(-1);
  const choice = need?.kind === "choice" ? need.choice : null;
  const exploring = ["ready", "working", "needs_owner"].includes(ticket.state) && !plan;
  const state = ticketStateSays(ticket.state, ticket.kind);
  const reply = useBenchReply(signed, ticket.id, choice ? "choice-" + choice.id : "idea", onChanged);
  const disabled = stale || reply.busy;
  const paste = usePasteImages(reply.pictures, reply.setPictures, disabled);
  const hint = React.useId();
  if (!signed.meta.modules.ideas || ticket.kind !== "idea") return null;
  const question = session?.state === "needs_owner" ? session.question : null;
  if (exploring && !choice && (latest || question)) {
    const ask = question && question !== latest?.question ? question : null;
    const previewId = ask ? session?.question_preview_id : latest?.preview_id;
    const key = ask ? "ask-" + session?.id + "-" + session?.turns.at(-1)?.id : "round-" + latest?.id;
    return <RoundCard {...props} key={key} draftKey={key} round={ask ? undefined : latest}
                      question={ask} previewId={previewId ?? undefined} />;
  }
  const actions = choice ? (
    <>
      {choice.options.map((o) => (
        <button
          key={o}
          disabled={disabled || !!reply.sent}
          onClick={() => reply.submit(() => api.answerChoice(choice.id, o), "Choice recorded.")}
        >
          {o}
        </button>
      ))}
      <button
        disabled={disabled || !!reply.sent}
        onClick={() => reply.submit(() => api.answerChoice(choice.id, null), "Choice dismissed.")}
      >
        Dismiss
      </button>
    </>
  ) : plan ? (
    <button onClick={() => onInspect(plan.id)}>View plan</button>
  ) : null;
  return (
    <BenchCard
      row={ticket}
      status={state.label}
      waiting={!!need}
      nav={nav}
      onClose={onClose}
      actions={actions}
    >
      <p>
        {choice?.question || latest?.summary || ticket.last_word?.body || ticket.wanted}
      </p>
      {exploring && !choice && (
        <form
          onSubmit={(e) => {
            e.preventDefault();
            if (disabled || !reply.body.trim()) return;
            void reply.submit(() => api.comment(ticket.id, reply.body, undefined, undefined, ids(reply.pictures)), "Reply sent.");
          }}
        >
          <ReplySheet
            title={"Reply · " + ticket.key}
            context={["Idea", ticket.in_project?.project].filter(Boolean).join(" · ")}
            pinned={ticket.last_word?.body || ticket.wanted}
            hint="A reply can resume the agent’s work."
            send={<button type="submit" className="bc-send" disabled={disabled || !reply.body.trim()}>Send</button>}
          >
            <div className="sketch-reply">
              <ReplyPictures reply={reply} paste={paste} className="sketch-pictures" />
              <textarea
                aria-label="Reply to the agent"
                placeholder="Reply to the agent"
                aria-describedby={hint}
                rows={1}
                value={reply.body}
                readOnly={reply.busy}
                onChange={(e) => reply.edit(e.target.value)}
                onKeyDown={submitShortcut}
                onPaste={paste.onPaste}
              />
              <button type="submit" aria-keyshortcuts="Meta+Enter Control+Enter" aria-label="Reply" disabled={disabled || !reply.body.trim()}>
                <ArrowUpIcon size={20} />
              </button>
            </div>
            <PasteError paste={paste} />
          </ReplySheet>
          <small id={hint}>A reply can resume the agent’s work.</small>
        </form>
      )}
      {reply.sent && <p role="status">{reply.sent}</p>}
      {reply.error && <p role="alert">{reply.error}</p>}
    </BenchCard>
  );
}

// Only the current question owns these controls. Earlier prototypes and their
// settings must never be attached to a later round.
function RoundCard({
  signed, ticket, onChanged, onPlan, onClose, onNext, nav, stale, round, question, previewId, draftKey,
}: BenchSketchProps & { round?: Round; question: string | null; previewId?: number; draftKey: string }) {
  const reply = useBenchReply(signed, ticket.id, draftKey, onChanged);
  const decision = round?.kind === "decision" && !round.answer ? round : null;
  const preview = ticket.previews.find((p) => p.id === previewId);
  const earlier = ticket.rounds.at(round ? -2 : -1);
  const adjusting = useAdjustments(ticket);
  const stage = reply.stage;
  const heard = React.useCallback((_: number, values: Adjustments) => {
    stage(Object.keys(values).length ? values : undefined);
  }, [stage]);
  const { show, viewer, active } = useIdeaViewer({
    ...adjusting, previews: preview ? [preview] : [], heard, restore: reply.settings,
  });
  const form = React.useId();
  const screen = React.useRef<HTMLDivElement>(null);
  useViewportFit(screen, useMedia(PHONE));
  const sent = reply.sent || (round?.answer ? "This round has already been answered." : "");
  const disabled = stale || reply.busy || !!sent;
  const paste = usePasteImages(reply.pictures, reply.setPictures, disabled);
  const canSend = !disabled && !!(reply.option || reply.body.trim() || reply.settings);
  const submit = async () => {
    try {
      return decision
        ? await api.answerRound(decision.id, reply.option, reply.body, reply.settings, previewId, ids(reply.pictures))
        : await api.comment(ticket.id, reply.body, reply.settings, previewId, ids(reply.pictures));
    } catch (error) {
      if (error instanceof ApiError && error.code === "stale_round") onChanged();
      throw error;
    }
  };
  const prompt = question || decision?.question || round?.summary;
  const status = sent ? "Answered" : decision ? "Decision needed" : question ? "Question" : "Finding";
  const planning = round && !decision && !stale && !reply.busy;
  const plan = planning && <BuildIt label="Make a plan" signed={signed} ticket={ticket} onPlan={onPlan} onChanged={onChanged} />;
  return (
    <div className="idea-screen" ref={screen} onKeyDown={(event) => {
      if (active && event.key === "Escape") event.preventDefault();
    }}>
      <BenchCard row={ticket} className="idea-round" status={status} waiting={!sent}
        nav={sent ? null : nav} onClose={onClose}
        actions={sent ? (
          <>
            {plan}
            <button className="primary" onClick={onNext || onClose}>{onNext ? "Next decision" : "Done"}</button>
          </>
        ) : (
          <>
            {plan}
            <button className="primary" form={form} disabled={!canSend} aria-keyshortcuts="Meta+Enter Control+Enter">
              {reply.busy ? "Sending…" : decision ? "Send answer" : "Send reply"}
              <ArrowUpIcon size={16} />
            </button>
          </>
        )}>
        <form id={form} onSubmit={(event) => {
          event.preventDefault();
          if (canSend) void reply.submit(submit, decision ? "Answer sent." : "Reply sent.");
        }}>
          <div className="idea-context">
            {round && <strong>Round {round.n}</strong>}
            {earlier && (
              <Link to={ticketPath("idea", ticket.id)} state={{ fromCard: ticket.id, earlier: earlier.id }}>
                Earlier rounds <ChevronRight size={14} />
              </Link>
            )}
          </div>
          <h3>{prompt}</h3>
          {decision && decision.summary !== prompt && <p>{decision.summary}</p>}
          {round?.body.trim() && <details>
            <summary>Round details</summary>
            <Markdown className="mt-2">{round.body}</Markdown>
          </details>}
          {round?.ready && <p className="mint">The agent thinks this is ready to build.</p>}
          {round?.answer && <p>{[round.answer.label, round.answer.words].filter(Boolean).join(" · ")}</p>}
          {sent ? <p role="status" className="mint">{sent}</p> : <>
            {preview && (
              <button type="button" className="idea-prototype" disabled={reply.busy} onClick={() => show(preview.id)}>
                <Layers size={19} />
                <span><strong>Try prototype · Rev {preview.rev}</strong><small>{preview.title}</small></span>
                <ArrowUpRight size={18} />
              </button>
            )}
            {reply.settings && preview && (
              <ul className="idea-settings" aria-label="Adjustments sent with your reply">
                {Object.entries(reply.settings).map(([name, value]) => (
                  <li key={name}>
                    {name}: {adjustmentSays(value)}
                    <button type="button" aria-label={"Take back " + name} disabled={disabled} onClick={() => {
                      adjusting.takeBack(preview.id, name);
                      heard(preview.id, Object.fromEntries(Object.entries(reply.settings!).filter(([key]) => key !== name)));
                    }}><X size={15} /></button>
                  </li>
                ))}
              </ul>
            )}
            {decision && (
              <div role="group" aria-label="Options" className="idea-options">
                {decision.options.map((option) => {
                  const selected = reply.option === option.id;
                  const recommended = option.id === decision.recommend;
                  return (
                    <button type="button" key={option.id} aria-pressed={selected} disabled={disabled}
                            onClick={() => reply.pick(selected ? null : option.id)}>
                      <span className="idea-check">{selected && <Check size={14} />}</span>
                      <span>
                        <strong>{option.label}</strong>
                        {recommended && <span className="idea-recommend">Recommended</span>}
                        <small>{option.tradeoff}</small>
                        {recommended && decision.why && <small>{decision.why}</small>}
                      </span>
                    </button>
                  );
                })}
              </div>
            )}
            <div className="relative">
              <ReplyPictures reply={reply} paste={paste} className="pf-strip" />
              <textarea aria-label={decision ? "Your answer" : "Reply to the agent"} rows={2}
                        placeholder={reply.option ? "Add a note (optional)" : decision ? "Or answer in your own words" : "Reply to the agent"}
                        value={reply.body} readOnly={reply.busy} onKeyDown={submitShortcut}
                        onChange={(e) => reply.edit(e.target.value)} {...paste.box} />
            </div>
            <PasteError paste={paste} />
            {stale && <p role="status">Waiting for current details before sending.</p>}
            {reply.error && <p role="alert">{reply.error}</p>}
          </>}
        </form>
      </BenchCard>
      {viewer}
    </div>
  );
}
