/* Light, Dark or Auto (follow the device). It is the owner's choice for this browser, kept in its storage and put on
   <html> as `data-theme`. With Auto there is no attribute and the device's own setting decides, in the styles
   (index.css, bench/bench.css) and in what is drawn on a canvas (`isLight`). Nothing here needs React, so the drawing code can use it
   alone; the hooks are in use-theme.ts. */
export type Theme = "auto" | "light" | "dark";
export const THEMES: { value: Theme; label: string }[] = [
  { value: "auto", label: "Auto" },
  { value: "light", label: "Light" },
  { value: "dark", label: "Dark" },
];

const KEY = "foreman.theme";
const device = typeof matchMedia === "function" ? matchMedia("(prefers-color-scheme: light)") : null;
const listeners = new Set<() => void>();
const tell = () => listeners.forEach((listener) => listener());

const known = (value: unknown): value is Theme => value === "auto" || value === "light" || value === "dark";

function saved(): Theme {
  try {
    const value = localStorage.getItem(KEY);
    if (known(value)) return value;
  } catch { /* Storage can be disabled; the Console follows the device then. */ }
  return "auto";
}

let current = saved();

function show() {
  if (typeof document === "undefined") return; // a test that draws without a page
  if (current === "auto") delete document.documentElement.dataset.theme;
  else document.documentElement.dataset.theme = current;
}

/** The choice now: Auto, Light or Dark. */
export const theme = () => current;

/** Choose, show it at once and keep it for the next visit. */
export function setTheme(next: Theme) {
  current = next;
  try {
    if (next === "auto") localStorage.removeItem(KEY);
    else localStorage.setItem(KEY, next);
  } catch { /* The choice still holds until the page is closed. */ }
  show();
  tell();
}

/** Whether what is shown now is the light one: the choice, or with Auto the device's setting. */
export const isLight = () => current === "light" || (current === "auto" && !!device?.matches);

/** Call `changed` when what is shown turns light or dark: by a choice here or in another tab, or by the device. */
export function onAppearance(changed: () => void) {
  listeners.add(changed);
  device?.addEventListener("change", changed);
  return () => {
    listeners.delete(changed);
    device?.removeEventListener("change", changed);
  };
}

if (typeof window !== "undefined") {
  window.addEventListener("storage", (e) => {
    if (e.key !== KEY && e.key !== null) return;
    current = saved();
    show();
    tell();
  });
}

show();
