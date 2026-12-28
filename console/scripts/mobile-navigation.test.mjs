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
  const open = () => page.getByRole("button", { name: /^Menu(,|$)/ }).click();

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

  // The menu carries the mark and the name, every page, Setup and the owner's own controls.
  await open();
  assert.equal(await menu.locator("img").count(), 1);
  for (const name of ["Home", "By stage", "Tickets", "Agents", "After the merge", "Activity", "Routing", "Setup"]) {
    await pages.getByRole("link", { name, exact: true }).waitFor();
  }
  await menu.getByRole("button", { name: "Sign out" }).waitFor();
  await menu.getByRole("link", { name: /^About, running / }).waitFor();
  await menu.getByRole("button", { name: "Close menu" }).click();
  await menu.waitFor({ state: "detached" });
  assert.equal(await content.evaluate(el => el.scrollTop), atEnd);

  // Setup opens over the page, which keeps its place behind it.
  await open();
  await pages.getByRole("link", { name: "Setup" }).click();
  await page.getByRole("button", { name: "Close Setup" }).click();
  await page.waitForURL("**/tickets/" + ticket.id);
  assert.equal(await content.evaluate(el => el.scrollTop), atEnd);
  await checkLayout();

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
