/* Each implementation ticket counts once, under its first route. Only the Engine selects the matching tickets:
   a group key can contain any model name, and two groups may have the same display name. */
import * as React from "react";
import { ArrowLeftIcon, ChevronRightIcon } from "lucide-react";
import { api, type AgentInfo, type RoutingAnswer, type RoutingGroup, type RoutingItem, type RoutingStats } from "../lib/api";
import { Link, navigate, useLocation } from "../lib/router";
import { useLoaded } from "../lib/use-loaded";
import { cn, lasted } from "../lib/utils";
import { Loaded } from "../components/loaded";
import { ModelLabel } from "../components/model-label";
import { ProviderIcon } from "../components/provider-icon";
import { Shell, type Signed } from "../components/shell";
import { ticketStateSays } from "../components/ticket-state";
import { Button } from "../components/ui/button";
import { dotted, Empty, List, ListBox, ListMore, ListRow, Rows, SectionHeader, StateWord, When } from "../components/ui/list";
import { SearchSelect } from "../components/ui/search-select";
import { Segmented, SegmentedItem } from "../components/ui/segmented";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "../components/ui/select";

const GROUPS = { difficulty: "Difficulty", provider: "Provider", model: "Model" };
const SUMMARY = { all: "Tickets started", done: "Done", retried: "Retried", tokens: "Tokens used" };
const DECISIONS = [
  { key: "assessed", name: "Automatic assessments", hint: "Foreman assessed the difficulty before work began." },
  { key: "overridden", name: "Owner overrides", hint: "You changed the assessed difficulty or chose an exact model." },
  { key: "fallback", name: "Provider fallbacks", hint: "The first provider was ineligible, so another ran." },
  { key: "workflow", name: "Workflow defaults", hint: "The workflow chose the route without an assessment." },
] as const;

type Scope = { days: string; project_id?: string; by: keyof typeof GROUPS };

function query(scope: Scope, filter?: string, page = 1) {
  const params = new URLSearchParams({ days: scope.days, by: scope.by });
  if (scope.project_id) params.set("project_id", scope.project_id);
  if (filter) params.set("filter", filter);
  if (filter && page > 1) params.set("page", String(page));
  return params.toString();
}

const address = (scope: Scope, filter?: string, page?: number) => "/routing?" + query(scope, filter, page);

export function RoutingReport({ signed }: { signed: Signed }) {
  const { search } = useLocation();
  const days = search.get("days");
  const by = search.get("by");
  const project = search.get("project_id") ?? "";
  const scope: Scope = {
    days: days === "7" || days === "90" ? days : "30",
    by: by === "provider" || by === "model" ? by : "difficulty",
    ...(/^[1-9]\d*$/.test(project) && { project_id: project }),
  };
  const filter = search.get("filter") || undefined;
  const page = Number(search.get("page"));
  const asked = query(scope, filter, Number.isSafeInteger(page) ? page : 1);
  const projects = useLoaded(api.projects, signed.onSignedOut, ["projects"]);
  const named = projects.data?.projects ?? [];
  const read = React.useCallback(async () => ({ asked, report: await api.routingReport(asked) }), [asked]);
  const result = useLoaded(read, signed.onSignedOut);
  const current = result.data?.asked === asked ? result.data.report : null;
  const change = (patch: Partial<Scope>) => navigate(address({ ...scope, ...patch }, filter), true);

  return (
    <Shell title="Routing report" signed={signed}>
      {filter && (
        <Link to={address(scope)} className="mb-3 inline-flex items-center gap-1 text-sm text-primary hover:underline">
          <ArrowLeftIcon aria-hidden className="size-4" />Back to report
        </Link>
      )}
      <p className="text-sm text-muted-foreground">
        Implementation tickets grouped by their first route. Outcomes include all later turns.
      </p>
      <div className="my-3 flex flex-wrap items-center gap-2">
        <Select value={scope.days} onValueChange={(days) => change({ days })}>
          <SelectTrigger size="chip" aria-label="Period"><SelectValue /></SelectTrigger>
          <SelectContent>
            {["7", "30", "90"].map((days) => <SelectItem key={days} value={days}>Last {days} days</SelectItem>)}
          </SelectContent>
        </Select>
        <SearchSelect size="chip" title="Project" search="Search projects" value={scope.project_id ?? "all"}
                      onChange={(value) => change({ project_id: value === "all" ? undefined : value })}
                      options={[{ value: "all", label: "All projects" }, ...named.map((p) => ({ value: String(p.id), label: p.name }))]} />
        {current && <span className="text-xs text-muted-foreground">{current.from} – {current.to} · {current.timezone}</span>}
      </div>
      <Loaded from={{ ...result, data: current }}>
        {(report) => filter
          ? <Matches report={report} scope={scope} filter={filter} agents={signed.meta.agents} />
          : <Summary total={report.total} scope={scope} />}
      </Loaded>
      {!filter && (
        <section className="mt-5">
          <SectionHeader title="Ticket outcomes">
            <Segmented aria-label="Group by" value={scope.by} onValueChange={(by) => change({ by: by as Scope["by"] })}
                       className="sm:ml-auto">
              {Object.entries(GROUPS).map(([value, label]) => <SegmentedItem key={value} value={value}>{label}</SegmentedItem>)}
            </Segmented>
          </SectionHeader>
          {current && (
            <>
              {!current.total.tickets && <Empty title="No implementation tickets started in this period." />}
              {current.groups.length > 0 && <Outcomes scope={scope} groups={current.groups} agents={signed.meta.agents} />}
              <Decisions report={current} scope={scope} />
            </>
          )}
        </section>
      )}
    </Shell>
  );
}

const row = "hover:bg-accent/50 outline-none focus-visible:ring-[3px] focus-visible:ring-ring/50 focus-visible:ring-inset";
const done = ({ done, tickets }: RoutingStats) => tickets ? Math.round(done / tickets * 100) + "%" : "—";
const compact = new Intl.NumberFormat(undefined, { notation: "compact", maximumFractionDigits: 1 });
const duration = (seconds: number | null) => seconds === null ? "—" : lasted(Math.round(seconds));

function Summary({ total, scope }: { total: RoutingStats; scope: Scope }) {
  const { tickets, tokens } = total;
  const stats = [
    { key: "all", value: tickets.toLocaleString(), hint: null },
    { key: "done", value: done(total), hint: tickets ? `${total.done} of ${tickets}` : null },
    { key: "retried", value: total.retried.toLocaleString(), hint: "After failed checks" },
    { key: "tokens", value: tokens === null ? "—" : compact.format(tokens),
      hint: tokens === null ? "Unavailable" : total.missing_usage ? `Partial · ${total.missing_usage} incomplete` : null },
  ] as const;
  return (
    <div className="grid grid-cols-2 overflow-hidden rounded-md border border-border sm:grid-cols-4">
      {stats.map(({ key, value, hint }) => (
        <Link key={key} to={address(scope, key)}
              className={cn(row, "min-w-0 border-border px-3 py-2 odd:border-r max-sm:nth-[-n+2]:border-b sm:not-last:border-r")}>
          <span className="block text-sm text-muted-foreground">{SUMMARY[key]}</span>
          <span className="flex flex-wrap items-baseline gap-x-2 tabular-nums">
            <span className="text-xl font-semibold">{value}</span>
            {hint && <span className="text-xs text-muted-foreground">{hint}</span>}
          </span>
        </Link>
      ))}
    </div>
  );
}

function FirstModel({ route, agents }: { route: RoutingGroup | RoutingItem; agents: AgentInfo[] }) {
  if (!route.pick) return <>Unknown</>;
  const requested = route.model_requested && route.level_requested ? "Model and reasoning requested"
    : route.model_requested ? "Model requested" : route.level_requested ? "Reasoning requested" : null;
  return (
    <span className="inline-block max-w-full align-middle">
      <ModelLabel pick={route.pick} agents={agents} className="flex-wrap" />
      {requested && <span className="block text-xs font-normal text-muted-foreground">{requested}</span>}
    </span>
  );
}

function GroupName({ group, by, agents }: { group: RoutingGroup; by: Scope["by"]; agents: AgentInfo[] }) {
  if (by === "model") return <FirstModel route={group} agents={agents} />;
  return (
    <span className="inline-flex max-w-full items-center gap-1.5 wrap-anywhere">
      {by === "provider" && group.pick && <ProviderIcon name={group.pick.agent} />}{group.label}
    </span>
  );
}

const columns = "grid grid-cols-[minmax(0,1fr)_minmax(3.5rem,0.8fr)_3rem_3.5rem_1rem] items-center gap-1.5 px-2 text-right text-sm sm:grid-cols-[minmax(0,1.5fr)_minmax(5rem,2fr)_3.5rem_4rem_5.5rem_5rem_1rem] sm:gap-3 sm:px-3";

function Outcomes({ scope, groups, agents }: { scope: Scope; groups: RoutingGroup[]; agents: AgentInfo[] }) {
  const max = Math.max(1, ...groups.map((group) => group.tickets));
  return (
    <ListBox>
      <div aria-hidden className={cn(columns, "bg-background py-1.5 text-xs text-muted-foreground")}>
        <span className="text-left">{GROUPS[scope.by]}</span><span>Tickets</span><span>Done</span><span>Retried</span>
        <span className="hidden sm:block">Median work</span><span className="hidden sm:block">Tokens</span>
      </div>
      <Rows label="Ticket outcomes">
        {groups.map((group) => (
          <li key={group.key}>
            <Link to={address(scope, group.key)} className={cn(columns, row, "min-h-11 py-2 tabular-nums sm:min-h-9")}>
              <span className="min-w-0 text-left font-medium"><GroupName group={group} by={scope.by} agents={agents} /></span>
              <span className="flex items-center justify-end gap-1.5">
                <span aria-hidden className="h-1.5 flex-1 rounded-full bg-muted">
                  <span className="block h-full rounded-full bg-primary" style={{ width: group.tickets / max * 100 + "%" }} />
                </span>
                <span className="min-w-4">{group.tickets}<span className="sr-only"> tickets</span></span>
              </span>
              <span>{done(group)}<span className="sr-only"> done</span></span>
              <span>{group.retried}<span className="sr-only"> retried</span></span>
              <span className="hidden sm:block">
                {duration(group.median_seconds)}<span className="sr-only"> median work</span>
                {group.incomplete_time > 0 && <span className="block text-xs text-muted-foreground">Incomplete</span>}
              </span>
              <span className="hidden sm:block" title={group.tokens?.toLocaleString()}>
                {group.tokens === null ? "—" : compact.format(group.tokens)}<span className="sr-only"> tokens</span>
                {group.tokens !== null && group.missing_usage > 0 && <span className="block text-xs text-muted-foreground">Partial</span>}
              </span>
              <ChevronRightIcon aria-hidden className="size-4 text-muted-foreground" />
            </Link>
          </li>
        ))}
      </Rows>
    </ListBox>
  );
}

function Decisions({ report, scope }: { report: RoutingAnswer; scope: Scope }) {
  const total = report.total.tickets;
  return (
    <section className="mt-5">
      <SectionHeader title="Routing decisions">
        <span className="text-sm text-muted-foreground">A ticket can count in more than one row.</span>
      </SectionHeader>
      <List label="Routing decisions">
        {DECISIONS.map(({ key, name, hint }) => {
          const { known, count } = report.decisions[key];
          return (
            <ListRow key={key} dot={false} to={address(scope, key)} title={name} sub={hint} wrap
                     endClass="sm:w-48" end={<>
                       <span className="text-xs text-muted-foreground">{known ? `Known for ${known} of ${total}` : "Unavailable"}</span>
                       <span className="min-w-6 text-right font-medium tabular-nums">{known ? count : "—"}</span>
                       <ChevronRightIcon aria-hidden className="size-4 text-muted-foreground" />
                     </>} />
          );
        })}
      </List>
    </section>
  );
}

function Matches({ report, scope, filter, agents }: {
  report: RoutingAnswer; scope: Scope; filter: string; agents: AgentInfo[];
}) {
  const { matches, page, page_size, items } = report;
  const group = report.groups.find((group) => group.key === filter);
  const decision = DECISIONS.find(({ key }) => key === filter);
  const coverage = decision && report.decisions[decision.key];
  const unavailable = coverage?.known === 0 && report.total.tickets > 0;
  const label = group ? <GroupName group={group} by={scope.by} agents={agents} />
    : decision?.name ?? Object.entries(SUMMARY).find(([key]) => key === filter)?.[1];
  const pages = Math.ceil(matches / page_size);
  return (
    <>
      <SectionHeader title={label ?? "Matching tickets"} count={unavailable ? undefined : matches} of="tickets">
        {coverage && !unavailable && (
          <span className="text-sm text-muted-foreground">Known for {coverage.known} of {report.total.tickets} tickets.</span>
        )}
      </SectionHeader>
      {unavailable ? <Empty title="Decision history unavailable for these tickets." /> : <ListBox>
        {!items.length ? <p className="p-4 text-sm text-muted-foreground">No matching tickets.</p> : (
          <Rows label="Matching tickets" ordered>
            {items.map((item) => {
              const state = ticketStateSays(item.state);
              const assessed = item.assessed_difficulty;
              return (
                <ListRow key={item.id} to={`/tickets/${item.id}`} tone={state.tone} hollow={state.hollow} mark={item.key}
                         title={item.title} wrap stacked
                         sub={dotted(item.project, <>Started <When at={item.started_at} /></>,
                           assessed && assessed !== item.difficulty ? <>Assessed {assessed} → {item.difficulty}</> : item.difficulty,
                           item.pick && <FirstModel route={item} agents={agents} />, item.retried ? "Retried" : "No retries",
                           <>{duration(item.working_seconds)} work{item.incomplete_time && " (incomplete)"}</>,
                           item.tokens === null ? "Tokens unavailable" : <>{item.tokens.toLocaleString()} tokens{item.partial_usage && " (partial)"}</>)}
                         end={<><StateWord tone={state.tone}>{state.label}</StateWord>
                           <ChevronRightIcon aria-hidden className="size-4 text-muted-foreground" /></>} />
              );
            })}
          </Rows>
        )}
        {(pages > 1 || page > 1) && (
          <ListMore>
            <span>Page {page} of {pages}</span>
            <span className="flex gap-2">
              {page > 1 && <Button asChild size="sm" variant="outline"><Link to={address(scope, filter, page - 1)}>Previous</Link></Button>}
              {page < pages && <Button asChild size="sm" variant="outline"><Link to={address(scope, filter, page + 1)}>Next</Link></Button>}
            </span>
          </ListMore>
        )}
      </ListBox>}
    </>
  );
}
