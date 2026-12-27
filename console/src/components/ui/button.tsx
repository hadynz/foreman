import * as React from "react";
import { Slot } from "@radix-ui/react-slot";
import { cva, type VariantProps } from "class-variance-authority";
import { cn } from "../../lib/utils";

const buttonVariants = cva(
  "inline-flex shrink-0 items-center justify-center gap-2 rounded-md text-sm font-medium whitespace-nowrap transition-colors sm:gap-1.5 " +
    "outline-none focus-visible:border-ring focus-visible:ring-[3px] focus-visible:ring-ring/50 " +
    "disabled:pointer-events-none disabled:opacity-50 " +
    "[&_svg]:pointer-events-none [&_svg]:shrink-0 [&_svg:not([class*='size-'])]:size-4 sm:[&_svg:not([class*='size-'])]:size-3.5",
  {
    variants: {
      variant: {
        default: "border border-action bg-action text-action-foreground hover:bg-action/85",
        // The one green button: it approves a change and merges it.
        success: "border border-ok bg-ok text-ok-foreground hover:bg-ok/90",
        destructive: "border border-destructive/40 bg-card text-destructive hover:bg-destructive/10",
        outline: "border border-border bg-card text-foreground hover:bg-accent hover:text-accent-foreground",
        secondary: "border border-border bg-secondary text-secondary-foreground hover:bg-secondary/70",
        ghost: "text-foreground hover:bg-accent hover:text-accent-foreground",
        link: "text-primary underline-offset-4 hover:underline",
      },
      // Each size is a thumb's height on a phone, and a tool's from 640px: 28px, 24px for the small one, and 32px
      // for a form's main button, the height of the fields beside it.
      size: {
        default: "h-11 px-4 sm:h-7 sm:px-2.5",
        sm: "h-10 gap-1.5 px-3 sm:h-6 sm:px-2",
        lg: "h-11 px-4 text-base sm:h-8 sm:px-3",
        icon: "size-11 sm:size-7",
      },
    },
    defaultVariants: { variant: "default", size: "default" },
  },
);

/** `busy` is a request in flight: the button cannot be pressed again until it ends. With `asChild` the look goes on
    the child instead, such as a link. */
function Button({ className, variant, size, asChild = false, busy = false, disabled, type = "button", ...props }:
  React.ComponentProps<"button"> & VariantProps<typeof buttonVariants> & { asChild?: boolean; busy?: boolean }) {
  const classes = cn(buttonVariants({ variant, size }), className);
  if (asChild) return <Slot data-slot="button" className={classes} {...props} />;
  return (
    <button data-slot="button" type={type} disabled={disabled || busy} aria-busy={busy || undefined}
            className={classes} {...props} />
  );
}

export { Button, buttonVariants };
