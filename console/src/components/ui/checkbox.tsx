import * as React from "react";
import * as CheckboxPrimitive from "@radix-ui/react-checkbox";
import { CheckIcon } from "lucide-react";
import { cn } from "../../lib/utils";

function Checkbox({ className, ...props }: React.ComponentProps<typeof CheckboxPrimitive.Root>) {
  return (
    <CheckboxPrimitive.Root data-slot="checkbox"
                            className={cn(
                              "peer size-5 shrink-0 rounded-sm border border-input bg-card transition-shadow outline-none sm:size-4",
                              "focus-visible:border-ring focus-visible:ring-[3px] focus-visible:ring-ring/50",
                              "disabled:cursor-not-allowed disabled:opacity-50",
                              "data-[state=checked]:border-action data-[state=checked]:bg-action data-[state=checked]:text-action-foreground",
                              className)}
                            {...props}>
      {/* The tick has its own colour, not the box's: a page that colours a button's text on hover (the Bench does) would
          otherwise paint it the same colour as the box, and it would vanish until the pointer left (T-84). */}
      <CheckboxPrimitive.Indicator data-slot="checkbox-indicator" className="flex items-center justify-center text-action-foreground">
        <CheckIcon className="size-4 sm:size-3" />
      </CheckboxPrimitive.Indicator>
    </CheckboxPrimitive.Root>
  );
}

export { Checkbox };
