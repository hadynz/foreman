/* Settings opens over the current page. The same grouped menu is the first screen on phones and
   the left column on wider screens. Existing /setup links still open individual settings. */
import * as React from "react";
import { ChevronLeftIcon, ChevronRightIcon, ChevronsUpDownIcon, SunIcon, PlusIcon, XIcon } from "lucide-react";
import { api, notSignedIn, type Settings } from "../lib/api";
import { pageEnabled } from "../lib/modules";
import { leave, Link, navigate, useLocation } from "../lib/router";
import { THEMES, type Theme } from "../lib/theme";
import { useTheme } from "../lib/use-theme";
import { useLoaded } from "../lib/use-loaded";
import { useMedia } from "../lib/use-media";
import { useRequest } from "../lib/use-request";
import { cn } from "../lib/utils";
import { readVersion, useVersion } from "../lib/version";
import { ConfirmationSlot } from "./confirmation";
import { coded } from "./code";
import { Confirm } from "./confirm";
import { setupGroups, setupPages, type SetupPage, setupPageAt, type SetupCount, type SetupName } from "./setup-pages";
import { asOwner, type Signed } from "./shell";
import { Alert } from "./ui/alert";
import { Button } from "./ui/button";
import { RowButton } from "./ui/row-button";
import { Dialog, DialogClose, DialogFrame, DialogTitle } from "./ui/dialog";
import { CountPill, StatusDot } from "./ui/list";
import {
  ResponsiveDialog, ResponsiveDialogBody, ResponsiveDialogContent, ResponsiveDialogDescription, ResponsiveDialogFooter,
  ResponsiveDialogHeader, ResponsiveDialogTitle,
} from "./ui/responsive-dialog";

const BESIDE = "(min-width: 768px)"; // Tailwind's `md`: from here the menu is a column beside the screen

const PROJECTS = ["projects"] as const;
const ACCOUNTS = ["accounts"] as const;
const MACHINES = ["machines"] as const;
const COUNTED: Record<SetupCount, string> = {
  projects: "projects", accounts: "accounts", machines: "connected machines",
};
/* The counts as last read, so that the menu does not start from nothing every time Settings opens. */
const lastCounts: Partial<Record<SetupCount, number>> = {};

/** How many projects, accounts and connected machines there are, kept fresh by the hints for each. */
function useCounts(signed: Signed) {
  const projects = useLoaded(api.projects, signed.onSignedOut, PROJECTS);
  const accounts = useLoaded(api.accounts, signed.onSignedOut, ACCOUNTS);
  const machines = useLoaded(signed.meta.modules.machines ? api.machines : null, signed.onSignedOut, MACHINES);
  const read: Record<SetupCount, number | undefined> = {
    projects: projects.data?.projects.length, accounts: accounts.data?.accounts.length,
    machines: machines.data?.machines.length,
  };
  React.useEffect(() => {
    for (const name of Object.keys(read) as SetupCount[]) if (read[name] !== undefined) lastCounts[name] = read[name];
  });
  return (name: SetupCount) => read[name] ?? lastCounts[name];
}

/** Whether a newer version of the factory is available, read when Settings opens. Nothing is said if it cannot be
    read. */
function useNewer(signed: Signed) {
  useLoaded(readVersion, signed.onSignedOut);
  return Boolean(useVersion().version?.newer);
}

/** What had the focus when something opened, to give it back when that closes: a dialog opened by a button that is
    not its own trigger does not know where the focus came from. Returns what to do as the dialog closes. */
function useOpener(open: boolean) {
  const opener = React.useRef<HTMLElement | null>(null);
  const was = React.useRef(false);
  if (open && !was.current) {
    const had = document.activeElement;
    opener.current = had instanceof HTMLElement && had !== document.body ? had : null;
  }
  was.current = open;
  return (e: Event) => {
    if (!opener.current?.isConnected) return;
    e.preventDefault();
    opener.current.focus();
  };
}

// During the first frame of a nested form, the parent can still own the Escape listener.
// Forward that dismissal to the innermost open form, respecting its busy state.
type CloseForm = () => void;
const ChildForm = React.createContext<React.RefObject<CloseForm | null> | null>(null);

export function useFormStack(open: boolean, close: CloseForm) {
  const parent = React.use(ChildForm);
  const child = React.useRef<CloseForm | null>(null);
  const dismiss = () => {
    if (child.current) child.current();
    else close();
  };
  React.useLayoutEffect(() => {
    if (!parent || !open) return;
    parent.current = dismiss;
    return () => { parent.current = null; };
  });
  return { child, dismiss };
}

const ring = "outline-none focus-visible:ring-[3px] focus-visible:ring-ring/50";

/* `current`: the address of the screen that is open, as the menu has it. */
type Menu = {
  signed: Signed; current: string | undefined;
  count: (name: SetupCount) => number | undefined; newer: boolean;
};

export function SetupDialog({ path, signed, children }: { path: string; signed: Signed; children: React.ReactNode }) {
  const beside = useMedia(BESIDE);
  const index = path === "/setup";
  const screen = pageEnabled(signed.meta.modules, path) ? setupPageAt(path) : undefined;
  const menu: Menu = {
    signed, current: index && beside ? "/setup/general" : screen?.to, count: useCounts(signed), newer: useNewer(signed),
  };
  const name = screen?.label ?? "Settings";
  const giveBack = useOpener(true);
  const { child, dismiss } = useFormStack(true, leave);
  React.useEffect(() => {
    document.title = `${name} · Foreman`;
  }, [name]);
  const circle = "flex size-11 shrink-0 items-center justify-center rounded-full border border-border bg-card shadow-sm hover:bg-accent sm:size-11 md:size-8";
  const close = (
    <DialogClose asChild>
      <Button variant="ghost" size="icon" className={circle} aria-label="Close Settings">
        <XIcon className="size-5" aria-hidden />
      </Button>
    </DialogClose>
  );
  return (
    <Dialog open onOpenChange={(open) => { if (!open) dismiss(); }}>
      <DialogFrame aria-describedby={undefined} onCloseAutoFocus={giveBack}
                   className={cn(
                     "inset-x-0 top-[max(1.5rem,env(safe-area-inset-top))] bottom-0 flex flex-col overflow-hidden rounded-t-[1.75rem]",
                     "pr-[env(safe-area-inset-right)] pl-[env(safe-area-inset-left)] shadow-xl",
                     index && "max-md:bg-background",
                     "md:inset-auto md:top-1/2 md:left-1/2 md:h-[min(46rem,calc(100dvh-4rem))] md:w-[min(64rem,calc(100vw-4rem))]",
                     "md:-translate-x-1/2 md:-translate-y-1/2 md:flex-row md:rounded-2xl md:border md:border-border md:p-0")}>
        <DialogTitle className="sr-only">Settings</DialogTitle>
        {beside ? <div className="absolute top-2 right-2 z-10">{close}</div> : (
          <div className="grid shrink-0 font-menu grid-cols-[auto_1fr_auto] items-center bg-background px-4 pt-4 pb-2">
            {index ? <span className="size-11" /> : (
              <Link to="/setup" className={cn(circle, ring)} aria-label="Back to Settings">
                <ChevronLeftIcon className="size-5" aria-hidden />
              </Link>
            )}
            <p aria-hidden className="truncate text-center text-xl font-bold tracking-tight">{name}</p>
            {close}
          </div>
        )}
        <div className={cn("min-h-0 overflow-y-auto overscroll-contain px-4 pt-2 font-menu pb-[max(1.5rem,env(safe-area-inset-bottom))]",
                           "md:w-60 md:shrink-0 md:border-r md:border-border md:bg-background md:px-3 md:pt-4 md:pb-5",
                           !index && "max-md:hidden")}>
          <p aria-hidden className="mb-4 ml-2 hidden text-xl font-bold tracking-tight md:block">Settings</p>
          <SetupMenu {...menu} />
        </div>
        {(beside || !index) && (
          <div className="relative flex min-h-0 min-w-0 flex-1 flex-col">
            <div key={path}
                 className="min-h-0 flex-1 overflow-y-auto overscroll-contain px-4 pt-4 pb-[max(1.5rem,env(safe-area-inset-bottom))] md:px-6 md:pt-5 md:pb-6">
              <ConfirmationSlot className="mb-3" />
              <ChildForm value={child}>{children}</ChildForm>
            </div>
          </div>
        )}
      </DialogFrame>
    </Dialog>
  );
}

const menuRow = cn("relative flex min-h-13 items-center gap-3.5 px-4 text-base hover:bg-accent md:min-h-10 md:gap-2.5 md:px-3",
  "after:absolute after:right-0 after:bottom-0 after:left-13 after:border-b after:border-border last:after:hidden md:after:left-10",
  "aria-[current=page]:bg-action/10 aria-[current=page]:font-semibold aria-[current=page]:text-action", ring);

function Appearance() {
  const [theme, setTheme] = useTheme();
  return (
    <label className={cn(menuRow, "cursor-pointer")}>
      <SunIcon className="size-5.5 md:size-4.5" aria-hidden />
      Appearance
      <select value={theme} onChange={(event) => setTheme(event.target.value as Theme)}
              className="ml-auto cursor-pointer appearance-none bg-transparent py-3 pr-5 text-right text-muted-foreground md:py-2">
        {THEMES.map(({ value, label }) => <option key={value} value={value}>{label}</option>)}
      </select>
      <ChevronsUpDownIcon aria-hidden className="pointer-events-none absolute right-4 size-4 text-muted-foreground md:right-3" />
    </label>
  );
}

function SetupMenu({ signed, current, count, newer }: Menu) {
  const signOut = useRequest();
  const onSignOut = () => signOut.run(async () => {
    await api.signOut().catch((e) => { if (!notSignedIn(e)) throw e; });
    signed.onSignedOut();
  });
  return (
    <nav aria-label="Settings" className="space-y-5">
      <div className="flex items-center gap-3 rounded-3xl bg-card px-4 py-3 md:gap-2 md:rounded-xl md:p-2.5">
        <span aria-hidden className="grid size-11 shrink-0 place-items-center rounded-full bg-action/10 text-lg font-semibold text-action md:size-8">
          {signed.owner.name.trim().charAt(0).toUpperCase() || "?"}
        </span>
        <div className="min-w-0 flex-1">
          <p className="truncate font-semibold">{signed.owner.name}</p>
          <p className="text-sm text-muted-foreground">Owner</p>
        </div>
        <Button variant="ghost" busy={signOut.busy} onClick={onSignOut} className="px-1 text-muted-foreground sm:px-1">Sign out</Button>
      </div>
      {signOut.error && <Alert variant="destructive">{signOut.error}</Alert>}
      {setupGroups().map((group) => (
        <div key={group.name} role="group" aria-label={group.name}>
          <p aria-hidden className="mb-1.5 px-4 text-sm font-semibold text-muted-foreground md:px-3">{group.name}</p>
          <div className="overflow-hidden rounded-3xl bg-card md:rounded-xl">
            {group.name === "Preferences" && <Appearance />}
            {group.pages.filter((page) => pageEnabled(signed.meta.modules, page.to)).map((page: SetupPage) => {
              const n = page.count ? count(page.count) : undefined;
              return (
                <Link key={page.to} to={page.to} aria-current={page.to === current ? "page" : undefined} className={menuRow}>
                  <page.icon className="size-5.5 shrink-0 md:size-4.5" aria-hidden />
                  <span className="min-w-0 flex-1">{page.label}</span>
                  {page.mark === "newer" && newer && <StatusDot tone="default" label="A newer version is available" />}
                  {n !== undefined && page.count && (
                    <span className="shrink-0 font-normal text-muted-foreground">
                      {n}<span className="sr-only"> {COUNTED[page.count]}</span>
                    </span>
                  )}
                  <ChevronRightIcon className="size-4 shrink-0 text-muted-foreground" aria-hidden />
                </Link>
              );
            })}
          </div>
        </div>
      ))}
    </nav>
  );
}

/** A module dialog already supplies its own title. Keep the page's actions and settings. */
export const EmbeddedSetup = React.createContext(false);

/** One screen of Setup: its name as a large title, with how many it lists (`count`, of what) and its one main button
    (`action`) beside it, a line saying what the screen is for, and the screen's own parts one under another.
    `title`: this is a screen under `page`, such as one project's. Its own name is the title, and a link over it
    leads back to `page`. */
export function Setup({ page, title, lead, action, count, of, children }: {
  page: SetupName; title?: string; lead?: React.ReactNode; action?: React.ReactNode; count?: number; of?: string;
  children: React.ReactNode;
}) {
  if (React.use(EmbeddedSetup)) {
    return (
      <div className="space-y-4">
        {lead && <p className="text-sm text-muted-foreground">{coded(lead)}</p>}
        {action}
        {children}
      </div>
    );
  }
  const back = title === undefined ? undefined : setupPages().find((screen) => screen.label === page);
  // On a phone the header at the top already names this screen, so the page does not say it again: it starts
  // with what the screen is for, then its main button. The title stays for a screen reader. A screen under another
  // (one project) or a module's own screen, which the menu names differently, keeps its title.
  const { path } = useLocation();
  const named = title === undefined && setupPageAt(path)?.label === page;
  return (
    <div className="space-y-5">
      <header className={cn(named && "max-md:flex max-md:flex-col")}>
        {back && (
          <Link to={back.to}
                className={cn("-ml-1 inline-flex h-11 items-center gap-0.5 rounded-sm pr-1 text-sm text-muted-foreground hover:text-foreground sm:h-7", ring)}>
            <ChevronLeftIcon className="size-4 shrink-0" aria-hidden />
            {page}
          </Link>
        )}
        {/* Clear of the close button at the top right, from the width where it sits there. */}
        <div className={cn("flex min-h-11 flex-wrap items-center gap-x-3 gap-y-2 sm:min-h-8 md:pr-10",
          named && "max-md:min-h-0", named && lead && action && "max-md:mt-3")}>
          <h1 className={cn("min-w-0 text-2xl font-semibold tracking-tight break-words sm:text-xl", named && "max-md:sr-only")}>
            {title ?? page}
          </h1>
          {count !== undefined && <CountPill of={of} className={cn(named && "max-md:sr-only")}>{count}</CountPill>}
          {action}
        </div>
        {lead && (
          <p className={cn("mt-1.5 max-w-160 text-sm text-muted-foreground", named && "max-md:order-first max-md:mt-0")}>
            {coded(lead)}
          </p>
        )}
      </header>
      {children}
    </div>
  );
}

/** A screen's main button, for its title row: the one that opens the form that adds something. */
export function AddButton({ children, ...props }: Omit<React.ComponentProps<typeof Button>, "variant" | "size">) {
  return (
    <Button {...props}>
      <PlusIcon aria-hidden />
      {children}
    </Button>
  );
}

/** What saves a setting of the factory from a row: only the keys that change are sent, and the page reads again. */
export const settingSaver = (signed: Signed, onSaved: () => void) => (changes: Partial<Settings>) =>
  asOwner(signed, async () => {
    await api.saveSettings(changes);
    onSaved();
  });

/** The line under a page's settings saying that there is no button to press. `typed`: the page has a field to type
    in, which saves when it is left. */
export function SavesItself({ typed }: { typed?: boolean }) {
  return (
    <p className="max-w-160 text-sm text-muted-foreground">
      Each row saves when you change it.{typed && " A number saves when you leave its field or press Enter."}
    </p>
  );
}

/** Whether a page's form is open, and a way to open and close it. The form opens by itself when the address asks
    for it, which is how a link on another page leads straight to it: with `?add`, or with the name the form's part
    of the page had before it was a dialog (`#add-machine`). The address then loses the word. */
export function useAdding(): [boolean, (open: boolean) => void] {
  const { path, search } = useLocation();
  const asked = search.has("add") || location.hash.startsWith("#add-");
  const [open, setOpen] = React.useState(asked);
  React.useEffect(() => {
    if (!asked) return;
    setOpen(true);
    const rest = new URLSearchParams(search);
    rest.delete("add");
    const query = rest.toString();
    navigate(query ? `${path}?${query}` : path, true);
  }, [asked, path, search]);
  return [open, setOpen];
}

const Hold = React.createContext<(held: boolean) => void>(() => {});

/** A form over Setup: a dialog over Setup's own, or a sheet on a phone. It is the top one while it is open, so
    Escape and a press outside close it alone, the focus stays inside it, and nothing of Setup under it can be
    pressed. When it closes, the focus goes back to the button that opened it. What is inside is made when it opens,
    so every opening starts empty. It cannot be closed while a request of its form is on its way (`useHoldOpen`), so
    that the Engine's answer is never missed. `wide`: the form holds something wide, such as a snippet to copy. */
export function FormDialog({ open, onOpenChange, title, description, wide, children }: {
  open: boolean; onOpenChange: (open: boolean) => void; title: string; description?: React.ReactNode; wide?: boolean;
  children: React.ReactNode;
}) {
  const [held, setHeld] = React.useState(false);
  const giveBack = useOpener(open);
  const { child, dismiss } = useFormStack(open, () => { if (!held) onOpenChange(false); });
  return (
    <Hold value={setHeld}>
      <ResponsiveDialog open={open} onOpenChange={(next) => next ? onOpenChange(true) : dismiss()}>
        <ResponsiveDialogContent className={cn("sm:p-0", wide ? "sm:max-w-3xl" : "sm:max-w-xl")} onCloseAutoFocus={giveBack}
                                 {...(description ? {} : { "aria-describedby": undefined })}>
          <ResponsiveDialogHeader>
            <ResponsiveDialogTitle>{title}</ResponsiveDialogTitle>
            {description && <ResponsiveDialogDescription>{description}</ResponsiveDialogDescription>}
          </ResponsiveDialogHeader>
          <ChildForm value={child}>{children}</ChildForm>
        </ResponsiveDialogContent>
      </ResponsiveDialog>
    </Hold>
  );
}

/** Keep the dialog this is in open while `busy`. */
function useHoldOpen(busy: boolean) {
  const hold = React.use(Hold);
  React.useEffect(() => {
    hold(busy);
    return () => hold(false);
  }, [hold, busy]);
}

/** The inside of a `FormDialog`: the fields, which scroll when they are many, and under them Cancel and the form's
    own button. `submit` is that button's words and `submitting` its words while `busy`. `cannot`: there is nothing
    to send yet. `holding`: something else in the form has a request on its way, so the form stays open and its
    button waits. With no `submit`, there is only a button to close. */
export function DialogForm({ onSubmit, busy = false, holding = false, submit, submitting, cannot, onClose, children }: {
  onSubmit?: () => void; busy?: boolean; holding?: boolean; submit?: string; submitting?: string; cannot?: boolean;
  onClose: () => void; children: React.ReactNode;
}) {
  useHoldOpen(busy || holding);
  return (
    <form className="flex min-h-0 flex-1 flex-col"
          onSubmit={(e) => {
            e.preventDefault();
            e.stopPropagation(); // a dialog is made at the end of the page, but its events rise through what opened it
            onSubmit?.();
          }}>
      <ResponsiveDialogBody className="space-y-4">{children}</ResponsiveDialogBody>
      <ResponsiveDialogFooter className="pb-[max(1rem,env(safe-area-inset-bottom))] sm:pb-4">
        <Button variant="outline" size="lg" disabled={busy || holding} onClick={onClose}>{submit ? "Cancel" : "Close"}</Button>
        {submit && (
          <Button type="submit" size="lg" busy={busy} disabled={cannot || holding}>
            {busy ? submitting ?? submit : submit}
          </Button>
        )}
      </ResponsiveDialogFooter>
    </form>
  );
}

/** Remove, asked twice: the button asks, and only "Yes, remove" does it. `what` is the thing's name. `request` is the
    caller's, so it can show the Engine's refusal where it fits. */
export function Remove({ what, request, onRemove, disabled, description, done }: {
  description?: string; done?: string;
  what: string; request: ReturnType<typeof useRequest>; onRemove: () => Promise<void>; disabled?: boolean;
}) {
  return (
    <Confirm trigger={<RowButton action="remove" label={"Remove " + what} disabled={disabled} busy={request.busy} />}
             title={`Remove ${what}?`} yes="Yes, remove" yesBusy="Removing…" no="Keep"
             request={request} onConfirm={onRemove} description={description} done={done} />
  );
}
