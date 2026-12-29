// Supply published build information at the Engine boundary. Never contact a registry or start a real update.
import assert from "node:assert/strict";
import { test } from "node:test";
import { chromium } from "playwright";
import { startEngine } from "./harness.mjs";

test("the running build and update notice open About from the sidebar and the phone menu", async (t) => {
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
  const { version } = await (await page.request.get(engine.base + "/api/meta")).json();
  const current = await (await page.request.get(engine.base + "/api/version")).json();
  current.build = "336ad9c";
  current.newer = { build: "abc1234", behind: 1, changes: [{ build: "abc1234", subject: "A newer build" }] };
  await page.route("**/api/version", (route) => route.fulfill({ json: current }));
  await page.route("**/api/version/check", (route) => {
    assert.equal(route.request().method(), "POST");
    current.newer = null;
    current.check.ok = true;
    return route.fulfill({ json: current });
  });
  const notice = page.getByRole("link", { name: /update available/i });
  const press = (name) => page.getByRole("button", { name, exact: true }).click();
  await page.goto(engine.base);
  for (const mobile of [false, true]) {
    if (mobile) {
      await page.setViewportSize({ width: 390, height: 844 });
      // On a phone the update is behind the menu, and the menu's button says that it is there.
      const menu = page.getByRole("button", { name: /^Menu(,|$)/ });
      assert.equal(await menu.getAttribute("aria-label"), "Menu, update available");
      await menu.click();
    }
    await notice.waitFor();
    assert.ok((await notice.innerText()).includes(version));
    assert.ok((await notice.innerText()).includes("336ad9c"));
    assert.equal(await notice.getAttribute("href"), "/setup/about");
    await notice.click();
    await page.waitForURL(engine.base + "/setup/about");
    await page.getByText("A newer build", { exact: true }).waitFor();
    await page.getByText(/every 15 minutes/i).first().waitFor();
    const check = page.getByRole("button", { name: "Check for updates", exact: true });
    assert.equal(await check.innerText(), "");
    assert.ok(await check.locator("svg.lucide-activity").isVisible());
    if (mobile) {
      await check.click();
      await page.getByText("Up to date", { exact: true }).waitFor();
    }
    await press("Close Settings");
    await page.waitForURL(engine.base + "/");
  }
  await page.getByRole("button", { name: "Menu", exact: true }).click();
  await page.getByRole("link", { name: /336ad9c/ }).waitFor();
  assert.equal(await notice.count(), 0);
});
