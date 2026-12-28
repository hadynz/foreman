/* Setup: what the factory works on, what it works with, and the factory's own settings. It opens over the page the
   owner is on, which stays dimmed behind it, as one large dialog: its menu at the left, under group headings, and the
   chosen screen at the right. On a phone it fills the screen, and the menu is a dropdown at the top. It closes with
   its close button, with Escape, and with a press on the dimmed page, and then the page behind is as it was left.
   Each screen keeps its own address (`/setup/projects`), so a link leads straight to one. A screen may have
   screens of its own under it, such as one project's (`/setup/projects/3`), which the menu shows as that screen.

   A screen of Setup is a large title with the screen's own main button beside it, then lists and rows of settings
   (`setting-row`). A form that adds or changes a whole thing opens over Setup, in a dialog of its own (a sheet on a
   phone), and keeps a button of its own. While it is open, Escape and a press outside close the form alone. */
import * as React from "react";
import { ChevronDownIcon, ChevronLeftIcon, PlusIcon, XIcon } from "lucide-react";
import { api, type Settings } from "../lib/api";
import { pageEnabled } from "../lib/modules";
import { leave, Link, navigate, useLocation } from "../lib/router";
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
import { Button } from "./ui/button";
import { RowButton } from "./ui/row-button";
import { Dialog, DialogClose, DialogFrame, DialogTitle } from "./ui/dialog";
import {
  DropdownMenu, DropdownMenuContent, DropdownMenuGroup, DropdownMenuItem, DropdownMenuLabel, DropdownMenuTrigger,
} from "./ui/dropdown-menu";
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
/* The counts as last read, so that the menu does not start from nothing every time Setup opens. */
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

/** Whether a newer version of the factory is available, read when Setup opens. Nothing is said if it cannot be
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
  modules: Signed["meta"]["modules"]; current: string | undefined;
  count: (name: SetupCount) => number | undefined; newer: boolean;
};

/** The dialog Setup is: the menu, and the screen at this address (`children`). */
export function SetupDialog({ path, signed, children }: { path: string; signed: Signed; children: React.ReactNode }) {
  const beside = useMedia(BESIDE);
  const screen = pageEnabled(signed.meta.modules, path) ? setupPageAt(path) : undefined;
  const menu: Menu = { modules: signed.meta.modules, current: screen?.to, count: useCounts(signed), newer: useNewer(signed) };
  const name = screen?.label ?? "Setup";
  const giveBack = useOpener(true);
  const { child, dismiss } = useFormStack(true, leave);
  React.useEffect(() => {
    document.title = `${name} · Foreman`;
  }, [name]);
  const close = (
    <DialogClose asChild>
      <Button variant="ghost" size="icon" className="shrink-0 text-muted-foreground" aria-label="Close Setup">
        <XIcon aria-hidden />
      </Button>
    </DialogClose>
  );
  return (
    <Dialog open onOpenChange={(open) => { if (!open) dismiss(); }}>
      <DialogFrame aria-describedby={undefined} onCloseAutoFocus={giveBack}
                   className={cn(
                     // A phone: the whole screen, clear of its notch and its home indicator.
                     "inset-0 flex flex-col pt-[env(safe-area-inset-top)] pr-[env(safe-area-inset-right)] pl-[env(safe-area-inset-left)]",
                     // Wider: a large box in the middle, the same size whichever screen it shows.
                     "md:inset-auto md:top-1/2 md:left-1/2 md:h-[min(46rem,calc(100dvh-4rem))] md:w-[min(64rem,calc(100vw-4rem))]",
                     "md:-translate-x-1/2 md:-translate-y-1/2 md:flex-row md:overflow-hidden md:rounded-lg md:border md:border-border md:p-0 md:shadow-lg")}>
        <DialogTitle className="sr-only">Setup</DialogTitle>
        {beside ? (
          <div className="flex w-52 shrink-0 flex-col overflow-y-auto border-r border-border bg-background p-2">
            <p aria-hidden className="px-2 pt-1.5 pb-3 text-base font-semibold">Setup</p>
            <SetupMenu {...menu} />
          </div>
        ) : (
          <div className="flex h-12 shrink-0 items-center gap-1 border-b border-border bg-background px-2">
            <SetupDropdown {...menu} />
            <span className="flex-1" />
            {close}
          </div>
        )}
        <div className="relative flex min-h-0 min-w-0 flex-1 flex-col">
          {beside && <div className="absolute top-2 right-2 z-10">{close}</div>}
          {/* A new screen starts at its top. */}
          <div key={path}
               className="min-h-0 flex-1 overflow-y-auto overscroll-contain px-4 pt-4 pb-[calc(1.5rem+env(safe-area-inset-bottom))] md:px-6 md:pt-5 md:pb-6">
            <ConfirmationSlot className="mb-3" />
            <ChildForm value={child}>{children}</ChildForm>
          </div>
        </div>
      </DialogFrame>
    </Dialog>
  );
}

/** One screen's line in either menu: its icon, its name, a dot on About while a newer version is available, and a
    count where there is something to count. */
function MenuLine({ page, count, newer }: { page: SetupPage } & Pick<Menu, "count" | "newer">) {
  const n = page.count ? count(page.count) : undefined;
  return (
    <>
      <page.icon className="size-4 shrink-0" aria-hidden />
      <span className="min-w-0 flex-1 truncate">{page.label}</span>
      {page.mark === "newer" && newer && <StatusDot tone="default" label="A newer version is available" />}
      {n !== undefined && page.count && (
        <span className="shrink-0 text-xs font-normal text-muted-foreground">
          {n}<span className="sr-only"> {COUNTED[page.count]}</span>
        </span>
      )}
    </>
  );
}

/** The menu as a column: every screen of Setup under its heading. The screen that is open has a highlighted
    background and no outline. */
function SetupMenu({ modules, current, count, newer }: Menu) {
  return (
    <nav aria-label="Setup" className="space-y-5">
      {setupGroups().map((group) => (
        <div key={group.name} role="group" aria-label={group.name}>
          <p aria-hidden className="px-2 pb-1 text-xs text-muted-foreground">{group.name}</p>
          <div className="space-y-0.5">
            {group.pages.filter((page) => pageEnabled(modules, page.to)).map((page) => (
              <Link key={page.to} to={page.to} aria-current={page.to === current ? "page" : undefined}
                    className={cn("flex h-8 items-center gap-2 rounded-md px-2 text-base text-muted-foreground hover:bg-accent hover:text-foreground",
                      "aria-[current=page]:bg-secondary aria-[current=page]:font-medium aria-[current=page]:text-foreground", ring)}>
                <MenuLine page={page} count={count} newer={newer} />
              </Link>
            ))}
          </div>
        </div>
      ))}
    </nav>
  );
}

/** The menu on a phone, where there is no room for a column: a button that names the open screen, and the same
    screens under the same headings in the list it opens. */
function SetupDropdown({ modules, current, count, newer }: Menu) {
  const screen = setupPages().find((page) => page.to === current);
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button variant="ghost" className="min-w-0 justify-start gap-2 px-2 text-base font-semibold">
          {screen && <screen.icon className="text-muted-foreground" aria-hidden />}
          <span className="min-w-0 truncate"><span className="sr-only">Setup: </span>{screen?.label ?? "Setup"}</span>
          <ChevronDownIcon className="text-muted-foreground" aria-hidden />
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="start" className="w-64">
        {setupGroups().map((group, g) => (
          <DropdownMenuGroup key={group.name}>
            <DropdownMenuLabel className={cn("text-xs font-normal text-muted-foreground", g > 0 && "mt-2")}>
              {group.name}
            </DropdownMenuLabel>
            {group.pages.filter((page) => pageEnabled(modules, page.to)).map((page) => (
              <DropdownMenuItem key={page.to} aria-current={page.to === current ? "page" : undefined}
                                className={cn("text-base", page.to === current && "bg-secondary font-medium")}
                                onSelect={() => navigate(page.to)}>
                <MenuLine page={page} count={count} newer={newer} />
              </DropdownMenuItem>
            ))}
          </DropdownMenuGroup>
        ))}
      </DropdownMenuContent>
    </DropdownMenu>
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
  // On a phone the menu's button at the top already names this screen, so the page does not say it again: it starts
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
      <ResponsiveDialogFooter className="pb-[calc(1rem+env(safe-area-inset-bottom))] sm:pb-4">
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
export function Remove({ what, request, onRemove, disabled }: {
  what: string; request: ReturnType<typeof useRequest>; onRemove: () => Promise<void>; disabled?: boolean;
}) {
  return (
    <Confirm trigger={<RowButton action="remove" label={"Remove " + what} disabled={disabled} busy={request.busy} />}
             title={`Remove ${what}?`} yes="Yes, remove" yesBusy="Removing…" no="Keep"
             request={request} onConfirm={onRemove} />
  );
}
