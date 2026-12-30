import assert from "node:assert/strict";
import { test } from "node:test";
import { startJourney } from "./harness.mjs";

test("a ticket page shows its status in the bar and keeps its actions in a sheet", async (t) => {
  const { engine, browser } = await startJourney(t, { FACTORY_DEV: "1" });
  const page = await browser.newPage({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });
  const post = async (path, data) => {
    const response = await page.request.post(engine.base + path, { headers: { "X-Factory-Request": "1" }, data });
    assert.ok(response.ok(), path + " " + response.status());
    return response.json();
  };
  await post("/api/setup/claim", {
    name: "Sam", password: "a long enough password",
    code: await engine.until("setup code", engine.setupCode),
  });
  const { projects: [project] } = await post("/api/projects", { repos: ["garden-shop"] });
  const { ticket } = await post("/api/tickets", {
    project_id: project.id, title: "Update planting advice", start: false,
    wanted: "Review the seasonal planting advice for the garden shop.\n\n".repeat(50),
  });
  await page.goto(engine.base + "/tickets/" + ticket.id);
  await page.getByRole("heading", { name: "What is wanted" }).waitFor();

  // The bell is gone from the bar. The status stays in view however far down the page is read.
  const content = page.locator("[data-page-scroll]");
  await content.evaluate((el) => el.scrollTo(0, el.scrollHeight));
  assert.equal(await page.getByRole("link", { name: "Notifications" }).count(), 0);
  const bar = page.locator("[data-page-scroll] > div.sticky");
  await bar.getByText("Draft", { exact: true }).waitFor();
  assert.ok((await bar.boundingBox()).y >= 0);

  // Priority is a setting in the sheet, and the sheet stays open to show it.
  const open = () => page.getByRole("button", { name: "Ticket actions" }).click();
  await open();
  const sheet = page.getByRole("menu", { name: "Ticket actions" });
  await sheet.getByRole("menuitemcheckbox", { name: "Priority" }).click();
  await page.getByRole("menuitemcheckbox", { name: "Priority", checked: true }).waitFor();

  // Jumping closes the sheet and moves the page.
  await sheet.getByRole("menuitem", { name: "Comments" }).click();
  await sheet.waitFor({ state: "hidden" });

  // Closing the ticket asks first, then the bar says Closed.
  await open();
  await sheet.getByRole("menuitem", { name: "Close ticket" }).click();
  await page.getByRole("heading", { name: "Close this ticket for good?" }).waitFor();
  await page.getByRole("button", { name: "Yes, close it" }).click();
  await bar.getByText("Closed", { exact: true }).waitFor();
  await open();
  assert.equal(await sheet.getByRole("menuitem", { name: "Close ticket" }).count(), 0);
  // The list of notifications is not part of the Console: the sheet holds no line for it.
  assert.equal(await sheet.getByRole("menuitem", { name: "Notifications" }).count(), 0);
});

test("a draft's actions sheet starts it, and a done ticket's sheet leads to its follow-up", async (t) => {
  const { engine, browser } = await startJourney(t, { FACTORY_DEV: "1" });
  const page = await browser.newPage({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });
  const post = async (path, data) => {
    const response = await page.request.post(engine.base + path, { headers: { "X-Factory-Request": "1" }, data });
    assert.ok(response.ok(), path + " " + response.status());
    return response.json();
  };
  await post("/api/setup/claim", {
    name: "Sam", password: "a long enough password",
    code: await engine.until("setup code", engine.setupCode),
  });
  const { projects: [project] } = await post("/api/projects", { repos: ["garden-shop"] });
  const { ticket } = await post("/api/tickets", {
    project_id: project.id, title: "Fix the footer link", start: false, wanted: "The footer's contact link is broken.",
  });
  await page.goto(engine.base + "/tickets/" + ticket.id);
  await page.getByRole("heading", { name: "What is wanted" }).waitFor();
  const bar = page.locator("[data-page-scroll] > div.sticky");
  const open = () => page.getByRole("button", { name: /^Ticket actions/ }).click();
  const sheet = page.getByRole("menu", { name: "Ticket actions" });

  // A draft's sheet has Start, first, and pressing it puts the ticket in the queue as the page's own button does.
  await open();
  const items = sheet.getByRole("menuitem").or(sheet.getByRole("menuitemcheckbox"));
  await items.first().waitFor();
  assert.equal((await items.first().innerText()).trim(), "Start");
  await sheet.getByRole("menuitem", { name: "Start", exact: true }).click();
  await sheet.waitFor({ state: "hidden" });
  await bar.getByText("Done", { exact: true }).waitFor({ timeout: 60_000 });

  // Once done, both entry points offer the same choice. Reopen still focuses the box.
  await open();
  assert.equal(await sheet.getByRole("menuitem", { name: "Start", exact: true }).count(), 0);
  await sheet.getByRole("menuitem", { name: "Follow up" }).click();
  await sheet.waitFor({ state: "hidden" });
  const menu = page.getByRole("menu", { name: "Follow up" });
  await menu.getByRole("menuitem", { name: /Create a new ticket/ }).waitFor();
  await menu.getByRole("menuitem", { name: /Reopen this ticket/ }).click();
  const box = page.getByLabel("Say what to change");
  await page.waitForFunction(() => document.activeElement?.tagName === "TEXTAREA");
  assert.equal(await box.evaluate((el) => el === document.activeElement), true);
  await page.locator("#ticket-follow-up").getByRole("button", { name: "Cancel" }).click();
  await box.waitFor({ state: "hidden" });

  // Creating another ticket leaves this one done. Its original text is separate from the new request.
  for (const start of [false, true]) {
    await page.getByRole("button", { name: "Follow up", exact: true }).click();
    await menu.getByRole("menuitem", { name: /Create a new ticket/ }).click();
    await page.getByText("Context from " + ticket.key, { exact: true }).click();
    await page.getByText(ticket.wanted, { exact: true }).waitFor();
    await page.getByText("Final report", { exact: true }).waitFor();
    const title = start ? "Add an address" : "Add a phone number";
    await page.getByLabel("Title", { exact: true }).fill(title);
    const wanted = page.getByLabel("What is wanted", { exact: true });
    assert.equal(await wanted.inputValue(), "");
    await wanted.fill("Show it beside the contact link.");
    await page.getByRole("button", { name: start ? "Start" : "Save as draft", exact: true }).click();
    await page.getByRole("heading", { name: title, exact: true }).waitFor();
    await page.locator("[data-slot=confirmation]").getByText(start ? /added to the queue/ : /saved as a draft/).waitFor();
    const child = (await (await page.request.get(engine.base + "/api" + new URL(page.url()).pathname)).json()).ticket;
    assert.equal(child.parent.id, ticket.id);
    assert.equal(child.follow_up_context.wanted, ticket.wanted);
    assert.equal(child.state === "draft", !start);
    await page.getByRole("link", { name: "Filed from " + ticket.key, exact: false }).click();
    await bar.getByText("Done", { exact: true }).waitFor();
    await page.getByRole("link", { name: new RegExp(title) }).waitFor();
  }
});

test("Reopen puts the cursor in the box even when the page draws the box late", async (t) => {
  const { engine, browser } = await startJourney(t, { FACTORY_DEV: "1" });
  const page = await browser.newPage({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });
  const post = async (path, data) => {
    const response = await page.request.post(engine.base + path, { headers: { "X-Factory-Request": "1" }, data });
    assert.ok(response.ok(), path + " " + response.status());
    return response.json();
  };
  await post("/api/setup/claim", {
    name: "Sam", password: "a long enough password",
    code: await engine.until("setup code", engine.setupCode),
  });
  const { projects: [project] } = await post("/api/projects", { repos: ["garden-shop"] });
  const { ticket } = await post("/api/tickets", {
    project_id: project.id, title: "Fix the footer link", start: true, wanted: "The footer's contact link is broken.",
  });
  // React draws a change in a task of its own, posted through a MessageChannel. On a busy machine that task can come
  // after the next frame. Holding it back here makes that happen every time.
  await page.addInitScript(() => {
    const post = MessagePort.prototype.postMessage;
    MessagePort.prototype.postMessage = function (...args) {
      if (window.drawLate) setTimeout(() => post.apply(this, args), 300);
      else post.apply(this, args);
    };
  });
  await page.goto(engine.base + "/tickets/" + ticket.id);
  await page.locator("[data-page-scroll] > div.sticky").getByText("Done", { exact: true }).waitFor({ timeout: 60_000 });

  await page.getByRole("button", { name: "Follow up", exact: true }).click();
  const menu = page.getByRole("menu", { name: "Follow up" });
  await menu.getByRole("menuitem", { name: /Reopen this ticket/ }).waitFor();
  await page.evaluate(() => { window.drawLate = true; });
  await menu.getByRole("menuitem", { name: /Reopen this ticket/ }).click();
  const box = page.getByLabel("Say what to change");
  await page.waitForFunction(() => document.activeElement?.tagName === "TEXTAREA", null, { timeout: 5_000 });
  assert.equal(await box.evaluate((el) => el === document.activeElement), true);
});
