/* One responsive form for Setup. Descriptions carry data only. The page supplies the operations
   to perform, so a field can never name an arbitrary route or run code. */
import * as React from "react";
import { resolve, type Field, type Screen, type Values } from "../lib/screens";
import { useRequest } from "../lib/use-request";
import { coded } from "./code";
import { RowInput, RowSelect, RowSwitch, RowTextarea, SettingRow, SettingRows } from "./setting-row";
import { DialogForm, FormDialog } from "./setup";
import { asOwner, type Signed } from "./shell";
import { Alert } from "./ui/alert";
import { Button } from "./ui/button";
import { Input } from "./ui/input";

type Action = (values: Values) => Promise<React.ReactNode | void>;
type Props = {
  signed: Signed; screen: Screen; open: boolean; onOpenChange: (open: boolean) => void;
  submit: Action; alternative?: Action;
};

export function DescribedDrawer(props: Props) {
  const { screen, open, onOpenChange } = props;
  return (
    <FormDialog open={open} onOpenChange={onOpenChange} title={screen.title} description={screen.description}>
      <Form {...props} />
    </FormDialog>
  );
}

function useFields(fields: Field[]) {
  const [entered, setEntered] = React.useState<Values>({});
  const { shown, values, missing } = resolve(fields, entered);
  function change(field: Field, value: string) {
    if (values[field.name] === value) return;
    const next = { ...values, [field.name]: value };
    // What was pasted for one provider must never be sent to another, even if the field names match.
    if (field.kind === "choice") {
      for (const other of shown) if (other.kind === "secret") delete next[other.name];
    }
    setEntered(next);
  }
  return { shown, values, missing, change };
}

function Form({ screen, signed, onOpenChange, submit, alternative }: Props) {
  const main = useFields(screen.fields);
  const other = useFields(screen.alternative?.fields ?? []);
  const send = useRequest();
  const extra = useRequest();
  const busy = send.busy || extra.busy;
  const [result, setResult] = React.useState<React.ReactNode>();
  const close = () => onOpenChange(false);
  const run = (action: Action, form: typeof main, request: typeof send) => {
    if (form.missing || busy) return;
    request.run(() => asOwner(signed, async () => {
      const message = await action(form.values);
      if (message) setResult(message);
      else close();
    }));
  };
  if (result || screen.empty) {
    return (
      <DialogForm onClose={close}>
        {result || <p className="text-sm text-muted-foreground">{screen.empty}</p>}
      </DialogForm>
    );
  }
  const alt = screen.alternative;
  return (
    <DialogForm submit={screen.submit} submitting={screen.submitting} busy={send.busy} holding={extra.busy}
                cannot={main.missing} onClose={close} onSubmit={() => run(submit, main, send)}>
      {screen.note && <p className="text-sm text-muted-foreground">{coded(screen.note)}</p>}
      <Fields form={main} disabled={busy} />
      {send.error && <Alert variant="destructive">{send.error}</Alert>}
      {send.busy && screen.waiting && <p className="text-sm text-muted-foreground">{screen.waiting}</p>}
      {alt && alternative && (
        <details className="border-t border-border pt-3">
          <summary className="cursor-pointer text-sm font-medium text-primary">{alt.title}</summary>
          <p className="mt-2 text-sm text-muted-foreground">{coded(alt.description)}</p>
          {/* Enter on a single-line field belongs to the alternative, never the main action. */}
          <div className="mt-3 space-y-3" onKeyDown={(e) => {
            if (e.key !== "Enter" || !(e.target instanceof HTMLInputElement)) return;
            e.preventDefault();
            run(alternative, other, extra);
          }}>
            <Fields form={other} disabled={busy} />
            {extra.error && <Alert variant="destructive">{extra.error}</Alert>}
            <Button variant="outline" size="lg" className="w-full sm:w-auto" busy={extra.busy}
                    disabled={other.missing || send.busy} onClick={() => run(alternative, other, extra)}>
              {extra.busy ? alt.submitting : alt.submit}
            </Button>
          </div>
        </details>
      )}
    </DialogForm>
  );
}

function Fields({ form, disabled }: { form: ReturnType<typeof useFields>; disabled: boolean }) {
  if (!form.shown.length) return null;
  return (
    <>
      <SettingRows>
        {form.shown.map((field) => (
          <Control key={field.name} field={field} value={form.values[field.name]} disabled={disabled}
                   change={(value) => form.change(field, value)} />
        ))}
      </SettingRows>
      {form.shown.map((f) => f.warning && <p key={f.name} className="text-sm text-warn">{f.warning}</p>)}
    </>
  );
}

function Control({ field, value, change, disabled }: {
  field: Field; value: string; change: (value: string) => void; disabled: boolean;
}) {
  const id = React.useId();
  const hint = field.numbered ? (
    <ol className="list-decimal space-y-0.5 pl-5">
      {field.description.split("\n").map((step) => <li key={step}>{coded(step)}</li>)}
    </ol>
  ) : field.description;
  const row = { label: field.label, hint };
  const input = { value, disabled, placeholder: field.placeholder, maxLength: field.max_length,
    onChange: (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) => change(e.target.value) };
  switch (field.kind) {
    case "choice":
      return <RowSelect {...row} value={value} disabled={disabled} onChange={change}
                        options={field.options ?? []} search={field.search} />;
    case "switch":
      return <RowSwitch {...row} checked={value === "true"} disabled={disabled} onChange={(v) => change(String(v))} />;
    case "long_text":
    case "patterns":
      return <RowTextarea {...row} {...input} rows={field.rows ?? 4} autoComplete="off" spellCheck={false} className="font-mono" />;
    case "secret":
      return (
        <SettingRow id={id} htmlFor={id} {...row} wide>
          <Input id={id} {...input} type="password" autoComplete="new-password" aria-describedby={`${id}-hint`} className="sm:h-7" />
        </SettingRow>
      );
    case "number":
      return <RowInput {...row} {...input} type="number" min={field.min} max={field.max} />;
    case "text":
      return <RowInput {...row} {...input} inputMode={field.numeric ? "numeric" : undefined} autoComplete="off" />;
  }
}
