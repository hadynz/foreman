import assert from "node:assert/strict";
import { test } from "node:test";
import { chromium } from "playwright";
import { startEngine } from "./harness.mjs";

test("a ticket page shows its status in the bar and keeps its actions in a sheet", async (t) => {
  const engine = await startEngine({ FACTORY_DEV: "1" });
  t.after(() => engine.stop());
  const browser = await chromium.launch();
  t.after(() => browser.close());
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
  const engine = await startEngine({ FACTORY_DEV: "1" });
  t.after(() => engine.stop());
  const browser = await chromium.launch();
  t.after(() => browser.close());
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

  // Once done, Start is gone and Follow up brings its box into view with the cursor in it.
  await open();
  assert.equal(await sheet.getByRole("menuitem", { name: "Start", exact: true }).count(), 0);
  await sheet.getByRole("menuitem", { name: "Follow up" }).click();
  await sheet.waitFor({ state: "hidden" });
  const box = page.getByLabel("Say what to change");
  await page.waitForFunction(() => document.activeElement?.tagName === "TEXTAREA");
  assert.equal(await box.evaluate((el) => el === document.activeElement), true);
});
