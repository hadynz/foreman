/* Activity: what happened on one day, newest first, across every project or in one. A day is one of the Engine's
   own days, so the times are said on the Engine's clock, whose zone is named once at the top. The day and the
   project are kept in the address, so that coming back from a row's page returns to the same day. */
import * as React from "react";
import { ChevronLeftIcon, ChevronRightIcon } from "lucide-react";
import { api, type ActivityItem } from "../lib/api";
import { navigate, useLocation } from "../lib/router";
import { useLoaded } from "../lib/use-loaded";
import { when } from "../lib/utils";
import { Loaded } from "../components/loaded";
import { canFollow, Shell, type Signed } from "../components/shell";
import { type Tone } from "../components/ui/badge";
import { Button } from "../components/ui/button";
import { Input } from "../components/ui/input";
import { ListBox, ListGroup, ListRow, Rows } from "../components/ui/list";
import { SearchSelect } from "../components/ui/search-select";

const ALL = "all";   // every project, in the list of projects
const TODAY = ["overview"] as const; // what today is shown from: activity has no topic of its own

/** How far the Engine's clock is ahead of UTC, in minutes, from the words it names its zone with ("NZDT (+13:00)").
    Null when they hold no distance. */
function zoneMinutes(zone: string) {
  const found = /([+-])(\d\d):(\d\d)/.exec(zone);
  return found ? (found[1] === "-" ? -1 : 1) * (Number(found[2]) * 60 + Number(found[3])) : null;
}

const iso = (time: Date) => time.toISOString().slice(0, 10);

/** Today's date on the Engine's clock, as YYYY-MM-DD; on this device's clock when the Engine's zone is not known. */
function today(minutes: number | null) {
  const now = new Date();
  return minutes === null ? iso(new Date(now.getTime() - now.getTimezoneOffset() * 60000)) : iso(new Date(now.getTime() + minutes * 60000));
}

/** The day `days` after this one. */
function shift(day: string, days: number) {
  const time = new Date(`${day}T00:00:00Z`);
  time.setUTCDate(time.getUTCDate() + days);
  return Number.isNaN(time.getTime()) ? day : iso(time);
}

/** A day in words: "Sunday 20 December 2026". */
function dayInWords(day: string) {
  const time = new Date(`${day}T00:00:00Z`);
  if (Number.isNaN(time.getTime())) return day;
  return time.toLocaleDateString(undefined, { weekday: "long", day: "numeric", month: "long", year: "numeric", timeZone: "UTC" });
}

/** A time of day on the Engine's clock: "14:05". On this device's clock when the Engine's zone is not known. */
function clock(at: string, minutes: number | null) {
  const time = new Date(at);
  if (minutes === null || Number.isNaN(time.getTime())) return when(at);
  return new Date(time.getTime() + minutes * 60000)
    .toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit", hourCycle: "h23", timeZone: "UTC" });
}

/** The page's own address for a day and a project. Today and every project are what it shows with nothing asked. */
function address(day: string | null, project: string) {
  const query = new URLSearchParams();
  if (day) query.set("day", day);
  if (project !== ALL) query.set("project_id", project);
  const asked = query.toString();
  return asked ? `/activity?${asked}` : "/activity";
}

export function Activity({ signed }: { signed: Signed }) {
  const { search } = useLocation();
  const projects = useLoaded(api.projects, signed.onSignedOut, ["projects"]);
  const named = projects.data?.projects ?? []; // if the projects cannot be read, the day is shown without that filter
  const zone = zoneMinutes(signed.meta.timezone);
  const now = today(zone);
  const asked = search.get("day"); // null: today
  const day = asked ?? now;
  const askedProject = search.get("project_id");
  const project = askedProject !== null && /^\d+$/.test(askedProject) ? askedProject : ALL;
  const read = React.useCallback(
    () => api.activity(asked ?? undefined, project === ALL ? undefined : Number(project)), [asked, project]);
  const list = useLoaded(read, signed.onSignedOut, asked === null ? TODAY : undefined); // a day that is over stays as it is
  // The newest day there is keeps no day in the address, so it stays today when the day turns.
  const go = (to: string, of = project) => navigate(address(to >= now ? null : to, of), true);

  return (
    <Shell title="Activity" signed={signed}>
      <p className="text-sm text-muted-foreground">
        What happened on one day, newest first. Days and times are on the factory's clock: {signed.meta.timezone}.
      </p>
      <div className="mt-3 mb-2 flex flex-wrap items-center gap-2">
        <div className="flex min-w-0 flex-1 items-center gap-1.5 sm:flex-none">
          <Button variant="outline" size="icon" className="sm:size-8" aria-label="Previous day"
                  onClick={() => go(shift(day, -1))}>
            <ChevronLeftIcon aria-hidden />
          </Button>
          <Input type="date" aria-label="Day" className="min-w-0 flex-1 sm:w-40 sm:flex-none" value={day} max={now}
                 onChange={(e) => { if (e.target.value) go(e.target.value); }} />
          <Button variant="outline" size="icon" className="sm:size-8" aria-label="Next day" disabled={day >= now}
                  onClick={() => go(shift(day, 1))}>
            <ChevronRightIcon aria-hidden />
          </Button>
        </div>
        {named.length > 0 && (
          <SearchSelect size="chip" title="Project" search="Search projects" className="sm:h-8"
                        value={named.some((p) => String(p.id) === project) ? project : ALL}
                        onChange={(value) => navigate(address(asked, value), true)}
                        options={[{ value: ALL, label: "All projects" }, ...named.map((p) => ({ value: String(p.id), label: p.name }))]} />
        )}
      </div>
      <Loaded from={list}>
        {({ day: shown, items }) => (
          <ListBox>
            <ListGroup level={2} title={<>{dayInWords(shown)}{shown === now && " (today)"}</>} count={items.length} />
            {items.length === 0 ? (
              <p className="px-3 py-6 text-center font-medium">A quiet day: nothing happened{project !== ALL && " in this project"}.</p>
            ) : (
              <Rows ordered label="Activity">
                {items.map((item, n) => <Happened key={`${item.at} ${n}`} item={item} zone={zone} signed={signed} />)}
              </Rows>
            )}
          </ListBox>
        )}
      </Loaded>
    </Shell>
  );
}

/* The colour of the dot beside what happened: amber where the owner was waited on, or a limit was reached. */
const TONES: Partial<Record<ActivityItem["kind"], Tone>> = { question: "warning", limit: "warning" };

/** One thing that happened: when, the sentence, its project and ticket. The whole row opens the page that shows it. */
function Happened({ item, zone, signed }: { item: ActivityItem; zone: number | null; signed: Signed }) {
  return (
    <ListRow tone={TONES[item.kind] ?? "secondary"} markClass="sm:w-12"
             mark={<time dateTime={item.at}>{clock(item.at, zone)}</time>} title={item.text} wrap
             project={item.project ?? ""} endClass="sm:w-16"
             end={item.ticket_key ? <span className="truncate font-mono text-sm text-muted-foreground">{item.ticket_key}</span> : null}
             to={item.link.startsWith("/") && canFollow(signed.meta.modules, item.link, item.ticket_kind) ? item.link : undefined} />
  );
}
