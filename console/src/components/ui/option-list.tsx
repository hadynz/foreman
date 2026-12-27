import * as React from "react";
import * as RadioGroupPrimitive from "@radix-ui/react-radio-group";
import { CheckIcon, SearchIcon } from "lucide-react";
import { cn } from "../../lib/utils";

/* A choice of one from a list that may be long: one row each, the chosen one ticked. To a screen reader it is a group
   of radio buttons, and the arrow keys move the choice. `OptionSearch` is the field above it that narrows the list;
   the caller does the narrowing. */
function OptionList({ className, ...props }: React.ComponentProps<typeof RadioGroupPrimitive.Root>) {
  return <RadioGroupPrimitive.Root data-slot="option-list" className={cn("flex flex-col gap-0.5", className)} {...props} />;
}

function OptionItem({ className, children, ...props }: React.ComponentProps<typeof RadioGroupPrimitive.Item>) {
  return (
    <RadioGroupPrimitive.Item data-slot="option-item"
                              className={cn(
                                "flex min-h-11 w-full items-center justify-between gap-2 rounded-sm px-3 py-2 text-left text-sm outline-none sm:min-h-8 sm:px-2 sm:py-1 sm:text-base",
                                "hover:bg-accent focus-visible:ring-[3px] focus-visible:ring-ring/50",
                                "disabled:pointer-events-none disabled:opacity-50",
                                "data-[state=checked]:bg-accent data-[state=checked]:font-medium",
                                className)}
                              {...props}>
      <span className="min-w-0 flex-1 break-words">{children}</span>
      <RadioGroupPrimitive.Indicator data-slot="option-item-indicator" className="shrink-0 text-primary">
        <CheckIcon className="size-4" />
      </RadioGroupPrimitive.Indicator>
    </RadioGroupPrimitive.Item>
  );
}

function OptionSearch({ className, ...props }: React.ComponentProps<"input">) {
  return (
    <label data-slot="option-search" className={cn("flex h-11 items-center gap-2 border-b border-border px-3 text-muted-foreground sm:h-8 sm:px-2.5", className)}>
      <SearchIcon aria-hidden className="size-4 shrink-0" />
      <input type="search" autoComplete="off" spellCheck={false}
             className="h-full min-w-0 flex-1 bg-transparent text-base text-foreground outline-none placeholder:text-muted-foreground [&::-webkit-search-cancel-button]:hidden"
             {...props} />
    </label>
  );
}

export { OptionItem, OptionList, OptionSearch };
