/* Agents: the sessions working now, the ones before, and the accounts they work with. Each session says what it ran
   with: the agent, and its model and reasoning level when known, and whether it waits for a connected machine.
   Working now keeps itself fresh. */
import { api, type SessionRow, type SessionState } from "../lib/api";
import { ticketEnabled } from "../lib/modules";
import { Link } from "../lib/router";
import { pickSays } from "../lib/picks";
import { useLoaded } from "../lib/use-loaded";
import { when } from "../lib/utils";
import { ProviderAccountRow } from "../components/account-limits";
import { Loaded } from "../components/loaded";
import { ModelLabel } from "../components/model-label";
import { SETUP_PROVIDERS } from "../components/setup-pages";
import { Shell, type Signed } from "../components/shell";
import { type Tone } from "../components/ui/badge";
import { dotted, List, ListRow, SectionHeader, StateWord, When } from "../components/ui/list";

const STATES: Record<SessionState, { label: string; tone: Tone }> = {
  queued: { label: "Waiting to start", tone: "secondary" },
  working: { label: "Working", tone: "default" },
  needs_owner: { label: "Waiting for you", tone: "warning" },
  parked: { label: "Waiting on checks", tone: "secondary" },
  done: { label: "Done", tone: "success" },
  failed: { label: "Failed", tone: "destructive" },
};

const readLive = () => api.sessions(true);
const readAll = () => api.sessions(false);

export function Agents({ signed }: { signed: Signed }) {
  const live = useLoaded(readLive, signed.onSignedOut, ["sessions"]);
  const all = useLoaded(readAll, signed.onSignedOut, ["sessions"]);
  const accounts = useLoaded(api.accounts, signed.onSignedOut, ["accounts"]);
  const liveIds = new Set((live.data?.sessions ?? []).map((s) => s.id));
  const earlier = all.data?.sessions.filter((s) => !liveIds.has(s.id));
  return (
    <Shell title="Agents" signed={signed}>
      <section>
        <SectionHeader title="Working now" count={live.data?.sessions.length} />
        <Loaded from={live}>
          {({ sessions }) => sessions.length === 0 ? (
            <p className="text-sm text-muted-foreground">No agent is working.</p>
          ) : (
            <Sessions sessions={sessions} label="Working now" signed={signed} />
          )}
        </Loaded>
      </section>
      <section className="mt-5">
        <SectionHeader title="Earlier" count={earlier?.length} />
        <Loaded from={all}>
          {() => !earlier || earlier.length === 0 ? <p className="text-sm text-muted-foreground">Nothing earlier.</p>
            : <Sessions sessions={earlier} label="Earlier" ended signed={signed} />}
        </Loaded>
      </section>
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
function Sessions({ sessions, label, ended, signed }: { sessions: SessionRow[]; label: string; ended?: boolean; signed: Signed }) {
  return (
    <List label={label}>
      {sessions.map((s) => {
        const { label: state, tone } = STATES[s.state] ?? { label: s.state, tone: "secondary" as Tone };
        const at = ended ? (s.ended_at ?? s.started_at) : s.started_at;
        const ran = <ModelLabel pick={s} agents={signed.meta.agents} agentLabel={s.agent_label} />;
        const waits = ended ? null
          : signed.meta.modules.machines && s.job_wait_since ? `waiting for a machine since ${when(s.job_wait_since)}`
          : s.build_wait_since ? `building this repository's image since ${when(s.build_wait_since)}` : null;
        const reason = ended ? s.end_reason : null;
        return (
          <ListRow key={s.id} tone={tone} hollow={s.state === "queued"} mark={s.ticket_key} title={s.ticket_title}
                   open={ticketEnabled(signed.meta.modules, s.ticket_kind) ? { to: `/tickets/${s.ticket_id}` } : undefined}
                   sub={dotted(ran, s.account_label, waits && <span className="text-warn">{waits}</span>, reason)}
                   hint={[s.ticket_title, pickSays(s, signed.meta.agents, s.agent_label), s.account_label, waits, reason].filter(Boolean).join(" · ")}
                   project={s.project ?? (s.ticket_kind === "idea" ? "Idea" : s.ticket_kind === "review" ? "Run review" : "")}
                   ageClass="sm:w-28"
                   age={at ? <><span className="sr-only">{ended ? "ended" : "since"} </span><When at={at} /></> : null}
                   endClass="sm:w-32" end={<StateWord tone={tone}>{state}</StateWord>} />
        );
      })}
    </List>
  );
}
