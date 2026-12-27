import { ScanSearchIcon } from "lucide-react";
import { ListBox, SectionHeader } from "../../components/ui/list";
import type { ConsoleModule } from "../../lib/modules";
import { Reviews, ReviewSettings } from "./reviews";
import { SuggestedTickets } from "./suggested";

export default {
  category: "Discovery and improvement",
  name: "reviews",
  Configure: ReviewSettings,
  page: { group: "Record", to: "/reviews", under: "/reviews", label: "Run review", icon: ScanSearchIcon, Screen: Reviews },
  Home({ signed, overview, onChanged }) {
    const drafts = overview.suggested.filter((s) => s.state === "draft");
    if (!drafts.length) return null;
    return (
      <section className="mt-5">
        <SectionHeader title="Suggested tickets" count={drafts.length} />
        <ListBox>
          <SuggestedTickets items={drafts} label="Suggested tickets" signed={signed} from onChanged={onChanged} />
        </ListBox>
      </section>
    );
  },
} satisfies ConsoleModule;
