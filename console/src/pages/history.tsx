/* History: every change made to a setting of the factory, newest first: what it was, what it became, who changed it
   and when. The changes are grouped by how long ago they were made, on the reader's own clock, as their times are. */
import * as React from "react";
import { api, difficulties, type AgentInfo, type ModelRoute, type Picked, type Settings, type SettingsAnswer } from "../lib/api";
import { levelLabel, routingModes } from "../lib/picks";
import { useLoaded } from "../lib/use-loaded";
import { Loaded } from "../components/loaded";
import { ModelLabel } from "../components/model-label";
import { Setup } from "../components/setup";
import { type Signed } from "../components/shell";
import { ListBox, ListGroup, ListRow, Rows, SectionHeader, When } from "../components/ui/list";

const TOPICS = ["settings"] as const;

/** A setting's value in the history, in words. The Engine sends each value as it keeps it: true or false, a number,
    a list, a pick, or nothing. Older entries may hold text. */
function show(name: string, value: unknown, agents: AgentInfo[]) {
  if (["paused", "review_on", "cleanup_on", "classify_tickets"].includes(name)) {
    return value === true || value === "true" || value === "1" ? "on" : "off";
  }
  let held = value;
  if ((name === "default_pick" || name === "review_pick") && typeof held === "string" && held.startsWith("{")) {
    try { held = JSON.parse(held); } catch { /* not JSON after all */ }
  }
  if (held === null || held === undefined || held === "" || held === "null") return "none";
  if (Array.isArray(held)) return held.length === 0 ? "none" : held.join(", ");
  if (typeof held === "object") {
    const pick = held as Partial<Picked>;
    if (typeof pick.agent === "string") {
      return <ModelLabel pick={{ agent: pick.agent, model: pick.model ?? null, level: pick.level ?? null }} agents={agents} />;
    }
    return JSON.stringify(held);
  }
  return String(held);
}

/** Show only the difficulties that changed. A saved mapping can sit outside the order. */
function describeRoute({ order, mappings, mode = "order" }: ModelRoute, agents: AgentInfo[]) {
  const outside = Object.keys(mappings).filter((name) => !order.includes(name));
  return (
    <>
      {routingModes[mode]} · {order.length === 0 && "empty order"}
      {order.map((name, i) => (
        <span key={name}>{i > 0 && " → "}<ModelLabel pick={mappings[name]} agents={agents} /></span>
      ))}
      {outside.map((name) => (
        <span key={name}> · <ModelLabel pick={mappings[name]} agents={agents} /> (outside order)</span>
      ))}
    </>
  );
}

function change(name: string, before: unknown, after: unknown, agents: AgentInfo[]) {
  if (name === "model_routing" && before && after) {
    const from = before as Settings["model_routing"];
    const to = after as Settings["model_routing"];
    return difficulties.filter((d) => JSON.stringify(from[d]) !== JSON.stringify(to[d]))
      .map((d) => <span key={d} className="block">{levelLabel(d)} · {describeRoute(from[d], agents)} to {describeRoute(to[d], agents)}</span>);
  }
  return <>{show(name, before, agents)} to {show(name, after, agents)}</>;
}

type Change = SettingsAnswer["history"][number];

/* How long ago, as the days before today that each group begins at. The last takes everything older. */
const PERIODS = [
  { title: "Today", days: 0 }, { title: "Yesterday", days: 1 }, { title: "Previous 7 days", days: 8 },
  { title: "Previous 30 days", days: 38 }, { title: "Older", days: Infinity },
];

/** The changes under the period each was made in, leaving out a period with none. They arrive newest first, and
    stay so. A time that cannot be read counts as older. */
function grouped(history: Change[]) {
  const midnight = new Date();
  midnight.setHours(0, 0, 0, 0);
  const starts = PERIODS.map(({ days }) => {
    if (days === Infinity) return -Infinity;
    const start = new Date(midnight);
    start.setDate(start.getDate() - days); // by the calendar, so a day with a clock change is still one day
    return start.getTime();
  });
  const groups = PERIODS.map(({ title }) => ({ title, changes: [] as Change[] }));
  for (const change of history) {
    const at = new Date(change.at).getTime();
    const index = Number.isNaN(at) ? -1 : starts.findIndex((start) => at >= start);
    groups[index < 0 ? groups.length - 1 : index].changes.push(change);
  }
  return groups.filter((group) => group.changes.length > 0);
}

export function History({ signed }: { signed: Signed }) {
  const answer = useLoaded(api.settings, signed.onSignedOut, TOPICS);
  return (
    <Setup page="Settings history"
           lead="Every change made to a setting of the factory: what it was, what it became, and who changed it.">
      <Loaded from={answer}>
        {({ history, agents }) => (
          <section>
            <SectionHeader title="Changes" count={history.length} />
            {history.length === 0 ? (
              <p className="text-sm text-muted-foreground">No setting has been changed yet.</p>
            ) : (
              <ListBox>
                {grouped(history).map(({ title, changes }) => (
                  <React.Fragment key={title}>
                    <ListGroup title={title} count={changes.length} of="changes" />
                    <Rows label={"Changes: " + title}>
                      {changes.map((h, n) => (
                        <ListRow key={n} dot={false} wrap
                                 title={<><span className="font-medium">{h.name.replace(/_/g, " ")}</span>: {change(h.name, h.from, h.to, agents)}</>}
                                 sub={h.by} age={<When at={h.at} />} ageClass="sm:w-28" />
                      ))}
                    </Rows>
                  </React.Fragment>
                ))}
              </ListBox>
            )}
          </section>
        )}
      </Loaded>
    </Setup>
  );
}
