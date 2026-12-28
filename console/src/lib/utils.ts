import { clsx, type ClassValue } from "clsx";
import { twMerge } from "tailwind-merge";

/** Join class names, skipping the ones that are off. Where two say the same thing, the later one wins. */
export function cn(...names: ClassValue[]) {
  return twMerge(clsx(names));
}

/** A time from the Engine, on the reader's own clock and in their own style: "2:05 PM" if it was today,
    "Dec 3, 2:05 PM" if not. `seconds` is for a list of things that happen close together: "14:05:09", every row
    the same width. */
export function when(at: string, seconds = false) {
  const time = new Date(at);
  if (Number.isNaN(time.getTime())) return at;
  const clock: Intl.DateTimeFormatOptions = seconds
    ? { hour: "2-digit", minute: "2-digit", second: "2-digit", hourCycle: "h23" }
    : { hour: "numeric", minute: "2-digit" };
  const today = time.toDateString() === new Date().toDateString();
  return time.toLocaleString(undefined, today ? clock : { day: "numeric", month: "short", ...clock });
}

/** How long ago a time from the Engine was, in a few characters: "now", "5m", "3h", "2d", "6w", "4mo", "2y".
    Empty when the time cannot be read. */
export function ago(at: string) {
  const then = new Date(at).getTime();
  if (Number.isNaN(then)) return "";
  const minutes = Math.floor((Date.now() - then) / 60000);
  if (minutes < 1) return "now";
  if (minutes < 60) return `${minutes}m`;
  const hours = Math.floor(minutes / 60);
  if (hours < 24) return `${hours}h`;
  const days = Math.floor(hours / 24);
  if (days < 14) return `${days}d`;
  if (days < 60) return `${Math.floor(days / 7)}w`;
  if (days < 365) return `${Math.floor(days / 30)}mo`;
  return `${Math.floor(days / 365)}y`;
}

/** A length of time in a few characters: "45s", "2m 10s", "1h 5m". */
export function lasted(seconds: number) {
  if (seconds < 60) return `${seconds}s`;
  const minutes = Math.floor(seconds / 60);
  if (minutes < 60) return `${minutes}m ${seconds % 60}s`;
  return `${Math.floor(minutes / 60)}h ${minutes % 60}m`;
}

/** A number of bytes as a person reads it, in decimal units as the Engine's own sentences have them: "512 bytes",
    "356.4 KB", "1.2 GB". */
export function sized(bytes: number) {
  let size = bytes;
  for (const unit of ["bytes", "KB", "MB", "GB"]) {
    if (size < 1000 || unit === "GB") return unit === "bytes" ? `${Math.round(size)} bytes` : `${size.toFixed(1)} ${unit}`;
    size /= 1000;
  }
  return `${size.toFixed(1)} GB`;
}
