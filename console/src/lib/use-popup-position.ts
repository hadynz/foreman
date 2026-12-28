import * as React from "react";

const GAP = 4;     // between the button and the list, in pixels
const EDGE = 8;    // the least room left between the list and the edge of the screen

/** Where the list goes for a button: under it, or over it when there is too little room below, and never off the
    screen. It is as wide as the button, and wider when the button is narrow. */
function under(button: HTMLElement, minWidth: number, maxHeight: number, flipBelow: number): React.CSSProperties {
  const at = button.getBoundingClientRect();
  const width = Math.min(Math.max(at.width, minWidth), window.innerWidth - 2 * EDGE);
  // A button in the right half of the screen has its list end where it ends.
  const wanted = at.left + at.width / 2 > window.innerWidth / 2 ? at.right - width : at.left;
  const left = Math.min(Math.max(wanted, EDGE), window.innerWidth - width - EDGE);
  const below = window.innerHeight - at.bottom - GAP - EDGE;
  const above = at.top - GAP - EDGE;
  return below < flipBelow && above > below
    ? { left, width, bottom: window.innerHeight - at.top + GAP, maxHeight: Math.min(above, maxHeight) }
    : { left, width, top: at.bottom + GAP, maxHeight: Math.min(below, maxHeight) };
}

/** Keep a popup beside its trigger when the viewport changes. */
export function usePopupPosition(
  open: boolean, button: React.RefObject<HTMLButtonElement | null>, minWidth: number, maxHeight: number, flipBelow: number,
) {
  const [place, setPlace] = React.useState<React.CSSProperties>({});
  React.useLayoutEffect(() => {
    if (!open) return;
    const follow = () => {
      if (button.current) setPlace(under(button.current, minWidth, maxHeight, flipBelow));
    };
    follow();
    window.addEventListener("resize", follow);
    return () => window.removeEventListener("resize", follow);
  }, [open, button, minWidth, maxHeight, flipBelow]);
  return place;
}
