import type { TicketCost } from "../lib/api";

export function usage(cost: TicketCost | undefined, open: boolean) {
  if (!cost) return null;
  if (cost.turns <= cost.turns_without_usage) return open ? "Usage pending" : "Usage unavailable";
  const n = cost.input_tokens + cost.output_tokens;
  const label = n >= 1000 ? (n / 1000).toFixed(1) + "k" : String(n);
  return label + " tokens" + (cost.turns_without_usage ? " · partial" : "");
}
