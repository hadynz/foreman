/* Limits: when the factory stops something (a turn, a job on a connected machine, the build of a repository's
   image), how long it watches what runs after a merge, how much each session's container may use, and how much
   memory its evidence browser may. Each row saves itself. */
import { installed } from "../lib/modules";
import { api } from "../lib/api";
import { useLoaded } from "../lib/use-loaded";
import { Loaded } from "../components/loaded";
import { SavedNumber, SettingGroup } from "../components/setting-row";
import { SavesItself, settingSaver, Setup } from "../components/setup";
import { type Signed } from "../components/shell";

const TOPICS = ["settings"] as const;

export function Limits({ signed }: { signed: Signed }) {
  const answer = useLoaded(api.settings, signed.onSignedOut, TOPICS);
  const save = settingSaver(signed, answer.reload);
  return (
    <Setup page="Limits" lead="When the factory stops something or stops watching, and how much a session may use.">
      <Loaded from={answer}>
        {({ settings }) => (
          <>
            <SettingGroup title="Time">
              <SavedNumber label="A turn" hint="One stretch of an agent's work. It is stopped after this long." unit="min" min={5} max={1440} step={1}
                           value={settings.turn_minutes} onSave={(turn_minutes) => save({ turn_minutes })} />
              {installed.map(({ name, TimeLimit }) => TimeLimit && signed.meta.modules[name] && (
                <TimeLimit key={name} settings={settings} save={save} />
              ))}
              <SavedNumber label="After a merge" unit="min" min={5} max={1440} step={1}
                           hint={"How long the factory watches what runs on the main branch after a merge. What is "
                             + "still running then is left alone, and the ticket says so. From 5 to 1440."}
                           value={settings.after_merge_minutes}
                           onSave={(after_merge_minutes) => save({ after_merge_minutes })} />
              <SavedNumber label="The build of a repository's image" unit="min" min={1} max={240} step={1}
                           hint={"How long one build of a repository's image may take before it is stopped. A setup "
                             + "script that installs a great deal may need more. From 1 to 240."}
                           value={settings.image_build_minutes}
                           onSave={(image_build_minutes) => save({ image_build_minutes })} />
            </SettingGroup>
            <div className="space-y-1.5">
              <SettingGroup title="Each session" note="Takes effect at a session's next turn">
                <SavedNumber label="Memory" unit="MB" min={0} step={1}
                             hint="At the limit, the process that asked for more is stopped. From 256; 0 is no limit."
                             value={settings.session_memory_mb}
                             onSave={(session_memory_mb) => save({ session_memory_mb })} />
                <SavedNumber label="Processors" min={0} step="any" inputMode="decimal"
                             hint="At the limit, work slows down. From 0.1; 0 is no limit."
                             value={settings.session_cpus} onSave={(session_cpus) => save({ session_cpus })} />
                <SavedNumber label="Processes" min={64} step={1}
                             hint="Processes and threads at once. At the limit, starting one more fails. From 64."
                             value={settings.session_processes}
                             onSave={(session_processes) => save({ session_processes })} />
              </SettingGroup>
              <p className="max-w-160 text-sm text-muted-foreground">
                Each session runs in a container of its own, and these limit that container. If the process stopped
                for memory is the agent itself, the turn fails and the ticket says so. Processors may be a fraction,
                such as 1.5, and nothing is stopped at their limit. There is always a limit on processes.
              </p>
            </div>
            {installed.map(({ name, Limits }) => Limits && signed.meta.modules[name] && (
              <Limits key={name} settings={settings} save={save} />
            ))}
            <SavesItself typed />
          </>
        )}
      </Loaded>
    </Setup>
  );
}
