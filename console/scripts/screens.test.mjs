// Use the real form descriptions. Intercept credential submissions so no provider is contacted.
import assert from "node:assert/strict";
import { test } from "node:test";
import { chromium } from "playwright";
import { startEngine } from "./harness.mjs";

async function visit(t) {
  const engine = await startEngine();
  t.after(() => engine.stop());
  const browser = await chromium.launch();
  t.after(() => browser.close());
  const page = await browser.newPage();
  page.setDefaultTimeout(5000);
  const claim = await page.request.post(engine.base + "/api/setup/claim", {
    headers: { "X-Factory-Request": "1" },
    data: { name: "Sam", password: "a long enough password", code: await engine.until("setup code", engine.setupCode) },
  });
  assert.ok(claim.ok());
  const press = (name) => page.getByRole("button", { name, exact: true }).click();
  return { page, engine, press };
}

test("Home, Agents, search and Settings separate provider accounts and model routing", async (t) => {
  const { page, engine, press } = await visit(t);
  await page.goto(engine.base);
  await page.getByRole("list", { name: "Readiness" }).getByRole("link", { name: /Settings → Providers/ }).click();
  const providers = engine.base + "/setup/providers";
  await page.waitForURL(providers);
  await page.getByRole("heading", { name: "Provider accounts", exact: true }).waitFor();
  await press("Close Settings");
  await page.getByRole("navigation", { name: "Pages" }).getByRole("link", { name: /^Agents/ }).click();
  await page.getByRole("heading", { name: /Provider accounts/ }).waitFor();
  await page.getByRole("link", { name: /Providers/ }).click();
  await page.waitForURL(providers);
  await press("Close Settings");
  await press("Search or jump to");
  const jump = page.getByRole("combobox", { name: "Search or jump to" });
  for (const term of ["accounts", "providers"]) {
    await jump.fill(term);
    await page.getByRole("option", { name: /Settings: Providers/ }).waitFor();
  }
  await jump.fill("default model");
  await page.getByRole("option", { name: /Settings: Model routing/ }).click();
  await page.waitForURL(engine.base + "/setup/model-routing");
  await page.goto(engine.base + "/setup/general");
  await page.getByRole("heading", { name: "Queue", exact: true }).waitFor();
  assert.equal(await page.getByRole("button", { name: "Check for updates" }).count(), 0);
  await page.getByRole("link", { name: /^About/ }).click();
  await page.waitForURL(engine.base + "/setup/about");
  const checked = page.waitForResponse((r) => r.url().endsWith("/api/version/check") && r.request().method() === "POST");
  await press("Check for updates");
  assert.ok((await checked).ok());
  assert.equal(await page.getByText("Default agent", { exact: true }).count(), 0);
  await page.getByRole("link", { name: /^Providers/ }).first().click();
  await page.getByRole("heading", { name: "Provider accounts", exact: true }).waitFor();
  assert.equal(await page.getByText("Default agent", { exact: true }).count(), 0);
  await page.waitForURL(providers);
});

test("described add forms switch credentials safely and keep manual connection details separate", async (t) => {
  const { page, engine, press } = await visit(t);
  const field = (name) => page.getByLabel(name, { exact: true });
  const choose = async (name, option) => {
    await field(name).click();
    await page.getByRole("option", { name: option, exact: true }).click();
  };
  // Existing bookmarks should still open the account form.
  await page.goto(engine.base + "/setup/accounts?add");
  await page.waitForURL(engine.base + "/setup/providers");
  await field("API key").fill("test-key");
  await choose("Kind", "Subscription token");
  await page.getByText("claude setup-token", { exact: true }).waitFor();
  assert.equal(await field("OAuth token").inputValue(), "");
  await field("OAuth token").fill("test-credential");
  await choose("Agent", "Codex");
  assert.equal(await field("Key or token").inputValue(), "");
  await field("Key or token").fill("other-credential");
  await page.route("**/api/accounts", async (route) => {
    if (route.request().method() === "GET") return route.continue();
    await route.fulfill({ json: { account: { label: "Demo", ok: false, message: "Check this sign-in." } } });
  });
  const sent = page.waitForRequest((r) => r.url().endsWith("/api/accounts") && r.method() === "POST");
  await press("Add and check");
  assert.deepEqual((await sent).postDataJSON(), { agent: "codex", kind: "subscription", secret: "other-credential" });
  await page.getByText("Check this sign-in.").waitFor();
  await page.getByText("Demo was added, but the account check failed.").waitFor();
  await press("Close");

  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto(engine.base + "/setup/connections?add");
  await page.getByText("Connect an App you made yourself").click();
  await field("App ID").fill("123");
  await field("Private key").fill("first\nsecond");
  const calls = [];
  await page.route("**/api/connections/github/*", async (route) => {
    calls.push([new URL(route.request().url()).pathname, route.request().postDataJSON()]);
    await route.fulfill({ status: 400, json: { error: { code: "example", message: "Demo refusal" } } });
  });
  await field("App ID").press("Enter");
  await page.getByRole("alert").filter({ hasText: "Demo refusal" }).waitFor();
  assert.deepEqual(calls, [["/api/connections/github/paste", { app_id: "123", private_key: "first\nsecond" }]]);
  await press("Connect GitHub");
  await page.getByRole("alert").filter({ hasText: "Demo refusal" }).nth(1).waitFor();
  assert.deepEqual(calls[1], ["/api/connections/github/start", { origin: engine.base }]);
});
