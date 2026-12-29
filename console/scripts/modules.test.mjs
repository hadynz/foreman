// Turning a module off changes existing navigation too. A bookmarked page must not read its old routes.
import assert from "node:assert/strict";
import { test } from "node:test";
import { chromium } from "playwright";
import { startEngine } from "./harness.mjs";

test("module switches hide pages and stop their reads, including on direct visits", async (t) => {
  const engine = await startEngine({ FACTORY_DEV: "1" });
  t.after(() => engine.stop());
  const browser = await chromium.launch();
  t.after(() => browser.close());
  const page = await browser.newPage();
  page.setDefaultTimeout(5000);
  const claim = await page.request.post(engine.base + "/api/setup/claim", {
    headers: { "X-Factory-Request": "1" },
    data: {
      name: "Sam", password: "a long enough password",
      code: await engine.until("a setup code", engine.setupCode),
    },
  });
  assert.ok(claim.ok());
  const post = async (path, data) => {
    const response = await page.request.post(engine.base + path, { headers: { "X-Factory-Request": "1" }, data });
    assert.ok(response.ok(), path);
    return response.json();
  };
  const { projects: [project] } = await post("/api/projects", { repos: ["kitchen"] });
  const { ticket } = await post("/api/tickets", {
    project_id: project.id, title: "Draw a table", wanted: "Let me try it first", prototype_first: true,
  });
  const { ticket: idea } = await post("/api/tickets", { kind: "idea", title: "A new menu", wanted: "Try some ideas" });
  const setup = page.getByRole("navigation", { name: "Settings" });
  const pages = page.getByRole("navigation", { name: "Pages" });
  const link = (nav, name) => nav.getByRole("link", { name });
  await page.goto(engine.base + "/setup/projects");
  await link(setup, "Modules").click();
  const { modules } = await (await page.request.get(engine.base + "/api/modules")).json();
  const toggle = async (name) => {
    const item = modules.find((m) => m.name === name);
    const control = page.getByRole("switch", { name: item.label, exact: true });
    const saved = page.waitForResponse((r) => r.url().endsWith("/api/modules/" + name) && r.request().method() === "POST");
    await control.click();
    assert.ok((await saved).ok());
  };
  for (const name of ["Agent providers", "Code and tickets", "Execution and evidence", "Discovery and improvement", "Notifications"]) {
    await page.getByRole("heading", { name, exact: true }).waitFor();
  }
  for (const item of modules.filter((m) => m.permanent)) {
    assert.equal(await page.getByRole("switch", { name: item.label, exact: true }).count(), 0);
    await page.locator('[data-slot="setting-row"]').filter({ hasText: item.label }).getByText("Built in").first().waitFor();
  }
  const favicon = await page.locator('link[rel=icon]').evaluate((icon) => icon.href);
  assert.match((await page.request.get(favicon)).headers()["content-type"], /image\/svg\+xml/);
  // Safari's "Add to Home Screen" ignores an SVG favicon and needs a PNG touch icon.
  const touch = await page.locator('link[rel=apple-touch-icon]').evaluate((icon) => icon.href);
  assert.match((await page.request.get(touch)).headers()["content-type"], /image\/png/);
  const checked = page.getByRole("switch", { checked: true }).first();
  await page.locator("html").evaluate((el) => el.style.setProperty("--action", "rgb(11, 22, 33)"));
  await page.waitForFunction((el) => getComputedStyle(el).backgroundColor === "rgb(11, 22, 33)", await checked.elementHandle());
  const device = { id: 1, label: "Kitchen tablet", endpoint: "https://example.org/push", created_at: new Date().toISOString() };
  let removed = false;
  await page.route("**/api/push/devices", (route) => route.fulfill({ json: { devices: removed ? [] : [device] } }));
  await page.route("**/api/push/devices/remove", (route) => {
    assert.deepEqual(route.request().postDataJSON(), { endpoint: device.endpoint });
    removed = true;
    return route.fulfill({ json: { ok: true } });
  });
  const cog = (item) => page.getByRole("button", { name: "Configure " + item.label, exact: true });
  for (const [name, selector] of Object.entries({
    github: "Add a connection", browser: "Memory", machines: "A job on a machine",
    reviews: "Run a review every day", ideas: "Ideas live in one repository", web_push: "Tell me on this device",
    codex: "Add an account",
  })) {
    const item = modules.find((m) => m.name === name);
    await cog(item).click();
    const dialog = page.getByRole("dialog", { name: item.label, exact: true });
    await dialog.getByText(selector, { exact: name !== "ideas" }).first().waitFor();
    if (name === "web_push") {
      const trash = dialog.getByRole("button", { name: "Remove Kitchen tablet" });
      await trash.click();
      await page.getByRole("button", { name: "Keep", exact: true }).click();
      assert.equal(removed, false);
      await trash.click();
      await page.getByRole("button", { name: "Yes, remove", exact: true }).click();
      await dialog.getByText("No device is told yet.").waitFor();
      assert.equal(removed, true);
    }
    if (name === "browser") {
      const memory = dialog.getByLabel("Memory", { exact: true });
      await memory.fill("768");
      await memory.press("Enter");
      await dialog.getByText("Saved", { exact: true }).waitFor();
      const { settings } = await (await page.request.get(engine.base + "/api/settings")).json();
      assert.equal(settings.browser_memory_mb, 768);
    }
    if (name === "github") {
      await dialog.getByRole("button", { name: selector }).click();
      const form = page.getByRole("dialog", { name: selector });
      const summary = form.locator("summary");
      const arrow = () => summary.evaluate((el) => {
        const style = getComputedStyle(el, "::before");
        return new DOMMatrix(style.transform).a;
      });
      assert.ok((await arrow()) > 0);
      await summary.click();
      assert.ok((await arrow()) < 0);
      await page.keyboard.press("Escape");
      await dialog.waitFor();
      await page.waitForFunction((el) => el === document.activeElement, await dialog.getByRole("button", { name: selector }).elementHandle());
    }
    await page.keyboard.press("Escape");
    await dialog.waitFor({ state: "detached" });
    await page.waitForFunction((el) => el === document.activeElement, await cog(item).elementHandle());
  }
  // A provider's sheet opens the account form for that provider, including on a phone.
  await page.setViewportSize({ width: 390, height: 844 });
  await page.emulateMedia({ colorScheme: "dark" });
  const provider = modules.find((m) => m.name === "codex");
  await cog(provider).click();
  const account = page.getByRole("dialog", { name: provider.label, exact: true });
  await account.getByRole("button", { name: "Add an account" }).click();
  const form = page.getByRole("dialog", { name: "Add an account", exact: true });
  await form.getByText(provider.label, { exact: true }).first().waitFor();
  await form.getByRole("button", { name: "Cancel" }).click();
  await account.getByRole("button", { name: "Close", exact: true }).click();
  await page.setViewportSize({ width: 1280, height: 800 });
  // Turning a module off elsewhere must also dismiss its settings without a reload.
  const review = modules.find((m) => m.name === "reviews");
  await cog(review).click();
  await page.getByRole("switch", { name: "Run a review every day" }).waitFor();
  await post("/api/modules/reviews", { enabled: false });
  await page.getByRole("dialog", { name: review.label, exact: true }).waitFor({ state: "detached" });
  await cog(review).waitFor({ state: "detached" });
  for (const name of ["machines", "browser", "ideas"]) await toggle(name);
  assert.equal(await cog(modules.find((m) => m.name === "machines")).count(), 0);
  await link(setup, "Machines").waitFor({ state: "detached" });
  await link(setup, "Ideas").waitFor({ state: "detached" });
  const reads = [];
  page.on("request", (request) => {
    const path = new URL(request.url()).pathname;
    if (/^\/api\/(machines|ideas-repository|reviews|builds)\b/.test(path)) reads.push(path);
  });
  await link(setup, "Limits").click();
  await page.getByLabel("A turn", { exact: true }).waitFor();
  assert.equal(await page.getByText("Evidence browser", { exact: true }).count(), 0);
  assert.equal(await page.getByLabel("A job on a machine").count(), 0);
  await page.getByRole("button", { name: "Close Settings" }).click();
  await link(pages, "Home").waitFor();
  await pages.getByRole("button", { name: "Activity & reports" }).click();
  await link(pages, "Routing report").waitFor();
  for (const label of ["Ideas", "Run review", "Builds"]) assert.equal(await link(pages, label).count(), 0);
  await page.getByRole("button", { name: /Search or jump to/ }).click();
  await page.getByRole("option", { name: /Settings: Modules/ }).waitFor();
  assert.equal(await page.getByRole("option", { name: /idea|machine|run review|^Builds/i }).count(), 0);
  await page.keyboard.press("Escape");
  await page.goto(engine.base + "/setup/projects/" + project.id);
  await page.getByRole("heading", { name: project.name, exact: true }).waitFor();
  assert.equal(await page.getByText("Machines open to this project").count(), 0);
  await page.goto(engine.base + "/tickets/new");
  await page.getByLabel("Title", { exact: true }).waitFor();
  assert.equal(await page.getByLabel("Prototype first").count(), 0);
  await page.goto(engine.base + "/tickets/" + ticket.id);
  await page.getByText(/This ticket needs a prototype/).waitFor();
  assert.equal(await page.getByRole("button", { name: "Start", exact: true }).count(), 0);
  await page.goto(engine.base + "/tickets/" + idea.id);
  await page.getByRole("heading", { name: "This module is off." }).waitFor();
  await post("/api/modules/ideas", { enabled: true });
  await page.waitForURL(engine.base + "/ideas/" + idea.id);
  await post("/api/modules/ideas", { enabled: false });
  await page.getByRole("heading", { name: "This module is off." }).waitFor();
  for (const path of ["/setup/machines", "/setup/ideas", "/ideas/new", "/reviews", "/builds"]) {
    await page.goto(engine.base + path);
    await page.getByText("This module is off.", { exact: true }).waitFor();
  }
  assert.deepEqual(reads, []);
  await page.getByRole("link", { name: "Go to Modules" }).click();
  await toggle("machines");
  await link(setup, "Machines").click();
  await page.getByRole("button", { name: "Add a machine" }).waitFor();

  // A denied Mac screenshot can be retried without editing the machine or adding it again.
  const { machine } = await post("/api/machines", { name: "mac-test", kind: "local", os: "macos" });
  let machinesOff = false;
  await page.route("**/api/machines", async (route) => {
    const response = await route.fetch();
    const data = await response.json();
    // Once Machines is switched off below, a read the page starts before it hears so is refused, with no list.
    // Pass that refusal on untouched; any other refusal is a fault of its own.
    if (!response.ok()) {
      assert.ok(machinesOff, `GET /api/machines answered ${response.status()} while Machines was on`);
      assert.equal(data.error?.code, "module_off");
      return route.fulfill({ response });
    }
    const mac = data.machines.find((item) => item.id === machine.id);
    if (!mac.checked_at) {
      mac.kind = "ssh";
      mac.checks = [{ key: "screenshot", label: "A picture of the desktop", ok: false, message: "Enable Foreman Desktop." }];
    }
    await route.fulfill({ response, json: data });
  });
  await page.reload();
  await page.getByRole("button", { name: "Retry check for mac-test", exact: true }).click();
  await page.getByRole("img", { name: "The desktop of mac-test at its last check" }).first().waitFor();

  // A switch changed outside the page also removes an open module without a reload.
  machinesOff = true;
  await post("/api/modules/machines", { enabled: false });
  await page.getByRole("dialog", { name: "Settings" }).getByRole("heading", { name: "This module is off." }).waitFor();
  await link(setup, "Machines").waitFor({ state: "detached" });
});
