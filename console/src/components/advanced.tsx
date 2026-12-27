import type { ReactNode } from "react";

/** Native disclosure keeps form state when folded and works with a keyboard. */
export function Advanced({ children }: { children: ReactNode }) {
  return (
    <details className="max-w-160">
      <summary className="flex min-h-11 cursor-pointer items-center text-sm font-semibold sm:min-h-7">
        Advanced
      </summary>
      <div className="mt-1.5 space-y-2">{children}</div>
    </details>
  );
}
