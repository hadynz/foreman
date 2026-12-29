/* Agents: the sessions working now, the ones before, and the accounts they work with. Each session says what it ran
   with: the agent, and its model and reasoning level when known, and whether it waits for a connected machine.
   Working now keeps itself fresh. */
import {
  CircleCheckIcon, CircleDashedIcon, CircleXIcon, ClockIcon, MessageCircleQuestionMarkIcon, type LucideIcon,
} from "lucide-react";
import { api, ticketPath, type SessionRow, type SessionState } from "../lib/api";
import { ticketEnabled } from "../lib/modules";
import { Link } from "../lib/router";
import { useLoaded } from "../lib/use-loaded";
import { when } from "../lib/utils";
import { ProviderAccountRow } from "../components/account-limits";
import { Loaded } from "../components/loaded";
import { ModelLabel } from "../components/model-label";
import { SETUP_PROVIDERS } from "../components/setup-pages";
import { Shell, type Signed } from "../components/shell";
import { type Tone } from "../components/ui/badge";
import { CountPill, List, ListGroup, Rows, SectionHeader } from "../components/ui/list";
import { FilterBar, NoMatches, useListFilters } from "../components/work-list";
import { StatusTag, WorkItem } from "../components/work-row";

const STATES: Record<SessionState, { label: string; tone: Tone; icon: LucideIcon }> = {
  queued: { icon: CircleDashedIcon, label: "Waiting to start", tone: "secondary" },
  working: { icon: ClockIcon, label: "Working", tone: "default" },
  needs_owner: { icon: MessageCircleQuestionMarkIcon, label: "Waiting for you", tone: "warning" },
  parked: { icon: ClockIcon, label: "Waiting on checks", tone: "secondary" },
  done: { icon: CircleCheckIcon, label: "Done", tone: "success" },
  failed: { icon: CircleXIcon, label: "Failed", tone: "destructive" },
};

const stateOf = (s: SessionRow) => STATES[s.state] ?? { icon: CircleDashedIcon, label: s.state, tone: "secondary" };

const readLive = () => api.sessions(true);
const readAll = () => api.sessions(false);

export function Agents({ signed }: { signed: Signed }) {
  const live = useLoaded(readLive, signed.onSignedOut, ["sessions"]);
  const all = useLoaded(readAll, signed.onSignedOut, ["sessions"]);
  const accounts = useLoaded(api.accounts, signed.onSignedOut, ["accounts"]);
  const current = live.data?.sessions ?? [];
  const liveIds = new Set(current.map((s) => s.id));
  // The two reads refresh independently. Never show a still-running session as an earlier one.
  const earlier = (all.data?.sessions ?? []).filter((s) => !liveIds.has(s.id) && (s.state === "done" || s.state === "failed"));
  const list = useListFilters([...current, ...earlier], {
    noun: "session", status: (s) => stateOf(s).label,
    projectId: (s) => s.project ? "project:" + s.project : "none", projectName: (s) => s.project ?? "No project",
  });
  const ready = live.data && all.data;
  const { filtering } = list;
  return (
    <Shell title="Agents" signed={signed} views={ready && <CountPill>{list.visible.length}</CountPill>}>
      {(list.rows.length > 0 || filtering) && <FilterBar list={list} flush />}
      {ready && filtering && !list.visible.length && <NoMatches list={list} />}
      <Loaded from={live}>
        {() => <Sessions sessions={list.visible.filter((s) => liveIds.has(s.id))} filtering={filtering} signed={signed} />}
      </Loaded>
      <Loaded from={all}>
        {() => <Sessions sessions={list.visible.filter((s) => !liveIds.has(s.id))} filtering={filtering} ended signed={signed} />}
      </Loaded>
      <section className="mt-5">
        <SectionHeader title="Provider accounts" count={accounts.data?.accounts.length}>
          <Link to={SETUP_PROVIDERS} className="ml-auto text-sm text-primary underline">Manage in Providers</Link>
        </SectionHeader>
        <Loaded from={accounts}>
          {({ accounts }) => accounts.length === 0 ? (
            <p className="text-sm text-muted-foreground">No accounts yet.</p>
          ) : (
            <List label="Provider accounts">
              {accounts.map((account) => <ProviderAccountRow key={account.id} account={account} />)}
            </List>
          )}
        </Loaded>
      </section>
    </Shell>
  );
}

/** Sessions as rows: the ticket, what the session ran with and on which account, its project, when, and how it
    stands. An idea and a run review belong to no project, so their rows say what they are. A row opens its ticket. */
function Sessions({ sessions, ended, filtering, signed }: {
  sessions: SessionRow[]; ended?: boolean; filtering: boolean; signed: Signed;
}) {
  if (!sessions.length && filtering) return null;
  const label = ended ? "Earlier" : "Working now";
  return (
    <section className="-mx-4 border-b border-border sm:mx-0 sm:border-x sm:first-of-type:border-t">
      <ListGroup title={label} level={2} count={sessions.length} of="sessions" className="border-b border-border px-4 sm:px-3" />
      {!sessions.length ? (
        <p className="px-4 py-3 text-sm text-muted-foreground sm:px-3">{ended ? "Nothing earlier." : "No agent is working."}</p>
      ) : (
        <Rows label={label}>
          {sessions.map((s) => {
            const at = ended ? (s.ended_at ?? s.started_at) : s.started_at;
            const waits = ended ? null
              : signed.meta.modules.machines && s.job_wait_since ? `Waiting for a machine since ${when(s.job_wait_since)}`
              : s.build_wait_since ? `Building this repository's image since ${when(s.build_wait_since)}` : null;
            const project = s.project ?? (s.ticket_kind === "idea" ? "Idea" : s.ticket_kind === "review" ? "Run review" : "No project");
            return (
              <WorkItem key={s.id} title={s.ticket_title} identity={`${project} · ${s.ticket_key}`}
                        to={ticketEnabled(signed.meta.modules, s.ticket_kind) ? ticketPath(s.ticket_kind, s.ticket_id) : undefined}
                        at={at} says={ended && s.ended_at ? "Ended" : "Started"}
                        note={ended ? s.end_reason : waits && <span className="text-warn">{waits}</span>}>
                <StatusTag {...stateOf(s)} />
                <ModelLabel pick={s} agents={signed.meta.agents} agentLabel={s.agent_label} />
                <span className="min-w-0 wrap-anywhere">· {s.account_label}</span>
              </WorkItem>
            );
          })}
        </Rows>
      )}
    </section>
  );
}
