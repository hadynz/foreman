import assert from "node:assert/strict";
import { test } from "node:test";
import { chromium } from "playwright";
import { startEngine } from "./harness.mjs";

test("the phone's pages are behind the menu, and nothing is fixed below the page", async (t) => {
  const engine = await startEngine({ FACTORY_DEV: "1" });
  t.after(() => engine.stop());
  const browser = await chromium.launch();
  t.after(() => browser.close());
  const page = await browser.newPage({
    viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true,
  });
  const post = async (path, data) => {
    const response = await page.request.post(engine.base + path, {
      headers: { "X-Factory-Request": "1" }, data,
    });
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
  const content = page.locator("[data-page-scroll]");
  const menu = page.getByRole("dialog", { name: "Foreman" });
  const pages = menu.getByRole("navigation", { name: "Pages" });
  const open = async () => {
    // While the page slides back, Playwright can scroll it to centre the moving Menu button.
    await content.evaluate(el => Promise.all(el.getAnimations().map(animation => animation.finished)));
    await page.getByRole("button", { name: /^Menu(,|$)/ }).click();
  };

  // The page reaches the bottom of the screen: no bar of tabs under it, and no list of pages until the menu opens.
  const checkLayout = async () => {
    const area = await content.boundingBox();
    assert.ok(area);
    assert.equal(area.y + area.height, 844);
    assert.equal(await page.getByRole("navigation", { name: "Pages" }).count(), 0);
    assert.equal(await page.evaluate(() => window.scrollY), 0);
  };
  await checkLayout();
  await content.evaluate(el => el.scrollTo(0, el.scrollHeight));
  const atEnd = await content.evaluate(el => el.scrollTop);
  assert.ok(atEnd > 850);
  await checkLayout();

  // The menu carries the mark and the name, direct shortcuts and the Settings gear.
  await open();
  assert.notEqual(await menu.evaluate(el => getComputedStyle(el).boxShadow), "none",
    "the menu casts a shadow over the page beside it");
  assert.equal(await menu.locator("img").count(), 1);
  for (const name of ["Home", "By stage", "Tickets", "Agents", "Projects", "Model routing"]) {
    await pages.getByRole("link", { name, exact: true }).waitFor();
  }
  const reports = pages.getByRole("button", { name: "Activity & reports" });
  assert.equal(await reports.getAttribute("aria-expanded"), "false");
  await reports.click();
  for (const name of ["After the merge", "Activity", "Routing report", "Builds", "Run review"]) {
    await pages.getByRole("link", { name, exact: true }).waitFor();
  }
  await reports.click();
  const gear = menu.getByRole("link", { name: "Settings" });
  const create = menu.getByRole("button", { name: "New", exact: true });
  assert.equal(await gear.innerText(), "");
  const left = await gear.boundingBox(), right = await create.boundingBox();
  assert.ok(left.x + left.width < right.x && left.y === right.y && right.y + right.height <= 844);
  await menu.getByRole("link", { name: /^About, running / }).waitFor();
  await menu.getByRole("button", { name: "Close menu" }).click();
  await menu.waitFor({ state: "detached" });
  assert.equal(await content.evaluate(el => el.scrollTop), atEnd);

  // Settings opens over the page, which keeps its place behind it.
  await open();
  await gear.click();
  const settings = page.getByRole("navigation", { name: "Settings" });
  await settings.getByRole("button", { name: "Sign out" }).waitFor();
  await settings.getByRole("combobox", { name: "Appearance" }).waitFor();
  await settings.getByRole("link", { name: "Model routing" }).click();
  await page.waitForURL("**/setup/model-routing");
  await page.getByRole("link", { name: "Back to Settings" }).click();
  await settings.getByRole("link", { name: /^Projects/ }).waitFor();
  await page.getByRole("button", { name: "Close Settings" }).click();
  await page.waitForURL("**/tickets/" + ticket.id);
  assert.equal(await content.evaluate(el => el.scrollTop), atEnd);
  await checkLayout();

  for (const [name, path] of [["Projects", "/setup/projects"], ["Model routing", "/setup/model-routing"]]) {
    await open();
    await pages.getByRole("link", { name, exact: true }).click();
    await page.waitForURL(engine.base + path);
    await page.getByRole("button", { name: "Close Settings" }).click();
    await page.waitForURL("**/tickets/" + ticket.id);
    assert.equal(await content.evaluate(el => el.scrollTop), atEnd);
  }

  // A page chosen from the menu closes it and opens at its top.
  await open();
  await pages.getByRole("link", { name: "Tickets", exact: true }).click();
  await page.waitForURL("**/tickets");
  await menu.waitFor({ state: "detached" });
  assert.equal(await content.evaluate(el => el.scrollTop), 0);

  // Back returns to the page before, and the menu says where the owner is.
  await page.goBack();
  await page.waitForURL("**/tickets/" + ticket.id);
  await open();
  assert.equal(await pages.getByRole("link", { name: "Tickets", exact: true }).getAttribute("aria-current"), "page");
});

test("Home is the Bench, with the mark beside its name, and By stage is a page of its own", async (t) => {
  const engine = await startEngine({ FACTORY_DEV: "1" });
  t.after(() => engine.stop());
  const browser = await chromium.launch();
  t.after(() => browser.close());
  const page = await browser.newPage({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });
  const response = await page.request.post(engine.base + "/api/setup/claim", {
    headers: { "X-Factory-Request": "1" },
    data: { name: "Sam", password: "a long enough password", code: await engine.until("setup code", engine.setupCode) },
  });
  assert.ok(response.ok());
  // A view saved by an older version, which chose the list over the Bench, no longer decides Home.
  await page.addInitScript(() => localStorage.setItem("factory.home.tickets", JSON.stringify({ view: "list", drafts: true })));
  await page.goto(engine.base + "/");
  await page.getByRole("region", { name: "Bench", exact: true }).waitFor();
  assert.equal(await page.getByRole("radiogroup", { name: "View" }).count(), 0);
  const bar = page.locator("[data-page-scroll] > .sticky").first();
  await bar.getByText("Bench", { exact: true }).waitFor();
  const mark = bar.locator("img");
  assert.equal(await mark.count(), 1);
  const [menu, logo] = [await bar.getByRole("button", { name: /^Menu(,|$)/ }).boundingBox(), await mark.boundingBox()];
  assert.ok(menu.x + menu.width <= logo.x, "the mark sits after the menu button");
  assert.ok(menu.width >= 44 && menu.height >= 44);

  await page.getByRole("button", { name: /^Menu(,|$)/ }).click();
  await page.getByRole("dialog", { name: "Foreman" }).getByRole("link", { name: "By stage" }).click();
  await page.waitForURL("**/stages");
  await page.getByRole("heading", { name: "Needs you" }).waitFor();
  await page.getByRole("heading", { name: "Tickets in progress" }).waitFor();

  await page.getByRole("button", { name: /^Menu(,|$)/ }).click();
  await page.getByRole("dialog", { name: "Foreman" }).getByRole("link", { name: "Home" }).click();
  await page.waitForURL(engine.base + "/");
  await page.getByRole("region", { name: "Bench", exact: true }).waitFor();
});

test("New offers the same destinations on phone and desktop, respecting the Ideas switch", async (t) => {
  const engine = await startEngine({ FACTORY_DEV: "1" });
  t.after(() => engine.stop());
  const browser = await chromium.launch();
  t.after(() => browser.close());
  const page = await browser.newPage();
  const post = async (path, data) => {
    const response = await page.request.post(engine.base + path, { headers: { "X-Factory-Request": "1" }, data });
    assert.ok(response.ok(), path);
  };
  await post("/api/setup/claim", {
    name: "Studio", password: crypto.randomUUID(), code: await engine.until("setup code", engine.setupCode),
  });
  await post("/api/projects", { repos: ["garden"] });
  for (const width of [320, 1280]) {
    await page.setViewportSize({ width, height: 680 });
    const openNew = async () => {
      await page.goto(engine.base + "/tickets");
      if (width === 320) await page.getByRole("button", { name: /^Menu(,|$)/ }).click();
      await page.getByRole("button", { name: "New", exact: true }).click();
      await page.getByRole("menuitem", { name: "New ticket" }).waitFor();
    };
    await post("/api/modules/ideas", { enabled: true });
    for (const [name, path] of [["New ticket", "/tickets/new"], ["Ideation", "/ideas/new"], ["Project", "/setup/projects"]]) {
      await openNew();
      assert.deepEqual(await page.getByRole("menuitem").allTextContents(), ["New ticket", "Ideation", "Project"]);
      await page.getByRole("menuitem", { name }).click();
      await page.waitForURL(engine.base + path);
      if (name === "Project") await page.getByRole("dialog", { name: "Add repositories" }).waitFor();
      else await page.getByLabel(name === "Ideation" ? "Name" : "Title", { exact: true }).waitFor();
    }
    await post("/api/modules/ideas", { enabled: false });
    await openNew();
    assert.deepEqual(await page.getByRole("menuitem").allTextContents(), ["New ticket", "Project"]);
  }
});
