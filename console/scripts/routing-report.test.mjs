// Supply a fixed history at the report boundary. The ticket page and project picker use the real Engine.
import assert from "node:assert/strict";
import { test } from "node:test";
import { chromium } from "playwright";
import { shot, startEngine } from "./harness.mjs";

test("Routing follows the first choice through filters, matching tickets and back, even without optional modules", async (t) => {
  const engine = await startEngine({ FACTORY_DEV: "1" });
  t.after(() => engine.stop());
  const browser = await chromium.launch();
  t.after(() => browser.close());
  const page = await browser.newPage();
  page.setDefaultTimeout(5000);
  async function post(path, data) {
    const response = await page.request.post(engine.base + path, { headers: { "X-Factory-Request": "1" }, data });
    assert.ok(response.ok(), path);
    return response.json();
  }
  await post("/api/setup/claim", {
    name: "Sam", password: "a long enough password", code: await engine.until("a setup code", engine.setupCode),
  });
  for (const name of ["machines", "browser", "reviews", "ideas"]) {
    await post("/api/modules/" + name, { enabled: false });
  }
  const { projects: [project] } = await post("/api/projects", { repos: ["kitchen"] });
  const { ticket } = await post("/api/tickets", { project_id: project.id, title: "Menu", wanted: "Ask a question about the menu.", start: true });
  const main = page.getByRole("main");
  const link = (name) => main.getByRole("link", { name });
  const group = (name) => main.getByRole("radio", { name });
  const back = link("Back to report");
  const period = main.getByRole("combobox", { name: "Period" });
  const noOverflow = async () => assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
  await page.goto(engine.base + "/activity");
  const record = page.getByRole("group", { name: "Activity & reports" });
  await record.getByRole("link", { name: "Activity" }).waitFor();
  const routing = record.getByRole("link", { name: "Routing report", exact: true });
  assert.equal(await routing.count(), 1);
  await engine.until("a recorded start", async () => {
    const response = await page.request.get(engine.base + "/api/routing-report");
    assert.ok(response.ok());
    return (await response.json()).total.tickets === 1;
  });
  await routing.click();
  await link(/Tickets started.*1/).click();
  await link(/Menu/).waitFor();
  await shot(page, "routing-real");

  const empty = { tickets: 0, done: 0, retried: 0, tokens: null, median_seconds: null, missing_usage: 0, incomplete_time: 0 };
  const total = { tickets: 2, done: 1, retried: 1, tokens: 4321, median_seconds: 125, missing_usage: 1, incomplete_time: 1 };
  const first = { pick: { agent: "claude", model: "test-model", level: "high" }, model_requested: false, level_requested: true };
  const modelKey = "model:claude/test-model + high";
  const groups = {
    difficulty: ["Simple", "Normal", "Hard", "Premium"].map((label, i) => ({
      ...(i ? empty : total), label, key: "tier:" + label, pick: null, model_requested: false, level_requested: false,
    })),
    provider: [{ ...total, ...first, pick: { agent: "claude", model: null, level: null }, key: "provider:claude", label: "Claude" }],
    model: [{ ...total, ...first, key: modelKey, label: "test-model" }],
  };
  const decisions = {
    assessed: { count: 1, known: 2 }, overridden: { count: 1, known: 1 },
    fallback: { count: 0, known: 0 }, workflow: { count: 0, known: 2 },
  };
  const item = {
    ...first, id: ticket.id, title: ticket.title, key: ticket.key, project: project.name, state: "done", difficulty: "Simple",
    assessed_difficulty: "Hard", started_at: ticket.created_at, tokens: 4321, partial_usage: false, working_seconds: 125,
    incomplete_time: false, retried: true,
  };
  let fail = false;
  let query;
  await page.route("**/api/routing-report**", (route) => {
    assert.equal(route.request().method(), "GET");
    query = new URL(route.request().url()).searchParams;
    if (fail) return route.fulfill({ status: 503, json: { error: { message: "History unavailable." } } });
    const filter = query.get("filter");
    const number = Number(query.get("page") ?? 1);
    const none = query.get("days") === "90";
    const matches = filter === "fallback" ? 0 : filter === modelKey || filter === "all" ? 2 : filter ? 1 : 0;
    const newest = { ...item, id: 100, key: "T-100", title: "Newer ticket", state: "working",
      retried: false, tokens: null, working_seconds: null, incomplete_time: true, assessed_difficulty: null };
    return route.fulfill({ json: {
      from: "2026-11-24", to: "2026-12-23", timezone: "NZDT (+13:00)", total: none ? empty : total,
      groups: none ? [] : groups[query.get("by") ?? "difficulty"], decisions: none
        ? Object.fromEntries(Object.keys(decisions).map((key) => [key, { count: 0, known: 0 }])) : decisions,
      matches, page: number, page_size: 1, items: matches ? [matches === 2 && number === 1 ? newest : item] : [],
    } });
  });

  await page.goto(engine.base + "/routing");
  await link(/Tickets started.*2/).waitFor();
  assert.equal(query.get("filter"), null);
  assert.equal(query.get("days"), "30");
  await link(/Done.*50%.*1 of 2/).waitFor();
  await link(/Tokens used.*partial/i).waitFor();
  await link(/Simple.*50%.*2m 5s/).waitFor();
  await link(/Premium.*—/).waitFor();
  await link(/Owner overrides.*1 of 2/).waitFor();
  await link(/Provider fallbacks.*unavailable/i).waitFor();
  await shot(page, "routing");
  await link(/Provider fallbacks/).click();
  await main.getByText("Decision history unavailable for these tickets.").waitFor();
  assert.equal(await main.getByText("No matching tickets.").count(), 0);
  await back.click();
  await period.click();
  await page.getByRole("option", { name: "Last 7 days" }).click();
  await main.getByRole("button", { name: "Project: All projects" }).click();
  await page.getByRole("option", { name: project.name }).click();
  await page.getByRole("option", { name: project.name }).waitFor({ state: "detached" });
  await link(/Simple.*50%/).waitFor();
  assert.equal(query.get("project_id"), String(project.id));
  // The radio group changes on focus while the arrow key is still held.
  await group("Difficulty").focus();
  await page.keyboard.down("ArrowRight");
  await link(/Claude/).waitFor();
  await page.keyboard.up("ArrowRight");
  assert.equal(query.get("by"), "provider");
  await page.keyboard.down("ArrowRight");
  const model = link(/test-model.*High.*reasoning requested/i);
  await model.waitFor();
  await page.keyboard.up("ArrowRight");
  await model.press("Enter");
  await link(/Newer ticket/).waitFor();
  assert.equal(query.get("filter"), modelKey);
  assert.equal(query.get("project_id"), String(project.id));
  assert.equal(query.get("days"), "7");
  assert.equal(await group("Model").count(), 0);
  await link("Next").click();
  const result = link(/Menu/);
  await result.waitFor();
  assert.match(await result.innerText(), /Hard.*Simple/s);
  assert.match(await result.innerText(), /Retried/);
  assert.equal(query.get("page"), "2");
  const saved = page.url();
  await result.click();
  await page.getByRole("heading", { name: ticket.title, exact: true }).waitFor();
  await page.goBack();
  await result.waitFor();
  assert.equal(page.url(), saved);
  await period.click();
  await page.getByRole("option", { name: "Last 30 days" }).click();
  await link(/Newer ticket/).waitFor();
  assert.equal(query.get("filter"), modelKey);
  assert.equal(query.get("page"), null);
  await back.click();
  await model.waitFor();
  assert.equal(query.get("filter"), null);
  assert.equal(query.get("page"), null);
  assert.equal(query.get("by"), "model");
  await link(/Owner overrides/).click();
  await result.waitFor();
  assert.equal(query.get("filter"), "overridden");
  await main.getByText("Known for 1 of 2 tickets.").waitFor();
  await page.goBack();
  await model.waitFor();

  await page.setViewportSize({ width: 375, height: 812 });
  await page.getByRole("button", { name: /^Menu(,|$)/ }).click();
  await page.getByRole("dialog").getByRole("link", { name: "Routing report", exact: true }).click();
  await link(/Simple.*50%/).waitFor();
  assert.equal(await main.getByText("Median work", { exact: true }).isVisible(), false);
  await noOverflow();
  await shot(page, "routing-phone", { fullPage: true });
  await group("Model").click();
  await model.waitFor();
  await noOverflow();
  await shot(page, "routing-phone-model", { fullPage: true });
  await link(/Tokens used/).click();
  await result.waitFor();
  assert.equal(query.get("filter"), "tokens");
  assert.match(await result.innerText(), /2m 5s/);
  assert.match(await result.innerText(), /4,321 tokens/);
  await noOverflow();
  await shot(page, "routing-phone-list", { fullPage: true });
  await back.click();
  await period.click();
  await page.getByRole("option", { name: "Last 90 days" }).click();
  await main.getByText(/No implementation tickets/).waitFor();
  fail = true;
  await page.reload();
  await main.getByText("History unavailable.").waitFor();
  fail = false;
  await main.getByRole("button", { name: "Try again" }).click();
  await main.getByText(/No implementation tickets/).waitFor();
});
