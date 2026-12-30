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
    shown.sample?.(body.ticket);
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
  await page.waitForFunction(() => document.activeElement.getAttribute("aria-label") === "Compare · Reading progress");
  await page.getByRole("button", { name: "View all evidence" }).click();
  const list = page.getByRole("list", { name: "Evidence" });
  await list.getByRole("link", { name: "order.txt" }).waitFor();
  assert.equal(await list.getByRole("listitem").count(), 2);
  await page.locator("#ticket-evidence > summary").getByText("3", { exact: true }).waitFor();
});

// Stand in for the ticket answers from the Engine. The Engine tests exercise the actual push and update from main.
const A = "a17c9e21".repeat(5), B = "b493fe12".repeat(5), C = "c81d2534".repeat(5);
const reuseReason = "Only the test setup changed. The refresh and book order stayed the same.";
const readingList = (before) => `<svg xmlns="http://www.w3.org/2000/svg" width="320" height="232">
  <rect width="100%" height="100%" fill="#faf8f1"/>
  <text x="18" y="32" fill="#173e38" font-size="22" font-family="serif" font-weight="bold">Reading list</text>
  ${["The Paper Sea", "Orchard Lane", "A Quiet Sky"].map((n, i) => `<g transform="translate(18,${50 + 59*i})">
    <rect width="32" height="45" rx="2" fill="${["#365b54", "#af5438", "#3d5379"][i]}"/>
    <path d="M5 0V45M10 12H26M10 16H21" stroke="#ffffff77"/>
    <text x="44" y="26" font-family="sans-serif" font-size="16" fill="#183932">${n}</text>
    <text x="280" y="26" text-anchor="end" font-size="16" font-family="sans-serif" fill="#365b54">${before ? "" : ["68%", "42%", "15%"][i]}</text>
  </g>`).join("")}</svg>`;

function recording(page) {
  // A local video made from the same three titles keeps the recording usable without a fixture file.
  return page.evaluate(async (svg) => {
    const image = new Image();
    image.src = "data:image/svg+xml," + encodeURIComponent(svg);
    await image.decode();
    const canvas = document.createElement("canvas");
    canvas.width = image.width;
    canvas.height = image.height;
    const ctx = canvas.getContext("2d");
    const stream = canvas.captureStream(12);
    const recorder = new MediaRecorder(stream, { mimeType: "video/webm" });
    const bytes = new Promise((resolve) => {
      recorder.ondataavailable = async ({ data }) => resolve(Array.from(new Uint8Array(await data.arrayBuffer())));
    });
    recorder.start();
    for (let frame = 0; frame < 24; frame++) {
      ctx.drawImage(image, 0, 0);
      if (frame >= 8 && frame < 15) ctx.fillText("Refreshing…", 228, 29);
      await new Promise((resolve) => requestAnimationFrame(resolve));
    }
    recorder.stop();
    stream.getTracks().forEach((track) => track.stop());
    return bytes;
  }, readingList(false));
}

function sample(ticket, step) {
  const target = [null, A, B, B, C][step];
  const result = (file, source, status, reason) => ({
    ...file, review: { role: file.media_type === "text/plain" ? "verification" : "after",
      ticket_round: 1, state: "clean", commit_id: source, ...(file.name === "phone.png" && { before_id: 1 }) },
    freshness: { source, target, status, reason },
  });
  const phone = (id) => item(id, "phone.png", "Reading progress on a phone.", "image/png");
  const recording = item(2, "refresh.webm", "Book order after refresh.", "video/webm");
  const [status, reason] = [["no_target", "No change open yet."], ["match", "Clean capture"]][step] ??
    ["different", "Different revision"];
  ticket.evidence = [
    { ...item(1, "phone.png", "Main shows no progress.", "image/png"),
      review: { ticket_round: 1, role: "before", state: "clean", commit_id: "1320befe".repeat(5) } },
    step === 3 ? result(recording, A, "reused", reuseReason) : result(recording, A, status, reason),
    result(phone(3), A, status, reason),
  ];
  if (step >= 3) {
    const onB = step === 3 ? ["match", "Clean capture"] : ["different", "Different revision"];
    ticket.evidence.push(result(phone(4), B, ...onB),
      result(item(5, "order.txt", "All three positions match.", "text/plain"), B, ...onB));
  }
  if (step === 4) ticket.evidence.push(result(phone(6), C, "match", "Clean capture"));
  ticket.title = "Show reading progress on phones";
  ticket.project = "reading-list";
  ticket.after_merge = null;
  ticket.last_word = { body: "Progress now shows as a percentage.\n\nLarge text is unverified. No device was available.", at: new Date().toISOString() };
  ticket.state = !target ? "working" : step === 3 ? "approval" : "checks";
  ticket.change = !target ? null : { ...ticket.change, merged_at: null, title: ticket.title, host_number: 17,
    branch: "reading-progress", body: "Use percentages and preserve reading order.", head_commit: target,
    can_approve: step === 3, verification: step === 2 || step === 4 ? "Verifying checks" : "",
    checks: step === 1 || step === 3 ? ["Order", "Progress", "Layout"].map((name, index) => ({
      name, status: "completed", conclusion: step === 1 && !index ? "failure" : "success", url: "",
    })) : [] };
}

for (const [name, viewport] of [["phone", { width: 390, height: 844 }], ["desktop", { width: 1280, height: 900 }]]) {
  test(`reading list evidence follows the revision without moving the open viewer: ${name}`, async (t) => {
    const { engine, page, ticket, shown } = await owner(t, viewport);
    const video = await recording(page);
    let step = 0;
    shown.sample = (ticket) => sample(ticket, step);
    await page.route("**/api/evidence/*", (route) => {
      const id = route.request().url().split("/").at(-1);
      if (id === "5") return route.fulfill({ contentType: "text/plain", body: "The Paper Sea, Orchard Lane, A Quiet Sky" });
      if (id === "2") return route.fulfill({ contentType: "video/webm", body: Buffer.from(video) });
      return route.fulfill({ contentType: "image/svg+xml", body: readingList(id === "1") });
    });
    const refresh = async (next) => {
      step = next;
      await page.evaluate(() => document.dispatchEvent(new Event("visibilitychange")));
    };
    const preview = page.getByRole("region", { name: "Latest update" }).getByRole("button", { name: /^Compare · Comparison #1 and #/ });
    const dialog = page.getByRole("dialog");
    const list = page.getByRole("list", { name: "Evidence" });
    const update = page.getByRole("region", { name: "Latest update" });
    await page.goto(engine.base + "/tickets/" + ticket.id);
    await preview.getByText("No change open yet.", { exact: false }).waitFor();
    assert.match(await preview.innerText(), /Clean capture · a17c9e21/);
    await shot(page, `start-${name}`);
    await refresh(1);
    await preview.getByText("Matches a17c9e21").waitFor();
    await update.getByText("1 of 3 checks failed").waitFor();
    await shot(page, `a-${name}`);
    await refresh(2);
    await preview.getByText("Different revision").waitFor();
    await update.getByText(/New revision b493fe12/).waitFor();
    assert.match(await preview.innerText(), /a17c9e21\s+Reviewing b493fe12/);
    await shot(page, `b-${name}`);
    await preview.click();
    // The recording and the comparison are two entries. B adds a third entry,
    // without replacing A, its baseline, or the divider position.
    await dialog.getByText("2 of 2").waitFor();
    const divider = dialog.getByRole("slider", { name: "Picture divider" });
    await divider.press("Home");
    await refresh(3);
    await dialog.getByText("2 of 3").waitFor();
    assert.equal(await divider.getAttribute("aria-valuenow"), "0");
    await dialog.getByText("Different revision").waitFor();
    assert.deepEqual(await dialog.getByRole("link").evaluateAll(links => links.map(a => a.pathname)), ["/api/evidence/1", "/api/evidence/3"]);
    await page.keyboard.press("Escape");
    await preview.getByText("Matches b493fe12").waitFor();
    await page.getByRole("button", { name: "View all evidence" }).click();
    await list.getByText("Agent confirmed reuse").waitFor();
    await list.getByText(reuseReason).waitFor();
    assert.equal(await list.getByText("Different revision").count(), 1);
    assert.equal(await list.getByText("Matches b493fe12").count(), 2);
    const movie = list.getByRole("listitem").filter({ hasText: reuseReason });
    await movie.evaluate((el) => el.scrollIntoView({ block: "center", behavior: "instant" }));
    await movie.locator("video").evaluate(async (el) => { await el.play(); el.pause(); });
    await shot(page, `reuse-${name}`);
    const approve = update.getByRole("button", { name: "Approve and merge" });
    await approve.click();
    await dialog.getByText(/Revision b493fe12/).waitFor();
    await refresh(4);
    await dialog.waitFor({ state: "hidden" });
    await preview.getByText("Matches c81d2534").waitFor();
    assert.equal(await approve.count(), 0);
    assert.ok(await list.isVisible());
    assert.equal(await list.getByText("Agent confirmed reuse").count(), 0);
    assert.equal(await list.getByText("Different revision").count(), 4);
    await update.evaluate((el) => el.scrollIntoView({ block: "center", behavior: "instant" }));
    await shot(page, `c-${name}`);
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
  });
}

test("text-only results keep C when a response for B arrives late", async (t) => {
  const { engine, page, ticket, shown } = await owner(t, { width: 390, height: 844 });
  let head = B;
  let previous;
  shown.sample = (data) => {
    sample(data, head === B ? 3 : 4);
    data.evidence = [
      item(10, "old.txt", "Matches the current revision", "text/plain"),
      { ...item(11, "order.txt", "External run", "text/plain"), review: { role: "verification", state: "unknown" },
        freshness: { source: null, target: head, status: "unknown", reason: "No capture version reported." } },
      { ...item(12, "order.txt", "Local run", "text/plain"), review: { role: "verification", state: "changed", base_commit: A },
        freshness: { source: null, target: head, status: "changed", reason: "Changed working copy" } },
      { ...data.evidence[4], freshness: { source: head, target: head, status: "match", reason: "Clean capture" } },
    ];
    if (head === B) previous = data;
  };
  const delayed = Promise.withResolvers();
  await page.route("**/api/tickets/*/comments", async (route) => {
    await delayed.promise;
    await route.fulfill({ json: { ticket: previous } });
  });
  const update = page.getByRole("region", { name: "Latest update" });
  await page.goto(engine.base + "/tickets/" + ticket.id);
  await update.getByText("Matches b493fe12").waitFor();
  await update.getByRole("button", { name: "Ask for a change" }).click();
  await page.locator("#ticket-comment textarea").fill("Check once more.");
  const sent = page.waitForRequest("**/api/tickets/*/comments");
  await page.locator("#ticket-comment button[type=submit]").click();
  await sent;
  head = C;
  await page.evaluate(() => document.dispatchEvent(new Event("visibilitychange")));
  await update.getByText("Matches c81d2534").waitFor();
  delayed.resolve();
  await page.getByText("Change requested. The agent goes back to it.", { exact: true }).waitFor();
  assert.equal(await update.getByText("Matches b493fe12").count(), 0);
  await update.getByText("Matches c81d2534").waitFor();
  await page.getByRole("button", { name: "View all evidence" }).click();
  const list = page.getByRole("list", { name: "Evidence" });
  await list.getByText("Unclassified").waitFor();
  await list.getByText("Unknown origin").waitFor();
  assert.match(await list.innerText(), /Changed working copy · Based on a17c9e21/);
  assert.equal(await list.getByText("Matches c81d2534").count(), 1);
  await list.evaluate((el) => el.scrollIntoView({ block: "center", behavior: "instant" }));
  await shot(page, "output-phone");
});

for (const [name, viewport] of [["phone", { width: 390, height: 844 }], ["desktop", { width: 1280, height: 900 }]]) {
  test(`agreed design stays beside B on the ticket and Bench: ${name}`, async t => {
    const { engine, page, ticket, shown } = await owner(t, viewport);
    const endpoint = "/api/tickets/" + ticket.id;
    const settings = { Progress: "Percentages" };
    const video = await recording(page);
    const designs = [];
    let published = 2, mode = "reading";
    const original = readingList(false).replace("68%", "p. 204").replace("42%", "p. 126").replace("15%", "p. 45");
    function populate(data) {
      sample(data, 3);
      data.comments.push({ id: 93, who: "owner", author: "Reader", created_at: data.created_at,
        body: "Use percentages.", preview_id: 42, adjustments: settings });
      data.previews = [1, 2, 3].slice(0, published).map(rev => ({
        id: rev + 40, rev, title: ["Titles only", "Reading progress", "Compact list"][rev-1],
        created_at: data.created_at, has_thumbnail: true, path: "/previews/sample-" + rev + "/",
      }));
      data.designs = designs;
      const agreed = designs[0];
      if (agreed?.preview_id) data.evidence[3].design = { ...agreed, decision_id: agreed.id };
      const past = { ...item(6, "phone.png", "Previous round", "image/png"),
        review: { role: "after", ticket_round: 1 }, freshness: { status: "earlier_round", reason: "Previous round" } };
      data.round = 2;
      for (const file of data.evidence) file.review.ticket_round = 2;
      data.evidence.push(past);
      if (mode === "output") data.evidence = [data.evidence[4]];
      if (mode === "off" || mode === "output") {
        data.previews = [];
        data.designs = [];
        for (const file of data.evidence) delete file.design;
      }
    }
    shown.sample = populate;
    await page.route("**/api/prototypes/*/thumbnail", route => mode === "missing" ? route.fulfill({ status: 404 })
      : route.fulfill({ contentType: "image/svg+xml", body: original }));
    await page.route("**/api/evidence/*", route => {
      const id = route.request().url().split("/").at(-1);
      if (id === "2") return route.fulfill({ contentType: "video/webm", body: Buffer.from(video) });
      if (id === "5") return route.fulfill({ contentType: "text/plain", body: "The Paper Sea, Orchard Lane, A Quiet Sky" });
      return route.fulfill({ contentType: "image/svg+xml", body: readingList(id === "1") });
    });
    const decisions = [];
    await page.route("**" + endpoint + "/design", async route => {
      const body = route.request().postDataJSON();
      decisions.push(body);
      designs.unshift({ ...body, id: designs.length + 1, rev: body.preview_id && body.preview_id - 40,
        title: "Reading progress", created_at: ticket.created_at, kind: "ship", ticket_id: ticket.id, has_thumbnail: true });
      const data = structuredClone(ticket);
      populate(data);
      await route.fulfill({ json: { ticket: data } });
    });
    await page.goto(engine.base + "/tickets/" + ticket.id);
    await page.locator("#ticket-prototypes > summary").click();
    for (const n of [1, 2]) {
      const card = page.locator("#prototype-" + (40 + n));
      await card.getByText("Links and sharing").click();
      await card.getByRole("button", { name: "Use as agreed design" }).click();
      if (n === 2) {
        assert.equal(await card.getByRole("checkbox", { name: /Percentages/ }).isChecked(), true);
        await shot(page, "agree-" + name);
      }
      await card.getByRole("button", { name: n === 1 ? "Confirm design" : "Replace agreed design" }).click();
      await card.getByText("Agreed design", { exact: true }).waitFor();
    }
    assert.deepEqual(decisions[1], { expected: 1, preview_id: 42, adjustments: settings });
    published = 3;
    await page.reload();
    const latest = page.getByRole("region", { name: "Latest update" });
    await latest.getByText("Matches b493fe12").waitFor();
    await page.getByRole("button", { name: "View all evidence" }).click();
    const list = page.locator("#ticket-evidence");
    await list.getByText("4 active · 2 earlier").waitFor();
    await list.getByText("Progress: Percentages").waitFor();
    await list.getByText("Agent confirmed reuse").waitFor();
    await list.getByText("How we checked it").waitFor();
    const history = list.getByText("Earlier evidence", { exact: true });
    assert.equal(await list.getByText(/Earlier design/).isVisible(), false);
    await history.click();
    await list.getByText(/Earlier design · Revision 1/).waitFor();
    await history.click();
    const compare = list.getByRole("button", { name: /Design vs Built/ });
    await compare.click();
    const viewer = page.getByRole("dialog");
    await viewer.getByRole("slider").waitFor();
    await viewer.getByText(/Snapshot predates adjustments/).waitFor();
    assert.deepEqual(await viewer.getByRole("link").evaluateAll(links => links.map(a => a.pathname)),
      ["/api/prototypes/42/thumbnail", "/api/evidence/4"]);
    await viewer.getByRole("button", { name: "Before vs After" }).click();
    await viewer.getByRole("link", { name: /Original Before/ }).waitFor();
    await page.goBack();
    await viewer.waitFor({ state: "hidden" });
    assert.ok(await compare.evaluate(el => el === document.activeElement));
    await page.goto(engine.base + "/");
    await page.getByRole("button", { name: "Inspect " + ticket.title }).first().click();
    const strip = page.getByRole("link", { name: "See the evidence, 6" });
    await strip.getByText("Agreed design · Rev 2").waitFor();
    assert.equal(await strip.getByRole("img").first().getAttribute("src"), "/api/evidence/4");
    await strip.click();
    mode = "missing";
    await page.reload();
    await page.locator("#ticket-evidence > summary").click();
    await list.getByText("Snapshot unavailable.").waitFor();
    mode = "off";
    await page.reload();
    await latest.getByText("Matches b493fe12").waitFor();
    assert.equal(await page.getByText("What we agreed").count(), 0);
    mode = "output";
    await page.reload();
    await latest.getByRole("link", { name: "order.txt" }).waitFor();
    await page.goto(engine.base + "/");
    await page.getByRole("button", { name: "Inspect " + ticket.title }).first().click();
    await page.getByRole("link", { name: "Output · order.txt" }).waitFor();
  });
}

function reviewSample(data) {
  sample(data, 3);
  data.done_when = "Show revision 2 on phones with percentages instead of page numbers. Keep the same book order after refresh. Keep titles readable with large text.";
  data.wanted = "Show reading progress on phones.";
  data.last_word.body = "Progress now shows as a percentage. Book order stayed the same. I couldn’t check large text.";
  data.round = 2;
  for (const f of data.evidence) f.review.ticket_round = 2;
  data.evidence.push({ ...item(6, "phone.png", "Previous round", "image/png"),
    review: { role: "after", ticket_round: 1 }, freshness: { status: "earlier_round", reason: "Earlier round" } });
  data.designs = [2, 1].map(rev => ({ id: rev, rev, preview_id: rev + 40, has_thumbnail: true,
    title: rev === 2 ? "Reading progress" : "Titles only", adjustments: rev === 2 ? { Progress: "Percentages" } : {},
    created_at: "2025-12-0" + rev + "T10:00:00Z", kind: "ship", ticket_id: data.id }));
  data.evidence[3].design = { ...data.designs[0], decision_id: 2 };
  const criteria = ["Show revision 2 on phones", "Keep the same book order", "Keep titles readable with large text"].map((wording, i) => ({
    id: i + 1, wording, authority: i === 2 ? "proposed" : "confirmed", version: 1,
    source_ref: "done_when", source_words: wording,
    assessment: { id: i + 2, criterion_id: i + 1, version: 1, ticket_round: 2, target_commit: B,
      explanation: ["Progress shows as a percentage.", "All three positions match.", "No device available."][i],
      result: i === 2 ? "unverified" : "demonstrated", file_ids: [[4], [2, 5], []][i], gaps: "", created_at: data.created_at },
  }));
  data.criteria_review = { criteria, earlier_versions: [], ticket_round: 2, target_commit: B, history: [
    { ...criteria[0].assessment, id: 1, target_commit: A, file_ids: [3], reason: "earlier_revision" },
  ] };
}

for (const [name, viewport] of [["phone", { width: 390, height: 844 }], ["desktop", { width: 1280, height: 900 }]]) {
  test(`criteria review keeps each row, viewer and approval on its own revision: ${name}`, async t => {
    const { engine, page, ticket, shown } = await owner(t, viewport);
    const video = await recording(page);
    const loads = [], approvals = [];
    let moved = false, many = false, corrected = false;
    shown.sample = data => {
      reviewSample(data);
      const review = data.criteria_review;
      const [first, order, large] = review.criteria;
      if (corrected) {
        review.earlier_versions.push({ ...large });
        review.history.unshift({ ...large.assessment, reason: "earlier_wording" });
        Object.assign(large, { version: 2, wording: "Keep titles readable at 200%", authority: "owner", assessment: null });
      }
      if (many) {
        first.wording += " on narrow screens ".repeat(16);
        first.assessment.file_ids.push(2);
        order.assessment = { ...order.assessment, file_ids: [3], result: "partly_demonstrated", gaps: "Only A was checked" };
        for (let id = 7; id <= 15; id++) data.evidence.push({ ...data.evidence[5], id, url: "/api/evidence/" + id });
        data.evidence.push(data.evidence[0]);
      }
      if (moved) {
        review.target_commit = data.change.head_commit = C;
        data.change.can_approve = false;
        data.change.verification = "Verifying checks";
        for (const row of review.criteria) {
          if (row.assessment) review.history.unshift({ ...row.assessment, reason: "earlier_revision" });
          row.assessment = null;
        }
        for (const f of data.evidence) {
          if (f.freshness && f.review.ticket_round === 2) f.freshness = {
            status: "different", reason: "Different revision", source: f.review.commit_id, target: C,
          };
        }
        data.evidence.push({ ...data.evidence[3], id: 16, url: "/api/evidence/16",
          review: { ...data.evidence[3].review, commit_id: C }, freshness: { status: "match", target: C, source: C } });
      }
    };
    await page.route("**/api/prototypes/*/thumbnail", route => {
      loads.push("design");
      return route.fulfill({ contentType: "image/svg+xml", body: readingList(false).replace("68%", "p. 204") });
    });
    await page.route("**/api/evidence/*", route => {
      const id = route.request().url().split("/").at(-1);
      loads.push(id);
      if (id === "2") return route.fulfill({ contentType: "video/webm", body: Buffer.from(video) });
      if (id === "5") return route.fulfill({ contentType: "text/plain", body: "The Paper Sea, Orchard Lane, A Quiet Sky <b>3</b>" });
      return route.fulfill({ contentType: "image/svg+xml", body: readingList(id === "1") });
    });
    await page.route("**/api/tickets/*/approve", route => {
      approvals.push(route.request().postDataJSON());
      return route.fulfill({ status: 409, json: {} });
    });
    const url = engine.base + "/tickets/" + ticket.id;
    const refresh = () => page.evaluate(() => document.dispatchEvent(new Event("visibilitychange")));
    const tab = name => page.getByRole("tab", { name });
    const rows = page.getByRole("table", { name: "Criteria" }).locator("tbody tr");
    const button = name => page.getByRole("button", { name });
    const viewer = page.getByRole("dialog");
    const position = () => page.evaluate(() => [scrollY, document.querySelector("[data-page-scroll]").scrollTop]);
    await page.goto(url);
    await rows.nth(2).getByText("No device available.").waitFor();
    assert.equal(await rows.count(), 3);
    assert.equal(await tab("Criteria 3").getAttribute("aria-selected"), "true");
    assert.equal(await tab("Evidence 6").count(), 1);
    assert.equal(await tab("Checks 3").count(), 1);
    assert.deepEqual(loads, []);
    const boxes = await page.getByRole("tab").evaluateAll(tabs => tabs.map(tab => tab.getBoundingClientRect().toJSON()));
    assert.ok(boxes[1].left - boxes[0].right <= 18 && boxes[2].left - boxes[1].right <= 18);
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
    await shot(page, "criteria-" + name);
    const compare = button(/^Compare ·/);
    await compare.focus();
    const origin = await position();
    await compare.press("Enter");
    const divider = viewer.getByRole("slider");
    await divider.press("End");
    await viewer.getByRole("button", { name: "Design vs Built" }).click();
    await viewer.getByText(/Snapshot predates adjustments/).waitFor();
    await page.goBack();
    await page.waitForFunction(() => document.activeElement?.getAttribute("aria-label")?.startsWith("Compare ·"));
    assert.deepEqual(await position(), origin);
    await button(/^Design ·/).click();
    await viewer.getByText(/Snapshot predates adjustments/).waitFor();
    await button("Close the viewer").click();
    await page.waitForFunction(() => document.activeElement?.getAttribute("aria-label")?.startsWith("Design ·"));
    await button(/^Recording ·/).click();
    await viewer.getByText(reuseReason).waitFor();
    await viewer.locator("video").evaluate(async el => { await el.play(); el.pause(); });
    await page.keyboard.press("Escape");
    await button(/^Output ·/).click();
    await viewer.locator("pre").getByText(/A Quiet Sky <b>3<\/b>/).waitFor();
    assert.equal(await viewer.locator("pre b").count(), 0);
    await button("Close the viewer").click();
    await page.waitForFunction(() => document.activeElement?.getAttribute("aria-label")?.startsWith("Output ·"));
    await tab("Criteria").press("ArrowRight");
    await page.getByText("4 active · 2 earlier").waitFor();
    await page.getByText("Progress: Percentages").waitFor();
    await page.getByText("Agent confirmed reuse").waitFor();
    assert.equal(await page.locator("#earlier-evidence").evaluate(el => el.open), false);
    await shot(page, "review-evidence-" + name);
    await tab("Evidence").press("ArrowRight");
    await page.getByRole("table", { name: "Checks", exact: true }).getByText("Layout").waitFor();
    await shot(page, "review-checks-" + name);
    await tab("Checks").press("Home");
    await button("Review wording").click();
    await page.getByText("Original · What done looks like").waitFor();
    await shot(page, "wording-" + name);
    await button(/^Correct Keep titles/).click();
    await page.getByLabel("Correct criterion").fill("Keep titles readable at 200%");
    await page.route("**/api/tickets/*/criteria/correct", route => {
      assert.deepEqual(route.request().postDataJSON(), { criterion_id: 3, version: 1, wording: "Keep titles readable at 200%",
        source_ref: "clarification", source_words: "Keep titles readable at 200%" });
      corrected = true;
      return route.fulfill({ json: { id: 3, version: 2 } });
    });
    await button("Save wording").click();
    await page.getByText("Wording v2").waitFor();
    await button(/^Done$/).click();
    await rows.nth(2).getByText("Unassessed").waitFor();
    assert.doesNotMatch(await rows.nth(2).innerText(), /Unverified/);
    await button("Earlier evidence").click();
    const history = page.locator("#earlier-evidence");
    await history.getByText("No device available.").waitFor();
    assert.equal(await history.locator("details").count(), 0);
    assert.equal(await tab("Evidence").getAttribute("aria-selected"), "true");
    assert.ok(await history.locator("summary").evaluate(el => el === document.activeElement));
    await tab("Criteria").click();
    many = true;
    await refresh();
    await tab("Evidence 15").waitFor();
    await rows.nth(1).getByText("Partly demonstrated").waitFor();
    await rows.nth(1).getByText("Only A was checked").waitFor();
    await rows.nth(1).getByText("No current or reused result.").waitFor();
    assert.match(await rows.nth(1).innerText(), /a17c9e21/);
    assert.equal(await rows.count(), 3);
    assert.equal(await rows.first().getByRole("button").first().innerText(), "Compare");
    await rows.last().evaluate(el => el.scrollIntoView({ block: "center" }));
    assert.ok(await tab("Checks").evaluate(el => el.getBoundingClientRect().top >= 40 && el.getBoundingClientRect().bottom <= innerHeight));
    const approve = button("Approve and merge");
    await approve.click();
    await viewer.getByText(/Revision b493fe12/).waitFor();
    moved = true;
    await refresh();
    await viewer.waitFor({ state: "hidden" });
    assert.equal(await approve.count(), 0);
    assert.deepEqual(approvals, []);
    await rows.first().getByText("Unassessed").waitFor();
    assert.match(await rows.first().innerText(), /Earlier revision only/);
    assert.equal(await rows.count(), 3);
    moved = false;
    await page.reload();
    await rows.first().getByRole("button", { name: /^Compare/ }).click();
    await divider.press("Home");
    moved = true;
    await refresh();
    await viewer.getByText(/New revision/).waitFor();
    assert.equal(await divider.getAttribute("aria-valuenow"), "0");
    assert.deepEqual(await viewer.getByRole("link").evaluateAll(links => links.map(a => a.pathname)),
      ["/api/evidence/1", "/api/evidence/4"]);
    await page.goBack();
    await viewer.waitFor({ state: "hidden" });
    assert.equal(await tab("Criteria 3").getAttribute("aria-selected"), "true");
  });
}

test("compact free text and old files stay usable with optional modules off, including private edits", async t => {
  const { engine, page, ticket, shown } = await owner(t, { width: 390, height: 844 });
  const endpoint = "/api/tickets/" + ticket.id;
  const read = async () => (await (await page.request.get(engine.base + endpoint)).json()).ticket;
  const original = await read();
  const writes = [];
  page.on("request", req => { if (req.method() === "POST") writes.push(new URL(req.url()).pathname); });
  await page.route("**/api/meta", async route => {
    const response = await route.fetch();
    const meta = await response.json();
    for (const name of ["ideas", "browser", "machines", "reviews", "web_push"]) meta.modules[name] = false;
    await route.fulfill({ response, json: meta });
  });
  const words = "Keep all three books in order after refresh.";
  shown.sample = data => { data.done_when = words; };
  await page.goto(engine.base + "/tickets/" + ticket.id);
  const button = name => page.getByRole("button", { name });
  await button("View all evidence").waitFor();
  assert.equal(await page.getByRole("tablist", { name: "Review" }).count(), 0);
  await button("Review wording").click();
  await page.locator("#ticket-review").getByText(words, { exact: true }).waitFor();
  await button("Add criterion").click();
  await page.getByLabel("New criterion").fill("Keep the book order");
  await button("Save wording").click();
  await button(/^Correct Keep the book order/).click();
  await page.getByLabel("Correct criterion").fill("Check the order after refresh");
  await button("Save wording").click();
  await page.getByText("Wording v2").waitFor();
  await button(/^Done$/).click();
  await page.getByRole("tab", { name: "Criteria 1" }).waitFor();
  await page.getByText("Unassessed", { exact: true }).waitFor();
  await page.getByRole("tab", { name: "Evidence 3" }).click();
  await page.getByText("Files without a role").waitFor();
  assert.equal(await page.getByText("Unclassified", { exact: true }).count(), 3);
  assert.equal(await page.getByText("What we agreed").count(), 0);
  const saved = await read();
  assert.equal(saved.criteria_review.criteria[0].wording, "Check the order after refresh");
  assert.equal(saved.done_when, original.done_when);
  assert.deepEqual(saved.comments, original.comments);
  assert.deepEqual(saved.sessions, original.sessions);
  assert.deepEqual(writes, [endpoint + "/criteria", endpoint + "/criteria/correct"]);

  let confirmed = false;
  shown.sample = data => {
    reviewSample(data);
    data.evidence = [data.evidence[4]];
    data.criteria_review.criteria = [{ ...data.criteria_review.criteria[2], authority: confirmed ? "confirmed" : "proposed" }];
    data.criteria_review.history = [];
  };
  await page.route("**" + endpoint + "/criteria/confirm", route => {
    assert.deepEqual(route.request().postDataJSON(), { criterion_id: 3, version: 1 });
    confirmed = true;
    return route.fulfill({ json: { message: "Criterion confirmed." } });
  });
  await page.reload();
  await button("Review wording").click();
  await button(/^Confirm Keep titles/).click();
  await page.getByText("Wording confirmed.").waitFor();
  await button(/^Done$/).click();
  await page.getByText("Unverified", { exact: true }).waitFor();
  assert.equal(await page.getByText("Proposed", { exact: true }).count(), 0);
  await page.getByRole("tab", { name: "Evidence 1" }).click();
  await page.getByText("How we checked it").waitFor();
  assert.equal(await page.getByText("What we agreed").count(), 0);
  shown.evidence = [];
  shown.sample = data => { data.change = null; };
  await page.reload();
  await page.getByRole("tab", { name: "Evidence 0" }).click();
  await page.getByText("No evidence attached.").waitFor();
  await page.getByRole("tab", { name: "Checks 0" }).click();
  await page.getByText("No change open yet.", { exact: true }).waitFor();
});

for (const [name, viewport] of [["phone", { width: 390, height: 844 }], ["desktop", { width: 1280, height: 900 }]]) {
  test(`evidence gaps lead to rows, reused files, history and empty groups: ${name}`, async t => {
    const { engine, page, ticket, shown } = await owner(t, viewport);
    const summary = page.getByRole("complementary", { name: "Evidence review" });
    const gap = (reason, criteria = [], files = [], detail = "") => ({ reason, criteria, files, detail });
    let mode = "reading";
    shown.sample = data => {
      reviewSample(data);
      data.evidence_summary = { scope: "existing-visual", explanation: "", reused: [2],
        gaps: [gap("unverified", [3], [], "No device available.")] };
      if (mode === "prior") {
        data.evidence_summary = { scope: "unknown", explanation: "", reused: [],
          gaps: [gap("different", [1, 2], [3]), gap("unassessed", [3])] };
        data.criteria_review.criteria[2].assessment = null;
      }
      if (mode === "empty" || mode === "supported" || mode === "text") {
        data.criteria_review.criteria = [];
        data.criteria_review.history = [];
        data.designs = [];
        data.evidence = mode === "supported" ? [data.evidence[3]] : [];
        data.evidence_summary = mode === "text"
          ? { scope: "not-applicable", explanation: "Glossary wording only.", reused: [], gaps: [] }
          : { scope: "new-visual", explanation: "", reused: [], gaps: mode === "empty" ? [gap("missing_visual")] : [] };
      }
    };
    await page.goto(engine.base + "/tickets/" + ticket.id);
    await summary.getByText("No device available.").waitFor();
    await page.getByText("All 3 checks passed").waitFor();
    const approve = page.getByRole("button", { name: "Approve and merge" });
    assert.ok(await approve.isEnabled());
    await page.getByRole("tab", { name: "Checks 3" }).click();
    assert.equal(await page.getByRole("table", { name: "Checks" }).getByText("Passed").count(), 3);
    await summary.getByRole("button", { name: /large text/ }).press("Enter");
    await page.locator('[data-criterion="3"]:focus').waitFor();
    await summary.locator("summary").click();
    await summary.getByText(reuseReason).waitFor();
    await summary.getByRole("button", { name: /refresh.webm/ }).click();
    await page.locator('[data-file="2"]:focus').waitFor();
    mode = "prior";
    await page.reload();
    await summary.getByText("Evidence scope unknown").waitFor();
    assert.equal(await summary.getByText(/Evidence from another revision/).count(), 1);
    assert.equal(await summary.getByRole("button").count(), 4);
    await summary.getByRole("button", { name: /phone.png/ }).click();
    await page.locator('#earlier-evidence[open] [data-file="3"]:focus').waitFor();
    mode = "text";
    await page.reload();
    await summary.getByText("Glossary wording only.").waitFor();
    assert.equal(await summary.getByRole("button").count(), 0);
    mode = "empty";
    await page.reload();
    await summary.getByRole("button", { name: "What we built" }).click();
    await page.locator("#ticket-evidence[open] [data-built]:focus").waitFor();
    await page.getByText("No implementation picture or recording attached.").waitFor();
    mode = "supported";
    await page.evaluate(() => document.dispatchEvent(new Event("visibilitychange")));
    await summary.waitFor({ state: "detached" });
    await page.getByRole("button", { name: "Reading progress on a phone." }).waitFor();
    assert.ok(await approve.isEnabled());
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
  });
}
