import * as React from "react";
import { cva, type VariantProps } from "class-variance-authority";
import { cn } from "../../lib/utils";

/* A small bordered tag. It has no fill: the colour of its words and its border is what it says. `default` is
   something at work, and the rest are named for what they mean. */
const badgeVariants = cva(
  "inline-flex w-fit max-w-full shrink-0 items-center justify-center gap-1 rounded-sm border px-1.5 text-xs leading-[1.125rem] font-normal whitespace-nowrap [&>svg]:size-3 [&>svg]:shrink-0",
  {
    variants: {
      variant: {
        default: "border-info/40 text-info",
        secondary: "border-border text-muted-foreground",
        success: "border-ok/40 text-ok",
        warning: "border-warn/40 text-warn",
        destructive: "border-destructive/40 text-destructive",
        outline: "border-border text-foreground",
      },
    },
    defaultVariants: { variant: "default" },
  },
);

/** What a badge says by its colour. */
export type Tone = NonNullable<VariantProps<typeof badgeVariants>["variant"]>;

function Badge({ className, variant, ...props }: React.ComponentProps<"span"> & VariantProps<typeof badgeVariants>) {
  return <span data-slot="badge" className={cn(badgeVariants({ variant }), className)} {...props} />;
}

export { Badge, badgeVariants };
