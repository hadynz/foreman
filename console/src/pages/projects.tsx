/* Projects: what the factory works on. No project is made by hand: the owner adds repositories, in a form that opens
   over the page, and each one becomes a project named after it. A project has a screen of its own, which renames it,
   shows its repositories (issue sync, setup scripts and images), holds its own safety-floor patterns, and says
   which machines are open to it. */
import * as React from "react";
import { ChevronRightIcon } from "lucide-react";
import { api, type Connection, type Project, type Repo, type RepoSetup } from "../lib/api";
import { installed } from "../lib/modules";
import { Link, navigate } from "../lib/router";
import { useLoaded, type Loaded as Load } from "../lib/use-loaded";
import { useRequest } from "../lib/use-request";
import { when } from "../lib/utils";
import { Code, coded } from "../components/code";
import { Advanced } from "../components/advanced";
import { ProjectVariables } from "../components/project-variables";
import { Confirm } from "../components/confirm";
import { BuildOutput } from "../components/image";
import { Loaded } from "../components/loaded";
import {
  RowInput, RowSelect, RowSwitch, SavedSelect, SavedSwitch, SavedText, SavedTextarea, SettingGroup, SettingRow, SettingRows,
} from "../components/setting-row";
import { AddButton, DialogForm, FormDialog, Setup, useAdding } from "../components/setup";
import { SETUP_ROUTING } from "../components/setup-pages";
import { asOwner, type Signed } from "../components/shell";
import { Alert } from "../components/ui/alert";
import { type Tone } from "../components/ui/badge";
import { Button } from "../components/ui/button";
import { dotted, List, ListRow, SectionHeader, StatusDot, Tag } from "../components/ui/list";
import { SearchSelect } from "../components/ui/search-select";

const PROJECTS = ["projects"] as const;
const MOST = 50;       // how many repositories the Engine adds in one go
const MOST_NAME = 60;  // characters of a project's name
const FOLLOW = 5000;   // how often a project is read again while an image of its is being built, in milliseconds
const link = "text-primary underline";

/** Where a repository lives, in words. */
const home = (repo: Repo) => (repo.kind === "local" ? "Kept on this server" : repo.label);

/** A project's own screen. */
const screenOf = (id: number) => `/setup/projects/${id}`;

/** What a project's row says of its repositories, quietly: which they are, which of them have no setup script, so
    that the cause of an agent that could not run the tests is in sight, and whose image could not be built. */
function reposSay(project: Project) {
  const { repos } = project;
  const named = (those: Repo[]) => those.map((repo) => repo.host_ref).join(", ");
  const bare = repos.filter((repo) => !repo.setup.script);
  const failed = repos.filter((repo) => repo.setup.state === "failed");
  const one = repos.length === 1;
  return dotted(
    one ? repos[0].host_ref : `${repos.length} repositories: ${named(repos)}`,
    one && home(repos[0]),
    bare.length === 0 ? null : one ? "no setup script"
      : bare.length === repos.length ? "none has a setup script" : `no setup script: ${named(bare)}`,
    failed.length > 0 && (
      <span className="text-destructive">
        {one ? "the build of its image failed" : `the build of an image failed: ${named(failed)}`}
      </span>
    ),
  );
}

/** A connection repositories can be added from: GitHub, once its App is installed, and in development mode the
    repositories kept on this server. */
const canAddFrom = (connection: Connection) =>
  connection.kind === "local" || (connection.kind === "github" && connection.details.installed === true);

export function Projects({ signed }: { signed: Signed }) {
  const projects = useLoaded(api.projects, signed.onSignedOut, PROJECTS);
  const connections = useLoaded(api.connections, signed.onSignedOut, ["connections"]);
  const [adding, setAdding] = useAdding();
  // Nowhere to add a repository from yet: said on the page while it has no project, and in the form.
  const noCodeHost = connections.data !== null && !connections.data.connections.some(canAddFrom);
  return (
    <Setup page="Projects" count={projects.data?.projects.length} of="projects"
           lead="Each repository you add becomes a project. You can rename it and manage its settings here."
           action={<AddButton onClick={() => setAdding(true)}>Add repositories</AddButton>}>
      <section>
        <Loaded from={projects}>
          {({ projects: all }) => all.length === 0 ? (
            <p className="text-sm text-muted-foreground">
              No projects yet. Add a repository, and it becomes one.{noCodeHost && <> <ConnectFirst /></>}
            </p>
          ) : (
            <List label="Projects">
              {all.map((project) => (
                <ListRow key={project.id} dot={false} to={screenOf(project.id)} title={project.name} strong wrap stacked
                         sub={reposSay(project)} endClass="sm:w-auto"
                         end={<ChevronRightIcon aria-hidden className="size-4 text-muted-foreground" />} />
              ))}
            </List>
          )}
        </Loaded>
      </section>
      <FormDialog open={adding} onOpenChange={setAdding} title="Add repositories">
        <AddRepos connections={connections} signed={signed} onAdded={projects.reload} onClose={() => setAdding(false)} />
      </FormDialog>
    </Setup>
  );
}

/** What to do first while no code host is connected. */
function ConnectFirst() {
  return (
    <>
      <Link to="/setup/connections" className={link}>Connect GitHub</Link>, then add its repositories here.
    </>
  );
}

/* ---- Adding repositories ---------------------------------------------------------------------------------------- */

/* Project settings follow docs/concepts/safety.md and docs/reference/safety-floor.md. */
const FLOOR_ON_A_PROJECT = "A change that touches any of these paths always waits for your approval, whatever its "
  + "ticket says. Every project already has the built-in rules, and under them you can add paths of this project's own.";
const TAKES_ISSUES = "Import issues from Tickets or label them `foreman` or `ready`. Only work assigned to you runs here.";

type Adding = { signed: Signed; onAdded: () => void; onClose: () => void };

/** Add repositories: choose a connection, then several of its repositories at once. Where there is more than one
    connection to add from, the first row chooses. */
function AddRepos({ connections, ...adding }: Adding & { connections: Load<{ connections: Connection[] }> }) {
  const hosts = (connections.data?.connections ?? []).filter(canAddFrom);
  const [chosen, setChosen] = React.useState("");
  if (connections.data === null) {
    return <DialogForm onClose={adding.onClose}><Loaded from={connections}>{() => null}</Loaded></DialogForm>;
  }
  if (hosts.length === 0) {
    return (
      <DialogForm onClose={adding.onClose}>
        <p className="text-sm text-muted-foreground"><ConnectFirst /></p>
      </DialogForm>
    );
  }
  const host = hosts.find((h) => String(h.id) === chosen) ?? hosts[0];
  const named = (h: Connection) => h.kind === "local" ? "Repositories kept on this server"
    : h.details.account ? `${h.label}: ${h.details.account}` : h.label;
  const where = hosts.length > 1 ? (
    <RowSelect label="Connection" value={String(host.id)} onChange={setChosen} drop
               options={hosts.map((h) => ({ value: String(h.id), label: named(h) }))} />
  ) : null;
  return <FromHost key={host.id} host={host} where={where} {...adding} />;
}

/** Add repositories of one connection. `where`: the row that says, or chooses, the connection. Once they are added,
    the form says which project each one became. */
function FromHost({ host, where, signed, onAdded, onClose }: Adding & { host: Connection; where: React.ReactNode }) {
  const read = React.useCallback(() => api.connectionRepos(host.id), [host.id]);
  const repos = useLoaded(read, signed.onSignedOut);
  const id = React.useId();
  const local = host.kind === "local";       // development mode: the repositories kept on this server
  const [picked, setPicked] = React.useState<string[]>([]);
  const [issues, setIssues] = React.useState<boolean | undefined>();
  const [typed, setTyped] = React.useState("");     // development mode: names of repositories to make
  const [added, setAdded] = React.useState<Project[] | null>(null);
  const [sent, setSent] = React.useState(0);        // how many were asked for the last time
  const add = useRequest();
  const all = repos.data?.repos ?? null;
  // One that was added meanwhile, as the list read again says, is no longer chosen.
  const chosen = picked.filter((name) => all?.some((repo) => repo.name === name && !repo.added));
  const restoring = all?.some((repo) => repo.removed && chosen.includes(repo.name));
  const made = typed.split(/[\s,]+/).filter(Boolean);
  const names = [...new Set([...chosen, ...made])];

  if (added) {
    return (
      <DialogForm onClose={onClose}>
        <Alert variant="success">
          {added.length === 1 ? "1 repository was added. It is a project now."
            : `${added.length} repositories were added. Each is a project now.`}
        </Alert>
        <List label="Projects made">
          {added.map((project) => (
            <ListRow key={project.id} dot={false} to={screenOf(project.id)} title={project.name} strong wrap stacked
                     sub={project.repos.map((repo) => repo.host_ref).join(", ")}
                     endClass="sm:w-auto" end={<ChevronRightIcon aria-hidden className="size-4 text-muted-foreground" />} />
          ))}
        </List>
      </DialogForm>
    );
  }

  return (
    <DialogForm submit={names.length === 0 ? "Add repositories" : names.length === 1 ? "Add 1 repository" : `Add ${names.length} repositories`}
                submitting="Adding…"
                busy={add.busy} cannot={names.length === 0 || names.length > MOST} onClose={onClose}
                onSubmit={() => add.run(() => asOwner(signed, async () => {
                  setSent(names.length);
                  try {
                    const { projects } = await api.addRepos({
                      connection_id: host.id, repos: names, issues,
                    });
                    setAdded(projects);
                    onAdded();
                  } catch (e) {
                    repos.reload(); // what the list says of each repository may be what was refused
                    throw e;
                  }
                }))}>
      <SettingRows>
        {where}
        {all !== null && all.length > 0 && (
          <SettingRow id={id} htmlFor={id} label="Repositories" drop
                      hint={`The repositories to add, up to ${MOST} at once. The list holds those the factory can reach `
                        + `${local ? "on this server" : `on ${host.label}`}.`}>
            <SearchSelect multiple id={id} labelledBy={`${id}-label`} describedBy={`${id}-hint`} title="Repositories"
                          search="Search repositories" placeholder="Choose repositories" value={chosen}
                          onChange={setPicked} disabled={add.busy} className="sm:h-7 sm:w-64"
                          options={all.map((repo) => ({
                            value: repo.name, label: repo.name, disabled: repo.added,
                            tag: repo.private ? "private" : undefined,
                            note: repo.removed ? "Restore with ticket history" : !repo.added ? undefined
                              : repo.is_project ? `Already in the project ${repo.project}`
                              : !signed.meta.modules.ideas ? "Already in use"
                              : repo.ideas ? "The ideas repository" : "Was the ideas repository",
                          }))} />
          </SettingRow>
        )}
        {local && (
          <RowInput label="New repositories" value={typed} onChange={(e) => setTyped(e.target.value)}
                    hint={"Development mode only. Names of repositories to make on this server, separated by spaces, "
                      + "in lower-case letters, digits and dashes, such as `corner-shop`."}
                    autoComplete="off" autoCapitalize="none" autoCorrect="off" spellCheck={false} disabled={add.busy} />
        )}
      </SettingRows>
      {host.roles.includes("ticket_source") && all && all.length > 0 && (
        <Advanced>
          <SettingRows>
            {restoring ? (
              <RowSelect label="Sync GitHub issues" drop disabled={add.busy}
                         hint="New public repositories accept issues from owners and Foreman only. Restored repositories keep their settings."
                         value={issues === undefined ? "default" : String(issues)}
                         onChange={(value) => setIssues(value === "default" ? undefined : value === "true")}
                         options={[{ value: "default", label: "Use defaults" }, { value: "true", label: "On for all" },
                           { value: "false", label: "Off for all" }]} />
            ) : (
              <RowSwitch label="Sync GitHub issues" checked={issues ?? true} disabled={add.busy} onChange={setIssues}
                         hint="New public repositories accept issues from owners and Foreman only. You can change this under Projects." />
            )}
          </SettingRows>
        </Advanced>
      )}
      {/* The button says at most two of them by name, so with more they are listed here. */}
      {names.length > 1 && (
        <ul role="list" aria-label="Repositories to add" className="flex flex-wrap gap-1">
          {names.map((name) => (
            <li key={name} className="flex max-w-full"><Tag className="font-mono break-all whitespace-normal">{name}</Tag></li>
          ))}
        </ul>
      )}
      {names.length > MOST && (
        <p role="status" className="text-sm text-warn">At most {MOST} repositories are added at once. {names.length} are chosen.</p>
      )}
      {all === null ? <Loaded from={repos}>{() => null}</Loaded> : all.length === 0 && !local && (
        <div className="space-y-3">
          <p className="text-sm text-muted-foreground">
            The App cannot reach any repository yet. On {host.label}, give it access to the repositories you want the
            factory to work on.
          </p>
          <Button variant="outline" onClick={repos.reload}>Look again</Button>
        </div>
      )}
      {add.error && (
        <Alert variant="destructive">
          {add.error}
          {sent > 1 && (
            <span className="mt-1 block">
              None of the {sent} was added: repositories chosen together are all added, or none is.
            </span>
          )}
        </Alert>
      )}
    </DialogForm>
  );
}

/* ---- One project's screen --------------------------------------------------------------------------------------- */

/** One project: its name, its repositories, its own safety-floor patterns and the machines open to it. Each setting
    saves itself. */
export function ProjectScreen({ id, signed }: { id: number; signed: Signed }) {
  // The Engine hints when a build of an image starts and when it ends. While one is being built the project is
  // read again on a timer besides, so that the row follows the build even where no hint arrives.
  const [following, setFollowing] = React.useState(false);
  const projects = useLoaded(api.projects, signed.onSignedOut, PROJECTS, following ? FOLLOW : undefined);
  const remove = useRequest();
  const project = projects.data?.projects.find((project) => project.id === id);
  const building = project?.repos.some((repo) => repo.setup.building) ?? false;
  React.useEffect(() => setFollowing(building), [building]);

  if (!project) {
    return (
      <Setup page="Projects" title={projects.data ? "No such project" : "Project"}>
        <Loaded from={projects}>
          {() => (
            <p className="max-w-160 text-sm text-muted-foreground">
              There is no project at this address. <Link to="/setup/projects" className={link}>Go to Projects</Link>
            </p>
          )}
        </Loaded>
      </Setup>
    );
  }

  return (
    <Setup page="Projects" title={project.name}>
      <SettingGroup title="Project">
        <SavedText label="Name" required maxLength={MOST_NAME} autoComplete="off" value={project.name}
                   hint={"What the factory calls the project, in lists and on tickets. Nothing changes on the code "
                     + "host, and no ticket's key changes."}
                   onSave={(name) => asOwner(signed, async () => {
                     await api.renameProject(project.id, name);
                     projects.reload();
                   })} />
        <SettingRow label="Model routing" drop hint="All projects share the same routing mode, provider order and models for each difficulty.">
          <Link to={SETUP_ROUTING} className={link}>Edit model routing</Link>
        </SettingRow>
      </SettingGroup>

      <ProjectVariables key={project.id} project={project} signed={signed} />

      <section className="max-w-160">
        <SectionHeader title="Repositories" count={project.repos.length} of="repositories" />
        <div className="space-y-2">
          {project.repos.map((repo) => (
            <SettingRows key={repo.id}>
              <SettingRow drop label={<span className="font-mono text-sm break-all">{repo.host_ref}</span>}
                          hint={<>{home(repo)}. Its main branch is <Code>{repo.main_branch}</Code>.</>} />
              {repo.can_take_issues && (
                <SavedSwitch label="Take tickets from this repository's issues" hint={TAKES_ISSUES} value={repo.issues}
                             onSave={(issues) => asOwner(signed, async () => {
                               await api.repoSettings(repo.id, { issues });
                               projects.reload();
                             })} />
              )}
              {repo.can_take_issues && (
                <SavedSelect label="Who can create tickets from issues?" drop
                             value={repo.owner_issues ? "owners" : "anyone"}
                             options={[{ value: "owners", label: "Owners only" },
                                       { value: "anyone", label: "Anyone, with owner approval" }]}
                             hint="With Owners only, Foreman accepts issues opened by a connection owner or its own App. This applies when sync is on. Running sessions continue."
                             onSave={(value) => asOwner(signed, async () => {
                               await api.repoSettings(repo.id, { owner_issues: value === "owners" });
                               projects.reload();
                             })} />
              )}
              <SetupScript repo={repo} signed={signed} onChanged={projects.reload} />
            </SettingRows>
          ))}
        </div>
        <p className="mt-1.5 text-sm text-muted-foreground">
          Apart from a setup script you choose, the factory reads no file from a repository. Write how to set a
          repository up and how to check it in its agents file, <Code>AGENTS.md</Code> or <Code>CLAUDE.md</Code>: a
          change to that file waits for your approval, and a change to the README does not.
        </p>
      </section>

      {installed.map(({ name, ProjectMachines }) => ProjectMachines && signed.meta.modules[name] && (
        <ProjectMachines key={name} signed={signed} project={project} />
      ))}

      <Advanced>
        <SectionHeader title="Safety floor" />
        <p className="mb-1.5 text-sm text-muted-foreground">{FLOOR_ON_A_PROJECT}</p>
        <SettingRows>
          <SettingRow label="Built-in rules" hint="What every project has. These cannot be changed here." wide>
            <BuiltInRules signed={signed} />
          </SettingRow>
          <SavedTextarea label="This project's own floor" rows={4} className="font-mono" value={project.floor}
                         hint={"One pattern on each line, such as `billing/**`, for every repository of this project. "
                           + "In a pattern, `*` is anything but a slash and `**` is anything; a line that starts with "
                           + "`#` is a comment. Saved when you leave the field."}
                         onSave={(floor) => asOwner(signed, async () => {
                           await api.projectSettings(project.id, { floor });
                           projects.reload();
                         })} />
        </SettingRows>
      </Advanced>

      <section className="max-w-160">
        <SectionHeader title={<span className="text-destructive">Danger zone</span>} />
        <SettingRows className="border-destructive/40">
          <SettingRow label="Remove this project from Foreman" drop error={remove.error}
                      hint="Your repositories and ticket history stay intact. Add a repository again to resume work.">
            <Confirm trigger="Remove project" destructiveTrigger title={`Remove ${project.name}?`}
                     description="This deletes the project’s environment variables, stops issue syncing and removes machine access. Your repositories and ticket history are kept. You can add the repositories again under Projects."
                     yes="Yes, remove" yesBusy="Removing…" no="Keep project" request={remove}
                     onConfirm={() => asOwner(signed, async () => {
                       await api.removeProject(project.id);
                       navigate("/setup/projects", true);
                     })} />
          </SettingRow>
        </SettingRows>
      </section>
    </Setup>
  );
}

/* ---- A repository's setup script, and the image built from it --------------------------------------------------- */

const SETUP_SCRIPT = "One file of this repository that installs the tools its work needs. The factory builds an "
  + "image from it, and this repository's sessions start from that image. Its path is added to this repository's "
  + "safety floor, so a change to it always waits for your approval.";
const WORKBENCH_HOLDS = "The workbench holds git, Node and Python, and no tools of any project.";
const PREPARE = "An agent reads the repository, works out which tools its setup, tests and checks need, and proposes "
  + "a setup script at `.factory/setup.sh` as a change. The change waits for your approval, with a trial build on its "
  + "ticket. Nothing is chosen until you approve it.";
const REBUILD = "The image is built again from nothing, without Docker's cache, so every tool is fetched again. Use "
  + "it for newer versions of the same tools, or when a build failed for a reason that has passed. It takes minutes. "
  + "A session of this repository that starts before the build ends waits for it.";
const NO_SCRIPT = "Its sessions start from the workbench again, without this repository's tools. The file stays in "
  + "the repository. The image is removed by the next cleanup.";

/* How a repository's image stands, in a few words. The Engine's own sentence goes under them. */
const IMAGE: Record<RepoSetup["state"], { label: string; tone: Tone; hollow?: boolean }> = {
  none: { label: "No setup script", tone: "secondary", hollow: true },
  off: { label: "No image is built here", tone: "secondary", hollow: true },
  not_built: { label: "The image is not built yet", tone: "secondary", hollow: true },
  building: { label: "The image is being built", tone: "default" },
  ready: { label: "The image is ready", tone: "success" },
  failed: { label: "The build of the image failed", tone: "destructive" },
};

/* What asked for a build of an image, as the end of "It was asked for …". */
const ASKED: Record<string, string> = {
  session: "when a session needed it", merge: "after a merge in this repository", start: "when the Engine started",
  chosen: "when the script was chosen", rebuild: "by Rebuild",
};

const time = (at: string) => <time dateTime={at}>{when(at)}</time>;

/** A repository's setup script: the row that says which file it is and how the image built from it stands, and
    holds what the owner can do about it. With no script: choose one, or have an agent write one. With a script:
    choose another, build the image again, or have no script. The words on how the image stands are the Engine's.
    The project is read again while a build runs, so the row follows it. */
function SetupScript({ repo, signed, onChanged }: { repo: Repo; signed: Signed; onChanged: () => void }) {
  const { setup } = repo;
  const [choosing, setChoosing] = React.useState(false);
  // The ticket "Prepare this repository" just made, until the project read again names it.
  const [made, setMade] = React.useState<RepoSetup["prepare_ticket"]>(null);
  const named = setup.prepare_ticket?.id;
  React.useEffect(() => { if (named !== undefined) setMade(null); }, [named]);
  const prepare = useRequest();
  const rebuild = useRequest();
  const remove = useRequest();
  const { label, tone, hollow } = IMAGE[setup.state] ?? { label: setup.state, tone: "secondary" as Tone, hollow: true };
  const build = setup.last_build;
  const preparing = setup.prepare_ticket ?? (setup.script ? null : made);
  const quiet = "break-words text-muted-foreground";

  return (
    <SettingRow label="Setup script" hint={SETUP_SCRIPT} wide error={prepare.error ?? rebuild.error ?? remove.error}>
      <div className="space-y-2 text-sm">
        {setup.script === null ? (
          <div className="min-w-0">
            <p className="break-words text-foreground">{coded(setup.words)}</p>
            <p className={quiet}>{WORKBENCH_HOLDS}</p>
            {preparing && (
              <p className="mt-1 break-words text-foreground">
                An agent is preparing this repository in{" "}
                <Link to={`/tickets/${preparing.id}`} className={link}>
                  <span className="font-mono">{preparing.key}</span> {preparing.title}
                </Link>
                . The script it proposes will wait for your approval.
              </p>
            )}
          </div>
        ) : (
          <div className="min-w-0">
            <p className="break-words">
              <Code>{setup.script}</Code>
              {setup.chosen_by && <span className="text-muted-foreground"> · chosen by {setup.chosen_by}</span>}
            </p>
            <p role="status" className="mt-1 flex items-center gap-1.5 font-medium text-foreground">
              <StatusDot tone={tone} hollow={hollow} />{label}
            </p>
            <p className={quiet}>{coded(setup.words)}</p>
            {setup.building && build && (
              <p className={quiet}>
                {build.state === "waiting" || !build.started_at ? "The build waits its turn: one image is built at a time."
                  : <>The build started {time(build.started_at)}.</>}
                {ASKED[build.why] && ` It was asked for ${ASKED[build.why]}.`}
              </p>
            )}
            {setup.state === "failed" && (
              <p className="break-words text-destructive">
                {coded(setup.problem || build?.reason || "The build did not say why.")}
                {build?.ended_at && <span className="text-muted-foreground"> · {time(build.ended_at)}</span>}
              </p>
            )}
            {setup.image_built_at && (
              <p className={quiet} title={setup.image ?? undefined}>
                {setup.state === "ready" ? "Last built" : "The last image that built is from"} {time(setup.image_built_at)}
              </p>
            )}
            {setup.state === "failed" && build && <BuildOutput text={build.output} />}
          </div>
        )}
        <div className="flex flex-wrap gap-2">
          <Button variant="outline" size="sm" onClick={() => setChoosing(true)}>
            {setup.script === null ? "Choose a script" : "Choose another"}
          </Button>
          {setup.script === null ? setup.can_prepare && !preparing && (
            <Confirm trigger="Prepare this repository" size="sm" calm title={`Prepare ${repo.host_ref}?`}
                     description={PREPARE} yes="Prepare it" yesBusy="Making the ticket…" no="Not now" request={prepare}
                     onConfirm={() => asOwner(signed, async () => {
                       try {
                         const { ticket } = await api.prepareRepo(repo.id);
                         setMade({ id: ticket.id, key: ticket.key, title: ticket.title, state: ticket.state });
                       } finally {
                         onChanged(); // a refusal may be news too, such as a ticket that is already preparing it
                       }
                     })} />
          ) : (
            <>
              <Confirm trigger="Rebuild" size="sm" calm disabled={!setup.can_rebuild || setup.building}
                       title={`Rebuild the image of ${repo.host_ref}?`} description={REBUILD}
                       yes="Rebuild" yesBusy="Starting…" no="Not now" request={rebuild}
                       onConfirm={() => asOwner(signed, async () => {
                         try {
                           await api.rebuildImage(repo.id);
                         } finally {
                           onChanged();
                         }
                       })} />
              <Confirm trigger="No setup script" size="sm" title={`Have no setup script for ${repo.host_ref}?`}
                       description={NO_SCRIPT} yes="Yes, no setup script" yesBusy="Saving…" no="Keep it" request={remove}
                       onConfirm={() => asOwner(signed, async () => {
                         await api.chooseSetupScript(repo.id, null);
                         onChanged();
                       })} />
            </>
          )}
        </div>
      </div>
      <FormDialog open={choosing} onOpenChange={setChoosing} title={`Setup script of ${repo.host_ref}`}>
        <ChooseScript repo={repo} signed={signed} onChosen={onChanged} onClose={() => setChoosing(false)} />
      </FormDialog>
    </SettingRow>
  );
}

/* What stands in the list for "No setup script". No path can be this: a path has no slash at its start. */
const NONE = "/";

/** Choose a repository's setup script: from what the factory found at likely places on its main branch, or by a path
    typed in, which wins over the list. A repository that has a script can also be given none. The Engine reads the
    main branch first, so the list takes a moment, and it refuses a path that is not a file there, in its own words. */
function ChooseScript({ repo, signed, onChosen, onClose }: {
  repo: Repo; signed: Signed; onChosen: () => void; onClose: () => void;
}) {
  const read = React.useCallback(() => api.setupScripts(repo.id), [repo.id]);
  const scan = useLoaded(read, signed.onSignedOut);
  const id = React.useId();
  const [picked, setPicked] = React.useState<string | null>(null); // null: the list has not been touched
  const [typed, setTyped] = React.useState("");
  const choose = useRequest();
  const found = scan.data;
  if (found === null) {
    return (
      <DialogForm onClose={onClose}>
        {scan.error ? <Loaded from={scan}>{() => null}</Loaded>
          : <p className="text-sm text-muted-foreground">Reading the main branch of {repo.host_ref}…</p>}
      </DialogForm>
    );
  }

  const current = found.chosen;
  const gone = found.chosen_there === false;
  const options = [
    ...found.offered.map((script) => ({
      value: script.path, label: script.path, note: script.path === current ? "Chosen now" : undefined,
    })),
    // The script chosen now, where the factory would not have offered it.
    ...(current && !found.offered.some((script) => script.path === current)
      ? [{ value: current, label: current, note: gone ? "Chosen now. No longer on the main branch" : "Chosen now" }] : []),
    ...(current ? [{ value: NONE, label: "No setup script", note: "Its sessions start from the workbench again." }] : []),
  ];
  const fromList = picked ?? current ?? "";
  const wanted = typed.trim() || fromList;      // a path, or NONE, or nothing yet
  const path = wanted === NONE ? null : wanted;
  const cannot = !wanted || path === current;

  return (
    <DialogForm submit={wanted === NONE ? "Have no setup script" : "Choose this script"} submitting="Choosing…"
                busy={choose.busy} cannot={cannot} onClose={onClose}
                onSubmit={() => choose.run(() => asOwner(signed, async () => {
                  await api.chooseSetupScript(repo.id, path);
                  onChosen();
                  onClose();
                }))}>
      {found.problem && <Alert variant="warning" role="note">{found.problem}</Alert>}
      {gone && current && (
        <Alert variant="warning" role="note">
          <Code>{current}</Code> is chosen now. This file is no longer on the main branch.
        </Alert>
      )}
      <SettingRows>
        <SettingRow id={id} htmlFor={options.length > 0 ? id : undefined} label="Script" drop
                    hint={found.offered.length > 0
                      ? `The shell scripts the factory found at likely places on the main branch, \`${found.main_branch}\`, `
                        + "with `.factory/setup.sh` first."
                      : `The factory found no script at a likely place on the main branch, \`${found.main_branch}\`. `
                        + "Type a path below, or close this and press Prepare this repository to have an agent write one."}>
          {options.length > 0 && (
            <SearchSelect id={id} labelledBy={`${id}-label`} describedBy={`${id}-hint`} title="Setup script"
                          search="Search scripts" placeholder="Choose a script" value={fromList} onChange={setPicked}
                          disabled={choose.busy} className="sm:h-7 sm:w-64" options={options} />
          )}
        </SettingRow>
        <RowInput label="Another path" value={typed} onChange={(e) => setTyped(e.target.value)}
                  hint={"A file on the main branch that the list does not offer, as its path from the top of the "
                    + "repository, such as `tools/install.sh`. What is typed here is used in place of the list."}
                  autoComplete="off" autoCapitalize="none" autoCorrect="off" spellCheck={false} disabled={choose.busy} />
      </SettingRows>
      <p className="text-sm text-muted-foreground">
        The factory runs the script once, as root, while it builds this repository's image, and never in a session.
        The build is given the script and nothing else of the repository. The image is built as soon as you choose,
        and the row says how it stands.
      </p>
      {choose.error && <Alert variant="destructive">{choose.error}</Alert>}
    </DialogForm>
  );
}

/** The safety floor every project has, folded away: each rule's name and its patterns. */
function BuiltInRules({ signed }: { signed: Signed }) {
  const rules = useLoaded(api.floor, signed.onSignedOut);
  return (
    <details>
      <summary className="flex h-11 cursor-pointer items-center text-sm font-medium text-foreground sm:h-7">Show the built-in rules</summary>
      <div className="pb-1">
        <Loaded from={rules}>
          {({ rules }) => (
            <ul role="list" aria-label="Built-in rules" className="space-y-1 text-sm">
              {rules.map((rule) => (
                <li key={rule.name}>
                  <span className="font-medium text-foreground">{rule.name}</span>
                  <span className="block font-mono text-xs break-all text-muted-foreground">{rule.patterns.join("  ")}</span>
                </li>
              ))}
            </ul>
          )}
        </Loaded>
      </div>
    </details>
  );
}
