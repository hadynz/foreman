import * as React from "react";
import { isLight, onAppearance, setTheme, theme } from "./theme";

/** The choice of Light, Dark or Auto, and a way to change it, for a component. */
export function useTheme() {
  return [React.useSyncExternalStore(onAppearance, theme), setTheme] as const;
}

/** Whether what is shown now is the light one, for a component that colours by it. */
export function useLight() {
  return React.useSyncExternalStore(onAppearance, isLight);
}
