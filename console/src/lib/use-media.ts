import * as React from "react";

/** Whether the screen matches a media query now, kept in step as the screen changes. */
export function useMedia(query: string) {
  const watch = React.useCallback((changed: () => void) => {
    const media = window.matchMedia(query);
    media.addEventListener("change", changed);
    return () => media.removeEventListener("change", changed);
  }, [query]);
  return React.useSyncExternalStore(watch, () => window.matchMedia(query).matches);
}
