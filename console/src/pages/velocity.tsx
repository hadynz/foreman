import * as React from "react";
import {
  ArrowLeftIcon, BotIcon, ChevronLeftIcon, ChevronRightIcon, ClockIcon, FolderIcon, GitMergeIcon,
  TrendingDownIcon, TrendingUpIcon,
} from "lucide-react";
import { api, ticketPath, type VelocityReport } from "../lib/api";
import { ticketEnabled } from "../lib/modules";
import { Link, navigate, useLocation } from "../lib/router";
import { useLoaded } from "../lib/use-loaded";
import { cn } from "../lib/utils";
import { Loaded } from "../components/loaded";
import { Shell, type Signed } from "../components/shell";
import { Button } from "../components/ui/button";
import { ListBox, SectionHeader } from "../components/ui/list";
import { SearchSelect } from "../components/ui/search-select";

const periods = { day: "Day", week: "Week", month: "Month", year: "Year" };
type Period = keyof typeof periods;
type Scope = { period: Period; day: string; project: string; work: boolean };
type View = { report: VelocityReport; scope: Scope };
const focus = "outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-ring";
const row = cn(focus, "flex min-h-12 items-center gap-3 px-3 py-2.5 text-sm hover:bg-accent/50 sm:min-h-10");

function query({ period, day, project }: Scope) {
  const params = new URLSearchParams({ period });
  if (day) params.set("day", day);
  if (project) params.set("project_id", project);
  return params.toString();
}
function address(scope: Scope, patch: Partial<Scope>) {
  const next = { ...scope, ...patch };
  return "/velocity?" + query(next) + (next.work ? "&metric=work" : "");
}

// These are calendar dates already chosen by the Engine. Never shift them to this device's zone.
const date = (day: string) => new Date(day + "T00:00:00Z");
const format = (day: string, options: Intl.DateTimeFormatOptions) =>
  date(day).toLocaleDateString(undefined, { ...options, timeZone: "UTC" });
const full = (day: string) => format(day, { day: "numeric", month: "short", year: "numeric" });

function heading({ scope: { period }, report: { start, buckets } }: View) {
  if (period === "year") return start.slice(0, 4);
  if (period === "month") return format(start, { month: "long", year: "numeric" });
  if (period === "day") return format(start, { weekday: "short", day: "numeric", month: "short", year: "numeric" });
  return new Intl.DateTimeFormat(undefined, { day: "numeric", month: "short", year: "numeric", timeZone: "UTC" })
    .formatRange(date(start), date(buckets.at(-1)!.date));
}

function duration(seconds: number) {
  if (seconds < 60) return Math.round(seconds) + "s";
  const minutes = Math.round(seconds / 60);
  return minutes < 60 ? minutes + "m" : Math.floor(minutes / 60) + "h " + (minutes % 60) + "m";
}
function compact(seconds: number) {
  if (!seconds) return "0";
  if (seconds < 60) return "<1m";
  const minutes = Math.round(seconds / 60);
  return Math.floor(minutes / 60) + ":" + String(minutes % 60).padStart(2, "0");
}
const plural = (n: number, word: string) => n + " " + word + (n === 1 ? "" : "s");

export function Velocity({ signed }: { signed: Signed }) {
  const { search } = useLocation();
  const asked = search.get("period") ?? "";
  const id = search.get("project_id") ?? "";
  const scope: Scope = {
    period: Object.hasOwn(periods, asked) ? asked as Period : "week",
    day: search.get("day") ?? "", work: search.get("metric") === "work",
    project: /^[1-9]\d*$/.test(id) ? id : "",
  };
  const key = query(scope);
  const read = React.useCallback(async () => ({ key, report: await api.velocity(key) }), [key]);
  const result = useLoaded(read, signed.onSignedOut, ["overview", "tickets", "settings", "projects"]);
  const named = result.data?.report.projects ?? [];
  const picker = (
    <SearchSelect size="chip" title="Project" search="Search projects" className="h-9 max-w-[48%] sm:max-w-56"
                  options={[{ value: "all", label: "All projects" }, ...named.map(p => ({ value: String(p.id), label: p.name }))]}
                  value={scope.project || "all"} onChange={value => navigate(address(scope, { project: value === "all" ? "" : value }))} />
  );
  return (
    <Shell signed={signed} title="Velocity" action={picker}>
      <div className="mx-auto max-w-212">
        <nav aria-label="Period" className="mx-auto flex gap-1 rounded-lg bg-muted p-1 sm:max-w-80 sm:p-0.5">
          {Object.entries(periods).map(([period, label]) => (
            <Link key={period} to={address(scope, { period: period as Period })} aria-current={scope.period === period ? "page" : undefined}
                  className={cn(focus, "flex-1 rounded-sm py-2 text-center text-sm font-medium text-muted-foreground sm:py-1",
                    "hover:text-foreground aria-[current]:bg-card aria-[current]:font-semibold aria-[current]:text-foreground aria-[current]:shadow-sm")}>
              {label}
            </Link>
          ))}
        </nav>
        <Loaded from={{ ...result, data: result.data?.key === key ? result.data.report : null }}>
          {report => (
            <>
              <PeriodNav report={report} scope={scope} />
              <Summary report={report} scope={scope} />
              {scope.work ? <AgentWork report={report} scope={scope} signed={signed} />
                : scope.period === "day" ? <Changes report={report} scope={scope} />
                : <Projects report={report} scope={scope} />}
              <details className="mt-3 max-w-160 space-y-2 text-sm text-muted-foreground">
                <summary className="cursor-pointer py-2 font-medium">How this is counted</summary>
                <p>Each factory pull request counts once, on the day it merged. Time to merge runs from opening to merging.
                  The median is the middle time. The daily average includes quiet days and today so far.</p>
                <p>A turn is one stretch of agent work. Its time counts on the day it started, excluding waits for connected
                  machines. Parallel work adds up, so a day can show more than 24 hours. Each ticket counts once in the total,
                  even if several agents worked on it.</p>
                <p>Current periods compare merges and turns started through the same local time in the previous period.
                  If that period was shorter, the comparison uses its full length.</p>
              </details>
            </>
          )}
        </Loaded>
      </div>
    </Shell>
  );
}

function PeriodNav({ report, scope }: View) {
  const { period } = scope;
  const label = period === "day" ? "Today" : "This " + period;
  return (
    <div className="my-2 text-center">
      <div className="flex items-center justify-between sm:justify-center sm:gap-4">
        <Button asChild variant="ghost" size="icon">
          <Link aria-label={"Previous " + period} to={address(scope, { day: report.previous })}><ChevronLeftIcon aria-hidden /></Link>
        </Button>
        <h2 className="text-base font-semibold sm:min-w-44">{heading({ scope, report })}</h2>
        <Button variant="ghost" size="icon" aria-label={"Next " + period} disabled={report.current}
                onClick={() => navigate(address(scope, { day: report.next }))}><ChevronRightIcon aria-hidden /></Button>
      </div>
      <details className="text-sm text-muted-foreground">
        <summary className="inline-flex cursor-pointer items-center gap-1 py-1">
          <ClockIcon className="size-4" aria-hidden /> Factory time · {report.timezone}
        </summary>
        <p className="mx-auto my-2 max-w-lg rounded-md bg-background p-3">
          <strong className="block text-foreground">{full(report.start)}, 00:00 → {full(report.end)}, 00:00</strong>
          Each day runs from midnight to the next midnight in the time zone set in Settings → General. Weeks start on Monday.
          {report.current && <> This period includes work through {full(report.today)} at {report.as_of}.</>}
        </p>
      </details>
      {!report.current && <Link to={address(scope, { day: "" })} className="inline-flex items-center gap-1 py-1.5 text-sm text-primary hover:underline">
        <ArrowLeftIcon className="size-4" aria-hidden />{label}
      </Link>}
    </div>
  );
}

function Summary({ report, scope }: View) {
  const { work, period } = scope;
  const metric = work ? "seconds" : "merges";
  const diff = report[metric] - report.before[metric];
  const show = (value: number) => work ? duration(value) : value;
  const Trend = diff < 0 ? TrendingDownIcon : TrendingUpIcon;
  const stats = work ? [["Tickets worked on", report.tickets], ["Agent turns", report.turns]]
    : [...(period === "day" ? [] : [["Average per day", report.average.toFixed(1)]]),
       ["Median time to merge", report.median === null ? "—" : duration(report.median)]];
  return (
    <div className="overflow-hidden rounded-lg border border-border">
      <div className="grid grid-cols-2 divide-x divide-border border-b border-border">
        {[false, true].map(isWork => {
          const Icon = isWork ? BotIcon : GitMergeIcon;
          return (
            <Link key={String(isWork)} to={address(scope, { work: isWork })} aria-current={work === isWork || undefined}
                  className={cn(focus, "min-w-0 border-b-3 border-b-transparent p-3 hover:bg-muted/50 sm:px-5",
                    "aria-[current=true]:border-b-action aria-[current=true]:bg-action/10 aria-[current=true]:text-action")}>
              <span className="flex items-center gap-1.5 text-sm font-medium"><Icon aria-hidden className="size-4.5" />
                {isWork ? "Agent time" : "PRs merged"}</span>
              <strong className="mt-1 block text-2xl font-semibold tracking-tight wrap-anywhere sm:text-3xl">
                {isWork ? duration(report.seconds) : report.merges}
              </strong>
            </Link>
          );
        })}
      </div>
      <p className="flex flex-wrap items-center gap-x-1.5 px-3 py-3 text-xs text-muted-foreground sm:px-5 sm:text-sm">
        <strong className={cn("inline-flex items-center gap-1 font-medium text-foreground", !work && diff > 0 && "text-ok")}>
          {diff !== 0 && <Trend className="size-4" aria-hidden />}
          {diff === 0 ? "No change" : <>{show(Math.abs(diff))} {diff > 0 ? "more" : work ? "less" : "fewer"}</>}
        </strong>
        <span>· {show(report.before[metric])} {report.current
          ? (work ? "from turns started by this time " : "by this time ") + (period === "day" ? "yesterday" : "last " + period)
          : "in the previous " + period}</span>
      </p>
      {period !== "day" && <Chart scope={scope} report={report} />}
      <div className="flex divide-x divide-border border-t border-border py-3">
        {stats.map(([name, value]) => <div key={name} className="flex-1 px-3 sm:px-5">
          <span className="block text-xs text-muted-foreground sm:text-sm">{name}</span>
          <strong className="text-xl font-semibold">{value}</strong>
        </div>)}
      </div>
    </div>
  );
}

function Chart({ report, scope }: View) {
  const { period, work } = scope;
  const metric = work ? "seconds" : "merges";
  const peak = Math.max(1, ...report.buckets.map(b => b[metric]));
  const first = (date(report.start).getUTCDay() + 6) % 7;
  const year = period === "year", month = period === "month";
  const grid = year ? "divide-y divide-border" : month ? "grid grid-cols-7 gap-1" : "relative grid grid-cols-7";
  return (
    <div className="mx-2 mb-3 text-center text-xs sm:mx-5 sm:text-sm">
      {(month || (work && !year)) && <p className="mb-3 text-left text-muted-foreground">
        {work ? "Working time in hours and minutes" : "Daily merges"}{month && " · Select a date for details."}
      </p>}
      <div className={grid}>
        {month && Array.from({ length: 7 }, (_, i) =>
          <span key={i} className="text-muted-foreground">{format(report.buckets[(7 - first + i) % 7].date, { weekday: "short" })}</span>)}
        {period === "week" && <div aria-hidden className="pointer-events-none absolute inset-x-0 top-6 bottom-11 grid grid-rows-3 border-b border-border">
          {[1, 2, 3].map(i => <div key={i} className="border-t border-border/70" />)}
        </div>}
        {report.buckets.map(({ date: day, ...counts }, i) => {
          const future = day > report.today;
          const ratio = counts[metric] / peak;
          const value = work ? compact(counts.seconds) : counts.merges;
          const name = format(day, year ? { month: "long" } : { weekday: "short", month: "short", day: "numeric" });
          const link = {
            to: address(scope, { period: year ? "month" : "day", day }),
            "aria-label": name + ", " + (work ? duration(counts.seconds) + " worked" : plural(counts.merges, "merge")),
          };
          if (year) return future ? null : (
            <Link key={day} {...link} className={row}>
              <span className="w-8 text-left">{format(day, { month: "short" })}</span>
              <span className="flex-1"><span className="block h-3.5 rounded-sm bg-action" style={{ width: ratio * 100 + "%" }} /></span>
              <strong className={cn("text-right", work ? "w-20" : "w-10")}>{work ? duration(counts.seconds) : value}</strong>
              <ChevronRightIcon className="size-4 text-muted-foreground" aria-hidden />
            </Link>
          );
          const number = date(day).getUTCDate();
          if (month) {
            const style = { gridColumnStart: i === 0 ? first + 1 : undefined };
            return future ? <span key={day} style={style} className="py-3 text-muted-foreground">{number}</span> : (
              <Link key={day} {...link} className={cn(focus, "flex min-h-12 flex-col items-center justify-center rounded-md hover:ring-2 hover:ring-action",
                ratio >= 0.75 ? "bg-action text-action-foreground" : ratio >= 0.5 ? "bg-action/35" : ratio ? "bg-action/15" : "bg-background")}
                style={style}>
                <span>{number}</span><strong className="text-sm max-[360px]:text-xs">{value}</strong>
              </Link>
            );
          }
          const label = <span className={cn("flex h-11 flex-col justify-end", day === report.today && "font-semibold text-action")}>
            <span>{format(day, { weekday: "short" })}</span>{number}
          </span>;
          return future ? <span key={day} className="self-end text-muted-foreground opacity-60">{label}</span> : (
            <Link key={day} {...link} className={cn(focus, "relative rounded-md hover:bg-action/10")}>
              <span className="flex h-40 flex-col items-center justify-end sm:h-48">
                <strong className="bg-card px-0.5 leading-6">{value}</strong>
                <span className="w-3/5 max-w-12 rounded-t-sm bg-action" style={{ height: ratio * 84 + "%" }} />
              </span>
              {label}
            </Link>
          );
        })}
      </div>
    </div>
  );
}

function Share({ value, total }: { value: number; total: number }) {
  return (
    <span aria-hidden className="ml-auto h-1.5 w-1/3 shrink-0 overflow-hidden rounded-full bg-muted max-[360px]:w-1/5">
      <span className="block h-full rounded-full bg-action" style={{ width: (total ? value / total : 0) * 100 + "%" }} />
    </span>
  );
}

function Projects({ report, scope }: View) {
  if (scope.project) return (
    <Link to={address(scope, { project: "" })} className="mt-3 flex items-center justify-center gap-1 text-sm text-primary">
      <ArrowLeftIcon className="size-4" aria-hidden />All projects
    </Link>
  );
  const rows = [...report.projects].sort((a, b) => b.merges - a.merges);
  if (!rows.length) return null;
  return (
    <section className="mt-4">
      <SectionHeader title="By project"><span className="ml-auto text-xs text-muted-foreground">Pull requests merged</span></SectionHeader>
      <ListBox>
        {rows.map(p => (
          <Link key={p.id} className={row} to={address(scope, { project: String(p.id) })}>
            <FolderIcon aria-hidden className="size-4 shrink-0 text-muted-foreground" />
            <span className="truncate font-medium">{p.name}</span>
            <Share value={p.merges} total={report.merges} /><strong className="min-w-6 text-right">{p.merges}</strong>
            <ChevronRightIcon aria-hidden className="size-4 shrink-0 text-muted-foreground" />
          </Link>
        ))}
      </ListBox>
    </section>
  );
}

function Changes({ report, scope }: View) {
  return (
    <section className="mt-4">
      <SectionHeader title="Merged pull requests">
        <span className="ml-auto text-xs text-muted-foreground">Factory time</span>
      </SectionHeader>
      <ListBox>
        {report.changes.map((c, i) => (
          <Link key={i} to={ticketPath("ship", c.id)} className={row}>
            <GitMergeIcon className="size-4 shrink-0 text-ok" aria-hidden />
            <span className="min-w-0 wrap-anywhere">
              <strong className="font-medium">{c.title}</strong>
              <span className="block text-xs text-muted-foreground">{c.project} {c.number && "· #" + c.number} · {duration(c.seconds)} to merge</span>
            </span>
            <span className="ml-auto text-muted-foreground">{c.time}</span>
          </Link>
        ))}
        {!report.merges && <p className="p-5 text-center text-sm text-muted-foreground">No pull requests merged on this day.
          {!!report.turns && <Link to={address(scope, { work: true })} className="mt-2 block text-primary">See what agents worked on →</Link>}
        </p>}
      </ListBox>
    </section>
  );
}

function AgentWork({ report, signed }: View & { signed: Signed }) {
  return (
    <>
      <section className="mt-4">
        <SectionHeader title="By agent"><span className="ml-auto text-xs text-muted-foreground">Working time</span></SectionHeader>
        <ListBox>
          {report.agents.map(a => (
            <div key={a.name} className="flex items-center gap-2 p-3 text-sm">
              <BotIcon className="size-4 shrink-0 text-muted-foreground" aria-hidden />
              <span className="min-w-0 wrap-anywhere"><strong className="font-medium">{a.name}</strong>
                <span className="block text-xs text-muted-foreground">{plural(a.tickets, "ticket")} · {plural(a.turns, "turn")}</span>
              </span>
              <Share value={a.seconds} total={report.seconds} /><strong className="min-w-16 text-right">{duration(a.seconds)}</strong>
            </div>
          ))}
          {!report.turns && <p className="p-5 text-center text-sm text-muted-foreground">No agent turns started in this period.</p>}
        </ListBox>
      </section>
      {report.worked.length > 0 && (
        <section className="mt-4">
          <SectionHeader title="Tickets worked on"><span className="ml-auto text-xs text-muted-foreground">Working time</span></SectionHeader>
          <ListBox>
            {report.worked.map(t => {
              const content = <>
                <span className="min-w-0 wrap-anywhere"><strong className="font-medium">{t.title}</strong>
                  <span className="block text-xs text-muted-foreground">
                    {[t.key, t.project, ...t.agents, plural(t.turns, "turn")].filter(Boolean).join(" · ")}
                  </span>
                </span>
                <span className="ml-auto shrink-0 text-muted-foreground">{duration(t.seconds)}</span>
              </>;
              return ticketEnabled(signed.meta.modules, t.kind)
                ? <Link key={t.id} to={ticketPath(t.kind, t.id)} className={row}>{content}</Link>
                : <div key={t.id} className={row}>{content}</div>;
            })}
          </ListBox>
        </section>
      )}
    </>
  );
}
