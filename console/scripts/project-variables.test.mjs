import assert from "node:assert/strict";
import { test } from "node:test";
import { startJourney } from "./harness.mjs";

test("a project shows names and times, and replaces a variable without revealing it", async (t) => {
  const { engine, browser } = await startJourney(t, { FACTORY_DEV: "1" });
  const page = await browser.newPage({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });
  const post = async (path, data) => {
    const response = await page.request.post(engine.base + path, { headers: { "X-Factory-Request": "1" }, data });
    assert.ok(response.ok(), path);
    return response.json();
  };
  await post("/api/setup/claim", {
    name: "Demo", password: "a long enough password", code: await engine.until("setup code", engine.setupCode),
  });
  const { projects: [project] } = await post("/api/projects", { repos: ["lantern"] });
  await page.goto(engine.base + "/setup/projects/" + project.id);
  const button = (name) => page.getByRole("button", { name, exact: true });
  const form = page.getByRole("dialog", { name: "Add environment variable" });
  const empty = page.getByText("No environment variables yet.");
  await empty.waitFor();
  await button("Add variable").click();
  await form.getByText(/Never use production credentials/).waitFor();
  const name = form.getByLabel("Name", { exact: true });
  await name.fill("PATH");
  const add = form.getByRole("button", { name: "Add variable", exact: true });
  await add.click();
  await form.getByRole("alert").filter({ hasText: "PATH is reserved" }).waitFor();
  await name.fill("TEST_API_KEY");
  const value = form.getByLabel("Value", { exact: true });
  const sample = "sample value\nwith another line";
  await value.fill(sample);
  await button("Show").click();
  assert.equal(await value.inputValue(), sample);
  await add.click();
  await page.getByText("TEST_API_KEY added.").waitFor();
  await page.reload();
  const edit = button("Replace value for TEST_API_KEY");
  await edit.waitFor();
  await page.locator('[data-slot="setting-row"]').filter({ has: edit }).locator("time[datetime]").waitFor();
  assert.ok(!(await page.content()).includes("sample value"));
  await page.setViewportSize({ width: 1280, height: 900 });
  await edit.click();
  const next = page.getByLabel("New value", { exact: true });
  assert.equal(await next.inputValue(), "");
  await next.fill("replacement sample");
  await button("Replace value").click();
  await page.getByText("Value replaced for TEST_API_KEY.").waitFor();
  const remove = button("Remove TEST_API_KEY");
  await remove.click();
  await button("Keep").click();
  await remove.click();
  await button("Yes, remove").click();
  await page.getByText("TEST_API_KEY removed.").waitFor();
  await empty.waitFor();
  await page.reload();
  await empty.waitFor();
});
