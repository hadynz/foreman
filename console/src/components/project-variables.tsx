import * as React from "react";
import { TriangleAlertIcon } from "lucide-react";
import { api, type Project } from "../lib/api";
import { useLoaded } from "../lib/use-loaded";
import { Loaded } from "./loaded";
import { useRequest } from "../lib/use-request";
import { ConfirmationProvider, ConfirmationSlot, useDismissConfirmation } from "./confirmation";
import { SettingRow, SettingRows } from "./setting-row";
import { AddButton, DialogForm, FormDialog, Remove } from "./setup";
import { asOwner, type Signed } from "./shell";
import { Alert } from "./ui/alert";
import { Button } from "./ui/button";
import { Input } from "./ui/input";
import { SectionHeader } from "./ui/list";
import { RowButton } from "./ui/row-button";
import { Textarea } from "./ui/textarea";

type Props = { project: Project; signed: Signed };
type FormProps = Props & { onChanged: () => void };

const changed = new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "medium" });

function Warning() {
  return (
    <p className="flex gap-2 text-sm text-warn">
      <TriangleAlertIcon aria-hidden className="mt-0.5 size-4 shrink-0 sm:size-3.5" />
      Agents on this project can read these values. Use test credentials only. Never use production credentials.
    </p>
  );
}

export function ProjectVariables(props: Props) {
  const read = React.useCallback(() => api.projectVariables(props.project.id), [props.project.id]);
  const result = useLoaded(read, props.signed.onSignedOut, ["projects"]);
  return (
    <ConfirmationProvider>
      <Loaded from={result}>
        {({ variables }) => <Variables {...props} variables={variables} onChanged={result.reload} />}
      </Loaded>
    </ConfirmationProvider>
  );
}

function Variables({ project, signed, onChanged, variables }: FormProps & {
  variables: { name: string; updated_at: string }[];
}) {
  const [editing, setEditing] = React.useState<string | null>(null); // empty name for a new variable
  const remove = useRequest();
  const dismiss = useDismissConfirmation();
  function open(name: string) {
    dismiss();
    remove.setError(null);
    setEditing(name);
  }
  return (
    <section className="max-w-160 space-y-2">
      <SectionHeader title="Environment variables" count={variables.length} of="variables">
        <AddButton className="ml-auto max-[370px]:w-full" onClick={() => open("")}>Add variable</AddButton>
      </SectionHeader>
      <p className="text-sm text-muted-foreground">
        Changes take effect on the next turn in every repository in this project. A running turn keeps its current values.
      </p>
      <ConfirmationSlot />
      {remove.error && <Alert variant="destructive">{remove.error}</Alert>}
      <SettingRows>
        {!variables.length && (
          <div className="px-3 py-5 text-center text-sm">
            <p className="font-medium">No environment variables yet.</p>
            <p className="text-muted-foreground">Add a variable to share it with this project’s agents.</p>
          </div>
        )}
        {variables.map(({ name, updated_at }) => (
          <SettingRow key={name} label={<span className="font-mono break-all">{name}</span>}
                      hint={<>Changed <time dateTime={updated_at}>{changed.format(new Date(updated_at))}</time></>}>
            <RowButton action="edit" label={`Replace value for ${name}`} onClick={() => open(name)} />
            <Remove what={name} request={remove} done={`${name} removed.`}
                    description="From the next turn, agents on this project will no longer receive this variable. A running turn keeps its current value."
                    onRemove={() => asOwner(signed, async () => {
                      await api.removeVariable(project.id, name);
                      onChanged();
                    })} />
          </SettingRow>
        ))}
      </SettingRows>
      <Warning />
      <FormDialog open={editing !== null} onOpenChange={(next) => { if (!next) setEditing(null); }}
                  title={editing ? `Replace value for ${editing}` : "Add environment variable"}
                  description={`${project.name} · All repositories · From the next turn`}>
        {editing !== null && <VariableForm project={project} signed={signed} original={editing}
                                          onClose={() => setEditing(null)} onChanged={onChanged} />}
      </FormDialog>
    </section>
  );
}

/** A replacement starts blank. Only this form ever holds the new value. */
function VariableForm({ project, signed, original, onClose, onChanged }: FormProps & { original: string; onClose: () => void }) {
  const save = useRequest();
  const [name, setName] = React.useState(original);
  const [value, setValue] = React.useState("");
  const [show, setShow] = React.useState(false);
  const id = React.useId();
  const input = { autoComplete: "off", autoCapitalize: "none", autoCorrect: "off", spellCheck: false, disabled: save.busy };
  return (
    <DialogForm submit={original ? "Replace value" : "Add variable"} submitting="Saving…" busy={save.busy}
                onClose={onClose} onSubmit={() => save.run(() => asOwner(signed, async () => {
                  await api.saveVariable(project.id, name, value, Boolean(original));
                  onChanged();
                  onClose();
                }), original ? `Value replaced for ${name}.` : `${name} added.`)}>
      <Warning />
      <SettingRows>
        {!original && (
          <SettingRow wide label="Name" id={id} htmlFor={id}
                      hint="Use letters, digits and underscores. Start with a letter or underscore.">
            <Input {...input} id={id} value={name} aria-describedby={`${id}-hint`} placeholder="TEST_LOGIN"
                   className="font-mono" onChange={(e) => { setName(e.target.value); save.setError(null); }} />
            {save.error && <Alert className="mt-2" variant="destructive">{save.error}</Alert>}
          </SettingRow>
        )}
        <SettingRow wide label={original ? "New value" : "Value"} id={id + "-value"} htmlFor={id + "-value"}
                    hint="Line breaks are kept. You won’t see the value again after saving."
                    aside={<Button variant="link" size="sm" aria-pressed={show} aria-controls={id + "-value"}
                                   onClick={() => setShow(!show)}>{show ? "Hide" : "Show"}</Button>}>
          <Textarea {...input} id={id + "-value"} aria-describedby={id + "-value-hint"} rows={3}
                    className={show ? "font-mono" : "font-mono [-webkit-text-security:disc]"}
                    value={value} onChange={(e) => setValue(e.target.value)} />
        </SettingRow>
      </SettingRows>
      {original && save.error && <Alert variant="destructive">{save.error}</Alert>}
    </DialogForm>
  );
}
