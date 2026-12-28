import type { AgentInfo, Routing } from "../lib/api";
import { levelLabel } from "../lib/picks";
import { ModelLabel } from "./model-label";

/** The Engine supplies either the next turn's preview or a recorded turn's decision. */
export function RoutingExplanation({ routing, agents }: { routing: Routing; agents: AgentInfo[] }) {
  const { classification, difficulty, reason, skipped, waiting } = routing;
  return (
    <div className="mt-1 space-y-1 text-sm break-words text-muted-foreground">
      <p role={classification ? "status" : undefined}>{difficulty && levelLabel(difficulty) + " · "}{reason}</p>
      {classification?.pick && <p>Classifier · <ModelLabel pick={classification.pick} agents={agents} /></p>}
      {skipped.map((why, index) => !waiting?.includes(why) && <p key={index}>Skipped · {why}</p>)}
      {waiting && <p className="text-warn">{waiting}</p>}
    </div>
  );
}
