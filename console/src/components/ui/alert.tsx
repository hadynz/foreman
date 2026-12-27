import * as React from "react";
import { cva, type VariantProps } from "class-variance-authority";
import { cn } from "../../lib/utils";
import { coded } from "../code";

const alertVariants = cva("relative w-full rounded-md border px-3 py-2 text-sm break-words sm:px-2.5 sm:py-1.5", {
  variants: {
    variant: {
      default: "border-border bg-card text-card-foreground",
      destructive: "border-destructive/40 bg-destructive/5 text-destructive",
      success: "border-ok/40 bg-ok/5 text-ok",
      warning: "border-warn/40 bg-warn/5 text-foreground",
    },
  },
  defaultVariants: { variant: "default" },
});

/** Something said to the person as soon as it appears. What went wrong interrupts; anything else waits its turn.
    Its words are often the Engine's own, so what they hold in backticks shows as code. */
function Alert({ className, variant, role, children, ...props }: React.ComponentProps<"div"> & VariantProps<typeof alertVariants>) {
  return (
    <div data-slot="alert" role={role ?? (variant === "destructive" ? "alert" : "status")}
         className={cn(alertVariants({ variant }), className)} {...props}>
      {coded(children)}
    </div>
  );
}

function AlertTitle({ className, ...props }: React.ComponentProps<"div">) {
  return <div data-slot="alert-title" className={cn("font-semibold", className)} {...props} />;
}

function AlertDescription({ className, ...props }: React.ComponentProps<"div">) {
  return <div data-slot="alert-description" className={cn("text-sm", className)} {...props} />;
}

export { Alert, AlertDescription, AlertTitle };
