/* How a ticket relates to others: what it waits for, the plan, idea or run review it came from, and the
   tickets it made. */
import { api, ticketPath, type Ticket } from "../lib/api";
import { ticketEnabled } from "../lib/modules";
import { Link } from "../lib/router";
import { useRequest } from "../lib/use-request";
import { asOwner, type Signed } from "./shell";
import { ticketStateLabel, ticketStateSays } from "./ticket-state";
import { Alert } from "./ui/alert";
import { Button } from "./ui/button";
import { Fact, List, ListRow, SectionHeader, StateWord } from "./ui/list";

/** Two of a ticket's facts, for the list of them on its page: the plan or idea it came from, and what it waits for. */
export function Relations({ ticket, signed }: { ticket: Ticket; signed: Signed }) {
  const { parent, depends_on } = ticket;
  return (
    <>
      {parent && !ticket.follow_up_context && ticketEnabled(signed.meta.modules, parent.kind) && (
        <Fact name={parent.kind === "idea" ? "From the idea" : parent.kind === "review" ? "Suggested by" : parent.kind === "plan" ? "Part of" : "Filed from"}>
          <Link to={ticketPath(parent.kind, parent.id)} className="text-primary underline">
            {parent.kind === "idea" ? parent.title : <><span className="font-mono">{parent.key}</span> {parent.title}</>}
          </Link>
        </Fact>
      )}
      {depends_on.length > 0 && (
        <Fact name="Waits for">
          {depends_on.map((d, n) => (
            <span key={d.id}>
              {n > 0 && ", "}
              <Link to={`/tickets/${d.id}`} className="text-primary underline"><span className="font-mono">{d.key}</span> {d.title}</Link>
              <span className="text-muted-foreground"> ({ticketStateLabel(d.state)})</span>
            </span>
          ))}
        </Fact>
      )}
    </>
  );
}

/** A plan's draft tickets, how many are done, and a way to queue them all. For a run review: its suggested tickets,
    which the owner starts one at a time, each on its own page. For any other ticket: the other work its agent came
    across and filed, started the same way. */
export function PlanTickets({ ticket, signed, change }: {
  ticket: Ticket; signed: Signed; change: (request: () => Promise<{ ticket: Ticket }>) => Promise<void>;
}) {
  const start = useRequest();
  const items = ticket.children;
  const done = items.filter((c) => c.state === "done").length;
  const review = ticket.kind === "review";
  const plan = ticket.kind === "plan";
  const title = review ? "Suggested tickets" : plan ? "Tickets in this plan" : "Tickets filed from this one";
  return (
    <section aria-labelledby="tickets-in-plan">
      <SectionHeader id="tickets-in-plan" title={title} count={items.length > 0 ? items.length : undefined}>
        {items.length > 0 && <p className="ml-auto text-sm text-muted-foreground">{done} of {items.length} done</p>}
      </SectionHeader>
      {items.length === 0 ? (
        <p className="text-sm text-muted-foreground">
          {review ? "None. A review files a draft ticket for each fix it thinks worth making."
            : "No tickets yet. The agent adds them once the plan is written."}
        </p>
      ) : (
        <List label={title}>
          {items.map((child) => {
            const { label, tone, hollow } = ticketStateSays(child.state, child.kind);
            return (
              <ListRow key={child.id} to={ticketPath(child.kind, child.id)} tone={tone} hollow={hollow} mark={child.key}
                       title={child.title} hint={child.title}
                       sub={child.depends_on.length > 0 && <>after {child.depends_on.join(", ")}</>}
                       endClass="sm:w-36" end={<StateWord tone={tone}>{label}</StateWord>} />
            );
          })}
        </List>
      )}
      {plan && items.some((c) => c.state === "draft") && (
        <div className="mt-3 space-y-3">
          {start.error && <Alert variant="destructive">{start.error}</Alert>}
          <Button size="lg" className="w-full sm:w-auto" busy={start.busy}
                  onClick={() => start.run(() => asOwner(signed, () => change(() => api.startPlan(ticket.id))), "Started. The tickets are in the queue.")}>
            {start.busy ? "Starting…" : "Start them all"}
          </Button>
        </div>
      )}
    </section>
  );
}
