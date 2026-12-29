/* A control with its label above it: what a form on a page of its own is made of, such as a new ticket. A setting,
   and a form opened from a page of Setup, is made of rows instead (`setting-row`).

   Every field has a `hint`: one plain sentence under the control saying what it is for or what to put there. What
   it holds in backticks shows as code (`code`). */
import * as React from "react";
import { cn } from "../lib/utils";
import { coded } from "./code";
import { Checkbox } from "./ui/checkbox";
import { Input } from "./ui/input";
import { Label } from "./ui/label";
import { SearchSelect } from "./ui/search-select";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "./ui/select";
import { Textarea } from "./ui/textarea";

type Labelled = {
  label: string;
  note?: string;             // a word after the label, such as "optional"
  hint?: React.ReactNode;    // a line under the control saying what it is for
};

/** The words above a control. */
export function FieldLabel({ label, note, className, ...props }: React.ComponentProps<typeof Label> & Omit<Labelled, "hint">) {
  return (
    <Label className={cn("mb-1", className)} {...props}>
      {label}{note && <span className="font-normal text-muted-foreground"> ({note})</span>}
    </Label>
  );
}

/** The line under a control that says what it is for. */
export function FieldHint({ id, children }: { id: string; children: React.ReactNode }) {
  return <p id={id} className="mt-1 text-sm break-words text-muted-foreground">{coded(children)}</p>;
}

/** An input with its label above it. */
export function Field({ label, note, hint, ...props }: React.ComponentProps<typeof Input> & Labelled) {
  const id = React.useId();
  return (
    <div>
      <FieldLabel htmlFor={id} label={label} note={note} />
      <Input id={id} aria-describedby={hint ? `${id}-hint` : undefined} {...props} />
      {hint && <FieldHint id={`${id}-hint`}>{hint}</FieldHint>}
    </div>
  );
}

/** A text area with its label above it. */
export function TextField({ label, note, hint, above, ...props }: React.ComponentProps<typeof Textarea> & Labelled & {
  above?: React.ReactNode; // laid over the top of the box, inside its border: pictures pasted into it
}) {
  const id = React.useId();
  return (
    <div>
      <FieldLabel htmlFor={id} label={label} note={note} />
      {above !== undefined ? (
        <div className="relative">
          {above}
          <Textarea id={id} aria-describedby={hint ? `${id}-hint` : undefined} {...props} />
        </div>
      ) : <Textarea id={id} aria-describedby={hint ? `${id}-hint` : undefined} {...props} />}
      {hint && <FieldHint id={`${id}-hint`}>{hint}</FieldHint>}
    </div>
  );
}

type Toggle = {
  label: string;
  hint?: React.ReactNode;    // a line under the label saying what the choice does
  checked: boolean;
  onChange: (checked: boolean) => void;
  disabled?: boolean;
};

/** A checkbox with its label beside it: one of a form's choices. */
export function CheckField({ label, hint, checked, onChange, disabled }: Toggle) {
  const id = React.useId();
  return (
    <div className="flex items-start gap-3 sm:gap-2">
      <Checkbox id={id} className="sm:mt-0.5" checked={checked} disabled={disabled}
                aria-describedby={hint ? `${id}-hint` : undefined}
                onCheckedChange={(next) => onChange(next === true)} />
      <div className="min-w-0">
        <Label htmlFor={id}>{label}</Label>
        {hint && <p id={`${id}-hint`} className="text-sm break-words text-muted-foreground">{coded(hint)}</p>}
      </div>
    </div>
  );
}

/** A choice of one from a list, with its label above it. With `value` empty, `placeholder` shows and nothing is
    chosen. No option's value may be empty. `search`: the list can grow without bound, such as the projects, so it
    is one that narrows as you type; the word says what it holds, for the search field ("projects"). */
export function SelectField({ label, note, hint, value, onChange, options, placeholder, required, disabled, search }: Labelled & {
  value: string;
  onChange: (value: string) => void;
  options: { value: string; label: string; disabled?: boolean }[];
  placeholder?: string;
  required?: boolean;
  disabled?: boolean;
  search?: string;
}) {
  const id = React.useId();
  const described = hint ? `${id}-hint` : undefined;
  return (
    <div className="relative">
      <FieldLabel id={`${id}-label`} htmlFor={id} label={label} note={note} />
      {search ? (
        <>
          <SearchSelect id={id} labelledBy={`${id}-label`} describedBy={described} title={label} search={`Search ${search}`}
                        value={value} onChange={onChange} options={options} placeholder={placeholder} disabled={disabled} />
          {/* What the form's own check looks at, so that a choice that is required and not made stops the form, and
              the browser says so beside the button. It is not seen. */}
          {required && (
            <input tabIndex={-1} aria-hidden required value={value} onChange={() => {}}
                   className="pointer-events-none absolute top-12 left-4 size-px opacity-0" />
          )}
        </>
      ) : (
        <Select value={value} onValueChange={onChange} required={required} disabled={disabled}>
          <SelectTrigger id={id} aria-describedby={described}><SelectValue placeholder={placeholder} /></SelectTrigger>
          <SelectContent>
            {options.map((option) => (
              <SelectItem key={option.value} value={option.value} disabled={option.disabled}>{option.label}</SelectItem>
            ))}
          </SelectContent>
        </Select>
      )}
      {hint && <FieldHint id={`${id}-hint`}>{hint}</FieldHint>}
    </div>
  );
}
