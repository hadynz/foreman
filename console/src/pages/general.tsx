/* Queue settings and the factory's time zone save as they change. */
import { api } from "../lib/api";
import { useLoaded } from "../lib/use-loaded";
import { Loaded } from "../components/loaded";
import { SavedNumber, SavedSwitch, SettingGroup } from "../components/setting-row";
import { SavesItself, settingSaver, Setup } from "../components/setup";
import { type Signed } from "../components/shell";
import { TimeZoneRows } from "../components/time-zone";

const TOPICS = ["settings"] as const;

export function General({ signed }: { signed: Signed }) {
  const answer = useLoaded(api.settings, signed.onSignedOut, TOPICS);
  const save = settingSaver(signed, answer.reload);
  return (
    <Setup page="General" lead="Manage the queue, how many sessions can work at once, and the factory's time zone.">
      <Loaded from={answer}>
        {({ settings }) => (
          <>
            <SettingGroup title="Queue">
              <SavedSwitch label="Pause the queue" hint="No new work starts. Work already going carries on."
                           value={settings.paused} onSave={(paused) => save({ paused })} />
              <SavedNumber label="Slots" min={1} max={20} step={1}
                           hint={"How many agent sessions may be working at the same time. A session waiting on you"
                             + (signed.meta.modules.machines ? ", on checks or on a machine" : " or on checks") + " holds no slot."}
                           value={settings.slots} onSave={(slots) => save({ slots })} />
            </SettingGroup>
            <SettingGroup title="Time">
              <TimeZoneRows value={settings.time_zone} save={(time_zone) => save({ time_zone })} />
            </SettingGroup>
            <SavesItself typed />
          </>
        )}
      </Loaded>
    </Setup>
  );
}
