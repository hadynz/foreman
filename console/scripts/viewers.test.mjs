// The full-screen viewers: evidence (swipe between pictures, caption laid over, close) and a prototype (a banner that
// says it is one, and a Back that goes to its previous screen). The ticket is a real one of the Engine's; what it holds
// is put into the answer.
import assert from "node:assert/strict";
import { test } from "node:test";
import { chromium } from "playwright";
import { shot, startEngine } from "./harness.mjs";

const picture = (text, colour) => `<svg xmlns="http://www.w3.org/2000/svg" width="390" height="844">
  <rect width="390" height="844" fill="${colour}"/><text x="30" y="120" font-size="40" fill="white">${text}</text></svg>`;
const item = (id, name, caption, media_type) =>
  ({ id, name, caption, media_type, on_change: false, size: 1000, created_at: "2026-01-01T00:00:00Z", url: `/api/evidence/${id}` });

async function ticketPage(t, viewport, put) {
  const engine = await startEngine({ FACTORY_DEV: "1" });
  const browser = await chromium.launch();
  t.after(async () => { await browser.close(); await engine.stop(); });
  const page = await browser.newPage({ viewport });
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
  const { ticket } = await post("/api/tickets", { project_id: project.id, title: "Keep the tabs below", wanted: "Fix the tabs." });
  put(ticket);
  await page.route("**/api/tickets/" + ticket.id, (route) => route.fulfill({ json: { ticket } }));
  return { engine, page, ticket };
}

test("evidence opens full screen, swipes between pictures, and shows its caption on a tap", async (t) => {
  const { engine, page, ticket } = await ticketPage(t, { width: 390, height: 844 }, (ticket) => {
    ticket.evidence = [
      item(1, "before.png", "Before: the tabs cover the text.", "image/png"),
      item(2, "checks.txt", "The checks passed.", "text/plain"),
      item(3, "after.png", "After: the tabs have their own space.", "image/png"),
    ];
  });
  await page.route("**/api/evidence/*", (route) => route.fulfill({
    contentType: "image/svg+xml", body: route.request().url().endsWith("/1") ? picture("Before", "#7a3b3b") : picture("After", "#2f6b4f"),
  }));
  await page.goto(engine.base + "/tickets/" + ticket.id);
  await page.locator("#ticket-evidence > summary").click();
  await page.getByRole("link", { name: "Open after.png at its full size" }).click();
  const viewer = page.getByRole("dialog");
  await viewer.getByText("2 of 2").waitFor(); // the text file is not a picture: it is not in the viewer
  const caption = viewer.getByTestId("evidence-label");
  assert.equal(await caption.isVisible(), false);
  await viewer.locator("img").nth(1).click();
  await caption.getByText("After: the tabs have their own space.").waitFor();
  await shot(page, "viewer-evidence");
  await viewer.locator("img").nth(1).click();
  await caption.waitFor({ state: "hidden" });
  await page.keyboard.press("ArrowLeft");
  await viewer.getByText("1 of 2").waitFor();
  await viewer.locator("img").nth(0).click();
  await caption.getByText("Before: the tabs cover the text.").waitFor();
  await viewer.getByRole("button", { name: "Close the viewer" }).click();
  await viewer.waitFor({ state: "hidden" });
  await page.getByRole("link", { name: "Open before.png at its full size" }).click();
  await viewer.getByText("1 of 2").waitFor();
  await page.keyboard.press("Escape");
  await viewer.waitFor({ state: "hidden" });
});

test("a prototype opens full screen under a banner, and Back goes to its previous screen", async (t) => {
  const { engine, page, ticket } = await ticketPage(t, { width: 390, height: 844 }, (ticket) => {
    ticket.previews = [{ id: 41, rev: 1, title: "Search", created_at: ticket.created_at, path: "/previews/example/" }];
  });
  // Two screens in the prototype's own history, and it answers a "back" as the factory's script for prototypes does.
  await page.route("**/previews/example/", (route) => route.fulfill({ contentType: "text/html", body: `<body>
    <p id="where">List</p><button onclick="history.pushState({}, '', '#detail'); where.textContent = 'Detail'">Open</button>
    <script>
      addEventListener("popstate", () => { where.textContent = location.hash ? "Detail" : "List"; });
      addEventListener("message", (e) => { if (e.data && e.data.type === "back") history.back(); });
    </script></body>` }));
  await page.goto(engine.base + "/tickets/" + ticket.id);
  assert.equal(await page.locator("iframe").count(), 0);
  await page.getByText("All prototypes", { exact: true }).click();
  const open = page.getByRole("button", { name: "Rev 1 · Search" });
  await open.click();
  const banner = page.getByTestId("prototype-banner");
  await banner.getByText("PROTOTYPE · not the real thing").waitFor();
  const frame = page.frameLocator("iframe");
  const box = await page.locator("iframe").boundingBox();
  assert.ok(box.width >= 390 && box.height > 700, "the prototype fills the screen under the banner");
  await frame.getByRole("button", { name: "Open" }).click();
  await frame.getByText("Detail", { exact: true }).waitFor();
  await shot(page, "viewer-prototype");
  await banner.getByRole("button", { name: "Back to the previous screen" }).click();
  await frame.getByText("List", { exact: true }).waitFor();
  await banner.getByRole("button", { name: "Close the prototype" }).click();
  await banner.waitFor({ state: "hidden" });
  // A closed viewer takes no space. Reopening keeps the original frame and its navigation.
  assert.equal(await page.locator("iframe").boundingBox(), null);
  await open.click();
  await frame.getByText("List", { exact: true }).waitFor();
  await frame.getByRole("button", { name: "Open" }).click();
  await banner.getByRole("button", { name: "Close the prototype" }).click();
  await open.click();
  await frame.getByText("Detail", { exact: true }).waitFor();
});

test("the question opens its own revision, even with a newer prototype and no thumbnail", async (t) => {
  const question = "Keep this layout?";
  const { engine, page, ticket } = await ticketPage(t, { width: 390, height: 844 }, (ticket) => {
    const at = ticket.created_at;
    ticket.state = "needs_owner";
    ticket.sessions = [{ id: 8, agent: "fake", state: "needs_owner", turns: [], question, question_preview_id: 41 }];
    ticket.last_word = { body: question, at };
    ticket.comments = [
      { id: 1, who: "owner", body: "Try both.", created_at: at, preview_id: 42 },
      { id: 2, who: "agent", body: question, created_at: at, preview_id: 41 },
    ];
    ticket.previews = [1, 2].map((rev) => ({
      id: 40 + rev, rev, title: "Layout " + rev, created_at: at, path: "/previews/layout-" + rev + "/",
    }));
  });
  await page.route("**/api/sessions/8/events?*", (route) => route.fulfill({
    json: { state: "needs_owner", events: [], turns: [] },
  }));
  await page.route("**/previews/layout-*/", (route) => route.fulfill({ contentType: "text/html", body: "Layout" }));
  await page.goto(engine.base + "/tickets/" + ticket.id);
  const asks = page.getByRole("region", { name: "The agent asks" });
  await asks.getByText(question).waitFor();
  assert.equal(await page.locator("iframe").count(), 0);
  assert.equal(await page.locator("#ticket-prototypes").evaluate((el) => el.open), false);
  const open = asks.getByRole("button", { name: "Open prototype revision 1, Layout 1" });
  await open.click();
  await page.getByTestId("prototype-banner").getByText(/Layout 1/).waitFor();
  await page.getByLabel("Close the prototype").click();
  await asks.getByRole("button", { name: "1 comment" }).click();
  assert.equal(await page.getByText(question).count(), 1);
  await asks.getByRole("button", { name: "Open prototype revision 2" }).click();
  await page.getByTestId("prototype-banner").getByText(/Layout 2/).waitFor();
  await page.getByLabel("Close the prototype").click();
  await asks.getByRole("button", { name: "Answer", exact: true }).click();
  assert.equal(await asks.getByLabel("Feedback for").inputValue(), "41");

  // A subsequent question with no link must not silently pick the latest revision.
  ticket.sessions[0].question_preview_id = null;
  ticket.comments[1].preview_id = null;
  await page.reload();
  await asks.getByText(question).waitFor();
  assert.equal(await asks.getByRole("button", { name: /Open prototype/ }).count(), 0);
  await page.getByText("All prototypes", { exact: true }).click();
  await page.locator("#prototype-42").getByRole("button", { name: /Rev 2/ }).waitFor();
  await page.goto(engine.base + "/tickets/" + ticket.id + "?focus=activity");
  await page.getByRole("list", { name: "Activity" }).waitFor();
  assert.ok(await page.locator("#ticket-activity > summary").evaluate((el) => document.activeElement === el));
});
