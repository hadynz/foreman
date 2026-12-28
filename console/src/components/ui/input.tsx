import * as React from "react";
import { cn } from "../../lib/utils";

/* Every text control has 16px text on a phone, so the phone does not zoom in when it gets the focus, and is tall
   enough for a thumb. From 640px it is 32px tall with 13px text (`text-base`, in the tokens). */
function Input({ className, type, ...props }: React.ComponentProps<"input">) {
  return (
    <input type={type} data-slot="input"
           className={cn(
             "flex h-11 w-full min-w-0 rounded-md border border-input bg-card px-3 py-1 text-base text-foreground transition-[color,box-shadow] outline-none sm:h-8 sm:px-2.5",
             "placeholder:text-muted-foreground disabled:cursor-not-allowed disabled:opacity-50",
             "focus-visible:border-ring focus-visible:ring-[3px] focus-visible:ring-ring/50",
             "aria-invalid:border-destructive aria-invalid:ring-destructive/20",
             className)}
           {...props} />
  );
}

export { Input };
