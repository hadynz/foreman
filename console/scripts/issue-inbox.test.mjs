import assert from "node:assert/strict";
import { test } from "node:test";
import { chromium } from "playwright";
import { startEngine } from "./harness.mjs";

test("import keeps a selection across searches and filters tickets by assignment", async (t) => {
  const engine = await startEngine({ FACTORY_DEV: "1" });
  t.after(() => engine.stop());
  const browser = await chromium.launch();
  t.after(() => browser.close());
  const page = await browser.newPage();
  page.setDefaultTimeout(7000);
  const claim = await page.request.post(engine.base + "/api/setup/claim", {
    headers: { "X-Factory-Request": "1" },
    data: { name: "Sam", password: "a long enough password", code: await engine.until("a setup code", engine.setupCode) },
  });
  assert.ok(claim.ok());
  const repo = { id: 3, host_ref: "sam/demo", issues: true, can_take_issues: true };
  const issues = ["Footer", "Header", "Menu"].map((title, i) => ({
    number: i + 1, title, author: "hady", labels: i ? [] : ["approval"], assignees: i ? [] : ["sam"],
    url: "https://example.org/" + i,
  }));
  let tickets = [];
  await page.route("**/api/projects", (r) => r.fulfill({ json: { projects: [{ id: 1, name: "Demo", repos: [repo] }] } }));
  await page.route("**/api/tickets", (r) => r.fulfill({ json: { tickets } }));
  await page.route("**/api/repos/3/inbox", (r) => r.fulfill({ json: { issues } }));
  await page.route("**/api/repos/3/import", (r) => {
    const { numbers } = r.request().postDataJSON();
    tickets = issues.filter((i) => numbers.includes(i.number)).map((i) => ({
      ...i, kind: "ship", worker: "sam", mine: i.number === 1, id: i.number, project: "Demo", project_id: 1,
      issue: i.number, key: "#" + i.number, state: "draft", updated_at: new Date().toISOString(),
    }));
    return r.fulfill({ json: { imported: numbers, skipped: [] } });
  });
  await page.goto(engine.base + "/tickets");
  await page.getByRole("button", { name: "Import issues" }).click();
  const search = page.getByRole("searchbox");
  await search.fill("approval @hady");
  await page.getByRole("checkbox", { name: /Footer/ }).click();
  await search.fill("unassigned header");
  await page.getByRole("checkbox", { name: /Header/ }).click();
  await page.getByRole("button", { name: "Import 2 as drafts" }).click();
  await page.getByText("Imported 2 drafts.").waitFor();
  assert.deepEqual(tickets.map((i) => i.number), [1, 2]);
  await page.getByRole("radio", { name: "Mine" }).click();
  await page.getByText("Footer", { exact: true }).waitFor();
  assert.equal(await page.getByText("Header", { exact: true }).count(), 0);
  await page.getByRole("radio", { name: "Unassigned" }).click();
  await page.getByText("Header", { exact: true }).waitFor();
  assert.equal(await page.getByText("Footer", { exact: true }).count(), 0);

  await page.setViewportSize({ width: 375, height: 740 });
  await page.getByRole("button", { name: "Import issues" }).click();
  await page.getByRole("checkbox", { name: /Menu/ }).waitFor();
  await page.getByRole("button", { name: "Cancel", exact: true }).click();
  await page.getByRole("dialog").waitFor({ state: "hidden" });
  assert.equal(tickets.length, 2);
});
