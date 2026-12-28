import type { AgentInfo, Picked } from "../lib/api";
import { compactModel, levelLabel, levels, pickSays } from "../lib/picks";
import { cn } from "../lib/utils";
import { hasProviderMark, ProviderIcon } from "./provider-icon";

/** The same choice in a picker trigger or a read-only record. Providers may report just one field. */
export function ModelLabel({ pick, agents, agentLabel, className, hideModel, hideLevel, showDefaultLevel }: {
  pick: Picked; agents: AgentInfo[]; agentLabel?: string; className?: string;
  hideModel?: boolean; hideLevel?: boolean; showDefaultLevel?: boolean;
}) {
  const agent = agents.find((a) => a.name === pick.agent);
  const name = agentLabel ?? agent?.label ?? pick.agent;
  const branded = hasProviderMark(pick.agent);
  const reasoning = pick.level ? levelLabel(pick.level)
    : showDefaultLevel || (pick.model && agent && levels(agent, pick.model).length) ? "Default" : null;
  const model = compactModel(agent, pick.model);
  const title = hideModel || hideLevel
    ? [name, !hideModel && (pick.model || model), !hideLevel && reasoning].filter(Boolean).join(" · ")
    : pickSays(pick, agents, agentLabel);
  return (
    <span data-slot="model-label" title={title}
          className={cn("inline-flex min-w-0 max-w-full items-center gap-1.5 align-middle font-medium text-foreground", className)}>
      <ProviderIcon name={pick.agent} label={branded ? name : undefined} />
      {!branded && <span>{name}</span>}
      {!hideModel && <span className="min-w-0 wrap-anywhere whitespace-normal">{model}</span>}
      {!hideLevel && reasoning && <span className="shrink-0 font-normal text-muted-foreground">{reasoning}</span>}
    </span>
  );
}
