/* Ideas: everything the owner might pursue, newest first. Each row opens its idea. */
import { api } from "../../lib/api";
import { Gallery } from "./gallery";
import { Link, useLocation } from "../../lib/router";
import { useLoaded } from "../../lib/use-loaded";
import { Loaded } from "../../components/loaded";
import { BarAction, Shell, type Signed } from "../../components/shell";
import { issueSays, ticketStateSays } from "../../components/ticket-state";
import { Age, dotted, Empty, List, ListRow, StateWord } from "../../components/ui/list";

const readIdeas = () => api.tickets("idea");

export function Ideas({ signed }: { signed: Signed }) {
  if (useLocation().search.get("view") === "prototypes") return <Gallery signed={signed} />;
  return <IdeaList signed={signed} />;
}

function IdeaList({ signed }: { signed: Signed }) {
  const ideas = useLoaded(readIdeas, signed.onSignedOut, ["tickets"]);
  return (
    <Shell title="Ideas" signed={signed} action={<BarAction asChild><Link to="/ideas/new">New idea</Link></BarAction>}>
      <Link to="/ideas?view=prototypes" className="mb-3 inline-block text-sm font-medium text-primary underline">Prototypes</Link>
      <Loaded from={ideas}>
        {({ tickets }) => tickets.length === 0 ? (
          <Empty title="No ideas yet.">
            <p className="mt-1 text-sm text-muted-foreground">
              Something you might pursue. An agent explores it with you; nothing is built until you say so.
            </p>
          </Empty>
        ) : (
          <List label="Ideas">
            {tickets.map((idea) => {
              const { label, tone, hollow } = ticketStateSays(idea.state, "idea");
              return (
                /* An idea from an issue shows that number: an idea has no key of its own to show. */
                <ListRow key={idea.id} to={`/ideas/${idea.id}`} tone={tone} hollow={hollow} title={idea.title}
                         hint={idea.title} sub={dotted(idea.in_project?.project, issueSays({ ...idea, key: "" }))}
                         age={<Age at={idea.updated_at} says="Changed" />} endClass="sm:w-36"
                         end={<StateWord tone={tone}>{label}</StateWord>} />
              );
            })}
          </List>
        )}
      </Loaded>
    </Shell>
  );
}
