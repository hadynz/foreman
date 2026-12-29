/* Ideas: everything the owner might pursue, newest first. Each row opens its idea. */
import { ArchiveIcon, PlayIcon } from "lucide-react";
import { api } from "../../lib/api";
import { Gallery } from "./gallery";
import { Link, useLocation } from "../../lib/router";
import { useLoaded } from "../../lib/use-loaded";
import type { BulkAction } from "../../components/bulk-actions";
import { Loaded } from "../../components/loaded";
import { BarAction, Shell, type Signed } from "../../components/shell";
import { ticketStateSays } from "../../components/ticket-state";
import { CountPill, Empty } from "../../components/ui/list";
import { useWorkList, WorkRows } from "../../components/work-list";

const readIdeas = () => api.tickets("idea");
const actions: BulkAction[] = [
  {
    name: "Shelve", icon: ArchiveIcon, done: "shelved",
    description: "Exploration and reminders stop until you resume each idea.",
    skip: (t) => ["draft", "shelved", "done", "closed"].includes(t.state) ? ticketStateSays(t.state, "idea").label : null,
    apply: api.shelve,
  },
  {
    name: "Resume", icon: PlayIcon, done: "resumed",
    description: "Agents can start exploring again. Ideas waiting for an answer will still need you.",
    skip: (t) => t.state === "shelved" ? null : "not shelved",
    apply: (id) => api.resume(id, ""),
  },
];

export function Ideas({ signed }: { signed: Signed }) {
  if (useLocation().search.get("view") === "prototypes") return <Gallery signed={signed} />;
  return <IdeaList signed={signed} />;
}

function IdeaList({ signed }: { signed: Signed }) {
  const ideas = useLoaded(readIdeas, signed.onSignedOut, ["tickets"]);
  const list = useWorkList(ideas.data?.tickets ?? []);
  return (
    <Shell title="Ideas" signed={signed} views={ideas.data && <CountPill>{list.visible.length}</CountPill>}
           action={!list.selected && <>
             <Link to="/ideas?view=prototypes" className="mr-1 text-sm font-medium text-primary underline">Prototypes</Link>
             <BarAction asChild><Link to="/ideas/new">New idea</Link></BarAction>
           </>}>
      <Loaded from={ideas}>
        {({ tickets }) => tickets.length ? (
          <WorkRows name="Ideas" list={list} actions={actions} reload={ideas.reload} onSignedOut={signed.onSignedOut} />
        ) : (
          <Empty title="No ideas yet.">
            <p className="mt-1 text-sm text-muted-foreground">
              Something you might pursue. An agent explores it with you; nothing is built until you say so.
            </p>
          </Empty>
        )}
      </Loaded>
    </Shell>
  );
}
