import assert from "node:assert/strict";
import { test } from "node:test";
import { chromium } from "playwright";
import { startEngine } from "./harness.mjs";

test("browse, search and open a specific prototype revision, then revoke a share", async (t) => {
  const engine = await startEngine({ FACTORY_DEV: "1" });
  t.after(() => engine.stop());
  const browser = await chromium.launch();
  t.after(() => browser.close());
  const page = await browser.newPage({ viewport: { width: 390, height: 844 } });
  page.setDefaultTimeout(5000);
  const post = async (path, data) => {
    const answer = await page.request.post(engine.base + path, { data, headers: { "X-Factory-Request": "1" } });
    assert.ok(answer.ok(), await answer.text());
    return answer.json();
  };
  await post("/api/setup/claim", { name: "Sam", password: "a long enough password",
    code: await engine.until("setup code", engine.setupCode) });
  const { projects: [project] } = await post("/api/projects", { repos: ["books"] });
  const { ticket } = await post("/api/tickets", { project_id: project.id, title: "Quick Find", wanted: "Search books" });
  const items = [2, 1].map((rev) => ({ id: rev, rev, title: "Search option " + rev, ticket_title: ticket.title,
    ticket_id: ticket.id, kind: ticket.kind, created_at: ticket.created_at, project: project.name, repo: "books",
    key: ticket.key, feedback: null, issue: 94, has_thumbnail: 1, path: "/previews/example/", description: "Try tide", state: "draft" }));
  // A reverse proxy can expose the Console on a different port from the Engine.
  await page.route("**/api/meta", async (route) => {
    const response = await route.fetch();
    await route.fulfill({ response, json: { ...await response.json(), previews_port: 80 } });
  });
  await page.route("**/api/prototypes", (route) => route.fulfill({ json: { items } }));
  await page.route("**/api/tickets/" + ticket.id, (route) => route.fulfill({ json: { ticket: { ...ticket, previews: items } } }));
  await page.route("**/previews/example/", (route) => route.fulfill({ contentType: "text/html", body: "Preview" }));
  await page.route("**/api/prototypes/1/thumbnail", (route) => route.fulfill({ status: 404 }));
  const methods = [];
  await page.route("**/api/prototypes/1/share", (route) => {
    methods.push(route.request().method());
    return route.fulfill({ json: { path: "/previews/share.example/" } });
  });
  await page.goto(engine.base + "/setup/modules");
  await page.getByRole("button", { name: "Configure Ideas and prototypes", exact: true }).click();
  const address = page.getByLabel("Console address", { exact: true });
  await address.fill("https://foreman.example.org/");
  const saved = page.waitForResponse((r) => r.url().endsWith("/api/prototypes/address") && r.request().method() === "POST");
  await address.press("Enter");
  assert.deepEqual(await (await saved).json(), { address: "https://foreman.example.org" });
  await page.goto(engine.base + "/ideas");
  await page.getByRole("link", { name: "Prototypes", exact: true }).click();
  const field = page.getByRole("searchbox", { name: "Search prototypes" });
  await field.fill("not there");
  await page.getByText("No matching prototypes.").waitFor();
  await field.fill("Quick Find");
  await page.getByRole("link", { name: /Search option 1/ }).click();
  await page.waitForURL(engine.base + "/tickets/" + ticket.id + "?prototype=1");
  const target = page.locator("#prototype-1");
  const preview = engine.base + "/previews/example/";
  await page.getByTestId("prototype-banner").waitFor();
  assert.equal(await page.locator("iframe:visible").evaluate((frame) => frame.src), preview);
  await page.getByLabel("Close the prototype").click();
  await page.getByText("All prototypes", { exact: true }).click();
  await target.getByText("Links and sharing").click();
  assert.equal(await target.getByRole("link", { name: "Open in a new tab" }).evaluate((link) => link.href), preview);
  await target.getByText("Sharing", { exact: true }).click();
  await target.getByRole("button", { name: "Create shared link" }).click();
  assert.equal(await target.getByLabel("Shared link").inputValue(), engine.base + "/previews/share.example/");
  await target.getByRole("button", { name: "Revoke link" }).click();
  await target.getByRole("button", { name: "Create shared link" }).waitFor();
  assert.deepEqual(methods, ["POST", "DELETE"]);
  await target.getByRole("button", { name: "Review snapshot for issue #94" }).click();
  await target.getByText(/could not be displayed/).waitFor();
  assert.ok(await target.getByRole("button", { name: "Upload and post" }).isDisabled());
  assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
});
