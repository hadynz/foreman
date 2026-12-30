/* The latest message and decision stay together. Details and history open in place, including
   when reached from the actions sheet or an activity link. */
import * as React from "react";
import {
  ChevronRightIcon, RotateCcwIcon, SquarePlusIcon,
  ArrowRightIcon, ChevronDownIcon, ExpandIcon, FolderIcon, LayersIcon, PaperclipIcon, Settings2Icon,
  ExternalLinkIcon, FlagIcon, GitMergeIcon, GitPullRequestIcon, LinkIcon, ListChecksIcon, MessageSquareIcon,
  MessageSquarePlusIcon, MessageSquareReplyIcon, PencilIcon, PlayIcon, ActivityIcon, XIcon, HourglassIcon,
} from "lucide-react";
import {
  api, ApiError, ticketPath, type Design, type Adjustments, type Change, type Choice, type Comment, type Evidence, type Picture, type Ticket,
} from "../lib/api";
import { installed, ticketEnabled, type TicketPrototypes } from "../lib/modules";
import { TicketUsage } from "../bench/preview";
import { Link, navigate, useLocation } from "../lib/router";
import { useSeveralRepos } from "../lib/projects";
import { useRequest } from "../lib/use-request";
import { useTicket } from "../lib/use-ticket";
import { cn, when } from "../lib/utils";
import { Mark, type MarkStatus } from "../components/status-mark";
import { AfterMergePanel, Runs, runStands } from "../components/after-merge";
import { TicketActivityPanel } from "../components/ticket-activity";
import { UpNextTime } from "../components/up-next";
import { Confetti } from "../components/confetti";
import { BuildWaitLine, TrialBuildPanel } from "../components/image";
import { Markdown } from "../components/markdown";
import { PasteError, PictureGallery, PictureStrip, usePasteImages } from "../components/pictures";
import { RoutingExplanation } from "../components/routing-explanation";
import { TicketPicker } from "../components/pick";
import { PlanTickets, Relations } from "../components/plan";
import { AdjustmentList, StagedAdjustments, useAdjustments, type Adjusting } from "../components/adjustments";
import { asOwner, Shell, type PageActions, type Signed } from "../components/shell";
import { IssueLink, ticketStateLabel, ticketStateSays, TicketStateBadge } from "../components/ticket-state";
import { Alert } from "../components/ui/alert";
import { Button } from "../components/ui/button";
import { Confirm } from "../components/confirm";
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuSeparator,
         DropdownMenuTrigger } from "../components/ui/dropdown-menu";
import { ConfirmationSlot, useConfirm } from "../components/confirmation";
import {
  CriteriaTable, earlierReports, hasEarlier, ReviewTabs, ReviewWording, useReviewFiles,
  type ReviewFiles, type ReviewPage,
} from "../components/criteria-review";
import { EvidenceSummary } from "../components/evidence-summary";
import { EvidenceVersion } from "../components/evidence-version";
import { useEvidenceViewer } from "../components/evidence-viewer";
import { type Comparison, type GalleryEntry, comparisonKind, distinctFiles, evidenceEntries, historical, isViewable, leadEvidence, rank, sourceLabel, unclassified } from "../lib/evidence";
import { CheckField, Field, TextField } from "../components/fields";
import { Fact, Facts, Fold, Panel, PanelSection, PanelTitle, SectionHeader, Tag } from "../components/ui/list";
import { ModuleOff } from "./modules";
import { ContextFrom, MERGES_BY_ITSELF, PRIORITY, TICKET_SAYS } from "./new-ticket";

function reveal(id: string) {
  const target = document.getElementById(id);
  const details = target?.closest("details");
  if (details) details.open = true;
  target?.scrollIntoView({ behavior: "smooth", block: "start" });
  return target;
}

const waits = "rounded-md border border-warn/40 bg-warn/5 p-4 sm:p-3"; // something that waits on the owner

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

const STARTED = "Ticket started. It is in the queue for an agent.";

export function TicketPage({ id, signed }: { id: number; signed: Signed }) {
  const { ticket, activity, error, missing, moduleOff, refresh, change } = useTicket(id, signed.onSignedOut);
  const head = ticket?.change?.head_commit;
  const previous = React.useRef(head);
  const [newRevision, setNewRevision] = React.useState<string>();
  React.useEffect(() => {
    if (previous.current && previous.current !== head) setNewRevision(head);
    previous.current = head;
  }, [head]);
  const [page, setPage] = React.useState<ReviewPage>("Criteria");
  const review = ticket?.criteria_review;
  const tabbed = !!review?.criteria.length;
  const { modules } = signed.meta;
  const Previews = installed.find((m) => modules[m.name] && m.Previews)?.Previews;
  const designs = Previews ? ticket?.designs : undefined;
  const evidence = ticket?.evidence ?? [];
  const attachments = Previews ? evidence : evidence.map(({ design: _design, ...file }) => file);
  const files = useReviewFiles(attachments, designs, newRevision);
  const start = useRequest();
  const retry = useRequest();
  const close = useRequest();
  const menu = useRequest();                 // what the actions sheet asks of the Engine; its refusal shows at the top
  const [closing, setClosing] = React.useState(false);
  const [approving, setApproving] = React.useState<string | null>(null);
  const [editing, setEditing] = React.useState(false);
  const [copied, setCopied] = React.useState(false);
  const adjusting = useAdjustments(ticket); // what the owner staged in a prototype shown here, sent with their next reply
  const confetti = useMerged(ticket);
  const several = useSeveralRepos(signed.onSignedOut);
  const [discussing, discuss] = React.useState(false);
  const [writing, writeIn] = React.useState<string>();
  // The box to put the cursor in, a new object each time it is asked for. Focusing it waits for React to show the box:
  // a box still hidden takes no focus, and a frame can come before that render when the page is busy.
  const [focusing, setFocusing] = React.useState<{ id: string }>();
  React.useEffect(() => {
    if (focusing && writing === focusing.id) {
      reveal(focusing.id)?.querySelector("textarea")?.focus({ preventScroll: true });
      setFocusing(undefined);
    }
  }, [focusing, writing]);
  // The button to give the focus back to once Cancel has closed a box and the render shows the button again.
  const [refocus, setRefocus] = React.useState<string>();
  React.useEffect(() => {
    if (refocus && !writing) {
      document.getElementById(refocus)?.focus({ preventScroll: true });
      setRefocus(undefined);
    }
  }, [refocus, writing]);
  const [following, setFollowing] = React.useState(false);
  const confirm = useConfirm();
  React.useEffect(() => {
    const linked = history.state?.linked;
    if (linked && ticket?.follow_up_context) {
      history.replaceState(null, "");
      const result = linked === "draft" ? "saved as a draft" : "added to the queue";
      confirm(`${ticket.key} ${result}. ${ticket.follow_up_context.key} stays done.`);
    }
  }, [ticket, confirm]);
  const current = React.useRef<HTMLDetailsElement>(null);
  const focus = useLocation().search.get("focus");
  const loadedId = ticket?.id;
  React.useEffect(() => {
    if (focus === "activity" && loadedId) {
      reveal("ticket-activity")?.querySelector("summary")?.focus({ preventScroll: true });
    }
  }, [focus, loadedId]);
  const pending = ticket?.sessions.at(-1)?.question;
  React.useEffect(() => {
    if (current.current) current.current.open = true;
  }, [pending, ticket?.state, ticket?.last_word?.at]);
  React.useEffect(() => {
    if (ticket?.state !== "done") {
      setFollowing(false);
      writeIn((target) => target === "ticket-follow-up" ? undefined : target);
    }
  }, [ticket?.state]);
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
  // A question is also a comment. Keep it out of the thread until the owner answers.
  const asked = question ? [...ticket.comments].reverse().find((c) => c.who !== "owner" && c.body === question) : null;
  const factoryAsks = asked?.who === "factory";
  const asker = factoryAsks ? "The factory asks" : "The agent asks";
  const comments = ticket.comments.filter((c) => c !== asked);
  const word = ticket.last_word;
  // Only a reply to a wait counts as an answer. A comment on a change can also restart work.
  const wait = [...ticket.phases].reverse().find((phase) => phase.state === "needs_owner");
  const resumed = wait && ticket.phases[ticket.phases.indexOf(wait) + 1];
  const answer = !question && word && wait && word.at <= wait.at && resumed?.state === "working"
    ? comments.find((c) => c.who === "owner" && c.created_at >= wait.at && c.created_at <= resumed.at) : undefined;
  const say = async (body: string, adjustments?: Adjustments, pictures?: number[]) => {
    await asOwner(signed, () => change(() => api.comment(id, body, adjustments, adjusting.previewId, pictures)));
    if (question) writeIn(undefined);
    else discuss(true);
  };
  // While the change is open, a comment sends the agent back to change it.
  const changeOpen = ticket.state === "checks" || ticket.state === "approval";
  const shown = ticket.change;
  const recovery = shown?.recovery && (
    <Verification change={shown} busy={retry.busy} error={retry.error} retry={(hold) => retry.run(async () => {
      try {
        await asOwner(signed, () => change(() => api.retryVerification(id, shown.head_commit, hold)));
      } catch (e) {
        if (e instanceof ApiError && e.status === 409) await refresh();
        throw e;
      }
    }, "Verification requested.")} />
  );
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

  const assigned = ticket.assignees?.map((login) => "@" + login).join(", ");
  const blocked = ticket.worker === "" || (!!assigned && !ticket.mine);

  // Where the ticket stands and what can be done to it, at the top right of the bar, so that both are in reach however
  // far down the page the owner has read.
  const live = ticket.state !== "done" && ticket.state !== "closed";
  const { label: stateLabel, tone, hollow } = ticketStateSays(ticket.state, ticket.kind);
  const held = !!shown?.recovery?.hold;
  const label = held ? "Checks on hold" : ticket.state === "checks" && shown?.verification ? "Verifying checks" : stateLabel;
  const jump = (id: string) => () => {
    if (tabbed && (id === "ticket-evidence" || id === "ticket-change")) {
      setPage(id === "ticket-change" ? "Checks" : "Evidence");
      requestAnimationFrame(() => reveal("ticket-review"));
      return;
    }
    if (id === "ticket-comments") discuss(true);
    requestAnimationFrame(() => reveal(id));
  };
  // The box is focused once it is shown: see the effect on `focusing` above.
  const write = (id: string) => () => {
    writeIn(id);
    setFocusing({ id });
  };
  const hasPreviews = !!Previews && (ticket.previews.length > 0 || !!ticket.designs?.[0]?.preview_id);
  // Whether the page offers Start now, and may press it: the same test as the Start button further down.
  const missingVisual = ticket.evidence_summary?.gaps.some(g => g.reason === "missing_visual");
  const hasEvidence = missingVisual || attachments.length > 0 || !!designs?.length || !!review?.history.length || !!review?.earlier_versions.length;
  const startable = !heldForPrototype && (ticket.state === "draft" || stopped);
  const openChoices = ticket.choices.some((c) => c.state === "open");
  const done = ticket.state === "done" && ticket.kind !== "review" && ticket.kind !== "idea";
  const actions: PageActions = {
    status: { label, tone: held ? "warning" : tone, hollow },
    title: "Ticket actions",
    groups: [
      {
        // What the ticket waits on the owner for, first: the same buttons the page has further down.
        items: [
          ...(startable && !blocked ? [{
            label: "Start", icon: PlayIcon,
            onSelect: () => menu.run(() => asOwner(signed, () => change(() => api.startTicket(id))), STARTED),
          }] : []),
          ...(ticket.state === "approval" && shown?.can_approve ? [{
            label: "Approve and merge", icon: GitMergeIcon, onSelect: () => setApproving(shown.head_commit),
          }] : []),
          ...(question ? [{
            label: asker === "The factory asks" ? "Answer the factory" : "Answer the agent", icon: MessageSquareReplyIcon,
            onSelect: write("ticket-question"),
          }] : []),
          ...(openChoices ? [{ label: "Answer the agent's choice", icon: ListChecksIcon, onSelect: jump("ticket-choices") }] : []),
          ...(done ? [{
            label: "Follow up", icon: MessageSquarePlusIcon, onSelect: () => {
              if (current.current) current.current.open = true;
              document.getElementById("follow-up-menu")?.scrollIntoView({ block: "center" });
              setFollowing(true);
            },
          }] : []),
        ],
      },
      {
        items: [
          ...(live ? [{
            label: "Priority", icon: FlagIcon, on: ticket.priority, keepOpen: true,
            onSelect: () => menu.run(() => asOwner(signed, () => change(() => api.ticketSettings(id, { priority: !ticket.priority }))),
              ticket.priority ? "Priority taken off." : "Marked as priority."),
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
          ...(hasPreviews ? [{ label: "All prototypes", icon: LayersIcon, onSelect: jump("ticket-prototypes") }] : []),
          ...(hasEvidence ? [{ label: "Evidence", icon: PaperclipIcon, onSelect: jump("ticket-evidence") }] : []),
          { label: "Activity", icon: ActivityIcon, onSelect: jump("ticket-activity") },
          ...(ticket.phases.length ? [{ label: "Phases", icon: FlagIcon, onSelect: jump("ticket-phases") }] : []),
        ],
      },
    ],
  };
  const approvingChange = ticket.state === "approval" && shown?.can_approve;
  const replyId = question ? "ticket-question" : "ticket-comment";
  const replyLabel = question ? "Answer" : changeOpen ? "Ask for a change" : "Add a comment";
  const toggleReply = (target: string) => writing === target ? writeIn(undefined) : write(target)();
  // An open box takes the place of the button that opened it, and the row of buttons moves under it: the box's own
  // send button is then the one filled button for the next step, beside a Cancel that closes the box again.
  const boxOpen = done ? writing === "ticket-follow-up" : writing === replyId;
  const closeBox = () => {
    writeIn(undefined);
    setRefocus(done ? "follow-up-menu" : "ticket-reply");
  };
  // While Start or Approve and merge is the filled button, a comment is the quieter choice, closed or open.
  const quietReply = approvingChange || startable || !!recovery;
  const actionRow = (
    <div className="flex flex-wrap gap-2">
      {approvingChange && <Button variant="success" className={cn("flex-1 sm:flex-none", tabbed && "max-sm:gap-1 max-sm:px-2 max-sm:text-[13px]")} onClick={() => setApproving(shown.head_commit)}>
        <GitMergeIcon /> Approve and merge
      </Button>}
      {boxOpen ? null : done ? (
        <FollowUpMenu ticket={ticket} open={following} onOpenChange={setFollowing}
                      reopen={write("ticket-follow-up")} />
      ) : <Button id="ticket-reply" variant={quietReply ? "outline" : "default"} aria-expanded={false}
                  className={cn("flex-1 px-3 font-semibold sm:flex-none", tabbed && "max-sm:px-2 max-sm:text-[13px]")} onClick={() => toggleReply(replyId)}>
        {replyLabel}{question && <ArrowRightIcon />}
      </Button>}
      <Button variant="ghost" aria-expanded={discussing} className={cn("flex-1 px-2 sm:flex-none", tabbed && "max-sm:flex-none")}
              onClick={() => discuss(!discussing)}>
        <MessageSquareIcon /><span className={tabbed ? "max-sm:sr-only" : undefined}>
          {comments.length ? `${comments.length} comment${comments.length === 1 ? "" : "s"}` : "Comments"}
        </span>
      </Button>
    </div>
  );
  // Opened from its button, the comment box is the next step; shown with the thread of a done ticket, Follow up is.
  const commentBox = (
    <div id="ticket-comment" hidden={writing !== "ticket-comment" && !(done && discussing)} className="scroll-mt-14">
      <Say label={changeOpen ? "Ask for a change" : "Add a comment"}
           hint={changeOpen ? "Your comment sends the agent back to change it."
             : "Kept on the ticket's thread, which the agent can read."}
           button="Comment" busyButton="Sending…" said={changeOpen ? "Change requested. The agent goes back to it." : "Comment sent."}
           primary={!done && !quietReply} cancel={done ? undefined : closeBox}
           adjusting={modules.ideas ? adjusting : undefined}
           onSay={say} />
    </div>
  );
  const selectPage = (next: ReviewPage) => {
    setPage(next);
    const panel = document.getElementById("ticket-review");
    if (!panel || panel.getBoundingClientRect().top < 48) {
      requestAnimationFrame(() => reveal("ticket-review"));
    }
  };
  const showHistory = () => {
    setPage("Evidence");
    requestAnimationFrame(() => {
      const history = document.getElementById("earlier-evidence") as HTMLDetailsElement | null;
      if (!history) return;
      history.open = true;
      history.querySelector("summary")?.focus({ preventScroll: true });
      history.scrollIntoView({ block: "start" });
    });
  };
  const summary = <EvidenceSummary ticket={ticket} visit={(next, selector) => {
    if (tabbed) setPage(next);
    requestAnimationFrame(() => {
      const panel = document.getElementById(next === "Criteria" ? "review-panel" : "ticket-evidence");
      const target = panel?.querySelector<HTMLElement>(selector);
      if (!target) return;
      for (let node = target.parentElement; node; node = node.parentElement) {
        if (node instanceof HTMLDetailsElement) node.open = true;
      }
      target.focus({ preventScroll: true });
      target.scrollIntoView({ block: "center" });
    });
  }} />;
  const evidenceSection = (
    <EvidenceSection items={attachments} designs={designs} round={ticket.round} missingVisual={missingVisual} revision={newRevision}
      request={shown && onTheWeb(shown.url) ? shown.url : undefined} compact
      reports={review && earlierReports(review, files)} reviewFiles={tabbed ? files : undefined} />
  );
  const content = (prototypes?: TicketPrototypes) => (
    <div className="max-w-6xl space-y-3">
      <div>
        {error && <Alert variant="destructive" className="mb-3">{error}</Alert>}
        {menu.error && <Alert variant="destructive" className="mb-3">{menu.error}</Alert>}
        {close.error && <Alert variant="destructive" className="mb-3">{close.error}</Alert>}
        <h1 className="text-xl font-bold tracking-tight break-words">{ticket.title}</h1>
        {ticket.assignees && !ticket.issue_pending && (
          <p className="mt-1 text-sm text-muted-foreground">
            {assigned ? "Assigned to " + assigned : ticket.issue_ready ? "Ready · waiting for an assignee" : "Unassigned"}
          </p>
        )}
        <span role="status" className="sr-only">{label}</span>
        {ticket.follow_up_context && ticket.parent && (
          <div className="mt-2 max-w-160 space-y-2">
            <ConfirmationSlot />
            <Link to={`/tickets/${ticket.parent.id}`} className="block text-sm font-medium break-words text-primary">
              Filed from {ticket.parent.key} · {ticket.parent.title}
            </Link>
            <ContextFrom source={ticket.follow_up_context} compact />
          </div>
        )}
        <TicketDetails ticket={ticket}>
          <Panel>
            <PanelSection>
              <Facts>
                <Fact name="State">
                  {label === stateLabel ? <TicketStateBadge state={ticket.state} kind={ticket.kind} /> : label}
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
        </TicketDetails>
        <BuildWaitLine since={newest?.state === "working" ? newest.build_wait_since : null}
                       className="text-sm break-words text-info" />
      </div>
      <div className="grid items-start gap-4 lg:grid-cols-[minmax(0,1fr)_20rem] lg:gap-7">
        <div className="flex min-w-0 flex-col gap-4">
          <section aria-label={question ? asker : "Latest update"} className="rounded-lg border border-border bg-card">
            <details ref={current} open className="group/current scroll-mt-14">
              <summary className="flex min-h-11 cursor-pointer items-center gap-2 p-3.5 text-sm before:hidden! hover:bg-background group-open/current:pb-2 sm:p-3">
                <span className="flex min-w-0 flex-1 flex-wrap items-center gap-x-2 gap-y-1">
                  <span className="font-semibold">{factoryAsks ? asker : word || question ? "The agent's last word" : label}</span>
                  {(question || approvingChange) && (
                    <span className="rounded-sm bg-warn/10 px-1.5 py-0.5 text-xs font-medium text-warn">
                      {question ? "Answer needed" : "Approval needed"}
                    </span>
                  )}
                  {!tabbed && !question && shown?.host_number && (
                    <span className="text-xs font-normal text-muted-foreground">Change #{shown.host_number}</span>
                  )}
                  {answer && <span className="rounded-sm bg-ok/10 px-1.5 py-0.5 text-xs font-medium text-ok">Answered</span>}
                  {(asked || word) && <time className="ml-auto text-xs text-muted-foreground">{when(asked?.created_at ?? word!.at)}</time>}
                </span>
                <ChevronDownIcon className="size-4 shrink-0 text-muted-foreground group-open/current:rotate-180" />
              </summary>
              <div className="flex min-w-0 flex-col gap-3 px-3.5 pb-3.5 sm:px-3 sm:pb-3">
                {!ticket.follow_up_context && <ConfirmationSlot />}
                {!tabbed && newRevision && ticket.evidence.length > 0 && (
                  <p role="status" className="rounded-md bg-info/10 px-3 py-2 text-sm text-info">
                    New revision <code>{newRevision.slice(0, 8)}</code> · Evidence labels updated.
                  </p>
                )}
                {(question || word) && (
                  <Markdown lines className={tabbed && !question ? "text-sm leading-snug" :
                    "text-sm text-muted-foreground [&>p:first-child]:text-lg [&>p:first-child]:leading-snug [&>p:first-child]:font-semibold [&>p:first-child]:text-foreground"}>
                    {question || word!.body}
                  </Markdown>
                )}
                {question && word && (factoryAsks || word.body !== question) && (
                  <div className="border-l-2 border-border pl-3 text-sm">
                    <p className="text-muted-foreground">The agent's last word · {when(word.at)}</p>
                    <Markdown lines>{word.body}</Markdown>
                  </div>
                )}
                {answer && (
                  <div className="border-l-2 border-ok pl-3 text-sm">
                    <p className="font-semibold">You answered <time className="font-normal text-muted-foreground">{when(answer.created_at)}</time>
                      {prototypes?.revision(answer.preview_id)}
                    </p>
                    <Markdown lines>{answer.body}</Markdown>
                  </div>
                )}
                {question && prototypes?.thumbnail}
                {heldForPrototype && (ticket.state === "ready" || ticket.state === "draft" || stopped) && (
                  <Alert variant="warning">
                    This ticket needs a prototype before work can start. Turn on Ideas and prototypes in{" "}
                    <Link to="/setup/modules" className="underline">Settings, Modules</Link>.
                  </Alert>
                )}
                {startable && (
                  <div className="space-y-2">
                    <p className="text-sm text-muted-foreground">
                      {ticket.worker === "" ? "Choose your GitHub login in Settings → Modules → GitHub to start work."
                        : blocked ? "To run this ticket here, assign it only to @" + ticket.worker + " on GitHub."
                        : ticket.worker && !assigned ? "Start assigns this issue to @" + ticket.worker + " and adds the ready label."
                        : stopped ? "The last session stopped. Start puts this ticket back in the queue."
                        : "This is a draft. Start puts it in the queue for an agent."}
                    </p>
                    {start.error && <Alert variant="destructive">{start.error}</Alert>}
                    <Button size="lg" className="w-full sm:w-auto" busy={start.busy} disabled={blocked}
                            onClick={() => start.run(() => asOwner(signed, () => change(() => api.startTicket(id))), STARTED)}>
                      {start.busy ? "Starting…" : "Start"}
                    </Button>
                  </div>
                )}
                {trial && <TrialBuildPanel trial={trial} />}
                {!tabbed && !question && shown && (recovery || <CheckSummary change={shown} />)}
                {!tabbed && summary}
                {!tabbed && !question && ticket.evidence.length > 0 && <EvidencePreview items={attachments} designs={designs} revision={newRevision} />}
                {!tabbed && (shown || hasEvidence || review) && (
                  <div className="flex flex-wrap gap-x-4 text-sm font-medium text-primary">
                    {review && <button type="button" className="min-h-8" onClick={() => selectPage("wording")}>Review wording</button>}
                    {shown && <button type="button" className="min-h-8" onClick={jump("ticket-change")}>Change and checks</button>}
                    {hasEvidence && <button type="button" className="min-h-8" onClick={jump("ticket-evidence")}>View all evidence</button>}
                  </div>
                )}
                {approvingChange && <>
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
                </>}
                {!boxOpen && actionRow}
                {question && (
                  <div id="ticket-question" hidden={writing !== "ticket-question"} className="scroll-mt-14">
                    <Say label="Your answer" hint="Your answer goes to the agent, which carries on with it." button="Send answer"
                         busyButton="Answering…" said="Answer sent. The agent carries on with it." primary cancel={closeBox}
                         adjusting={modules.ideas ? adjusting : undefined} onSay={say} />
                  </div>
                )}
                {done && (
                  <div id="ticket-follow-up" hidden={writing !== "ticket-follow-up"} className="scroll-mt-14">
                    <FollowUp id={id} ticketKey={ticket.key} signed={signed} change={change} cancel={closeBox}
                              onGitHub={ticket.source === "github" || Boolean(ticket.issue)} />
                  </div>
                )}
                {!question && !done && commentBox}
                {boxOpen && actionRow}
                <div id="ticket-comments" hidden={!discussing} className="scroll-mt-14">
                  {comments.length ? (
                    <ol role="list" aria-label="Comments" className="divide-y divide-border overflow-hidden rounded-md border border-border">
                      {comments.map((comment) => <Said key={comment.id} comment={comment} owner={signed.owner.name}
                                                      revision={prototypes?.revision(comment.preview_id)} />)}
                    </ol>
                  ) : <p className="text-sm text-muted-foreground">No comments yet.</p>}
                </div>
                {!question && done && commentBox}
              </div>
            </details>
            {review && (tabbed || page === "wording") && (
              <div id="ticket-review" className="scroll-mt-14">
                {tabbed && <ReviewTabs page={page} select={selectPage} ticket={ticket} count={review.criteria.length}
                  revision={newRevision} summary={shown?.recovery ? (
                    <span className={shown.can_approve ? "text-ok" : shown.recovery.hold ? "text-warn" : "text-info"}>
                      {shown.can_approve ? "Verified" : shown.recovery.hold ? (page === "Checks" ? "On hold" : "On hold · Open Checks") : "Verifying…"}
                    </span>
                  ) : shown && <CheckSummary change={shown} />} />}
                {tabbed && summary}
                <div id="review-panel" role={tabbed ? "tabpanel" : undefined} tabIndex={tabbed ? 0 : undefined}
                     aria-labelledby={tabbed ? "review-" + (page === "wording" ? "Criteria" : page) : undefined}>
                  {page === "wording" ? (
                    <ReviewWording ticket={ticket} review={review} signed={signed} refresh={refresh} done={() => selectPage("Criteria")} />
                  ) : page === "Criteria" ? (
                    <CriteriaTable review={review} files={files} wording={() => selectPage("wording")} earlier={showHistory}
                      hasPast={hasEarlier(review, attachments, designs)} />
                  ) : page === "Evidence" ? (
                    <div id="ticket-evidence" className="min-w-0 p-3">
                      {!attachments.length && !designs?.length && !missingVisual && (
                        <p className="text-sm text-muted-foreground">No evidence attached.</p>
                      )}
                      {hasEvidence && evidenceSection}
                    </div>
                  ) : (
                    <div id="ticket-change" className="space-y-2 p-3">
                      {recovery}
                      {shown ? <ChangeSection change={shown} checking={ticket.state === "checks"} tabbed />
                        : <p className="text-sm text-muted-foreground">No change open yet.</p>}
                      {ticket.floor.length > 0 && <p className="text-sm">Safety floor · {ticket.floor.join(", ")}</p>}
                      {trial && <TrialBuildPanel trial={trial} />}
                    </div>
                  )}
                </div>
              </div>
            )}
            {files.viewer}
          </section>
          <div id="ticket-choices" className="scroll-mt-14 empty:hidden">
            {openChoices && (
              <section aria-label="Choices" className="space-y-3">
                {ticket.choices.filter((c) => c.state === "open").map((c) => (
                  <ChoiceBox key={c.id} choice={c} signed={signed} change={change} />
                ))}
              </section>
            )}
          </div>
          <AfterMergePanel ticket={ticket} signed={signed} change={change} />
          {(ticket.kind === "plan" || ticket.kind === "review" || ticket.children.length > 0) && (
            <PlanTickets ticket={ticket} signed={signed} change={change} />
          )}
        </div>
        <Panel className="min-w-0 rounded-lg">
          {!tabbed && shown && (
            <Fold id="ticket-change" title="Change and checks" icon={GitPullRequestIcon} initial={ticket.state === "checks"}>
              <ChangeSection change={shown} checking={ticket.state === "checks"} />
            </Fold>
          )}
          {hasPreviews && (
            <Fold id="ticket-prototypes" title="All prototypes" icon={LayersIcon} count={ticket.previews.length || undefined}>
              {prototypes?.list}
            </Fold>
          )}
          {!tabbed && hasEvidence && (
            <Fold id="ticket-evidence" title="Evidence" icon={PaperclipIcon} count={distinctFiles(ticket.evidence).length}>
              {evidenceSection}
            </Fold>
          )}
          {ticket.up_next && (
            <Fold id="ticket-up-next" title="Time in Up next" icon={HourglassIcon} initial={ticket.state === "ready"}>
              <UpNextTime up={ticket.up_next} />
            </Fold>
          )}
          <Fold id="ticket-activity" title="Activity" icon={ActivityIcon}>
            <TicketUsage ticket={ticket} breakdown />
            {newest ? (
              <TicketActivityPanel signed={signed} sessions={ticket.sessions} activity={activity} />
            ) : (
              <p className="text-sm text-muted-foreground">
                {ticket.state === "draft" ? "Nothing yet. An agent begins once the ticket is started."
                  : "Waiting for an agent to pick this ticket up."}
              </p>
            )}
          </Fold>
          {ticket.phases.length > 0 && (
            <Fold id="ticket-phases" title="Phases" icon={FlagIcon} count={ticket.phases.length}>
              <ol role="list" aria-label="Phases" className="space-y-1.5 text-sm">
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
            </Fold>
          )}
          {ticket.builds.length > 0 && installed.map(({ name, TicketBuilds }) => TicketBuilds && modules[name] && (
            <Fold key={name} title="Builds" icon={ListChecksIcon} count={ticket.builds.length}>
              <TicketBuilds ticket={ticket} signed={signed} onChanged={refresh} />
            </Fold>
          ))}
          {ticket.choices.some((c) => c.state !== "open") && (
            <Fold title="Earlier choices" icon={ListChecksIcon}>
              <ul role="list" aria-label="Earlier choices" className="space-y-1 text-sm text-muted-foreground">
                {ticket.choices.filter((c) => c.state !== "open").map((c) => (
                  <li key={c.id} className="break-words">
                    {c.question} <span className="text-foreground">{c.state === "answered" ? `You chose: ${c.answer}` : "Dismissed"}</span>
                  </li>
                ))}
              </ul>
            </Fold>
          )}
          <Controls ticket={ticket} signed={signed} change={change} editing={editing} onEditing={setEditing} />
        </Panel>
      </div>
    </div>
  );
  return (
    <Shell title={`${ticket.key} ${ticket.title}`} signed={signed} heading={false} actions={actions}
           crumbs={[{ label: "Tickets", to: "/tickets" }, { label: <span className="font-mono">{ticket.key}</span> }]}>
      {confetti}
      <Confirm open={closing} onOpenChange={setClosing} title="Close this ticket for good?" yes="Yes, close it"
               yesBusy="Closing…" no="Keep it" request={close} done="Ticket closed."
               onConfirm={() => asOwner(signed, () => change(() => api.closeTicket(id)))} />
      {ticket.state === "approval" && shown?.can_approve && (
        <Confirm open={approving === shown.head_commit} onOpenChange={(open) => !open && setApproving(null)}
                 title="Approve and merge this change?" calm
                 description={"Revision " + shown.head_commit.slice(0, 8) + " merges into the main branch." + (ticket.floor.length > 0
                   ? " It touches the safety floor: " + ticket.floor.join("; ") + "." : "")
                   + (trial ? " It changes the repository's setup script: see the trial build on this page first." : "")}
                 yes="Approve and merge" yesBusy="Merging…" no="Not yet" request={menu}
                 done="Approved. The change merges next."
                 onConfirm={async () => { if (approving === shown.head_commit) await approveCommit(approving); }} />
      )}
      {Previews ? <Previews adjusting={adjusting} ticket={ticket} change={change}>{content}</Previews> : content()}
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

function TicketDetails({ ticket, children }: { ticket: Ticket; children: React.ReactNode }) {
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
    <details open={open} className="group/brief">
      <summary onClick={toggle} className="flex min-h-10 cursor-pointer items-center gap-2 text-sm text-muted-foreground before:hidden!">
        <FolderIcon className="size-4 shrink-0" />
        <span className="min-w-0 truncate">{ticket.project ?? "Run review"}</span> ·
        <span className="flex shrink-0 items-center gap-1 font-medium text-primary">
          Ticket details <ChevronDownIcon className="size-4 group-open/brief:rotate-180" />
        </span>
      </summary>
      <div className="grid items-start gap-3 py-2 lg:grid-cols-[minmax(0,1fr)_20rem]">
        <Panel>
          <Words title="What is wanted" pictures={ticket.pictures}>{ticket.wanted}</Words>
          {ticket.done_when && <Words title="What done looks like">{ticket.done_when}</Words>}
        </Panel>
        {children}
      </div>
    </details>
  );
}

/** A part of the ticket's own text, with its markdown shown and its line breaks kept as the owner typed them. */
export function Words({ title, children, pictures }: { title: string; children: string; pictures?: Picture[] }) {
  return (
    <PanelSection>
      <h2 className="text-sm font-medium text-muted-foreground">{title}</h2>
      <Markdown lines className="mt-1">{children}</Markdown>
      <PictureGallery pictures={pictures} className="mt-2" />
    </PanelSection>
  );
}

/** A box for the owner's words: an answer to the agent's question, or a comment. With `adjusting`, what the owner
    staged in a prototype on the page is listed beside it and goes out with the words; then the words may be empty. */
export function Say({ label, hint, button, busyButton, said, primary, adjusting, onSay, cancel }: {
  cancel?: () => void;
  label: string; hint?: string; button: string; busyButton: string; said: string; primary?: boolean; adjusting?: Adjusting;
  onSay: (body: string, adjustments?: Adjustments, pictures?: number[]) => Promise<void>;
}) {
  const [body, setBody] = React.useState("");
  const [pictures, setPictures] = React.useState<Picture[]>([]);
  const send = useRequest();
  const paste = usePasteImages(pictures, setPictures, send.busy);
  const staged = adjusting?.sending;
  return (
    <form className="mt-3 space-y-3"
          onSubmit={(e) => {
            e.preventDefault();
            send.run(async () => {
              await onSay(body, staged, pictures.map((p) => p.id));
              setBody("");
              setPictures([]);
              adjusting?.sent();
            }, said);
          }}>
      <TextField label={label} hint={hint} value={body} onChange={(e) => setBody(e.target.value)} required={!staged}
                 rows={3} {...paste.box}
                 above={<PictureStrip className="pf-strip" pictures={pictures} uploading={paste.uploading} disabled={send.busy}
                                      onRemove={(gone) => setPictures((now) => now.filter((p) => p.id !== gone.id))} />} />
      <PasteError paste={paste} />
      <StagedAdjustments adjusting={adjusting} />
      {send.error && <Alert variant="destructive">{send.error}</Alert>}
      <div className="flex gap-2">
        <Button type="submit" variant={primary ? "default" : "outline"} size="lg" className="flex-1 sm:flex-none" busy={send.busy}>
          {send.busy ? busyButton : button}
        </Button>
        {cancel && <Button type="button" variant="outline" size="lg" className="flex-1 sm:flex-none"
                           disabled={send.busy} onClick={cancel}>Cancel</Button>}
      </div>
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
      <PictureGallery pictures={comment.pictures} className="mt-2" />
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

function Verification({ change, busy, error, retry }: {
  change: Change; busy: boolean; error: string | null; retry: (hold: number) => void;
}) {
  const { hold, main, previous_main, checked_at, history } = change.recovery!;
  const moved = main && previous_main && main !== previous_main;
  const verified = change.can_approve;
  const waiting = !!hold && !busy;
  return (
    <section className="space-y-2 text-sm" aria-label="Verification">
      <h2 className="flex items-center gap-2 text-base font-semibold" role="status">
        <Mark status={verified ? "Completed" : waiting ? "Waiting" : "Running"} />
        {verified ? "Ready for your approval" : waiting ? "Verification paused" : "Verifying this change…"}
      </h2>
      <p>{verified ? "This revision was verified against the latest main. It still needs your approval."
        : busy ? "Checking the open change, current main and required checks again."
        : waiting ? history[0].reason + " Approval and merge are on hold."
        : change.verification || "Waiting for the current checks to finish."}</p>
      <dl className="space-y-1 py-1 [&>div]:flex [&>div]:flex-wrap [&>div]:justify-between [&>div]:gap-1 [&_dt]:text-muted-foreground">
        <div><dt>Last checked</dt><dd>{when(checked_at, true)}</dd></div>
        <div><dt>{moved ? "Main moved" : "Main"}</dt><dd>
          {moved ? <code>{previous_main.slice(0, 8)} → {main.slice(0, 8)}</code>
            : !main ? "Unknown" : <><code>{main.slice(0, 8)}</code>{previous_main ? " · Unchanged" : " · No earlier comparison"}</>}
        </dd></div>
        <div><dt>Revision</dt><dd><code>{change.head_commit.slice(0, 8)}</code></dd></div>
      </dl>
      {error && <Alert variant="destructive">{error}</Alert>}
      {!verified && <>
        <Button className="w-full sm:w-auto" busy={!waiting} onClick={() => hold && retry(hold)}>
          <RotateCcwIcon className={waiting ? "" : "motion-safe:animate-spin"} />
          {waiting ? "Retry verification" : "Verification in progress"}
        </Button>
        <p className="text-muted-foreground">Checks this revision again without starting an agent or granting approval.</p>
      </>}
      <div className="mt-3 space-y-2 border-t border-border pt-3">
        <h3 className="font-semibold">Verification history</h3>
        <ol className="space-y-2">
          {history.map((event, i) => (
            <li key={i} className="flex items-baseline gap-2">
              <time className="shrink-0 text-xs text-muted-foreground">{when(event.at, true)}</time>
              <span className={cn("size-2 shrink-0 rounded-full", event.decision === "hold" ? "bg-warn" :
                event.decision === "resume" ? "bg-info" : "bg-ok")} />
              <span>{event.decision === "approval" && event.main
                ? <>{event.reason} Main <code>{event.main.slice(0, 8)}</code></>
                : event.reason}</span>
            </li>
          ))}
        </ol>
      </div>
    </section>
  );
}

/** Only call it passed when every check actually succeeded. */
function CheckSummary({ change }: { change: Change }) {
  const marks = change.checks.map((check) => runStands(check).mark);
  if (change.verification) return (
    <div className="space-y-1 text-sm">
      <p className="font-medium">Revision <code>{change.head_commit.slice(0, 8)}</code></p>
      <p>{change.verification}</p>
    </div>
  );
  if (!marks.length) return null;
  const failed = marks.filter((m) => m === "Failed").length;
  const passed = marks.filter((m) => m === "Completed").length;
  return (
    <p className={cn("flex gap-2 text-sm", failed ? "text-destructive" : passed === marks.length ? "text-ok" : "text-muted-foreground")}>
      <Mark status={failed ? "Failed" : marks.find((m) => m !== "Completed") ?? "Completed"} />
      {failed ? `${failed} of ${marks.length} checks failed`
        : passed === marks.length ? (passed === 1 ? "1 check passed" : `All ${passed} checks passed`)
        : `${passed} of ${marks.length} checks passed`}
    </p>
  );
}

function EvidencePreview({ items, revision, designs }: { items: Evidence[]; revision?: string; designs?: Design[] }) {
  const description = React.useId();
  const { gallery } = evidenceEntries(items, designs);
  const { lead, note } = leadEvidence(items);
  const index = gallery.findIndex(entry => entry.item === lead);
  const { open, viewer } = useEvidenceViewer(gallery, revision);
  const notice = note && <p className="text-sm text-muted-foreground">{note}</p>;
  if (!lead) return notice;
  if (index < 0) return <>{notice}<EvidenceLink item={lead} /></>;
  const { item: latest, comparison } = gallery[index];
  if (!isViewable(latest) && comparison) {
    return <>{notice}<ComparisonCard pair={comparison} onOpen={trigger => open(index, trigger)} />{viewer}</>;
  }
  return (
    <>
      {notice}
      <button type="button" onClick={e => open(index, e.currentTarget)}
              aria-label={comparison ? "Compare · " + comparison.title : latest.caption || latest.name} aria-describedby={description}
              className="relative block w-full overflow-hidden rounded-lg border border-border text-left hover:bg-background">
        {latest.media_type.startsWith("image/")
          ? <img src={latest.url} alt="" className="h-28 w-full bg-background object-contain sm:h-44" />
          : <video src={latest.url} muted preload="metadata" className="h-28 w-full bg-background object-contain sm:h-44" />}
        <span className="absolute top-2 right-2 rounded-md bg-card p-1.5 shadow-sm"><ExpandIcon className="size-4" /></span>
        <span className="flex min-h-11 items-center gap-2 px-3 py-2 text-sm">
          <PaperclipIcon className="size-4 shrink-0 text-primary" />
          <span className="line-clamp-2 break-words">{comparison ? "Compare · " + comparison.title : latest.caption || latest.name}</span>
        </span>
        <span id={description}>
          {(!comparison || latest.freshness) && <EvidenceVersion item={latest} className="block px-3 pb-2" />}
        </span>
      </button>
      {viewer}
    </>
  );
}

/** `checking`: the ticket waits on this change's checks. */
function ChangeSection({ change, checking, tabbed }: { change: Change; checking: boolean; tabbed?: boolean }) {
  return (
    <>
      {!tabbed && <SectionHeader title="Change" />}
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
        {change.verification && !change.recovery && <PanelSection><CheckSummary change={change} /></PanelSection>}
        {tabbed && change.checks.length ? (
          <table aria-label="Checks" className="w-full table-fixed text-left text-sm [overflow-wrap:anywhere] [&_th]:px-3 [&_td]:px-3 [&_th]:py-1.5 [&_td]:py-2">
            <thead className="bg-background text-xs text-muted-foreground">
              <tr><th>Check</th><th>Revision</th><th>Result</th></tr>
            </thead>
            <tbody className="divide-y divide-border">
              {change.checks.map((check, i) => {
                const { mark, label } = runStands(check, checking);
                return <tr key={i}>
                  <th scope="row" className="font-medium">
                    {onTheWeb(check.url) ? <a href={check.url} target="_blank" rel="noreferrer" className="text-primary underline">{check.name}</a>
                      : check.name}
                  </th>
                  <td><code title={change.head_commit}>{change.head_commit.slice(0, 8)}</code></td>
                  <td><span className={cn("flex items-center gap-1", mark === "Completed" && "text-ok", mark === "Failed" && "text-destructive")}>
                    <Mark status={mark} />{label}
                  </span></td>
                </tr>;
              })}
            </tbody>
          </table>
        ) : change.checks.length > 0 ? (
          <PanelSection>
            <PanelTitle>Checks</PanelTitle>
            <Runs runs={change.checks} watching={checking} label="Checks" className="mt-1" />
          </PanelSection>
        ) : tabbed && !checking && !change.verification ? (
          <PanelSection>No checks reported.</PanelSection>
        ) : checking && !change.verification && (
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
  const set = (settings: Parameters<typeof api.ticketSettings>[1], said: string) =>
    save.run(() => asOwner(signed, () => change(() => api.ticketSettings(ticket.id, settings))), said);
  const editable = ticket.state === "draft" || ticket.state === "ready";
  const open = ticket.state !== "done" && ticket.state !== "closed";
  if (!editable && !open && ticket.state === "closed") return null;
  return (
    <Fold title="Ticket options" icon={Settings2Icon} detailsRef={box}>
      <div className="space-y-3">
        <CheckField label="Priority" hint={PRIORITY} checked={ticket.priority} disabled={save.busy}
                    onChange={(on) => set({ priority: on }, on ? "Marked as priority." : "Priority taken off.")} />
        <CheckField label="I approve this change myself" hint={MERGES_BY_ITSELF} checked={ticket.approval}
                    disabled={save.busy} onChange={(on) => set({ approval: on }, on ? "You will approve this change yourself." : "The change merges by itself once its checks pass.")} />
        {ticket.kind === "ship" && installed.map(({ name, PrototypeFirst }) => PrototypeFirst && signed.meta.modules[name] && (
          <PrototypeFirst key={name} checked={ticket.prototype_first} disabled={save.busy}
                          onChange={(on) => set({ prototype_first: on }, on ? "A prototype comes first." : "No prototype first.")} />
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
                     no="Keep it" request={close} done="Ticket closed."
                     onConfirm={() => asOwner(signed, () => change(() => api.closeTicket(ticket.id)))} />
          </div>
        )}
      </div>
    </Fold>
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
            }), "Ticket saved.");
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

function FollowUpMenu({ ticket, open, onOpenChange, reopen }: {
  ticket: Ticket; open: boolean; onOpenChange: (open: boolean) => void; reopen: () => void;
}) {
  const reopening = React.useRef(false);
  const item = "cursor-pointer gap-3 px-2.5 py-3 sm:py-2.5";
  return (
    <DropdownMenu open={open} onOpenChange={onOpenChange}>
      <DropdownMenuTrigger asChild>
        <Button id="follow-up-menu" className="group flex-1 px-3 font-semibold sm:flex-none">
          Follow up <ChevronDownIcon className="group-data-[state=open]:rotate-180" />
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="start" collisionPadding={12} sideOffset={6} aria-label="Follow up"
                           className="w-[min(21rem,calc(100vw-3rem))] rounded-lg shadow-lg"
                           onCloseAutoFocus={(event) => {
                             if (reopening.current) {
                               event.preventDefault();
                               reopening.current = false;
                               reopen();
                             }
                           }}>
        <DropdownMenuItem className={item} onSelect={() => { reopening.current = true; }}>
          <RotateCcwIcon className="mt-0.5 size-5 self-start text-primary" />
          <span className="flex-1">
            <span className="block text-base font-semibold">Reopen this ticket</span>
            <span className="mt-0.5 block text-sm text-muted-foreground">
              Fix or adjust what shipped. The agent picks up where you left off.
            </span>
          </span>
          <ChevronRightIcon />
        </DropdownMenuItem>
        <DropdownMenuSeparator className="mx-1 my-0" />
        <DropdownMenuItem className={item} onSelect={() => navigate(`/tickets/new?from=${ticket.id}`)}>
          <SquarePlusIcon className="mt-0.5 size-5 self-start text-primary" />
          <span className="flex-1">
            <span className="block text-base font-semibold">Create a new ticket</span>
            <span className="mt-0.5 block text-sm text-muted-foreground">
              Track related work separately with context from {ticket.key}. {ticket.key} stays done.
            </span>
          </span>
          <ChevronRightIcon />
        </DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}

function FollowUp({ id, ticketKey, signed, change, onGitHub, cancel }: {
  id: number; ticketKey: string; signed: Signed; change: Change_; onGitHub: boolean; cancel: () => void;
}) {
  return (
    <section aria-labelledby="follow-up" className="border-t border-border pt-3">
      <h2 id="follow-up" className="font-semibold">Reopen {ticketKey}</h2>
      <p className="mt-1 max-w-160 text-sm text-muted-foreground">
        The agent will continue work on this ticket.{onGitHub && " Its GitHub issue will reopen too."}
      </p>
      <Say label="Say what to change" button="Reopen ticket" primary cancel={cancel}
           busyButton="Sending…" said="Follow-up sent. The ticket is open again."
           onSay={(body) => asOwner(signed, () => change(() => api.followUp(id, body)))} />
    </section>
  );
}

/** Something the agent left to decide. The work does not wait for it. */
function ChoiceBox({ choice, signed, change }: { choice: Choice; signed: Signed; change: Change_ }) {
  const send = useRequest();
  const answer = (value: string | null) =>
    send.run(() => asOwner(signed, () => change(() => api.answerChoice(choice.id, value))),
      value === null ? "Choice dismissed." : `Choice sent: ${value}.`);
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

function EvidenceLink({ item }: { item: Evidence }) {
  return (
    <Panel className="divide-y-0 px-3 py-2 text-sm">
      <a href={item.url} target="_blank" rel="noreferrer" className="text-primary underline break-all">{item.name}</a>
      {item.caption && <p className="mt-0.5 break-words text-muted-foreground">{item.caption}</p>}
      {sourceLabel(item) && <p className="break-words text-muted-foreground">{sourceLabel(item)}</p>}
      <EvidenceVersion item={item} className="mt-1 block" />
    </Panel>
  );
}

function ComparisonCard({ pair, onOpen }: { pair: Comparison; onOpen: (trigger: HTMLElement) => void }) {
  const kind = comparisonKind(pair);
  const sources = pair.sides.map(sourceLabel);
  return (
    <button type="button" onClick={e => onOpen(e.currentTarget)}
            className="block w-full overflow-hidden rounded-lg border border-border bg-card text-left hover:border-primary">
      {kind === "Pictures" && <span className="grid grid-cols-2 divide-x divide-border bg-muted">
        {pair.sides.map((file, i) => (
          <span key={file.id} className="flex min-w-0 flex-col gap-1 p-2">
            <span className="max-w-full self-start truncate rounded bg-[#171717] px-2 py-0.5 text-xs text-[#fff]">
              {[pair.labels[i], sources[i]].filter(Boolean).join(" · ")}
            </span>
            <img src={file.url} alt={file.caption || file.name} className="h-24 w-full object-contain sm:h-28" />
          </span>
        ))}
      </span>}
      <span className="block px-3 py-2.5 [overflow-wrap:anywhere]">
        <span className="flex items-center justify-between gap-2">
          <strong className="font-semibold">{pair.title}</strong>
          <span className="flex shrink-0 items-center text-sm font-medium text-primary">Compare<ChevronRightIcon className="size-4" /></span>
        </span>
        <span className="block text-sm text-muted-foreground">
          {kind}{sources.some(Boolean) && " · " + sources.map((value, i) => value || pair.labels[i]).join(" → ")}
        </span>
        {pair.sides[1].freshness && <EvidenceVersion item={pair.sides[1]} className="mt-1 block" />}
      </span>
    </button>
  );
}

function Decision({ design, earlier = false }: { design: Design; earlier?: boolean }) {
  const [failed, setFailed] = React.useState(false);
  if (!design.preview_id || !design.ticket_id || !design.kind) return <p>Agreement cleared · {when(design.created_at)}</p>;
  const url = ticketPath(design.kind, design.ticket_id) + "?prototype=" + design.preview_id;
  const image = design.has_thumbnail && !failed;
  return (
    <div className="flex min-w-0 items-start gap-3 text-sm [overflow-wrap:anywhere]">
      {!earlier && image && (
        <a href={`/api/prototypes/${design.preview_id}/thumbnail`} target="_blank" rel="noreferrer" className="w-1/3 max-w-36 shrink-0">
          <img alt={`Original design revision ${design.rev}`} onError={() => setFailed(true)}
               src={`/api/prototypes/${design.preview_id}/thumbnail`} className="max-h-32 rounded-md border border-border object-contain" />
        </a>
      )}
      <div className="min-w-0 space-y-1">
        <Link to={url} className="font-medium text-primary underline">
          {earlier && "Earlier design · "}Revision {design.rev} · {design.title}
        </Link>
        <AdjustmentList adjustments={design.adjustments} />
        {!image ? <p className="text-muted-foreground">Snapshot unavailable.</p>
          : !!Object.keys(design.adjustments).length && <p className="text-xs text-warn">The snapshot predates these adjustments.</p>}
        {earlier && <p className="text-xs text-muted-foreground">{when(design.created_at)}</p>}
      </div>
    </div>
  );
}

/** Group the existing gallery without changing viewer order, even for a shared Before. */
export function EvidenceSection({ items, request, compact, revision, designs = [], round, reports = [], reviewFiles, missingVisual }: {
  missingVisual?: boolean;
  reports?: ReturnType<typeof earlierReports>; reviewFiles?: ReviewFiles;
  items: Evidence[]; request?: string; compact?: boolean; revision?: string; designs?: Design[]; round?: number;
}) {
  const { gallery, files } = evidenceEntries(items, designs);
  const positions = new Map(gallery.map(({ item }, i) => [item.id, i]));
  const { open, viewer } = useEvidenceViewer(gallery, revision);
  const current = designs[0]?.preview_id ? designs[0] : undefined;
  const groups = ["What we built", "How we checked it", "Prototypes only", "Files without a role"];
  const active = groups.map(() => [] as GalleryEntry[]);
  const earlierIds = new Set<number>();
  const liveIds = new Set<number>();
  const past: { at: string; key: string; row: React.ReactNode }[] = [...reports];
  for (const design of designs) {
    if (design !== current) past.push({ at: design.created_at, key: "d" + design.id, row: <Decision design={design} earlier /> });
  }
  const destination = "scroll-mt-32 focus:bg-primary/5 focus:outline-2 focus:-outline-offset-2 focus:outline-primary";
  function fileRow({ item, comparison, design }: GalleryEntry) {
    if (reviewFiles) return (
      <div role="listitem" key={item.id} data-file={item.id} tabIndex={-1}
           className={cn(destination, "grid grid-cols-[32%_39%_29%] items-start border-t border-border py-2 text-[13px] [overflow-wrap:anywhere]")}>
        <div className="pr-2">
          <strong>{item.review?.scenario || item.caption || item.name}</strong>
          {item.review?.scenario && item.caption && <p className="text-xs">{item.caption}</p>}
          {comparison && <p className="mt-1 text-xs">Before · {comparison.sides[0].caption || comparison.sides[0].name}</p>}
        </div>
        <div className="pr-2 text-xs">
          {comparison && <EvidenceVersion item={comparison.sides[0]} className="mb-1 block text-xs" />}
          <EvidenceVersion item={item} className="block text-xs" />
          {item.review?.source && <p>{sourceLabel(item)}</p>}
          <a className="inline-block py-1 text-primary underline" href={item.url} download={item.name}>{item.name}</a>
        </div>
        {reviewFiles.links([item.id], false)}
      </div>
    );
    const i = positions.get(item.id) ?? -1;
    return (
      <div key={item.id} role="listitem" data-file={item.id} tabIndex={-1} className={cn(destination, "min-w-0")}>
        {comparison ? <ComparisonCard pair={comparison} onOpen={trigger => open(i, trigger)} /> :
          !isViewable(item) ? <EvidenceLink item={item} /> : (
              <Panel className="relative overflow-hidden">
                {item.media_type.startsWith("image/") ? (
                  <a href={item.url} target="_blank" rel="noreferrer" aria-label={`Open ${item.name} at its full size`}
                     onClick={(e) => {
                       if (e.metaKey || e.ctrlKey || e.shiftKey || e.button !== 0) return; // a new tab still opens the file itself
                       e.preventDefault();
                       open(i, e.currentTarget);
                     }}>
                    <img src={item.url} alt={item.caption || item.name} className="block h-40 w-full bg-muted object-contain" />
                  </a>
                ) : (
                  <>
                    <video src={item.url} controls preload="metadata" className="block h-28 w-full bg-muted object-contain" />
                    <button type="button" aria-label={`View ${item.name} full screen`} onClick={e => open(i, e.currentTarget)}
                            className="absolute top-1 right-1 min-h-10 rounded-md bg-[rgb(0_0_0/0.7)] px-2 text-xs text-[#fff]">Full screen</button>
                  </>
                )}
                <p className="px-3 py-2 text-sm break-words text-muted-foreground">{item.caption || item.name}</p>
                {sourceLabel(item) && <p className="px-3 pb-2 text-sm break-words text-muted-foreground">{sourceLabel(item)}</p>}
                <EvidenceVersion item={item} className="block px-3 pb-2" />
              </Panel>
            )}
        {design && <Button size="sm" variant="outline" className="mt-2" onClick={e => open(i, e.currentTarget, true)}>
          {design.labels.join(" vs ")} · Rev {item.design?.rev}
        </Button>}
        {item.design && !design && <p className="text-sm text-muted-foreground">Prototype snapshot unavailable.</p>}
      </div>
    );
  }
  for (const entry of [...gallery, ...files]) {
    const { item } = entry;
    const role = item.review?.role;
    if (historical(item) || (round && item.review && item.review.ticket_round < round && !unclassified(item))) {
      earlierIds.add(item.id);
      if (entry.comparison) earlierIds.add(entry.comparison.sides[0].id);
      past.push({ at: item.created_at, key: "f" + item.id, row: fileRow(entry) });
    } else {
      liveIds.add(item.id);
      if (entry.comparison) liveIds.add(entry.comparison.sides[0].id);
      active[unclassified(item) ? 3 : role === "prototype" ? 2 : role === "verification" ? 1 : 0].push(entry);
    }
  }
  for (const id of liveIds) earlierIds.delete(id);
  for (const entries of active) entries.sort((a, b) => rank(a.item) - rank(b.item));
  past.sort((a, b) => b.at.localeCompare(a.at) || b.key.localeCompare(a.key, undefined, { numeric: true }));
  return (
    <>
      {!compact && <SectionHeader title="Evidence" count={distinctFiles(items).length} />}
      {current && !items.length && !missingVisual && <p className="mb-2 text-sm text-muted-foreground">No implementation attached.</p>}
      {earlierIds.size > 0 && <p className="mb-2 text-xs text-muted-foreground">
        {liveIds.size} active · {earlierIds.size} earlier
      </p>}
      {reviewFiles && !!items.length && <div className="grid grid-cols-[32%_39%_29%] border-y border-border bg-background py-1.5 text-xs font-semibold text-muted-foreground">
        <span>Item</span><span>Version</span><span>Open</span>
      </div>}
      <div role="list" aria-label="Evidence" className="min-w-0 divide-y divide-border">
        {current && <section className={cn("space-y-2 pb-3", reviewFiles && "pt-2")}>
          <h3 className="font-semibold">What we agreed</h3>
          <Decision key={current.id} design={current} />
        </section>}
        {active.map((entries, i) => (entries.length > 0 || (i === 0 && missingVisual)) && (
          <section key={groups[i]} data-built={i === 0 || undefined} tabIndex={i === 0 ? -1 : undefined}
                   className={cn(destination, "grid min-w-0 gap-2 py-3 first:pt-0")}>
            <h3 className={cn("font-semibold", reviewFiles && "bg-background py-1 text-sm")}>{groups[i]}</h3>
            {i === 0 && missingVisual && <p className="text-sm text-muted-foreground">No implementation picture or recording attached.</p>}
            {entries.map(fileRow)}
          </section>
        ))}
        {past.length > 0 && <details id="earlier-evidence" className="scroll-mt-44">
          <summary className="min-h-11 cursor-pointer py-3 text-sm font-medium">Earlier evidence</summary>
          <div className="grid min-w-0 gap-3">
            {past.map(({ key, row }) => <div key={key} className="min-w-0">{row}</div>)}
          </div>
        </details>}
      </div>
      {viewer}
      {request && items.some((item) => isViewable(item) && !item.on_change) && (
        <p className="mt-2 text-sm text-muted-foreground">
          The <a href={request} target="_blank" rel="noreferrer" className="underline">pull request</a> lists these but does
          not show every picture. GitHub takes pictures only with an upload token, which you set
          in <Link to="/setup/modules" className="underline">Settings, Modules</Link>, under GitHub.
        </p>
      )}
    </>
  );
}
