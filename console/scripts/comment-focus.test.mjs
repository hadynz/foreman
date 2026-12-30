import assert from "node:assert/strict";
import { test } from "node:test";
import { startJourney } from "./harness.mjs";

test("pressing Reply on an idea's round opens the reply box with the focus in it", async (t) => {
  const { engine, browser } = await startJourney(t, { FACTORY_DEV: "1" });
  const page = await browser.newPage({ viewport: { width: 1280, height: 900 } });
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
  // The stand-in agent explores an idea and publishes a finding: the page then has a round with a Reply button.
  const { ticket } = await post("/api/tickets", {
    kind: "idea", project_id: project.id, title: "Ferry times on the home page", start: true,
    wanted: "Show the next ferry on the home screen.",
  });
  await page.goto(engine.base + "/ideas/" + ticket.id);
  await page.locator("#idea-round").waitFor();

  const reply = page.locator("#idea-round .flex-wrap > button");
  await reply.waitFor();
  await reply.click();
  const box = page.getByRole("textbox", { name: "Reply to the agent" });
  await box.waitFor();
  await page.waitForFunction(() => document.activeElement?.tagName === "TEXTAREA");
  assert.equal(await box.evaluate((el) => el === document.activeElement), true);

  // Typing goes straight into the box.
  await page.keyboard.type("Next ferry after 6pm?");
  assert.equal(await box.inputValue(), "Next ferry after 6pm?");
});

test("the comment box takes the place of its button, and Cancel gives the button back with the focus on it", async (t) => {
  const { engine, browser } = await startJourney(t, { FACTORY_DEV: "1" });
  const page = await browser.newPage({ viewport: { width: 390, height: 844 } });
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
    project_id: project.id, title: "Opening hours in the footer", wanted: "Add the shop's opening hours to the footer.",
  });
  await page.goto(engine.base + "/tickets/" + ticket.id);

  const open = page.getByRole("button", { name: "Add a comment", exact: true });
  await open.click();
  const box = page.getByRole("textbox", { name: "Add a comment" });
  await page.waitForFunction(() => document.activeElement?.tagName === "TEXTAREA");
  assert.equal(await box.evaluate((el) => el === document.activeElement), true);
  // The button that opened the box is gone while it is open: the box's own buttons are the next step.
  assert.equal(await open.count(), 0);
  await page.getByRole("button", { name: "Comment", exact: true }).waitFor();

  await page.getByRole("button", { name: "Cancel", exact: true }).click();
  await open.waitFor();
  assert.equal(await box.isVisible(), false);
  await page.waitForFunction(() => document.activeElement?.id === "ticket-reply");
});
