import assert from "node:assert/strict";
import { test } from "node:test";
import { chromium } from "playwright";
import { startEngine } from "./harness.mjs";

test("a reply sends only the settings of its revision and keeps the other revision staged", async (t) => {
  const engine = await startEngine({ FACTORY_DEV: "1" });
  t.after(() => engine.stop());
  const browser = await chromium.launch();
  t.after(() => browser.close());
  const page = await browser.newPage({ viewport: { width: 390, height: 844 } });
  page.setDefaultTimeout(5000);
  const post = async (path, data) => {
    const response = await page.request.post(engine.base + path, { data, headers: { "X-Factory-Request": "1" } });
    assert.ok(response.ok(), await response.text());
    return response.json();
  };
  await post("/api/setup/claim", {
    name: "Sam", password: "a long enough password", code: await engine.until("setup code", engine.setupCode),
  });
  const { projects: [project] } = await post("/api/projects", { repos: ["books"] });
  const { ticket } = await post("/api/tickets", { project_id: project.id, title: "Find", wanted: "Find books" });
  ticket.previews = [1, 2].map((rev) => ({
    id: rev + 40, rev, title: "Search " + rev, created_at: ticket.created_at, path: "/previews/example-" + rev + "/",
  }));
  const endpoint = "/api/tickets/" + ticket.id;
  await page.route("**" + endpoint, (route) => route.fulfill({ json: { ticket } }));
  await page.route("**/previews/example-*/", (route) => route.fulfill({ contentType: "text/html", body: "Preview" }));
  const sent = [];
  const firstReply = Promise.withResolvers();
  await page.route("**" + endpoint + "/comments", async (route) => {
    sent.push(route.request().postDataJSON());
    if (sent.length === 1) await firstReply.promise;
    return route.fulfill({ json: { ticket } });
  });
  await page.goto(engine.base + "/tickets/" + ticket.id + "?prototype=41");
  await page.getByTestId("prototype-banner").getByText(/Search 1/).waitFor();
  assert.equal(await page.locator("iframe").count(), 1);
  await page.getByLabel("Close the prototype").click();
  await page.getByRole("button", { name: "Add a comment" }).click();
  const field = page.getByLabel("Feedback for");
  await field.waitFor();
  assert.equal(await field.inputValue(), "41");
  await page.getByText("All prototypes", { exact: true }).click();
  for (const rev of [1, 2]) {
    await page.getByRole("button", { name: "Rev " + rev + " · Search " + rev }).click();
    const frame = page.frameLocator("iframe").nth(rev - 1);
    await frame.locator("body").evaluate((_, columns) => {
      parent.postMessage({ source: "factory-prototype", type: "staged", adjustments: { columns } }, "*");
    }, rev);
    await page.getByLabel("Close the prototype").click();
  }
  await page.getByText("columns: 1", { exact: true }).waitFor();
  await page.getByText(/other revision/).waitFor();
  const send = page.getByRole("button", { name: "Comment", exact: true });
  await send.click();
  await field.selectOption("42");
  firstReply.resolve();
  await send.waitFor();
  assert.equal(await field.inputValue(), "42");
  await page.getByText("columns: 2", { exact: true }).waitFor();
  await send.click();
  await page.getByText("columns: 2", { exact: true }).waitFor({ state: "hidden" });
  assert.deepEqual(sent, [
    { body: "", preview_id: 41, adjustments: { columns: 1 } },
    { body: "", preview_id: 42, adjustments: { columns: 2 } },
  ]);
});

test("a prototype on a Bench card opens the ticket with that revision full screen", async (t) => {
  const engine = await startEngine({ FACTORY_DEV: "1" });
  t.after(() => engine.stop());
  const browser = await chromium.launch();
  t.after(() => browser.close());
  const page = await browser.newPage({ viewport: { width: 390, height: 844 } });
  page.setDefaultTimeout(5000);
  const post = async (path, data) => {
    const response = await page.request.post(engine.base + path, { data, headers: { "X-Factory-Request": "1" } });
    assert.ok(response.ok(), await response.text());
    return response.json();
  };
  await post("/api/setup/claim", {
    name: "Sam", password: "a long enough password", code: await engine.until("setup code", engine.setupCode),
  });
  const { projects: [project] } = await post("/api/projects", { repos: ["books"] });
  const { ticket } = await post("/api/tickets", {
    project_id: project.id, title: "Find", wanted: "I have a question about finding books.", start: true,
  });
  const endpoint = "/api/tickets/" + ticket.id;
  await engine.until("agent question", async () =>
    (await (await page.request.get(engine.base + endpoint)).json()).ticket.state === "needs_owner");
  const { ticket: asked } = await (await page.request.get(engine.base + endpoint)).json();
  asked.previews = [1, 2].map((rev) => ({
    id: rev + 40, rev, title: "Search " + rev, created_at: asked.created_at, path: "/previews/example-" + rev + "/",
  }));
  asked.sessions.at(-1).question_preview_id = 41; // an earlier revision than the newest, so the card must name it
  await page.route("**" + endpoint, (route) => route.fulfill({ json: { ticket: asked } }));
  await page.route("**/previews/example-*/", (route) => route.fulfill({ contentType: "text/html", body: "Preview" }));
  await page.goto(engine.base + "/");
  const scene = page.getByRole("region", { name: "Bench", exact: true });
  await scene.getByRole("region", { name: /^Needs you/ }).getByText("Find").click();
  await scene.getByRole("link", { name: /Try prototype · Rev 1/ }).click();
  assert.equal(new URL(page.url()).pathname, "/tickets/" + ticket.id);
  assert.equal(new URL(page.url()).searchParams.get("prototype"), "41");
  await page.getByTestId("prototype-banner").getByText(/Search 1/).waitFor();
  assert.equal(await page.locator("iframe").count(), 1);
});
