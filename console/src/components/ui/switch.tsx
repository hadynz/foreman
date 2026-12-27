import * as React from "react";
import * as SwitchPrimitive from "@radix-ui/react-switch";
import { cn } from "../../lib/utils";

function Switch({ className, ...props }: React.ComponentProps<typeof SwitchPrimitive.Root>) {
  return (
    <SwitchPrimitive.Root data-slot="switch"
                          className={cn(
                            "peer inline-flex h-6 w-10 shrink-0 items-center rounded-full border border-transparent transition-all outline-none sm:h-5 sm:w-8",
                            "focus-visible:border-ring focus-visible:ring-[3px] focus-visible:ring-ring/50",
                            "disabled:cursor-not-allowed disabled:opacity-50",
                            "data-[state=checked]:bg-action data-[state=unchecked]:bg-muted-foreground/40",
                            className)}
                          {...props}>
      <SwitchPrimitive.Thumb data-slot="switch-thumb"
                             className="pointer-events-none block size-5 rounded-full bg-card ring-0 transition-transform data-[state=checked]:translate-x-[calc(100%-3px)] data-[state=unchecked]:translate-x-px sm:size-4" />
    </SwitchPrimitive.Root>
  );
}

export { Switch };
