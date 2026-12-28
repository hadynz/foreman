/* Ideas, in Setup: the one repository ideas are kept in, apart from every project, and whether ideas are taken from its
   issues. Each row saves itself. */
import * as React from "react";
import { api, request, type IdeasRepository } from "../../lib/api";
import { Link } from "../../lib/router";
import { useLoaded } from "../../lib/use-loaded";
import { Loaded } from "../../components/loaded";
import { SavedSelect, SavedSwitch, SavedText, SettingGroup } from "../../components/setting-row";
import { SavesItself, Setup } from "../../components/setup";
import { asOwner, type Signed } from "../../components/shell";

/* A repository on a connection as a select's value, and back. A repository's name has no space in it. */
const valueOf = (at: { connection_id: number; name: string }) => `${at.connection_id} ${at.name}`;
const repositoryOf = (value: string) => {
  const at = value.indexOf(" ");
  return { connection_id: Number(value.slice(0, at)), repo: value.slice(at + 1) };
};

const readAddress = () => request<{ address: string }>("GET", "/api/prototypes/address");

export function IdeasRepositoryPage({ signed }: { signed: Signed }) {
  // Read once, and never on a hint or a timer: each read has the Engine ask the code host for its repositories.
  const address = useLoaded(readAddress, signed.onSignedOut);
  const answer = useLoaded(api.ideasRepository, signed.onSignedOut);
  const [answered, setAnswered] = React.useState<IdeasRepository | null>(null); // the Engine's answer to a change made here
  return (
    <Setup page="Ideas"
           lead={"Ideas live in one repository, apart from your projects, so they stay out of every project's backlog and never ship. "
             + "Prototypes an agent makes are saved there too, on the `prototypes` branch."}>
      <Loaded from={address}>
        {({ address: value }) => (
          <SettingGroup title="Prototype links">
            <SavedText label="Console address" value={value} wide placeholder="https://foreman.example.org"
                       hint="Include signed-in links to the exact revision on connected issues. Anyone who can read those issues will see this address. Leave blank to omit links."
                       onSave={(next) => asOwner(signed, async () => {
                         await request("POST", "/api/prototypes/address", { address: next });
                         address.reload();
                       })} />
          </SettingGroup>
        )}
      </Loaded>
      <Loaded from={answer}>
        {(read) => {
          const { repository, choices } = answered ?? read;
          if (!repository && choices.length === 0) {
            return (
              <p className="max-w-160 text-sm text-muted-foreground">
                No repository is offered yet. Connect a code host under{" "}
                <Link to="/setup/connections" className="text-primary underline">Modules → GitHub</Link> and give it access
                to a repository that is in no project, then choose it here.
              </p>
            );
          }
          // The connection is named only when the repositories offered come from more than one.
          const several = new Set(choices.map((c) => c.connection_id)).size > 1;
          const chosen = repository ? valueOf(repository) : "";
          const offered = choices.filter((c) => valueOf(c) !== chosen).map((c) => ({
            value: valueOf(c), label: several ? `${c.name} (${c.connection_label})` : c.name,
          }));
          return (
            <>
              <SettingGroup title="Ideas repository">
                <SavedSelect label="Repository" drop search="repositories" placeholder="Choose a repository" value={chosen}
                             hint={repository
                               ? `The repository ideas are kept in. Now on ${repository.label}. Ideas explored in the one before stay there.`
                               : "The repository ideas are kept in. None is chosen yet, so an idea cannot be recorded."}
                             options={repository ? [{ value: chosen, label: repository.name }, ...offered] : offered}
                             onSave={(value) => asOwner(signed, async () => {
                               const { connection_id, repo } = repositoryOf(value);
                               setAnswered(await api.chooseIdeasRepository(connection_id, repo));
                             })} />
                {repository?.can_take_issues && (
                  <SavedSwitch key={chosen} label="Take ideas from this repository's issues"
                               hint={"An issue opened there becomes an idea, and an idea written here becomes an issue "
                                 + "there. The `ready` label starts exploring it."}
                               value={repository.issues}
                               onSave={(issues) => asOwner(signed, async () => {
                                 setAnswered(await api.ideasRepositorySettings({ issues }));
                               })} />
                )}
              </SettingGroup>
              <SavesItself />
            </>
          );
        }}
      </Loaded>
    </Setup>
  );
}
