/* Suggested tickets as rows: the drafts a run review filed. A draft has a Start button, which puts it in the queue as
   Start does on its own page. Home and the Run review page both show them this way. */
import { api, type Suggested } from "../../lib/api";
import { useRequest } from "../../lib/use-request";
import { Link } from "../../lib/router";
import { asOwner, type Signed } from "../../components/shell";
import { ticketStateSays } from "../../components/ticket-state";
import { Alert } from "../../components/ui/alert";
import { Button } from "../../components/ui/button";
import { Age, ListRow, Rows, StateWord } from "../../components/ui/list";

/** The rows alone: the caller gives them their frame. `from`: say which review each came from. `state`: show each
    one's state. `onChanged` is called once one is started, so the caller can read its list again. */
export function SuggestedTickets({ items, label, signed, from, state, onChanged }: {
  items: Suggested[]; label: string; signed: Signed; from?: boolean; state?: boolean; onChanged: () => void;
}) {
  return (
    <Rows label={label}>
      {items.map((item) => (
        <SuggestedRow key={item.id} item={item} signed={signed} from={from} state={state} onChanged={onChanged} />
      ))}
    </Rows>
  );
}

/** One suggested ticket. Its title opens the ticket, wherever the row is pressed. */
function SuggestedRow({ item, signed, from, state, onChanged }: {
  item: Suggested; signed: Signed; from?: boolean; state?: boolean; onChanged: () => void;
}) {
  const start = useRequest();
  const { label, tone, hollow } = ticketStateSays(item.state);
  return (
    <ListRow tone={tone} hollow={hollow} state={state ? label : undefined} mark={item.key} title={item.title}
             hint={item.title} open={{ to: `/tickets/${item.id}` }}
             sub={from && (
               <>from <Link to={`/tickets/${item.review_id}`} className="relative font-mono hover:underline">{item.review_key}</Link></>
             )}
             project={item.project} age={<Age at={item.created_at} says="Written" />} endClass="sm:w-24"
             end={item.state === "draft" ? (
               <Button variant="outline" size="sm" busy={start.busy}
                       onClick={() => start.run(() => asOwner(signed, async () => {
                         await api.startTicket(item.id);
                         onChanged();
                       }))}>
                 {start.busy ? "Starting…" : "Start"}
               </Button>
             ) : state ? <StateWord tone={tone}>{label}</StateWord> : null}
             below={start.error && <Alert variant="destructive">{start.error}</Alert>} />
  );
}
