import * as React from "react";
import type { Loaded as Load } from "../lib/use-loaded";
import { Alert } from "./ui/alert";
import { Button } from "./ui/button";

/** What a page shows around something it reads from the Engine: "Loading…", then the content, or the error and a
    way to try again. */
export function Loaded<T>({ from, children }: { from: Load<T>; children: (data: T) => React.ReactNode }) {
  if (from.error) {
    return (
      <div className="space-y-3">
        <Alert variant="destructive">{from.error}</Alert>
        <Button variant="outline" onClick={from.reload}>Try again</Button>
      </div>
    );
  }
  if (from.data === null) return <p className="text-sm text-muted-foreground">Loading…</p>;
  return <>{children(from.data)}</>;
}
