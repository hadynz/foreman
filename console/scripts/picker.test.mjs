// Exercise the shared picker with a small provider catalogue and a running ticket. The development
// Engine has one fake model, so supply the catalogue and turn history at the API boundary.
import assert from "node:assert/strict";
import { test } from "node:test";
import { chromium } from "playwright";
import { shot, startEngine } from "./harness.mjs";

const agents = [
  { name: "claude", label: "Claude Code", source: "account", other_levels: { haiku: [] }, any_model: false, levels: ["low", "high", "max"], models: [
    { id: "claude-opus-4-6", label: "Opus 4.6", levels: ["high", "max"], default_level: "high" },
    { id: "claude-haiku-4-5", label: "Haiku 4.5", levels: [] },
    { id: "claude-sonnet-4-6", label: "Sonnet 4.6" },
    { id: "claude-opus-4-5", label: "Opus 4.5" },
    { id: "claude-sonnet-4-5", label: "Sonnet 4.5" },
  ] },
  { name: "codex", label: "Codex", source: "bundled", any_model: true, levels: ["medium", "xhigh"], models: [
    { id: "gpt-5.4", label: "GPT-5.4" },
  ] },
];

async function development(t) {
  const engine = await startEngine({ FACTORY_DEV: "1" });
  t.after(() => engine.stop());
  const browser = await chromium.launch();
  t.after(() => browser.close());
  const page = await browser.newPage();
  page.setDefaultTimeout(5000);
  const post = async (path, data) => {
    const response = await page.request.post(engine.base + path, { headers: { "X-Factory-Request": "1" }, data });
    assert.ok(response.ok(), path);
    return response.json();
  };
  await post("/api/setup/claim", {
    name: "Sam", password: "a long enough password", code: await engine.until("a setup code", engine.setupCode),
  });
  const { projects: [project] } = await post("/api/projects", { repos: ["kitchen"] });
  const { ticket } = await post("/api/tickets", { project_id: project.id, title: "Menu", wanted: "Write the menu.", start: false });
  return { page, ticket, post, base: engine.base };
}

/** The development Engine has an account for the fake agent alone. Say every provider is set up, as on a factory
    whose owner has signed each of them in. */
async function allSetUp(page) {
  for (const address of ["**/api/settings", "**/api/meta"]) {
    await page.route(address, async (route) => {
      if (route.request().method() !== "GET") return route.continue();
      try {
        const body = await (await route.fetch()).json();
        await route.fulfill({ json: { ...body, agents: body.agents.map((a) => ({ ...a, accounts: 1 })) } });
      } catch { /* a read still on its way as the journey ends and its Engine stops */ }
    });
  }
}

async function visit(t) {
  const { page, ticket, post, base } = await development(t);
  await page.route("**/api/meta", async (route) => {
    const response = await route.fetch();
    await route.fulfill({ json: { ...await response.json(), agents } });
  });
  const path = "/tickets/" + ticket.id;
  ticket.state = "working";
  ticket.routing = { difficulty: "hard", reason: "Standalone work", skipped: ["Codex has no usable account."], waiting: null };
  ticket.effective_pick = { agent: "claude", model: "opus", level: "low" };
  await page.route("**/api" + path, (route) => route.fulfill({ json: { ticket } }));
  return { page, ticket, url: base + path, notify: () => post("/api" + path + "/settings", { priority: !ticket.priority }) };
}

test("change the next turn, remember favourite models and supported reasoning across visits", async (t) => {
  const { page, ticket, url } = await visit(t);
  await page.route("**/api/tickets/*/settings", (route) => {
    ticket.pick = route.request().postDataJSON().pick;
    ticket.effective_pick = ticket.pick;
    return route.fulfill({ json: { ticket } });
  });
  await page.goto(url);
  await page.getByText("Ticket details", { exact: true }).click();
  const button = (name) => page.getByRole("button", { name, exact: typeof name === "string" });
  const radio = (name) => page.getByRole("radio", { name, exact: true });
  await button(/Agent.*opus.*Low/i).waitFor();
  const original = ticket.effective_pick;
  ticket.effective_pick = { agent: "claude", model: "haiku", level: null };
  await page.reload();
  await button(/Agent.*haiku/i).click();
  await choose(page, "Routing", "Exact model");
  await page.getByText("No reasoning settings.").waitFor();
  await button("Cancel").click();
  ticket.effective_pick = original;
  await page.reload();
  await button(/Agent.*opus.*Low/i).click();
  await choose(page, "Routing", "Exact model");
  await page.getByText("From checked accounts", { exact: true }).waitFor();
  assert.equal(await radio("Sonnet 4.5").count(), 0);
  await button("Show more").click();
  await radio("Sonnet 4.5").waitFor();
  await button("Show fewer").click();
  assert.equal(await radio("Sonnet 4.5").count(), 0);
  assert.equal(await page.getByText(/Changes apply to the next turn/).count(), 0);
  const search = page.getByRole("searchbox", { name: "Search models" });
  await search.fill("sonnet-4-5");
  await radio("Sonnet 4.5").waitFor();
  await search.fill("opus-4-6");
  await search.press("ArrowDown");
  assert.ok(await radio("Opus 4.6").evaluate((el) => document.activeElement === el));
  await page.keyboard.press("Space");
  assert.equal(await radio("Low").count(), 0);
  await radio("Max").click();
  await button("Add Opus 4.6 to favourites").click();
  await search.clear();
  await shot(page, "picker-desktop");
  await radio("Haiku 4.5").click();
  assert.equal(await radio("Max").count(), 0);
  await button("Favourites").click();
  assert.equal(await radio("Haiku 4.5").count(), 0);
  await radio("Claude Code · Opus 4.6").click();
  assert.ok(await radio("Max").isChecked());
  await button("Use this").click();
  await button(/Agent.*Opus 4.6.*Max/).waitFor();
  assert.deepEqual(ticket.pick, { agent: "claude", model: "claude-opus-4-6", level: "max" });

  await page.setViewportSize({ width: 375, height: 800 });
  await page.reload();
  await button(/Agent.*Opus 4.6.*Max/).click();
  await button("Codex").click();
  await page.getByText("Suggested models", { exact: true }).waitFor();
  await radio("GPT-5.4").click();
  await radio("Extra high").click();
  await shot(page, "picker-mobile");
  assert.ok(await page.getByRole("dialog").evaluate((el) => el.scrollWidth <= el.clientWidth));
  const custom = page.getByLabel("Custom model");
  await custom.pressSequentially("gpt-5.4-custom");
  assert.equal(await custom.inputValue(), "gpt-5.4-custom");
  await custom.fill(" custom-model ");
  await radio("Medium").click();
  await button("Use this").click();
  await button(/Agent.*custom-model.*Medium/).waitFor();
  assert.deepEqual(ticket.pick, { agent: "codex", model: "custom-model", level: "medium" });
  await page.reload();
  await button(/Agent.*custom-model/).click();
  await button("Favourites").click();
  await radio("Claude Code · Opus 4.6").click();
  assert.ok(await radio("Max").isChecked());
});

const classifier = { agent: "claude", model: "claude-haiku-4-5", level: null };

test("Automatic separates the assessment from the agent that will do the work", async (t) => {
  const { page, ticket, url, notify } = await visit(t);
  ticket.state = "ready";
  ticket.effective_pick = null;
  ticket.routing = {
    difficulty: null, reason: "Automatic will assess this work at start.", pick: null, skipped: [], waiting: null,
    classification: { status: "pending", pick: classifier, category: null, version: 1, failure: null, usage: null },
  };
  await page.goto(url);
  await page.getByText("Ticket details", { exact: true }).click();
  await page.getByText("Automatic will assess this work at start.").waitFor();

  ticket.routing.reason = "Automatic is assessing this work.";
  ticket.routing.classification.status = "assessing";
  await notify();
  await page.getByRole("status").filter({ hasText: "Automatic is assessing this work." }).waitFor();
  const agent = page.getByRole("button", { name: /Agent.*Automatic/ });
  assert.doesNotMatch(await agent.innerText(), /Claude Code/);
  await page.getByText(/Classifier.*Haiku 4.5/).waitFor();

  ticket.priority = !ticket.priority;
  ticket.effective_pick = { agent: "codex", model: "gpt-5.4", level: "medium" };
  ticket.routing = {
    ...ticket.routing, difficulty: "simple", reason: "A small, low-risk change.", pick: ticket.effective_pick,
    classification: { ...ticket.routing.classification, status: "classified", category: "minor" },
  };
  await notify();
  await page.getByText(/Simple.*A small, low-risk change/).waitFor();
  await page.getByText(/Classifier.*Haiku 4.5/).waitFor();
  const label = agent.locator('[data-slot="model-label"]');
  assert.equal(await label.count(), 1);
  assert.match(await label.innerText(), /^5\.4\s*Medium$/);
  assert.equal(await label.getByRole("img", { name: "Codex" }).count(), 1);
});

test("ticket activity keeps old sessions, turn settings and the reading position as work arrives", async (t) => {
  const { page, ticket, url, notify } = await visit(t);
  const at = ticket.created_at;
  const first = { id: 10, n: 1, started_at: at, ended_at: at, agent: "claude", model: "opus",
    model_seen: "claude-opus-4-6", level: "high", level_seen: "max", end_reason: "needs_owner", reply: null };
  ticket.routing.reason = "Standalone work. Used saved order because Codex allowance was unavailable.";
  const second = { ...first, routing: { difficulty: "normal",
    reason: "Implementation from a completed plan. Assessment timed out. Codex had 45% left and Claude Code had 12%.",
    classification: { status: "fallback", pick: classifier, category: null, version: 1, failure: "timeout", usage: null },
    skipped: ["Claude Code was on hold."], waiting: null, pick: { agent: "codex", model: "gpt-5.4", level: "medium" } }, id: 11, n: 2, agent: "codex", model: "gpt-5.4", model_seen: null,
    level: "medium", level_seen: null, end_reason: "", ended_at: null, reply: "Use green." };
  ticket.sessions = [
    { id: 1, state: "failed", agent: "claude", turns: [], end_reason: "Could not start" },
    { id: 2, state: "working", agent: "codex", turns: [first, second] },
  ];
  const events = [
    { id: 1, at, turn_id: 10, type: "message", text: "Pick a colour." },
    { id: 2, at, turn_id: 10, type: "tool", name: "Interrupted", tool_id: "a", status: "started" },
    { id: 3, at, turn_id: 10, type: "ended", reason: "completed" },
    { id: 4, at, turn_id: 11, type: "tool", name: "Build", tool_id: "a", status: "started" },
    { id: 5, at, turn_id: 11, type: "tool", name: "Tests", tool_id: "b", status: "started" },
    { id: 6, at, turn_id: 11, type: "tool", name: "Build", tool_id: "a", status: "failed" },
    ...Array.from({ length: 60 }, (_, i) => ({ id: i + 7, at, turn_id: 11, type: "tool", name: "Step " + i })),
  ];
  await page.route("**/api/sessions/*/events?*", (route) => {
    const { pathname, searchParams } = new URL(route.request().url());
    const old = pathname.includes("/1/");
    const all = old ? [{ id: 1, at, turn_id: null, type: "message", text: "Earlier attempt" }] : events;
    return route.fulfill({ json: { events: all.filter((e) => e.id > Number(searchParams.get("after"))),
      turns: ticket.sessions[old ? 0 : 1].turns } });
  });
  await page.goto(url);
  await page.getByText("Ticket details", { exact: true }).click();
  await page.locator("#ticket-activity > summary").click();
  const activity = page.getByRole("list", { name: "Activity", exact: true });
  await activity.getByText("Step 59").waitFor();
  await activity.getByText("Earlier attempt").waitFor();
  await activity.getByText(/Normal.*Implementation from a completed plan/).waitFor();
  await activity.getByText(/Assessment timed out/).waitFor();
  await activity.getByText(/Codex had 45% left and Claude Code had 12%/).waitFor();
  await page.getByText(/Used saved order because Codex allowance was unavailable/).waitFor();
  await activity.getByText(/Classifier.*Haiku 4.5/).waitFor();
  await activity.getByText(/Claude Code was on hold/).waitFor();
  await page.getByText(/Hard.*Standalone work/).waitFor();
  await page.getByText(/Codex has no usable account/).waitFor();
  assert.match(await activity.innerText(), /Earlier attempt.*Opus 4.6.*Max.*Pick a colour.*Use green.*5.4.*Medium.*Step 59/s);
  await activity.getByText(/Requested.*5.4/).waitFor();
  await activity.getByText(/Waited for your reply/).waitFor();
  await activity.getByText(/Reported.*Opus 4.6.*Max/).waitFor();
  assert.equal(await activity.getByRole("img", { name: "Completed" }).count(), 0);
  await activity.getByText(/Requested.*opus.*High/i).waitFor();
  assert.equal(await activity.locator('[data-slot="model-label"] button').count(), 0);
  const checkTool = async (name, status) => {
    const rows = activity.getByRole("listitem").filter({ has: page.getByText(name, { exact: true }) });
    assert.equal(await rows.count(), 1, name);
    if (status === "Completed") assert.equal(await rows.getByRole("img").count(), 0, name);
    else assert.equal(await rows.getByRole("img").getAttribute("aria-label"), status, name);
  };
  await checkTool("Interrupted", "Unknown");
  await checkTool("Build", "Failed");
  const failed = activity.getByRole("listitem").filter({ has: page.getByText("Build", { exact: true }) });
  assert.notEqual(await failed.evaluate((row) => getComputedStyle(row).backgroundColor), "rgba(0, 0, 0, 0)");
  await checkTool("Tests", "Running");
  await checkTool("Step 59", "Unknown");
  const atEnd = () => activity.evaluate((el) => Math.abs(el.scrollHeight - el.clientHeight - el.scrollTop) < 2);
  assert.ok(await atEnd());
  await activity.evaluate((el) => {
    el.scrollTop = 0;
    // Deliver the scroll before a live refresh can arrive in the same frame.
    el.dispatchEvent(new Event("scroll"));
  });
  const jump = page.getByRole("button", { name: "Jump to latest" });
  await jump.waitFor();
  events.push({ id: 67, at, turn_id: 11, type: "tool", name: "Tests", tool_id: "b", status: "completed" });
  events.push({ id: 68, at, turn_id: 11, type: "message", text: "More work" });
  await notify();
  await activity.getByText("More work").waitFor();
  await checkTool("Tests", "Completed");
  assert.equal(await activity.getByText("More work").locator("..").getByLabel("Running").count(), 0);
  assert.equal(await activity.evaluate((el) => el.scrollTop), 0);
  await shot(page, "ticket-activity");
  await jump.click();
  assert.ok(await atEnd());
  events.push({ id: 69, at, turn_id: 11, type: "message", text: "Still working" });
  ticket.priority = true;
  await notify();
  await activity.getByText("Still working").waitFor();
  assert.ok(await atEnd());

  // The events feed can report an end before the ticket state refreshes.
  events.push({ id: 70, at, turn_id: 11, type: "tool", name: "No result", tool_id: "c", status: "started" });
  events.push({ id: 71, at, turn_id: 11, type: "ended", reason: "stopped" });
  ticket.priority = false;
  await notify();
  await activity.getByText("Turn ended: stopped").waitFor();
  await checkTool("No result", "Unknown");
  assert.equal(await activity.getByLabel("Running", { exact: true }).count(), 0);
});

async function choose(page, field, value) {
  await page.getByRole("combobox", { name: field, exact: true }).click();
  await page.getByRole("option", { name: value, exact: true }).click();
}

test("model routing keeps mappings separate from order and explains fallback on a live ticket", async (t) => {
  const { page, ticket, base } = await development(t);
  const routes = async () => (await (await page.request.get(base + "/api/settings")).json()).settings.model_routing;
  const original = await routes();
  await allSetUp(page);
  await page.goto(base + "/setup/model-routing");
  const button = (name) => page.getByRole("button", { name, exact: typeof name === "string" });
  const radio = (name) => page.getByRole("radio", { name, exact: true });
  for (const name of ["Simple", "Normal", "Hard", "Premium"]) {
    await page.getByRole("heading", { name, exact: true }).waitFor();
    // Premium starts with no provider, so there is nothing to choose among yet.
    const mode = page.getByRole("combobox", { name: name + " routing" });
    if (name === "Premium") assert.equal(await mode.count(), 0);
    else assert.equal(await mode.innerText(), "Saved order");
  }
  const assess = page.getByRole("switch", { name: "Assess ticket difficulty" });
  await page.getByText(/ticket text.*Simple.*another provider.*allowance/).waitFor();
  await page.getByText("Which accounts can assess tickets?").click();
  await page.getByText(/Claude Code.*Codex API keys.*specific model.*ChatGPT subscriptions.*tools/).waitFor();
  assert.ok(await assess.isChecked());
  const saved = page.waitForResponse((r) => r.url().endsWith("/api/settings") && r.request().method() === "POST");
  await assess.click();
  assert.deepEqual((await saved).request().postDataJSON(), { classify_tickets: false });
  await page.reload();
  assert.ok(!(await assess.isChecked()));
  await button("Add provider to Hard").waitFor();
  assert.equal(await button(/Choose model/).count(), 0);
  await shot(page, "routing-desktop", { animations: "disabled" });
  await choose(page, "Hard routing", "Most allowance left");
  const mode = page.getByRole("combobox", { name: "Hard routing" });
  await mode.getByText("Most allowance left").waitFor();
  await button("Add provider to Hard").click();
  const picker = page.getByRole("dialog", { name: "Add provider to Hard", exact: true });
  await picker.getByRole("searchbox", { name: "Search models" }).waitFor();
  assert.equal(await picker.getByRole("button", { name: "Fake agent" }).count(), 0);
  await button("Codex").click();
  await page.getByLabel("Custom model").fill("custom-model");
  await radio("Extra high").click();
  await button("Add provider").click();
  await button("Move Codex up in Hard").click();
  await button("Move Fake agent up in Hard").waitFor();
  assert.deepEqual((await routes()).hard.order, ["codex", "fake"]);
  assert.deepEqual((await routes()).normal, original.normal);
  assert.equal((await routes()).hard.mode, "allowance");

  await page.goto(base + "/tickets/" + ticket.id);
  await button(/Agent.*Automatic.*Fake agent/).waitFor();
  await page.getByText(/Skipped.*codex/i).waitFor();
  await button(/Agent.*Automatic/).click();
  await choose(page, "Routing", "Premium");
  await choose(page, "Provider", "Fake agent");
  await button("Use this").click();
  await page.getByRole("alert").filter({ hasText: /premium mapping/i }).waitFor();
  await choose(page, "Routing", "Hard");
  await page.getByText("Use model routing", { exact: true }).waitFor();
  await choose(page, "Provider", "Codex");
  await button("Use this").click();
  await button(/Agent.*Hard.*Codex only/).click();
  await choose(page, "Routing", "Automatic");
  await button("Use this").click();
  await button(/Agent.*Automatic.*Fake agent/).waitFor();

  await page.goto(base + "/setup/model-routing");
  await mode.getByText("Most allowance left").waitFor();
  await button("Remove Codex from Hard").click();
  await button(/Hard.*Codex.*custom-model/).waitFor({ state: "hidden" });
  assert.deepEqual((await routes()).hard.mappings.codex, { agent: "codex", model: "custom-model", level: "xhigh" });
  await button("Add provider to Hard").click();
  await button("Codex").click();
  assert.equal(await page.getByLabel("Custom model").inputValue(), "custom-model");
  assert.ok(await radio("Extra high").isChecked());
  await button("Add provider").click();
  await button(/Hard.*Codex.*custom-model/).click();
  await radio("Medium").click();
  await button("Use this").click();
  await button(/Hard.*Codex.*custom-model.*Medium/).waitFor();
  assert.deepEqual((await routes()).hard.order, ["fake", "codex"]);
  assert.equal((await routes()).hard.mappings.codex.level, "medium");
  await button(/Hard.*Codex.*custom-model/).click();
  await button("Clear mapping").click();
  // The picker closes once the Engine has answered, so the route read next is the saved one.
  await page.getByRole("dialog", { name: "Hard · Codex", exact: true }).waitFor({ state: "hidden" });
  await button(/Hard.*Codex.*custom-model/).waitFor({ state: "hidden" });
  assert.deepEqual((await routes()).hard, { ...original.hard, mode: "allowance" });
  await page.setViewportSize({ width: 375, height: 800 });
  await choose(page, "Hard routing", "Saved order");
  await mode.getByText("Saved order").waitFor();
  assert.deepEqual((await routes()).hard, original.hard);
  assert.ok(await page.getByRole("dialog", { name: "Settings" }).evaluate((el) => el.scrollWidth <= el.clientWidth));
  await page.goto(base + "/setup/history");
  const changes = page.getByRole("list", { name: "Changes: Today" });
  await changes.getByText(/Hard.*custom-model.*Extra high/).first().waitFor();
  assert.match(await changes.innerText(), /classify tickets.*on to off/);
  assert.match(await changes.getByRole("listitem").first().innerText(), /Hard.*Most allowance left.*to Saved order/s);
  assert.doesNotMatch(await changes.innerText(), /"mappings"/);
});

test("model routing offers only the providers that have an account", async (t) => {
  const { page, base } = await development(t);
  await page.goto(base + "/setup/model-routing");
  const button = (name) => page.getByRole("button", { name, exact: true });
  await page.getByRole("heading", { name: "Premium", exact: true }).waitFor();
  // The fake agent is the only provider set up. Hard has it already, so nothing is left to add there.
  assert.equal(await button("Add provider to Hard").count(), 0);
  await button("Add provider to Premium").click();
  const picker = page.getByRole("dialog", { name: "Add provider to Premium", exact: true });
  await picker.getByRole("button", { name: "Fake agent" }).waitFor();
  for (const name of ["Codex", "Claude Code"]) assert.equal(await picker.getByRole("button", { name }).count(), 0);
});

test("a draft can request a mapped provider outside the order and follows subsequent settings changes", async (t) => {
  const { page, base, post } = await development(t);
  await page.goto(base + "/setup/model-routing");
  const button = (name) => page.getByRole("button", { name, exact: typeof name === "string" });
  await page.setViewportSize({ width: 375, height: 800 });
  await button("Add provider to Premium").click();
  await button("Fake agent").click();
  assert.equal(await page.locator('[data-slot="responsive-dialog-header"]').count(), 0);
  await button("Cancel").click();
  assert.equal(await button(/Remove .* from Premium/).count(), 0);
  await page.getByRole("dialog", { name: "Add provider to Premium" }).waitFor({ state: "hidden" });
  await shot(page, "routing-mobile", { animations: "disabled" });
  await button("Add provider to Premium").click();
  await button("Fake agent").click();
  await page.getByRole("radio", { name: "Default model", exact: true }).click();
  await button("Add provider").click();
  await button(/Premium.*Fake agent.*Default model/).waitFor();
  await button("Remove Fake agent from Premium").click();
  await button("Remove Fake agent from Premium").waitFor({ state: "hidden" });
  await page.goto(base + "/tickets/new");
  await page.getByLabel("Title").fill("New menu");
  await page.getByLabel("What is wanted").fill("Write another menu.");
  await button(/Agent.*Automatic/).click();
  await choose(page, "Routing", "Premium");
  await choose(page, "Provider", "Fake agent");
  await button("Use this").click();
  await button("Save as draft").click();
  await page.waitForURL(/\/tickets\/\d+$/);
  await button(/Agent.*Premium.*Fake agent only.*Default model/).waitFor();
  const { settings } = await (await page.request.get(base + "/api/settings")).json();
  settings.model_routing.premium.mappings = {};
  await post("/api/settings", { model_routing: settings.model_routing });
  await page.getByText(/Configure a Premium mapping for fake/i).waitFor();
  await button(/Agent.*Premium.*Fake agent only/).click();
  await choose(page, "Routing", "Automatic");
  await button("Use this").click();
  await page.getByText(/Hard.*No eligible Simple classifier/).waitFor();
  await button(/Agent.*Automatic.*Fake agent/).waitFor();
});

test("routing shows compact provider marks and names on desktop and mobile", async (t) => {
  const { page, base, post } = await development(t);
  const fable = { agent: "claude", model: "claude-fable-5-2", level: "high" };
  const astra = { agent: "codex", model: "gpt-6.3-astra", level: "high" };
  const route = (...picks) => ({
    order: picks.map((p) => p.agent), mappings: Object.fromEntries(picks.map((p) => [p.agent, p])),
  });
  await post("/api/settings", { model_routing: {
    simple: route(classifier),
    normal: route({ ...astra, level: "medium" }, { agent: "claude", model: "claude-sonnet-4-6", level: "medium" }),
    hard: route(fable, astra), premium: route(),
  } });
  await page.emulateMedia({ colorScheme: "dark", reducedMotion: "reduce" });
  await allSetUp(page);
  await page.goto(base + "/setup/model-routing");
  const hard = page.getByRole("region", { name: "Hard", exact: true });
  const labels = hard.locator('[data-slot="model-label"]');
  await labels.first().waitFor();
  assert.equal(await labels.count(), 2);
  assert.match(await labels.nth(0).innerText(), /^Fable 5\.2\s*High$/);
  assert.match(await labels.nth(1).innerText(), /^6\.3 Astra\s*High$/);
  assert.equal(await hard.getByRole("img", { name: "Claude Code" }).count(), 1);
  assert.equal(await hard.getByRole("img", { name: "Codex" }).count(), 1);
  const premium = page.getByRole("region", { name: "Premium", exact: true });
  assert.equal(await premium.getByRole("button").count(), 1);
  await choose(page, "Hard routing", "Most allowance left");
  await hard.getByText("Most allowance left", { exact: true }).waitFor();
  await shot(page, "routing-configured", { animations: "disabled" });
  const add = premium.getByRole("button", { name: "Add provider to Premium" });
  const box = await add.boundingBox();
  assert.ok(box.height <= 24 && box.width <= 62);
  assert.ok(await add.evaluate((el) => getComputedStyle(el).backgroundColor === getComputedStyle(el.closest('[role="dialog"]')).backgroundColor));
  await add.click();
  const popup = page.getByRole("dialog", { name: "Add provider to Premium" });
  await popup.getByRole("searchbox").waitFor();
  assert.equal(await popup.locator('[data-slot="responsive-dialog-header"]').count(), 0);
  assert.equal(await popup.getAttribute("aria-describedby"), null);
  await popup.evaluate((el) => Promise.all(el.getAnimations().map((a) => a.finished)));
  const panel = await popup.boundingBox();
  assert.ok(Math.abs(panel.y + panel.height - box.y + 4) < 2 || Math.abs(panel.y - box.y - box.height - 4) < 2);
  assert.ok(panel.width < 600 && panel.x >= 0 && panel.x + panel.width <= 1280);
  await shot(page, "routing-popup", { animations: "disabled" });
  await page.keyboard.press("Escape");
  await popup.waitFor({ state: "hidden" });
  await add.and(page.locator(":focus")).waitFor();
  await add.click();
  await popup.getByRole("searchbox").waitFor();
  const outside = page.locator('[data-slot="dialog-overlay"]').last();
  assert.equal(await outside.evaluate((el) => getComputedStyle(el).backgroundColor), "rgba(0, 0, 0, 0)");
  await outside.click({ position: { x: 5, y: 5 } });
  await popup.waitFor({ state: "hidden" });
  await add.waitFor();
  await page.setViewportSize({ width: 375, height: 812 });
  await page.emulateMedia({ colorScheme: "light", reducedMotion: "reduce" });
  await shot(page, "routing-small", { animations: "disabled" });
  for (const width of [375, 320, 768]) {
    await page.setViewportSize({ width, height: 812 });
    assert.ok(await hard.evaluate((el) => el.scrollWidth <= el.clientWidth), "Fits width " + width);
  }
});

test("a live refresh cannot overwrite the mapping behind an open Add dialog", async (t) => {
  const { page, base, post } = await development(t);
  const routes = async () => (await (await page.request.get(base + "/api/settings")).json()).settings.model_routing;
  const initial = await routes();
  initial.premium.mappings.codex = { agent: "codex", model: "old-model", level: "high" };
  await post("/api/settings", { model_routing: initial });
  await allSetUp(page);
  await page.goto(base + "/setup/model-routing");
  const button = (name) => page.getByRole("button", { name, exact: true });
  await button("Add provider to Premium").click();
  await button("Codex").click();
  assert.equal(await page.getByLabel("Custom model").inputValue(), "old-model");

  // Another owner adds Claude and edits the saved Codex mapping while the dialog is open.
  initial.premium.mode = "allowance";
  initial.premium.order.push("claude");
  initial.premium.mappings.claude = classifier;
  initial.premium.mappings.codex.model = "updated-model";
  await post("/api/settings", { model_routing: initial });
  await button("Claude Code").waitFor({ state: "hidden" });
  await button("Add provider").click();
  await page.getByText(/This route changed/).waitFor();
  assert.deepEqual((await routes()).premium, initial.premium);
  await button("Cancel").click();
  await button("Add provider to Premium").click();
  await button("Codex").click();
  assert.equal(await page.getByLabel("Custom model").inputValue(), "updated-model");
  await button("Clear mapping").click();
  await page.getByRole("dialog", { name: "Add provider to Premium" }).waitFor({ state: "hidden" });
  assert.deepEqual((await routes()).premium, { mode: "allowance", order: ["claude"], mappings: { claude: classifier } });
});

test("provider accounts show usage and limits on desktop and mobile without treating missing data as zero", async (t) => {
  const { page, base } = await development(t);
  const at = (minutes) => new Date(Date.now() + minutes * 60000).toISOString();
  const observed_at = at(-3);
  const short = { window: "five_hour", label: "Current session", remaining: 100, resets_at: at(90) };
  const weekly = { window: "seven_day", label: "Weekly limits", remaining: 50, resets_at: at(3 * 1440) };
  const common = { agent: "claude", agent_label: "Claude Code", kind: "subscription", ok: true, checked_at: observed_at };
  const accounts = [
    { ...common, id: 1, label: "Work plan", allowance: { observed_at, windows: [short, weekly] } },
    { ...common, id: 2, agent: "codex", agent_label: "Codex", label: "Personal",
      allowance: { observed_at, windows: [{ ...short, remaining: 71.5 }, { ...weekly, remaining: 20 }] } },
    { ...common, id: 3, label: "Backup", held_until: at(10), allowance: { observed_at, windows: [{ ...short, remaining: 0 }, { ...weekly, remaining: null, resets_at: null }] } },
    { ...common, id: 9, label: "Daily plan", agent: "example", agent_label: "Example AI",
      allowance: { observed_at, windows: [{ window: "day", label: "Daily requests", remaining: 10, resets_at: at(120) }] } },
    { ...common, id: 4, label: "Office key", kind: "api_key", allowance: null },
    { ...common, id: 5, label: "New plan", allowance: null },
    { ...common, id: 6, label: "Held plan", held_until: at(10), allowance: null },
    { ...common, id: 7, label: "Expired plan", ok: false, message: "Sign in again.", allowance: null },
    { ...common, id: 8, label: "Pending plan", ok: false, checked_at: null, allowance: null },
  ];
  await page.route("**/api/accounts", (route) => route.fulfill({ json: { accounts, agents: [] } }));
  let checks = 0;
  const checkResult = Promise.withResolvers();
  await page.route("**/api/accounts/1/check", async (route) => {
    checks++;
    await checkResult.promise;
    await route.fulfill({ json: { account: accounts[0] } });
  });
  for (const [path, width] of [["/setup/providers", 1280], ["/setup/providers", 768], ["/setup/providers", 375], ["/agents", 1024], ["/agents", 320]]) {
    await page.setViewportSize({ width, height: 860 });
    await page.emulateMedia({ colorScheme: width === 375 ? "dark" : "light", reducedMotion: "reduce" });
    await page.goto(base + path);
    const list = page.getByRole("list", { name: "Provider accounts" });
    const row = (label) => list.getByRole("listitem").filter({ hasText: label });
    const work = row("Work plan");
    await work.waitFor();
    assert.doesNotMatch(await list.innerText(), /Answers|Does not answer|Usage and limits/);
    const dot = (account) => row(account).locator('[data-slot="status-dot"]');
    assert.match(await dot("Work plan").getAttribute("title"), /Check passed.*Usage updated 3m ago/);
    assert.match(await dot("Expired plan").getAttribute("title"), /Check failed/);
    assert.equal(await dot("Pending plan").getAttribute("title"), "Not checked");
    if (path === "/setup/providers") await row("Expired plan").getByText("Sign in again.").waitFor();
    async function meter(account, name, used) {
      const bar = row(account).getByRole("meter", { name, exact: true });
      assert.equal(await bar.getAttribute("aria-valuenow"), String(used));
      await row(account).getByText(used + "% used", { exact: true }).waitFor();
      const { width, fill } = await bar.evaluate((el) => ({
        width: el.getBoundingClientRect().width, fill: el.firstElementChild.getBoundingClientRect().width,
      }));
      assert.ok(width > 0 && Math.abs(fill - width * used / 100) < 1);
    }
    for (const [account, provider] of [["Work plan", "Claude Code"], ["Personal", "Codex"], ["Office key", "Claude Code"]]) {
      assert.equal(await row(account).getByRole("img", { name: provider, exact: true }).count(), 1);
    }
    const daily = row("Daily plan");
    assert.match(await daily.innerText(), /Daily plan.*Example AI/s);
    assert.equal(await daily.locator("svg.lucide-bot").count(), 1);
    assert.doesNotMatch(await daily.innerText(), /Current session|Weekly limits/);
    assert.equal(await daily.getByRole("meter").count(), 1);
    await meter("Daily plan", "Daily requests", 90);
    await meter("Work plan", "Current session", 0);
    await meter("Work plan", "Weekly limits", 50);
    await meter("Personal", "Current session", 28.5);
    await meter("Personal", "Weekly limits", 80);
    assert.doesNotMatch(await work.innerText(), /Near limit|Limit reached/);
    const fillColor = (account, name) => row(account).getByRole("meter", { name, exact: true })
      .evaluate((bar) => getComputedStyle(bar.firstElementChild).backgroundColor);
    const normal = await fillColor("Work plan", "Weekly limits");
    const near = await fillColor("Personal", "Weekly limits");
    const reached = await fillColor("Backup", "Current session");
    assert.equal(new Set([normal, near, reached]).size, 3);
    assert.equal(await fillColor("Daily plan", "Daily requests"), near);
    const textColor = (account, text) => row(account).getByText(text, { exact: true })
      .evaluate((el) => getComputedStyle(el).color);
    assert.equal(await textColor("Personal", "Near limit"), near);
    assert.equal(await textColor("Backup", "Limit reached"), reached);
    for (const window of [short, weekly]) {
      const reset = work.locator('time[datetime="' + window.resets_at + '"]');
      const day = await reset.evaluate((el) => new Date(el.dateTime).toLocaleDateString(undefined, { weekday: "short" }));
      assert.ok((await reset.innerText()).includes(day));
    }
    await meter("Backup", "Current session", 100);
    assert.equal(await row("Backup").getByRole("meter").count(), 1);
    await row("Backup").getByText("Weekly limits").waitFor();
    await row("Backup").getByText("Unavailable", { exact: true }).waitFor();
    await row("Backup").getByText(/Waiting out a usage limit/).waitFor();
    const hold = row("Held plan").getByText(/Waiting out a usage limit/);
    assert.equal(await hold.evaluate((el) => getComputedStyle(el).color), reached);
    assert.equal(await row("Held plan").getByRole("meter").count(), 0);
    for (const account of ["Office key", "New plan"]) {
      assert.equal(await row(account).getByRole("meter").count(), 0);
    }
    assert.doesNotMatch(await row("Office key").innerText(), /unavailable/i);
    assert.match(await row("Office key").innerText(), /API key/);
    assert.match(await row("New plan").innerText(), /Usage unavailable/);
    assert.doesNotMatch(await row("Held plan").innerText(), /unavailable/i);
    assert.ok(await list.evaluate((el) => el.scrollWidth <= el.clientWidth));
    const visible = (locator) => locator.evaluate((el) => el.checkVisibility({ opacityProperty: true }));
    const updated = work.getByText(/^Checked .*Usage updated 3m ago/);
    const reset = work.locator('time[datetime="' + weekly.resets_at + '"]');
    await page.mouse.move(0, 0);
    const compact = width < 640 || width === 768; // the Settings sidebar leaves a narrow column
    assert.equal(await visible(reset), compact);
    assert.equal(await visible(updated), compact);
    assert.ok(await work.getByText("Work plan", { exact: true }).evaluate((el) => el.clientWidth >= el.scrollWidth));
    assert.ok(await work.getByText("Subscription", { exact: true }).evaluate((el) =>
      el.parentElement.clientWidth >= el.parentElement.scrollWidth));
    assert.ok(await visible(row("Personal").locator('time[datetime="' + weekly.resets_at + '"]')));
    assert.ok(await visible(row("Backup").locator('time[datetime="' + short.resets_at + '"]')));
    await shot(page, "allowance-" + width, { animations: "disabled" });
    if (width === 1280) {
      const check = work.getByRole("button", { name: "Check Work plan", exact: true });
      const remove = work.getByRole("button", { name: "Remove Work plan", exact: true });
      assert.equal(await check.innerText(), "");
      assert.equal(await remove.innerText(), "");
      assert.ok(await check.locator("svg.lucide-activity").count());
      assert.ok(await remove.locator("svg.lucide-trash-2").count());
      await work.hover();
      assert.ok(await visible(updated) && await visible(reset));
      await shot(page, "allowance-hover", { animations: "disabled" });
      await page.mouse.move(0, 0);
      await check.focus();
      assert.ok(await visible(updated) && await visible(reset));
      await page.getByRole("tooltip").filter({ hasText: /allowance/ }).waitFor();
      await page.keyboard.press("Tab");
      assert.ok(await remove.evaluate((el) => el === document.activeElement));
      await page.keyboard.press("Enter");
      await page.getByRole("dialog", { name: "Remove Work plan?" }).getByRole("button", { name: "Keep" }).click();
      assert.equal(checks, 0);
      const response = page.waitForResponse("**/api/accounts/1/check");
      await check.click();
      assert.ok(await check.isDisabled() && await remove.isDisabled());
      assert.equal(await check.getAttribute("aria-busy"), "true");
      checkResult.resolve();
      await response;
      assert.equal(checks, 1);
    }
    if (path === "/agents" && width >= 640) {
      await work.focus();
      assert.ok(await visible(updated) && await visible(reset));
    }
  }
  // A large touch display also needs the times without hovering.
  const tablet = await page.context().browser().newPage({
    hasTouch: true, viewport: { width: 1024, height: 768 }, storageState: await page.context().storageState(),
  });
  tablet.setDefaultTimeout(5000);
  await tablet.route("**/api/accounts", (route) => route.fulfill({ json: { accounts, agents: [] } }));
  await tablet.goto(base + "/setup/providers");
  const work = tablet.getByRole("listitem").filter({ hasText: "Work plan" });
  assert.ok(await work.locator("time").first().evaluate((el) => el.checkVisibility({ opacityProperty: true })));
  await work.getByRole("button", { name: "Remove Work plan" }).tap();
  await tablet.getByRole("button", { name: "Keep" }).tap();
  await work.waitFor();
});
