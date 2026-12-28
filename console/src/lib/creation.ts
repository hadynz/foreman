import type { NewTicket, TicketChoice } from "./api";

export type Words = Pick<NewTicket, "title" | "wanted" | "done_when">;
type Ship = Words & TicketChoice & {
  project_id: number; repo_id?: number; approval: boolean; priority: boolean; prototype_first: boolean;
};

/** Only the suggestion is shortened. Foreman counts Unicode characters, not UTF-16 code units. */
export function titleFor(text: string) {
  const first = text.trim().split(/[.!?\n]/, 1)[0].trim() || text.trim();
  return [...first.split(/\s+/).slice(0, 9).join(" ")].slice(0, 100).join("");
}

export function validWords(words: Words) {
  return Boolean(words.title.trim() && words.wanted.trim()) && [...words.title].length <= 200 &&
    [...words.wanted].length <= 20000 && [...words.done_when].length <= 20000;
}

export function shipRequest(ship: Ship, start: boolean, ideas: boolean): NewTicket {
  const { project_id, repo_id, title, wanted, done_when, approval, priority, pick, difficulty, routing_agent } = ship;
  return {
    kind: "ship", project_id, ...(repo_id == null ? {} : { repo_id }), title, wanted, done_when, start,
    approval, priority, pick, difficulty, routing_agent, prototype_first: ideas && ship.prototype_first,
  };
}
