import assert from "node:assert/strict";
import { test } from "node:test";
import { chromium } from "playwright";
import { shot, startEngine } from "./harness.mjs";

test("an action says on the page that it worked, in the same green box everywhere", async (t) => {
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
  const box = page.locator("[data-slot=confirmation]");
  assert.equal(await box.count(), 0, "nothing is confirmed before anything is done");
  await shot(page, "confirmation-0-before");

  // Priority, set in the options, is said where the owner is looking.
  await page.getByRole("button", { name: /^Ticket actions/ }).click();
  await page.getByRole("menuitemcheckbox", { name: "Priority" }).click();
  await box.getByText("Marked as priority.").waitFor();
  await page.keyboard.press("Escape");

  // Start says it started, in the card the button was in, and the box stays after the ticket moves on.
  await page.getByRole("button", { name: "Start", exact: true }).click();
  await box.getByText("Ticket started. It is in the queue for an agent.").waitFor();
  await shot(page, "confirmation-1-started");
  await page.locator("[data-page-scroll] > div.sticky").getByText("Done", { exact: true }).waitFor({ timeout: 60_000 });
  assert.equal(await box.count(), 1, "one box, however many places could show it");

  // A follow-up says it was sent, under the button that sent it; the next action replaces the words.
  await page.getByRole("button", { name: "Follow up" }).first().click();
  await page.getByLabel("Say what to change").fill("The link still goes nowhere.");
  await page.locator("#ticket-follow-up").getByRole("button", { name: "Follow up" }).click();
  await box.getByText("Follow-up sent. The ticket is open again.").waitFor();
  assert.equal(await box.count(), 1);
  await shot(page, "confirmation-2-follow-up");

  // Dismiss takes it away, and so does leaving the page.
  await box.getByRole("button", { name: "Dismiss" }).click();
  await box.waitFor({ state: "detached" });

  // A page without a box of its own shows it at the top of the page.
  await page.goto(engine.base + "/tickets/" + ticket.id);
  await page.getByRole("button", { name: /^Ticket actions/ }).click();
  await page.getByRole("menuitem", { name: "Close ticket" }).click();
  await page.getByRole("button", { name: "Yes, close it" }).click();
  await box.getByText("Ticket closed.").waitFor();
  await page.goto(engine.base + "/tickets");
  await page.getByRole("heading", { name: "Tickets", exact: true }).first().waitFor();
  assert.equal(await box.count(), 0, "a confirmation belongs to the page it was said on");
});
