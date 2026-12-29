import { BellIcon } from "lucide-react";
import type { ConsoleModule } from "../../lib/modules";
import { NotificationSettings } from "./notification-settings";

export default {
  name: "web_push",
  setup: {
    group: "Preferences", to: "/setup/notifications", label: "Notifications", icon: BellIcon,
    words: "settings devices tell me", Screen: NotificationSettings,
  },
} satisfies ConsoleModule;
