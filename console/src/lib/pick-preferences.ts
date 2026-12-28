/* Browser preferences only. A saved ticket or factory setting always wins when the picker opens. */
const KEY = "foreman.pick-preferences";
type Preferences = { stars: string[]; levels: Record<string, string | null> };

export const modelKey = (agent: string, model: string | null) => JSON.stringify([agent, model]);

export function readPreferences(): Preferences {
  try {
    const saved = JSON.parse(localStorage.getItem(KEY) ?? "null");
    if (Array.isArray(saved?.stars) && saved.levels && typeof saved.levels === "object") return saved;
  } catch { /* Storage can be disabled or cleared. */ }
  return { stars: [], levels: {} };
}

export function savePreferences(next: Preferences) {
  try {
    localStorage.setItem(KEY, JSON.stringify(next));
  } catch { /* The picker still works without storage. */ }
}
