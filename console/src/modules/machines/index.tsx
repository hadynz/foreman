import { HammerIcon, MonitorIcon } from "lucide-react";
import { SavedNumber } from "../../components/setting-row";
import { SectionHeader } from "../../components/ui/list";
import type { ConsoleModule } from "../../lib/modules";
import { Builds } from "./builds";
import { BuildRows } from "./build-rows";
import { Machines, ProjectMachines } from "./machines";
import { MachineWaitLine, MachineWaitMark } from "./machine-wait";

export default {
  category: "Execution and evidence",
  name: "machines",
  page: { group: "Runs", to: "/builds", under: "/builds", label: "Builds", icon: HammerIcon, Screen: Builds },
  setup: {
    group: "Projects", to: "/setup/machines", label: "Machines", icon: MonitorIcon, count: "machines", Screen: Machines,
  },
  TimeLimit({ settings, save }) {
    return (
      <SavedNumber label="A job on a machine" hint="One script run on a connected machine. It is stopped after this long."
                   unit="min" min={1} max={1440} step={1} value={settings.job_minutes}
                   onSave={(job_minutes) => save({ job_minutes })} />
    );
  },
  ProjectMachines,
  WaitLine: MachineWaitLine,
  WaitMark: MachineWaitMark,
  TicketBuilds({ ticket, signed, onChanged }) {
    if (!ticket.builds.length) return null;
    return (
      <>
        <SectionHeader title="Builds" count={ticket.builds.length} />
        <BuildRows builds={ticket.builds} label="Builds" signed={signed} ticket={false} onChanged={onChanged} />
      </>
    );
  },
} satisfies ConsoleModule;
