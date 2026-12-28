// Exercise the real Console and Engine. Stand in only for the PC receiving the command.
import assert from "node:assert/strict";
import { randomUUID } from "node:crypto";
import { test } from "node:test";
import { chromium } from "playwright";
import { startEngine } from "./harness.mjs";

test("Windows quick setup warns on HTTP, reports a blocked install and keeps the manual form", async (t) => {
  const engine = await startEngine({ FACTORY_DEV: "1" });
  t.after(() => engine.stop());
  const browser = await chromium.launch();
  t.after(() => browser.close());
  const page = await browser.newPage({ viewport: { width: 390, height: 844 } });
  page.setDefaultTimeout(10000);
  const claim = await page.request.post(engine.base + "/api/setup/claim", {
    headers: { "X-Factory-Request": "1" },
    data: { name: "Demo", password: randomUUID(), code: await engine.until("setup", engine.setupCode) },
  });
  assert.ok(claim.ok());
  await page.goto(engine.base + "/setup/machines");
  const click = (name) => page.getByRole("button", { name, exact: true }).click();
  await click("Add a machine");
  await click("Add a Windows machine");
  await page.getByText(/This connection uses HTTP/).waitFor();
  const command = page.getByLabel("Windows join command");
  const line = await command.innerText();
  assert.ok(line.startsWith("irm " + engine.base + "/join "));
  assert.ok(await command.evaluate((el) => el.scrollWidth <= el.clientWidth));
  const download = await fetch(engine.base + "/join", { method: "POST", body: line.split("'")[1] });
  assert.ok(download.ok);
  const token = (await download.text()).match(/token = '([^']+)'/)[1];
  await page.getByText(/Waiting for administrator approval/).waitFor();
  const result = await fetch(engine.base + "/join/report", {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ token, error: "install" }),
  });
  assert.ok(result.ok);
  await page.getByText(/offline Features on Demand/).waitFor();
  await click("Get a new command");
  assert.ok((await command.innerText()) !== line);
  await click("Use manual setup");
  await page.getByLabel("Setup snippet for a Windows machine").waitFor();
  await page.getByRole("button", { name: "Add and check" }).waitFor();
});
