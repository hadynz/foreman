// Project access and removal against a real development Engine.
import assert from "node:assert/strict";
import { test } from "node:test";
import { chromium } from "playwright";
import { startEngine } from "./harness.mjs";

test("projects own machine access, removal is confirmed, and connection details fold away", async (t) => {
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
  const { projects: [shop] } = await post("/api/projects", { repos: ["shop", "site"] });
  await post("/api/machines", { name: "desk", kind: "local", os: "linux" });
  const button = (name) => page.getByRole("button", { name, exact: true });
  const machine = (name) => page.getByRole("switch", { name, exact: true });
  const dialog = (name) => page.getByRole("dialog", { name, exact: true });
  const advanced = page.locator("summary").filter({ hasText: /^Advanced$/ });
  await page.goto(engine.base + "/setup/projects");
  const row = page.getByRole("list", { name: "Projects", exact: true }).getByRole("listitem").first();
  const title = await row.getByText("shop", { exact: true }).first().boundingBox();
  const details = await row.getByText(/Kept on this server/).first().boundingBox();
  assert.ok(details.y >= title.y + title.height - 1, "repository details have their own line on desktop");
  assert.equal(await row.getByText("Open", { exact: true }).count(), 0);
  assert.ok(await row.getByRole("link").locator("svg.lucide-chevron-right").isVisible());
  await button("Add repositories").click();
  const add = dialog("Add repositories");
  await add.getByLabel("New repositories").waitFor();
  for (const name of ["Connection", "Projects", "Safety floor"]) {
    assert.equal(await add.getByText(name, { exact: true }).count(), 0);
  }
  await add.getByRole("button", { name: "Cancel" }).click();
  await row.getByRole("link").click();
  await machine("desk").waitFor();
  await page.locator('[data-slot="setting-row"]').filter({ has: machine("desk") }).getByText("Never checked").waitFor();
  const floor = page.getByRole("heading", { name: "Safety floor", exact: true });
  assert.ok(!await floor.isVisible());
  await advanced.click();
  await floor.waitFor();
  await page.getByText(/always waits for your approval, whatever its ticket says/).waitFor();
  await page.getByText("Show the built-in rules").click();
  await page.getByRole("list", { name: "Built-in rules" }).waitFor();
  const patterns = page.getByLabel("This project's own floor");
  await patterns.fill("billing/**");
  const savedFloor = page.waitForResponse((r) => r.url().endsWith(`/projects/${shop.id}/settings`) && r.request().method() === "POST");
  await patterns.blur();
  assert.ok((await savedFloor).ok());
  assert.equal(await page.getByText("Move into another project", { exact: true }).count(), 0);

  // A project links to the shared routes. Save a model there and verify it survives a fresh read.
  await page.getByRole("link", { name: "Edit model routing" }).click();
  await page.waitForURL(engine.base + "/setup/model-routing");
  await page.getByRole("button", { name: /Hard.*Fake agent.*Default model/ }).click();
  await page.getByRole("radio", { name: "Fake", exact: true }).click();
  const setting = page.waitForResponse((r) => r.url().endsWith("/api/settings/model-routing/hard") && r.request().method() === "PUT");
  await button("Use this").click();
  assert.ok((await setting).ok());
  await page.reload();
  await page.getByRole("button", { name: /Hard.*Fake agent.*Fake/ }).waitFor();
  await page.goto(engine.base + "/setup/projects/" + shop.id);
  const saved = page.waitForResponse((r) => r.url().endsWith("/projects/" + shop.id) && r.request().method() === "POST");
  await machine("desk").click();
  assert.ok((await saved).ok());
  await button("Add a machine").click();
  const form = dialog("Add a machine");
  await form.getByLabel("Name", { exact: true }).fill("second");
  assert.equal(await form.getByText("Projects that may use it").count(), 0);
  await form.getByRole("combobox", { name: "Kind" }).click();
  await page.getByRole("option", { name: "A folder on this server" }).click();
  await form.getByRole("button", { name: "Add and check" }).click();
  await form.getByText(/second was added/).first().waitFor();
  await form.getByRole("button", { name: "Close", exact: true }).click();
  await machine("second").waitFor();
  assert.ok(await machine("second").isChecked());
  const second = page.locator('[data-slot="setting-row"]').filter({ has: machine("second") });
  await second.getByText("Reachable at last check").waitFor();
  await second.locator("time[datetime]").waitFor();
  await page.goto(engine.base + "/setup/machines");
  const machines = page.getByRole("list", { name: "Connected machines" });
  const machineRow = (name) => machines.locator(':scope > li').filter({ has: page.getByText(name, { exact: true }) });
  const desk = machineRow("desk");
  await desk.getByText("Never checked").waitFor();
  await desk.getByText("Run a check to verify this machine.").waitFor();
  const secondRow = machineRow("second");
  await secondRow.getByText("Reachable at last check").waitFor();
  await secondRow.locator("time[datetime]").waitFor();
  const lines = secondRow.getByRole("list", { name: /last check/ });
  assert.ok(!await lines.isVisible());
  for (const name of ["Check", "Edit", "Remove"]) assert.ok(await secondRow.getByRole("button", { name: name + " second", exact: true }).isVisible());
  await secondRow.getByText("Diagnostics", { exact: true }).click();
  await lines.waitFor();
  await button("Edit desk").click();
  await page.getByLabel("Jobs at once").fill("2");
  assert.equal(await page.getByText("Projects that may use it").count(), 0);
  const edit = page.waitForRequest((r) => /\/api\/machines\/\d+\/settings$/.test(r.url()));
  await button("Save").click();
  assert.ok(!("projects" in (await edit).postDataJSON()));
  await dialog("Edit desk").waitFor({ state: "hidden" });

  // A failed connection must remain obvious even after its diagnostics have been folded.
  const registry = await (await page.request.get(engine.base + "/api/machines")).json();
  Object.assign(registry.machines.find((item) => item.name === "desk"), {
    ok: false, checked_at: "2026-10-01T15:00:00Z", message: "Connection refused.",
    checks: [{ key: "ssh", label: "SSH answers", ok: false, message: "Connection refused." }],
  });
  // A working SSH connection can coexist with incomplete desktop checks.
  Object.assign(registry.machines.find((item) => item.name === "second"), {
    os: "macos", desktop: { supported: true, ok: null, message: "Run a desktop check." },
  });
  await page.route("**/api/machines", (route) => route.fulfill({ json: registry }));
  await page.reload();
  await secondRow.getByText("Desktop not checked").waitFor();
  await secondRow.getByText("Run a desktop check.").waitFor();
  await desk.getByText("Connection refused.").waitFor();
  await desk.getByText("Diagnostics", { exact: true }).click();
  await desk.getByText("Connection failed").waitFor();
  assert.ok(!await desk.getByText("Connection refused.").isVisible());
  await page.goto(engine.base + "/setup/projects/" + shop.id);
  assert.ok(await machine("desk").isChecked());
  await page.getByText("Connection failed").waitFor();
  await page.unroute("**/api/machines");
  await advanced.click();
  assert.equal(await patterns.inputValue(), "billing/**");
  await button("Remove project").click();
  await button("Keep project").click();
  await button("Remove project").click();
  await dialog("Remove shop?").getByRole("button", { name: "Yes, remove" }).click();
  await page.waitForURL(engine.base + "/setup/projects");
  await row.filter({ hasText: "site" }).waitFor();
  assert.equal(await page.getByRole("list", { name: "Projects", exact: true }).getByRole("listitem").count(), 1);

  await page.route("**/api/connections", (route) => route.fulfill({ json: { connections: [{
    id: 5, label: "GitHub", kind: "github", roles: ["code_host", "ticket_source"],
    details: { installed: true }, can_set_owners: true, owners: [],
    evidence_upload: { token_set: false },
  }] } }));
  await page.goto(engine.base + "/setup/connections");
  await advanced.waitFor();
  assert.ok(await button("Check GitHub again").locator("svg.lucide-activity").isVisible());
  await button("Remove GitHub").click();
  await dialog("Remove GitHub?").getByRole("button", { name: "Keep" }).click();
  await advanced.waitFor();
  assert.ok(!await page.getByLabel("Owners").isVisible());
  assert.ok(!await page.getByLabel("Upload token").isVisible());
  await advanced.click();
  await page.getByLabel("Owners").waitFor();
  await page.getByLabel("Upload token").waitFor();

  // A new GitHub repository can opt out before the first issue poll.
  await page.route("**/api/connections/5/repos", (route) => route.fulfill({ json: {
    repos: [{ name: "sam/market", added: false }, { name: "sam/old", added: false, removed: true }],
  } }));
  await page.goto(engine.base + "/setup/projects");
  await button("Add repositories").click();
  await add.getByRole("button", { name: /Choose repositories/ }).click();
  await page.getByRole("option", { name: /sam\/market/ }).click();
  await button("Done").click();
  await add.getByText("Advanced", { exact: true }).click();
  const sync = add.getByRole("switch", { name: /issues/i });
  assert.ok(await sync.isChecked());
  await sync.click();
  await add.getByRole("button", { name: /Repositories sam/ }).click();
  await page.getByRole("option", { name: /Restore with ticket history/ }).click();
  await button("Done").click();
  await add.getByRole("combobox", { name: /Sync GitHub issues/ }).getByText("Off for all").waitFor();
  const request = page.waitForRequest((r) => r.url().endsWith("/api/projects") && r.method() === "POST");
  await add.getByRole("button", { name: "Add 2 repositories" }).click();
  assert.deepEqual((await request).postDataJSON(), { connection_id: 5, repos: ["sam/market", "sam/old"], issues: false });
});

test("a project owner can restrict issue authors without changing issue sync", async (t) => {
  const engine = await startEngine({ FACTORY_DEV: "1" });
  t.after(() => engine.stop());
  const browser = await chromium.launch();
  t.after(() => browser.close());
  const page = await browser.newPage();
  page.setDefaultTimeout(7000);
  const post = async (path, data) => {
    const response = await page.request.post(engine.base + path, { headers: { "X-Factory-Request": "1" }, data });
    assert.ok(response.ok(), path);
    return response.json();
  };
  await post("/api/setup/claim", {
    name: "Sam", password: "a long enough password", code: await engine.until("a setup code", engine.setupCode),
  });
  const { projects } = await post("/api/projects", { repos: ["demo"] });
  const [project] = projects;
  const [repo] = project.repos;
  Object.assign(repo, { can_take_issues: true, issues: false, owner_issues: false });
  await page.route("**/api/projects", (route) => route.fulfill({ json: { projects } }));
  const settings = "/api/repos/" + repo.id + "/settings";
  await page.route("**" + settings, (route) => {
    Object.assign(repo, route.request().postDataJSON());
    return route.fulfill({ json: { project } });
  });
  await page.goto(engine.base + "/setup/projects/" + project.id);
  const choice = page.getByRole("combobox", { name: "Who can create tickets from issues?" });
  await choice.click();
  const saved = page.waitForResponse((r) => r.url().endsWith(settings));
  await page.getByRole("option", { name: "Owners only" }).click();
  assert.deepEqual((await saved).request().postDataJSON(), { owner_issues: true });
  await page.reload();
  await choice.getByText("Owners only").waitFor();
});
