import * as React from "react";
import * as RadioGroupPrimitive from "@radix-ui/react-radio-group";
import { cn } from "../../lib/utils";

/* A choice of one from a few, all in view at once: a row of segments, the chosen one raised. To a screen reader it is
   a group of radio buttons, and the arrow keys move the choice. A thumb's height on a phone, 24px from 640px. */
function Segmented({ className, ...props }: React.ComponentProps<typeof RadioGroupPrimitive.Root>) {
  return (
    <RadioGroupPrimitive.Root data-slot="segmented"
                              className={cn("inline-flex max-w-full flex-wrap gap-1 rounded-md bg-muted p-1 sm:gap-0.5 sm:p-0.5", className)}
                              {...props} />
  );
}

function SegmentedItem({ className, ...props }: React.ComponentProps<typeof RadioGroupPrimitive.Item>) {
  return (
    <RadioGroupPrimitive.Item data-slot="segmented-item"
                              className={cn(
                                "inline-flex h-9 items-center justify-center rounded-sm px-3 text-sm font-medium whitespace-nowrap text-muted-foreground transition-colors outline-none sm:h-6 sm:px-2.5",
                                "hover:text-foreground focus-visible:ring-[3px] focus-visible:ring-ring/50",
                                "disabled:pointer-events-none disabled:opacity-50",
                                "data-[state=checked]:bg-card data-[state=checked]:text-foreground data-[state=checked]:shadow-sm",
                                className)}
                              {...props} />
  );
}

export { Segmented, SegmentedItem };
