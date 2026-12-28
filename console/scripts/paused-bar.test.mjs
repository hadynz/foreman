import assert from "node:assert/strict";
import { test } from "node:test";
import { chromium } from "playwright";
import { shot, startEngine } from "./harness.mjs";

test("a paused queue shows a bar with Resume on every page, the Bench included", async (t) => {
  const engine = await startEngine({ FACTORY_DEV: "1" });
  t.after(() => engine.stop());
  const browser = await chromium.launch();
  t.after(() => browser.close());
  const page = await browser.newPage({ viewport: { width: 390, height: 800 }, isMobile: true, hasTouch: true });
  const post = async (path, data) => {
    const response = await page.request.post(engine.base + path, { headers: { "X-Factory-Request": "1" }, data });
    assert.ok(response.ok(), path + " " + response.status());
    return response.json();
  };
  await post("/api/setup/claim", {
    name: "Sam", password: "a long enough password", code: await engine.until("setup code", engine.setupCode),
  });
  const bar = page.getByRole("status").filter({ hasText: "Factory paused" });

  // Running: no bar, on the Bench or elsewhere.
  await page.goto(engine.base + "/");
  await page.getByRole("heading", { name: "Bench" }).waitFor();
  assert.equal(await bar.count(), 0);

  // Paused somewhere else: the bar appears by itself, on the Bench and on another page.
  await post("/api/settings", { paused: true });
  await bar.waitFor();
  await shot(page, "paused-bench-phone");
  await page.goto(engine.base + "/tickets");
  await bar.waitFor();
  assert.equal((await bar.boundingBox()).y, 0);

  // Resume takes it away, and the queue runs again.
  await bar.getByRole("button", { name: "Resume" }).click();
  await bar.waitFor({ state: "detached" });
  const { settings } = await (await page.request.get(engine.base + "/api/settings")).json();
  assert.equal(settings.paused, false);
});
