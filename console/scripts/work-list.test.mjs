import assert from "node:assert/strict";
import { randomUUID } from "node:crypto";
import { test } from "node:test";
import { startJourney } from "./harness.mjs";

test("filter and review a batch across Tickets, By stage and Ideas without changing hidden items", async (t) => {
  const { engine, browser } = await startJourney(t, { FACTORY_DEV: "1" });
  const page = await browser.newPage({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });
  page.setDefaultTimeout(9000);
  async function post(path, data) {
    const response = await page.request.post(engine.base + "/api/" + path, { headers: { "X-Factory-Request": "1" }, data });
    assert.ok(response.ok(), path + " " + response.status());
    return response.json();
  }
  await post("setup/claim", { name: "Owner", password: randomUUID(), code: await engine.until("setup code", engine.setupCode) });
  await post("settings", { paused: true });
  const { projects: [atlas, relay] } = await post("projects", { repos: ["atlas", "relay"] });
  const make = async (title, project, extra = {}) => (await post("tickets", {
    project_id: project?.id, title, wanted: title, start: false, ...extra,
  })).ticket;
  const first = await make("Map trails", atlas);
  const second = await make("Show distances", atlas);
  const priority = await make("Offline routes", atlas, { priority: true });
  const hidden = await make("Daily log", relay);
  const closed = await make("Old route", atlas);
  await post("tickets/" + closed.id + "/close", {});
  const idea = await make("Rainy days", atlas, { kind: "idea", start: true });
  await make("Shared map", atlas, { kind: "idea", start: true });
  await make("Field notes", null, { kind: "idea" });
  const button = (name) => page.getByRole("button", { name, exact: typeof name === "string" });
  const check = (name) => page.getByRole("checkbox", { name, exact: typeof name === "string" });
  const dialog = page.getByRole("dialog");
  const rows = page.locator('[data-slot="work-row"]');
  const confirmation = page.locator('[data-slot="confirmation"]');
  const filter = async (field, name, result) => {
    await button(field).click();
    await check(name).click();
    await button(result).click();
    await dialog.waitFor({ state: "hidden" });
  };
  const chooseAll = async (action) => {
    await button("Select").click();
    await check("All shown").click();
    await button("Actions").click();
    await dialog.getByRole("button", { name: action }).click();
  };
  const apply = async (n, text) => {
    await button("Apply to " + n).click();
    await confirmation.filter({ hasText: text }).waitFor();
    await dialog.waitFor({ state: "hidden" });
  };
  const snapshot = async () => (await (await page.request.get(engine.base + "/api/tickets")).json()).tickets;
  await page.goto(engine.base + "/tickets");
  await rows.first().waitFor();
  assert.equal(await page.getByRole("link", { name: "New ticket" }).count(), 0);
  await filter("Status", "Draft", "Show 4 tickets");
  await filter("Project", atlas.name, "Show 3 tickets");
  assert.equal(await rows.count(), 3);
  await chooseAll(/Mark as priority/);
  await dialog.getByText(/Skipped.*already priority/).waitFor();
  assert.equal((await snapshot()).find((t) => t.id === first.id).priority, false);
  await apply("2 tickets", "2 tickets marked as priority. 1 skipped.");
  const priorityIds = async () => (await snapshot()).filter((t) => t.priority).map((t) => t.id).sort();
  assert.deepEqual(await priorityIds(), [first.id, second.id, priority.id].sort());
  assert.ok(!(await priorityIds()).includes(hidden.id));

  await page.addInitScript(() => localStorage.setItem("factory.home.tickets", JSON.stringify({ drafts: true })));
  await page.goto(engine.base + "/stages");
  await filter("Project", atlas.name, "Show 3 tickets");
  assert.equal(await page.getByRole("link", { name: "New ticket" }).count(), 0);
  await page.setViewportSize({ width: 1160, height: 720 });
  await page.locator(".snap-x").waitFor();
  await button("Select").click();
  await check(/Map trails/).click();
  await button("Actions").click();
  await dialog.getByRole("button", { name: /Remove priority/ }).click();
  await apply("1 ticket", "1 ticket returned to normal priority.");
  assert.deepEqual(await priorityIds(), [second.id, priority.id].sort());

  // Refusing one update must leave its title and reason visible, without losing the other success.
  await page.route("**/api/tickets/" + second.id + "/settings", (route) => route.fulfill({
    status: 409, json: { error: { code: "refused", message: "That ticket just changed." } },
  }));
  await chooseAll(/Remove priority/);
  await apply("2 tickets", "1 ticket returned to normal priority. 1 skipped.");
  await page.getByRole("alert").filter({ hasText: /Show distances.*That ticket just changed/ }).waitFor();
  assert.deepEqual(await priorityIds(), [second.id]);

  await page.setViewportSize({ width: 320, height: 720 });
  await page.goto(engine.base + "/ideas");
  await filter("Project", "No project", "Show 1 idea");
  await rows.getByText("Field notes").waitFor();
  await filter("Status", "Up next", "Show 0 ideas");
  await page.getByText("No matches").waitFor();
  await button("Clear filters").click();
  await filter("Project", atlas.name, "Show 2 ideas");
  await chooseAll(/Shelve/);
  await apply("2 ideas", "2 ideas shelved.");
  await rows.getByText("Shelved").first().waitFor();
  assert.equal((await snapshot()).find((t) => t.id === idea.id).state, "shelved");
  await chooseAll(/Resume/);
  await apply("2 ideas", "2 ideas resumed.");
  assert.equal((await snapshot()).find((t) => t.id === idea.id).state, "ready");
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth), 320);
});

test("Agents filters current and earlier sessions together and keeps provider accounts separate", async (t) => {
  const { engine, browser } = await startJourney(t, { FACTORY_DEV: "1" });
  const page = await browser.newPage({ viewport: { width: 320, height: 760 }, isMobile: true, hasTouch: true });
  page.setDefaultTimeout(9000);
  const claim = await page.request.post(engine.base + "/api/setup/claim", {
    headers: { "X-Factory-Request": "1" },
    data: { name: "Owner", password: randomUUID(), code: await engine.until("setup code", engine.setupCode) },
  });
  assert.ok(claim.ok());
  const at = new Date().toISOString();
  const common = {
    ticket_kind: "ship", ticket_id: 1, ticket_key: "T-1", ticket_title: "Save maps offline", project: "Atlas",
    agent: "codex", agent_label: "Codex", account_label: "Team", model: "gpt-5.4", level: "high", started_at: at,
  };
  const live = [
    { ...common, id: 4, state: "working", build_wait_since: at },
    { ...common, id: 3, ticket_id: 2, ticket_key: "T-2", ticket_title: "Send reminders", project: "Relay", state: "working" },
  ];
  const earlier = [
    { ...common, id: 2, state: "failed", end_reason: "The build failed.", ended_at: at },
    { ...common, id: 1, ticket_id: 3, ticket_key: "T-3", ticket_title: "Trail notes", ticket_kind: "idea",
      project: null, state: "done", ended_at: at },
  ];
  await page.route("**/api/sessions*", (route) => route.fulfill({
    json: { sessions: route.request().url().endsWith("?live=1") ? live : [...live, ...earlier] },
  }));
  await page.route("**/api/accounts", (route) => route.fulfill({
    json: { accounts: [{ id: 1, label: "Office", agent: "claude", agent_label: "Claude Code", kind: "api_key" }] },
  }));
  await page.goto(engine.base + "/agents");
  const button = (name) => page.getByRole("button", { name, exact: true });
  const rows = page.locator('[data-slot="work-row"]');
  const filter = async (field, names, count) => {
    await button(field).click();
    for (const name of names) await page.getByRole("checkbox", { name, exact: true }).click();
    await button(`Show ${count} session${count === 1 ? "" : "s"}`).click();
    await page.getByRole("dialog").waitFor({ state: "hidden" });
    assert.equal(await rows.count(), count);
  };
  await rows.getByText(/Building this repository's image since/).waitFor();
  await rows.getByText("The build failed.").waitFor();
  assert.equal(await rows.count(), 4);
  assert.equal(await button("Select").count(), 0);
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth), 320);
  await filter("Project", ["Atlas"], 2);
  for (const name of ["Working now", "Earlier"]) {
    const list = page.getByRole("list", { name });
    assert.equal(await list.getByRole("listitem").count(), 1);
    assert.match(await list.innerText(), /Atlas · T-1.*Save maps offline.*5.4.*High.*Team/s);
  }
  await filter("Status", ["Done"], 0);
  await page.getByText("No matches").waitFor();
  await page.getByRole("list", { name: "Provider accounts" }).getByText("Office").waitFor();
  await button("Clear filters").click();
  await filter("Project", ["No project"], 1);
  assert.equal(await rows.getByRole("link", { name: /Idea · T-3/ }).getAttribute("href"), "/ideas/3");
  await button("Clear filters").click();
  await page.setViewportSize({ width: 1100, height: 760 });
  await filter("Status", ["Working", "Failed"], 3);
  await filter("Project", ["Relay"], 1);
  await rows.getByRole("link", { name: /Send reminders/ }).click();
  await page.waitForURL(engine.base + "/tickets/2");
});
