/* The frame every page lives in.

   For a signed-in owner, from about 768px wide: a sidebar at the left holding the product name, the pages in groups
   with a count where one is known, Setup, whether the pages are hearing from the Engine, the version, the owner's
   own menu and the button to the notifications. Narrower than that, the same things are behind the menu button at
   the top left of the bar: a panel with the product name, the pages and their counts, Setup, the owner and Sign out.
   Nothing is fixed to the bottom of a phone's screen, so the Bench's writing area ends the page. The notifications,
   or the page's own status and actions, stay at the top right.

   Over every page, a bar with the page's name or its path (Tickets / T-41), the jump box, and the page's one main
   action. Under it the page uses the screen's width; a form keeps a readable one, at the left. Setup is not a page
   in this frame: it opens over whichever page is here (`setup`), and that page stays as it was behind it.

   Someone who is not signed in gets the product name and the page in a centred column, and nothing else. */
import * as React from "react";
import foremanMark from "../foreman.svg?no-inline";
import {
  ActivityIcon, CheckIcon, CircleArrowUpIcon, BellIcon, BotIcon, ChevronRightIcon, ChevronsUpDownIcon,
  EllipsisVerticalIcon, GitMergeIcon, HouseIcon, KanbanIcon, ListTodoIcon, LogOutIcon, MenuIcon, RouteIcon, SettingsIcon,
  XIcon, type LucideIcon,
} from "lucide-react";
import { api, notSignedIn, type Meta, type Overview, type Owner, type TicketKind } from "../lib/api";
import { useNotLive } from "../lib/live";
import { installed, pageEnabled, ticketEnabled } from "../lib/modules";
import { Link, useIsBehind, useLocation } from "../lib/router";
import { useMedia } from "../lib/use-media";
import { useRequest } from "../lib/use-request";
import { cn } from "../lib/utils";
import { useLoaded, type Loaded } from "../lib/use-loaded";
import { readVersion, REFRESH_VERSION, useVersion, versionLabel } from "../lib/version";
import { Jump, type Place } from "./jump";
import { PAUSED_BAR, PausedBar, PausedOutline } from "./paused";
import { SETUP_ABOUT, SETUP_FIRST, SETUP_PROVIDERS, setupPages } from "./setup-pages";
import { Alert } from "./ui/alert";
import { Button } from "./ui/button";
import { Dialog, DialogClose, DialogFrame, DialogTitle } from "./ui/dialog";
import { Drawer, DrawerContent, DrawerHeader, DrawerTitle } from "./ui/drawer";
import {
  DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuLabel, DropdownMenuSeparator, DropdownMenuTrigger,
} from "./ui/dropdown-menu";
import { StatusDot } from "./ui/list";
import type { Tone } from "./ui/badge";

/** The signed-in owner, what the Engine says about itself, and what to do when the sign-in ends. */
export type Signed = {
  owner: Owner; meta: Meta; onSignedOut: () => void; onModuleChanged: (name: string, enabled: boolean) => void;
};

/** Run a signed-in owner's request. If their sign-in has ended, they get Sign in instead of an error. */
export async function asOwner(signed: Signed, work: () => Promise<void>) {
  try {
    await work();
  } catch (e) {
    if (!notSignedIn(e)) throw e;
    signed.onSignedOut();
  }
}

/* The pages, grouped by what the owner comes for: the work itself, then what is running, then the record of what
   happened. Setup is set once and left, so it sits apart at the foot.
   `under`: every address that starts with it belongs to the page. `count`: which number goes beside it.
   `words`: what else the jump box finds the page by. */
export type Page = { to: string; under: string; label: string; icon: LucideIcon; count?: "needs" | "working"; words?: string };
const HOME: Page = { to: "/", under: "/", label: "Home", icon: HouseIcon, count: "needs", words: "bench" };
// The tickets in progress grouped by the phase they are in: a list on a phone, a board of columns on a wider screen.
const BY_STAGE: Page = {
  to: "/stages", under: "/stages", label: "By stage", icon: KanbanIcon,
  words: "board list columns phases tickets in progress needs you",
};
const TICKETS: Page = { to: "/tickets", under: "/tickets", label: "Tickets", icon: ListTodoIcon };
const AGENTS: Page = { to: "/agents", under: "/agents", label: "Agents", icon: BotIcon, count: "working" };
const AFTER_MERGE: Page = {
  to: "/after-merge", under: "/after-merge", label: "After the merge", icon: GitMergeIcon,
  words: "merged main branch runs passed failed",
};
const ACTIVITY: Page = { to: "/activity", under: "/activity", label: "Activity", icon: ActivityIcon };
const ROUTING: Page = {
  to: "/routing", under: "/routing", label: "Routing", icon: RouteIcon, words: "report outcomes difficulty provider model tokens retries",
};
// Setup opens over the page the owner is on, at its first screen.
const SETUP: Page = { to: SETUP_FIRST, under: "/setup", label: "Setup", icon: SettingsIcon };

/** The sidebar, the phone's menu and the jump box share the same destinations. */
function navigation() {
  const pages = (group: string) => installed.flatMap(({ page }) => page?.group === group ? [page] : []);
  const groups: { name: string; pages: Page[] }[] = [
    { name: "Work", pages: [HOME, BY_STAGE, TICKETS, ...pages("Work")] },
    { name: "Runs", pages: [AGENTS, ...pages("Runs"), AFTER_MERGE] },
    { name: "Record", pages: [ACTIVITY, ROUTING, ...pages("Record")] },
  ];
  const places: Place[] = [
    ...groups.flatMap((group) => group.pages),
    { to: "/notifications", label: "Notifications" },
    { to: "/tickets/new", label: "New ticket" },
    ...installed.flatMap(({ create }) => create ? [create] : []),
    ...setupPages().map(({ to, label, words }) => ({ to, label: `Setup: ${label}`, words })),
  ];
  return { groups, places };
}

/** A link in a saved notification or activity entry can outlive the UI that supplied its page. */
export function canFollow(modules: Meta["modules"], address: string, kind?: TicketKind | null) {
  if (kind && !ticketEnabled(modules, kind)) return false;
  const saved = address.split(/[?#]/)[0];
  const path = saved === "/setup/accounts" ? SETUP_PROVIDERS : saved;
  return pageEnabled(modules, path) && navigation().places.some(({ to }) =>
    path === to || path.startsWith(to + "/"));
}

/** The page's one main action, for the bar over it: a small button, or with `asChild` a link that looks like one. */
export function BarAction({ className, ...props }: React.ComponentProps<typeof Button>) {
  return <Button size="sm" className={cn("sm:h-7 sm:px-2.5", className)} {...props} />;
}

const isAt = (page: Page, path: string) =>
  page.under === "/" ? path === "/" : path === page.under || path.startsWith(`${page.under}/`);

/** One step of the path in the bar over a page. The last one is the page itself and needs no `to`. */
export type Crumb = { label: React.ReactNode; to?: string };

/** One line of a page's actions sheet: a button, or with `to` or `href` a link. `on`: a setting that is on, shown
    with a tick. `keepOpen`: the sheet stays after it is pressed. `destructive`: it takes something away. */
export type SheetItem = {
  label: string; icon: LucideIcon; onSelect?: () => void; to?: string; href?: string;
  on?: boolean; keepOpen?: boolean; destructive?: boolean;
};
export type SheetGroup = { title?: string; items: SheetItem[] };

/** What a page puts at the right of the bar in place of the bell: where it stands, in words with a dot, and the
    sheet of actions behind the three dots. The notifications are the sheet's last line. */
export type PageActions = {
  status: { label: string; tone: Tone; hollow?: boolean };
  title: string;             // the sheet's name, and the three dots' name: "Ticket actions"
  groups: SheetGroup[];
};

type Framed = {
  homeOverview?: Loaded<Overview>;
  brand?: boolean;           // the product's mark before the page's name, on a phone, where there is no sidebar to carry it
  title?: string;            // the page's name in the browser tab, and in the bar unless `crumbs` says otherwise
  crumbs?: Crumb[];          // the path in the bar: Tickets / T-41
  heading?: boolean;         // false: the page has a heading of its own, so the name in the bar is not one
  views?: React.ReactNode;   // view choices beside the page title
  action?: React.ReactNode;  // the page's one main action, a small button at the right of the bar
  actions?: PageActions;     // the page's status and its actions sheet, which take the bell's place in the bar
  form?: boolean;            // a form, not a list: a readable width, at the left
  children: React.ReactNode;
};

export function Shell({ signed, narrow, ...page }: Framed & {
  signed?: Signed;
  narrow?: boolean;          // sign-in and the claim page: a small centred column
}) {
  const { title } = page;
  // While Setup is open over this page the tab is named for Setup's screen, and for the page again once it closes.
  const behind = useIsBehind();
  React.useEffect(() => {
    if (!behind) document.title = title ? `${title} · Factory` : "Factory";
  }, [title, behind]);
  if (signed) return <Frame signed={signed} {...page} />;
  return (
    <div className="min-h-dvh bg-background">
      <header className="flex h-14 items-center justify-center gap-2 font-semibold">
        <Mark />
        Foreman
      </header>
      <main className={cn("mx-auto w-full px-4 pt-2 pb-6", narrow ? "max-w-sm" : "max-w-2xl")}>{page.children}</main>
    </div>
  );
}

const NOTIFICATIONS = ["notifications"] as const;
const OVERVIEW = ["overview"] as const;
const SETTINGS = ["settings"] as const;

/** The frame of a signed-in owner's page. */
function Frame({ homeOverview, brand, title, crumbs, heading = true, views, action, actions, form, signed, children }: Framed & { signed: Signed }) {
  const { path } = useLocation();
  const { groups, places } = navigation();
  const visible = (page: Place) => pageEnabled(signed.meta.modules, page.to);
  const signOut = useRequest();
  const [menu, setMenu] = React.useState(false);
  const wide = useMedia("(min-width: 768px)"); // the sidebar is shown, so the phone's menu is not
  React.useEffect(() => { if (wide) setMenu(false); }, [wide]);
  const [sheet, setSheet] = React.useState(false);
  const notLive = useNotLive();

  const notices = useLoaded(api.notifications, signed.onSignedOut, NOTIFICATIONS);
  // On the notifications page the list itself is what changes, so the count is read again when it is left or
  // entered, whether or not a hint says so.
  React.useEffect(() => { notices.reload(); }, [path]); // eslint-disable-line react-hooks/exhaustive-deps
  const unread = notices.data?.unread ?? 0;

  // The counts beside the pages come from the one answer Home is made of, kept fresh by the hints for it. If it
  // cannot be read, the pages are listed without them.
  const own = useLoaded(homeOverview ? null : api.overview, signed.onSignedOut, OVERVIEW);
  const overview = homeOverview ?? own;
  const counts = {
    needs: overview.data?.needs_you.filter((item) => ticketEnabled(signed.meta.modules, item.ticket_kind)).length ?? 0,
    working: overview.data?.working.filter((item) => ticketEnabled(signed.meta.modules, item.kind)).length ?? 0,
  };

  // Whether the queue is paused, for the bar and the outline. If the setting cannot be read, there is no bar.
  const settings = useLoaded(api.settings, signed.onSignedOut, SETTINGS);
  const paused = settings.data?.settings.paused === true;

  const onSignOut = () => signOut.run(async () => {
    await api.signOut().catch((e) => { if (!notSignedIn(e)) throw e; });
    signed.onSignedOut();
  });
  const path_ = crumbs ?? [{ label: title ?? "Foreman" }];
  useLoaded(readVersion, signed.onSignedOut, undefined, REFRESH_VERSION);
  const { version } = useVersion();
  const newer = Boolean(version?.newer);
  const build = versionLabel(signed.meta.version, version?.build);

  return (
    <div className="flex h-dvh flex-col bg-card md:h-auto md:min-h-dvh md:flex-row md:pr-[env(safe-area-inset-right)] md:pl-[env(safe-area-inset-left)]">
      {/* The sidebar. */}
      <header className="sticky top-0 hidden h-dvh w-55 shrink-0 flex-col border-r border-border bg-background md:flex">
        <div className="flex h-10 shrink-0 items-center gap-2 px-4 font-semibold">
          <Mark />
          Foreman
        </div>
        <nav aria-label="Pages" className="flex min-h-0 flex-1 flex-col overflow-y-auto px-2 pb-2">
          {groups.map((group) => (
            <div key={group.name} role="group" aria-label={group.name}>
              <p aria-hidden className="px-2 pt-3 pb-1 text-[0.6875rem] font-medium tracking-wider text-muted-foreground uppercase">
                {group.name}
              </p>
              {group.pages.filter(visible).map((page) => <SideLink key={page.to} page={page} path={path} counts={counts} />)}
            </div>
          ))}
          <div className="mt-auto pt-3"><SideLink page={SETUP} path={path} counts={counts} /></div>
        </nav>
        <div className="shrink-0 border-t border-border p-2">
          <div className="flex items-center gap-2 px-2 py-1 text-sm text-muted-foreground">
            <StatusDot tone={notLive ? "warning" : "success"} />
            <p role="status" className="min-w-0 flex-1">{notLive ? "Not live: checking every few seconds" : "Live"}</p>
            <VersionLink build={build} newer={newer} />
          </div>
          <div className="mt-1 flex items-center gap-1">
            <OwnerMenu owner={signed.owner} busy={signOut.busy} onSignOut={onSignOut} />
            <Bell unread={unread} path={path} />
          </div>
        </div>
      </header>

      {paused && <PausedOutline />}
      <div data-page-scroll className="flex min-h-0 min-w-0 flex-1 flex-col max-md:overflow-y-auto max-md:pr-[env(safe-area-inset-right)] max-md:pl-[env(safe-area-inset-left)]">
        {paused && <PausedBar signed={signed} onResumed={settings.reload} />}
        {signed.meta.dev && (
          <p role="note" className="border-b border-border bg-background px-4 py-1.5 text-xs text-muted-foreground">
            This factory is in development mode: a fake agent does the work, and repositories are kept on this server.
          </p>
        )}
        {/* The bar over the page. */}
        <div style={paused ? { top: PAUSED_BAR } : undefined} className="sticky top-0 z-30 flex h-12 shrink-0 items-center gap-2 border-b border-border bg-card px-4 sm:h-10">
          <MenuButton counts={counts} newer={newer} onOpen={() => setMenu(true)} />
          {brand && <span className="flex shrink-0 md:hidden"><Mark /></span>}
          <Path crumbs={path_} heading={heading} views={views} />
          <Jump modules={signed.meta.modules} places={places.filter(visible)} onSignedOut={signed.onSignedOut} className="hidden md:flex" />
          {action}
          {actions ? <PageStatus actions={actions} unread={unread} open={sheet} onOpen={setSheet} />
            : <Bell unread={unread} path={path} className="-mr-2 md:hidden" />}
        </div>
        {/* On a phone, said under the bar while the stream of hints has been down for a while. The line is always
            there, empty while the stream is up, so that a screen reader says it when it fills. */}
        <p role="status"
           className={cn("bg-background px-4 text-xs text-muted-foreground md:hidden", notLive && "border-b border-border py-1")}>
          {notLive && "Not live: checking every few seconds"}
        </p>
        {signOut.error && <div className="px-4 pt-3"><Alert variant="destructive">{signOut.error}</Alert></div>}
        <main className="min-w-0 flex-1 px-4 pt-4 pb-[calc(1rem+env(safe-area-inset-bottom))] md:pb-8">
          {form ? <div className="max-w-160">{children}</div> : children}
        </main>
      </div>

      {/* On a phone, every page is behind the menu button. A page pressed closes the panel, the page it is already on
          too, and the page behind keeps its place. */}
      <Dialog open={menu && !wide} onOpenChange={setMenu}>
        <DialogFrame aria-describedby={undefined}
                     className="inset-y-0 left-0 flex w-[min(20rem,calc(100vw-3.5rem))] flex-col border-r border-border bg-background pt-[env(safe-area-inset-top)] pb-[env(safe-area-inset-bottom)] pl-[env(safe-area-inset-left)] motion-safe:data-[state=open]:animate-slide-in md:hidden">
          <div className="flex h-12 shrink-0 items-center gap-2 pr-1 pl-4">
            <Mark />
            <DialogTitle className="min-w-0 flex-1 truncate text-base font-semibold">Foreman</DialogTitle>
            <DialogClose asChild>
              <Button variant="ghost" size="icon" className="size-11 text-muted-foreground" aria-label="Close menu">
                <XIcon className="size-5" aria-hidden />
              </Button>
            </DialogClose>
          </div>
          <nav aria-label="Pages" onClick={(e) => { if ((e.target as Element).closest("a")) setMenu(false); }}
               className="flex min-h-0 flex-1 flex-col overflow-y-auto px-2 pb-2">
            {groups.map((group) => (
              <div key={group.name} role="group" aria-label={group.name}>
                <p aria-hidden className="px-3 pt-3 pb-1 text-xs font-medium tracking-wider text-muted-foreground uppercase">
                  {group.name}
                </p>
                {group.pages.filter(visible).map((page) => <MenuLink key={page.to} page={page} path={path} counts={counts} />)}
              </div>
            ))}
            <div className="mt-2 border-t border-border pt-2"><MenuLink page={SETUP} path={path} counts={counts} /></div>
          </nav>
          <div className="shrink-0 border-t border-border px-2 pt-2 pb-2">
            <p className="truncate px-3 py-1 text-sm text-muted-foreground">{signed.owner.name}</p>
            <button type="button" disabled={signOut.busy} aria-busy={signOut.busy || undefined} className={sheetLine}
                    onClick={() => { setMenu(false); onSignOut(); }}>
              <LogOutIcon className="size-5 shrink-0 text-muted-foreground" aria-hidden />
              Sign out
            </button>
            <p className="flex items-center gap-2 px-3 py-1 text-xs text-muted-foreground">
              <StatusDot tone={notLive ? "warning" : "success"} />
              <span className="min-w-0 flex-1">{notLive ? "Not live: checking every few seconds" : "Live"}</span>
              <VersionLink build={build} newer={newer} onOpen={() => setMenu(false)} />
            </p>
          </div>
        </DialogFrame>
      </Dialog>
    </div>
  );
}

const ring = "outline-none focus-visible:ring-[3px] focus-visible:ring-ring/50";
const sheetLine = cn("flex min-h-12 w-full items-center gap-3 rounded-md px-3 text-left text-base",
  "hover:bg-accent disabled:opacity-50 aria-[current=page]:bg-secondary aria-[current=page]:font-medium", ring);

/** The running release and build share one shortcut to About, even before the first check. */
function VersionLink({ build, newer, onOpen }: { build: string; newer: boolean; onOpen?: () => void }) {
  const label = newer ? "Update available" : "About";
  return (
    <Link to={SETUP_ABOUT} onClickCapture={onOpen} title={label} aria-label={`${label}, running ${build}`}
          className={cn("flex min-h-11 shrink-0 items-center gap-1 rounded-sm font-mono text-xs hover:text-foreground md:min-h-6", ring)}>
      {build}
      {newer && <CircleArrowUpIcon aria-hidden className="size-4 text-info" />}
    </Link>
  );
}

/** The folded mark also serves as the favicon. Foreman is named alongside it. */
function Mark() {
  return <img src={foremanMark} alt="" width="20" height="20" className="shrink-0" />;
}

/** One page in the sidebar: its icon, its name, and its count while there is something to count. */
function SideLink({ page, path, counts }: { page: Page; path: string; counts: { needs: number; working: number } }) {
  const n = page.count ? counts[page.count] : 0;
  return (
    <Link to={page.to} aria-current={isAt(page, path) ? "page" : undefined}
          className={cn("flex h-7 items-center gap-2 rounded-md px-2 text-base text-muted-foreground hover:bg-accent hover:text-foreground",
            "aria-[current=page]:bg-secondary aria-[current=page]:font-medium aria-[current=page]:text-foreground", ring)}>
      <page.icon className="size-4 shrink-0" aria-hidden />
      <span className="min-w-0 truncate">{page.label}</span>
      {n > 0 && (
        <span className={cn("ml-auto shrink-0 text-xs", page.count === "needs" && "font-semibold text-warn")}>
          {n}<span className="sr-only"> {page.count === "needs" ? (n === 1 ? "needs you" : "need you") : "working"}</span>
        </span>
      )}
    </Link>
  );
}

/** On a phone, the button at the top left of every page's bar that opens the menu of pages. A dot on it says that
    something needs the owner (amber) or that an update is available (blue); the counts themselves are in the menu. */
function MenuButton({ counts, newer, onOpen }: { counts: { needs: number; working: number }; newer: boolean; onOpen: () => void }) {
  const says = [
    counts.needs > 0 && `${counts.needs} ${counts.needs === 1 ? "needs" : "need"} you`,
    newer && "update available",
  ].filter(Boolean).join(", ");
  return (
    <Button variant="ghost" size="icon" className="relative -ml-2.5 size-11 shrink-0 md:hidden" onClick={onOpen}
            aria-haspopup="dialog" aria-label={says ? `Menu, ${says}` : "Menu"}>
      <MenuIcon className="size-6" aria-hidden />
      {(counts.needs > 0 || newer) && (
        <StatusDot tone={counts.needs > 0 ? "warning" : "default"} className="absolute top-2 right-1.5 size-2.5 ring-2 ring-card" />
      )}
    </Button>
  );
}

/** One page in the phone's menu: its icon, its name, and its count while there is something to count. */
function MenuLink({ page, path, counts }: { page: Page; path: string; counts: { needs: number; working: number } }) {
  const n = page.count ? counts[page.count] : 0;
  return (
    <Link to={page.to} aria-current={isAt(page, path) ? "page" : undefined} className={sheetLine}>
      <page.icon className="size-5 shrink-0 text-muted-foreground" aria-hidden />
      <span className="min-w-0 flex-1 truncate">{page.label}</span>
      {n > 0 && (
        <span className={cn("flex h-5 min-w-5 shrink-0 items-center justify-center rounded-full px-1.5 text-xs leading-none font-semibold text-background",
          page.count === "needs" ? "bg-warn" : "bg-info")}>
          {n > 99 ? "99+" : n}<span className="sr-only"> {page.count === "needs" ? (n === 1 ? "needs you" : "need you") : "working"}</span>
        </span>
      )}
    </Link>
  );
}

/** The page's name in the bar, after the pages it is under. */
function Path({ crumbs, heading, views }: { crumbs: Crumb[]; heading: boolean; views?: React.ReactNode }) {
  const Name = heading ? "h1" : "p";
  return (
    <div className="flex min-w-0 flex-1 items-center gap-1.5 text-base">
      {crumbs.map((crumb, n) => {
        const last = n === crumbs.length - 1;
        return (
          <React.Fragment key={n}>
            {n > 0 && <ChevronRightIcon className="size-3.5 shrink-0 text-muted-foreground" aria-hidden />}
            {last ? <Name className="min-w-0 truncate font-semibold">{crumb.label}</Name>
              : crumb.to ? (
                <Link to={crumb.to} className={cn("shrink-0 rounded-sm text-muted-foreground hover:text-foreground", ring)}>
                  {crumb.label}
                </Link>
              ) : <span className="shrink-0 text-muted-foreground">{crumb.label}</span>}
          </React.Fragment>
        );
      })}
      {views}
    </div>
  );
}

/** The status and the three dots at the right of the bar, and the sheet they open: the page's actions in groups, then
    the notifications with how many are unread. A line that is pressed closes the sheet first, so that what it opens
    (a dialog, a place further down the page) is not behind it. */
function PageStatus({ actions, unread, open, onOpen }: {
  actions: PageActions; unread: number; open: boolean; onOpen: (open: boolean) => void;
}) {
  const { status } = actions;
  const choose = (item: SheetItem) => {
    if (!item.keepOpen) onOpen(false);
    // After the sheet has gone, so that a dialog it opens takes the focus and the page's clicks for itself.
    if (item.onSelect) setTimeout(item.onSelect, item.keepOpen ? 0 : 250);
  };
  return (
    <>
      <span className="flex h-7 shrink-0 items-center gap-1.5 rounded-full border border-border bg-background px-2.5 text-sm font-medium">
        <StatusDot tone={status.tone} hollow={status.hollow} />
        {status.label}
      </span>
      <Button variant="ghost" size="icon" className="relative -mr-2 shrink-0" onClick={() => onOpen(true)}
              aria-haspopup="dialog" aria-label={unread > 0 ? `${actions.title}, ${unread} unread notifications` : actions.title}>
        <EllipsisVerticalIcon className="size-6 sm:size-5" aria-hidden />
        {unread > 0 && <StatusDot tone="warning" className="absolute top-2 right-2 size-2.5 ring-2 ring-card" />}
      </Button>
      <Drawer open={open} onOpenChange={onOpen}>
        <DrawerContent aria-describedby={undefined}>
          <DrawerHeader className="pb-1"><DrawerTitle>{actions.title}</DrawerTitle></DrawerHeader>
          <div role="menu" aria-label={actions.title} className="overflow-y-auto px-2 pb-[calc(0.75rem+env(safe-area-inset-bottom))]">
            {actions.groups.map((group, n) => group.items.length > 0 && (
              <div key={n} role="group" aria-label={group.title} className={cn(n > 0 && "mt-2 border-t border-border pt-2")}>
                {group.title && <p aria-hidden className="px-3 pt-1 pb-1 text-xs font-medium tracking-wider text-muted-foreground uppercase">{group.title}</p>}
                {group.items.map((item) => <SheetLine key={item.label} item={item} onChoose={() => choose(item)} />)}
              </div>
            ))}
            <div role="group" className="mt-2 border-t border-border pt-2">
              <Link to="/notifications" role="menuitem" onClickCapture={() => onOpen(false)} className={sheetLine}>
                <BellIcon className={sheetIcon} aria-hidden />
                Notifications
                {unread > 0 && (
                  <span className="ml-auto flex h-5 min-w-5 items-center justify-center rounded-full bg-foreground px-1.5 text-xs font-semibold text-background">
                    {unread > 99 ? "99+" : unread}
                    <span className="sr-only"> unread</span>
                  </span>
                )}
              </Link>
            </div>
          </div>
        </DrawerContent>
      </Drawer>
    </>
  );
}

const sheetIcon = "size-6 shrink-0 text-muted-foreground";

function SheetLine({ item, onChoose }: { item: SheetItem; onChoose: () => void }) {
  const inside = (
    <>
      <item.icon className={cn(sheetIcon, item.destructive && "text-destructive")} aria-hidden />
      {item.label}
      {item.on && <CheckIcon className="ml-auto size-5 shrink-0 text-ok" aria-hidden />}
    </>
  );
  const className = cn(sheetLine, item.destructive && "text-destructive");
  if (item.href) {
    return <a role="menuitem" href={item.href} target="_blank" rel="noreferrer" onClickCapture={onChoose} className={className}>{inside}</a>;
  }
  if (item.to) return <Link to={item.to} role="menuitem" onClickCapture={onChoose} className={className}>{inside}</Link>;
  return (
    <button type="button" role={item.on === undefined ? "menuitem" : "menuitemcheckbox"} aria-checked={item.on}
            onClickCapture={onChoose} className={className}>
      {inside}
    </button>
  );
}

/** A small button to the notifications, with how many are unread. */
function Bell({ unread, path, className }: { unread: number; path: string; className?: string }) {
  return (
    <Button asChild variant="ghost" size="icon" className={cn("relative shrink-0", className)}>
      <Link to="/notifications" aria-label={unread > 0 ? `Notifications, ${unread} unread` : "Notifications"}
            aria-current={path === "/notifications" ? "page" : undefined}>
        <BellIcon className="size-5 sm:size-4" aria-hidden />
        {unread > 0 && (
          <span aria-hidden
                className="absolute top-1 right-0.5 flex h-4 min-w-4 items-center justify-center rounded-full bg-foreground px-1 text-[0.625rem] leading-none font-semibold text-background sm:-top-1 sm:-right-1">
            {unread > 99 ? "99+" : unread}
          </span>
        )}
      </Link>
    </Button>
  );
}

/** The owner's own menu, at the foot of the sidebar: their initial and their name. It holds Sign out. */
function OwnerMenu({ owner, busy, onSignOut }: { owner: Owner; busy: boolean; onSignOut: () => void }) {
  const initial = owner.name.trim().charAt(0).toUpperCase() || "?";
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button variant="ghost" className="min-w-0 flex-1 justify-start gap-2 px-2 font-normal" busy={busy}
                aria-label={`Menu for ${owner.name}`}>
          <span aria-hidden className="flex size-5 shrink-0 items-center justify-center rounded-full bg-secondary text-xs font-semibold">
            {initial}
          </span>
          <span className="min-w-0 flex-1 truncate text-left text-base">{owner.name}</span>
          <ChevronsUpDownIcon className="text-muted-foreground" aria-hidden />
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="start" side="top" className="w-48">
        <DropdownMenuLabel className="truncate font-normal text-muted-foreground">{owner.name}</DropdownMenuLabel>
        <DropdownMenuSeparator />
        <DropdownMenuItem onSelect={onSignOut}>
          <LogOutIcon aria-hidden />
          Sign out
        </DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}
