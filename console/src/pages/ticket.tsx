/* One ticket: what is wanted, what the owner can do now, what ran after its merge, the comments, what the agent did,
   the change, its builds, and the phases it has been through. A ticket whose change touches its repository's setup
   script shows the trial build with the approval, and each session says which image it ran on. On a wide screen the
   thread and the activity are the main column and the ticket's facts, its options and its phases a narrower one at
   the right; on a phone it is one column, top to bottom in that order. It keeps itself fresh. */
import * as React from "react";
import {
  ExternalLinkIcon, FlagIcon, GitMergeIcon, GitPullRequestIcon, LinkIcon, ListChecksIcon, MessageSquareIcon,
  MessageSquarePlusIcon, MessageSquareReplyIcon, PencilIcon, PlayIcon, ActivityIcon, XIcon,
} from "lucide-react";
import {
  api, ApiError, type Adjustments, type Change, type Choice, type Comment, type Evidence, type Ticket,
} from "../lib/api";
import { installed, ticketEnabled } from "../lib/modules";
import { TicketUsage } from "../bench/preview";
import { Link, navigate, useLocation } from "../lib/router";
import { useSeveralRepos } from "../lib/projects";
import { useRequest } from "../lib/use-request";
import { useTicket } from "../lib/use-ticket";
import { cn, when } from "../lib/utils";
import { Mark, type MarkStatus } from "../components/status-mark";
import { AfterMergePanel, Runs, runStands } from "../components/after-merge";
import { TicketActivityPanel } from "../components/ticket-activity";
import { Confetti } from "../components/confetti";
import { BuildWaitLine, TrialBuildPanel } from "../components/image";
import { Markdown } from "../components/markdown";
import { RoutingExplanation } from "../components/routing-explanation";
import { TicketPicker } from "../components/pick";
import { PlanTickets, Relations } from "../components/plan";
import { AdjustmentList, StagedAdjustments, useAdjustments, type Adjusting } from "../components/adjustments";
import { asOwner, Shell, type PageActions, type Signed } from "../components/shell";
import { IssueLink, ticketStateLabel, ticketStateSays, TicketStateBadge } from "../components/ticket-state";
import { Alert } from "../components/ui/alert";
import { Button } from "../components/ui/button";
import { Confirm } from "../components/confirm";
import { EvidenceViewer, isViewable } from "../components/evidence-viewer";
import { CheckField, Field, TextField } from "../components/fields";
import { Fact, Facts, Panel, PanelSection, PanelTitle, SectionHeader, Tag } from "../components/ui/list";
import { ModuleOff } from "./modules";
import { MERGES_BY_ITSELF, PRIORITY, TICKET_SAYS } from "./new-ticket";

/* A ticket's page, and an idea's, in two columns from 1024px: the thread at the left, the facts at the right. Below
   that width the columns are not boxes at all, and every part of either falls into one column in the order its
   `at` says, which is the order the page has on a phone. A part with nothing in it takes no room. */
const AT = [
  "", "order-1", "order-2", "order-3", "order-4", "order-5", "order-6", "order-7", "order-8", "order-9", "order-10",
  "order-11", "order-12", "order-13", "order-14", "order-15", "order-16", "order-17", "order-18", "order-19", "order-20",
];

export function Sheet({ children }: { children: React.ReactNode }) {
  return (
    <div className="flex max-w-7xl flex-col gap-4 lg:grid lg:grid-cols-[minmax(0,1fr)_20rem] lg:items-start lg:gap-x-8">
      {children}
    </div>
  );
}

export function Column({ children }: { children: React.ReactNode }) {
  return <div className="contents lg:flex lg:min-w-0 lg:flex-col lg:gap-4">{children}</div>;
}

/** `at`: where the part comes on a phone, counting from 1. */
export function Part({ at, id, className, children }: { at: number; id?: string; className?: string; children?: React.ReactNode }) {
  return <div id={id} className={cn("min-w-0 empty:hidden lg:order-none", id && "scroll-mt-14", AT[at], className)}>{children}</div>;
}

/** The agent's last word on a ticket, set apart. */
export function LastWord({ word }: { word: { body: string; at: string } }) {
  return (
    <div className="rounded-md border border-border bg-background px-3 py-2 text-sm">
      <p className="text-xs text-muted-foreground">
        The agent's last word · <time dateTime={word.at}>{when(word.at)}</time>
      </p>
      <Markdown lines className="mt-0.5">{word.body}</Markdown>
    </div>
  );
}

const waits = "rounded-md border border-warn/40 bg-warn/5 p-4 sm:p-3"; // something that waits on the owner
const mergeable = "rounded-md border border-ok/50 bg-ok/10 p-4 sm:p-3"; // a change that is ready for the owner to merge

/** Whether to throw confetti: once, when the page sees the ticket's change become merged. That is after the owner
    approves it here, and when a ticket being watched merges by itself. A ticket that had merged before the page
    opened throws none. A ticket that is followed up and merges again throws it again. */
function useMerged(ticket: Ticket | null) {
  const merged = ticket === null ? null : ticket.state === "done" && ticket.change !== null;
  const was = React.useRef<boolean | null>(null); // as the page last saw it; null until the ticket is first read
  const [parties, setParties] = React.useState(0);
  const [over, setOver] = React.useState(0);       // how many of them have played
  React.useEffect(() => {
    if (merged === null) return;
    if (was.current === false && merged) setParties((n) => n + 1);
    was.current = merged;
  }, [merged]);
  const done = React.useCallback(() => setOver((n) => n + 1), []);
  return parties > over ? <Confetti key={parties} onDone={done} /> : null;
}

export function TicketPage({ id, signed }: { id: number; signed: Signed }) {
  const { ticket, activity, error, missing, moduleOff, refresh, change } = useTicket(id, signed.onSignedOut);
  const start = useRequest();
  const approve = useRequest();
  const close = useRequest();
  const menu = useRequest();                 // what the actions sheet asks of the Engine; its refusal shows at the top
  const [closing, setClosing] = React.useState(false);
  const [approving, setApproving] = React.useState(false); // "Approve and merge" in the actions sheet asks first
  const [editing, setEditing] = React.useState(false);
  const [copied, setCopied] = React.useState(false);
  const adjusting = useAdjustments(ticket); // what the owner staged in a prototype shown here, sent with their next reply
  const confetti = useMerged(ticket);
  const several = useSeveralRepos(signed.onSignedOut);
  const { modules } = signed.meta;
  const activityRef = React.useRef<HTMLDivElement>(null);
  const focus = useLocation().search.get("focus");
  const loadedId = ticket?.id;
  React.useEffect(() => {
    if (focus === "activity" && loadedId) {
      activityRef.current?.focus();
      activityRef.current?.scrollIntoView({block:"center"});
    }
  }, [focus, loadedId]);
  const isIdea = modules.ideas && ticket?.kind === "idea";
  // An idea has a page of its own.
  React.useEffect(() => { if (isIdea) navigate(`/ideas/${id}`, true); }, [isIdea, id]);

  if (moduleOff || (ticket && !ticketEnabled(modules, ticket.kind))) {
    return <Shell signed={signed} title="Module off" heading={false}><ModuleOff /></Shell>;
  }
  if (isIdea) return <Shell title="Idea" signed={signed}><p className="text-sm text-muted-foreground">Loading…</p></Shell>;
  if (!ticket) {
    return (
      <Shell title="Ticket" signed={signed} crumbs={[{ label: "Tickets", to: "/tickets" }, { label: "Ticket" }]}>
        {!error ? (
          <p className="text-sm text-muted-foreground">Loading…</p>
        ) : (
          <div className="space-y-3">
            <Alert variant="destructive">{error}</Alert>
            {missing ? <p><Link to="/tickets" className="text-primary underline">Go to Tickets</Link></p>
              : <Button variant="outline" onClick={refresh}>Try again</Button>}
          </div>
        )}
      </Shell>
    );
  }

  const newest = ticket.sessions.at(-1);
  const question = newest?.state === "needs_owner" ? newest.question : null;
  const heldForPrototype = ticket.prototype_first && !modules.ideas;
  const stopped = ticket.state === "needs_owner" && newest?.state === "failed";
  // The question waiting for an answer is shown on its own above, so it is left out of the comments until answered.
  const last = ticket.comments.at(-1);
  // The factory asks too, when sessions keep ending without a report or a question.
  const asker = question && last?.who === "factory" && last.body === question ? "The factory asks" : "The agent asks";
  const comments = question && (last?.who === "agent" || last?.who === "factory") && last.body === question
    ? ticket.comments.slice(0, -1) : ticket.comments;
  const say = (body: string, adjustments?: Adjustments) =>
    asOwner(signed, () => change(() => api.comment(id, body, adjustments, adjusting.previewId)));
  // While the change is open, a comment sends the agent back to change it.
  const changeOpen = ticket.state === "checks" || ticket.state === "approval";
  const shown = ticket.change;
  // The trial build of the setup script as the change leaves it, for as long as the change can still be approved or
  // sent back. Once the ticket is done, the repository's own row under Setup, Projects says how its image stands.
  const trial = ticket.state !== "done" && ticket.state !== "closed" ? ticket.trial_build : null;

  /** Approve the change as it is shown. If the Engine refuses (the change moved, or no longer waits), its words stay
      on the page and the ticket is read again. */
  async function approveCommit(commit: string) {
    try {
      await asOwner(signed, () => change(() => api.approveTicket(id, commit)));
    } catch (e) {
      if (e instanceof ApiError && e.status === 409) refresh();
      throw e;
    }
  }
  const approveShown = (commit: string) => approve.run(() => approveCommit(commit));

  const assigned = ticket.assignees?.map((login) => "@" + login).join(", ");
  const blocked = ticket.worker === "" || (!!assigned && !ticket.mine);

  // Where the ticket stands and what can be done to it, at the top right of the bar, so that both are in reach however
  // far down the page the owner has read.
  const live = ticket.state !== "done" && ticket.state !== "closed";
  const { label, tone, hollow } = ticketStateSays(ticket.state, ticket.kind);
  const jump = (id: string) => () => document.getElementById(id)?.scrollIntoView({ behavior: "smooth", block: "start" });
  // To a box the owner writes in: bring it into view and put the cursor in it.
  const write = (id: string) => () => {
    jump(id)();
    document.getElementById(id)?.querySelector("textarea")?.focus({ preventScroll: true });
  };
  // Whether the page offers Start now, and may press it: the same test as the Start button further down.
  const startable = !heldForPrototype && (ticket.state === "draft" || stopped);
  const openChoices = ticket.choices.some((c) => c.state === "open");
  const actions: PageActions = {
    status: { label, tone, hollow },
    title: "Ticket actions",
    groups: [
      {
        // What the ticket waits on the owner for, first: the same buttons the page has further down.
        items: [
          ...(startable && !blocked ? [{
            label: "Start", icon: PlayIcon,
            onSelect: () => menu.run(() => asOwner(signed, () => change(() => api.startTicket(id)))),
          }] : []),
          ...(ticket.state === "approval" && shown ? [{
            label: "Approve and merge", icon: GitMergeIcon, onSelect: () => setApproving(true),
          }] : []),
          ...(question ? [{
            label: asker === "The factory asks" ? "Answer the factory" : "Answer the agent", icon: MessageSquareReplyIcon,
            onSelect: write("ticket-question"),
          }] : []),
          ...(openChoices ? [{ label: "Answer the agent's choice", icon: ListChecksIcon, onSelect: jump("ticket-choices") }] : []),
          ...(ticket.state === "done" ? [{ label: "Follow up", icon: MessageSquarePlusIcon, onSelect: write("ticket-follow-up") }] : []),
        ],
      },
      {
        items: [
          ...(live ? [{
            label: "Priority", icon: FlagIcon, on: ticket.priority, keepOpen: true,
            onSelect: () => menu.run(() => asOwner(signed, () => change(() => api.ticketSettings(id, { priority: !ticket.priority })))),
          }] : []),
          ...(ticket.state === "draft" || ticket.state === "ready" ? [{
            label: "Edit ticket", icon: PencilIcon, onSelect: () => setEditing(true),
          }] : []),
          {
            label: copied ? "Link copied" : "Copy link to this ticket", icon: LinkIcon, keepOpen: true,
            onSelect: () => {
              navigator.clipboard?.writeText(window.location.href).then(() => {
                setCopied(true);
                setTimeout(() => setCopied(false), 1500);
              }, () => menu.setError("The link could not be copied. Copy it from the address bar."));
            },
          },
          ...(onTheWeb(ticket.url) ? [{ label: "Open issue on GitHub", icon: ExternalLinkIcon, href: ticket.url }] : []),
          ...(shown && onTheWeb(shown.url) ? [{ label: "Open change on GitHub", icon: GitPullRequestIcon, href: shown.url }] : []),
          ...(live ? [{ label: "Close ticket", icon: XIcon, destructive: true, onSelect: () => setClosing(true) }] : []),
        ],
      },
      {
        title: "Jump to",
        items: [
          ...(shown ? [{ label: "Change and checks", icon: GitPullRequestIcon, onSelect: jump("ticket-change") }] : []),
          { label: "Comments", icon: MessageSquareIcon, onSelect: jump("ticket-comments") },
          { label: "Activity", icon: ActivityIcon, onSelect: jump("ticket-activity") },
        ],
      },
    ],
  };
  return (
    <Shell title={`${ticket.key} ${ticket.title}`} signed={signed} heading={false} actions={actions}
           crumbs={[{ label: "Tickets", to: "/tickets" }, { label: <span className="font-mono">{ticket.key}</span> }]}>
      {confetti}
      <Confirm open={closing} onOpenChange={setClosing} title="Close this ticket for good?" yes="Yes, close it"
               yesBusy="Closing…" no="Keep it" request={close}
               onConfirm={() => asOwner(signed, () => change(() => api.closeTicket(id)))} />
      {ticket.state === "approval" && shown && (
        <Confirm open={approving} onOpenChange={setApproving} title="Approve and merge this change?" calm
                 description={"It merges into the main branch as it is shown on this page." + (ticket.floor.length > 0
                   ? " It touches the safety floor: " + ticket.floor.join("; ") + "." : "")
                   + (trial ? " It changes the repository's setup script: see the trial build on this page first." : "")}
                 yes="Approve and merge" yesBusy="Merging…" no="Not yet" request={menu}
                 onConfirm={() => approveCommit(shown.head_commit)} />
      )}
      <Sheet>
        <Column>
          <Part at={1}>
            {error && <Alert variant="destructive" className="mb-3">{error}</Alert>}
            {menu.error && <Alert variant="destructive" className="mb-3">{menu.error}</Alert>}
            {close.error && <Alert variant="destructive" className="mb-3">{close.error}</Alert>}
            <h1 className="text-lg font-semibold break-words">{ticket.title}</h1>
            {ticket.assignees && !ticket.issue_pending && (
              <p className="mt-1 text-sm text-muted-foreground">
                {assigned ? "Assigned to " + assigned : ticket.issue_ready ? "Ready · waiting for an assignee" : "Unassigned"}
              </p>
            )}
          </Part>
          <Part at={3}>{ticket.last_word && <LastWord word={ticket.last_word} />}</Part>
          <Part at={4}><TicketDetails ticket={ticket} /></Part>
          <Part at={6}>
            {(ticket.kind === "plan" || ticket.kind === "review" || ticket.children.length > 0) && <PlanTickets ticket={ticket} signed={signed} change={change} />}
          </Part>
          <Part at={7}>
            {installed.map(({ name, Previews }) => Previews && modules[name] && (
              <Previews key={name} items={ticket.previews} adjusting={adjusting} />
            ))}
            {heldForPrototype && (ticket.state === "ready" || ticket.state === "draft" || stopped) && (
              <Alert variant="warning">
                This ticket needs a prototype before work can start. Turn on Ideas and prototypes in{" "}
                <Link to="/setup/modules" className="underline">Setup, Modules</Link>.
              </Alert>
            )}
          </Part>
          <Part at={8}>
            {startable && (
              <div className="space-y-2">
                <p className="text-sm text-muted-foreground">
                  {ticket.worker === "" ? "Choose your GitHub login in Setup → Modules → GitHub to start work."
                    : blocked ? "To run this ticket here, assign it only to @" + ticket.worker + " on GitHub."
                    : ticket.worker && !assigned ? "Start assigns this issue to @" + ticket.worker + " and adds the ready label."
                    : stopped ? "The last session stopped. Start puts this ticket back in the queue."
                    : "This is a draft. Start puts it in the queue for an agent."}
                </p>
                {start.error && <Alert variant="destructive">{start.error}</Alert>}
                <Button size="lg" className="w-full sm:w-auto" busy={start.busy} disabled={blocked}
                        onClick={() => start.run(() => asOwner(signed, () => change(() => api.startTicket(id))))}>
                  {start.busy ? "Starting…" : "Start"}
                </Button>
              </div>
            )}
          </Part>
          <Part at={9}><AfterMergePanel ticket={ticket} signed={signed} change={change} /></Part>
          <Part at={9} className="space-y-3">
            {/* Outside the panel: after a refusal the ticket may no longer wait for approval, and the words must stay. */}
            {approve.error && <Alert variant="destructive">{approve.error}</Alert>}
            {/* Over the approval, so that it is read before the button under it is pressed. */}
            {trial && <TrialBuildPanel trial={trial} />}
            {ticket.state === "approval" && shown && (
              <section aria-labelledby="waits-for-approval" className={mergeable}>
                <h2 id="waits-for-approval" className="text-lg font-semibold">This change waits for your approval</h2>
                <p className="mt-1 text-sm">Look at the change and its evidence below, then approve it if it is what you wanted.</p>
                {ticket.floor.length > 0 && (
                  <div className="mt-2 text-sm">
                    <p className="font-medium">This change touches the safety floor:</p>
                    <ul role="list" className="list-disc pl-5">
                      {ticket.floor.map((rule) => <li key={rule}>{rule}</li>)}
                    </ul>
                  </div>
                )}
                {trial && (
                  <p className="mt-2 text-sm">
                    This change touches the repository's setup script. The trial build above says whether the script
                    builds as this change leaves it.
                  </p>
                )}
                <Button variant="success" size="lg" className="mt-3 w-full sm:w-auto" busy={approve.busy}
                        onClick={() => approveShown(shown.head_commit)}>
                  {approve.busy ? "Merging…" : "Approve and merge"}
                </Button>
              </section>
            )}
          </Part>
          <Part at={10} id="ticket-question">
            {question && (
              <section aria-labelledby="the-agent-asks" className={waits}>
                <h2 id="the-agent-asks" className="text-sm font-semibold text-warn">{asker}</h2>
                <Markdown lines className="mt-1 text-lg font-medium">{question}</Markdown>
                <Say label="Your answer" hint="Your answer goes to the agent, which carries on with it." button="Answer"
                     busyButton="Answering…" primary adjusting={modules.ideas ? adjusting : undefined} onSay={say} />
              </section>
            )}
          </Part>
          <Part at={11} id="ticket-choices">
            {openChoices && (
              <section aria-label="Choices" className="space-y-3">
                {ticket.choices.filter((c) => c.state === "open").map((c) => (
                  <ChoiceBox key={c.id} choice={c} signed={signed} change={change} />
                ))}
              </section>
            )}
          </Part>
          <Part at={12}>
            {ticket.evidence.length > 0 && (
              <EvidenceSection items={ticket.evidence} request={onTheWeb(ticket.change?.url ?? "") ? ticket.change!.url : undefined} />
            )}
          </Part>
          <Part at={13} id="ticket-follow-up">
            {ticket.state === "done" && (
              <FollowUp id={id} signed={signed} change={change} merged={ticket.change !== null}
                        onGitHub={ticket.source === "github" || Boolean(ticket.issue)} />
            )}
          </Part>
          <Part at={14} id="ticket-comments">
            <SectionHeader title="Comments" count={comments.length > 0 ? comments.length : undefined} />
            {comments.length === 0 ? (
              <p className="text-sm text-muted-foreground">No comments yet.</p>
            ) : (
              <Panel className="overflow-hidden">
                <ol role="list" aria-label="Comments" className="divide-y divide-border">
                  {comments.map((comment) => <Said key={comment.id} comment={comment} owner={signed.owner.name} />)}
                </ol>
              </Panel>
            )}
            {!question && (
              <Say label={changeOpen ? "Ask for a change" : "Add a comment"}
                   hint={changeOpen ? "Your comment sends the agent back to change it."
                     : "Kept on the ticket's thread, which the agent can read."}
                   button="Comment" busyButton="Sending…" adjusting={modules.ideas ? adjusting : undefined} onSay={say} />
            )}
          </Part>
          <Part at={15} id="ticket-activity">
            <div ref={activityRef} tabIndex={-1}>
              <SectionHeader title="Activity" />
              <TicketUsage ticket={ticket} breakdown />
            </div>
            {newest ? (
              <TicketActivityPanel signed={signed} sessions={ticket.sessions} activity={activity} />
            ) : (
              <p className="text-sm text-muted-foreground">
                {ticket.state === "draft" ? "Nothing yet. An agent begins once the ticket is started."
                  : "Waiting for an agent to pick this ticket up."}
              </p>
            )}
          </Part>
          <Part at={16} id="ticket-change">{shown && <ChangeSection change={shown} checking={ticket.state === "checks"} />}</Part>
          <Part at={17}>
            {installed.map(({ name, TicketBuilds }) => TicketBuilds && modules[name] && (
              <TicketBuilds key={name} ticket={ticket} signed={signed} onChanged={refresh} />
            ))}
          </Part>
          <Part at={18}>
            {ticket.choices.some((c) => c.state !== "open") && (
              <>
                <SectionHeader title="Earlier choices" />
                <ul role="list" aria-label="Earlier choices" className="space-y-1 text-sm text-muted-foreground">
                  {ticket.choices.filter((c) => c.state !== "open").map((c) => (
                    <li key={c.id} className="break-words">
                      {c.question} <span className="text-foreground">{c.state === "answered" ? `You chose: ${c.answer}` : "Dismissed"}</span>
                    </li>
                  ))}
                </ul>
              </>
            )}
          </Part>
        </Column>

        <Column>
          <Part at={2}>
            <Panel>
              <PanelSection>
                <Facts>
                  <Fact name="State">
                    <TicketStateBadge role="status" state={ticket.state} kind={ticket.kind} />
                    {/* Its session waits while its repository's image is built: it is working, and holds no slot. */}
                    <BuildWaitLine since={newest?.state === "working" ? newest.build_wait_since : null}
                                   className="mt-1 text-sm break-words text-info" />
                  </Fact>
                  {/* A run review belongs to no project: it says what it is where the project would be. */}
                  {ticket.kind === "review" ? <Fact name="Kind">Run review</Fact>
                    : ticket.project && <Fact name="Project">{ticket.project}</Fact>}
                  {/* The one repository it works in, said where its project has several. */}
                  {ticket.repo && several(ticket.project_id) && (
                    <Fact name="Repository"><span className="font-mono text-sm break-all">{ticket.repo}</span></Fact>
                  )}
                  {(ticket.kind === "plan" || ticket.round > 1 || ticket.priority || ticket.prototype_first || ticket.prepare) && (
                    <Fact name="Labels">
                      <span className="flex flex-wrap gap-1">
                        {ticket.kind === "plan" && <Tag>Plan</Tag>}
                        {ticket.prepare && <Tag title="Made by Prepare this repository: an agent writes its setup script">Prepares its repository</Tag>}
                        {ticket.round > 1 && <Tag>Follow-up</Tag>}
                        {ticket.priority && <Tag variant="warning">Priority</Tag>}
                        {ticket.prototype_first && <Tag>Prototype first</Tag>}
                      </span>
                    </Fact>
                  )}
                  {(ticket.issue_pending || onTheWeb(ticket.url)) && <Fact name="Issue"><IssueLink ticket={ticket} /></Fact>}
                  <Relations ticket={ticket} signed={signed} />
                </Facts>
              </PanelSection>
              <TicketPick ticket={ticket} signed={signed} change={change} />
            </Panel>
          </Part>
          <Part at={5}><Controls ticket={ticket} signed={signed} change={change} editing={editing} onEditing={setEditing} /></Part>
          <Part at={19}>
            {ticket.phases.length > 0 && (
              <>
                <SectionHeader title="Phases" />
                <Panel>
                  <ol role="list" aria-label="Phases" className="space-y-1.5 px-3 py-2.5 text-sm">
                    {ticket.phases.map((phase, n) => (
                      <li key={n} className="flex gap-2">
                        <Mark status={phaseMark(ticket, n)} />
                        <time dateTime={phase.at} className="w-28 shrink-0 text-muted-foreground">{when(phase.at)}</time>
                        <p className="min-w-0 break-words">
                          <span className="font-medium">{ticketStateLabel(phase.state)}</span>
                          {phase.by && <span className="text-muted-foreground"> · by {phase.by === signed.owner.name ? "you" : phase.by}</span>}
                        </p>
                      </li>
                    ))}
                  </ol>
                </Panel>
              </>
            )}
          </Part>
        </Column>
      </Sheet>
    </Shell>
  );
}

export function TicketPick({ ticket, signed, change }: { ticket: Ticket; signed: Signed; change: Change_ }) {
  return (
    <PanelSection>
      <TicketPicker agents={signed.meta.agents} value={ticket} fallback={ticket.effective_pick ?? null}
                    onChoose={(choice) => asOwner(signed, () => change(() => api.ticketSettings(ticket.id, choice)))} />
      {ticket.routing && <RoutingExplanation routing={ticket.routing} agents={signed.meta.agents} />}
    </PanelSection>
  );
}

function TicketDetails({ ticket }: { ticket: Ticket }) {
  const key = `foreman.ticket.${ticket.id}.details`;
  const [choice, setChoice] = React.useState(() => {
    try {
      const saved = localStorage.getItem(key);
      if (saved === "open" || saved === "closed") return saved === "open";
    } catch { /* Storage is optional. */ }
    return null;
  });
  const open = choice ?? ticket.state === "draft";
  // Save the manual choice immediately. A native toggle event can arrive after navigation.
  function toggle(event: React.MouseEvent) {
    event.preventDefault();
    setChoice(!open);
    try {
      localStorage.setItem(key, open ? "closed" : "open");
    } catch { /* Keep the choice for this visit. */ }
  }
  return (
    <details open={open} className="rounded-md border border-border bg-card text-card-foreground">
      <summary onClick={toggle} className="flex h-11 cursor-pointer items-center px-3 text-sm font-medium sm:h-8">
        Ticket details
      </summary>
      <div className="divide-y divide-border border-t border-border">
        <Words title="What is wanted">{ticket.wanted}</Words>
        {ticket.done_when && <Words title="What done looks like">{ticket.done_when}</Words>}
      </div>
    </details>
  );
}

/** A part of the ticket's own text, with its markdown shown and its line breaks kept as the owner typed them. */
export function Words({ title, children }: { title: string; children: string }) {
  return (
    <PanelSection>
      <h2 className="text-sm font-medium text-muted-foreground">{title}</h2>
      <Markdown lines className="mt-1">{children}</Markdown>
    </PanelSection>
  );
}

/** A box for the owner's words: an answer to the agent's question, or a comment. With `adjusting`, what the owner
    staged in a prototype on the page is listed beside it and goes out with the words; then the words may be empty. */
export function Say({ label, hint, button, busyButton, primary, adjusting, onSay }: {
  label: string; hint?: string; button: string; busyButton: string; primary?: boolean; adjusting?: Adjusting;
  onSay: (body: string, adjustments?: Adjustments) => Promise<void>;
}) {
  const [body, setBody] = React.useState("");
  const send = useRequest();
  const staged = adjusting?.sending;
  return (
    <form className="mt-3 space-y-3"
          onSubmit={(e) => {
            e.preventDefault();
            send.run(async () => {
              await onSay(body, staged);
              setBody("");
              adjusting?.sent();
            });
          }}>
      <TextField label={label} hint={hint} value={body} onChange={(e) => setBody(e.target.value)} required={!staged}
                 rows={3} />
      <StagedAdjustments adjusting={adjusting} />
      {send.error && <Alert variant="destructive">{send.error}</Alert>}
      <Button type="submit" variant={primary ? "default" : "outline"} size="lg" className="w-full sm:w-auto" busy={send.busy}>
        {send.busy ? busyButton : button}
      </Button>
    </form>
  );
}

/** One comment, saying first who made it. The Engine writes a comment's adjustments out at the end of its words, so
    they are listed under it only when the words lack them. */
export function Said({ comment, owner, revision }: { comment: Comment; owner: string; revision?: React.ReactNode }) {
  const who = comment.who === "owner" ? (comment.author === owner ? "You" : comment.author)
    : comment.who === "agent" ? "The agent" : "The factory";
  const unsaid = comment.adjustments
    && Object.keys(comment.adjustments).some((name) => !comment.body.includes(`- ${name}: `)) ? comment.adjustments : null;
  return (
    <li className={cn("px-3 py-2.5", comment.who === "owner" && "bg-background")}>
      <p className="text-sm">
        <span className="font-semibold">{who}</span>
        {revision ?? (comment.preview_rev != null && <span> · Prototype revision {comment.preview_rev}</span>)}
        <time dateTime={comment.created_at} className="text-muted-foreground"> · {when(comment.created_at)}</time>
      </p>
      <Markdown lines className="mt-1">{comment.body}</Markdown>
      {unsaid && <AdjustmentList adjustments={unsaid} className="mt-2" />}
    </li>
  );
}

export const onTheWeb = (url: string) => /^https?:\/\//.test(url);

/** Only the latest phase can still be running. A phase records entry, so look for
    a failed session or checks build that ended during it before marking it complete. */
function phaseMark(ticket: Ticket, index: number): MarkStatus {
  const phase = ticket.phases[index];
  const next = ticket.phases[index + 1];
  if (phase.state === "closed" || phase.state === "shelved") return "Cancelled";
  if (phase.state === "done") return "Completed";
  if (next) {
    if (next.state === "closed" || next.state === "shelved") return "Cancelled";
    const during = (end: string | null) => end && end >= phase.at && end <= next.at;
    if (phase.state === "checks") {
      if (phase.check_outcome === "failed") return "Failed";
      if (phase.check_outcome === "cancelled") return "Cancelled";
      if (!phase.check_outcome && next.state === "working") return "Unknown";
    }
    if (phase.state === "working" && ticket.sessions.some((s) => s.state === "failed" && during(s.ended_at))) return "Failed";
    return "Completed";
  }
  if (phase.state === "working") {
    const session = ticket.sessions.at(-1);
    if (session?.state === "failed") return "Failed";
    return session?.state === "working" && !session.job_wait_since && !session.build_wait_since ? "Running" : "Waiting";
  }
  if (phase.state === "checks") {
    const marks = ticket.change?.checks.map((check) => runStands(check).mark) ?? [];
    if (marks.includes("Running") || ticket.trial_build?.state === "building") return "Running";
    if (marks.includes("Failed")) return "Failed";
  }
  return "Waiting";
}

/** `checking`: the ticket waits on this change's checks. */
function ChangeSection({ change, checking }: { change: Change; checking: boolean }) {
  return (
    <>
      <SectionHeader title="Change" />
      <Panel>
        <PanelSection>
          <p className="font-medium break-words">{change.title}</p>
          <p className="mt-0.5 text-sm text-muted-foreground">
            {onTheWeb(change.url) ? (
              <a href={change.url} target="_blank" rel="noreferrer" className="text-primary underline">
                {change.host_number ? `Open change ${change.host_number}` : "Open the change"}
              </a>
            ) : (
              <>Branch <span className="font-mono break-all text-foreground">{change.branch}</span></>
            )}
          </p>
          {change.merged_at && (
            <p className="mt-0.5 text-sm font-medium text-ok">
              Merged <time dateTime={change.merged_at}>{when(change.merged_at)}</time>
            </p>
          )}
        </PanelSection>
        {change.checks.length > 0 ? (
          <PanelSection>
            <PanelTitle>Checks</PanelTitle>
            <Runs runs={change.checks} watching={checking} label="Checks" className="mt-1" />
          </PanelSection>
        ) : checking && (
          <PanelSection>
            <p className="flex gap-2 text-sm text-muted-foreground">
              <Mark status="Waiting" />Waiting for checks to be reported.
            </p>
          </PanelSection>
        )}
        <PanelSection><Markdown>{change.body}</Markdown></PanelSection>
      </Panel>
    </>
  );
}

export type Change_ = (request: () => Promise<{ ticket: Ticket }>) => Promise<void>;

/** What the owner can set on the ticket: how it is run, what it says, and closing it. One disclosure, closed at first. */
function Controls({ ticket, signed, change, editing, onEditing: setEditing }: {
  ticket: Ticket; signed: Signed; change: Change_; editing: boolean; onEditing: (editing: boolean) => void;
}) {
  const box = React.useRef<HTMLDetailsElement>(null);
  // "Edit ticket" in the actions sheet opens the options and brings the form into view.
  React.useEffect(() => {
    if (!editing || !box.current) return;
    box.current.open = true;
    box.current.scrollIntoView({ behavior: "smooth", block: "start" });
  }, [editing]);
  const save = useRequest();
  const close = useRequest();
  const set = (settings: Parameters<typeof api.ticketSettings>[1]) =>
    save.run(() => asOwner(signed, () => change(() => api.ticketSettings(ticket.id, settings))));
  const editable = ticket.state === "draft" || ticket.state === "ready";
  const open = ticket.state !== "done" && ticket.state !== "closed";
  if (!editable && !open && ticket.state === "closed") return null;
  return (
    <details ref={box} className="scroll-mt-14 rounded-md border border-border bg-card">
      <summary className="flex h-11 cursor-pointer items-center px-3 text-sm font-medium sm:h-8">Ticket options</summary>
      <div className="space-y-3 border-t border-border px-3 py-2.5">
        <CheckField label="Priority" hint={PRIORITY} checked={ticket.priority} disabled={save.busy}
                    onChange={(on) => set({ priority: on })} />
        <CheckField label="I approve this change myself" hint={MERGES_BY_ITSELF} checked={ticket.approval}
                    disabled={save.busy} onChange={(on) => set({ approval: on })} />
        {ticket.kind === "ship" && installed.map(({ name, PrototypeFirst }) => PrototypeFirst && signed.meta.modules[name] && (
          <PrototypeFirst key={name} checked={ticket.prototype_first} disabled={save.busy}
                          onChange={(on) => set({ prototype_first: on })} />
        ))}
        {save.error && <Alert variant="destructive">{save.error}</Alert>}
        {(ticket.issue || ticket.issue_pending) && (
          <p className="text-sm text-muted-foreground">
            These settings are kept as labels on the ticket's issue, and can be changed there too.
          </p>
        )}
        {editable && (editing
          ? <EditForm ticket={ticket} signed={signed} change={change} onDone={() => setEditing(false)} />
          : <Button variant="outline" onClick={() => setEditing(true)}>Edit</Button>)}
        {open && (
          <div className="space-y-2">
            {close.error && <Alert variant="destructive">{close.error}</Alert>}
            <Confirm trigger="Close ticket" title="Close this ticket for good?" yes="Yes, close it" yesBusy="Closing…"
                     no="Keep it" request={close}
                     onConfirm={() => asOwner(signed, () => change(() => api.closeTicket(ticket.id)))} />
          </div>
        )}
      </div>
    </details>
  );
}

function EditForm({ ticket, signed, change, onDone }: { ticket: Ticket; signed: Signed; change: Change_; onDone: () => void }) {
  const [title, setTitle] = React.useState(ticket.title);
  const [wanted, setWanted] = React.useState(ticket.wanted);
  const [doneWhen, setDoneWhen] = React.useState(ticket.done_when);
  const save = useRequest();
  return (
    <form className="space-y-3"
          onSubmit={(e) => {
            e.preventDefault();
            save.run(() => asOwner(signed, async () => {
              await change(() => api.editTicket(ticket.id, { title, wanted, done_when: doneWhen }));
              onDone();
            }));
          }}>
      <Field label="Title" hint={TICKET_SAYS.title} value={title} onChange={(e) => setTitle(e.target.value)} required
             maxLength={200} />
      <TextField label="What is wanted" hint={TICKET_SAYS.wanted} value={wanted}
                 onChange={(e) => setWanted(e.target.value)} required rows={5} />
      <TextField label="What done looks like" note="optional" hint={TICKET_SAYS.doneWhen} value={doneWhen}
                 onChange={(e) => setDoneWhen(e.target.value)} rows={3} />
      {save.error && <Alert variant="destructive">{save.error}</Alert>}
      <div className="flex gap-2">
        <Button type="submit" busy={save.busy}>{save.busy ? "Saving…" : "Save"}</Button>
        <Button variant="outline" disabled={save.busy} onClick={onDone}>Cancel</Button>
      </div>
    </form>
  );
}

/** Reopen a done ticket with what to change. Under the heading, what a follow-up is and when to write a new ticket
    instead. `merged`: the ticket has a change, which is what those words are about; a run review has none.
    `onGitHub`: the ticket has an issue on GitHub, which the Engine opens again with it. */
function FollowUp({ id, signed, change, merged, onGitHub }: {
  id: number; signed: Signed; change: Change_; merged: boolean; onGitHub: boolean;
}) {
  return (
    <section aria-labelledby="follow-up">
      <h2 id="follow-up" className="text-sm font-semibold">Follow up</h2>
      {merged && (
        <p className="mt-1 max-w-160 text-sm text-muted-foreground">
          This ticket's change has merged. To change something about it, say what: the ticket opens again and an agent
          makes a new change on top. For new work, write a new ticket.{onGitHub && " Its issue reopens too."}
        </p>
      )}
      <Say label="Say what to change" hint="Only the change: the ticket already holds what was wanted." button="Follow up"
           busyButton="Sending…" onSay={(body) => asOwner(signed, () => change(() => api.followUp(id, body)))} />
    </section>
  );
}

/** Something the agent left to decide. The work does not wait for it. */
function ChoiceBox({ choice, signed, change }: { choice: Choice; signed: Signed; change: Change_ }) {
  const send = useRequest();
  const answer = (value: string | null) =>
    send.run(() => asOwner(signed, () => change(() => api.answerChoice(choice.id, value))));
  return (
    <div className={waits}>
      <h2 className="text-sm font-semibold text-warn">The agent left a choice</h2>
      <Markdown lines className="mt-1 text-lg font-medium">{choice.question}</Markdown>
      <p className="text-sm text-muted-foreground">The work carries on without it.</p>
      {send.error && <Alert variant="destructive" className="mt-2">{send.error}</Alert>}
      <div className="mt-3 flex flex-wrap gap-2">
        {choice.options.map((option) => (
          <Button key={option} size="lg" disabled={send.busy} onClick={() => answer(option)}>{option}</Button>
        ))}
        <Button variant="outline" size="lg" disabled={send.busy} onClick={() => answer(null)}>Dismiss</Button>
      </div>
    </div>
  );
}

/** What the agent attached to back its claim: pictures and recordings side by side, each opening at its full size,
    then files of output as links. `request` is the pull request's address: when pictures are missing there, it says so. */
export function EvidenceSection({ items, request }: { items: Evidence[]; request?: string }) {
  const seen = items.filter(isShown);
  const files = items.filter((item) => !isShown(item));
  const [viewing, view] = React.useState<number | null>(null); // the index in `seen` the full-screen viewer is on
  return (
    <>
      <SectionHeader title="Evidence" count={items.length} />
      <ul role="list" aria-label="Evidence" className="grid gap-3 sm:grid-cols-2">
        {seen.map((item, i) => (
          <li key={item.id}>
            <Panel className="relative overflow-hidden">
              {item.media_type.startsWith("image/") ? (
                <a href={item.url} target="_blank" rel="noreferrer" aria-label={`Open ${item.name} at its full size`}
                   onClick={(e) => {
                     if (e.metaKey || e.ctrlKey || e.shiftKey || e.button !== 0) return; // a new tab still opens the file itself
                     e.preventDefault();
                     view(i);
                   }}>
                  <img src={item.url} alt={item.caption || item.name} className="block h-72 w-full bg-muted object-contain" />
                </a>
              ) : (
                <>
                  <video src={item.url} controls preload="metadata" className="block h-72 w-full bg-muted object-contain" />
                  <button type="button" aria-label={`View ${item.name} full screen`} onClick={() => view(i)}
                          className="absolute top-2 right-2 rounded-md bg-[rgb(0_0_0/0.6)] px-2 py-1 text-xs text-[#fff]">Full screen</button>
                </>
              )}
              <p className="px-3 py-2 text-sm break-words text-muted-foreground">{item.caption || item.name}</p>
            </Panel>
          </li>
        ))}
        {files.map((item) => (
          <li key={item.id} className="sm:col-span-2">
            <Panel className="px-3 py-2 text-sm">
              <a href={item.url} target="_blank" rel="noreferrer" className="text-primary underline break-all">{item.name}</a>
              {item.caption && <p className="mt-0.5 break-words text-muted-foreground">{item.caption}</p>}
            </Panel>
          </li>
        ))}
      </ul>
      {viewing !== null && <EvidenceViewer items={seen} start={viewing} onClose={() => view(null)} />}
      {request && seen.some((item) => !item.on_change) && (
        <p className="mt-2 text-sm text-muted-foreground">
          The <a href={request} target="_blank" rel="noreferrer" className="underline">pull request</a> lists these but does
          not show every picture. GitHub takes pictures only with an upload token, which you set
          in <Link to="/setup/modules" className="underline">Setup, Modules</Link>, under GitHub.
        </p>
      )}
    </>
  );
}

const isShown = isViewable;
