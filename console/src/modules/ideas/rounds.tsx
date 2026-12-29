import * as React from "react";
import {
  ArrowRightIcon, ArrowUpRightIcon, CheckIcon, ChevronDownIcon, ExpandIcon, LayersIcon, MessageSquareIcon, XIcon,
} from "lucide-react";
import { api, ApiError, type Comment, type Preview, type Round, type Ticket } from "../../lib/api";
import { cn, when } from "../../lib/utils";
import { useRequest } from "../../lib/use-request";
import { AdjustmentList, StagedAdjustments, type Adjusting } from "../../components/adjustments";
import { TextField } from "../../components/fields";
import { Markdown } from "../../components/markdown";
import { asOwner, type Signed } from "../../components/shell";
import { Alert } from "../../components/ui/alert";
import { Button } from "../../components/ui/button";
import { Dialog, DialogClose, DialogFrame, DialogTitle, DialogTrigger } from "../../components/ui/dialog";
import { Said, type Change_ } from "../../pages/ticket";

/** Discussion follows publication order, even if a comment refers back to an older revision.
    Use the timestamp only for rounds with no matching publication in the thread. */
export function discussions(ticket: Ticket) {
  const before: Comment[] = [];
  const rounds = ticket.rounds.map((round) => ({ round, comments: [] as Comment[] }));
  let index = -1;
  for (const comment of ticket.comments) {
    while (index + 1 < rounds.length) {
      const next = rounds[index + 1].round;
      if (next.comment_id != null ? comment.id < next.comment_id : comment.created_at < next.created_at) break;
      index++;
    }
    const group = rounds[index];
    if (!group) before.push(comment);
    else if (comment.id !== group.round.comment_id && comment.id !== group.round.answer_comment_id) {
      group.comments.push(comment);
    }
  }
  return { before, rounds: rounds.reverse() };
}

type Viewer = { previews: Preview[]; show: (id: number) => void };

export function Revision({ item, show }: { item: Preview; show: Viewer["show"] }) {
  return (
    <button type="button" onClick={() => show(item.id)} aria-label={`Open prototype revision ${item.rev}`}
            className="mx-1 inline-flex min-h-8 items-center gap-1 align-middle font-medium text-primary hover:underline">
      <LayersIcon className="size-3.5" /> Rev {item.rev} <ArrowUpRightIcon className="size-3.5" />
    </button>
  );
}

export function Discussion({ comments, owner, previews, show }: Viewer & { comments: Comment[]; owner: string }) {
  if (!comments.length) return null;
  return (
    <ol aria-label="Comments" className="divide-y divide-border overflow-hidden rounded-md border border-border">
      {comments.map((comment) => {
        const item = previews.find((p) => p.id === comment.preview_id);
        return <Said key={comment.id} comment={comment} owner={owner}
                     revision={item && <Revision item={item} show={show} />} />;
      })}
    </ol>
  );
}

export function Thumbnail({ item, show }: { item: Preview; show: Viewer["show"] }) {
  const [failed, setFailed] = React.useState(false);
  const image = !!item.has_thumbnail && !failed;
  return (
    <button type="button" onClick={() => show(item.id)} aria-label={`Open prototype revision ${item.rev}, ${item.title}`}
            className="block w-full overflow-hidden rounded-lg border border-border text-left hover:bg-accent">
      {image && (
        <span className="relative block bg-background">
          <img alt="" src={`/api/prototypes/${item.id}/thumbnail`} onError={() => setFailed(true)}
               className="h-26 w-full object-cover object-top sm:h-44" />
          <span className="absolute top-2 right-2 rounded-md bg-card p-1.5 shadow-sm"><ExpandIcon className="size-4" /></span>
        </span>
      )}
      <span className="flex min-h-11 items-center gap-2 px-3 py-2 text-sm">
        <LayersIcon className="size-4 shrink-0 text-primary" />
        <span className="shrink-0 font-medium">Prototype · Rev {item.rev}</span>
        <span className="ml-auto line-clamp-2 min-w-0 text-right text-xs break-words text-muted-foreground">{item.title}</span>
        {!image && <ExpandIcon className="size-4 shrink-0" />}
      </span>
    </button>
  );
}

type DecisionProps = { round: Round; signed: Signed; change: Change_; refresh: () => void; adjusting: Adjusting };

function Options({ round, select, picked }: {
  round: Round; select?: (id: string) => void; picked?: string;
}) {
  return (
    <div className="space-y-2 text-sm">
      {round.why && <p className="break-words whitespace-pre-wrap">{round.why}</p>}
      {round.options.map((option) => (
        <label key={option.id} className={cn("flex items-start gap-2.5 rounded-lg border border-border p-3",
          select && "cursor-pointer hover:bg-accent", picked === option.id && "border-primary bg-primary/5")}>
          {select && <input type="radio" name="option" className="mt-0.5 size-4 shrink-0" checked={picked === option.id}
                            onChange={() => select(option.id)} />}
          <span className="min-w-0 break-words">
            <span className="font-semibold">{option.label}</span>
            <span className="mt-1 block whitespace-pre-wrap text-muted-foreground">
              {round.recommend === option.id && <span className="font-medium text-primary">Recommended · </span>}
              {option.tradeoff}
            </span>
          </span>
        </label>
      ))}
    </div>
  );
}

function Decision({ round, signed, change, refresh, adjusting }: DecisionProps) {
  const [picked, select] = React.useState(round.recommend);
  const [words, setWords] = React.useState("");
  const [open, setOpen] = React.useState(false);
  const send = useRequest();
  const answer = () => send.run(async () => {
    try {
      await asOwner(signed, () => change(() => api.answerRound(
        round.id, picked || null, picked ? "" : words, adjusting.sending, adjusting.previewId,
      )));
      adjusting.sent();
      setOpen(false);
    } catch (e) {
      if (e instanceof ApiError && e.code === "stale_round") refresh();
      throw e;
    }
  }, "Answer sent.");
  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild>
        <Button className="min-w-0 flex-1 px-2 font-semibold sm:flex-none sm:px-4">View options <ArrowRightIcon /></Button>
      </DialogTrigger>
      <DialogFrame aria-describedby={undefined}
                   className="inset-x-0 bottom-0 mx-auto flex max-h-[94dvh] max-w-lg flex-col rounded-t-lg sm:inset-y-0 sm:my-auto sm:h-fit sm:rounded-lg">
        <div className="flex items-center justify-between border-b border-border py-1 pr-2 pl-4">
          <DialogTitle className="text-sm">Round {round.n} · Your decision</DialogTitle>
          <DialogClose asChild><Button variant="ghost" size="icon" aria-label="Close"><XIcon /></Button></DialogClose>
        </div>
        <form className="space-y-3 overflow-y-auto p-4 pb-[max(1rem,env(safe-area-inset-bottom))]"
              onSubmit={(e) => { e.preventDefault(); answer(); }}>
          <p className="text-lg font-semibold break-words whitespace-pre-wrap">{round.question}</p>
          <Options round={round} picked={picked} select={select} />
          <label className="flex min-h-11 cursor-pointer items-center gap-2.5 rounded-lg border border-border p-3 text-sm font-semibold">
            <input type="radio" name="option" className="size-4" checked={!picked} onChange={() => select("")} />
            In your own words
          </label>
          {!picked && <TextField label="Your answer" value={words} onChange={(e) => setWords(e.target.value)}
                                required={!adjusting.sending} rows={3} />}
          <StagedAdjustments adjusting={adjusting} />
          {send.error && <Alert variant="destructive">{send.error}</Alert>}
          <Button type="submit" size="lg" className="w-full" busy={send.busy}
                  disabled={!picked && !words.trim() && !adjusting.sending}>
            {send.busy ? "Sending…" : "Send answer"}
          </Button>
        </form>
      </DialogFrame>
    </Dialog>
  );
}

export function RoundRow({ active, latest, comments, toggle, show, reply, discussing, onDiscuss, ...props }: DecisionProps & {
  active: boolean; latest: boolean; comments: Comment[]; toggle: () => void; show: Viewer["show"];
  reply?: React.ReactNode; discussing: boolean; onDiscuss: () => void;
}) {
  const { round, signed, adjusting } = props;
  const { previews } = adjusting;
  const item = previews.find((p) => p.id === round.preview_id);
  const decision = round.kind === "decision";
  const answer = round.answer;
  const answeredOn = previews.find((p) => p.id === answer?.preview_id);
  const pending = decision && latest && !answer && !!reply;
  const title = decision && (active || pending) ? round.question : round.summary;
  const count = comments.length;
  const replyBox = React.useRef<HTMLDivElement>(null);
  // "Reply" opens the box for the owner's words, so the box takes the focus. "N comments" opens the thread to read, and
  // leaves the focus where the press put it.
  const openReply = () => {
    onDiscuss();
    if (!discussing && count === 0) {
      requestAnimationFrame(() => replyBox.current?.querySelector("textarea")?.focus({ preventScroll: true }));
    }
  };
  return (
    <section id={`idea-round-${round.id}`} className="scroll-mt-14">
      <h2>
        <button type="button" aria-expanded={active} onClick={toggle}
                className={cn("flex w-full items-center gap-2 p-3.5 text-left hover:bg-background sm:p-3", active && "pb-2 sm:pb-2")}>
          <span className="min-w-0 flex-1">
            <span className="flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-muted-foreground">
              <span className="text-sm font-semibold text-foreground">Round {round.n}</span>
              {pending ? <span className="rounded-sm bg-warn/10 px-1.5 py-0.5 font-medium text-warn">Decision needed</span>
                : answer ? <span className="flex items-center gap-1 text-ok"><CheckIcon className="size-3.5" />Answered</span>
                : decision ? "Not answered" : "Finding"}
              {!active && <span className="ml-auto flex items-center gap-1">
                {item && <><LayersIcon className="size-3.5" /> Rev {item.rev}</>}
                {count > 0 && <><MessageSquareIcon className="ml-1 size-3.5" /> {count}<span className="sr-only">{count === 1 ? "comment" : "comments"}</span></>}
              </span>}
            </span>
            <span className={cn("mt-1 block break-words", active ? "text-lg leading-snug font-semibold text-balance" : "line-clamp-2")}>
              {title}
            </span>
          </span>
          <ChevronDownIcon className={cn("size-4 shrink-0 text-muted-foreground", active && "rotate-180")} />
        </button>
      </h2>
      <div className={cn("flex-col gap-3 px-3.5 pb-3.5 sm:px-3 sm:pb-3", active ? "flex" : "hidden")}>
        {active && <>
          {decision && round.summary !== title && <p className="text-sm break-words text-muted-foreground">{round.summary}</p>}
          {round.body?.trim() && (
            <details className="text-sm">
              <summary className="cursor-pointer py-1 font-medium text-muted-foreground">Round details</summary>
              <Markdown className="mt-2">{round.body}</Markdown>
            </details>
          )}
          {item && <Thumbnail item={item} show={show} />}
          {!decision && round.ready && <p className="text-sm font-medium text-ok">The agent thinks this is ready to build.</p>}
          {answer && (
            <div className="border-l-2 border-ok pl-3 text-sm">
              <p className="font-semibold">You answered <time className="font-normal text-muted-foreground">{when(answer.at)}</time>
                {answeredOn && <Revision item={answeredOn} show={show} />}
              </p>
              <p className="break-words whitespace-pre-wrap">{[answer.label, answer.words].filter(Boolean).join(" · ")}</p>
              {answer.adjustments && <AdjustmentList adjustments={answer.adjustments} className="mt-1.5" />}
            </div>
          )}
          {decision && !pending && <details className="text-sm">
            <summary className="cursor-pointer py-1 text-muted-foreground">Options considered</summary>
            <Options round={round} />
          </details>}
        </>}
        {(pending || count > 0 || reply) && (
          <div className="flex flex-wrap items-center gap-2">
            {pending && <Decision {...props} />}
            {(count > 0 || reply) && (
              <Button variant="ghost" aria-expanded={discussing} onClick={openReply}
                      className={cn("min-w-0 px-2", pending && "flex-1 sm:flex-none")}>
                <MessageSquareIcon />{count ? `${count} comment${count === 1 ? "" : "s"}` : "Reply"}
                {!pending && <ChevronDownIcon className={cn(discussing && "rotate-180")} />}
              </Button>
            )}
          </div>
        )}
        <div ref={replyBox} hidden={!discussing} id={latest ? "idea-comments" : undefined} className="scroll-mt-14">
          {active && discussing && <Discussion comments={comments} owner={signed.owner.name} previews={previews} show={show} />}
          {reply}
        </div>
      </div>
    </section>
  );
}
