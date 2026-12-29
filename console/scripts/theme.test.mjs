import assert from "node:assert/strict";
import { test } from "node:test";
import { chromium } from "playwright";
import { shot, startEngine } from "./harness.mjs";

test("the owner chooses Light, Dark or Auto, it holds across visits, and Auto follows the device", async (t) => {
  const engine = await startEngine({ FACTORY_DEV: "1" });
  t.after(() => engine.stop());
  const browser = await chromium.launch();
  t.after(() => browser.close());
  // The device is dark. What the page is painted with is read from the page itself.
  const context = await browser.newContext({ colorScheme: "dark", viewport: { width: 1280, height: 720 } });
  t.after(() => context.close());
  const page = await context.newPage();
  page.setDefaultTimeout(5000);
  const claim = await page.request.post(engine.base + "/api/setup/claim", {
    headers: { "X-Factory-Request": "1" },
    data: { name: "Sam", password: "a long enough password", code: await engine.until("a setup code", engine.setupCode) },
  });
  assert.ok(claim.ok());
  const paint = () => page.evaluate(() => getComputedStyle(document.body).backgroundColor);
  const DARK = "rgb(23, 23, 23)", LIGHT = "rgb(255, 255, 255)";
  const choose = async (name) => {
    await page.getByRole("link", { name: "Settings", exact: true }).click();
    await page.getByRole("combobox", { name: "Appearance" }).selectOption({ label: name });
    await page.getByRole("button", { name: "Close Settings" }).click();
    await page.waitForURL("**/tickets");
  };
  const paints = async (colour, why) => {
    await engine.until(why, async () => (await paint()) === colour);
  };

  await page.goto(engine.base + "/tickets");
  await page.getByRole("link", { name: "Settings", exact: true }).waitFor();
  assert.equal(await paint(), DARK, "Auto follows a dark device");
  await shot(page, "theme-0-auto-on-dark-device");

  await choose("Light");
  await paints(LIGHT, "the page to turn light");
  await shot(page, "theme-1-light-on-dark-device");
  await page.reload();
  await page.getByRole("link", { name: "Settings", exact: true }).waitFor();
  assert.equal(await paint(), LIGHT, "the choice is kept for the next visit");

  await page.emulateMedia({ colorScheme: "light" });
  await choose("Dark");
  await paints(DARK, "the page to turn dark");
  await shot(page, "theme-2-dark-on-light-device");

  await choose("Auto");
  await paints(LIGHT, "Auto to follow the light device");
  await page.emulateMedia({ colorScheme: "dark" });
  await paints(DARK, "Auto to follow the device turning dark");
  assert.equal(await page.evaluate(() => localStorage.getItem("foreman.theme")), null, "Auto is the default and keeps nothing");
});
