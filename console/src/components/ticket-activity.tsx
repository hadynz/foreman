import * as React from "react";
import { ArrowDownIcon, ReplyIcon } from "lucide-react";
import type { AgentInfo, Session, SessionEvent, SessionState, Turn } from "../lib/api";
import { installed } from "../lib/modules";
import { levels } from "../lib/picks";
import type { TicketActivity } from "../lib/use-ticket";
import { cn, when } from "../lib/utils";
import { coded } from "./code";
import { BuildWaitLine, SessionImage } from "./image";
import { ModelLabel } from "./model-label";
import { RoutingExplanation } from "./routing-explanation";
import type { Signed } from "./shell";
import { Mark, type MarkStatus } from "./status-mark";
import { Badge, type Tone } from "./ui/badge";
import { Button } from "./ui/button";
import { Panel } from "./ui/list";

const states: Record<SessionState, { label: string; tone: Tone }> = {
  queued: { label: "Waiting to start", tone: "secondary" },
  working: { label: "Working", tone: "warning" },
  needs_owner: { label: "Waiting for you", tone: "warning" },
  parked: { label: "Waiting on checks", tone: "secondary" },
  done: { label: "Done", tone: "success" },
  failed: { label: "Failed", tone: "destructive" },
};

/** Keep each tool at its start time as results arrive. IDs are local to a turn in one session. */
function toolRows(events: SessionEvent[]) {
  const rows: SessionEvent[] = [];
  const pending = new Map<string, number>();
  for (const event of events) {
    if (event.type === "tool" && event.turn_id != null && event.tool_id && event.status) {
      const key = event.turn_id + ":" + event.tool_id;
      const index = pending.get(key);
      if (event.status === "started") {
        pending.set(key, rows.length);
      } else if (index !== undefined) {
        const start = rows[index];
        if (start.type === "tool") rows[index] = { ...start, status: event.status };
        pending.delete(key);
        continue;
      }
    }
    rows.push(event);
  }
  return rows;
}

function eventStatus(event: SessionEvent, activeTurn: number | undefined): MarkStatus | null {
  if (event.type === "tool") {
    switch (event.status) {
      case "started": return event.tool_id && event.turn_id === activeTurn ? "Running" : "Unknown";
      case "completed": return null;
      case "failed": return "Failed";
      case "cancelled": return "Cancelled";
      default: return "Unknown";
    }
  }
  if (event.type === "limit") return "Waiting";
  if (event.type === "ended") {
    switch (event.reason) {
      case "completed": return null;
      case "stopped": return "Cancelled";
      case "limit": return "Waiting";
      case "failed":
      case "signed_out": return "Failed";
      default: return "Unknown";
    }
  }
  return null;
}

function did(event: SessionEvent) {
  switch (event.type) {
    case "started":
      return <span className="text-muted-foreground">Started</span>;
    case "tool":
      if (event.status === "failed") return <span className="font-medium">Tool failed: <span className="font-mono">{event.name}</span></span>;
      return <span className="text-muted-foreground">Used <span className="font-mono text-foreground">{event.name}</span></span>;
    case "message":
      return event.text;
    case "limit":
      return event.resets_at ? `Reached a usage limit. It resets at ${when(event.resets_at)}.` : "Reached a usage limit.";
    case "ended":
      return (
        <>
          <span className={cn("font-medium", event.reason === "limit" ? "text-warn" : event.reason !== "completed" && "text-destructive")}>
            Turn ended: {event.reason.replace(/_/g, " ")}
          </span>
          {event.error && <span className="block text-destructive">{coded(event.error)}</span>}
        </>
      );
    default:
      return (event as { type: string }).type;
  }
}

const failureStyle = "bg-destructive/10 text-destructive";

function EventRow({ event, status }: { event: SessionEvent; status: MarkStatus | null }) {
  return (
    <li className={cn("flex gap-2 px-3 py-1", status === "Failed" && failureStyle)}>
      <time dateTime={event.at} className="shrink-0 pt-0.5 font-mono text-xs text-muted-foreground">{when(event.at, true)}</time>
      {status && <Mark status={status} />}
      <div className="min-w-0 break-words whitespace-pre-wrap">{did(event)}</div>
    </li>
  );
}

export function TurnModel({ turn, agents }: { turn: Turn; agents: AgentInfo[] }) {
  const reported = { agent: turn.agent, model: turn.model_seen, level: turn.level_seen };
  const hasReport = Boolean(reported.model || reported.level);
  const agent = agents.find((a) => a.name === turn.agent);
  const missingReasoning = !reported.level && agent && levels(agent, turn.model).length > 0;
  const showRequest = !reported.model || missingReasoning || reported.model !== turn.model || reported.level !== turn.level;
  return (
    <>
        {hasReport && (
          <p className="font-medium">
            Reported <ModelLabel pick={reported} agents={agents} hideModel={!reported.model} hideLevel={!reported.level} />
          </p>
        )}
        {showRequest && (
          <p className={hasReport ? "text-xs text-muted-foreground" : "font-medium"}>
            Requested <ModelLabel pick={turn} agents={agents} showDefaultLevel={Boolean(reported.level)} />
          </p>
        )}
    </>
  );
}

function TurnHeading({ turn, agents }: { turn: Turn; agents: AgentInfo[] }) {
  return (
    <li className="break-words">
      {turn.reply && (
        <p className="flex gap-2 border-t border-border px-3 py-2 whitespace-pre-wrap">
          <ReplyIcon aria-hidden className="mt-0.5 size-4 shrink-0 text-muted-foreground" />
          <span><strong>You replied</strong> · {turn.reply}</span>
        </p>
      )}
      <div className="bg-muted/50 px-3 py-2">
        <p className="mb-0.5 text-xs text-muted-foreground">
          Turn {turn.n} · <time dateTime={turn.started_at}>{when(turn.started_at)}</time>
        </p>
        <TurnModel turn={turn} agents={agents} />
        {turn.routing && <RoutingExplanation routing={turn.routing} agents={agents} />}
      </div>
    </li>
  );
}

function SessionRows({ session, activity, signed, number }: {
  session: Session; activity?: TicketActivity[number]; signed: Signed; number: number;
}) {
  const { agents, modules } = signed.meta;
  const { label, tone } = states[session.state];
  const waiting = session.job_wait_since || session.build_wait_since;
  const events = toolRows(activity?.events ?? []);
  const turns = activity?.turns ?? session.turns ?? [];
  const running = session.state === "working" && !waiting;
  const latest = turns.at(-1);
  const activeTurn = running && latest && !latest.ended_at && !latest.end_reason &&
    !events.some((event) => event.turn_id === latest.id && event.type === "ended") ? latest.id : undefined;
  // Events and turns are both oldest first. Keep legacy events without turn IDs in the log,
  // and show the header even if a turn hasn't emitted its first event yet.
  const rows: React.ReactNode[] = [];
  let index = 0;
  function appendEvent() {
    const event = events[index++];
    rows.push(<EventRow key={event.id} event={event} status={eventStatus(event, activeTurn)} />);
  }
  for (const turn of turns) {
    while (index < events.length && (events[index].turn_id ?? 0) < turn.id) appendEvent();
    rows.push(<TurnHeading key={"turn" + turn.id} turn={turn} agents={agents} />);
    while (index < events.length && events[index].turn_id === turn.id) appendEvent();
    if (turn !== turns.at(-1) && (turn.end_reason === "needs_owner" || turn.end_reason === "parked")) {
      rows.push(
        <li key={"wait" + turn.id} className="flex gap-2 px-3 py-1 text-muted-foreground">
          <Mark status="Waiting" />{turn.end_reason === "needs_owner" ? "Waited for your reply" : "Waited for checks"}
        </li>,
      );
    }
  }
  while (index < events.length) appendEvent();
  const failure = session.state === "failed" && session.end_reason;
  return (
    <>
      <li className="space-y-1 border-t border-border px-3 py-2 first:border-t-0">
        <div className="flex items-center justify-between gap-3">
          <p className="min-w-0 font-medium break-words">
            Session {number}{!turns.length && <> · <ModelLabel pick={session} agents={agents} /></>}
          </p>
          <Badge variant={waiting ? "warning" : tone}>{waiting ? "Waiting" : label}</Badge>
        </div>
        {modules.machines && installed.map(({ name, WaitLine }) => WaitLine &&
          <WaitLine key={name} since={session.job_wait_since} className="text-sm break-words text-warn" />)}
        <BuildWaitLine since={session.build_wait_since} explain />
        <SessionImage session={session} />
      </li>
      {rows}
      {running && (!events.length || (activeTurn && events.at(-1)?.turn_id !== activeTurn)) && (
        <li className="flex gap-2 px-3 py-2 text-muted-foreground"><Mark status="Running" />Starting…</li>
      )}
      {failure && !events.some((event) => event.type === "ended" && event.error === failure) && (
        <li className={cn("flex gap-2 px-3 py-2 break-words", failureStyle)}><Mark status="Failed" /><span>{coded(failure)}</span></li>
      )}
      {(session.state === "needs_owner" || session.state === "parked" || session.state === "queued") && (
        <li className="flex gap-2 px-3 py-2 text-warn"><Mark status="Waiting" />{label}</li>
      )}
    </>
  );
}

export function TicketActivityPanel({ signed, sessions, activity }: {
  signed: Signed; sessions: Session[]; activity: TicketActivity;
}) {
  const list = React.useRef<HTMLOListElement>(null);
  const [follow, setFollow] = React.useState(true);
  React.useLayoutEffect(() => {
    const el = list.current;
    if (el && follow) el.scrollTop = el.scrollHeight;
  }, [follow, activity, sessions]);
  return (
    <Panel className="relative overflow-hidden">
      <ol ref={list} role="list" aria-label="Activity" tabIndex={0}
          className="max-h-[min(60dvh,36rem)] overflow-y-auto pb-1 text-sm outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-inset"
          onScroll={(e) => {
            const el = e.currentTarget;
            setFollow(el.scrollHeight - el.scrollTop - el.clientHeight < 4);
          }}>
        {sessions.map((session, index) => (
          <SessionRows key={session.id} number={index + 1} session={session} activity={activity[session.id]} signed={signed} />
        ))}
      </ol>
      {!follow && (
        <Button size="sm" variant="outline" className="absolute right-3 bottom-2 rounded-full shadow-md"
                onClick={() => { list.current?.focus({ preventScroll: true }); setFollow(true); }}>
          <ArrowDownIcon aria-hidden />Jump to latest
        </Button>
      )}
    </Panel>
  );
}
