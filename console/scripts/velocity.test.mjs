// A real development turn on a ticket that has not merged, on the factory's clock.
import assert from "node:assert/strict";
import { randomUUID } from "node:crypto";
import { test } from "node:test";
import { shot, startJourney } from "./harness.mjs";

test("Velocity follows a project through the calendar, a day of agent work and Back", async (t) => {
  const { engine, browser } = await startJourney(t, { FACTORY_DEV: "1" });
  const page = await browser.newPage({ viewport: { width: 390, height: 844 }, timezoneId: "America/Los_Angeles" });
  page.setDefaultTimeout(6000);
  async function post(path, data) {
    const response = await page.request.post(engine.base + "/api/" + path, { headers: { "X-Factory-Request": "1" }, data });
    assert.ok(response.ok(), path + " " + response.status());
    return response.json();
  }
  await post("setup/claim", { name: "Demo", password: randomUUID(), code: await engine.until("setup code", engine.setupCode) });
  await post("settings", { time_zone: "Pacific/Auckland" });
  const { projects: [project] } = await post("projects", { repos: ["storefront"] });
  const { ticket } = await post("tickets", {
    project_id: project.id, title: "Save items for later", wanted: "A question, please.", start: true,
  });
  const report = await engine.until("the first turn", async () => {
    const r = await page.request.get(engine.base + "/api/velocity");
    assert.ok(r.ok());
    const data = await r.json();
    return data.turns && data;
  });
  await page.goto(engine.base + "/activity");
  await page.getByRole("button", { name: /^Menu/ }).click();
  await page.getByRole("link", { name: "Velocity" }).click();
  const main = page.getByRole("main");
  const link = name => main.getByRole("link", { name });
  await link(/PRs merged.*0/).waitFor();
  await main.getByText(/Factory time · Pacific/).click();
  await main.getByText(/Weeks start on Monday/).waitFor();
  await main.getByText(/Factory time · Pacific/).click();
  await link(/storefront/i).click();
  await link(/Agent time/).click();
  await main.getByText("Fake agent", { exact: true }).waitFor();
  await shot(page, "velocity-work");
  await link(/^Year$/).click();
  const day = report.today;
  const month = day.slice(0, 7);
  await main.locator('a[href*="period=month&day=' + month + '-01"]').click();
  await main.locator('a[href*="period=day&day=' + day + '"]').click();
  const item = link(/Save items for later/);
  await item.waitFor();
  const url = new URL(page.url());
  assert.equal(url.searchParams.get("project_id"), String(project.id));
  assert.equal(url.searchParams.get("metric"), "work");
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true);
  await link(/PRs merged/).click();
  await link(/See what agents worked on/).click();
  await item.click();
  await page.waitForURL(engine.base + "/tickets/" + ticket.id);
  await page.goBack();
  await item.waitFor();
  assert.equal(page.url(), url.href);
});
