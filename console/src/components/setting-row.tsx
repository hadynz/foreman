/* One row per setting: what every page of Setup is made of, and every form opened from one.

     <SettingGroup title="Queue">
       <SavedSwitch label="Pause the queue" hint="No new work starts." value={…} onSave={…} />
       <SavedNumber label="Slots" hint="How many sessions may work at once." value={…} onSave={…} />
     </SettingGroup>

   A row has the setting's name and one line saying what it does at the left, and its control at the right. Rows are
   divided by hairlines inside a frame, and a group of them sits under a short heading. A control too wide for that,
   such as a text area, goes under its name in the same row (`wide`). On a phone a switch, a number and a short
   choice stay at the right, and a text field drops under its name (`drop`).

   There are two families of control. `Saved…` is a setting that saves itself: a switch or a choice when it is
   chosen, a number or text when the field is left or Enter is pressed. If the Engine refuses, its sentence shows on
   the row and the old value comes back. `Row…` is one field of a form that has a button of its own, such as the
   form that adds a machine: it holds what was typed and saves nothing.

   Every row has a hint: one plain sentence saying what the setting is for or what to put there. What a hint, or a
   refusal, holds in backticks shows as code (`code`). A choice from a list that can grow without bound, such as
   repositories, takes `search` and is then a list that narrows as you type (`ui/search-select`). */
import * as React from "react";
import { cn } from "../lib/utils";
import { coded } from "./code";
import { Input } from "./ui/input";
import { Label } from "./ui/label";
import { SectionHeader } from "./ui/list";
import { SearchSelect } from "./ui/search-select";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "./ui/select";
import { Switch } from "./ui/switch";
import { Textarea } from "./ui/textarea";

/** The frame round a group's rows, with a hairline between them. */
export function SettingRows({ className, ...props }: React.ComponentProps<"div">) {
  return (
    <div data-slot="setting-rows"
         className={cn("divide-y divide-border rounded-md border border-border bg-card", className)} {...props} />
  );
}

/** A group of rows under its heading. `note`: a few words at the right of the heading, such as when a change takes
    effect. `level` 3: inside something that has a heading already, such as a dialog. */
export function SettingGroup({ title, note, count, of, level = 2, className, children }: {
  title: React.ReactNode; note?: React.ReactNode; count?: number; of?: string; level?: 2 | 3; className?: string;
  children: React.ReactNode;
}) {
  return (
    <section data-slot="setting-group" className={cn("max-w-160", className)}>
      <SectionHeader title={title} count={count} of={of} level={level}>
        {note && <span className="ml-auto text-sm text-muted-foreground">{note}</span>}
      </SectionHeader>
      <SettingRows>{children}</SettingRows>
    </section>
  );
}

/** One row: the name and what it does at the left, the control (`children`) at the right.
    `id`: the name's element is `${id}-label` and the line under it `${id}-hint`, for a control to point at.
    `htmlFor`: the control the name belongs to; left out, the name is plain words.
    `wide`: the control goes under the name. `drop`: it does so on a phone only.
    `aside`: a word at the far end of the name's line, for a wide row.
    `error`: why the last change was refused, in the Engine's words. */
export function SettingRow({ label, hint, error, id, htmlFor, wide, drop, aside, className, children }: {
  label: React.ReactNode; hint?: React.ReactNode; error?: string | null; id?: string; htmlFor?: string;
  wide?: boolean; drop?: boolean; aside?: React.ReactNode; className?: string; children?: React.ReactNode;
}) {
  const name = "min-w-0 text-base leading-5 font-medium break-words";
  const named = htmlFor
    ? <Label id={id && `${id}-label`} htmlFor={htmlFor} className={name}>{label}</Label>
    : <p id={id && `${id}-label`} className={name}>{label}</p>;
  return (
    <div data-slot="setting-row" className={cn("px-3 py-2", className)}>
      <div className={cn("flex min-h-7 gap-x-3.5 gap-y-1.5",
        wide ? "flex-col" : drop ? "flex-col sm:flex-row sm:items-center" : "items-center")}>
        {/* Beside its control the name takes the room that is left; over it, only its own height. */}
        <div className={cn("min-w-0", !wide && (drop ? "sm:flex-1" : "flex-1"))}>
          {aside === undefined ? named : (
            <div className="flex items-baseline justify-between gap-2">
              {named}
              <span className="shrink-0 text-muted-foreground">{aside}</span>
            </div>
          )}
          {hint && <div id={id && `${id}-hint`} className="text-sm break-words text-muted-foreground">{coded(hint)}</div>}
        </div>
        {children !== undefined && children !== null && children !== false && (
          wide ? <div className="min-w-0">{children}</div> : (
            <div className={cn("flex min-w-0 items-center gap-1.5 text-sm text-muted-foreground",
              drop ? "sm:max-w-[60%] sm:shrink-0" : "max-w-[60%] shrink-0")}>
              {children}
            </div>
          )
        )}
      </div>
      {error && <p role="alert" className="mt-1 text-sm break-words text-destructive">{coded(error)}</p>}
    </div>
  );
}

type Named = { label: React.ReactNode; hint?: React.ReactNode };
type Option = { value: string; label: string; disabled?: boolean };
const nameOf = (label: React.ReactNode) => (typeof label === "string" ? label : "Choose");

const short = "sm:h-7";                      // a control in a row, from 640px
const numberWidth = "w-20 text-right";
const textWidth = "sm:w-56";

/* `search`: the list can grow without bound, so it is searched. The word is what it holds, for the search field:
   "repositories". `title`: the row's name, which names the list. */
function Choices({ id, described, value, onChange, options, placeholder, required, disabled, drop, search, title }: {
  id: string; described?: string; value: string; onChange: (value: string) => void; options: Option[];
  placeholder?: string; required?: boolean; disabled?: boolean; drop?: boolean; search?: string; title: string;
}) {
  const width = drop ? "sm:w-64" : "w-auto max-w-full min-w-24";
  if (search) {
    return (
      <SearchSelect id={id} labelledBy={`${id}-label`} describedBy={described} title={title} search={`Search ${search}`}
                    value={value} onChange={onChange} options={options} placeholder={placeholder} disabled={disabled}
                    className={cn(short, width)} />
    );
  }
  return (
    <Select value={value} onValueChange={onChange} required={required} disabled={disabled}>
      <SelectTrigger id={id} aria-describedby={described}
                     className={cn(short, width)}>
        <SelectValue placeholder={placeholder} />
      </SelectTrigger>
      <SelectContent>
        {options.map((option) => (
          <SelectItem key={option.value} value={option.value} disabled={option.disabled}>{option.label}</SelectItem>
        ))}
      </SelectContent>
    </Select>
  );
}

/* ---- A field of a form that has a button of its own ------------------------------------------------------------ */

/** A text or number field in a row. `unit`: a word after a number, such as "min". */
export function RowInput({ label, hint, error, unit, className, ...props }:
  Named & { error?: string | null; unit?: string } & React.ComponentProps<typeof Input>) {
  const id = React.useId();
  const number = props.type === "number";
  return (
    <SettingRow id={id} htmlFor={id} label={label} hint={hint} error={error} drop={!number}>
      <Input id={id} aria-describedby={hint ? `${id}-hint` : undefined}
             className={cn(short, number ? numberWidth : textWidth, className)} {...props} />
      {unit && <span className="shrink-0">{unit}</span>}
    </SettingRow>
  );
}

/** A choice of one from a list, in a row. With `value` empty, `placeholder` shows and nothing is chosen. No option's
    value may be empty. `drop`: what is chosen is long, such as a repository's name. `search`: the list can grow
    without bound, so it is searched; the word says what it holds ("repositories"). */
export function RowSelect({ label, hint, error, drop, ...choices }: Named & {
  error?: string | null; value: string; onChange: (value: string) => void; options: Option[]; placeholder?: string;
  required?: boolean; disabled?: boolean; drop?: boolean; search?: string;
}) {
  const id = React.useId();
  return (
    <SettingRow id={id} htmlFor={id} label={label} hint={hint} error={error} drop={drop}>
      <Choices id={id} described={hint ? `${id}-hint` : undefined} drop={drop} title={nameOf(label)} {...choices} />
    </SettingRow>
  );
}

/** A switch in a row: one of a form's choices, kept until the form is sent. */
export function RowSwitch({ label, hint, checked, onChange, disabled }: Named & {
  checked: boolean; onChange: (checked: boolean) => void; disabled?: boolean;
}) {
  const id = React.useId();
  return (
    <SettingRow id={id} htmlFor={id} label={label} hint={hint}>
      <Switch id={id} checked={checked} disabled={disabled} aria-describedby={hint ? `${id}-hint` : undefined}
              onCheckedChange={onChange} />
    </SettingRow>
  );
}

/** A text area under its name, in a row. */
export function RowTextarea({ label, hint, error, ...props }:
  Named & { error?: string | null } & React.ComponentProps<typeof Textarea>) {
  const id = React.useId();
  return (
    <SettingRow id={id} htmlFor={id} label={label} hint={hint} error={error} wide>
      <Textarea id={id} aria-describedby={hint ? `${id}-hint` : undefined} {...props} />
    </SettingRow>
  );
}

/* ---- A setting that saves itself -------------------------------------------------------------------------------- */

type Saves<T> = Named & {
  value: T;                                    // what the Engine has
  onSave: (next: T) => Promise<unknown>;       // save it; a refusal is thrown, and its words show on the row
  disabled?: boolean;
};

const SAVED_FOR = 2000; // how long a row says "Saved", in milliseconds

/** What a row that saves itself shows: the new value from the moment it is chosen, and the old one again if the
    Engine refuses it. One save at a time. `change` answers whether it was saved. */
function useSaving<T>(saved: T, save: (next: T) => Promise<unknown>) {
  const [shown, setShown] = React.useState(saved);
  const [error, setError] = React.useState<string | null>(null);
  const [busy, setBusy] = React.useState(false);
  const [done, setDone] = React.useState(false);
  const running = React.useRef(false);
  // What the Engine has changed, here or on another device: show that, unless a save of this row is on its way.
  React.useEffect(() => {
    if (!running.current) setShown(saved);
  }, [saved]);
  React.useEffect(() => {
    if (!done) return;
    const timer = window.setTimeout(() => setDone(false), SAVED_FOR);
    return () => window.clearTimeout(timer);
  }, [done]);

  async function change(next: T) {
    if (running.current) return false;
    running.current = true;
    setBusy(true);
    setError(null);
    setDone(false);
    setShown(next);
    try {
      await save(next);
      setDone(true);
      return true;
    } catch (e) {
      setShown(saved);
      setError(e instanceof Error ? e.message : String(e));
      return false;
    } finally {
      running.current = false;
      setBusy(false);
    }
  }
  return { shown, error, setError, busy, done, change };
}

/** The word a row says once its change is saved. It is always there, empty, so that a screen reader says it when it
    fills. `saving`: what it says meanwhile, for a save that takes seconds. */
function SavedMark({ on, saving }: { on: { busy: boolean; done: boolean }; saving?: string }) {
  return <span role="status" className="shrink-0 text-xs">{on.busy ? saving ?? "" : on.done ? "Saved" : ""}</span>;
}

/** The text of a field that saves when it is left, or when Enter is pressed (`lines`: Enter is a new line). Escape
    puts back what the Engine has. `read`: what the text means, or null when it means nothing, which puts the old
    text back too. */
function useTyped<T>(on: ReturnType<typeof useSaving<T>>, write: (value: T) => string, read: (text: string) => T | null,
  lines = false) {
  const shown = write(on.shown);
  const [text, setText] = React.useState(shown);
  React.useEffect(() => setText(shown), [shown]);
  async function commit() {
    const next = read(text.trim());
    if (next === null || write(next).trim() === shown.trim()) return setText(shown);
    if (!(await on.change(next))) setText(shown);
  }
  return {
    value: text,
    onChange: (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) => {
      setText(e.target.value);
      if (on.error) on.setError(null);
    },
    onBlur: () => void commit(),
    onKeyDown: (e: React.KeyboardEvent<HTMLInputElement | HTMLTextAreaElement>) => {
      if (e.key === "Enter" && !lines) e.currentTarget.blur();
      else if (e.key === "Escape") setText(shown);
    },
  };
}

/** A switch that saves as soon as it is pressed. */
export function SavedSwitch({ label, hint, value, onSave, disabled, action }: Saves<boolean> & { action?: React.ReactNode }) {
  const id = React.useId();
  const on = useSaving(value, onSave);
  return (
    <SettingRow id={id} htmlFor={id} label={label} hint={hint} error={on.error}>
      {action}
      <SavedMark on={on} />
      <Switch id={id} checked={on.shown} disabled={disabled || on.busy}
              aria-describedby={hint ? `${id}-hint` : undefined} onCheckedChange={(next) => void on.change(next)} />
    </SettingRow>
  );
}

/** A choice of one from a list that saves as soon as it is chosen. `search`: as for `RowSelect`. */
export function SavedSelect({ label, hint, value, onSave, disabled, options, placeholder, drop, saving, search }: Saves<string> & {
  options: Option[]; placeholder?: string; drop?: boolean; saving?: string; search?: string;
}) {
  const id = React.useId();
  const on = useSaving(value, onSave);
  return (
    <SettingRow id={id} htmlFor={id} label={label} hint={hint} error={on.error} drop={drop}>
      <SavedMark on={on} saving={saving} />
      <Choices id={id} described={hint ? `${id}-hint` : undefined} value={on.shown} options={options}
               placeholder={placeholder} drop={drop} disabled={disabled || on.busy} search={search} title={nameOf(label)}
               onChange={(next) => { if (next !== on.shown) void on.change(next); }} />
    </SettingRow>
  );
}

/** A number that saves when its field is left or Enter is pressed. `unit`: a word after it, such as "min". Whether
    the number is one the setting takes is the Engine's to say. */
export function SavedNumber({ label, hint, value, onSave, disabled, unit, ...props }: Saves<number> & {
  unit?: string;
} & Pick<React.ComponentProps<"input">, "min" | "max" | "step" | "inputMode">) {
  const id = React.useId();
  const on = useSaving(value, onSave);
  const typed = useTyped(on, String, (text) => (text === "" || Number.isNaN(Number(text)) ? null : Number(text)));
  return (
    <SettingRow id={id} htmlFor={id} label={label} hint={hint} error={on.error}>
      <SavedMark on={on} />
      <Input id={id} type="number" inputMode="numeric" aria-describedby={hint ? `${id}-hint` : undefined}
             aria-invalid={on.error ? true : undefined} disabled={disabled || on.busy}
             className={cn(short, numberWidth)} {...props} {...typed} />
      {unit && <span className="shrink-0">{unit}</span>}
    </SettingRow>
  );
}

/** A line of text that saves when its field is left or Enter is pressed. `required`: an empty field puts the old
    text back. `wide`: the field goes under its name. `saving`: what the row says while a slow save runs. */
export function SavedText({ label, hint, value, onSave, disabled, required, wide, saving, className, ...props }:
  Saves<string> & { required?: boolean; wide?: boolean; saving?: string }
  & Omit<React.ComponentProps<typeof Input>, "value" | "onChange" | "onBlur" | "onKeyDown" | "disabled" | "required">) {
  const id = React.useId();
  const on = useSaving(value, onSave);
  const typed = useTyped(on, String, (text) => (required && text === "" ? null : text));
  const field = (
    <Input id={id} aria-describedby={hint ? `${id}-hint` : undefined} aria-invalid={on.error ? true : undefined}
           disabled={disabled || on.busy} className={cn(short, !wide && textWidth, className)} {...props} {...typed} />
  );
  return (
    <SettingRow id={id} htmlFor={id} label={label} hint={hint} error={on.error} wide={wide} drop={!wide}
                aside={wide ? <SavedMark on={on} saving={saving} /> : undefined}>
      {!wide && <SavedMark on={on} saving={saving} />}
      {field}
    </SettingRow>
  );
}

/** Several lines of text, under their name, saved when the field is left. */
export function SavedTextarea({ label, hint, value, onSave, disabled, ...props }: Saves<string>
  & Omit<React.ComponentProps<typeof Textarea>, "value" | "onChange" | "onBlur" | "onKeyDown" | "disabled">) {
  const id = React.useId();
  const on = useSaving(value, onSave);
  const typed = useTyped(on, String, (text) => text, true);
  return (
    <SettingRow id={id} htmlFor={id} label={label} hint={hint} error={on.error} wide aside={<SavedMark on={on} />}>
      <Textarea id={id} aria-describedby={hint ? `${id}-hint` : undefined} aria-invalid={on.error ? true : undefined}
                disabled={disabled || on.busy} {...props} {...typed} />
    </SettingRow>
  );
}
