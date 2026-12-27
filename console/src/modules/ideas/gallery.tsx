import * as React from "react";
import { LayersIcon } from "lucide-react";
import { Loaded } from "../../components/loaded";
import { Shell, type Signed } from "../../components/shell";
import { Input } from "../../components/ui/input";
import { Empty, Panel } from "../../components/ui/list";
import { request, ticketPath, type Preview, type TicketKind } from "../../lib/api";
import { Link } from "../../lib/router";
import { useLoaded } from "../../lib/use-loaded";
import { onTheWeb } from "../../pages/ticket";
import { when } from "../../lib/utils";

type Revision = Omit<Preview, "path"> & {
  ticket_id: number; ticket_title: string; key: string; project: string; repo: string | null;
  state: string; kind: TicketKind; description: string; issue_url: string; change_url: string | null;
  feedback: string | null; feedback_author: string | null;
};

const read = () => request<{ items: Revision[] }>("GET", "/api/prototypes");

export function Gallery({ signed }: { signed: Signed }) {
  const answer = useLoaded(read, signed.onSignedOut, ["ticket", "tickets"]);
  return (
    <Shell title="Prototypes" signed={signed} crumbs={[{ label: "Ideas", to: "/ideas" }, { label: "Prototypes" }]}>
      <Loaded from={answer}>{({ items }) => <Revisions items={items} />}</Loaded>
    </Shell>
  );
}

function Revisions({ items }: { items: Revision[] }) {
  const [search, setSearch] = React.useState("");
  const [repo, setRepo] = React.useState("");
  const [chosen, setChosen] = React.useState(false);
  const repositories = [...new Set(items.map((r) => r.repo).filter((name): name is string => !!name))].sort();
  const matches = items.filter((r) => (!chosen || r.selected) && (!repo || r.repo === repo) &&
    [r.project, r.repo, r.key, r.issue && "#" + r.issue, r.title, r.ticket_title, r.description, r.state]
      .join(" ").toLowerCase().includes(search.trim().toLowerCase()));
  if (!items.length) return <Empty title="No prototypes yet.">Published revisions from ideas and tickets will appear here.</Empty>;
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-2">
        <Input type="search" aria-label="Search prototypes" placeholder="Search projects, tickets or prototypes"
               className="basis-56 grow" value={search} onChange={(e) => setSearch(e.target.value)} />
        <select aria-label="Repository" className="h-11 max-w-full rounded-md border border-input bg-card px-2 sm:h-8"
                value={repo} onChange={(e) => setRepo(e.target.value)}>
          <option value="">All repositories</option>
          {repositories.map((name) => <option key={name}>{name}</option>)}
        </select>
        <label className="flex items-center gap-2 text-sm">
          <input type="checkbox" checked={chosen} onChange={(e) => setChosen(e.target.checked)} />Selected only
        </label>
      </div>
      {!matches.length ? <Empty title="No matching prototypes." /> : (
        <ul className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3" aria-label="Prototype revisions">
          {matches.map((item) => <li key={item.id} className="min-w-0"><Card item={item} /></li>)}
        </ul>
      )}
    </div>
  );
}

function Card({ item }: { item: Revision }) {
  const issue = onTheWeb(item.issue_url) && item.issue_url;
  const change = item.change_url && onTheWeb(item.change_url) && item.change_url;
  const where = ticketPath(item.kind, item.ticket_id) + "?prototype=" + item.id;
  return (
    <Panel className="overflow-hidden break-words">
      <Link to={where} className="block hover:bg-accent/50 focus-visible:outline-offset-[-2px]">
        <div className="flex h-40 items-center justify-center bg-muted">
          {item.has_thumbnail ? (
            <img src={`/api/prototypes/${item.id}/thumbnail`} alt="" loading="lazy" className="size-full object-contain" />
          ) : <LayersIcon className="size-10 text-muted-foreground" aria-hidden />}
        </div>
        <div className="space-y-1 p-3">
          <p className="text-xs text-muted-foreground">{item.repo || item.project} · {item.key} · {when(item.created_at)}</p>
          <h2 className="font-semibold text-primary">{item.title || item.ticket_title}</h2>
          <p className="text-sm">Revision {item.rev}{item.selected ? " · Selected" : ""} · {item.state.replaceAll("_", " ")}</p>
          {item.title && item.title !== item.ticket_title && <p className="text-sm text-muted-foreground">{item.ticket_title}</p>}
          {item.description && <p className="line-clamp-3 text-sm">{item.description}</p>}
        </div>
      </Link>
      {item.feedback && <p className="mx-3 mb-3 line-clamp-3 whitespace-pre-line text-sm"><strong>{item.feedback_author}</strong> · {item.feedback}</p>}
      {(issue || change) && (
        <div className="flex gap-3 px-3 pb-3 text-sm text-primary underline">
          {issue && <a href={issue} rel="noreferrer" target="_blank">Issue {item.issue && "#" + item.issue}</a>}
          {change && <a href={change} rel="noreferrer" target="_blank">Ticket change</a>}
        </div>
      )}
    </Panel>
  );
}
