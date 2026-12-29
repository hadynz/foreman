// The owner's first journey, in a phone-sized browser against a real Engine: open a fresh install, claim it, see Home,
// sign out, sign in. The test starts its own Engine (harness.mjs) and stops it when it ends, pass or fail.
//
// Run: pnpm build && pnpm test   (harness.mjs lists the settings)
import { test, before, after } from "node:test";
import assert from "node:assert/strict";
import { chromium } from "playwright";
import { savingShots, shot, startEngine } from "./harness.mjs";

const NAME = "Sam";
const PASSWORD = "a long enough password";

let engine, browser, base;

before(async () => {
  engine = await startEngine();
  base = engine.base;
  browser = await chromium.launch();
});

after(async () => {
  await browser?.close();
  await engine?.stop();
});

test("a fresh install: claim it, see Home, sign out, sign in", async () => {
  const context = await browser.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });
  context.setDefaultTimeout(10_000);
  const page = await context.newPage();
  const alert = page.getByRole("alert");
  const readiness = page.getByRole("list", { name: "Readiness" });
  const pages = page.getByRole("navigation", { name: "Pages" });
  // On a phone every page is behind the menu at the top left of the bar.
  const menu = page.getByRole("dialog", { name: "Foreman", exact: true });
  const openMenu = async () => {
    await page.getByRole("button", { name: /^Menu(,|$)/ }).click();
    await menu.waitFor();
  };
  const go = async (name) => {
    await openMenu();
    await pages.getByRole("link", { name, exact: true }).click();
    await menu.waitFor({ state: "detached" });
  };
  const seeHome = async () => {
    await page.waitForURL(`${base}/`);
    await page.getByRole("button", { name: /^Menu(,|$)/ }).waitFor();
    await readiness.waitFor();
  };

  // A fresh install opens on Claim.
  await page.goto(base);
  await page.waitForURL(`${base}/claim`);
  await page.getByRole("heading", { name: "Claim this factory" }).waitFor();
  assert.equal(await pages.count(), 0);
  await shot(page, "claim-390");

  // Two different passwords are caught in the browser, before anything is sent.
  await page.getByLabel("Setup code").fill("WRNG-WRNG-WRNG");
  await page.getByLabel("Your name").fill(NAME);
  await page.getByLabel("Password", { exact: true }).fill(PASSWORD);
  await page.getByLabel("Repeat password").fill(PASSWORD + "x");
  await page.getByRole("button", { name: "Claim" }).click();
  assert.match(await alert.innerText(), /passwords are not the same/);

  // A wrong setup code: the Engine refuses, and the page shows its words.
  await page.getByLabel("Repeat password").fill(PASSWORD);
  await page.getByRole("button", { name: "Claim" }).click();
  await alert.filter({ hasText: "That setup code is wrong" }).waitFor();
  assert.equal(new URL(page.url()).pathname, "/claim");
  await shot(page, "claim-refused-390");

  // The real code makes the first owner and opens Home.
  const code = await engine.until("the Engine printed a setup code", engine.setupCode);
  await page.getByLabel("Setup code").fill(code);
  await page.getByRole("button", { name: "Claim" }).click();
  await seeHome();
  await page.getByText("The factory is not ready to ship its first ticket yet.").waitFor();
  // Container readiness depends on the host running the journey.
  const rows = readiness.getByRole("listitem");
  const statusOf = (title, status) => rows.filter({ hasText: title }).getByText(status, { exact: true }).waitFor();
  await statusOf("An owner has claimed", "Done");
  await statusOf("An agent account answers", "Missing");
  await statusOf("A code host is connected", "Missing");
  assert.equal(await readiness.getByText("Done", { exact: true }).count(), 1);
  // Only what blocks the first ticket is "Missing": a ticket source and a public address are the owner's to leave.
  await statusOf("Tickets can come from an outside system", "Optional");
  await statusOf("Outside systems can notify", "Optional");
  await openMenu();
  assert.equal(await pages.getByRole("link", { name: "Home" }).getAttribute("aria-current"), "page");
  await menu.getByRole("button", { name: "Close menu" }).click();
  assert.equal(await page.getByRole("note").count(), 0); // this factory is not in development mode
  await shot(page, "home-390");

  // A reload keeps the owner signed in.
  await page.reload();
  await seeHome();

  // On a phone, Settings holds the owner and Projects. With no code host, the add form explains how to connect one.
  await openMenu();
  await menu.getByRole("link", { name: "Settings" }).click();
  await page.getByRole("navigation", { name: "Settings" }).getByText(NAME, { exact: true }).waitFor();
  await page.getByRole("link", { name: /^Projects/ }).click();
  await page.waitForURL(`${base}/setup/projects`);
  const setup = page.getByRole("dialog", { name: "Settings", exact: true });
  await setup.getByText("No projects yet.").waitFor();
  await setup.getByRole("link", { name: "Connect GitHub" }).waitFor();
  await shot(page, "projects-no-code-host-390");
  await setup.getByRole("button", { name: "Add repositories" }).click();
  const form = page.getByRole("dialog", { name: "Add repositories" });
  await form.getByRole("link", { name: "Connect GitHub" }).waitFor();
  assert.equal(await form.getByLabel("New repositories").count(), 0);
  await form.getByRole("button", { name: "Close", exact: true }).click();
  await setup.getByRole("button", { name: "Close Settings" }).click();
  await seeHome();

  // A ticket is work in a project, so without one New ticket points to Projects.
  await go("Tickets");
  await page.getByText("No tickets yet.").waitFor();
  await openMenu();
  await menu.getByRole("button", { name: "New", exact: true }).click();
  await page.getByRole("menuitem", { name: "New ticket" }).click();
  await page.waitForURL(`${base}/tickets/new`);
  await page.getByText("There are no projects yet").waitFor();
  assert.equal(await page.getByLabel("Title").count(), 0);
  await go("Home");
  await seeHome();

  // Sign out opens Sign in.
  await openMenu();
  await menu.getByRole("link", { name: "Settings" }).click();
  await setup.getByRole("button", { name: "Sign out" }).click();
  await page.waitForURL(`${base}/sign-in`);
  await page.getByRole("heading", { name: "Sign in" }).waitFor();
  await shot(page, "sign-in-390");

  // A wrong password. Until the Engine answers, the button is busy and cannot be pressed again; then the Engine
  // refuses, and the page shows its words.
  let answer;
  const held = new Promise((release) => { answer = release; });
  await page.route("**/api/sign-in", async (route) => { await held; await route.continue(); }, { times: 1 });
  await page.getByLabel("Name").fill(NAME);
  await page.getByLabel("Password").fill("not the password");
  await page.getByRole("button", { name: "Sign in" }).click();
  assert.equal(await page.getByRole("button", { name: "Signing in…" }).isDisabled(), true);
  answer();
  await alert.filter({ hasText: "don't match an owner" }).waitFor();
  assert.equal(new URL(page.url()).pathname, "/sign-in");

  // The right one opens Home again.
  await page.getByLabel("Password").fill(PASSWORD);
  await page.getByRole("button", { name: "Sign in" }).click();
  await seeHome();

  // The claim form is gone for good: a signed-in owner lands on Home, anyone else on Sign in.
  await page.goto(`${base}/claim`);
  await seeHome();
  assert.equal(await page.getByLabel("Setup code").count(), 0);
  const stranger = await browser.newContext({ viewport: { width: 390, height: 844 } });
  const visit = await stranger.newPage();
  await visit.goto(`${base}/claim`);
  await visit.waitForURL(`${base}/sign-in`);
  await visit.getByRole("heading", { name: "Sign in" }).waitFor();
  assert.equal(await visit.getByLabel("Setup code").count(), 0);
  await stranger.close();

  if (savingShots) {
    const desk = await browser.newContext({ viewport: { width: 1280, height: 800 }, storageState: await context.storageState() });
    const wide = await desk.newPage();
    await wide.goto(base);
    await wide.getByRole("list", { name: "Readiness" }).waitFor();
    await shot(wide, "home-1280");
    await desk.close();
  }

  // If the Engine says the sign-in has ended while the owner is on Home, they land on Sign in. (The one answer here
  // that is not the Engine's own: a sign-in lasts 30 days.)
  await page.route("**/api/readiness", (route) => route.fulfill({
    status: 401, contentType: "application/json",
    body: JSON.stringify({ error: { code: "not_signed_in", message: "Sign in to use this." } }),
  }));
  await page.reload();
  await page.waitForURL(`${base}/sign-in`);
  await page.getByRole("heading", { name: "Sign in" }).waitFor();
  await context.close();
});
