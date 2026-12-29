// The owner's second journey, in a phone-sized browser against a real Engine in development mode: add a repository, write a
// ticket and watch the fake agent take it to a change, then a ticket where the agent asks a question first. The test
// starts its own Engine (harness.mjs) and stops it when it ends, pass or fail.
//
// Run: pnpm build && pnpm test   (harness.mjs lists the settings)
import { test, before, after } from "node:test";
import assert from "node:assert/strict";
import { chromium } from "playwright";
import { savingShots, shot, startEngine } from "./harness.mjs";

const NAME = "Sam";
const PASSWORD = "a long enough password";
const PROJECT = "corner-shop";
const WORK = 30_000; // how long the fake agent may take over one turn

let engine, browser, base;

before(async () => {
  engine = await startEngine({ FACTORY_DEV: "1" });
  base = engine.base;
  browser = await chromium.launch();
});

after(async () => {
  await browser?.close();
  await engine?.stop();
});

test("development mode: add a repository, ship a ticket, answer the agent's question", async () => {
  const context = await browser.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });
  context.setDefaultTimeout(10_000);
  const page = await context.newPage();
  const alert = page.getByRole("alert");
  const pages = page.getByRole("navigation", { name: "Pages" });
  const state = page.getByRole("status"); // the ticket's state, on its page
  const activity = page.getByRole("list", { name: "Activity" });
  const details = page.locator("summary").filter({ hasText: "Ticket details" });
  const expand = (name) => page.locator("#ticket-" + name + " > summary").click();
  const discuss = () => page.getByRole("button", { name: /^\d+ comments?$/i }).click();
  const wanted = page.getByRole("heading", { name: "What is wanted" });
  const comments = page.getByRole("list", { name: "Comments" });
  const becomes = (word, timeout) => state.filter({ hasText: new RegExp(`^${word}$`) }).waitFor({ timeout });
  // Count only reads of the ticket itself. Live hints also refresh the sidebar and notification counts.
  const requestsFor = async (ms, ticket) => {
    let asked = 0;
    const count = (request) => { if (new URL(request.url()).pathname === "/api" + new URL(ticket).pathname) asked += 1; };
    page.on("request", count);
    await page.waitForTimeout(ms);
    page.off("request", count);
    return asked;
  };
  // On a phone every page is behind the menu at the top left of the bar.
  const menu = page.getByRole("dialog", { name: "Foreman", exact: true });
  const openMenu = async () => {
    await page.getByRole("button", { name: /^Menu(,|$)/ }).click();
    await menu.waitFor();
  };
  const openPage = async (name, path) => {
    await openMenu();
    await pages.getByRole("link", { name, exact: true }).click();
    await page.waitForURL(`${base}${path}`);
    await menu.waitFor({ state: "detached" });
    await openMenu();
    assert.equal(await pages.getByRole("link", { name, exact: true }).getAttribute("aria-current"), "page");
    await menu.getByRole("button", { name: "Close menu" }).click();
    await menu.waitFor({ state: "detached" });
  };
  const writeTicket = async (title, wanted, doneWhen) => {
    await openPage("Tickets", "/tickets");
    await openMenu();
    await menu.getByRole("button", { name: "New", exact: true }).click();
    await page.getByRole("menuitem", { name: "New ticket" }).click();
    await page.waitForURL(`${base}/tickets/new`);
    assert.equal(await page.getByRole("button", { name: /Project/ }).innerText(), PROJECT);
    await page.getByLabel("Prototype first").waitFor();
    await page.getByLabel("Title").fill(title);
    await page.getByLabel("What is wanted").fill(wanted);
    if (doneWhen) await page.getByLabel("What done looks like").fill(doneWhen);
  };

  // Claim the fresh install. The shell says this factory is in development mode.
  await page.goto(base);
  await page.waitForURL(`${base}/claim`);
  await page.getByLabel("Setup code").fill(await engine.until("the Engine printed a setup code", engine.setupCode));
  await page.getByLabel("Your name").fill(NAME);
  await page.getByLabel("Password", { exact: true }).fill(PASSWORD);
  await page.getByLabel("Repeat password").fill(PASSWORD);
  await page.getByRole("button", { name: "Claim" }).click();
  await page.waitForURL(`${base}/`);
  await page.getByText("The factory is not ready to ship its first ticket yet.").waitFor();
  await page.getByRole("note").filter({ hasText: "development mode" }).waitFor();

  // All four modules start on. The phone's menu includes the optional pages and Settings.
  await openMenu();
  await pages.getByRole("link", { name: "Ideas" }).waitFor();
  await pages.getByRole("button", { name: "Activity & reports" }).click();
  await pages.getByRole("link", { name: "Builds" }).waitFor();
  await pages.getByRole("link", { name: "Run review" }).waitFor();
  await menu.getByRole("link", { name: "Settings" }).click();
  await page.getByRole("navigation", { name: "Settings" }).getByRole("link", { name: /^Projects/ }).click();
  await page.waitForURL(`${base}/setup/projects`);
  const setup = page.getByRole("dialog", { name: "Settings", exact: true });
  await setup.getByText("No projects yet.").waitFor();
  await setup.getByRole("button", { name: "Add repositories" }).click();
  const form = page.getByRole("dialog", { name: "Add repositories" });
  await form.getByLabel("New repositories").fill(PROJECT);
  await form.getByRole("button", { name: "Add 1 repository" }).click();
  await form.getByRole("list", { name: "Projects made" }).getByText(PROJECT).first().waitFor();
  await form.getByRole("button", { name: "Close", exact: true }).click();
  const projects = setup.getByRole("list", { name: "Projects", exact: true }).getByRole("listitem");
  await projects.filter({ hasText: PROJECT }).filter({ hasText: "Kept on this server" }).waitFor();
  await shot(page, "projects-390");

  // The same repository again: the Engine refuses, and the form shows its words.
  await setup.getByRole("button", { name: "Add repositories" }).click();
  assert.equal(await form.getByLabel("New repositories").inputValue(), "");
  await form.getByLabel("New repositories").fill(PROJECT);
  await form.getByRole("button", { name: "Add 1 repository" }).click();
  await alert.filter({ hasText: `already in the project ${PROJECT}` }).waitFor();
  await form.getByRole("button", { name: "Cancel" }).click();
  await projects.first().waitFor();
  assert.equal(await projects.count(), 1);
  await setup.getByRole("button", { name: "Close Settings" }).click();

  // Tickets is empty. Write the first ticket and start it.
  await openPage("Tickets", "/tickets");
  await page.getByText("No tickets yet.").waitFor();
  await writeTicket("Show the opening hours", "Add the shop's opening hours to the footer of every page.",
    "The footer shows the hours, on a phone and on a desktop.");
  await shot(page, "new-ticket-390");
  await page.getByRole("button", { name: "Start" }).click();

  // Its page follows the work by itself: Working, then Done, with what the agent did and the change it opened.
  await page.waitForURL(/\/tickets\/\d+$/);
  await page.getByRole("heading", { name: "Show the opening hours" }).waitFor();
  await details.waitFor();
  assert.equal(await wanted.isVisible(), false);
  await details.click();
  await page.getByText("The footer shows the hours, on a phone and on a desktop.").waitFor();
  await becomes("Working", WORK);
  await expand("activity");
  await activity.getByText("Started").waitFor();
  await shot(page, "ticket-working-390");
  await becomes("Done", WORK);
  await activity.getByRole("listitem").filter({ hasText: "Used git push" }).waitFor();
  await activity.getByText("Turn ended: completed").waitFor();
  // Development has no eligible classifier. Preserve the fallback on the turn that shipped.
  await activity.getByText(/Hard.*No eligible Simple classifier/).waitFor();
  await discuss();
  await comments.getByRole("listitem").filter({ hasText: "The agent" }).filter({ hasText: "Opened the change." }).waitFor();
  await expand("change");
  await page.getByRole("heading", { name: "Change" }).waitFor();
  await page.getByText("Add a line to FACTORY-DEMO.md", { exact: true }).waitFor();
  await page.getByRole("heading", { name: "Evidence" }).waitFor();
  assert.equal(await page.getByRole("button", { name: "Start" }).count(), 0);
  await shot(page, "ticket-done-390", { fullPage: true });
  const firstTicket = page.url();

  // The stream coalesces each second's hints. A final one can still arrive after the agent's last word,
  // but a settled ticket is no longer polled every second.
  assert.ok(await requestsFor(3_500, firstTicket) <= 1);

  // A comment on it joins the thread, marked as the owner's.
  await page.getByLabel("Add a comment").fill("Thank you.");
  await page.getByRole("button", { name: "Comment", exact: true }).click();
  await comments.getByRole("listitem").filter({ hasText: "You" }).filter({ hasText: "Thank you." }).waitFor();
  assert.equal(await page.getByLabel("Add a comment").inputValue(), "");

  // The second ticket is saved as a draft, then started from its page. Its words make the fake agent ask first.
  await writeTicket("Pick a colour for the banner", "There is an open question about the banner's colour.");
  await page.getByRole("button", { name: "Save as draft" }).click();
  await page.waitForURL(/\/tickets\/\d+$/);
  await page.getByRole("heading", { name: "Pick a colour for the banner" }).waitFor();
  await becomes("Draft");
  await wanted.waitFor();
  assert.equal(await page.getByText("What done looks like").count(), 0);
  await page.getByRole("button", { name: "Start" }).click();
  await becomes("(Up next|Working)");
  assert.equal(await wanted.isVisible(), false);
  const secondTicket = page.url();

  // Leaving the page of a ticket in flight ends its asking; coming back takes it up again.
  await openPage("Tickets", "/tickets");
  await page.getByRole("list", { name: "Tickets" }).waitFor();
  assert.equal(await requestsFor(2_500, secondTicket), 0);
  await page.getByRole("link", { name: "Pick a colour for the banner" }).click();
  await page.waitForURL(secondTicket);

  // The agent's question is shown on its own, with the box for the answer.
  await becomes("Needs you", WORK);
  const asks = page.getByRole("region", { name: "The agent asks" });
  await asks.getByText("shall I go ahead?").waitFor();
  assert.equal(await page.getByRole("button", { name: "Start" }).count(), 0);
  assert.equal(await page.getByLabel("Add a comment").count(), 0);
  await shot(page, "ticket-question-390");

  assert.equal(await page.getByText(/shall I go ahead/i).count(), 1);
  assert.equal(await page.locator("iframe").count(), 0);
  await asks.getByText("The agent's last word").waitFor();
  await asks.getByRole("button", { name: "Answer", exact: true }).click();
  await asks.getByLabel("Your answer").waitFor();

  // A new pick applies when the owner answers, without starting another ticket.
  await details.click();
  await page.getByRole("button", { name: /Agent.*next turn/ }).click();
  await page.getByRole("combobox", { name: "Routing" }).click();
  await page.getByRole("option", { name: "Exact model" }).click();
  await page.getByRole("button", { name: "Fake agent", exact: true }).click();
  await page.getByRole("radio", { name: "Fake", exact: true }).click();
  await page.getByRole("button", { name: "Use this" }).click();
  await page.getByRole("button", { name: /Agent.*Fake agent.*Fake/ }).waitFor();

  // The answer sends the agent on to the change.
  await asks.getByLabel("Your answer").fill("Yes, go ahead. Make it green.");
  await asks.getByRole("button", { name: "Send answer" }).click();
  await page.getByText("You answered", { exact: false }).waitFor();
  await page.getByText("Yes, go ahead. Make it green.", { exact: true }).first().waitFor();
  await becomes("Done", WORK);
  assert.equal(await asks.count(), 0);
  await discuss();
  await expand("activity");
  await comments.getByRole("listitem").filter({ hasText: "You" }).filter({ hasText: "Make it green." }).waitFor();
  await activity.getByText("Turn ended: completed").nth(1).waitFor();
  await activity.getByText(/You replied.*Make it green/).waitFor();
  await activity.getByText(/Turn 2 ·/).waitFor();
  await expand("change");
  await page.getByRole("heading", { name: "Evidence" }).waitFor();

  // Tickets lists both as Done, and each row opens its ticket.
  await openPage("Tickets", "/tickets");
  const rows = page.getByRole("list", { name: "Tickets" }).getByRole("listitem");
  await rows.first().waitFor();
  assert.equal(await rows.count(), 2);
  assert.equal(await rows.filter({ hasText: "Done" }).filter({ hasText: PROJECT }).count(), 2);
  await shot(page, "tickets-390");
  await rows.filter({ hasText: "Show the opening hours" }).getByRole("link").click();
  await page.waitForURL(firstTicket);
  await becomes("Done");
  await wanted.waitFor(); // We opened this ticket's details earlier. The other ticket used its own defaults.
  await details.press("Enter");
  await page.reload();
  await details.waitFor();
  assert.equal(await wanted.isVisible(), false);

  // Home: the factory is ready, so the readiness list is gone, and the Bench offers to write a ticket. On a phone its
  // bar stays quiet, and the full form for a new ticket is in the menu.
  await openPage("Home", "/");
  await page.getByRole("textbox", { name: "Describe your work" }).waitFor();
  assert.equal(await page.getByRole("list", { name: "Readiness" }).count(), 0);
  await shot(page, "home-ready-390");
  await openPage("By stage", "/stages");
  await openMenu();
  await menu.getByRole("button", { name: "New", exact: true }).click();
  await page.getByRole("menuitem", { name: "New ticket" }).click();
  await page.waitForURL(`${base}/tickets/new`);

  // A session that failed, which the fake agent does not do by itself: the Engine's answers about the first ticket
  // are changed on their way to the page. (The only answers in this journey that are not the Engine's own.)
  const failure = "CommandFailed: git push ended with exit 1";
  await page.route(/\/api\/tickets\/\d+$/, async (route) => {
    if (route.request().method() !== "GET") return route.continue();
    const { ticket } = await (await route.fetch()).json();
    const [session] = ticket.sessions;
    ticket.state = "needs_owner";
    ticket.sessions = [
      { ...session, turns: [], state: "failed", end_reason: "The agent ended its turn without reporting the work done." },
      { ...session, turns: [], id: session.id + 1000, state: "failed", end_reason: failure },
    ];
    ticket.comments.push({
      id: 1000, who: "factory", author: "Factory", created_at: ticket.updated_at,
      body: `The session stopped: ${failure} Press Start to try again.`,
    });
    ticket.change.body += '\n\n<b id="raw">Not bold</b>';
    await route.fulfill({ json: { ticket } });
  });
  await page.route(/\/api\/sessions\/\d+\/events/, (route) => route.fulfill({
    json: {
      state: "failed",
      turns: [],
      events: Number(new URL(route.request().url()).pathname.split("/")[3]) < 1000 ? [] : [
        { id: 1, at: "2030-01-01T09:00:00Z", type: "started", agent_session_id: "fake-1", model: "fake" },
        { id: 2, at: "2030-01-01T09:00:01Z", type: "tool", name: "git push" },
        { id: 3, at: "2030-01-01T09:00:02Z", type: "ended", reason: "failed", error: failure },
      ],
    },
  }));
  await page.goto(firstTicket);
  await becomes("Needs you");
  await expand("activity");
  await expand("change");
  await discuss();
  await activity.getByText("Turn ended: failed").waitFor();
  await activity.getByText(failure).waitFor();
  assert.equal(await activity.getByRole("img", { name: "Failed" }).count(), 2);
  await comments.getByRole("listitem").filter({ hasText: "The factory" }).filter({ hasText: "Press Start to try again." }).waitFor();
  await activity.getByText("without reporting the work done").waitFor();
  // HTML in a change's description is shown as text, never as HTML.
  await page.getByText('<b id="raw">Not bold</b>').waitFor();
  assert.equal(await page.locator("#raw").count(), 0);
  await shot(page, "ticket-failed-390", { fullPage: true });
  // Start is offered. The real ticket is done, so the Engine refuses, and the page shows its words.
  await page.getByRole("button", { name: "Start" }).click();
  await alert.filter({ hasText: "This ticket is done." }).waitFor();
  await page.unrouteAll({ behavior: "wait" });

  if (savingShots) {
    const desk = await browser.newContext({ viewport: { width: 1280, height: 800 }, storageState: await context.storageState() });
    const wide = await desk.newPage();
    await wide.goto(firstTicket);
    await wide.locator("#ticket-change > summary").click();
    await wide.getByRole("heading", { name: "Evidence" }).waitFor();
    await shot(wide, "ticket-done-1280", { fullPage: true });
    await desk.close();
  }
  await context.close();
});
