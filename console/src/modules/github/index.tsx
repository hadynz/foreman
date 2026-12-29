import { PlugIcon } from "lucide-react";
import type { ConsoleModule } from "../../lib/modules";
import { Connections } from "../../pages/connections";

export default {
  name: "github",
  // Keep the full connections page available for saved links and the App installation callback.
  setup: {
    group: "Connections", to: "/setup/connections", label: "Connections", icon: PlugIcon,
    words: "github owners upload token", Screen: Connections,
  },
  Configure({ signed }) {
    return <Connections signed={signed} kind="github" />;
  },
} satisfies ConsoleModule;
