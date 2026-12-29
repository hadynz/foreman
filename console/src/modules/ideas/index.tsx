import { LightbulbIcon } from "lucide-react";
import { CheckField } from "../../components/fields";
import type { ConsoleModule } from "../../lib/modules";
import { BenchSketch } from "./bench";
import { BenchIdea } from "./bench-create";
import { drawSketch } from "./sketch";
import { IdeaPage } from "./idea";
import { Ideas } from "./ideas";
import { IdeasRepositoryPage } from "./ideas-repository";
import { NewIdea } from "./new-idea";
import { Previews } from "./previews";

export default {
  category: "Discovery and improvement",
  name: "ideas",
  page: { group: "Work", to: "/ideas", under: "/ideas", label: "Ideas", icon: LightbulbIcon, Screen: Ideas },
  create: { to: "/ideas/new", label: "New idea", menuLabel: "Ideation", icon: LightbulbIcon, words: "ideation", Screen: NewIdea },
  Detail: IdeaPage,
  BenchIdea,
  BenchSketch,
  drawSketch,
  Previews,
  PrototypeFirst(props) {
    return (
      <CheckField label="Prototype first" {...props}
                  hint="The agent shows a prototype and waits for your answer before writing any code." />
    );
  },
  setup: {
    group: "Modules", to: "/setup/ideas", label: "Ideas", icon: LightbulbIcon,
    words: "ideas repository", Screen: IdeasRepositoryPage,
  },
} satisfies ConsoleModule;
