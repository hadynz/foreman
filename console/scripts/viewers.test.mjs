// The full-screen viewers: evidence (swipe between pictures, caption laid over, close) and a prototype (a banner that
// says it is one, and a Back that goes to its previous screen). The ticket is a real one of the Engine's; what it holds
// is put into the answer.
import assert from "node:assert/strict";
import { test } from "node:test";
import { shot, startJourney } from "./harness.mjs";

const picture = (text, colour) => `<svg xmlns="http://www.w3.org/2000/svg" width="390" height="844">
  <rect width="390" height="844" fill="${colour}"/><text x="30" y="120" font-size="40" fill="white">${text}</text></svg>`;
const item = (id, name, caption, media_type) =>
  ({ id, name, caption, media_type, on_change: false, size: 1000, created_at: "2026-01-01T00:00:00Z", url: `/api/evidence/${id}` });

async function ticketPage(t, viewport, put) {
  const { engine, browser } = await startJourney(t, { FACTORY_DEV: "1" });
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
  const dots = await viewer.locator("i").first().boundingBox();
  assert.ok(dots.y + dots.height <= (await viewer.getByTestId("evidence-label").boundingBox()).y);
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

function reviewed(id, caption, scenario, external, before_id, media = "image/png") {
  return {
    ...item(id, "same." + media.split("/")[1], caption, media),
    review: { ticket_round: 1, role: before_id ? "after" : "before", scenario, source: "external", external, before_id },
  };
}

const phone = { width: 390, height: 844 };
async function comparisonPage(t, evidence, viewport = phone) {
  const { engine, page, ticket } = await ticketPage(t, viewport, ticket => {
    ticket.title = "Reading list";
    ticket.evidence = evidence;
  });
  const open = async () => {
    await page.goto(engine.base + "/tickets/" + ticket.id);
    await page.locator("#ticket-evidence > summary").click();
  };
  const list = page.getByRole("list", { name: "Evidence" });
  const viewer = page.getByRole("dialog");
  const button = name => viewer.getByRole("button", { name, exact: true });
  return { page, open, list, viewer, button };
}

for (const viewport of [phone, { width: 1280, height: 900 }]) {
  test(`explicit pairs share a baseline and keep the divider, focus and scroll position at ${viewport.width}px`, async t => {
    const scenario = "Reading list on phone";
    const { page, open, list, viewer, button } = await comparisonPage(t, [
      reviewed(1, "Revision 1 has no progress.", scenario, "main"),
      reviewed(2, "First fix", scenario, "A", 1),
      item(3, "same.png", "Before: older unlabelled file", "image/png"),
      { ...item(4, "new.png", "New feature", "image/png"), review: { ticket_round: 1, role: "after" } },
      reviewed(5, "Progress in percentages.", scenario, "B", 1),
      reviewed(6, "Landscape", scenario, "C", 1),
      reviewed(7, "Unavailable", scenario, "D", 1),
    ], viewport);
    await page.route("**/api/evidence/*", route => {
      const id = route.request().url().split("/").pop();
      if (id === "7") return route.fulfill({ status: 404 });
      const svg = picture(id, "#375443");
      return route.fulfill({ contentType: "image/svg+xml", body: id === "6" ? svg.replace('width="390"', 'width="980"') : svg });
    });
    await open();
    assert.equal(await list.getByRole("listitem").count(), 6);
    assert.equal(await list.getByRole("button", { name: /Compare/ }).count(), 4);
    const entry = list.getByRole("button", { name: /main → B/ });
    await entry.scrollIntoViewIfNeeded();
    const scroll = () => page.locator("[data-page-scroll]").evaluate(el => el.scrollTop);
    const top = await scroll();
    await entry.click();
    const slider = viewer.getByRole("slider", { name: "Picture divider" });
    assert.equal(await slider.getAttribute("aria-valuenow"), "50");
    await viewer.getByText("4 of 6").waitFor();
    assert.deepEqual(await viewer.getByRole("link").evaluateAll(links => links.map(a => a.pathname)), ["/api/evidence/1", "/api/evidence/5"]);
    await viewer.getByText("Revision 1 has no progress.").waitFor();
    await viewer.getByText("Progress in percentages.").waitFor();
    const { x, y, width, height } = await slider.boundingBox();
    const middle = y + height / 3;
    if (viewport === phone) {
      const cdp = await page.context().newCDPSession(page);
      const touch = (type, fraction) => cdp.send("Input.dispatchTouchEvent", {
        type, touchPoints: type === "touchEnd" ? [] : [{ x: x + width * fraction, y: middle }],
      });
      await touch("touchStart", 0.9);
      await touch("touchMove", 0.25);
      await touch("touchEnd");
    } else {
      await page.mouse.move(x + width * 0.9, middle);
      await page.mouse.down();
      await page.mouse.move(x + width / 4, middle);
      await page.mouse.up();
    }
    assert.equal(await slider.getAttribute("aria-valuenow"), "25");
    for (const mode of ["After", "Before", "Divider"]) await button(mode).click();
    assert.equal(await slider.getAttribute("aria-valuenow"), "25");
    for (const [key, value] of [["Home", "0"], ["ArrowRight", "1"], ["End", "100"], ["ArrowLeft", "99"]]) {
      await slider.press(key);
      assert.equal(await slider.getAttribute("aria-valuenow"), value);
    }
    await viewer.getByText("4 of 6").waitFor();
    await button(viewport === phone ? "View separately" : "Both").click();
    assert.equal(await viewer.locator("figure img").count(), 2);
    assert.equal(await slider.count(), 0);
    await button("Next").click();
    await viewer.getByText(/different dimensions/).waitFor();
    assert.equal(await slider.count(), 0);
    await button("Next").click();
    await viewer.getByText("Picture unavailable").waitFor();
    assert.equal(await viewer.getByRole("link").count(), 2);
    await page.goBack();
    await viewer.waitFor({ state: "hidden" });
    await page.waitForFunction(() => document.activeElement.textContent.includes("main → B") && document.activeElement.tagName === "BUTTON");
    assert.equal(await scroll(), top);
    await list.getByRole("link", { name: "Open new.png at its full size" }).click();
    await viewer.getByText("3 of 6").waitFor();
    assert.equal(await slider.count(), 0);
    if (viewport === phone) {
      const cdp = await page.context().newCDPSession(page);
      for (const [type, x] of [["touchStart", 50], ["touchMove", 160], ["touchMove", 325], ["touchEnd"]]) {
        await cdp.send("Input.dispatchTouchEvent", { type, touchPoints: x ? [{ x, y: 400 }] : [] });
      }
    } else {
      await page.keyboard.press("ArrowLeft");
    }
    await viewer.getByText("2 of 6").waitFor();
    await button("Close the viewer").click();
    await viewer.waitFor({ state: "hidden" });
  });
}

test("text-only comparisons display literal output and retain individual originals", async t => {
  const { page, open, list, viewer } = await comparisonPage(t, [
    reviewed(1, "Order changed", "Book order", "main", undefined, "text/plain"),
    reviewed(2, "All three positions match", "Book order", "B", 1, "text/plain"),
  ]);
  const untrusted = '<img src="missing" onerror="window.executed=true"><script>window.executed=true</script>';
  await page.route("**/api/evidence/*", route => route.fulfill({
    contentType: "text/plain", body: route.request().url().endsWith("/1") ? untrusted : "The Glass Sea\nNight Train\nA Field of Stars",
  }));
  await open();
  await list.getByRole("button", { name: /Book order/ }).click();
  await viewer.getByText(untrusted).waitFor();
  await viewer.getByText(/The Glass Sea/).waitFor();
  assert.equal(await viewer.locator("img,script,iframe").count(), 0);
  assert.equal(await page.evaluate(() => window.executed), undefined);
  assert.deepEqual(await viewer.getByRole("link").evaluateAll(links => links.map(a => a.pathname)), ["/api/evidence/1", "/api/evidence/2"]);
});

// A small silent PCM track gives Chromium a real media clock, play promises and seek events
// without depending on a video encoder or timing the creation of a recording.
function silentTrack(seconds) {
  const samples = 8000 * seconds;
  const bytes = Buffer.alloc(44 + samples, 128);
  bytes.write("RIFF");
  bytes.writeUInt32LE(36 + samples, 4);
  bytes.write("WAVEfmt ", 8);
  bytes.writeUInt32LE(16, 16);
  bytes.writeUInt16LE(1, 20);
  bytes.writeUInt16LE(1, 22);
  bytes.writeUInt32LE(8000, 24);
  bytes.writeUInt32LE(8000, 28);
  bytes.writeUInt16LE(1, 32);
  bytes.writeUInt16LE(8, 34);
  bytes.write("data", 36);
  bytes.writeUInt32LE(samples, 40);
  return bytes;
}

test("recordings share transport, stop on close and explain separate playback", async t => {
  const { page, open, list, viewer, button } = await comparisonPage(t, [
    reviewed(1, "Wrong order", "Refresh", "main", undefined, "video/webm"),
    reviewed(2, "Order retained", "Refresh", "A", 1, "video/webm"),
    reviewed(3, "Longer", "Refresh", "B", 1, "video/webm"),
    reviewed(4, "Unavailable", "Refresh", "C", 1, "video/webm"),
  ]);
  await page.route("**/api/evidence/*", route => {
    const id = route.request().url().split("/").pop();
    if (id === "4") return route.fulfill({ status: 404 });
    const body = silentTrack(id === "3" ? 12 : 8);
    const range = route.request().headers().range;
    if (!range) return route.fulfill({ contentType: "audio/wav", body });
    const start = Number(range.match(/bytes=(\d+)/)[1]);
    return route.fulfill({
      status: 206, contentType: "audio/wav", body: body.subarray(start),
      headers: { "Accept-Ranges": "bytes", "Content-Range": `bytes ${start}-${body.length - 1}/${body.length}` },
    });
  });
  await open();
  const entry = list.getByRole("button", { name: /main → A/ });
  await entry.click();
  const players = viewer.locator("video");
  const seek = viewer.getByRole("slider", { name: "Seek both recordings" });
  await button("Play both").click();
  await page.waitForFunction(() => {
    const playing = document.querySelectorAll('[role="dialog"] video');
    return playing.length === 2 && [...playing].every(v => v.currentTime > 0);
  });
  assert.ok(await page.locator("video").evaluateAll(all => all.filter(v => !v.closest('[role="dialog"]')).every(v => v.paused)));
  await button("Pause both").click();
  assert.deepEqual(await players.evaluateAll(all => all.map(v => v.paused)), [true, true]);
  await seek.press("Home");
  await seek.press("ArrowRight");
  await viewer.getByText("1 of 3").waitFor();
  await seek.click();
  await page.waitForFunction(() => {
    const pair = document.querySelectorAll('[role="dialog"] video');
    return pair.length === 2 && [...pair].every(v => !v.seeking && v.currentTime === 4);
  });
  await button("Play both").click();
  const handles = await players.elementHandles();
  await page.keyboard.press("Escape");
  await viewer.waitFor({ state: "hidden" });
  for (const handle of handles) assert.ok(await handle.evaluate(video => video.paused));
  await entry.click();
  await seek.waitFor();
  await players.evaluateAll(all => all.forEach(v => { v.play = () => Promise.reject(new Error("Unavailable")); }));
  await button("Play both").click();
  await viewer.getByText(/couldn’t play together/).waitFor();
  assert.equal(await viewer.locator("video[controls]").count(), 2);
  await button("Next").click();
  await button("Previous").click();
  await seek.waitFor();
  await players.last().evaluate(video => { video.currentTime = 3; });
  await viewer.getByText(/out of sync/).waitFor();
  assert.equal(await viewer.locator("video[controls]").count(), 2);
  await button("Next").click();
  await viewer.getByText(/different lengths/).waitFor();
  assert.equal(await viewer.locator("video[controls]").count(), 2);
  await button("Next").click();
  await viewer.getByText(/After couldn’t play/).waitFor();
  assert.equal(await viewer.locator("video[controls]").count(), 2);
  assert.equal(await viewer.getByRole("link").count(), 2);
});
