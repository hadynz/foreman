/* Home is the Bench, at every width: the avatar, the work in progress, what waits on the owner and the writing area.
   Setup problems come first. The same work grouped by phase, with what needs the owner as a list, is a page of its
   own (By stage), reached from the menu, the sidebar and the jump box like every other page. */
import { useRequest } from "../lib/use-request";
import { Alert } from "../components/ui/alert";
import { Button } from "../components/ui/button";
import { Bench } from "../bench/bench";
import { TicketsInProgress, useHomeWork } from "../components/board";
import { SETUP_PROVIDERS } from "../components/setup-pages";
import { asOwner, BarAction } from "../components/shell";
import { api, ticketPath, type NeedsYou } from "../lib/api";
import { Link } from "../lib/router";
import { useLoaded, type Loaded as LoadedData } from "../lib/use-loaded";
import { coded } from "../components/code";
import { Loaded } from "../components/loaded";
import { Shell, type Signed } from "../components/shell";
import { installed, ticketEnabled } from "../lib/modules";
import { type Tone } from "../components/ui/badge";
import { Age, List, ListRow, RowAction, SectionHeader, Tag } from "../components/ui/list";

export function Home({ signed }: { signed: Signed }) {
  const readiness = useLoaded(api.readiness, signed.onSignedOut, ["readiness"]);
  const overview = useLoaded(api.overview, signed.onSignedOut, ["overview"]);
  const work = useHomeWork(signed);
  const ready = readiness.data?.ready;
  return (
    // Until the factory is ready, the page's heading is the sentence that says so. On a phone the bar stays quiet:
    // the menu, the mark and the name, and the notifications. The full form for a new ticket is on Tickets and
    // By stage, and on a wider screen here too.
    <Shell signed={signed} homeOverview={overview} brand crumbs={[{ label: "Bench" }]} heading={ready !== false}
           action={ready && (
             <BarAction asChild className="max-md:hidden">
               <Link to="/tickets/new">New ticket</Link>
             </BarAction>
           )}>
      <Readiness readiness={readiness} />
      <div className="home-views">
        <Bench signed={signed} work={work} overview={overview} ready={!!ready} />
      </div>
    </Shell>
  );
}

/** What stops the factory shipping its first ticket, while something does. */
function Readiness({ readiness }: { readiness: LoadedData<Awaited<ReturnType<typeof api.readiness>>> }) {
  if (!readiness.data && !readiness.error) return null;
  return (
    <Loaded from={readiness}>
      {({ ready, items }) => !ready && (
        <>
          <h1 className="text-lg font-semibold">The factory is not ready to ship its first ticket yet.</h1>
          <List label="Readiness" className="mt-3">
            {items.map((item) => (
              <ListRow key={item.key} tone={item.ok ? "success" : item.blocks ? "warning" : "secondary"}
                       hollow={!item.ok && !item.blocks} title={item.title} wrap
                       sub={item.blocks ? "Needed before the first ticket" : "Not needed: the first ticket ships without it"}
                       endClass="sm:w-20"
                       /* Only what blocks is ever "Missing": the rest, such as a public address, is the owner's to leave. */
                       end={(
                         <Tag variant={item.ok ? "success" : item.blocks ? "warning" : "secondary"}>
                           {item.ok ? "Done" : item.blocks ? "Missing" : "Optional"}
                         </Tag>
                       )}
                       below={!item.ok && (
                         <p className="text-sm break-words">
                           {coded(item.fix)}
                           {item.key === "agent_account" && (
                             <> <Link to={SETUP_PROVIDERS} className="text-primary underline">Setup → Agents → Providers</Link></>
                           )}
                         </p>
                       )} />
            ))}
          </List>
        </>
      )}
    </Loaded>
  );
}

/** By stage: what needs the owner as a list, then every ticket in progress in the phase it is in, as a board of
    columns or, on a phone, a list of sections. Its filters are the ones the Bench shows too. */
export function ByStage({ signed }: { signed: Signed }) {
  const readiness = useLoaded(api.readiness, signed.onSignedOut, ["readiness"]);
  const overview = useLoaded(api.overview, signed.onSignedOut, ["overview"]);
  const work = useHomeWork(signed);
  const ready = readiness.data?.ready;
  return (
    <Shell signed={signed} homeOverview={overview} title="By stage"
           action={ready && <BarAction asChild><Link to="/tickets/new">New ticket</Link></BarAction>}>
      {(overview.data || overview.error) && (
        <Loaded from={overview}>
          {(data) => {
            const needs_you = data.needs_you.filter((item) => ticketEnabled(signed.meta.modules, item.ticket_kind));
            return (
              <>
                <section id="home-needs" tabIndex={-1}>
                  <SectionHeader title="Needs you" count={needs_you.length} />
                  {needs_you.length === 0 ? (
                    <p className="text-sm text-muted-foreground">Nothing needs you.</p>
                  ) : (
                    <List label="Needs you">
                      {needs_you.map((item) => item.kind === "choice" && item.choice
                        ? <ChoiceItem key={`c${item.choice.id}`} item={item} signed={signed} onAnswered={overview.reload} />
                        : <Needs key={`${item.kind} ${item.ticket_id}`} item={item} />)}
                    </List>
                  )}
                </section>
                {installed.map(({ name, Home }) => Home && signed.meta.modules[name] && (
                  <Home key={name} signed={signed} overview={data} onChanged={overview.reload} />
                ))}
              </>
            );
          }}
        </Loaded>
      )}
      <TicketsInProgress signed={signed} canWrite={ready ?? false} work={work} />
    </Shell>
  );
}

/* What kind of thing waits, the colour of its dot, and what pressing its row does. */
const KINDS: Record<NeedsYou["kind"], { label: string; tone: Tone; does: string }> = {
  question: { label: "Question", tone: "warning", does: "Answer" },
  stopped: { label: "Stopped", tone: "destructive", does: "Open" },
  draft: { label: "Draft", tone: "secondary", does: "Open" },
  approval: { label: "Approval", tone: "warning", does: "Review" },
  choice: { label: "Choice", tone: "warning", does: "Open" },
  after_merge: { label: "After the merge", tone: "destructive", does: "Open" },
};

/** A choice the agent left, answered in place. */
function ChoiceItem({ item, signed, onAnswered }: { item: Exclude<NeedsYou, { kind: "after_merge" }>; signed: Signed; onAnswered: () => void }) {
  const choice = item.choice!;
  const send = useRequest();
  const answer = (value: string | null) => send.run(() => asOwner(signed, async () => {
    await api.answerChoice(choice.id, value);
    onAnswered();
  }), value === null ? "Choice dismissed." : `Choice sent: ${value}.`);
  return (
    <ListRow tone="warning" state="Choice" mark={item.key} title={choice.question} wrap
             sub={(
               <Link to={ticketPath(item.ticket_kind, item.ticket_id)} className="hover:underline">{item.title}</Link>
             )}
             project={item.project ?? ""} age={<Age at={item.since} says="Since" />} end={null} endClass="sm:w-20"
             below={(
               <>
                 {send.error && <Alert variant="destructive">{send.error}</Alert>}
                 <div className="flex flex-wrap gap-1.5">
                   {choice.options.map((option) => (
                     <Button variant="outline" size="sm" key={option} disabled={send.busy} onClick={() => answer(option)}>{option}</Button>
                   ))}
                   <Button variant="ghost" size="sm" disabled={send.busy} onClick={() => answer(null)}>Dismiss</Button>
                 </div>
               </>
             )} />
  );
}

/** One ticket waiting for the owner, with the Engine's line on what to do about it. For a ticket with something
    that failed after its merge, or was still running when the factory stopped watching, the line is the Engine's
    sentence on what ran, and the ticket's page says what to do. */
function Needs({ item }: { item: NeedsYou }) {
  const kind = KINDS[item.kind] ?? { label: item.kind, tone: "secondary" as Tone, does: "Open" };
  const { label, does } = kind;
  const afterMerge = item.kind === "after_merge" ? item.after_merge : null;
  const tone: Tone = afterMerge?.state === "gave_up" ? "warning" : kind.tone;
  const says = afterMerge ? afterMerge.summary : item.next_step;
  return (
    <ListRow to={ticketPath(item.ticket_kind, item.ticket_id)} tone={tone} hollow={item.kind === "draft"} state={label}
             mark={item.key} title={item.title} sub={says}
             hint={afterMerge ? `${item.title} · ${says} ${item.next_step}` : `${item.title} · ${says}`}
             project={item.ticket_kind === "review" ? "Run review" : item.project ?? ""}
             age={<Age at={item.since} says="Since" />} end={<RowAction>{does}</RowAction>} endClass="sm:w-20" />
  );
}
