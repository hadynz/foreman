/* A pick in words: the agent, its model and its reasoning level, as the owner reads them. */
import type { AgentInfo, Picked } from "./api";

export const routingModes = { order: "Saved order", allowance: "Most allowance left" };

const LEVELS: Record<string, string> = { xhigh: "Extra high" };

/** A provider with no account can run nothing, so nothing of it is offered. An Engine from before it said how many
    accounts a provider has says nothing, and then the provider counts as set up. */
export const setUp = (agent: AgentInfo) => agent.accounts !== 0;

/** A reasoning level's name: "high" is "High". */
export const levelLabel = (level: string) =>
  LEVELS[level] ?? (level.charAt(0).toUpperCase() + level.slice(1)).replace(/_/g, " ");

/** A model's name, or what the Engine calls it when the agent's list does not have it. */
export const modelLabel = (agent: AgentInfo | undefined, model: string) =>
  agent?.models.find((m) => m.id === model)?.label ?? model;

/** Shorten known catalogue labels only. A custom deployment ID must stay intact. */
export function compactModel(agent: AgentInfo | undefined, id: string | null) {
  if (!id) return "Default model";
  const model = agent?.models.find((m) => m.id === id);
  if (!model) return id;
  if (agent?.name === "claude") return model.label.replace(/^Claude /i, "");
  if (agent?.name === "codex") {
    return model.label.replace(/^GPT[- ](?=\d)/i, "").replace(/^(\d+(?:\.\d+)?)-/, "$1 ");
  }
  return model.label;
}

export function levels(agent: AgentInfo, model: string | null) {
  const saved = model && agent.other_levels && Object.hasOwn(agent.other_levels, model) ? agent.other_levels[model] : undefined;
  return agent.models.find((m) => m.id === model)?.levels ?? saved ?? agent.levels;
}

/** Full description for tooltips, including the raw ID when it differs from the model name. */
export function pickSays(pick: Picked, agents: AgentInfo[], agentLabel?: string) {
  const agent = agents.find((a) => a.name === pick.agent);
  const model = pick.model ? modelLabel(agent, pick.model) : "Default model";
  return [
    agentLabel || agent?.label || pick.agent,
    pick.model && pick.model !== model ? model + " (" + pick.model + ")" : model,
    pick.level ? levelLabel(pick.level) + " reasoning" : agent && levels(agent, pick.model).length ? "Default reasoning" : null,
  ].filter(Boolean).join(" · ");
}
