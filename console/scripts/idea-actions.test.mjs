import assert from "node:assert/strict";
import { test } from "node:test";
import { chromium } from "playwright";
import { startEngine } from "./harness.mjs";

test("an idea page shows its status in the bar and keeps its actions in a sheet", async (t) => {
  const engine = await startEngine({ FACTORY_DEV: "1" });
  t.after(() => engine.stop());
  const browser = await chromium.launch();
  t.after(() => browser.close());
  const page = await browser.newPage({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });
  const post = async (path, data) => {
    const response = await page.request.post(engine.base + path, { headers: { "X-Factory-Request": "1" }, data });
    assert.ok(response.ok(), path + " " + response.status());
    return response.json();
  };
  await post("/api/setup/claim", {
    name: "Sam", password: "a long enough password",
    code: await engine.until("setup code", engine.setupCode),
  });
  const { ticket } = await post("/api/tickets", {
    kind: "idea", title: "Ferry times on the home page", start: false,
    wanted: "Show the next ferry on the home screen.\n\n".repeat(50),
  });
  await page.goto(engine.base + "/ideas/" + ticket.id);
  await page.getByRole("heading", { name: "In your words" }).waitFor();

  // The bell is gone from the bar. The status stays in view however far down the page is read.
  const content = page.locator("[data-page-scroll]");
  await content.evaluate((el) => el.scrollTo(0, el.scrollHeight));
  assert.equal(await page.getByRole("link", { name: "Notifications" }).count(), 0);
  const bar = page.locator("[data-page-scroll] > div.sticky");
  await bar.getByText("Draft", { exact: true }).waitFor();
  assert.ok((await bar.boundingBox()).y >= 0);

  // Copying the link keeps the sheet open; jumping closes it. A draft idea has nothing to shelve yet.
  const open = () => page.getByRole("button", { name: "Idea actions" }).click();
  await open();
  const sheet = page.getByRole("menu", { name: "Idea actions" });
  assert.equal(await sheet.getByRole("menuitem", { name: "Shelve" }).count(), 0);
  await sheet.getByRole("menuitem", { name: "Copy link to this idea" }).click();
  await sheet.waitFor();
  await sheet.getByRole("menuitem", { name: "Comments" }).click();
  await sheet.waitFor({ state: "hidden" });

  // Closing the idea asks first, then the bar says Closed.
  await open();
  await sheet.getByRole("menuitem", { name: "Close idea" }).click();
  await page.getByRole("heading", { name: "Close this idea?" }).waitFor();
  await page.getByRole("button", { name: "Yes, close it" }).click();
  await bar.getByText("Closed", { exact: true }).waitFor();
  await open();
  assert.equal(await sheet.getByRole("menuitem", { name: "Close idea" }).count(), 0);
  // The list of notifications is not part of the Console: the sheet holds no line for it.
  assert.equal(await sheet.getByRole("menuitem", { name: "Notifications" }).count(), 0);
});

test("an idea keeps the discussion in its round and opens the revision each comment names", async (t) => {
  const engine = await startEngine({ FACTORY_DEV: "1" });
  t.after(() => engine.stop());
  const browser = await chromium.launch();
  t.after(() => browser.close());
  const page = await browser.newPage({ viewport: { width: 390, height: 844 } });
  page.setDefaultTimeout(8000);
  const post = async (path, data) => {
    const response = await page.request.post(engine.base + path, { headers: { "X-Factory-Request": "1" }, data });
    assert.ok(response.ok(), path + " " + response.status());
    return response.json();
  };
  await post("/api/setup/claim", {
    name: "Sam", password: "a long enough password", code: await engine.until("setup code", engine.setupCode),
  });
  const { ticket } = await post("/api/tickets", {
    kind: "idea", title: "A map for hikers", wanted: "Keep trail closures clear.", start: false,
  });
  const at = ticket.created_at;
  ticket.state = "needs_owner";
  ticket.brief = "Keep both trailheads visible.";
  ticket.previews = [1, 2, 3].map((rev) => ({
    id: rev + 10, rev, title: "Map " + rev, path: "/previews/map-" + rev + "/", created_at: at,
  }));
  // Everything happened in the same second. Comment ids determine which discussion a reply belongs to.
  const round = (n, summary, comment_id) => ({
    n, id: n, summary, body: "Long explanation " + n, comment_id, created_at: at, answer: null,
    kind: "finding", ready: false, question: "", options: [], why: "", recommend: "",
  });
  const decision = { kind: "decision", question: "Show the route?", recommend: "yes", why: "Keep the context.",
    options: [{ id: "yes", label: "Show", tradeoff: "More context" }, { id: "no", label: "Hide", tradeoff: "Less clutter" }] };
  ticket.rounds = [
    round(1, "First finding", 2),
    { ...round(2, "First map", 3), preview_id: 11 },
    { ...round(3, "Adjust the route", 4), ...decision, preview_id: 12,
      answer: { words: "Keep the dashed line.", at, preview_id: 12 }, answer_comment_id: 5 },
    { ...round(4, "Try the new map", 7), ...decision, preview_id: 13 },
  ];
  const comment = (id, body, who = "agent") => ({ id, body, who, author: "Sam", created_at: at });
  ticket.comments = [
    comment(1, "An early note", "owner"), comment(2, "Round 1"), comment(3, "Round 2"), comment(4, "Round 3"),
    comment(5, "Keep the dashed line.", "owner"),
    { ...comment(6, "Compare the first map.", "owner"), preview_id: 11, preview_rev: 1 },
    comment(7, "Round 4"), comment(8, "New information"),
  ];
  await page.route("**/api/tickets/" + ticket.id, (route) => route.fulfill({ json: { ticket } }));
  await page.route("**/previews/map-*/", (route) => route.fulfill({ contentType: "text/html", body: "Sample map" }));
  const url = engine.base + "/ideas/" + ticket.id;
  await page.goto(url);
  const button = (name) => page.getByRole("button", { name });
  const expanded = (n) => button(new RegExp("^Round " + n)).getAttribute("aria-expanded");
  await button("View options").waitFor();
  assert.deepEqual(await Promise.all([1, 2, 3, 4].map(expanded)), ["false", "false", "false", "true"]);
  assert.equal(await page.locator("iframe").count(), 0);
  assert.equal(await page.getByText("Long explanation 4").isVisible(), false);
  await button(/^1 comment$/).click();
  await page.getByText("New information").waitFor();
  await page.getByLabel("Reply to the agent").fill("Unsent draft");
  await button(/^Round 3/).click();
  assert.equal(await expanded(4), "false");
  await page.getByText("Compare the first map.").waitFor();
  assert.equal(await page.getByText("Keep the dashed line.", { exact: true }).count(), 1);
  await button("Open prototype revision 1").click();
  const banner = page.getByTestId("prototype-banner");
  await banner.getByText(/Map 1 · revision 1/).waitFor();
  await button("Close the prototype").click();
  assert.equal(await expanded(3), "true");
  await button(/^Round 4/).click();
  await button(/^1 comment$/).click();
  assert.equal(await page.getByLabel("Reply to the agent").inputValue(), "Unsent draft");
  await button("Open prototype revision 3").click();
  await page.frameLocator("iframe:visible").locator("body").evaluate(() => {
    parent.postMessage({ source: "factory-prototype", type: "staged", adjustments: { labels: true } }, "*");
  });
  await button("Close the prototype").click();
  await button("View options").click();
  const sheet = page.getByRole("dialog");
  await sheet.getByText("labels: yes").waitFor();
  await sheet.getByLabel("In your own words").check();
  await sheet.getByLabel("Your answer").fill("Try both");
  const sent = Promise.withResolvers();
  await page.route("**/api/rounds/4/answer", (route) => {
    sent.resolve(route.request().postDataJSON());
    ticket.rounds[3].answer = { words: "Try both", at, preview_id: 13 };
    return route.fulfill({ json: { ticket } });
  });
  await button("Send answer").click();
  await page.getByText("Try both", { exact: true }).waitFor();
  assert.deepEqual(await sent.promise, { option: null, words: "Try both", adjustments: { labels: true }, preview_id: 13 });
  await page.getByText("Before the first round").click();
  await page.getByText("An early note").waitFor();
  await button("Idea actions").click();
  await page.getByRole("menuitem", { name: "Where it stands" }).click();
  await page.getByText(ticket.brief).waitFor();
  await page.goto(url + "?prototype=12");
  await banner.getByText(/Map 2 · revision 2/).waitFor();
  await page.keyboard.press("Escape");
  await banner.waitFor({ state: "hidden" });
});
