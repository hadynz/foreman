/* A choice from a list that can grow without bound, such as repositories or projects: a button that says what is chosen,
   and a list to choose from with a field that narrows it as you type.

     <SearchSelect title="Repository" value={repo} onChange={setRepo} options={[{ value, label, note }]} />
     <SearchSelect multiple title="Repositories" value={repos} onChange={setRepos} options={…} />

   From 640px the list opens under its button; on a phone it is a sheet from the bottom. Either way it is a dialog of
   its own, so it works over another dialog: Escape closes only the list, and the focus goes back to the button.
   In the search field the arrow keys move through the list and Enter chooses. With `multiple`, choosing ticks an
   option and the list stays open until Done. A short, fixed list stays a plain `Select`. */
import * as React from "react";
import { CheckIcon, ChevronDownIcon } from "lucide-react";
import { useMedia } from "../../lib/use-media";
import { usePopupPosition } from "../../lib/use-popup-position";
import { cn } from "../../lib/utils";
import { Button } from "./button";
import { Dialog, DialogFrame, DialogTitle } from "./dialog";
import { Drawer, DrawerContent, DrawerHeader, DrawerTitle } from "./drawer";
import { OptionSearch } from "./option-list";

/** `note`: a muted line under the label, which the search also looks in. `tag`: a word at the far right. */
export type SearchOption = { value: string; label: string; note?: string; tag?: string; disabled?: boolean };

type Shared = {
  options: SearchOption[];
  title: string;             // what is chosen, in a word or two: the list's name, and the sheet's heading on a phone
  placeholder?: string;      // what the button says with nothing chosen
  search?: string;           // what the search field says while it is empty
  none?: string;             // what the list says when nothing matches
  id?: string;
  labelledBy?: string;       // the element that names the button; left out, `title` does
  describedBy?: string;
  disabled?: boolean;
  size?: "default" | "chip"; // "chip" is a filter above a list, as for `SelectTrigger`
  className?: string;        // the button's, such as its width
};
type One = { multiple?: false; value: string; onChange: (value: string) => void };
type Many = { multiple: true; value: string[]; onChange: (value: string[]) => void };

const WIDE = "(min-width: 640px)"; // Tailwind's `sm`: from here the list opens under its button
const MOST = 100;  // how many options are in the list at once; the rest are found by typing

function SearchSelect(props: Shared & (One | Many)) {
  const {
    options, title, placeholder = "Choose", search = "Search", none = "Nothing matches.", id, labelledBy, describedBy,
    disabled, size = "default", className,
  } = props;
  const wide = useMedia(WIDE);
  const own = React.useId();
  const button = React.useRef<HTMLButtonElement>(null);
  const [open, setOpen] = React.useState(false);
  const place = usePopupPosition(open && wide, button, 288, 352, 240);
  const chosen = props.multiple ? props.value : props.value ? [props.value] : [];
  const labels = chosen.map((value) => options.find((option) => option.value === value)?.label ?? value);
  const says = labels.length === 0 ? placeholder : labels.length <= 2 ? labels.join(", ") : `${labels.length} chosen`;

  function choose(option: SearchOption) {
    if (option.disabled) return;
    if (props.multiple) {
      const { value, onChange } = props;
      onChange(value.includes(option.value) ? value.filter((v) => v !== option.value) : [...value, option.value]);
    } else {
      setOpen(false);
      if (option.value !== props.value) props.onChange(option.value);
    }
  }

  // There is no trigger of the dialog's own, so the focus is sent back to the button by hand.
  const back = (e: Event) => {
    e.preventDefault();
    button.current?.focus();
  };
  const list = (
    <Finder options={options} chosen={chosen} multiple={props.multiple === true} title={title} search={search} none={none}
            onChoose={choose} onDone={() => setOpen(false)} />
  );
  return (
    <>
      <button ref={button} type="button" id={id} disabled={disabled} aria-haspopup="dialog" aria-expanded={open}
              aria-label={labelledBy ? undefined : `${title}: ${says}`}
              aria-labelledby={labelledBy ? `${labelledBy} ${own}-value` : undefined} aria-describedby={describedBy}
              data-placeholder={chosen.length === 0 ? "" : undefined}
              onClick={() => setOpen(true)}
              onKeyDown={(e) => {
                if (e.key !== "ArrowDown" && e.key !== "ArrowUp") return;
                e.preventDefault();
                setOpen(true);
              }}
              className={cn(
                "flex h-11 items-center justify-between gap-2 rounded-md border border-input bg-card px-3 text-left text-base text-foreground outline-none",
                size === "chip" ? "w-fit max-w-full min-w-0 border-dashed sm:h-6 sm:gap-1 sm:px-2 sm:text-sm" : "w-full sm:h-8 sm:px-2.5",
                "focus-visible:border-ring focus-visible:ring-[3px] focus-visible:ring-ring/50",
                "disabled:cursor-not-allowed disabled:opacity-50 data-[placeholder]:text-muted-foreground",
                className)}>
        <span id={`${own}-value`} className="min-w-0 truncate">{says}</span>
        <ChevronDownIcon className="size-4 shrink-0 text-muted-foreground sm:size-3.5" aria-hidden />
      </button>
      {wide ? (
        <Dialog open={open} onOpenChange={setOpen}>
          <DialogFrame dim={false} aria-describedby={undefined} style={place} onCloseAutoFocus={back}
                       className="flex flex-col overflow-hidden rounded-md border border-border bg-popover text-popover-foreground shadow-md">
            <DialogTitle className="sr-only">{title}</DialogTitle>
            {list}
          </DialogFrame>
        </Dialog>
      ) : (
        <Drawer open={open} onOpenChange={setOpen}>
          <DrawerContent aria-describedby={undefined} onCloseAutoFocus={back}>
            <DrawerHeader className="pb-2"><DrawerTitle>{title}</DrawerTitle></DrawerHeader>
            <div className="flex min-h-0 flex-1 flex-col border-t border-border pb-[env(safe-area-inset-bottom)]">{list}</div>
          </DrawerContent>
        </Drawer>
      )}
    </>
  );
}

/** What is inside the list: the search field, the options that match, and a line that says when none does. It is
    made when the list opens, so every opening starts with an empty search and the chosen option in view. */
function Finder({ options, chosen, multiple, title, search, none, onChoose, onDone }: {
  options: SearchOption[]; chosen: string[]; multiple: boolean; title: string; search: string; none: string;
  onChoose: (option: SearchOption) => void; onDone: () => void;
}) {
  const id = React.useId();
  const list = React.useRef<HTMLUListElement>(null);
  const [query, setQuery] = React.useState("");
  const q = query.trim().toLowerCase();
  const found = React.useMemo(
    () => (q ? options.filter((option) => `${option.label} ${option.note ?? ""}`.toLowerCase().includes(q)) : options),
    [options, q]);
  const shown = found.slice(0, MOST);
  // Which option the arrow keys are on. It starts on the chosen one, and on the first after each letter typed.
  const [at, setAt] = React.useState(() => shown.findIndex((option) => chosen.includes(option.value)));
  const active = at >= 0 && at < shown.length && !shown[at].disabled ? at : shown.findIndex((option) => !option.disabled);

  React.useEffect(() => {
    list.current?.querySelector("[data-active]")?.scrollIntoView({ block: "nearest" });
  }, [active, q]);

  function move(by: 1 | -1) {
    if (active < 0) return; // nothing can be chosen
    let next = active;
    do next = (next + by + shown.length) % shown.length; while (shown[next].disabled);
    setAt(next);
  }

  function pressed(e: React.KeyboardEvent) {
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      move(e.key === "ArrowDown" ? 1 : -1);
    } else if (e.key === "Enter") {
      e.preventDefault();
      if (active >= 0) onChoose(shown[active]);
    }
  }

  const says = shown.length === 0 ? none
    : found.length > shown.length ? `Showing the first ${shown.length} of ${found.length}. Type to narrow the list.`
    : "";
  return (
    <>
      <OptionSearch className="shrink-0" role="combobox" aria-label={search} aria-expanded aria-controls={`${id}-list`} aria-autocomplete="list"
                    aria-activedescendant={active >= 0 ? `${id}-${active}` : undefined}
                    autoCapitalize="none" autoCorrect="off" placeholder={search} value={query}
                    onChange={(e) => { setQuery(e.target.value); setAt(-1); }} onKeyDown={pressed} />
      <ul ref={list} id={`${id}-list`} role="listbox" aria-label={title} aria-multiselectable={multiple || undefined}
          className="min-h-0 flex-1 overflow-y-auto p-1">
        {shown.map((option, n) => {
          const on = chosen.includes(option.value);
          return (
            <li key={option.value} id={`${id}-${n}`} role="option" aria-selected={on}
                aria-disabled={option.disabled || undefined} data-active={n === active ? "" : undefined}
                onMouseMove={() => { if (!option.disabled && n !== active) setAt(n); }}
                onMouseDown={(e) => e.preventDefault()} // the focus stays in the search field
                onClick={() => onChoose(option)}
                className={cn("flex min-h-11 cursor-default items-center gap-2 rounded-sm px-3 py-1.5 text-base sm:min-h-7 sm:px-2 sm:py-1",
                  n === active && "bg-accent", on && "font-medium", option.disabled && "opacity-50")}>
              {multiple && (
                <span aria-hidden
                      className={cn("flex size-5 shrink-0 items-center justify-center rounded-sm border border-input bg-card sm:size-4",
                        on && "border-action bg-action text-action-foreground")}>
                  {on && <CheckIcon className="size-4 sm:size-3" />}
                </span>
              )}
              <span className="min-w-0 flex-1 break-words">
                {option.label}
                {option.note && <span className="block text-sm font-normal text-muted-foreground">{option.note}</span>}
              </span>
              {option.tag && <span className="shrink-0 text-sm font-normal text-muted-foreground">{option.tag}</span>}
              {!multiple && on && <CheckIcon className="size-4 shrink-0 text-primary" aria-hidden />}
            </li>
          );
        })}
      </ul>
      {/* Always there, empty while there is nothing to say, so that a screen reader says it when it fills. */}
      <p role="status" className={cn("shrink-0 px-3 text-sm text-muted-foreground", says && "border-t border-border py-1.5")}>
        {says}
      </p>
      {multiple && (
        <div className="flex shrink-0 items-center justify-between gap-2 border-t border-border px-3 py-2">
          <p className="text-sm text-muted-foreground">{chosen.length === 0 ? "None chosen" : `${chosen.length} chosen`}</p>
          <Button onClick={onDone}>Done</Button>
        </div>
      )}
    </>
  );
}

export { SearchSelect };
