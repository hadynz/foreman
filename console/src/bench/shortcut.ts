import type { KeyboardEvent } from "react";

export function isContinue(event: KeyboardEvent) {
  return event.key === "Enter" && (event.metaKey || event.ctrlKey) && !event.shiftKey && !event.altKey
    && !event.nativeEvent.isComposing && !event.repeat;
}

export function submitShortcut(event: KeyboardEvent<HTMLTextAreaElement>) {
  if (!isContinue(event)) return;
  event.preventDefault();
  event.currentTarget.form?.requestSubmit();
}
