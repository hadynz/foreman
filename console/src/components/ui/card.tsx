import * as React from "react";
import { cn } from "../../lib/utils";

/* A bordered surface, for something that stands alone: a form on the sign-in page, a card on the board. The card
   itself has no padding; a card with a heading uses the parts below. A list has its own frame (`ui/list`). */
function Card({ className, ...props }: React.ComponentProps<"div">) {
  return (
    <div data-slot="card" className={cn("rounded-lg border border-border bg-card text-card-foreground", className)} {...props} />
  );
}

function CardHeader({ className, ...props }: React.ComponentProps<"div">) {
  return <div data-slot="card-header" className={cn("space-y-1 px-4 pt-4 sm:px-3 sm:pt-3", className)} {...props} />;
}

function CardTitle({ className, ...props }: React.ComponentProps<"h2">) {
  return <h2 data-slot="card-title" className={cn("leading-snug font-semibold", className)} {...props} />;
}

function CardDescription({ className, ...props }: React.ComponentProps<"p">) {
  return <p data-slot="card-description" className={cn("text-sm text-muted-foreground", className)} {...props} />;
}

function CardContent({ className, ...props }: React.ComponentProps<"div">) {
  return <div data-slot="card-content" className={cn("p-4 sm:p-3", className)} {...props} />;
}

export { Card, CardContent, CardDescription, CardHeader, CardTitle };
