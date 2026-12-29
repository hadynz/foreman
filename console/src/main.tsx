import * as React from "react";
import { createRoot } from "react-dom/client";
import "./index.css";
import "./lib/theme"; // puts the owner's choice of Light or Dark on the page before anything is drawn
import { DraftProvider } from "./bench/drafts";
import { ConfirmationProvider } from "./components/confirmation";
import { api, notSignedIn, type Meta, type Owner } from "./lib/api";
import * as live from "./lib/live";
import { available, installed, pageEnabled } from "./lib/modules";
import { At, behind, Link, match, navigate, opensOver, placeOf, useLocation } from "./lib/router";
import { Shell, type Signed } from "./components/shell";
import { Alert } from "./components/ui/alert";
import { Button } from "./components/ui/button";
import { SetupDialog } from "./components/setup";
import { INTEGRATIONS, SETUP_PROJECTS, SETUP_PROVIDERS, SETUP_ABOUT, SETUP_ROUTING, TOKENS } from "./components/setup-pages";
import { Agents } from "./pages/agents";
import { ModelRouting } from "./pages/model-routing";
import { Providers } from "./pages/accounts";
import { Velocity } from "./pages/velocity";
import { Activity } from "./pages/activity";
import { AfterMergePage } from "./pages/after-merge";
import { Claim } from "./pages/claim";
import { Integrations } from "./pages/integrations";
import { About } from "./pages/about";
import { General } from "./pages/general";
import { History } from "./pages/history";
import { Limits } from "./pages/limits";
import { ByStage, Home } from "./pages/home";
import { ModuleOff, Modules } from "./pages/modules";
import { NewTicket } from "./pages/new-ticket";
import { Projects, ProjectScreen } from "./pages/projects";
import { PublicAddressPage } from "./pages/public-address";
import { RoutingReport } from "./pages/routing-report";
import { SignIn } from "./pages/sign-in";
import { Storage } from "./pages/storage";
import { TicketPage } from "./pages/ticket";
import { Tickets } from "./pages/tickets";

/* Who is looking at the Console. The page shown follows from this, never from the address alone. */
type Visitor =
  | { state: "loading" }
  | { state: "failed"; message: string }
  | { state: "unclaimed" }                      // the install has no owner yet
  | { state: "signed-out"; notice?: string }
  | { state: "signed-in"; owner: Owner; meta: Meta };

/** A signed-in owner, with what the Engine says about itself: every page of theirs needs it. */
const signedInAs = async (owner: Owner): Promise<Visitor> => ({ state: "signed-in", owner, meta: await api.meta() });

async function findVisitor(): Promise<Visitor> {
  if (!(await api.setup()).claimed) return { state: "unclaimed" };
  return signedInAs((await api.me()).owner);
}

async function settle(finding: Promise<Visitor>): Promise<Visitor> {
  try {
    return await finding;
  } catch (e) {
    if (notSignedIn(e)) return { state: "signed-out" };
    return { state: "failed", message: e instanceof Error ? e.message : String(e) };
  }
}

const ENTRY = ["/claim", "/sign-in"]; // pages for someone who is not signed in

/* Addresses that now lead somewhere else, for a link kept from before. What follows the "?" goes along, so an
   address that says how something went still says it. The Settings page became four (General, Limits, Notifications
   and History), and its address leads to the first. Updates became About. The list of notifications was dropped, and its address leads Home.
   What the factory works on was called an app before it was a project, and what ran after a merge was listed under
   Deployments. */
const MOVED: Record<string, string | undefined> = {
  "/apps": "/setup/projects",
  "/setup/apps": "/setup/projects",
  "/setup/event-addresses": INTEGRATIONS,
  "/setup/tokens": TOKENS,
  "/setup/accounts": SETUP_PROVIDERS,
  "/deployments": "/after-merge",
  "/connections": "/setup/connections",
  "/setup/settings": "/setup/general",
  "/setup/updates": SETUP_ABOUT,
  "/notifications": "/", // the list of notifications was dropped
};

/* What a link kept from before may name after its "?", and what that is called now. */
const RENAMED: Record<string, string | undefined> = { app_id: "project_id" };

/** What follows the "?" of an address that moved, as the address it leads to reads it. */
function carried(search: URLSearchParams) {
  const query = new URLSearchParams();
  for (const [name, value] of search) query.append(RENAMED[name] ?? name, value);
  return query.toString();
}

/** The screen of Setup at this address. Setup's addresses open over a page, and are no page themselves. */
function screen(path: string, signed: Signed) {
  if (!pageEnabled(signed.meta.modules, path)) return <ModuleOff />;
  for (const { setup } of installed) {
    if (setup?.to === path) return <setup.Screen signed={signed} />;
  }
  if (path === "/setup/modules") return <Modules signed={signed} />;
  if (path === SETUP_PROJECTS) return <Projects signed={signed} />;
  const project = match("/setup/projects/:id", path);
  if (project && /^\d+$/.test(project.id)) return <ProjectScreen key={project.id} id={Number(project.id)} signed={signed} />;
  if (path === SETUP_ROUTING) return <ModelRouting signed={signed} />;
  if (path === SETUP_PROVIDERS) return <Providers signed={signed} />;
  if (path === INTEGRATIONS || path === TOKENS) return <Integrations signed={signed} tokens={path === TOKENS} />;
  if (path === SETUP_ABOUT) return <About signed={signed} />;
  if (path === "/setup" || path === "/setup/general") return <General signed={signed} />;
  if (path === "/setup/limits") return <Limits signed={signed} />;
  if (path === "/setup/storage") return <Storage signed={signed} />;
  if (path === "/setup/public-address") return <PublicAddressPage signed={signed} />;
  if (path === "/setup/history") return <History signed={signed} />;
  return (
    <>
      <h1 className="text-lg font-semibold">There is no settings page at this address.</h1>
      <p className="mt-2 text-sm text-muted-foreground">Choose a page from Settings.</p>
    </>
  );
}

/** The signed-in owner's page at this address. */
function page(path: string, signed: Signed) {
  if (!pageEnabled(signed.meta.modules, path)) {
    return <Shell signed={signed} title="Module off" heading={false}><ModuleOff /></Shell>;
  }
  for (const { page, create, Detail } of installed) {
    if (page?.to === path) return <page.Screen signed={signed} />;
    if (create?.to === path) return <create.Screen signed={signed} />;
    if (page && Detail) {
      const detail = match(page.to + "/:id", path);
      if (detail && /^\d+$/.test(detail.id)) return <Detail key={detail.id} id={Number(detail.id)} signed={signed} />;
    }
  }
  if (path === "/") return <Home signed={signed} />;
  if (path === "/stages") return <ByStage signed={signed} />;
  if (path === "/agents") return <Agents signed={signed} />;
  if (path === "/after-merge") return <AfterMergePage signed={signed} />;
  if (path === "/velocity") return <Velocity signed={signed} />;
  if (path === "/activity") return <Activity signed={signed} />;
  if (path === "/routing") return <RoutingReport signed={signed} />;
  if (path === "/tickets") return <Tickets signed={signed} />;
  if (path === "/tickets/new") return <NewTicket signed={signed} />;
  const ticket = match("/tickets/:id", path);
  if (ticket && /^\d+$/.test(ticket.id)) return <TicketPage key={ticket.id} id={Number(ticket.id)} signed={signed} />;
  return (
    <Shell title="No such page" signed={signed} heading={false}>
      <h1 className="text-lg font-semibold">There is no page at this address.</h1>
      <p className="mt-2"><Link to="/" className="text-primary underline">Go to Home</Link></p>
    </Shell>
  );
}

function Console() {
  const { path, search } = useLocation();
  const [visitor, setVisitor] = React.useState<Visitor>({ state: "loading" });
  const show = React.useCallback((finding: Promise<Visitor>) => {
    setVisitor({ state: "loading" });
    settle(finding).then(setVisitor);
  }, []);
  const load = React.useCallback(() => show(findVisitor()), [show]);
  React.useEffect(load, [load]);
  const signedOut = React.useCallback(() => setVisitor({ state: "signed-out" }), []);
  const signedIn = (owner: Owner) => show(signedInAs(owner));

  // Independent switches may save in either order. Apply only the one just saved.
  const moduleRevision = React.useRef(0);
  const onModuleChanged: Signed["onModuleChanged"] = (name, enabled) => {
    moduleRevision.current += 1;
    setVisitor((v) => v.state === "signed-in"
      ? { ...v, meta: { ...v.meta, modules: { ...v.meta.modules, [name]: enabled } } } : v);
  };

  // One stream of hints for the tab, for as long as an owner is signed in.
  const isSignedIn = visitor.state === "signed-in";
  React.useEffect(() => {
    if (!isSignedIn) return;
    live.open(signedOut);
    // Another owner or tab can turn a module off while its page is open. Ignore a read overtaken by
    // a local change or sign-out. A missed hint is covered by the ordinary fallback timer.
    let current = true;
    // The factory's time zone is a setting, and the meta names it: read again when settings change.
    const stop = live.keepFresh(["modules", "accounts", "settings"], async () => {
      const revision = moduleRevision.current;
      try {
        const meta = await api.meta();
        if (current && revision === moduleRevision.current) {
          setVisitor((v) => v.state === "signed-in" ? { ...v, meta } : v);
        }
      } catch (e) {
        if (current && notSignedIn(e)) signedOut();
      }
    }, { first: false });
    return () => { current = false; stop(); live.close(); };
  }, [isSignedIn, signedOut]);

  // Keep the address in step with the page shown.
  const address = visitor.state === "unclaimed" ? "/claim"
    : visitor.state === "signed-out" ? "/sign-in"
    : visitor.state === "signed-in" && ENTRY.includes(path) ? "/"
    : MOVED[path] ?? path;
  React.useEffect(() => {
    if (address === path) return;
    const query = address === MOVED[path] ? carried(search) : "";
    navigate(query ? `${address}?${query}` : address, true);
  }, [address, path, search]);

  // Setup opens over a page: the one it was opened from, or Home when its address was opened directly. That page is
  // shown as it was, reading its own address and not Setup's.
  const from = opensOver(address) ? behind() ?? "/" : null;
  const under = React.useMemo(() => (from === null ? null : placeOf(from)), [from]);

  switch (visitor.state) {
    case "loading":
      return <Shell><p className="text-sm text-muted-foreground">Loading…</p></Shell>;
    case "failed":
      return (
        <Shell>
          <div className="space-y-3">
            <Alert variant="destructive">{visitor.message}</Alert>
            <Button variant="outline" onClick={load}>Try again</Button>
          </div>
        </Shell>
      );
    case "unclaimed":
      return <Claim onClaimed={signedIn} onAlreadyClaimed={(notice) => setVisitor({ state: "signed-out", notice })} />;
    case "signed-out":
      return <SignIn notice={visitor.notice} onSignedIn={signedIn} />;
    case "signed-in": {
      const meta = { ...visitor.meta, modules: available(visitor.meta.modules) };
      const signed: Signed = { owner: visitor.owner, meta, onSignedOut: signedOut, onModuleChanged };
      return (
        <DraftProvider key={signed.owner.name}>
          <ConfirmationProvider>
            <At place={under}>{page(under ? MOVED[under.path] ?? under.path : address, signed)}</At>
            {under && <SetupDialog path={address} signed={signed}>{screen(address, signed)}</SetupDialog>}
          </ConfirmationProvider>
        </DraftProvider>
      );
    }
  }
}

createRoot(document.getElementById("root")!).render(<React.StrictMode><Console /></React.StrictMode>);
