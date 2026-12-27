/* One open round at a time. Keep the original idea and supporting material within reach
   without pushing the current decision down the page. */
import * as React from "react";
import {
  ActivityIcon, ArrowLeftIcon, ExternalLinkIcon, LinkIcon, LayersIcon, MessageSquareIcon, MoonIcon, PlayIcon, ScrollTextIcon,
  SparklesIcon, TextIcon, XIcon, ChevronDownIcon, FolderIcon, ExpandIcon, PaperclipIcon, type LucideIcon,
} from "lucide-react";
import { api, ticketPath, type Adjustments, type Ticket } from "../../lib/api";
import { Link, navigate } from "../../lib/router";
import { useRequest } from "../../lib/use-request";
import { useTicket } from "../../lib/use-ticket";
import { when } from "../../lib/utils";
import { TicketActivityPanel } from "../../components/ticket-activity";
import { Markdown } from "../../components/markdown";
import { StagedAdjustments, useAdjustments, type Adjusting } from "../../components/adjustments";
import { BuildIt } from "./build-it";
import { WHICH_BUTTON } from "./new-idea";
import { Confirm } from "../../components/confirm";
import { useIdeaViewer } from "./previews";
import { Sharing } from "./sharing";
import { Discussion, discussions, RoundRow } from "./rounds";
import { asOwner, Shell, type PageActions, type Signed } from "../../components/shell";
import { IssueLink, ticketStateSays, TicketStateBadge } from "../../components/ticket-state";
import { Alert } from "../../components/ui/alert";
import { Button } from "../../components/ui/button";
import { TextField } from "../../components/fields";
import { Fact, Facts, Panel, PanelSection, SectionHeader } from "../../components/ui/list";
import {
  EvidenceSection, onTheWeb, Say, TicketPick, Words, type Change_,
} from "../../pages/ticket";

export function IdeaPage({ id, signed }: { id: number; signed: Signed }) {
  const { ticket, activity, error, missing, refresh, change } = useTicket(id, signed.onSignedOut);
  const adjusting = useAdjustments(ticket); // what the owner staged in a prototype shown here, sent with their next reply
  const { show, viewer } = useIdeaViewer(adjusting);
  // Undefined follows the newest round as it arrives. Null is an explicit collapse.
  const fromCard = history.state?.fromCard === id;
  const [selected, select] = React.useState<number | null | undefined>(fromCard ? history.state.earlier : undefined);
  const [discussion, discuss] = React.useState<number | undefined>(fromCard ? history.state.earlier : undefined);
  const menu = useRequest();                 // what the actions sheet asks of the Engine
  const close = useRequest();
  const [closing, setClosing] = React.useState(false);
  const [copied, setCopied] = React.useState(false);
  const notIdea = ticket !== null && ticket.kind !== "idea";
  // Only an idea has this page.
  React.useEffect(() => { if (notIdea) navigate(ticketPath(ticket.kind, id), true); }, [notIdea, ticket, id]);

  if (!ticket || notIdea) {
    return (
      <Shell title="Idea" signed={signed} crumbs={[{ label: "Ideas", to: "/ideas" }, { label: "Idea" }]}>
        {!error ? (
          <p className="text-sm text-muted-foreground">Loading…</p>
        ) : (
          <div className="space-y-3">
            <Alert variant="destructive">{error}</Alert>
            {missing ? <p><Link to="/ideas" className="text-primary underline">Go to Ideas</Link></p>
              : <Button variant="outline" onClick={refresh}>Try again</Button>}
          </div>
        )}
      </Shell>
    );
  }

  const newestSession = ticket.sessions.at(-1);
  const { before, rounds } = discussions(ticket);
  const newestRound = ticket.rounds.at(-1);
  const active = selected === undefined ? newestRound?.id : selected;
  const plan = ticket.children.find((c) => c.kind === "plan");
  const made = ticket.children.find((c) => c.kind === "ship"); // the one ticket made from it
  const open = ticket.state !== "done" && ticket.state !== "closed";
  const say = (body: string, adjustments?: Adjustments) =>
    asOwner(signed, () => change(() => api.comment(id, body, adjustments, adjusting.previewId)));

  // Where the idea stands and what can be done to it, at the top right of the bar, as on a ticket's page, so that both
  // are in reach however far down the page the owner has read.
  const { label, tone, hollow } = ticketStateSays(ticket.state, "idea");
  const jump = (id: string) => () => {
    if (id === "idea-round" || id === "idea-comments") {
      select(undefined);
      discuss(id === "idea-comments" ? newestRound?.id : undefined);
    }
    requestAnimationFrame(() => {
      const target = document.getElementById(id);
      const details = target?.closest("details");
      if (details) details.open = true;
      target?.scrollIntoView({ behavior: "smooth", block: "start" });
    });
  };
  const actions: PageActions = {
    status: { label, tone, hollow },
    title: "Idea actions",
    groups: [
      {
        items: [
          ...(open && ticket.state !== "shelved" && ticket.state !== "draft" ? [{
            label: "Shelve", icon: MoonIcon,
            onSelect: () => menu.run(() => asOwner(signed, () => change(() => api.shelve(id)))),
          }] : []),
          {
            label: copied ? "Link copied" : "Copy link to this idea", icon: LinkIcon, keepOpen: true,
            onSelect: () => {
              navigator.clipboard?.writeText(window.location.href).then(() => {
                setCopied(true);
                setTimeout(() => setCopied(false), 1500);
              }, () => menu.setError("The link could not be copied. Copy it from the address bar."));
            },
          },
          ...(onTheWeb(ticket.url) ? [{ label: "Open issue on GitHub", icon: ExternalLinkIcon, href: ticket.url }] : []),
          ...(open ? [{ label: "Close idea", icon: XIcon, destructive: true, onSelect: () => setClosing(true) }] : []),
        ],
      },
      {
        title: "Jump to",
        items: [
          ...(ticket.brief.trim() !== "" ? [{ label: "Where it stands", icon: TextIcon, onSelect: jump("idea-stands") }] : []),
          ...(newestRound ? [{ label: "Newest round", icon: SparklesIcon, onSelect: jump("idea-round") }] : []),
          ...(ticket.previews.length > 0 ? [{ label: "Prototypes", icon: LayersIcon, onSelect: jump("idea-prototypes") }] : []),
          ...(open ? [{ label: "What next", icon: PlayIcon, onSelect: jump("idea-next") }] : []),
          { label: "Comments", icon: MessageSquareIcon, onSelect: jump("idea-comments") },
          ...(rounds.length > 1 ? [{ label: "Earlier rounds", icon: ScrollTextIcon, onSelect: jump(`idea-round-${rounds[1].round.id}`) }] : []),
          { label: "Activity", icon: ActivityIcon, onSelect: jump("idea-activity") },
        ],
      },
    ],
  };
  const reply = open && (
    <Say label="Reply to the agent" hint="If the agent is waiting for you, it carries on with your reply."
         button="Reply" busyButton="Sending…" adjusting={adjusting} onSay={say} />
  );
  return (
    <Shell title={ticket.title} signed={signed} heading={false} actions={actions}
           crumbs={[{ label: "Ideas", to: "/ideas" }, { label: ticket.key }]}>
      <Confirm open={closing} onOpenChange={setClosing} title="Close this idea?" yes="Yes, close it" yesBusy="Closing…"
               no="Keep it" request={close} description="Nothing more is explored. Its rounds and brief stay here to read."
               onConfirm={() => asOwner(signed, () => change(() => api.closeTicket(id)))} />
      <div className="max-w-6xl space-y-3">
        {error && <Alert variant="destructive">{error}</Alert>}
        {menu.error && <Alert variant="destructive">{menu.error}</Alert>}
        {close.error && <Alert variant="destructive">{close.error}</Alert>}
        <div>
          {fromCard && (
            <button className="mb-1 flex min-h-10 items-center gap-1.5 text-sm font-medium text-primary" onClick={() => history.back()}>
              <ArrowLeftIcon className="size-4" /> Back to card
            </button>
          )}
          <h1 className="text-xl font-bold tracking-tight break-words">{ticket.title}</h1>
          <details className="group/brief" key={newestRound ? "explored" : "new"} open={!newestRound}>
            <summary className="flex min-h-10 cursor-pointer items-center gap-2 text-sm text-muted-foreground before:hidden!">
              <FolderIcon className="size-4 shrink-0" />
              <span className="min-w-0 truncate">{ticket.in_project?.project ?? "Ideas repository"}</span>
              <span>·</span>
              <span className="flex shrink-0 items-center gap-1 font-medium text-primary">
                Idea details <ChevronDownIcon className="size-4 group-open/brief:rotate-180" />
              </span>
            </summary>
            <div className="grid items-start gap-3 py-2 lg:grid-cols-[minmax(0,1fr)_20rem]">
              <div className="min-w-0 space-y-3">
                <Panel><Words title="In your words">{ticket.wanted}</Words></Panel>
                {ticket.brief.trim() && (
                  <section id="idea-stands" className="scroll-mt-14">
                    <SectionHeader title="Where it stands" />
                    <Panel><PanelSection><Markdown>{ticket.brief}</Markdown></PanelSection></Panel>
                  </section>
                )}
              </div>
              <Panel>
                <PanelSection>
                  <Facts>
                    <Fact name="Kind">Idea</Fact>
                    <Fact name="Project">
                      {ticket.in_project ? (
                        <>
                          {ticket.in_project.project}
                          {ticket.in_project.repo !== ticket.in_project.project && (
                            <span className="block text-sm text-muted-foreground break-all">{ticket.in_project.repo}</span>
                          )}
                        </>
                      ) : <span className="text-muted-foreground">None: kept in the ideas repository</span>}
                    </Fact>
                    <Fact name="State"><TicketStateBadge role="status" state={ticket.state} kind="idea" /></Fact>
                    {plan && (
                      <Fact name="Being built">
                        <Link to={`/tickets/${plan.id}`} className="text-primary underline"><span className="font-mono">{plan.key}</span> {plan.title}</Link>
                      </Fact>
                    )}
                    {made && (
                      <Fact name="Made into">
                        <Link to={`/tickets/${made.id}`} className="text-primary underline"><span className="font-mono">{made.key}</span> {made.title}</Link>
                      </Fact>
                    )}
                    {/* An idea is an issue where the ideas repository takes issues, whichever side it was written on. */}
                    {(ticket.issue_pending || onTheWeb(ticket.url)) && <Fact name="Issue"><IssueLink ticket={ticket} /></Fact>}
                  </Facts>
                </PanelSection>
                <TicketPick ticket={ticket} signed={signed} change={change} />
              </Panel>
            </div>
          </details>
        </div>
        <div className="grid items-start gap-4 lg:grid-cols-[minmax(0,1fr)_20rem] lg:gap-7">
          <div className="min-w-0 space-y-4">
            {newestRound ? (
              <div id="idea-round" className="scroll-mt-14">
                <Panel className="overflow-hidden rounded-lg">
                  {rounds.map(({ round, comments }) => {
                    const latest = round === newestRound;
                    return (
                      <RoundRow key={round.id} round={round} latest={latest} comments={comments} active={active === round.id}
                                show={show} signed={signed} change={change} refresh={refresh} adjusting={adjusting}
                                reply={latest && reply} discussing={discussion === round.id}
                                onDiscuss={() => discuss(discussion === round.id ? undefined : round.id)}
                                toggle={() => {
                                  select(active === round.id ? null : latest ? undefined : round.id);
                                  discuss(latest ? undefined : round.id);
                                  requestAnimationFrame(() => {
                                    const el = document.getElementById(`idea-round-${round.id}`);
                                    if (el && el.getBoundingClientRect().top < 48) el.scrollIntoView({ block: "start" });
                                  });
                                }} />
                    );
                  })}
                </Panel>
              </div>
            ) : (
              <div id="idea-comments" className="scroll-mt-14 space-y-3">
                {(ticket.state === "ready" || ticket.state === "working") && (
                  <p className="text-sm text-muted-foreground">An agent is exploring this. Its first round will show here.</p>
                )}
                <SectionHeader title="Comments" count={before.length} />
                <Discussion comments={before} owner={signed.owner.name} previews={ticket.previews} show={show} />
                {reply}
              </div>
            )}
            {newestRound && before.length > 0 && (
              <Panel>
                <Fold title="Before the first round" icon={MessageSquareIcon} count={before.length}>
                  <Discussion comments={before} owner={signed.owner.name} previews={ticket.previews} show={show} />
                </Fold>
              </Panel>
            )}
          </div>
          <Panel className="min-w-0 rounded-lg">
            {ticket.previews.length > 0 && (
              <Fold id="idea-prototypes" icon={LayersIcon} title="All prototypes" count={ticket.previews.length}>
                <ul className="space-y-2">
                  {[...ticket.previews].reverse().map((item) => (
                    <li key={item.id} className="rounded-md border border-border">
                      <button type="button" onClick={() => show(item.id)}
                              className="flex min-h-11 w-full items-center gap-2 p-3 text-left text-sm hover:bg-background">
                        <span className="min-w-0 flex-1 break-words">
                          <span className="font-semibold">Rev {item.rev}{item.selected ? " · Selected" : ""}</span> · {item.title}
                        </span>
                        <ExpandIcon className="size-4 shrink-0" />
                      </button>
                      <details>
                        <summary className="cursor-pointer px-3 py-2 text-xs text-muted-foreground">Links and sharing</summary>
                        <div className="space-y-1 px-3 pb-2 text-sm">
                          <p>Published {when(item.created_at)}</p>
                          <a href={item.path} target="_blank" rel="noreferrer" className="text-primary underline">Open in a new tab</a>
                        </div>
                        <Sharing item={item} />
                      </details>
                    </li>
                  ))}
                </ul>
              </Fold>
            )}
            {open && (
              <Fold id="idea-next" icon={PlayIcon} title="What next" initial={!newestRound || ticket.state === "shelved"}>
                <Actions ticket={ticket} signed={signed} change={change} adjusting={adjusting} />
              </Fold>
            )}
            {ticket.evidence.length > 0 && (
              <Fold icon={PaperclipIcon} title="Evidence" count={ticket.evidence.length}>
                <EvidenceSection items={ticket.evidence} />
              </Fold>
            )}
            <Fold id="idea-activity" icon={ActivityIcon} title="Activity">
              {newestSession ? <TicketActivityPanel signed={signed} sessions={ticket.sessions} activity={activity} />
                : <p className="text-sm text-muted-foreground">Nothing yet.</p>}
            </Fold>
          </Panel>
        </div>
      </div>
      {viewer}
    </Shell>
  );
}

function Fold({ id, title, icon: Icon, count, initial, children }: {
  id?: string; title: string; icon: LucideIcon; count?: number; initial?: boolean; children: React.ReactNode;
}) {
  return (
    <details id={id} className="group/fold scroll-mt-14" open={initial}>
      <summary className="flex min-h-12 cursor-pointer items-center gap-2.5 px-3.5 text-sm font-medium before:hidden! hover:bg-background">
        <Icon className="size-4 text-muted-foreground" />
        <span className="flex-1">{title}</span>
        {count !== undefined && <span className="text-xs text-muted-foreground">{count}</span>}
        <ChevronDownIcon className="size-4 text-muted-foreground group-open/fold:rotate-180" />
      </summary>
      <div className="px-3 pb-3">{children}</div>
    </details>
  );
}

/** What the owner can do with the idea. A saved idea: Explore, or Plan now for an idea of a project. Once explored:
    Make a plan, Make one ticket (an idea of a project), Close, and Shelve or Resume. */
function Actions({ ticket, signed, change, adjusting }: {
  ticket: Ticket; signed: Signed; change: Change_; adjusting: Adjusting;
}) {
  const [words, setWords] = React.useState("");
  const park = useRequest();
  const act = useRequest();
  const closing = useRequest();
  const shelved = ticket.state === "shelved";
  const staged = adjusting.sending;
  const explored = ticket.rounds.length > 0;
  const exploring = ticket.sessions.some((s) => s.state === "working");
  const saved = ticket.state === "draft";
  const ofProject = !!ticket.in_project;
  const go = (kind: Ticket["kind"], id: number) => navigate(ticketPath(kind, id));
  return (
    <div>
      {(park.error || act.error || closing.error) && (
        <Alert variant="destructive" className="mb-3">{park.error || act.error || closing.error}</Alert>
      )}
      <div className="flex flex-wrap gap-2">
        {saved && (
          <Button size="lg" busy={act.busy} disabled={act.busy}
                  onClick={() => act.run(() => asOwner(signed, () => change(() => api.startTicket(ticket.id))))}>
            Explore
          </Button>
        )}
        {ofProject && !explored && !exploring && (
          <Button variant={saved ? "outline" : "default"} size="lg" busy={act.busy} disabled={act.busy}
                  onClick={() => act.run(() => asOwner(signed, async () => {
                    const { ticket: plan } = await api.planNow(ticket.id);
                    go(plan.kind, plan.id);
                  }))}>
            Plan now
          </Button>
        )}
        {explored && <BuildIt label="Make a plan" ticket={ticket} signed={signed} />}
        {explored && ofProject && (
          <Button variant="outline" size="lg" busy={act.busy} disabled={act.busy}
                  onClick={() => act.run(() => asOwner(signed, async () => {
                    const { ticket: made } = await api.oneTicket(ticket.id);
                    go(made.kind, made.id);
                  }))}>
            Make one ticket
          </Button>
        )}
        {!shelved && !saved && (
          <Button variant="outline" size="lg" busy={park.busy}
                  onClick={() => park.run(() => asOwner(signed, () => change(() => api.shelve(ticket.id))))}>
            {park.busy ? "Shelving…" : "Shelve"}
          </Button>
        )}
        <Confirm trigger={<Button variant="outline" size="lg" disabled={act.busy}>Close</Button>}
                 title="Close this idea?" yes="Yes, close it" yesBusy="Closing…" no="Keep it" request={closing}
                 description="Nothing more is explored. Its rounds and brief stay here to read."
                 onConfirm={() => asOwner(signed, () => change(() => api.closeTicket(ticket.id)))} />
      </div>
      <p className="mt-2 text-sm text-muted-foreground">
        {saved
          ? ofProject ? WHICH_BUTTON : "Explore starts an agent on it."
          : explored
            ? ofProject
              ? "Make a plan for larger work, or one ticket when it fits in one. Close it when the answer was all you wanted."
              : "Make a plan when it is ready to build. Close it when the answer was all you wanted."
            : "Close it when you no longer want it explored."}
      </p>
      {shelved && (
        <form className="mt-3 space-y-3"
              onSubmit={(e) => {
                e.preventDefault();
                park.run(() => asOwner(signed, async () => {
                  await change(() => api.resume(ticket.id, words, staged, adjusting.previewId));
                  setWords("");
                  adjusting.sent();
                }));
              }}>
          <TextField label="Anything to add?" note="optional" hint="What the agent should know as it takes the idea up again."
                     value={words} onChange={(e) => setWords(e.target.value)} rows={2} />
          <StagedAdjustments adjusting={adjusting} />
          <Button variant="outline" type="submit" size="lg" busy={park.busy}>{park.busy ? "Resuming…" : "Resume"}</Button>
        </form>
      )}
    </div>
  );
}
