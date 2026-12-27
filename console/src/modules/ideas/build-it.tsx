import * as React from "react";
import { ArrowRightIcon } from "lucide-react";
import { api, ApiError, ticketPath, type BuildTarget, type Ticket } from "../../lib/api";
import { Link, navigate } from "../../lib/router";
import { useLoaded } from "../../lib/use-loaded";
import { useRequest } from "../../lib/use-request";
import { FieldHint, TextField } from "../../components/fields";
import { Loaded } from "../../components/loaded";
import { asOwner, type Signed } from "../../components/shell";
import { Alert } from "../../components/ui/alert";
import { Button } from "../../components/ui/button";
import { SearchSelect } from "../../components/ui/search-select";
import {
  ResponsiveDialog, ResponsiveDialogBody, ResponsiveDialogContent, ResponsiveDialogDescription, ResponsiveDialogFooter,
  ResponsiveDialogHeader, ResponsiveDialogTitle, ResponsiveDialogTrigger,
} from "../../components/ui/responsive-dialog";

type BuildProps = { ticket: Ticket; signed: Signed; onPlan?: (plan: Ticket) => void; onChanged?: () => void };

/** One target as a choice's value: a repository of a project by its id, any other by its connection and its name. */
const targetValue = (target: BuildTarget) =>
  target.is_project && target.repo_id !== null ? `in ${target.repo_id}` : `new ${target.connection_id} ${target.repo}`;

/** Commit to the idea: the button, and the dialog (a sheet on a phone) that asks where to build it. */
export function BuildIt({ label = "Build it", ...props }: BuildProps & { label?: string }) {
  const [open, setOpen] = React.useState(false);
  const build = useRequest();
  return (
    <ResponsiveDialog open={open} onOpenChange={(next) => {
      if (build.busy) return;
      build.setError(null);
      setOpen(next);
    }}>
      <ResponsiveDialogTrigger asChild>
        {props.onPlan
          ? <button type="button">{label} <ArrowRightIcon size={14} aria-hidden /></button>
          : <Button size="lg">{label}</Button>}
      </ResponsiveDialogTrigger>
      <ResponsiveDialogContent>
        <BuildForm {...props} label={label} build={build} onCancel={() => setOpen(false)} />
      </ResponsiveDialogContent>
    </ResponsiveDialog>
  );
}

/** Which repository to build in (those of projects first), an optional note, and Confirm. A project with several
    repositories is listed once for each. The targets are read when it opens. An idea of a project opens with its
    own project and repository chosen. */
function BuildForm({ ticket, signed, onCancel, onPlan, onChanged, build, label }: BuildProps & {
  onCancel: () => void; build: ReturnType<typeof useRequest>; label: string;
}) {
  // Read once, and never on a hint or a timer: each read has the Engine ask the code host for its repositories.
  const targets = useLoaded(api.buildTargets, signed.onSignedOut);
  const [chosen, setChosen] = React.useState("");
  const [note, setNote] = React.useState("");
  const id = React.useId();
  const all = targets.data ? [...targets.data.targets].sort((a, b) => Number(b.is_project) - Number(a.is_project)) : [];
  // A project that is listed more than once has several repositories: its name alone does not say which.
  const several = (t: BuildTarget) => t.is_project && all.filter((other) => other.project_id === t.project_id).length > 1;
  // With one place to build, it is chosen already; so is the project and repository an idea of a project belongs to.
  const own = ticket.in_project && all.find((t) => t.is_project && t.repo_id === ticket.in_project?.repo_id);
  const value = chosen || (own ? targetValue(own) : all.length === 1 ? targetValue(all[0]) : "");
  const target = all.find((t) => targetValue(t) === value);

  function submit(e: React.FormEvent) {
    e.preventDefault();
    e.stopPropagation();
    if (!target) return;
    const where = target.is_project && target.project_id !== null && target.repo_id !== null
      ? { project_id: target.project_id, repo_id: target.repo_id }
      : { connection_id: target.connection_id, repo: target.repo };
    build.run(() => asOwner(signed, async () => {
      try {
        const { ticket: plan } = await api.build(ticket.id, note, where);
        if (plan?.kind !== "plan" || !Number.isInteger(plan.id) || plan.id <= 0 || plan.id === ticket.id ||
            (plan.parent_id ?? plan.parent?.id) !== ticket.id) {
          throw new Error("The plan could not be confirmed. Check the idea before trying again.");
        }
        if (onPlan) {
          onCancel();
          onPlan(plan);
        } else {
          navigate(ticketPath(plan.kind, plan.id));
        }
      } catch (e) {
        if (e instanceof ApiError && e.code === "already_built" && onChanged) {
          onCancel();
          onChanged();
        } else if (e instanceof ApiError && e.code === "no_rounds" && onPlan) {
          onCancel();
          navigate(ticketPath(ticket.kind, ticket.id));
        } else {
          throw e;
        }
      }
    }));
  }

  return (
    <form onSubmit={submit} className="flex min-h-0 flex-1 flex-col">
      <ResponsiveDialogHeader>
        <ResponsiveDialogTitle>{label}</ResponsiveDialogTitle>
        <ResponsiveDialogDescription>
          Confirm to start planning. You’ll review the plan and choose when to start its draft tickets.
        </ResponsiveDialogDescription>
      </ResponsiveDialogHeader>
      <ResponsiveDialogBody className="space-y-4">
        <div>
          <p id={id} className="mb-1 text-sm font-medium">Where to build it</p>
          <Loaded from={targets}>
            {() => all.length === 0 ? (
              <p className="text-sm text-muted-foreground">
                There is nowhere to build it yet. Add a repository under{" "}
                <Link to="/setup/projects?add" className="text-primary underline">Projects</Link>, or connect a code host under{" "}
                <Link to="/setup/connections" className="text-primary underline">Modules → GitHub</Link>.
              </p>
            ) : (
              <SearchSelect labelledBy={id} describedBy={`${id}-hint`} title="Where to build it"
                            search="Search projects and repositories" placeholder="Choose where" value={value}
                            onChange={setChosen} disabled={build.busy}
                            options={all.map((t) => ({
                              value: targetValue(t), label: several(t) ? `${t.name}: ${t.repo}` : t.name,
                              note: !several(t) && t.repo !== t.name ? t.repo : undefined,
                              tag: t.is_project ? undefined : "Becomes a project",
                            }))} />
            )}
          </Loaded>
          <FieldHint id={`${id}-hint`}>
            The repository the plan is written in: one of a project's, or a repository in no project yet, which
            becomes a project named after it when you confirm.
          </FieldHint>
        </div>
        <TextField label="Note" note="optional" hint="Handed to the planning agent, with what the idea settled."
                   value={note} disabled={build.busy} onChange={(e) => setNote(e.target.value)} rows={3} />
        {build.error && <Alert variant="destructive">{build.error}</Alert>}
      </ResponsiveDialogBody>
      <ResponsiveDialogFooter>
        <Button variant="outline" size="lg" disabled={build.busy} onClick={onCancel}>Cancel</Button>
        <Button type="submit" size="lg" busy={build.busy} disabled={!target}>{build.busy ? "Starting…" : "Confirm"}</Button>
      </ResponsiveDialogFooter>
    </form>
  );
}
