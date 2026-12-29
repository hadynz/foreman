// Evidence is where the owner looks: above the comments on the ticket's page, and on its card on the Bench. The
// ticket is a real one of the Engine's; what its agent attached is put into the answer, as the fake agent attaches none.
import assert from "node:assert/strict";
import { test } from "node:test";
import { shot, startJourney } from "./harness.mjs";

const picture = (text, colour) => `<svg xmlns="http://www.w3.org/2000/svg" width="390" height="844">
  <rect width="390" height="844" fill="${colour}"/><text x="30" y="120" font-size="40" fill="white">${text}</text></svg>`;
const item = (id, name, caption, media_type, on_change = false) =>
  ({ id, name, caption, media_type, on_change, size: 1000, created_at: "2026-01-01T00:00:00Z", url: `/api/evidence/${id}` });
const EVIDENCE = [
  item(1, "before.png", "Before: the tabs cover the text.", "image/png"),
  item(2, "checks.txt", "The checks passed.", "text/plain"),
  item(3, "after.png", "After: the tabs have their own space.", "image/png"),
];

async function owner(t, viewport) {
  const { engine, browser, cleanup } = await startJourney(t, { FACTORY_DEV: "1" });
  const page = await browser.newPage({ viewport });
  // Finish the page's pending ticket reads before closing the browser.
  cleanup.defer(() => page.unrouteAll({ behavior: "wait" }));
  page.setDefaultTimeout(6000);
  const post = async (path, data) => {
    const answer = await page.request.post(engine.base + path, { headers: { "X-Factory-Request": "1" }, data });
    assert.ok(answer.ok(), path + " " + answer.status());
    return answer.json();
  };
  await post("/api/setup/claim", {
    name: "Sam", password: "a long enough password", code: await engine.until("setup code", engine.setupCode),
  });
  const { projects: [project] } = await post("/api/projects", { repos: ["garden-shop"] });
  const { ticket } = await post("/api/tickets", { project_id: project.id, title: "Keep the tabs below", wanted: "Fix the tabs.", start: true });
  await engine.until("the ticket is done", async () =>
    (await (await page.request.get(engine.base + "/api/tickets/" + ticket.id)).json()).ticket.state === "done");
  const shown = { evidence: EVIDENCE, url: "" };
  await page.route("**/api/tickets/" + ticket.id, async (route) => {
    const response = await route.fetch().catch(() => null);
    if (!response) return; // the page closed meanwhile
    const body = await response.json();
    body.ticket.evidence = shown.evidence;
    if (body.ticket.change && shown.url) body.ticket.change.url = shown.url;
    await route.fulfill({ response, json: body });
  });
  await page.route("**/api/evidence/*", (route) => {
    const [text, colour] = route.request().url().endsWith("/1") ? ["Before", "#7a3b3b"] : ["After", "#2f6b4f"];
    return route.fulfill({ contentType: "image/svg+xml", body: picture(text, colour) });
  });
  return { engine, page, ticket, shown };
}

for (const [name, viewport] of [["phone", { width: 390, height: 844 }], ["desktop", { width: 1280, height: 900 }]]) {
  test(`evidence comes before the comments on a ticket: ${name}`, async (t) => {
    const { engine, page, ticket, shown } = await owner(t, viewport);
    await page.goto(engine.base + "/tickets/" + ticket.id);
    const list = page.getByRole("list", { name: "Evidence" });
    const latest = page.getByRole("button", { name: "After: the tabs have their own space." });
    await latest.waitFor();
    assert.equal(await list.isVisible(), false);
    await page.getByRole("button", { name: /^\d+ comments?$/i }).click();
    await page.getByRole("button", { name: "View all evidence" }).click();
    await list.waitFor();
    assert.equal(await list.getByRole("img").count(), 2);
    // View all evidence scrolls smoothly. Compare positions within the page as it moves.
    const top = (locator) => locator.evaluate((el) =>
      el.getBoundingClientRect().top + el.closest("[data-page-scroll]").scrollTop);
    assert.ok(await top(latest) < await top(page.getByRole("list", { name: "Comments" })));
    assert.ok(await top(latest) < await top(page.getByRole("button", { name: "Follow up" })));
    // Two tall phone pictures must not push everything else away: each is held to a readable height.
    for (const img of await list.getByRole("img").all()) assert.ok((await img.boundingBox()).height <= 300);
    const full = list.getByRole("link", { name: "Open after.png at its full size" });
    assert.equal(await full.getAttribute("href"), "/api/evidence/3");
    assert.equal(await list.getByRole("link", { name: "checks.txt" }).getAttribute("href"), "/api/evidence/2");
    // A change with no address on the web has nowhere to show them, so nothing is said of it.
    assert.equal(await page.getByText("does not show every picture").count(), 0);
    await list.scrollIntoViewIfNeeded();
    await shot(page, `evidence-ticket-${name}`);

    shown.url = "https://github.com/sam/garden-shop/pull/7";
    await page.reload();
    await page.locator("#ticket-evidence > summary").click();
    await page.getByText("does not show every picture").waitFor();
    await shot(page, `evidence-no-token-${name}`, { fullPage: true });
    shown.evidence = EVIDENCE.map((one) => ({ ...one, on_change: one.media_type.startsWith("image/") }));
    await page.reload();
    await page.locator("#ticket-evidence > summary").click();
    await list.waitFor();
    assert.equal(await page.getByText("does not show every picture").count(), 0);
  });
}

test("a ticket's card on the Bench shows its pictures and opens the ticket", async (t) => {
  const { engine, page, ticket } = await owner(t, { width: 1280, height: 900 });
  await page.goto(engine.base + "/");
  const scene = page.getByRole("region", { name: "Bench", exact: true });
  await scene.getByRole("button", { name: "Inspect " + ticket.title }).first().click();
  const strip = scene.getByRole("link", { name: "See the evidence, 3" });
  await strip.waitFor();
  assert.equal(await strip.getByRole("img").count(), 2);
  await shot(page, "evidence-bench");
  await strip.click();
  await page.waitForURL("**/tickets/" + ticket.id);
});

test("the latest picture opens its comparison and Back returns to that preview", async t => {
  const { page, engine, ticket, shown } = await owner(t, { width: 390, height: 844 });
  const common = { ticket_round: 1, scenario: "Reading progress", source: "browser" };
  shown.evidence = [
    { ...item(1, "list.png", "No progress", "image/png"), review: { ...common, role: "before" } },
    { ...item(2, "list.png", "Percentages", "image/png"), review: { ...common, role: "after", before_id: 1 } },
    item(3, "order.txt", "Same order", "text/plain"),
  ];
  await page.goto(engine.base + "/tickets/" + ticket.id);
  const preview = page.getByRole("button", { name: "Compare · Reading progress" });
  await preview.click();
  const viewer = page.getByRole("dialog");
  await viewer.getByText("1 of 1").waitFor();
  await viewer.getByRole("slider").waitFor();
  await page.goBack();
  await viewer.waitFor({ state: "hidden" });
  await page.waitForFunction(() => document.activeElement.textContent === "Compare · Reading progress");
  await page.getByRole("button", { name: "View all evidence" }).click();
  const list = page.getByRole("list", { name: "Evidence" });
  await list.getByRole("link", { name: "order.txt" }).waitFor();
  assert.equal(await list.getByRole("listitem").count(), 2);
  await page.locator("#ticket-evidence > summary").getByText("3", { exact: true }).waitFor();
});
