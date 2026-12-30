/* The Engine's API, as the Console uses it. Sign-in is a cookie the browser sends by itself. */

export type Owner = { name: string };
export type ReadinessItem = { key: string; title: string; ok: boolean; blocks: boolean; fix: string };
export type Readiness = { ready: boolean; items: ReadinessItem[] };

/** What a session runs with, chosen as one thing: an agent, its model and its reasoning level. A null model or level
    is the agent program's own default. */
export type Picked = { agent: string; model: string | null; level: string | null };
export const difficulties = ["simple", "normal", "hard", "premium"] as const;
export type Difficulty = typeof difficulties[number];
export type ModelRoute = { mode?: "order" | "allowance"; order: string[]; mappings: Record<string, Picked> };
export type TicketChoice = { pick: Picked | null; difficulty: Difficulty | null; routing_agent: string | null };
export type Routing = {
  classification?: {
    status: "pending" | "assessing" | "classified" | "fallback";
    pick: Picked | null; category: string | null; version: number; failure: string | null; usage: Record<string, unknown> | null;
  } | null;
  difficulty: Difficulty | null; reason: string; pick: Picked | null; skipped: string[]; waiting: string | null;
};
/** An agent program and what can be picked on it. `models` come best first; with `any_model` the owner may type any
    model. `levels` are its reasoning levels, lowest first, and empty when it has none. */
export type AgentInfo = {
  source?: "account" | "bundled";
  accounts?: number;                       // how many accounts it has; 0: not set up, so a picker leaves it out
  other_levels?: Record<string, string[]>; // constraints on saved names outside the suggestions
  name: string; label: string; any_model: boolean; levels: string[];
  models: { id: string; label: string; levels?: string[]; default_level?: string }[];
};

export type BuiltInModule = {
  name: string; label: string; description: string; enabled: boolean; needs: string[]; locked: string | null;
  provides: string[]; permanent: boolean;
  count: number | null; counted: string;   // what is set up inside it: how many, and of what ("accounts")
};
/** `dev` is development mode: a fake agent, and repositories kept on the server itself. */
export type Meta = {
  modules: Record<string, boolean>;
  screens: { accounts: import("./screens").Screen; connections: import("./screens").Screen };
  version: string; dev: boolean; agents: AgentInfo[];
  timezone: string;           // the factory's clock, for days and daily hours, as a name and its distance from UTC: "NZDT (+13:00)"
  prototype_script: string;   // the path of the script a prototype includes to send adjustments back
};

/** One repository of a project. `host_ref` is what its code host calls it ("owner/name"). `kind` is the kind of
    connection it lives on ("local": kept on the server) and `label` that connection's name. */
export type Repo = {
  id: number; host_ref: string; main_branch: string; connection_id: number; kind: string; label: string;
  issues: boolean;            // tickets are also taken from its issues
  owner_issues: boolean;
  can_take_issues: boolean;   // its code host has issues at all
  setup: RepoSetup;           // its setup script, and the image built from it
};
/** What a session's container is started from: the repository's own image, the last image of the repository that
    built (the newest build failed), or the workbench. */
export type ImageKind = "repository" | "earlier" | "workbench";
/** One build of a repository's image. `why` is what asked for it. `reason` is one sentence when it failed, and
    `output` the last lines the build said, empty until it ends. `fingerprint` is the one this build was for.
    `no_cache`: Rebuild asked for it. */
export type ImageBuild = {
  id: number; why: "session" | "merge" | "start" | "chosen" | "rebuild";
  state: "waiting" | "building" | "built" | "failed";
  path: string; fingerprint: string; reason: string; output: string;
  created_at: string; started_at: string | null; ended_at: string | null; no_cache: boolean;
};
/** A repository's setup script and its image. `script` is the chosen path, null with none. `words` is the state in
    the Engine's sentence: show it as written. `uses` is what a session that starts now runs on. `image`,
    `fingerprint` and `image_built_at` are of the last image that built. `problem` says why the newest build failed,
    and is empty otherwise. `prepare_ticket` is the open ticket that is preparing the repository. */
export type RepoSetup = {
  script: string | null; chosen_by: string;
  state: "none" | "off" | "not_built" | "building" | "ready" | "failed";
  words: string; uses: ImageKind; building: boolean; rebuilds: number;
  image: string | null; fingerprint: string | null; image_built_at: string | null;
  problem: string; last_build: ImageBuild | null;
  can_rebuild: boolean; can_prepare: boolean;
  prepare_ticket: { id: number; key: string; title: string; state: TicketState } | null;
};
/** What a repository's main branch offers as a setup script, in the order to show. `chosen_there`: whether the
    chosen script is still a file there; null with none chosen. `problem` is the Engine's sentence when the main
    branch could not be fetched or read, and empty otherwise. */
export type SetupScan = {
  repo_id: number; main_branch: string; chosen: string | null; chosen_there: boolean | null;
  offered: { path: string; first: boolean }[]; problem: string;
};
/** The newest trial build of a ticket's change: a build of the setup script as the change leaves it. `words` is the
    Engine's sentence on it: show it as written. `output` is the last lines of the build. `current`: it is of the
    commit the change stands at now. */
export type TrialBuild = {
  id: number; state: "waiting" | "building" | "built" | "failed" | "not_tried";
  path: string; commit: string; words: string; reason: string; output: string;
  created_at: string; started_at: string | null; ended_at: string | null; current: boolean;
};
/** What the factory works on: one or more repositories, oldest first. A project is made when a repository is added,
    and is named after it. Which machines are open to it is on each machine. */
export type Project = {
  id: number; name: string; repos: Repo[];
  floor: string;              // its own safety-floor patterns, one to a line; a line that starts with # is a comment
};
export type FloorRule = { name: string; patterns: string[] };

/** `checks`: the change is open and awaits its checks. `approval`: they passed and the change waits for the
    owner. `done`: the change merged (for a repository kept on the server: the change is open). */
export type TicketState = "draft" | "ready" | "working" | "needs_owner" | "checks" | "approval" | "done" | "closed" | "shelved";
/** `ship` goes to a change; `idea` is explored with the owner in rounds and builds nothing; `plan` interviews the owner,
    then writes a spec and draft tickets; `review` is a run review. For an idea, `done` means the owner made a plan or
    a ticket of it. An idea is never one of a project's tickets, and neither is a run review: its `project` and its
    `repo` are null. An idea that belongs to a project says which in `in_project`. */
export type TicketKind = "ship" | "idea" | "plan" | "review";
/** Why a ticket in Up next has not started. `ready`: nothing the factory knows of holds it; `unknown`: no reason
    was recorded, while the factory was not running or before it kept reasons. */
export type QueueReason = "prerequisite" | "slots" | "repository" | "other" | "ready" | "unknown";
/** What holds a ticket in Up next now, in a few words, and since when; `since_clock` on the factory's clock. */
export type QueueWait = { reason: QueueReason; detail: string; label: string; since: string | null; since_clock: string };
/** One period of a visit to Up next, with one reason. Minutes are rounded so that a visit's parts add up to it. */
export type UpNextPart = {
  reason: QueueReason; label: string; start: string; start_clock: string; seconds: number; minutes: number;
  after_record: boolean; // unknown time after a recorded period: the factory was restarted
};
/** A ticket's time in Up next: each visit and its periods, and the time by reason, on the factory's clock (`zone`). */
export type UpNext = {
  seconds: number; minutes: number; explained_share: number | null; unknown_seconds: number; zone: string;
  by_reason: { reason: QueueReason; label: string; seconds: number; minutes: number }[];
  visits: {
    day: string; // the day it began on the factory's clock, such as "Dec 29"; empty for today
    start: string; start_clock: string; end: string; end_clock: string; ended_by: TicketState | null;
    seconds: number; minutes: number; parts: UpNextPart[];
  }[];
};
/** Why tickets waited in Up next over the days the next run review looks at, with the figures it is given. */
export type UpNextSummary = {
  tickets: number; seconds: number; minutes: number; days: number; target: number;
  explained_share: number | null; unknown_minutes: number; ready_minutes: number; ready_share: number | null;
  by_reason: { reason: QueueReason; label: string; seconds: number; minutes: number; share: number | null }[];
};

export type TicketRow = {
  id: number; key: string; title: string; state: TicketState; updated_at: string; project: string | null;
  project_id: number | null;
  repo?: string | null;       // the one repository it works in, as its code host calls it; not in the overview
  repo_id?: number | null;
  priority: boolean; source: "console" | "github"; kind: TicketKind;
  approval?: boolean;         // the owner approves this ticket's change themselves
  phase_since?: string;       // when it entered the state it is in
  check_activity?: "running" | "queued" | "failed" | "unknown" | null;
  job_wait_since?: string | null; // in the overview: set while its session waits for a connected machine
  build_wait_since?: string | null; // in the overview: set while its session waits for its repository's image
  prepare?: boolean;          // it was made by "Prepare this repository", to write a setup script
  waiting_on?: string[];      // keys of the tickets it depends on that are not done yet
  queue_wait?: QueueWait | null; // in Up next: what holds it now, and since when; null in any other state
  prototype_first?: boolean;  // a ship ticket: a prototype, and the owner's answer, before any code
  parent_id?: number | null;  // the plan, idea or run review it came from
  after_merge_state?: AfterMergeState | null; // how what ran after its newest merge stands; null: nothing to say
  issue?: number | null;      // the number of its issue on its repository, once it has one
  url?: string;               // where that issue is, or empty
  worker?: string;
  assignees?: string[];
  mine?: boolean;
  issue_ready?: boolean;
  issue_pending?: boolean;    // it was written in the Console, and its issue is being made right now
  in_project?: InProject | null; // an idea of a project: which, and the repository it is explored in
};
/** The project an idea belongs to, and the one repository of it that the idea is explored in. */
export type InProject = { project_id: number; project: string; repo_id: number; repo: string };
export type InboxIssue = {
  number: number; title: string; url: string; author: string; labels: string[]; assignees: string[];
};
export type TicketRef = { id: number; key: string; title: string; kind: TicketKind };
export type Child = TicketRef & { state: TicketState; depends_on: string[] };
export type Waited = { id: number; key: string; title: string; state: TicketState };
export type RoundOption = { id: string; label: string; tradeoff: string };
/** A finding says what the agent learned (`ready`: it thinks the idea is ready to build). A decision asks one question. */
export type Round = {
  id: number; n: number; kind: "finding" | "decision"; summary: string; body: string; // body is Markdown
  question: string; options: RoundOption[]; recommend: string; why: string; ready: boolean;
  preview_id?: number | null;
  comment_id?: number; answer_comment_id?: number; // thread copies of the publication and answer
  answer: null | { option: string | null; label: string; words: string; at: string; adjustments?: Adjustments; preview_id?: number };
  created_at: string;
};
/** Adjustments: the named settings the owner changed while trying a prototype, sent back with their reply. */
export type Adjustments = Record<string, string | number | boolean>;
/** A prototype the agent published. Its path is relative to the Console's origin. */
export type Design = {
  id: number; created_at: string; adjustments: Adjustments;
  preview_id: number | null; rev: number | null; title: string | null; has_thumbnail: boolean;
  ticket_id: number | null; kind: TicketKind | null;
};
export type DesignLink = {
  decision_id: number | null; preview_id: number; rev: number; title: string; has_thumbnail: boolean;
  ticket_id: number; kind: TicketKind;
};
export type Preview = {
  id: number; rev: number; title: string; path: string; created_at: string;
  selected: number; shared: number; posted: number; has_thumbnail: number; issue: number | null;
};
/** `adjustments` came with the owner's words. The Engine also writes them out at the end of `body`. */
/** A picture the owner pasted into a text box. `url` is where the Console shows it from. */
export type Picture = { id: number; name: string; media_type: string; size: number; url: string };
export type Comment = {
  id: number; who: "owner" | "agent" | "factory"; author: string; body: string; created_at: string;
  pictures?: Picture[];
  adjustments?: Adjustments | null;
  preview_id?: number | null; preview_rev?: number | null;
};
/** `parked`: the session's turn ended with the change open, and it waits on the checks. `model` and `level` are what
    the session ran with, null when not known. */
export type SessionState = "queued" | "working" | "needs_owner" | "parked" | "done" | "failed";
/** The requested model and reasoning are fixed when the turn begins. The _seen fields are provider reports only. */
export type Turn = Picked & {
  routing: Routing | null; // older turns have no recorded decision
  id: number; n: number; model_seen: string | null; level_seen: string | null; started_at: string; ended_at: string | null;
  end_reason: string; reply: string | null;
};
export type Session = {
  turns: Turn[];
  id: number; agent: string; model: string | null; level: string | null;
  state: SessionState; branch: string; question: string | null; question_preview_id?: number | null;
  started_at: string | null; ended_at: string | null; end_reason: string | null;
  job_wait_since: string | null; // set only while it waits for a connected machine
  build_wait_since: string | null; // set only while it waits for its repository's image to be built
  // What its container was started from at its newest turn. `image_kind` null: sessions here are processes, or it
  // has not started a turn. `image` is the image by name, null for the workbench. `image_note` is the Engine's
  // sentence on why it did not run on its repository's current image, and empty otherwise.
  image: string | null; image_kind: ImageKind | null; image_note: string;
  copy_removed_at: string | null; // when the cleanup removed its working copy; null while it is there
};
/** One check on a change. `conclusion` is null while it runs ("success", "failure", "neutral", "skipped", …).
    `url` may be empty. */
export type Check = {
  name: string; status: "queued" | "in_progress" | "completed"; conclusion: string | null; url: string;
};
/** `url` is empty for a repository kept on the server. `body` is Markdown. `merged_at` is null until it merges. */
export type Change = {
  branch: string; host_number: number | null; url: string; title: string; body: string; head_commit: string; created_at: string;
  recovery?: {
    hold: number | null; checked_at: string; main: string; previous_main: string;
    history: { at: string; decision: "hold" | "resume" | "approval"; reason: string; main: string }[];
  } | null;
  checks: Check[]; verification: string; can_approve: boolean; merged_at: string | null;
};
export type Freshness = {
  source: string | null; target: string | null;
  status: "no_target" | "earlier_round" | "match" | "different" | "changed" | "unknown" | "reused";
  reason: string;
};
/** `on_change`: the code host has the file too, so the pull request shows it. */
export type Evidence = {
  id: number; name: string; caption: string; media_type: string; size: number; created_at: string; url: string;
  on_change: boolean;
  review?: {
    ticket_round: number; change_id?: number; role?: "before" | "after" | "verification" | "prototype" | "unspecified";
    state?: "clean" | "changed" | "unknown"; commit_id?: string; base_commit?: string;
    source?: "browser" | "machine" | "external" | "unknown"; machine?: string; external?: string;
    scenario?: string; before_id?: number; preview_id?: number; preview_rev?: number; captured_at?: string;
    reported_by?: "agent";
  };
  design?: DesignLink;
  freshness?: Freshness;
  reuse?: { evidence_id: number; target_commit: string; agent: string; created_at: string; reason: string }[];
};
/** Something the agent left the owner to decide. It does not block the work. */
export type Choice = {
  id: number; question: string; options: string[]; answer: string | null;
  state: "open" | "answered" | "dismissed"; created_at: string;
};
export type TicketCost = {
  turns:number; turns_without_usage:number; input_tokens:number;
  output_tokens:number; cached_tokens:number;
};

export type FollowUpContext = {
  key: string; title: string; wanted: string; done_when: string; comments: Pick<Comment, "who" | "body">[];
};
export type CriterionVersion = { criterion_id: number; version: number };
export type Assessment = CriterionVersion & {
  id: number; ticket_round: number; target_commit: string | null; created_at: string;
  result: "demonstrated" | "partly_demonstrated" | "unverified";
  explanation: string; gaps: string; not_applicable_reason: string | null; file_ids: number[];
};
export type Criterion = {
  id: number; version: number; wording: string; source_ref: string; source_words: string;
  authority: "owner" | "confirmed" | "proposed"; created_at: string; assessment: Assessment | null;
};
export type EvidenceGap = {
  reason: "missing_visual" | "missing_before" | "unsupported" | "unassessed" | "unverified"
    | "partly_demonstrated" | "reported_gap" | "different" | "changed" | "unknown" | "earlier_round" | "no_target";
  detail: string; criteria: number[]; files: number[];
};
export type EvidenceSummary = {
  scope: "unknown" | "existing-visual" | "new-visual" | "non-visual" | "not-applicable";
  explanation: string; gaps: EvidenceGap[]; reused: number[];
};
export type CriteriaReview = {
  ticket_round: number; target_commit: string | null; criteria: Criterion[];
  earlier_versions: Omit<Criterion, "assessment">[];
  history: (Assessment & { reason: "earlier_round" | "earlier_revision" | "earlier_wording" | "superseded" })[];
};
export type Ticket = TicketRow & TicketChoice & {
  up_next?: UpNext | null;     // its time in Up next and why; null when nothing about it was recorded
  follow_up_context: FollowUpContext | null;
  cost?: TicketCost;
  url: string;                 // the ticket's issue on its source, or empty
  pictures?: Picture[];        // the pictures pasted with its text
  round: number;               // 2 or more: it was followed up
  routing: Routing;            // preview for the next turn
  effective_pick: Picked | null;
  floor: string[];             // safety-floor rules its change touched
  last_word: { body: string; at: string } | null;
  evidence: Evidence[];
  criteria_review?: CriteriaReview;
  evidence_summary?: EvidenceSummary | null;
  designs?: Design[];
  choices: Choice[];
  repo: string | null; repo_id: number | null;
  wanted: string; done_when: string; created_by: string; created_at: string; approval: boolean;
  comments: Comment[];   // oldest first
  sessions: Session[];   // oldest first
  change: Change | null;
  phases: Phase[];       // oldest first
  prototype_first: boolean;
  after_merge: AfterMerge | null; // what ran after its newest merged change; null: nothing merged, or it was not watched
  parent: TicketRef | null;      // a plan's idea, a draft ticket's plan or the ticket it was filed from, or a suggested ticket's run review
  children: Child[];             // a plan's or a ticket's draft tickets, an idea's plan, or a run review's suggested tickets
  depends_on: Waited[];          // tickets this one waits for
  rounds: Round[];               // oldest first
  brief: string;                 // Markdown: the current understanding of an idea
  previews: Preview[];           // oldest first
  builds: Build[];               // its jobs and checks runs, newest first
  prepare: boolean;              // it was made by "Prepare this repository"
  trial_build: TrialBuild | null; // only when its change touches its repository's setup script
};
/** One phase the ticket has passed through: when it got there, and who or what moved it. */
export type Phase = {
  at: string; state: TicketState; by: string; check_outcome?: "done" | "failed" | "cancelled";
};
/** An idea may take a `project_id`, and is then explored in that project's code; with none it goes to the ideas
    repository. `repo_id` says which repository of the project the ticket or idea works in, and may be left out when
    the project has one. */
export type NewTicket = Partial<TicketChoice> & {
  follow_up_from?: number;
  project_id?: number; repo_id?: number;
  title: string; wanted: string; done_when: string; start: boolean; approval: boolean; kind?: "ship" | "idea";
  priority?: boolean;
  prototype_first?: boolean;   // a ship ticket only
  pictures?: number[];         // ids of the pictures pasted into its text (`api.uploadPicture`)
};
export type TicketSettings = Partial<TicketChoice & { approval: boolean; priority: boolean; prototype_first: boolean }>;

/** An adapter supplies the window names and labels. A missing reading has no percentage or reset. */
export type AccountWindow = { window: string; label: string } & (
  | { remaining: number; resets_at: string }
  | { remaining: null; resets_at: null }
);
export type AccountKind = "api_key" | "subscription";
/** `ok` false with a `message`: the last check failed. `checked_at` null: never checked. */
export type Account = {
  id: number; agent: string; agent_label: string; label: string; kind: AccountKind;
  ok: boolean; message: string; checked_at: string | null;
  held_until: string | null; held_reason: string;
  allowance?: {
    observed_at: string;
    windows: AccountWindow[];
  } | null;
};
/** An agent program an account can be added for. `help` says what to paste for that kind of account. */
export type AccountAgent = { name: string; label: string; kinds: { kind: AccountKind; label: string; help: string }[] };
/** What updating one provider's models found: how many accounts answered, and the models new to the pickers. */
export type ModelsUpdate = {
  agent: string; label: string; accounts: number; failed: number; models: number; added: string[];
  source: "account" | "bundled" | null;
};
/** `label` left out: the factory names the account itself. */
export type NewAccount = { agent: string; label?: string; kind: AccountKind; secret: string };

/** `kind` "local" is development mode's stand-in. For GitHub, `details` says where its App is and whether the owner
    has installed it (`account` is where, `account_type` is "User" or "Organization"). `owners` are the user names
    that count as owners there; empty means the account the App is installed on. `owners_needed`: nobody counts as an
    owner until some are listed. `heard_at` is when it last answered anything the Engine asked, or notified it.
    `can_notify`: it is of a kind that can tell the factory of changes. `notifying`: its notifications are arriving
    and their checks pass, so the Engine asks it less often; `notified_at` is when the last one arrived. `pace` is
    the Engine's sentence on how often it asks, and empty for a kind that cannot notify. `evidence_upload` is there
    for a GitHub connection only. */
export type Connection = {
  id: number; kind: string; role: string; roles: ("code_host" | "ticket_source")[]; label: string; ok: boolean; message: string;
  details: {
    app_name?: string; app_url?: string; install_url?: string; installed?: boolean; account?: string; account_type?: string;
  };
  owners: string[]; worker: string; can_set_owners: boolean; owners_needed: boolean; heard_at: string | null;
  notified_at: string | null; can_notify: boolean; notifying: boolean; pace: string;
  evidence_upload?: EvidenceUpload;
};
/** A connection's upload token, which is never sent back: whether one is set, and what the last upload of evidence
    came to, in the Engine's sentence. Right after a token is set, `ok` is null, and `message` and `at` say what was
    checked of the token. */
export type EvidenceUpload = { token_set: boolean; ok: boolean | null; message: string | null; at: string | null };

/** One check of the public address, as one line. `ok` is null while it is not known yet. `message` is the Engine's
    sentence: show it as written. `at` is when it was looked at; for `arriving`, when the last notification arrived. */
export type AddressCheck = {
  key: "address" | "host" | "arriving"; title: string; ok: boolean | null; message: string; at: string | null;
};
/** One delivery as GitHub records it, with what GitHub got back. `since_set` false: it was sent before the address
    was set on the App, so it says nothing about the address. `redelivery`: GitHub sent it again. */
export type Delivery = {
  id: number; at: string; event: string; action: string | null; status_code: number | null;
  outcome: "delivered" | "refused" | "no_answer"; message: string; redelivery: boolean; since_set: boolean;
};
/** A connection that can notify the factory (GitHub only, so far), and how its notifications stand. `hook_url` is
    where its notifications arrive, null with no public address. `checks` are the three checks, the first the same
    for every connection. `settings_url` and `events_url` are pages of the App on GitHub, and may be empty.
    `events.missing` are the events still to be chosen there, by GitHub's own name; `events.names` gives each the
    label that page shows. It is empty until `events.read`: GitHub has been asked. */
export type NotifyingConnection = {
  id: number; kind: string; label: string; hook_url: string | null; can_set_up: boolean;
  checks: AddressCheck[];
  settings_url: string; events_url: string;
  events: { wanted: string[]; subscribed: string[]; missing: string[]; names: Record<string, string>; read: boolean };
  deliveries: Delivery[];      // newest first, 20 at most
  deliveries_read_at: string | null;
  can_redeliver: boolean;
  notified_at: string | null; notifying: boolean; pace: string;
};
/** The public address: an https address the owner brings so that a code host can notify the factory. `path` is the
    one path that has to be public, and `public_url` the whole address to point there, null with no address set.
    `check` is the first check: whether the address leads to this factory. */
export type PublicAddress = {
  address: string | null; path: string; public_url: string | null;
  check: AddressCheck; connections: NotifyingConnection[];
};
/** A repository a connection can reach. `name` is "owner/name". `added` means it cannot be added: it is in a project
    (`is_project`, with that project's id and name), or it is, or was, the ideas repository (`ideas`: it is the one
    chosen now). */
export type HostRepo = {
  name: string; main_branch: string; private: boolean; added: boolean; removed?: boolean;
  is_project: boolean; project_id: number | null; project: string | null; ideas: boolean;
};
/** Repositories of one connection to add, each as `HostRepo.name` gives it: a project is made for each, named after
    it. All of them are added, or none. `connection_id` left out means the repositories kept on the server
    (development mode only), where a name the server does not have yet is made. `issues`: take tickets from each
    one's issues. Omitted, restored repositories keep their previous setting and new ones use it where available. */
export type NewRepos = { connection_id?: number; repos: string[]; issues?: boolean };

/** Where ideas are kept: the repository chosen (`label` says where it lives), or null, and the repositories offered.
    `issues`: an issue opened in it becomes an idea; `can_take_issues`: its host has issues at all. */
export type IdeasRepository = {
  repository: null | { connection_id: number; name: string; label: string; issues: boolean; can_take_issues: boolean };
  choices: { connection_id: number; name: string; connection_label: string }[];
};
/** Somewhere an idea can be built: one repository of a project (`name` is the project's), or a repository in no
    project yet, which becomes one when it is built in (`project_id` and `repo_id` null, `name` the repository's). */
export type BuildTarget = {
  project_id: number | null; repo_id: number | null; name: string; connection_id: number; repo: string; is_project: boolean;
};
/** Which target to build in: a repository of a project, or a repository that is in no project yet. */
export type BuildIn = { project_id: number; repo_id: number } | { connection_id: number; repo: string };

/** `next_step` is the Engine's own line saying what the owner should do. */
export type NeedsYou = {
  ticket_id: number; ticket_kind?: TicketKind; key: string; title: string; project: string | null; project_id: number | null;
  kind: "question" | "verification" | "stopped" | "draft" | "approval" | "choice";
  next_step: string; since: string;
  choice?: { id: number; question: string; options: string[] };
} | {
  // Something failed after a ticket's merge, or was still running when the factory stopped watching, and it is the
  // newest merge of its repository. It opens the ticket.
  kind: "after_merge"; ticket_id: number; ticket_kind?: TicketKind; key: string; title: string;
  project: string | null; project_id: number | null;
  next_step: string; since: string; after_merge: AfterMergeRecord;
};
export type Overview = {
  needs_you: NeedsYou[]; working: TicketRow[]; up_next: TicketRow[]; done_today: TicketRow[];
  suggested: Suggested[];      // the drafts run reviews filed that the owner has not started
};

/** How what ran after a merge stands. `watching`: still being watched. `passed`: all of it is over and nothing
    failed. `failed`: all of it is over and something failed. `nothing`: nothing ran for the merge's commit.
    `gave_up`: something was still running when the factory stopped watching. */
export type AfterMergeState = "watching" | "passed" | "failed" | "nothing" | "gave_up";
/** One thing the code host ran for a commit. `status` is "completed" once it is over, and `conclusion` is then the
    code host's own word ("success", "failure", "timed_out", …), null before. `url` may be empty. After the merge, a
    run cancelled because a newer commit reached the main branch carries `replaced_by`: the run of the same name on
    the nearest newer commit, whose outcome it takes. */
export type Run = {
  name: string; status: string; conclusion: string | null; url: string;
  replaced_by?: { commit: string; status: string; conclusion: string | null; url: string };
};
/** After the merge: what ran on a repository's main branch for the commit a merged change made, and how it ended.
    `summary` is the Engine's sentence on it: show it as written. `failed` are the runs that did not pass, and
    `running` the names of those not over. `seen_at` is when the code host last said something new of it. */
export type AfterMerge = {
  id: number; change_id: number; repo_id: number; commit: string; state: AfterMergeState; summary: string;
  runs: Run[]; failed: Run[]; running: string[];
  merged_at: string; seen_at: string | null; ended_at: string | null;
};
/** The same in a list, with its ticket, its project and repository, and its change (`change_url` may be empty).
    `needs_you`: it failed or was given up on, and it is the newest of its repository. */
export type AfterMergeRecord = AfterMerge & {
  ticket_id: number; ticket_key: string; ticket_title: string; ticket_kind: TicketKind;
  project: string; project_id: number; repo: string;
  change_url: string | null; change_number: string | number | null; needs_you: boolean;
};
/** A repository whose runs could not be read the last time, and why, in the Engine's words. */
export type AfterMergeProblem = {
  repo_id: number; repo: string; project_id: number; project: string; problem: string; looked_at: string | null;
};
export type AfterMergeFilter = { project_id?: number; repo_id?: number; state?: AfterMergeState };

/** One thing that happened. `link` is the Console page that shows it. */
export type ActivityItem = {
  ticket_kind?: TicketKind | null;
  at: string; kind: "phase" | "session" | "change" | "after_merge" | "job" | "question" | "answer" | "limit" | "setting";
  project: string | null; project_id: number | null; ticket_id: number | null; ticket_key: string | null;
  text: string; link: string;
  /** When, on the factory's clock ("16:19"), and the zone that clock was in at that moment ("NZST (+12:00)"). */
  time: string; zone: string;
};
/** One of the Engine's days, newest first. `timezone` is the zone that day is counted in. */
export type ActivityDay = { day: string; timezone: string; project_id: number | null; items: ActivityItem[] };

export type VelocityBucket = { date: string; merges: number; seconds: number };
export type VelocityReport = VelocityBucket & {
  start: string; end: string; today: string; current: boolean; timezone: string; as_of: string; previous: string; next: string;
  before: { merges: number; seconds: number }; buckets: VelocityBucket[];
  median: number | null; average: number; turns: number; tickets: number;
  projects: { id: number; name: string; merges: number }[];
  agents: { name: string; seconds: number; turns: number; tickets: number }[];
  changes: { id: number; title: string; number: string; project: string; time: string; seconds: number }[];
  worked: { id: number; key: string; kind: TicketKind; title: string; project: string | null;
            agents: string[]; turns: number; seconds: number }[];
};

/** Outcomes belong to the starting route, even when another model finished the ticket. */
export type RoutingStats = {
  tickets: number; done: number; retried: number; tokens: number | null; missing_usage: number;
  median_seconds: number | null; incomplete_time: number;
};
type StartingPick = {
  pick: Picked | null; model_requested: boolean; level_requested: boolean;
};
export type RoutingGroup = RoutingStats & StartingPick & { key: string; label: string };
export type RoutingItem = StartingPick & {
  id: number; key: string; title: string; project: string; state: TicketState; started_at: string;
  difficulty: string; assessed_difficulty: string | null; retried: boolean; tokens: number | null;
  partial_usage: boolean; working_seconds: number | null; incomplete_time: boolean;
};
export type RoutingAnswer = {
  from: string; to: string; timezone: string; total: RoutingStats; groups: RoutingGroup[];
  decisions: Record<"assessed" | "overridden" | "fallback" | "workflow", { count: number; known: number }>;
  matches: number; page: number; page_size: number; items: RoutingItem[];
};

/** A suggested ticket: a draft a run review filed. It stays a draft until the owner starts it. */
export type Suggested = {
  id: number; key: string; title: string; state: TicketState; created_at: string; project: string; project_id: number;
  review_id: number; review_key: string;
};
/** One run review: a ticket of kind `review`, with what it found (Markdown) and what it suggested. `going`: it is
    not over yet. `session` is its newest, or null before one starts. */
export type Review = {
  id: number; key: string; title: string; state: TicketState; created_by: string; created_at: string; updated_at: string;
  going: boolean; findings: { body: string; at: string }[]; suggested: Suggested[];
  session: null | {
    id: number; agent: string; model: string | null; level: string | null; state: SessionState;
    started_at: string | null; ended_at: string | null; end_reason: string | null;
  };
};
/** Every review, newest first, and how the daily one is set. `days` is how far back a review looks.
    `last_skipped` is the last day the daily review was passed over, and why; null if it never was. */
export type ReviewsAnswer = {
  reviews: Review[]; going: boolean;
  settings: { review_on: boolean; review_hour: number; review_pick: Picked | null };
  days: number; last_skipped: { at: string; day: string; why: string } | null;
  up_next?: UpNextSummary;
};

/** One thing a session's agent did. */
export type SessionEvent = { id: number; turn_id: number | null; at: string } & (
  | { type: "started"; agent_session_id: string; model: string | null; level?: string | null }
  | { type: "tool"; name: string; tool_id?: string | null;
      status?: "started" | "completed" | "failed" | "cancelled" | "unknown" }
  | { type: "message"; text: string }
  | { type: "limit"; resets_at: string | null }
  | { type: "ended"; reason: string; error: string }
);

export type Settings = {
  paused: boolean; slots: number; turn_minutes: number; muted_kinds: string[];
  job_minutes: number;         // the longest a job on a connected machine may run, 1 to 1440
  model_routing: Record<Difficulty, ModelRoute>;
  classify_tickets: boolean;
  version_auto_update: boolean;
  after_merge_minutes: number; // how long after a merge the factory watches what runs on the main branch, 5 to 1440
  review_on: boolean;          // the daily run review; off unless the owner turns it on
  review_hour: number;         // the hour of the day it runs, 0 to 23, on the factory's clock
  review_pick: Picked | null;  // the pick it runs with; null: automatic routing
  // Limits on each session's own container, used from a session's next turn.
  session_memory_mb: number;   // megabytes of memory; 0: no limit, otherwise a whole number from 256
  session_cpus: number;        // processors, which may be a fraction; 0: no limit, otherwise from 0.1
  session_processes: number;   // processes and threads at once; a whole number from 64
  // The limit on a session's evidence browser, used by the next browser that is started.
  browser_memory_mb: number;   // megabytes of memory; 0: no limit, otherwise a whole number from 256
  image_build_minutes: number; // the longest one build of a repository's image may take, 1 to 240
  // The cleanup: whether it runs by itself once a day, at which hour of the factory's clock (0 to 23), and how many
  // days after a session ended its working copy may be removed (1 to 365).
  cleanup_on: boolean; cleanup_hour: number; cleanup_days: number;
  // The time zone the factory's days and the hours of its daily work are counted in, such as "Pacific/Auckland".
  // null: the server's own clock. Changing it says those hours again in the new zone, at the same moment.
  time_zone: string | null;
};
export type SettingsAnswer = {
  settings: Settings; kinds: { kind: string; label: string }[]; agents: AgentInfo[];
  history: { at: string; name: string; from: unknown; to: unknown; by: string }[]; // values as the Engine keeps them
};
/** `project` is null for an idea and for a run review: `ticket_kind` says which it is. */
export type SessionRow = {
  id: number; ticket_id: number; ticket_key: string; ticket_title: string; ticket_kind: TicketKind;
  project: string | null; agent: string;
  model: string | null; level: string | null; // what it ran with, null when not known
  agent_label: string; account_label: string; state: SessionState; branch: string;
  started_at: string | null; ended_at: string | null; end_reason: string | null;
  job_wait_since: string | null; // set only while it waits for a connected machine
  build_wait_since: string | null; // set only while it waits for its repository's image to be built
  image_kind: ImageKind | null;  // what its container was started from; null: a process, or no turn yet
};

/** What one half of a cleanup did, for working copies or for images: what it removed and what it kept all the same,
    each list cut at 50 with the whole number beside it. `problem` says why that half could not run, and is empty
    otherwise. */
type Swept<Removed, Kept> = {
  removed: Removed[]; removed_count: number; kept: Kept[]; kept_count: number; freed_bytes: number; problem: string;
};
/** One of the factory's own images. `kind` is what it is: "engine", "workbench", "browser", "repository", "trial", or
    "earlier" for an image of an earlier version. */
export type SweptImage = { name: string; kind: string; bytes: number };
/** What the last cleanup did. `by` is who asked: "Factory" for the daily one. `words` is the Engine's sentence on it:
    show it as written. `why` on something kept is the Engine's sentence too. For images `freed_bytes` is an upper
    bound, since images share layers. */
export type CleanupReport = {
  at: string; by: string; days: number; freed_bytes: number; words: string; seconds: number;
  copies: Swept<{ session_id: number; ticket: string; bytes: number }, { session_id: number; ticket: string; why: string }>;
  images: Swept<SweptImage, SweptImage & { why: string }>;
};
/** How much room each thing takes, as last measured. `images.bytes` counts each image for what it adds
    (`own_bytes`); `needed` false: the next cleanup would remove it. `build_cache` is Docker's, reported only:
    `bytes` is null when Docker did not say, and `words` is Docker's own writing of the size. A `problem` says why
    something could not be measured. */
export type Sizes = {
  at: string;
  copies: { count: number; bytes: number };
  store_copies: { count: number; bytes: number };
  images: {
    count: number; bytes: number; problem: string;
    listed: (SweptImage & { own_bytes: number; needed: boolean })[];
  };
  build_cache: { bytes: number | null; words: string; problem: string };
};
/** The cleanup: its settings, whether one is running now, what the last one did and the sizes as last measured (both
    null before any). `images_off` is the Engine's sentence on why this factory looks at no images, or empty. */
export type Cleanup = {
  settings: Pick<Settings, "cleanup_on" | "cleanup_hour" | "cleanup_days">;
  running: boolean; last: CleanupReport | null; sizes: Sizes | null; images_off: string;
};

/** One thing a check of a connected machine verified, as one line. `label` and `message` are the Engine's own words.
    `ok` is null when it was not run. */
export type MachineCheck = {
  key: "ssh" | "tools" | "signed_in" | "desktop_job" | "screenshot"; label: string; ok: boolean | null; message: string;
};
/** A connected machine: another computer the server runs jobs on. `kind` "local" is development mode's stand-in, a
    folder on the server, with no host or user. `offers` are the owner's words; its operating system counts as one
    too. `ok` says whether it answers: null until it is first checked; `message` is the Engine's sentence about the
    last check. */
export type MachineSystem = "linux" | "macos" | "windows";
export type Machine = {
  id: number; name: string; kind: string; host: string; port: number; user: string; folder: string;
  os: MachineSystem; offers: string[];
  projects: number[];          // the ids of the projects that may use it; other projects' sessions are not told it exists
  notes: string;               // facts about it for the agents allowed to use it
  jobs_at_once: number;        // 1 or more; desktop jobs run one at a time whatever it says
  ok: boolean | null; message: string; checked_at: string | null;
  // Whether a job can use its desktop. `supported` is false on Linux; `ok` is null until it is checked.
  desktop: { supported: boolean; ok: boolean | null; message: string | null };
  checks: MachineCheck[];      // the last check's lines, in order; empty before any check
  screenshot_at: string | null; // when the last check's picture of the desktop was taken; null: there is none
  host_key_fingerprints: string[];
  running: { id: number; key: string; ticket_id: number; ticket_key: string; started_at: string }[];
  waiting: number;             // how many jobs wait for their turn on it
};
/** `host` and `user` are for kind "ssh" only. Left out: kind "ssh", port 22, folder "factory-work", no offers, open
    to no project, no notes, one job at once. */
export type NewMachine = {
  name: string; os: string; kind?: string; host?: string; user?: string; port?: number; folder?: string;
  offers?: string[]; projects?: number[]; notes?: string; jobs_at_once?: number;
};
export type MachineFingerprint = Pick<Machine, "host" | "port" | "user" | "os"> & {
  fingerprint: string; challenge: string;
};
/** The public half of the factory's own SSH key, and the line to add to a machine's `authorized_keys`. For a Windows
    machine, `windows_setup`: a snippet for an elevated PowerShell window, and the steps left to do by hand. */
export type MachineKey = {
  public_key: string; authorized_keys_line: string; fingerprint: string;
  windows_setup: { snippet: string; manual: string[] };
};
/** Where the last check's picture of a machine's desktop is. `at` is the machine's `screenshot_at`: it is part of the
    address so that a new picture is not hidden by the browser's cache. */
export const machineScreenshot = (id: number, at: string) => `/api/machines/${id}/screenshot?at=${encodeURIComponent(at)}`;

export type BuildState = "waiting" | "running" | "done" | "failed" | "cancelled";
/** One job on a connected machine, or one run of a repository's checks on one commit of a change. The fields a kind does
    not have are null. `reason` is the Engine's sentence on how it ended, or empty. `seconds` counts so far while it
    runs. */
export type Build = {
  id: number; kind: "job" | "checks"; key: string | null;
  ticket_id: number; ticket_key: string; ticket_title: string; project: string | null; project_id: number | null;
  session_id: number | null; state: BuildState; reason: string;
  queued_at: string; started_at: string | null; ended_at: string | null;
  waited_seconds: number | null; seconds: number | null;
  machine_id: number | null; machine: string | null; command: string | null; gets: string[] | null;
  desktop?: boolean | null;    // a job that uses its machine's desktop
  exit_code: number | null; log_cut: boolean;
  diagnostics: string | null; diagnostics_exit_code: number | null; diagnostics_error: string | null;
  head_commit: string | null; url: string | null;
  failed: { name: string; conclusion: string | null; url: string }[] | null;
};
/** `log` is a job's output so far, and empty for a checks run. */
export type BuildDetails = Build & { log: string };
export type BuildFilter = { project_id?: number; ticket_id?: number; kind?: Build["kind"]; state?: BuildState };
export type PushDevice = { id: number; label: string; created_at: string; endpoint: string };

/** A version newer than the one running. `behind` is how many changes separate the two, null when the Engine cannot
    count them. `changes` are those changes by their subjects; `more`: there are more than the Engine could list. */
export type NewerVersion = {
  build: string; built_at: string | null; behind: number | null;
  changes: { build: string; subject: string }[]; more: boolean;
};
/** The factory's own version. `build` names the version that is running ("dev": a development build) and
    `installed` says how it got here: from published images, or built from a clone.
    `check`: whether the factory looks for a newer version by itself, and how its last look went. `at` and `ok` are
    null before the first look; `message` is the Engine's sentence when it could not look.
    `newer`: the newer version it found, or null.
    `update`: whether this factory can update itself (`why_not` is the Engine's sentence when it cannot), whether an
    update is running now, how many sessions are working, and how the last update went (`message` is the Engine's
    sentence on it). */
export type Version = {
  build: string; built_at: string | null; installed: "published" | "built";
  check: { enabled: boolean; at: string | null; successful_at?: string | null; ok: boolean | null; message: string };
  newer: NewerVersion | null;
  update: {
    automatic: boolean; supported: boolean; can: boolean; why_not: string; running: boolean; working_sessions: number;
    last: { at: string; from: string; to: string; ok: boolean; message: string } | null;
  };
};

/** Neither list includes the signing secret or bearer token. Only the response to creation has that value. */
export type ApiToken = {
  id: number; name: string; scope: "read" | "write"; created_at: string; last_used_at: string | null;
};
export type EventAddress = {
  id: number; url: string; kinds: string[]; last_at: string | null; last_outcome: string | null;
};
export type EventAddresses = {
  addresses: EventAddress[]; kinds: Record<string, string>; previews: Record<string, Record<string, unknown>>;
};

/** A refusal from the Engine. `message` is the Engine's own sentence: show it as written. */
export class ApiError extends Error {
  constructor(readonly status: number, readonly code: string, message: string) {
    super(message);
  }
}

/** Where a ticket's own page is. */
export const ticketPath = (kind: TicketKind | undefined, id: number) => (kind === "idea" ? `/ideas/${id}` : `/tickets/${id}`);

export const notSignedIn = (e: unknown) => e instanceof ApiError && e.status === 401;

export async function request<T>(
  method: "GET" | "POST" | "PUT" | "DELETE", path: string, body?: unknown, redirect: RequestRedirect = "follow",
): Promise<T> {
  const headers: Record<string, string> = {};
  if (method !== "GET") headers["X-Factory-Request"] = "1"; // the Engine refuses a change without it
  if (body !== undefined) headers["Content-Type"] = "application/json";
  let response: Response;
  try {
    response = await fetch(path, {
      method, headers, credentials: "same-origin", redirect,
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    throw new ApiError(0, "unreachable", "The factory did not answer. Check your connection and try again.");
  }
  const data = await response.json().catch(() => null);
  if (!response.ok || data === null) {
    throw new ApiError(response.status, data?.error?.code ?? "unexpected_answer",
      data?.error?.message ?? `The factory gave an answer the Console did not expect (${response.status}). Try again.`);
  }
  return data as T;
}

export const api = {
  setup: () => request<{ claimed: boolean }>("GET", "/api/setup"),
  me: () => request<{ owner: Owner }>("GET", "/api/me"),
  claim: (code: string, name: string, password: string) =>
    request<{ owner: Owner }>("POST", "/api/setup/claim", { code, name, password }),
  signIn: (name: string, password: string) => request<{ owner: Owner }>("POST", "/api/sign-in", { name, password }),
  signOut: () => request<{ ok: boolean }>("POST", "/api/sign-out"),
  readiness: () => request<Readiness>("GET", "/api/readiness"),
  modules: () => request<{ modules: BuiltInModule[] }>("GET", "/api/modules"),
  setModule: (name: string, enabled: boolean) =>
    request<{ modules: BuiltInModule[] }>("POST", `/api/modules/${encodeURIComponent(name)}`, { enabled }),
  meta: () => request<Meta>("GET", "/api/meta"),
  projects: () => request<{ projects: Project[] }>("GET", "/api/projects"),
  /** Add repositories: the answer has the project made for each, in the order asked for. */
  addRepos: (repos: NewRepos) => request<{ projects: Project[] }>("POST", "/api/projects", repos),
  /** A project's own safety-floor patterns. */
  projectSettings: (id: number, settings: { floor: string }) =>
    request<{ project: Project }>("POST", `/api/projects/${id}/settings`, settings),
  projectVariables: (id: number) =>
    request<{ variables: { name: string; updated_at: string }[] }>("GET", `/api/projects/${id}/variables`),
  saveVariable: (id: number, name: string, value: string, replace: boolean) =>
    request<{ ok: boolean }>("POST", `/api/projects/${id}/variables`, { name, value, replace }),
  removeVariable: (id: number, name: string) =>
    request<{ ok: boolean }>("DELETE", `/api/projects/${id}/variables/${encodeURIComponent(name)}`),
  removeProject: (id: number) => request<{ ok: boolean }>("DELETE", `/api/projects/${id}`),
  renameProject: (id: number, name: string) =>
    request<{ project: Project }>("POST", `/api/projects/${id}/rename`, { name }),
  /** Whether tickets are also taken from a repository's issues. The answer is the repository's project. */
  repoSettings: (id: number, settings: { issues?: boolean; owner_issues?: boolean }) =>
    request<{ project: Project }>("POST", `/api/repos/${id}/settings`, settings),
  /** What a repository's main branch offers as a setup script. The Engine fetches the branch first, which can
      take a second or two. */
  setupScripts: (repoId: number) => request<SetupScan>("GET", `/api/repos/${repoId}/setup-scripts`),
  /** Choose a repository's setup script by its path, or with null say that it has none. The answer is the
      repository's project. */
  chooseSetupScript: (repoId: number, path: string | null) =>
    request<{ project: Project }>("POST", `/api/repos/${repoId}/setup-script`, { path }),
  /** Build a repository's image again from nothing. The Engine answers at once; the build takes minutes. */
  rebuildImage: (repoId: number) => request<{ project: Project }>("POST", `/api/repos/${repoId}/rebuild`),
  /** Make the ticket that has an agent write a repository's setup script, and queue it. */
  prepareRepo: (repoId: number) => request<{ ticket: Ticket }>("POST", `/api/repos/${repoId}/prepare`),
  cleanup: () => request<Cleanup>("GET", "/api/cleanup"),
  /** Run the cleanup now. The Engine answers at once, with `running` true. */
  runCleanup: () => request<Cleanup>("POST", "/api/cleanup"),
  /** Measure the sizes again, and remove nothing. */
  measureSizes: () => request<Cleanup>("POST", "/api/cleanup/measure"),
  inbox: (repo: number) => request<{ issues: InboxIssue[] }>("GET", `/api/repos/${repo}/inbox`),
  importIssues: (repo: number, numbers: number[]) =>
    request<{ imported: number[]; skipped: number[] }>("POST", `/api/repos/${repo}/import`, { numbers }),
  tickets: (kind?: TicketKind) => request<{ tickets: TicketRow[] }>("GET", `/api/tickets${kind ? `?kind=${kind}` : ""}`),
  addTicket: (ticket: NewTicket) => request<{ ticket: Ticket }>("POST", "/api/tickets", ticket),
  ticket: (id: number) => request<{ ticket: Ticket }>("GET", `/api/tickets/${id}`),
  saveCriterion: (id: number, wording: string, previous?: CriterionVersion) =>
    request<{ id: number; version: number }>("POST", `/api/tickets/${id}/criteria${previous ? "/correct" : ""}`,
      { ...previous, wording, source_ref: "clarification", source_words: wording }),
  confirmCriterion: (id: number, item: CriterionVersion) =>
    request<{ message: string }>("POST", `/api/tickets/${id}/criteria/confirm`, item),
  startTicket: (id: number) => request<{ ticket: Ticket }>("POST", `/api/tickets/${id}/start`),
  /** `body` may be empty when `adjustments` are given. */
  comment: (id: number, body: string, adjustments?: Adjustments, preview_id?: number, pictures?: number[]) =>
    request<{ ticket: Ticket }>("POST", `/api/tickets/${id}/comments`, { body, adjustments, preview_id, pictures: pictures?.length ? pictures : undefined }),
  /** Keep one pasted picture; send its id with the text it belongs to. */
  uploadPicture: async (file: File): Promise<Picture> => {
    let response: Response;
    try {
      response = await fetch(`/api/pictures?name=${encodeURIComponent(file.name || "picture")}`, {
        method: "POST", headers: { "X-Factory-Request": "1", "Content-Type": file.type || "application/octet-stream" },
        credentials: "same-origin", body: file,
      });
    } catch {
      throw new ApiError(0, "unreachable", "The factory did not answer. Check your connection and try again.");
    }
    const data = await response.json().catch(() => null);
    if (!response.ok || !data?.picture) {
      throw new ApiError(response.status, data?.error?.code ?? "unexpected_answer",
        data?.error?.message ?? `The picture was not saved (${response.status}). Try again.`);
    }
    return data.picture as Picture;
  },
  /** Approve and merge the change. `commit` is its `head_commit` as shown to the owner; if the change has moved
      since, the Engine refuses with `change_moved`. */
  retryVerification: (id: number, commit: string, hold: number) =>
    request<{ ticket: Ticket }>("POST", `/api/tickets/${id}/retry-verification`, { commit, hold }),
  approveTicket: (id: number, commit: string) =>
    request<{ ticket: Ticket }>("POST", `/api/tickets/${id}/approve`, { commit }),
  /** A session's events after the last one seen, oldest first. */
  sessionEvents: (id: number, after: number) =>
    request<{ state: SessionState; events: SessionEvent[]; turns: Turn[] }>("GET", `/api/sessions/${id}/events?after=${after}`),
  editTicket: (id: number, edit: { title: string; wanted: string; done_when: string }) =>
    request<{ ticket: Ticket }>("POST", `/api/tickets/${id}/edit`, edit),
  closeTicket: (id: number) => request<{ ticket: Ticket }>("POST", `/api/tickets/${id}/close`),
  followUp: (id: number, body: string) => request<{ ticket: Ticket }>("POST", `/api/tickets/${id}/follow-up`, { body }),
  ticketSettings: (id: number, settings: TicketSettings) =>
    request<{ ticket: Ticket }>("POST", `/api/tickets/${id}/settings`, settings),
  /** `answer` null dismisses the choice. */
  answerChoice: (id: number, answer: string | null) =>
    request<{ ticket: Ticket }>("POST", `/api/choices/${id}`, { answer }),
  /** `option` is an option's id, or null to answer in words alone. Only the newest round can be answered. */
  answerRound: (id: number, option: string | null, words: string, adjustments?: Adjustments, preview_id?: number,
                pictures?: number[]) =>
    request<{ ticket: Ticket }>("POST", `/api/rounds/${id}/answer`, { option, words, adjustments, preview_id, pictures: pictures?.length ? pictures : undefined }),
  shelve: (id: number) => request<{ ticket: Ticket }>("POST", `/api/tickets/${id}/shelve`),
  resume: (id: number, words: string, adjustments?: Adjustments, preview_id?: number) =>
    request<{ ticket: Ticket }>("POST", `/api/tickets/${id}/resume`, { words, adjustments, preview_id }),
  /** Commit to an idea, saying where to build it: answers with the new plan ticket. */
  build: (id: number, note: string, where: BuildIn) =>
    request<{ ticket: Ticket }>("POST", `/api/tickets/${id}/build`, { note, ...where }),
  buildTargets: () => request<{ targets: BuildTarget[] }>("GET", "/api/build-targets"),
  ideasRepository: () => request<IdeasRepository>("GET", "/api/ideas-repository"),
  chooseIdeasRepository: (connection_id: number, repo: string) =>
    request<IdeasRepository>("POST", "/api/ideas-repository", { connection_id, repo }),
  ideasRepositorySettings: (settings: { issues: boolean }) =>
    request<IdeasRepository>("POST", "/api/ideas-repository/settings", settings),
  /** Plan an idea of a project that was not explored, from the owner's words alone: answers with the plan. */
  planNow: (id: number, note = "") => request<{ ticket: Ticket }>("POST", `/api/tickets/${id}/plan-now`, { note }),
  /** Turn an explored idea of a project into one draft ticket in its repository: answers with the draft. */
  oneTicket: (id: number, note = "") => request<{ ticket: Ticket }>("POST", `/api/tickets/${id}/one-ticket`, { note }),
  /** Queue all of a plan's draft tickets at once. */
  startPlan: (id: number) => request<{ ticket: Ticket }>("POST", `/api/tickets/${id}/start-plan`),
  floor: () => request<{ rules: FloorRule[] }>("GET", "/api/floor"),
  settings: () => request<SettingsAnswer>("GET", "/api/settings"),
  saveModelRoute: (difficulty: Difficulty, expected: ModelRoute, route: ModelRoute) =>
    request<SettingsAnswer>("PUT", "/api/settings/model-routing/" + difficulty, { expected, route }),
  saveSettings: (settings: Partial<Settings>) => request<SettingsAnswer>("POST", "/api/settings", settings),
  sessions: (live: boolean) => request<{ sessions: SessionRow[] }>("GET", `/api/sessions${live ? "?live=1" : ""}`),
  pushKey: () => request<{ key: string }>("GET", "/api/push/key"),
  pushDevices: () => request<{ devices: PushDevice[] }>("GET", "/api/push/devices"),
  addPushDevice: (subscription: unknown, label: string) =>
    request<{ ok: boolean }>("POST", "/api/push/devices", { subscription, label }),
  removePushDevice: (endpoint: string) => request<{ ok: boolean }>("POST", "/api/push/devices/remove", { endpoint }),
  /** Pushes a test message to every device. How many took it, how many did not, and how many were forgotten. */
  testPush: () => request<{ sent: number; failed: number; expired: number }>("POST", "/api/push/test"),
  overview: () => request<Overview>("GET", "/api/overview"),
  accounts: () => request<{ accounts: Account[]; agents: AccountAgent[] }>("GET", "/api/accounts"),
  /** The Engine checks the account before it answers, which can take up to a minute. So can `checkAccount`. */
  addAccount: (account: NewAccount) => request<{ account: Account }>("POST", "/api/accounts", account),
  checkAccount: (id: number) => request<{ account: Account }>("POST", `/api/accounts/${id}/check`),
  /** Checks every account of one provider (or of all) so each program saves its newest model list. Can take minutes. */
  updateModels: (agent?: string) => request<{ agents: ModelsUpdate[] }>("POST", "/api/models/update", agent ? { agent } : {}),
  removeAccount: (id: number) => request<{ ok: boolean }>("DELETE", `/api/accounts/${id}`),
  tokens: () => request<{ tokens: ApiToken[] }>("GET", "/api/tokens"),
  makeToken: (name: string, scope: ApiToken["scope"]) =>
    request<{ token: string }>("POST", "/api/tokens", { name, scope }),
  removeToken: (id: number) => request<{ ok: boolean }>("DELETE", `/api/tokens/${id}`),
  eventAddresses: () => request<EventAddresses>("GET", "/api/event-addresses"),
  addEventAddress: (url: string, kinds: string[]) =>
    request<{ secret: string }>("POST", "/api/event-addresses", { url, kinds }),
  removeEventAddress: (id: number) => request<{ ok: boolean }>("DELETE", `/api/event-addresses/${id}`),
  connections: () => request<{ connections: Connection[] }>("GET", "/api/connections"),
  /** Where to send the browser, and with what, for GitHub to make the factory's App. `origin` is this Console's. */
  startGitHub: (origin: string) =>
    request<{ action: string; manifest: string }>("POST", "/api/connections/github/start", { origin }),
  pasteGitHub: (app_id: string, private_key: string) =>
    request<{ connection: Connection }>("POST", "/api/connections/github/paste", { app_id, private_key }),
  checkConnection: (id: number) => request<{ connection: Connection }>("POST", `/api/connections/${id}/check`),
  connectionRepos: (id: number) => request<{ repos: HostRepo[] }>("GET", `/api/connections/${id}/repos`),
  /** Who counts as an owner on a GitHub connection. An empty list: the account the App is installed on. */
  connectionOwners: (id: number, owners: string[], worker?: string) =>
    request<{ connection: Connection }>("POST", `/api/connections/${id}/settings`, { owners, worker }),
  /** Give a GitHub connection an upload token. `message` says what was checked of it. A token GitHub does not
      accept is refused, with why. */
  setEvidenceToken: (id: number, token: string) =>
    request<{ connection: Connection; message: string }>("POST", `/api/connections/${id}/evidence-token`, { token }),
  removeEvidenceToken: (id: number) =>
    request<{ connection: Connection }>("DELETE", `/api/connections/${id}/evidence-token`),
  removeConnection: (id: number) => request<{ ok: boolean }>("DELETE", `/api/connections/${id}`),
  publicAddress: () => request<PublicAddress>("GET", "/api/public-address"),
  /** Save the address, or clear it with null. The Engine then checks that it leads to this factory, which can take
      ten seconds. */
  savePublicAddress: (address: string | null) => request<PublicAddress>("POST", "/api/public-address", { address }),
  /** Run the first check again, then read GitHub's side for every connection. */
  checkPublicAddress: () => request<PublicAddress>("POST", "/api/public-address/check"),
  /** Set the address and a secret on the connection's GitHub App, and read its events and deliveries. */
  setUpNotifications: (id: number) => request<PublicAddress>("POST", `/api/connections/${id}/notifications`),
  /** Have GitHub send a delivery again: the newest, unless one is named. */
  redeliver: (id: number, delivery_id?: number) =>
    request<PublicAddress>("POST", `/api/connections/${id}/notifications/redeliver`, { delivery_id }),
  machines: () => request<{ machines: Machine[]; kinds: string[]; systems: string[] }>("GET", "/api/machines"),
  startWindowsJoin: (project_id?: number) =>
    request<{ id: string; command: string }>("POST", "/api/machines/join", { origin: window.location.origin, project_id }),
  cancelWindowsJoin: (id: string) => request<{ ok: boolean }>("DELETE", `/api/machines/join/${id}`),
  windowsJoin: (id: string) =>
    request<{ stage: "waiting" | "installing" | "checking" | "done" | "failed"; message: string; machine?: Machine }>(
      "GET", `/api/machines/join/${id}`,
    ),
  machinesKey: () => request<MachineKey>("GET", "/api/machines/key"),
  addMachine: (machine: NewMachine) => request<{ machine: Machine }>("POST", "/api/machines", machine),
  machineFingerprint: (id: number) => request<MachineFingerprint>("POST", `/api/machines/${id}/fingerprint`),
  confirmMachine: (id: number, challenge: string, fingerprint: string) =>
    request<{ confirmation: string }>("POST", `/api/machines/${id}/confirm`, { challenge, fingerprint }),
  installMachineKey: (id: number, confirmation: string, password: string) =>
    request<{ ok: boolean }>("POST", `/api/machines/${id}/install-key`, { confirmation, password }, "error"),
  /** A check that fails still answers, with `ok` false and the Engine's `message`. It can take up to four minutes.
      `forgetHostKey`: read the machine's host key afresh and pin that one. */
  checkMachine: (id: number, forgetHostKey = false) =>
    request<{ machine: Machine }>("POST", `/api/machines/${id}/check`, forgetHostKey ? { forget_host_key: true } : undefined),
  machineAccess: (id: number, projectId: number, allowed: boolean) =>
    request<{ machine: Machine }>("POST", `/api/machines/${id}/projects/${projectId}`, { allowed }),
  machineSettings: (id: number, settings: Partial<Omit<NewMachine, "kind">>) =>
    request<{ machine: Machine }>("POST", `/api/machines/${id}/settings`, settings),
  removeMachine: (id: number) => request<{ ok: boolean }>("DELETE", `/api/machines/${id}`),
  /** Builds, newest first. For the page after, ask again with `before` set to `next_before`. */
  builds: (filter: BuildFilter & { before?: number; limit?: number } = {}) => {
    const query = new URLSearchParams();
    for (const [name, value] of Object.entries(filter)) if (value !== undefined) query.set(name, String(value));
    const asked = query.toString();
    return request<{ builds: Build[]; next_before: number | null }>("GET", `/api/builds${asked ? `?${asked}` : ""}`);
  },
  buildDetails: (id: number) => request<{ build: BuildDetails }>("GET", `/api/builds/${id}`),
  cancelJob: (id: number) => request<{ build: BuildDetails }>("POST", `/api/jobs/${id}/cancel`),
  /** What ran after each merge, newest first: one record for each merged change. For the page after, ask again
      with `before` set to `next_before`. `problems`: the repositories whose runs could not be read the last time. */
  afterMerge: (filter: AfterMergeFilter & { before?: number; limit?: number } = {}) => {
    const query = new URLSearchParams();
    for (const [name, value] of Object.entries(filter)) if (value !== undefined) query.set(name, String(value));
    const asked = query.toString();
    return request<{ records: AfterMergeRecord[]; next_before: number | null; problems: AfterMergeProblem[] }>(
      "GET", `/api/after-merge${asked ? `?${asked}` : ""}`);
  },
  /** Read again, now, what ran after the ticket's newest merge: for a run the owner ran again on the code host. */
  lookAfterMerge: (ticketId: number) =>
    request<{ ticket: Ticket }>("POST", `/api/tickets/${ticketId}/after-merge/look`),
  /** Development mode only: have the stand-in code host say that a run of this name, for the ticket's commit, is in
      this state. Nothing is run. */
  standInRun: (ticketId: number, name: string, state: "running" | "passed" | "failed") =>
    request<{ ticket: Ticket }>("POST", `/api/tickets/${ticketId}/stand-in-run`, { name, state }),
  /** What happened on one of the Engine's days (`day` as YYYY-MM-DD; today when left out), for one project or all. */
  activity: (day?: string, projectId?: number) => {
    const query = new URLSearchParams();
    if (day) query.set("day", day);
    if (projectId !== undefined) query.set("project_id", String(projectId));
    const asked = query.toString();
    return request<ActivityDay>("GET", `/api/activity${asked ? `?${asked}` : ""}`);
  },
  velocity: (query: string) => request<VelocityReport>("GET", `/api/velocity?${query}`),
  routingReport: (query: string) => request<RoutingAnswer>("GET", `/api/routing-report?${query}`),
  reviews: () => request<ReviewsAnswer>("GET", "/api/reviews"),
  /** Run a review now, whether or not the daily one is on. */
  runReview: () => request<{ review: Review }>("POST", "/api/reviews"),
  /** An Engine from before it could say its version answers 404. */
  version: () => request<Version>("GET", "/api/version"),
  /** Look for a newer version now, whether or not the factory looks by itself. */
  lookForNewer: () => request<Version>("POST", "/api/version/check"),
  /** Whether the factory looks for a newer version by itself every 15 minutes. */
  setVersionCheck: (enabled: boolean) => request<Version>("PUT", "/api/version/check", { enabled }),
  /** Start an update to the newer version. The Engine answers that it has started, then goes away for about a
      minute. A refusal says why in the Engine's own sentence. */
  update: () => request<{ version: Version }>("POST", "/api/version/update"),
  /** Whether the Engine is there, and as which build. It answers without a sign-in. An Engine from before it could
      say its version leaves `build` out. */
  health: () => request<{ build?: string }>("GET", "/api/health"),
};
