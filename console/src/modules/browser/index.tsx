import { SavedNumber, SettingGroup } from "../../components/setting-row";
import type { ConsoleModule } from "../../lib/modules";

export default {
  category: "Execution and evidence",
  name: "browser",
  Limits({ settings, save }) {
    return (
      <SettingGroup title="Evidence browser" note="Takes effect at the next picture or recording">
        <SavedNumber label="Memory" unit="MB" min={0} step={1}
                     hint="A browser started beside a session, to take pictures of the web pages its agent serves. Out of memory, the picture fails, not the agent's turn. From 256; 0 is no limit."
                     value={settings.browser_memory_mb}
                     onSave={(browser_memory_mb) => save({ browser_memory_mb })} />
      </SettingGroup>
    );
  },
} satisfies ConsoleModule;
