// Both Settings forms show their secret once. Even a second visit to the form starts empty.
import assert from "node:assert/strict";
import { test } from "node:test";
import { chromium } from "playwright";
import { startEngine } from "./harness.mjs";

test("preview an event and make a read token, then remove both from Settings", async (t) => {
  const engine = await startEngine();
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
  const press = (name) => page.getByRole("button", { name, exact: true }).click();
  const remove = async (label) => {
    await page.getByRole("listitem").filter({ hasText: label }).getByRole("button", { name: "Remove " + label, exact: true }).click();
    // The confirmation dialog hides the list from role queries before the DELETE has even started.
    const removed = page.waitForResponse((response) => response.request().method() === "DELETE");
    await press("Yes, remove");
    assert.equal((await removed).status(), 200);
    await page.getByRole("listitem", { includeHidden: true }).filter({ hasText: label }).waitFor({ state: "detached" });
  };
  const shownOnce = async (title) => {
    const dialog = page.getByRole("dialog", { name: title, exact: true });
    await dialog.getByRole("status").filter({ hasText: "only shown once" }).waitFor();
    const value = await dialog.locator("code").first().innerText();
    assert.ok(value.length >= 32);
    await press("Close");
    await page.getByText(value, { exact: true }).waitFor({ state: "detached" });
    await press(title);
    await dialog.getByRole("button", { name: "Cancel" }).waitFor();
    assert.equal(await dialog.getByText(value, { exact: true }).count(), 0);
    await press("Cancel");
    assert.equal(await page.getByText(value, { exact: true }).count(), 0);
    return value;
  };

  await page.goto(engine.base + "/setup/event-addresses");
  await page.waitForURL(engine.base + "/setup/integrations");
  const setup = page.getByRole("navigation", { name: "Settings" });
  await setup.getByRole("group", { name: "Connections & access" }).getByRole("link", { name: "Integrations" }).waitFor();
  assert.equal(await setup.getByRole("link", { name: /Outbound events|API tokens/ }).count(), 0);
  await press("Add an address");
  const url = "https://receiver.example/notify";
  await page.getByLabel("Address", { exact: true }).fill(url);
  assert.ok(await page.getByRole("button", { name: "Add address", exact: true }).isDisabled());
  await page.getByRole("switch", { name: /merged/i }).click();
  const example = JSON.parse(await page.locator("pre").innerText());
  assert.equal(example.kind, "merged");
  await press("Add address");
  await shownOnce("Add an address");
  await remove(url);

  await page.getByRole("link", { name: "API tokens" }).click();
  await page.waitForURL(engine.base + "/setup/integrations/tokens");
  await page.goto(engine.base + "/setup/tokens");
  await page.waitForURL(engine.base + "/setup/integrations/tokens");
  await page.setViewportSize({ width: 390, height: 844 });
  await press("Make a token");
  await page.getByLabel("Name", { exact: true }).fill("Dashboard");
  await press("Make token");
  const token = await shownOnce("Make a token");
  const read = () => fetch(engine.base + "/api/tickets", { headers: { Authorization: "Bearer " + token } });
  assert.equal((await read()).status, 200);
  const row = page.getByRole("listitem").filter({ hasText: "Dashboard" });
  await row.getByText(/Read · /).waitFor();
  await row.locator("time").waitFor();
  await remove("Dashboard");
  assert.equal((await read()).status, 401);
});
