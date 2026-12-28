import * as React from "react";
import { CLOSE_MS, FOLD_MS } from "./attention";
import { useIsBehind } from "../lib/router";
import { useMedia } from "../lib/use-media";

/** Both deadlines start at the same interaction. Closing the preview is not an interaction. */
export function useAttention(held: boolean, close: () => void, active: boolean) {
  const behind = useIsBehind();
  const motion = !useMedia("(prefers-reduced-motion: reduce)");
  // With no explicit interaction, the mark reflects the whole factory, including off-page builds.
  const [override, wake] = React.useState<boolean | null>(null);
  const awake = override ?? active;
  const [obscured, hide] = React.useState(document.hidden);
  const [menuOpen, setMenuOpen] = React.useState(false);
  const [reading, read] = React.useState(false);
  const [pressing, press] = React.useState(false);
  const [epoch, reset] = React.useReducer((n) => n + 1, 0);
  const hidden = behind || obscured;
  const hold = hidden || menuOpen || held || reading || pressing || !motion;
  const expire = React.useEffectEvent(close);
  React.useEffect(() => {
    const changed = () => {
      // The Show menu holds the idle timer, but the canvas must reflect each checkbox immediately.
      setMenuOpen(!!document.querySelector('[role="menu"][data-state="open"]'));
      hide(document.hidden || !!document.querySelector(
        '[role="dialog"][data-state="open"],[role="alertdialog"][data-state="open"]',
      ));
    };
    const observer = new MutationObserver(changed);
    observer.observe(document.body, {
      childList: true,
      subtree: true,
      attributes: true,
      attributeFilter: ["data-state"],
    });
    const release = () => press(false);
    document.addEventListener("visibilitychange", changed);
    window.addEventListener("pointerup", release);
    window.addEventListener("pointercancel", release);
    window.addEventListener("blur", release);
    changed();
    return () => {
      observer.disconnect();
      document.removeEventListener("visibilitychange", changed);
      window.removeEventListener("pointerup", release);
      window.removeEventListener("pointercancel", release);
      window.removeEventListener("blur", release);
    };
  }, []);
  React.useEffect(() => {
    if (hold) return;
    const a = setTimeout(() => expire(), CLOSE_MS);
    const b = setTimeout(() => wake(null), FOLD_MS);
    return () => {
      clearTimeout(a);
      clearTimeout(b);
    };
  }, [epoch, hold]);
  function touch() {
    wake(true);
    reset();
  }
  return {
    hidden,
    hold,
    motion,
    awake,
    epoch,
    touch,
    reset,
    toggleMark() {
      wake(!awake);
      reset();
    },
    events: {
      onPointerDownCapture: (e: React.PointerEvent) => {
        if ((e.target as Element).closest(".bench-avatar")) return;
        press(true);
        read(false);
        touch();
      },
      onKeyDownCapture: (e: React.KeyboardEvent) => {
        if ((e.target as Element).closest(".bench-avatar")) return;
        touch();
        if ((e.target as Element).closest('.bench-preview:not([data-card="draft"])')) read(true);
      },
      onFocusCapture: (e: React.FocusEvent) => {
        if (e.target.matches("textarea,input")) touch();
        read(!!e.target.closest('.bench-preview:not([data-card="draft"])') && e.target.matches(":focus-visible"));
      },
      onBlurCapture: () => read(false),
    },
  };
}
