import assert from "node:assert/strict";
import { test } from "node:test";
import { startJourney, shot } from "./harness.mjs";

async function owner(t, width = 1024, deviceScaleFactor = 1) {
  const { engine, browser } = await startJourney(t, { FACTORY_DEV: "1" });
  const page = await browser.newPage({ viewport: { width, height: 900 }, deviceScaleFactor, hasTouch: width <= 390 });
  page.setDefaultTimeout(6000);
  const post = async (path, data) => {
    const r = await page.request.post(engine.base + path, {
      headers: { "X-Factory-Request": "1" },
      data,
    });
    assert.ok(r.ok(), path + " " + r.status());
    return r.json();
  };
  await post("/api/setup/claim", {
    name: "Sam",
    password: "a long enough password",
    code: await engine.until("setup code", engine.setupCode),
  });
  const scene = page.getByRole("region", { name: "Bench", exact: true });
  const button = (name) => scene.getByRole("button", { name, exact: true });
  // Home is always the Bench.
  async function open() {
    await page.goto(engine.base + "/");
    await scene.waitFor();
  }
  // Another page and back without reloading: from the sidebar, or on a phone from the menu.
  async function visit(name) {
    const menu = page.getByRole("button", { name: /^Menu(,|$)/ });
    if (await menu.isVisible()) await menu.click();
    await page.getByRole("navigation", { name: "Pages" }).getByRole("link", { name, exact: true }).click();
  }
  return { page, engine, post, scene, button, visit, open };
}

// Nothing is fixed below the page on a phone: the writing area is the last thing on the screen, fully in view.
async function inView(page, locator, why) {
  const box = await locator.boundingBox();
  assert.ok(box.y + box.height <= page.viewportSize().height, why);
}

// The viewport changes before the ResizeObserver has repositioned the Bench pieces.
async function waitForBenchWidth(page) {
  await page.waitForFunction(() => {
    const canvas = document.querySelector(".bench-stage canvas");
    return canvas.width === canvas.parentElement.clientWidth * devicePixelRatio;
  });
}

// Tests that exercise project navigation need visible work on each platform.
async function grouped(page, drafts = false) {
  await page.addInitScript(show => {
    if (!localStorage.getItem("factory.home.tickets"))
      localStorage.setItem("factory.home.tickets", JSON.stringify({ drafts: show, groupByProject: true }));
  }, drafts);
}

async function projectsWithDrafts(page, post, repos) {
  const { projects } = await post("/api/projects", { repos });
  for (const project of projects) {
    await post("/api/tickets", { project_id: project.id, title: "Trail", wanted: "Mark a trail", start: false });
  }
  await grouped(page, true);
  return projects;
}

test("Home is the Bench even before the first project, with no view to choose", async (t) => {
  const { page, scene, visit, open } = await owner(t, 375);
  await open();
  await page.getByText(/not ready to ship its first ticket/).waitFor();
  await page.reload();
  await scene.waitFor();
  assert.equal(await page.getByRole("radiogroup", { name: "View" }).count(), 0);
  await visit("By stage");
  await page.waitForURL("**/stages");
  await scene.waitFor({ state: "detached" });
  await visit("Home");
  await scene.waitFor();
});

test("one selected ticket read and a real return", async (t) => {
  const { page, post, open, button, scene } = await owner(t);
  const {
    projects: [p],
  } = await post("/api/projects", { repos: ["kitchen"] });
  const { ticket } = await post("/api/tickets", {
    project_id: p.id,
    title: "Lights question",
    wanted: "Ask a question",
    start: true,
  });
  const ids = [];
  page.on("request", (r) => {
    const m = new URL(r.url()).pathname.match(/^\/api\/tickets\/(\d+)$/);
    if (m) ids.push(Number(m[1]));
  });
  await open();
  const piece = button("Inspect Lights question");
  await piece.waitFor();
  assert.equal(await button("Back to all projects").count(), 0);
  assert.equal(await button("Open kitchen").count(), 0);
  assert.deepEqual(ids, []);
  const read = page.waitForResponse((r) => new URL(r.url()).pathname === "/api/tickets/" + ticket.id);
  await piece.click();
  await read;
  assert.deepEqual([...new Set(ids)], [ticket.id]);
  await scene.getByRole("link", { name: "Open ticket", exact: true }).click();
  await page.waitForURL("**/tickets/" + ticket.id);
  await page.goBack();
  await scene.getByRole("link", { name: "Open ticket", exact: true }).waitFor();
});

test("Bench has no playback controls and respects system reduced motion", async (t) => {
  const { page, open, post, scene, button } = await owner(t);
  await projectsWithDrafts(page, post, ["kitchen", "grove"]);
  await page.emulateMedia({ reducedMotion: "reduce" });
  await open();
  assert.equal(
    await scene.getByRole("button", { name: /Play motion|Pause motion/ }).count(),
    0,
  );
  await button("Open kitchen").focus();
  await page.keyboard.press("Enter");
  await button("Back to all projects").waitFor();
  assert.equal(await scene.locator('canvas[aria-hidden="true"]').count(), 1);
});

test("eleventh project and thirteenth ticket remain reachable", async (t) => {
  const { page, post, open, scene, button } = await owner(t, 1280);
  const names = Array.from({ length: 11 }, (_, i) => "site-" + String(i + 1).padStart(2, "0"));
  const projects = await projectsWithDrafts(page, post, names);
  const site = projects.find((p) => p.name === "site-11");
  assert.ok(site);
  for (let i = 1; i <= 12; i++)
    await post("/api/tickets", { project_id: site.id, title: "Piece " + i, wanted: "Make " + i, start: false });
  await open();
  await button("Next projects").click();
  await button("Open site-11").click();
  await button("Up next · 13 tickets").click();
  assert.equal(await scene.getByRole("button", { name: /^Inspect / }).count(), 12);
  await button("Next tickets").click();
  assert.equal(await scene.getByRole("button", { name: /^Inspect / }).count(), 1);
  await shot(page, "bench-page-two");
});

test("draft survives a visit to another page without being persisted", async (t) => {
  const { page, open, visit, scene, post } = await owner(t, 375);
  await post("/api/projects", { repos: ["kitchen"] });
  await open();
  const draft = scene.getByRole("textbox", { name: "Describe your work" });
  await draft.fill("Private thought 714");
  // On a phone the field opens a full-screen sheet; its own Close leaves the words where they are.
  await page.getByRole("button", { name: "Close text entry" }).click();
  await visit("By stage");
  await page.waitForURL("**/stages");
  await visit("Home");
  assert.equal(await draft.inputValue(), "Private thought 714");
  const outside = await page.evaluate(() =>
    JSON.stringify([location.href, history.state, { ...localStorage }, { ...sessionStorage }]),
  );
  assert.ok(!outside.includes("Private thought 714"));
});

test("ticket review is local and the owner title wins", async (t) => {
  const { post, open, scene, button, page } = await owner(t);
  await post("/api/projects", { repos: ["kitchen"] });
  const writes = [];
  page.on("request", (r) => {
    if (r.method() === "POST" && r.url().endsWith("/api/tickets")) writes.push(r.url());
  });
  await open();
  await button("Project").click();
  const field = scene.getByRole("textbox", { name: "Describe your work" });
  await field.fill("Maps. Include islands.");
  await field.press("Meta+Enter");
  await button("Edit title").click();
  await scene.getByLabel("Ticket title", { exact: true }).fill("Islands");
  await button("Apply").click();
  await button("Back to bench").click();
  await field.fill("Offline maps. Add islands.");
  await field.press("Meta+Enter");
  assert.equal(await button("Edit title").innerText(), "Islands");
  assert.deepEqual(writes, []);
});

test("editing the description keeps the title, selects the text, and can be cleared", async (t) => {
  const { post, open, scene, button } = await owner(t);
  await post("/api/projects", { repos: ["kitchen"] });
  await open();
  await button("Project").click();
  const field = scene.getByRole("textbox", { name: "Describe your work" });
  await field.fill("Offline maps");
  await field.press("Meta+Enter");
  assert.equal(await button("Edit title").innerText(), "Offline maps");
  await button("Edit description").click();
  const box = scene.getByRole("textbox", { name: "Description" });
  assert.equal(await box.evaluate((el) => el.value.slice(el.selectionStart, el.selectionEnd)), "Offline maps");
  await box.pressSequentially("Download walks for offline use. Many details follow.");
  await button("Apply").click();
  assert.equal(await button("Edit title").innerText(), "Offline maps");
  await button("Edit description").click();
  await button("Clear description").click();
  assert.equal(await scene.getByRole("textbox", { name: "Description" }).inputValue(), "");
});

test("Bench arrival carries the confirmed ticket and its click target from the dock to Up next", async (t) => {
  const { page, open, post, scene, button } = await owner(t);
  await grouped(page, true);
  await post("/api/projects", { repos: ["grove"] });
  await open();
  await scene.getByRole("textbox", { name: "Describe your work" }).fill("Save a trail");
  await button("Continue").click();
  await page.evaluate(() => {
    window.positions = [];
    new MutationObserver(() => {
      const ticket = document.querySelector(".line-piece");
      if (!ticket) return;
      const { clientWidth, clientHeight } = ticket.parentElement;
      window.positions.push([parseFloat(ticket.style.left) - clientWidth / 2, clientHeight - parseFloat(ticket.style.top)]);
    }).observe(document.querySelector(".bench-stage"), { subtree: true, attributes: true, attributeFilter: ["style"] });
  });
  await button("Save as draft").click();
  await button("Inspect Save a trail").waitFor();
  await page.waitForFunction(() => window.positions.some(([x]) => x < -165));
  const positions = await page.evaluate(() => window.positions);
  assert.ok(positions.some(([x, y]) => Math.abs(x) < 10 && y < 28), JSON.stringify(positions.slice(0, 4)));
  assert.ok(positions.some(([x, y]) => x < -65 && x > -120 && y > 40), "passes the intake");
  // Opening the station mid-journey should settle the package, including its caption, on return.
  await button("Up next · 1 ticket").click();
  await button("Back to line").click();
  const ticket = button("Inspect Save a trail");
  await ticket.locator(".line-id").waitFor();
  await ticket.click();
  await scene.getByRole("link", { name: "Open ticket" }).waitFor();
});

test("a live arrival waits to show its title until the package has cleared the other work", async (t) => {
  const { page, open, post, button } = await owner(t);
  const [project] = await projectsWithDrafts(page, post, ["grove"]);
  await open();
  await button("Inspect Trail").waitFor();
  await post("/api/tickets", { project_id: project.id, title: "Offline maps", wanted: "Save maps", start: true });
  const arriving = button("Inspect Offline maps");
  await arriving.waitFor();
  const caption = arriving.locator(".line-id");
  assert.equal(await caption.isVisible(), false);
  await caption.waitFor();
  assert.ok(await button("Inspect Trail").locator(".line-id").isVisible());
});

test("one draft from two activations, visible even when drafts are hidden", async (t) => {
  const { page, open, post, scene, button } = await owner(t);
  await post("/api/projects", { repos: ["kitchen"] });
  await open();
  await button("Project").click();
  const words = scene.getByRole("textbox", { name: "Describe your work" });
  await words.fill("Save a trail");
  await words.press("Control+Enter");
  const requests = [];
  page.on("request", (r) => {
    if (r.method() === "POST" && r.url().endsWith("/api/tickets")) requests.push(r.postDataJSON());
  });
  await button("Save as draft").evaluate((b) => {
    b.click();
    b.click();
  });
  await button("Show drafts").waitFor();
  const confirmation = scene.getByRole("group", { name: "Ticket preview" });
  assert.ok(await confirmation.getByRole("button", { name: "Show drafts" }).isVisible());
  assert.equal(await scene.locator(".bc-field").count(), 0);
  assert.equal(await confirmation.getByRole("heading").innerText(), "Save a trail");
  assert.equal(requests.length, 1);
  assert.equal(requests[0].start, false);
  await button("Show drafts").click();
  await button("Inspect Save a trail").waitFor();
  const saved = scene.getByRole("group", { name: "Ticket preview" });
  assert.equal(await saved.getAttribute("data-card"), "work");
  await button("Start").waitFor();
});

test("same sentence changes mode without spending or leaking project options", async (t) => {
  const { open, page, button, scene, post } = await owner(t, 375);
  await post("/api/projects", { repos: ["kitchen"] });
  await open();
  const text = scene.getByRole("textbox", { name: "Describe your work" });
  const words = "Map the trail. Include the ferry.";
  await text.fill(words);
  await text.evaluate((el) => el.setSelectionRange(4, 13));
  await button("Project").click();
  await button("Ideation").click();
  assert.deepEqual(await text.evaluate((el) => [el.value, el.selectionStart, el.selectionEnd]), [words, 4, 13]);
  const bodies = [];
  page.on("request", (r) => {
    if (r.method() === "POST" && r.url().endsWith("/api/tickets")) bodies.push(r.postDataJSON());
  });
  await text.press("Meta+Enter");
  await button("Explore").waitFor();
  const review = scene.getByRole("group", { name: "Review idea" });
  assert.equal(await review.getAttribute("data-card"), "draft");
  assert.equal(await review.locator(".bench-card-title h2").innerText(), "Map the trail");
  assert.equal(await review.locator(".bench-footer button.primary").innerText(), "Explore");
  await shot(page, "idea-draft-375");
  assert.equal(await button("Explore").locator("kbd").count(), 0);
  assert.equal(bodies.length, 0);
  const saved = page.waitForResponse((r) => r.request().method() === "POST" && r.url().endsWith("/api/tickets"));
  await button("Save for later").click();
  const { ticket } = await (await saved).json();
  assert.equal(ticket.project_id, null);
  assert.equal(ticket.state, "draft");
  assert.equal(bodies[0].kind, "idea");
  assert.equal(bodies[0].wanted, words);
  for (const key of ["project_id", "repo_id", "priority", "prototype_first"]) assert.ok(!(key in bodies[0]));
});

test("choosing Ideation in an open project keeps the project in view and writes the idea there", async (t) => {
  const { open, page, button, scene, post } = await owner(t, 390);
  const [kitchen] = await projectsWithDrafts(page, post, ["kitchen", "grove"]);
  await open();
  await button("Open kitchen").click();
  await button("Back to all projects").waitFor();
  const text = scene.getByRole("textbox", { name: "Describe your work" });
  await text.fill("Suggest a meal from what is left in the fridge");
  await button("Ideation").click();
  // On a phone the field is in its sheet, where the placeholder gives an example and still names the project.
  assert.match(await text.getAttribute("placeholder"), /^Something you are curious about in kitchen, or not sure of yet\. For example: /);
  assert.equal(await button("Back to all projects").count(), 1, "the project stays open behind the idea");
  const bodies = [];
  page.on("request", (r) => {
    if (r.method() === "POST" && r.url().endsWith("/api/tickets")) bodies.push(r.postDataJSON());
  });
  await button("Continue").click();
  const review = scene.getByRole("group", { name: "Review idea" });
  await review.getByText("Idea · kitchen", { exact: true }).waitFor();
  await review.getByText("Explore when you are not sure what to do. Plan now when you know what you want.").waitFor();
  await button("Plan now").waitFor();
  await shot(page, "idea-in-project-390");
  const saved = page.waitForResponse((r) => r.request().method() === "POST" && r.url().endsWith("/api/tickets"));
  await button("Save for later").click();
  const { ticket } = await (await saved).json();
  assert.equal(bodies[0].kind, "idea");
  assert.equal(bodies[0].project_id, kitchen.id);
  assert.equal(ticket.project_id, null, "an idea stays out of the project's tickets");
  assert.equal(ticket.in_project.project, "kitchen");
});

test("independent sketch opens its real page and does not expire", async (t) => {
  const { open, page, post, button, scene } = await owner(t);
  const { ticket } = await post("/api/tickets", { kind: "idea", title: "Ferry", wanted: "Ferry times", start: false });
  await page.clock.install();
  await open();
  await button("Ideation").click();
  await button("Inspect idea Ferry").click();
  await scene.getByRole("heading", { name: "Ferry" }).waitFor();
  await page.clock.fastForward(35000);
  const link = scene.getByRole("link", { name: "Open idea", exact: true });
  assert.equal(await link.getAttribute("href"), "/ideas/" + ticket.id);
  await link.click();
  await page.waitForURL("**/ideas/" + ticket.id);
  await page.goBack();
  await scene.getByText("Ferry", { exact: true }).first().waitFor();
});

test("a Bench decision keeps a draft through the full idea and sends the round's own prototype settings", async (t) => {
  const { page, post, open, scene, button } = await owner(t, 390);
  const { ticket } = await post("/api/tickets", { kind: "idea", title: "Trail alerts", wanted: "Show closures", start: false });
  const at = ticket.created_at;
  ticket.state = "needs_owner";
  ticket.previews = [1, 2].map(rev => ({
    id: 10 + rev, rev, title: "Map " + rev, path: "/previews/map-" + rev + "/", created_at: at,
  }));
  const finding = { n: 1, id: 20, kind: "finding", summary: "Trailheads", body: "Two entrances", created_at: at,
    question: "", options: [], recommend: "", why: "", ready: false, answer: null };
  ticket.rounds = [finding, {
    ...finding, id: 21, n: 2, kind: "decision", question: "How should closures appear?", preview_id: 11,
    summary: "North loop closed", body: "South loop open", recommend: "line", why: "Shows where to turn.",
    options: [{ id: "line", label: "Line", tradeoff: "Covers the trail" }, { id: "pin", label: "Pin", tradeoff: "Less precise" }],
  }];
  await page.route("**/api/tickets/" + ticket.id, r => r.fulfill({ json: { ticket } }));
  await page.route("**/previews/map-1/", r => r.fulfill({ contentType: "text/html",
    body: `<button onclick="parent.postMessage({source:'factory-prototype',type:'staged',adjustments:{Labels:false}},'*')">Hide labels</button>` }));
  const answers = [];
  await page.route("**/api/rounds/21/answer", r => {
    answers.push(r.request().postDataJSON());
    return r.fulfill({ json: { ticket } });
  });
  await open();
  await button("Ideation").click();
  await button("Inspect idea Trail alerts").click();
  const card = scene.getByRole("group", { name: "Idea preview" });
  const send = button("Send answer");
  await send.waitFor();
  assert.ok(await send.isDisabled());
  await card.getByText("Recommended").waitFor();
  await card.getByText("Shows where to turn.").waitFor();
  await card.getByText("Less precise").waitFor();
  await card.getByText("Round details").click();
  await card.getByText("South loop open").waitFor();
  const pin = card.getByRole("button", { name: /^Pin/ });
  await pin.click();
  const field = card.getByRole("textbox", { name: "Your answer" });
  await field.fill("Keep the path clear.");
  await card.getByRole("button", { name: /Try prototype/ }).click();
  await page.frameLocator("iframe").getByText("Hide labels").click();
  await page.getByLabel("Close the prototype").click();
  await card.getByText("Labels: no").waitFor();
  await card.getByRole("link", { name: "Open idea" }).click();
  await page.locator("#idea-round-20 h2 button").click();
  await page.getByText("Back to card").click();
  await card.getByText("Labels: no").waitFor();
  assert.equal(await pin.getAttribute("aria-pressed"), "true");
  assert.equal(await field.inputValue(), "Keep the path clear.");
  assert.equal(answers.length, 0);
  await send.click();
  await card.getByText("Answer sent.").waitFor();
  assert.deepEqual(answers, [{ option: "pin", words: "Keep the path clear.", preview_id: 11, adjustments: { Labels: false } }]);
});

test("a finding with an older prototype keeps replies on the Bench and separate from the previous round", async (t) => {
  const { page, post, open, scene, button } = await owner(t, 320);
  const { ticket } = await post("/api/tickets", { kind: "idea", title: "Ferry schedule", wanted: "Last sailing", start: false });
  ticket.state = "needs_owner";
  ticket.previews = [{ id: 10, rev: 1, title: "Old", path: "/previews/old/", created_at: ticket.created_at }];
  ticket.rounds = [1, 2].map(n => ({
    n, id: n, kind: "finding", summary: "Sunset sailing " + n, body: "", ready: true, question: "", options: [],
    recommend: "", why: "", answer: null, preview_id: n === 1 ? 10 : null, created_at: ticket.created_at,
  }));
  const endpoint = "**/api/tickets/" + ticket.id;
  await page.route(endpoint, r => r.fulfill({ json: { ticket } }));
  const replies = [];
  await page.route(endpoint + "/comments", r => {
    replies.push(r.request().postDataJSON());
    return r.fulfill({ json: { ticket } });
  });
  await open();
  await button("Ideation").click();
  await button("Inspect idea Ferry schedule").click();
  await scene.getByText("Sunset sailing 2").waitFor();
  assert.equal(await scene.getByText("Sunset sailing 1").count(), 0);
  assert.equal(await scene.getByText(/Try prototype/).count(), 0);
  await button("Make a plan").waitFor();
  await scene.getByRole("link", { name: "Earlier rounds" }).click();
  await page.locator("#idea-round-1 button[aria-expanded=true]").waitFor();
  await page.getByText("Back to card").click();
  const field = scene.getByRole("textbox", { name: "Reply to the agent" });
  await field.fill("Check weekends.");
  await field.press("Control+Enter");
  await scene.getByText("Reply sent.").waitFor();
  assert.deepEqual(replies, [{ body: "Check weekends." }]);
});

test("plan handoff sends a target once and opens a distinct record", async (t) => {
  const { page, post, open, button, scene } = await owner(t);
  const {
    projects: [p],
  } = await post("/api/projects", { repos: ["kitchen"] });
  const repo = p.repos[0];
  const { ticket: idea } = await post("/api/tickets", { kind: "idea", title: "Ferry", wanted: "Ferry times" });
  const { ticket: seed } = await post("/api/tickets", { project_id: p.id, title: "Plan ferry", wanted: "Plan" });
  const plan = {
    ...seed,
    kind: "plan",
    parent_id: idea.id,
    state: "ready",
    parent: { id: idea.id, key: idea.key, title: idea.title, kind: "idea" },
  };
  let calls = 0;
  const currentIdea = () => ({
    ...idea,
    state: calls ? "done" : "needs_owner",
    children: calls
      ? [{ id: plan.id, key: plan.key, title: plan.title, kind: "plan", state: "ready", depends_on: [] }]
      : [],
    rounds: [
      {
        id: 1,
        n: 1,
        kind: "finding",
        ready: true,
        summary: "Settled",
        body: "Ready",
        question: "",
        options: [],
        recommend: "",
        why: "",
        answer: null,
        created_at: idea.created_at,
      },
    ],
  });
  await page.route("**/api/tickets", (r) =>
    r.fulfill({ json: { tickets: calls ? [plan, currentIdea()] : [currentIdea()] } }),
  );
  await page.route("**/api/tickets/" + idea.id, (r) => r.fulfill({ json: { ticket: currentIdea() } }));
  await page.route("**/api/build-targets", (r) =>
    r.fulfill({
      json: {
        targets: [
          {
            project_id: p.id,
            repo_id: repo.id,
            name: p.name,
            connection_id: repo.connection_id,
            repo: repo.host_ref,
            is_project: true,
          },
        ],
      },
    }),
  );
  await page.route("**/api/tickets/" + idea.id + "/build", (r) => {
    calls++;
    assert.deepEqual(r.request().postDataJSON(), { project_id: p.id, repo_id: repo.id, note: "" });
    return r.fulfill({ json: { ticket: plan } });
  });
  await page.route("**/api/tickets/" + seed.id, (r) => r.fulfill({ json: { ticket: plan } }));
  await open();
  await button("Ideation").click();
  await button("Inspect idea Ferry").click();
  await button("Make a plan").click();
  await page.getByRole("button", { name: "Confirm", exact: true }).click();
  await scene.getByRole("link", { name: "Open ticket", exact: true }).waitFor();
  assert.equal(calls, 1);
  assert.equal(
    await scene.getByRole("link", { name: "Open ticket", exact: true }).getAttribute("href"),
    "/tickets/" + plan.id,
  );
  await button("View original idea").click();
  await scene.getByRole("link", { name: "Open idea" }).waitFor();
});

test("module change keeps the words and core ships independently", async (t) => {
  const { page, engine, scene, button, post, open } = await owner(t, 390);
  await post("/api/projects", { repos: ["kitchen"] });
  await open();
  const field = scene.getByRole("textbox", { name: "Describe your work" });
  await button("Ideation").click();
  await field.fill("Keep the trail available offline");
  const writes = [];
  page.on("request", (r) => {
    if (r.method() === "POST" && r.url().endsWith("/api/tickets")) writes.push(r.postDataJSON());
  });
  for (const name of ["machines", "browser", "reviews", "ideas"])
    await post("/api/modules/" + name, { enabled: false });
  await button("Use as ticket").click();
  assert.equal(await field.inputValue(), "Keep the trail available offline");
  assert.equal(writes.length, 0);
  await field.press("Meta+Enter");
  assert.equal(await scene.getByText("Prototype first", { exact: true }).count(), 0);
  const accepted = page.waitForResponse((r) => r.request().method() === "POST" && r.url().endsWith("/api/tickets"));
  await page.keyboard.press("Meta+Enter");
  const { ticket } = await (await accepted).json();
  assert.equal(writes.length, 1);
  assert.equal(writes[0].kind, "ship");
  assert.equal(writes[0].start, true);
  await engine.until("ship ticket done", async () => {
    const r = await page.request.get(engine.base + "/api/tickets/" + ticket.id);
    return (await r.json()).ticket.state === "done";
  });
  await shot(page, "bench-core-done-390");
});

test("pin holds, unpin restarts, timer returns to all projects", async (t) => {
  const { page, post, open, button, scene } = await owner(t);
  const {
    projects: [p],
  } = await post("/api/projects", { repos: ["kitchen", "trail"] });
  await post("/api/tickets", { project_id: p.id, title: "Timer", wanted: "Track time" });
  await grouped(page, true);
  await page.clock.install();
  await open();
  await button("Open kitchen").click();
  await button("Inspect Timer").click();
  await button("Pin preview").click();
  await page.clock.fastForward(35000);
  await button("Unpin preview").click();
  await page.mouse.move(1, 1);
  await page.clock.fastForward(13000);
  await scene.getByRole("link", { name: "Open ticket", exact: true }).waitFor({ state: "detached" });
  assert.ok(await button("Open kitchen").isVisible());
  await page.clock.fastForward(18000);
  await button("Unfold Foreman").click();
  await button("Fold into F").click();
  await button("Unfold Foreman").waitFor();
  await button("Open kitchen").click();
  await button("Fold into F").waitFor();
  await page.clock.fastForward(13000);
  await button("Open kitchen").waitFor();
  await shot(page, "bench-rest-after-preview");
});

test("ten platforms, hidden decisions and stable selection across late responses", async (t) => {
  const { open, page, post, button, scene } = await owner(t, 964);
  await grouped(page);
  const names = ["Atlas", "Beacon", "Field", "Grove", "Harbour", "Index", "Ledger", "Relay", "Studio", "Tempo"].map(
    (name) => name.toLowerCase(),
  );
  const { projects } = await post("/api/projects", { repos: names });
  const atlas = projects.find((p) => p.name === "atlas");
  const { ticket: seed } = await post("/api/tickets", {
    project_id: atlas.id,
    title: "Seed",
    wanted: "Seed",
    start: false,
  });
  const titles = ["Trail map", "Altitude", "Photo pins", "Route links", "Saved walks", "Offline limit"];
  const tickets = names.flatMap((name, index) => {
    const p = projects.find((p) => p.name === name);
    return Array.from({ length: [6, 5, 4, 5, 4, 3, 8, 4, 3, 6][index] }, (_, i) => ({
      ...seed,
      id: 100 + 10 * index + i,
      key: "T-" + (100 + 10 * index + i),
      title: titles[i] ?? "Extra " + i,
      wanted: "Work on " + name,
      project_id: p.id,
      project: name,
      repo: name,
      state: ["working", "checks", "ready", "working", "checks", "needs_owner"][i % 6],
    }));
  });
  const hidden = { ...tickets[0], id: 201, key: "T-201", state: "draft", title: "Private draft" };
  const needs_you = [hidden, hidden, tickets[5], tickets[12]].map((r, i) => ({
    ticket_id: r.id,
    ticket_kind: r.kind,
    project_id: r.project_id,
    project: r.project,
    key: r.key,
    title: r.title,
    kind: "choice",
    choice: { id: i + 1, question: "Decision " + i, options: ["Yes", "No"] },
    next_step: "Choose",
    since: r.created_at,
  }));
  const read = [];
  const delayed = Promise.withResolvers();
  const resumed = Promise.withResolvers();
  await page.route("**/api/overview", (r) =>
    r.fulfill({ json: { needs_you, working: [], up_next: [], done_today: [], suggested: [] } }),
  );
  await page.route("**/api/tickets", (r) => r.fulfill({ json: { tickets: [hidden, ...tickets] } }));
  await page.route(/\/api\/tickets\/\d+$/, async (r) => {
    const id = Number(r.request().url().split("/").at(-1));
    read.push(id);
    if (id === 100) {
      delayed.resolve();
      await resumed.promise;
    }
    const ticket = [hidden, ...tickets].find((t) => t.id === id);
    await r.fulfill({
      json: {
        ticket: {
          ...ticket,
          wanted: "Only " + id,
          cost: { turns: 2, turns_without_usage: 1, input_tokens: 15200, output_tokens: 3200, cached_tokens: 7900 },
        },
      },
    });
  });
  await page.emulateMedia({ reducedMotion: "reduce" });
  await open();
  await button("Open atlas").waitFor();
  await scene.getByRole("region", { name: "Needs you 4" }).waitFor();
  assert.equal(await scene.getByRole("button", { name: /^Open / }).count(), 10);
  for (const width of [964, 728, 375, 320]) {
    await page.setViewportSize({ width, height: 940 });
    await page.waitForFunction(() => document.documentElement.scrollWidth <= innerWidth);
    await shot(page, "bench-platforms-" + width, { clip: await scene.boundingBox() });
    if (width < 768) await inView(page, scene.locator(".bc-field"), "the composer is in view at " + width);
  }
  const queue = scene.getByRole("region", { name: "Needs you 4" });
  await queue.getByText("Decision 1", { exact: true }).click();
  await scene.getByRole("group", { name: "Ticket preview" }).getByText("Decision 1", { exact: true }).waitFor();
  await button("Previous decision").click();
  const card = scene.getByRole("group", { name: "Ticket preview" });
  await card.getByText("Decision 0", { exact: true }).waitFor();
  await button("Next decision").press("Enter");
  await card.getByText("Decision 1", { exact: true }).waitFor();
  assert.ok(await button("Next decision").evaluate((el) => document.activeElement === el));
  await page.keyboard.press("Enter");
  await card.getByText("Decision 2", { exact: true }).waitFor();
  await button("Close preview").click();
  await button("Inspect first need in atlas").click();
  const link = scene.getByRole("link", { name: "Open ticket", exact: true });
  assert.equal(await link.getAttribute("href"), "/tickets/201");
  await link.click();
  await page.waitForURL("**/tickets/201");
  await page.goBack();
  await link.waitFor();
  await page.waitForFunction(() => document.activeElement?.closest(".bench-preview"));
  await button("Close preview").click();
  await button("Open atlas").click();
  await button("Inspect Trail map").hover();
  assert.ok(!read.includes(100));
  await button("Inspect Trail map").click();
  await delayed.promise;
  await button("Inspect Altitude").click();
  await scene.getByText("Only 101", { exact: true }).waitFor();
  resumed.resolve();
  await page.waitForLoadState("domcontentloaded");
  await scene.getByText(/18.4k tokens · partial/).waitFor();
  assert.equal(await link.getAttribute("href"), "/tickets/101");
  assert.equal(await scene.getByText("Only 100").count(), 0);
  await page.setViewportSize({ width: 964, height: 940 });
  await page.waitForFunction(() => {
    const canvas = document.querySelector(".bench-stage canvas");
    return (
      canvas.width === canvas.parentElement.clientWidth * devicePixelRatio &&
      canvas.height === canvas.parentElement.clientHeight * devicePixelRatio
    );
  });
  await shot(page, "bench-six", { clip: await scene.boundingBox() });
  assert.equal(await scene.getByRole("link").count(), 1);
  await link.click();
  await page.waitForURL("**/tickets/101");
  await page.locator("#ticket-activity > summary").click();
  await page.getByText(/15,200 input.*7,900 cached.*3,200 output/).waitFor();
});

test("canvas unavailable still allows keyboard navigation and composition", async (t) => {
  const { open, page, post, button, scene } = await owner(t, 320);
  await projectsWithDrafts(page, post, ["kitchen", "grove"]);
  await page.addInitScript(() => {
    HTMLCanvasElement.prototype.getContext = () => null;
  });
  await open();
  await button("Open kitchen").focus();
  await page.keyboard.press("Enter");
  await button("Back to all projects").waitFor();
  await button("Project").click();
  // Project switches in place; the field is tapped to start writing.
  await scene.getByRole("textbox", { name: "Describe your work" }).focus();
  await page.keyboard.type("Accessible trail");
  await page.keyboard.press("Control+Enter");
  await button("Save as draft").waitFor();
  assert.equal(await scene.locator("canvas:visible").count(), 0);
});

test("an accepted draft with a lost response is recovered without resubmitting", async (t) => {
  const { open, page, post, button, scene, visit } = await owner(t);
  await post("/api/projects", { repos: ["kitchen", "trail"] });
  await open();
  await button("Project").click();
  const field = scene.getByRole("textbox", { name: "Describe your work" });
  await field.fill("Map the harbour.");
  await field.press("Enter");
  assert.equal(await field.inputValue(), "Map the harbour.\n");
  assert.match(await button("Continue").getAttribute("aria-keyshortcuts"), /Meta\+Enter/);
  assert.equal(await button("Continue").locator("kbd").count(), 0);
  await field.pressSequentially("Include ferries.");
  await field.press("Meta+Enter");
  await button("Choose trail").click();
  let writes = 0;
  await page.route("**/api/tickets", async (route) => {
    if (route.request().method() !== "POST") return route.continue();
    writes++;
    const response = await route.fetch();
    assert.ok(response.ok());
    const { ticket } = await response.json();
    assert.equal(ticket.project, "trail");
    assert.equal(ticket.wanted, "Map the harbour.\nInclude ferries.");
    await route.abort();
  });
  await button("Save as draft").click();
  const match = scene.getByRole("link", { name: /Map the harbour/ });
  await match.waitFor();
  await visit("By stage");
  await page.waitForURL("**/stages");
  await visit("Home");
  await match.waitFor();
  await button("I checked, return to review").click();
  await button("Save as draft").waitFor();
  assert.equal(writes, 1);
});

test("Settings suspends inspection, and keyboard focus holds it on return", async (t) => {
  const { open, page, post, button, scene } = await owner(t);
  const {
    projects: [p],
  } = await post("/api/projects", { repos: ["kitchen", "trail"] });
  await post("/api/tickets", { project_id: p.id, title: "Hold", wanted: "Keep focus", start: false });
  await grouped(page, true);
  await page.clock.install();
  await open();
  await button("Open kitchen").click();
  await button("Inspect Hold").click();
  await page.getByRole("link", { name: "Settings", exact: true }).click();
  await page.getByRole("navigation", { name: "Settings" }).waitFor();
  await page.clock.fastForward(35000);
  await page.goBack();
  const link = scene.getByRole("link", { name: "Open ticket", exact: true });
  await link.waitFor();
  await button("Pin preview").focus();
  await page.keyboard.press("Tab");
  await page.clock.fastForward(35000);
  assert.ok(await link.isVisible());
  await page.keyboard.press("Escape");
  await link.waitFor({ state: "detached" });
  await button("Inspect Hold").waitFor();
});

test("paging away during a slow idea reply never offers the same send twice", async (t) => {
  const { open, page, post, button, scene } = await owner(t);
  const ideas = [];
  for (const title of ["Ferry", "Train"]) {
    const { ticket } = await post("/api/tickets", { kind: "idea", title, wanted: title, start: false });
    const idea = { ...ticket, state: "working" };
    ideas.push(idea);
    await page.route("**/api/tickets/" + idea.id, (route) => route.fulfill({ json: { ticket: idea } }));
  }
  await page.route("**/api/tickets", (route) => route.fulfill({ json: { tickets: ideas } }));
  const sent = Promise.withResolvers();
  const release = Promise.withResolvers();
  let requests = 0;
  await page.route("**/api/tickets/" + ideas[0].id + "/comments", async (route) => {
    requests++;
    sent.resolve();
    await release.promise;
    await route.fulfill({ json: { ticket: ideas[0] } });
  });
  await open();
  await button("Ideation").click();
  await button("Inspect idea Ferry").click();
  const field = scene.getByRole("textbox", { name: "Reply to the agent" });
  await field.fill("Add night trips");
  await shot(page, "bench-sketch", { fullPage: true });
  // The frame takes the Bench's mint: on a light device (the browser's default here) its darker light value.
  assert.deepEqual(await field.evaluate(el => [
    getComputedStyle(el).outlineStyle,
    getComputedStyle(el.parentElement).borderColor,
  ]), ["none", "rgb(10, 111, 88)"]);
  await field.press("Meta+Enter");
  await sent.promise;
  await button("Next idea").click();
  await scene.getByRole("heading", { name: "Train" }).waitFor();
  assert.equal(await field.inputValue(), "");
  await button("Previous idea").click();
  await scene.getByRole("heading", { name: "Ferry" }).waitFor();
  const locked = await button("Reply").isDisabled();
  release.resolve();
  assert.equal(locked, true);
  await scene.getByText("Reply sent.").waitFor();
  assert.equal(await field.inputValue(), "");
  assert.equal(requests, 1);
});

test("high-density Bench stays centred within the Home workspace without horizontal scrolling", async (t) => {
  const { page, post, open, scene, button, visit } = await owner(t, 1440, 2);
  await projectsWithDrafts(page, post, ["atlas", "grove", "harbour", "relay"]);
  await page.emulateMedia({ colorScheme: "light", reducedMotion: "reduce" });
  await open();
  await button("Open atlas").waitFor();
  for (const width of [1440, 1024, 390, 320]) {
    await page.setViewportSize({ width, height: 900 });
    await waitForBenchWidth(page);
    const bounds = await scene.evaluate((el) => {
      const canvas = el.querySelector("canvas").getBoundingClientRect();
      const stage = el.querySelector(".bench-stage").getBoundingClientRect();
      const main = el.closest("main");
      const home = main.getBoundingClientRect();
      return {
        viewport: document.documentElement.clientWidth,
        scroll: document.documentElement.scrollWidth,
        canvas: [canvas.width, canvas.height],
        stage: [stage.width, stage.height],
        offset: Math.abs(canvas.x + canvas.width / 2 - home.x - home.width / 2),
        background: getComputedStyle(main).backgroundColor,
      };
    });
    const dots = await page.locator("main").evaluate(el => {
      const field = getComputedStyle(el, "::before");
      return [parseFloat(field.width), parseFloat(field.height), field.backgroundImage];
    });
    assert.ok(dots[0] >= bounds.canvas[0] && dots[1] > bounds.canvas[1] && dots[2].includes("radial-gradient"));
    await shot(page, "bench-density-" + width, { scale: "css" });
    assert.deepEqual(bounds.canvas, bounds.stage, JSON.stringify(bounds));
    assert.equal(bounds.scroll, bounds.viewport);
    assert.ok(bounds.offset < 1);
    // The Bench follows the device: a light plane on a light device.
    assert.equal(bounds.background, "rgb(238, 242, 245)");
  }
  // On a dark device it is the dark plane it always was, changed in place: the Bench is not drawn again from the start.
  const field = scene.getByRole("textbox", { name: "Describe your work" });
  await field.fill("Kept through the change");
  await page.setViewportSize({ width: 1440, height: 900 });
  await field.focus();
  await page.emulateMedia({ colorScheme: "dark" });
  const main = page.locator("main");
  await page.waitForFunction((el) => getComputedStyle(el).backgroundColor === "rgb(11, 14, 17)", await main.elementHandle());
  assert.equal(await field.inputValue(), "Kept through the change");
  assert.ok(await field.evaluate((el) => el === document.activeElement));
  await visit("By stage");
  await page.waitForURL("**/stages");
  assert.notEqual(await main.evaluate((el) => getComputedStyle(el).backgroundColor), "rgb(11, 14, 17)");
});

test("Home stays the Bench whatever was saved, and By stage adapts its layout to the available width", async (t) => {
  const { page, engine, post, scene } = await owner(t, 1440);
  const {
    projects: [project],
  } = await post("/api/projects", { repos: ["atlas"] });
  await post("/api/tickets", { project_id: project.id, title: "Trail maps", wanted: "Explore", start: false });
  // An older version saved the owner's choice of the list over the Bench. It no longer decides Home, and the
  // filters saved beside it still apply.
  await page.addInitScript(() =>
    localStorage.setItem("factory.home.tickets", JSON.stringify({ view: "list", drafts: true })),
  );
  await page.goto(engine.base + "/");
  await scene.waitFor();
  await page.goto(engine.base + "/stages");
  for (const width of [1440, 375, 320, 640, 639]) {
    await page.setViewportSize({ width, height: 900 });
    await page.getByText("Trail maps", { exact: true }).first().waitFor();
    // A board of columns from 640px, and a list of sections below that.
    // The resize listener updates the layout after the viewport changes.
    await page.waitForFunction(expected => document.querySelectorAll("main .snap-x").length === expected, width >= 640 ? 1 : 0);
  }
});

test("the shell and favicon share the folded mark without a duplicate Bench wordmark", async (t) => {
  const { page, open, scene } = await owner(t);
  await open();
  assert.equal(await scene.getByText("Foreman", { exact: true }).count(), 0);
  const favicon = await page.locator('link[rel="icon"]').getAttribute("href");
  const mark = page.locator("header img").first();
  assert.equal(await mark.getAttribute("src"), favicon);
  assert.ok(await mark.evaluate((img) => img.complete && img.naturalWidth > 0));
});

test("Project and Ideation change the scene while the entry and words stay in place", async (t) => {
  const { page, open, post, scene, button } = await owner(t, 1440, 2);
  await projectsWithDrafts(page, post, ["atlas", "grove", "relay", "harbour"]);
  for (const title of ["Birdsong", "Dry windows", "Shared pantry"])
    await post("/api/tickets", { kind: "idea", title, wanted: title, start: false });
  await open();
  const field = scene.getByRole("textbox", { name: "Describe your work" });
  const bottom = () =>
    scene
      .locator(".bc-field:visible,.bench-preview:visible")
      .first()
      .evaluate((el) => Math.round(el.getBoundingClientRect().bottom));
  assert.equal((await button("Projects").count()) + (await button("Ideas").count()), 0);
  assert.equal(await button("Project").getAttribute("aria-pressed"), "true");
  for (const width of [1440, 390, 320]) {
    await page.setViewportSize({ width, height: width < 768 ? 844 : 900 });
    await button("Open atlas").waitFor();
    const modes = await scene.getByRole("group", { name: "Work context" }).boundingBox();
    const input = await scene.locator(".bc-input").boundingBox();
    assert.ok(modes.y + modes.height < input.y, "the switch is above the field at " + width);
    assert.equal(modes.x + modes.width / 2, input.x + input.width / 2, "the switch is centered at " + width);
    assert.ok((await field.boundingBox()).x < input.x + 24, "the text starts near the left edge at " + width);
    if (width < 768) {
      for (const name of ["Ideation", "Project"]) assert.ok((await button(name).boundingBox()).height >= 44);
    }
    await field.fill("Check the ferry timetable");
    if (width < 768) await button("Close text entry").click();
    const y = await bottom();
    assert.ok(y > 0 && y <= page.viewportSize().height, "entry stays in view at " + width);
    await button("Ideation").click();
    await button("Inspect idea Birdsong").waitFor();
    assert.equal(await button("Open atlas").count(), 0);
    assert.equal(await bottom(), y);
    await shot(page, "gallery-" + width, { scale: "css" });
    // The layers are painted on a transparent canvas behind the HTML labels.
    const ink = await button("Inspect idea Birdsong").evaluate((tile) => {
      const canvas = tile.parentElement.querySelector("canvas");
      const stage = canvas.getBoundingClientRect();
      const name = tile.querySelector(".bench-name").getBoundingClientRect();
      const scale = canvas.width / stage.width;
      const x = (name.left - stage.left) * scale;
      const y = (name.top - stage.top - 2) * scale;
      const pixels = canvas.getContext("2d").getImageData(x, y, name.width * scale, 12 * scale).data;
      return pixels.some((v, i) => i % 4 === 3 && v > 80);
    });
    assert.equal(ink, false, "sketch clears its title at " + width);
    await button("Inspect idea Birdsong").click();
    await scene.getByRole("link", { name: "Open idea" }).waitFor();
    // The card from the list, which says "Loading idea…", has the link too: measure the idea's own card that
    // replaces it, not the one being taken away.
    await scene.getByText("Loading idea…").waitFor({ state: "detached" });
    assert.equal(await bottom(), y);
    await button("Close preview").click();
    await button("Project").click();
    await button("Open atlas").click();
    await button("Back to all projects").waitFor();
    assert.equal(await field.getAttribute("placeholder"), "What should we build in atlas?");
    assert.equal(await field.inputValue(), "Check the ferry timetable");
    assert.equal(await bottom(), y);
    await button("Back to all projects").click();
  }
});

test("Needs you replaces the composer with a real question and resumes the agent in place", async (t) => {
  const { page, engine, scene, open, post, button } = await owner(t, 1440, 2);
  const {
    projects: [p],
  } = await post("/api/projects", { repos: ["atlas", "grove", "relay", "harbour"] });
  const { ticket } = await post("/api/tickets", {
    project_id: p.id,
    title: "Offline maps",
    wanted: "There is an open question about offline maps.",
    start: true,
  });
  await engine.until(
    "agent question",
    async () =>
      (await (await page.request.get(engine.base + "/api/tickets/" + ticket.id)).json()).ticket.state === "needs_owner",
  );
  await open();
  const queue = scene.getByRole("region", { name: "Needs you 1" });
  const field = scene.getByRole("textbox", { name: "Describe your work" });
  await queue.waitFor();
  assert.equal(await page.locator("#home-needs").count(), 0);
  await field.fill("Draft while waiting");
  await shot(page, "question-home", { scale: "css" });
  const y = await scene.locator(".bc-field").evaluate((e) => e.getBoundingClientRect().bottom);
  await queue.getByText("Offline maps").click();
  await scene.getByText(/shall I go ahead/i).waitFor();
  assert.equal(await scene.locator(".bench-preview").getAttribute("data-card"), "decision");
  assert.equal((await field.count()) + (await queue.count()), 0);
  assert.equal(await scene.locator(".bench-preview").evaluate((e) => e.getBoundingClientRect().bottom), y);
  assert.equal(await scene.getByRole("button", { name: /^(Previous|Next) decision$/ }).count(), 0);
  await shot(page, "question-card", { scale: "css" });
  await scene.getByRole("textbox", { name: "Your answer" }).fill("Yes, use 250 MB.");
  await scene.getByRole("textbox", { name: "Your answer" }).press("Meta+Enter");
  await scene.getByText("Answer sent.").waitFor();
  await button("Close preview").click();
  await field.waitFor();
  assert.equal(await field.inputValue(), "Draft while waiting");
  await button("Inspect Offline maps").waitFor();
  assert.equal(new URL(page.url()).pathname, "/");
  await engine.until("answered from Bench", async () =>
    (await (await page.request.get(engine.base + "/api/tickets/" + ticket.id)).json()).ticket.comments.some(
      (c) => c.body === "Yes, use 250 MB.",
    ),
  );
});

test("Needs you card arrows step across projects from the conveyor and the project queue", async (t) => {
  const { page, engine, scene, open, post, button } = await owner(t, 1200);
  const { projects } = await post("/api/projects", { repos: ["atlas", "grove"] });
  for (const project of projects) {
    await post("/api/tickets", {
      project_id: project.id,
      title: "Choose for " + project.name,
      wanted: "I have a question about this route.",
      start: true,
    });
    await engine.until("question for " + project.name, async () => {
      const { needs_you } = await (await page.request.get(engine.base + "/api/overview")).json();
      return needs_you.some((n) => n.project_id === project.id && n.kind === "question");
    });
  }
  const [first, second] = projects;
  await post("/api/tickets", { project_id: first.id, title: "Other work", wanted: "Later", start: false });
  await grouped(page, true);
  await open();
  await scene.getByRole("region", { name: "Needs you 2" }).waitFor();
  await button("Open " + first.name).click();
  const piece = button("Inspect Choose for " + first.name);
  await piece.click();
  const card = scene.getByRole("group", { name: "Ticket preview" });
  const controls = card.locator(".bench-card-nav");
  const answer = card.getByRole("textbox", { name: "Your answer" });
  await answer.fill("Keep this draft");
  assert.deepEqual(await controls.getByRole("button").evaluateAll((els) => els.map((el) => el.ariaLabel)), [
    "Previous decision", "Next decision", "Maximize card", "Close preview",
  ]);
  assert.ok(await button("Previous decision").isDisabled());
  await controls.getByText("1 / 2").waitFor();
  await shot(page, "decision-controls");
  await button("Next decision").click();
  await card.getByRole("heading", { name: "Choose for " + second.name }).waitFor();
  assert.equal(await answer.inputValue(), "");
  assert.ok(await button("Next decision").isDisabled());
  await button("Previous decision").click();
  assert.equal(await answer.inputValue(), "Keep this draft");
  await button("Next decision").click();
  await button("Close preview").click();
  await piece.waitFor();
  assert.ok(await piece.evaluate((el) => el === document.activeElement));

  await page.setViewportSize({ width: 320, height: 860 });
  await scene.getByRole("region", { name: "Needs you 1" }).getByText("Choose for " + first.name).click();
  await button("Next decision").click();
  await card.getByRole("heading", { name: "Choose for " + second.name }).waitFor();
  await answer.waitFor();
  await shot(page, "decision-controls-320");
  await button("Previous decision").click();
  assert.equal(await answer.inputValue(), "Keep this draft");
  assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
});

test("a queued choice stays open, sends exactly its option once and moves to the next decision", async (t) => {
  const { page, open, scene, button, post } = await owner(t, 390);
  const {
    projects: [p],
  } = await post("/api/projects", { repos: ["atlas"] });
  const { ticket } = await post("/api/tickets", {
    project_id: p.id,
    title: "Offline maps",
    wanted: "Download trail maps",
    start: false,
  });
  let needs_you = [21, 22, 23].map((id) => ({
    kind: "choice",
    ticket_kind: "ship",
    project_id: p.id,
    project: p.name,
    key: ticket.key,
    ticket_id: ticket.id,
    title: ticket.title,
    next_step: "Select one",
    choice: { id, question: "Limit " + id + "?", options: ["250 MB", "1 GB"] },
  }));
  const calls = [];
  await page.route("**/api/overview", (r) =>
    r.fulfill({ json: { needs_you, working: [], up_next: [], done_today: [], suggested: [] } }),
  );
  await page.route("**/api/choices/*", (r) => {
    calls.push([new URL(r.request().url()).pathname, r.request().postDataJSON()]);
    needs_you = needs_you.filter((n) => n.choice.id !== 23);
    return r.fulfill({ json: { ticket } });
  });
  await page.clock.install();
  await open();
  await button("Next needs page").click();
  await scene.getByText("Limit 23?").click();
  await scene.locator(".bench-preview").getByText("Limit 23?").waitFor();
  assert.equal(await button("Inspect Offline maps").count(),0,"an inspected request keeps Drafts hidden");
  await page.clock.fastForward(35000);
  await button("1 GB").waitFor();
  await page.waitForFunction(() => !document.querySelector(".bench-actions button")?.disabled);
  await button("1 GB").evaluate((b) => {
    b.click();
    b.click();
  });
  await scene.getByText("Choice recorded.").waitFor();
  assert.deepEqual(calls, [["/api/choices/23", { answer: "1 GB" }]]);
  await button("Next decision").click();
  await scene.getByText("Limit 21?").waitFor();
  await button("Close preview").click();
  await scene.getByRole("region", { name: "Needs you 2" }).waitFor();
  assert.equal(await scene.locator(".bench-preview").count(), 0);
  // Its only draft is filtered out, but outstanding requests remain actionable in Needs you.
  assert.equal(await button("Open atlas").count(), 0);
});

test("Grove keeps the scene, card and Open ticket steady between drafts and completed tickets", async (t) => {
  const { open, page, post, scene, button } = await owner(t, 1440);
  const { projects: [p] } = await post("/api/projects", { repos: ["grove"] });
  const { ticket: seed } = await post("/api/tickets", { project_id: p.id, title: "Seed", wanted: "Seed" });
  const tickets = ["Choose a layout", "Add offline maps"].map((title, i) => ({
    ...seed, id: 11 - i, key: "T-" + (11 - i), title, state: "done", after_merge_state: i ? "failed" : "passed", last_word: { body: "Opened the change." },
    sessions: [{ agent: "fake", state: "done", turns: [{ agent: "fake", model_seen: "Fake", ended_at: "now" }] }],
    cost: { turns: 1, turns_without_usage: 0, input_tokens: 1000 + i * 100, output_tokens: 500, cached_tokens: 0 },
  }));
  tickets.push({ ...seed, id: 12, key: "T-12", title: "Save recent searches" });
  await grouped(page, true);
  const resume = Promise.withResolvers();
  const draft = Promise.withResolvers();
  await page.route("**/api/tickets", (r) => r.fulfill({ json: { tickets } }));
  await page.route(/\/api\/tickets\/1[012]$/, async (r) => {
    const ticket = tickets.find(t => r.request().url().endsWith("/" + t.id));
    if (ticket.id === 10) await resume.promise;
    if (ticket.id === 12) await draft.promise;
    await r.fulfill({ json: { ticket } });
  });
  await open();
  await button("View 2 completed tickets").click();
  await button("Inspect Choose a layout").click();
  await scene.getByText(/1.5k tokens/).waitFor();
  assert.equal(await button("Inspect Choose a layout").locator(".bench-sub").innerText(), "Done");
  assert.match(await button("Inspect Add offline maps").innerText(), /failed after the merge/i);
  assert.doesNotMatch(await scene.innerText(), /passed after the merge/i);
  const positions = () => scene.locator(".bench-stage,.bench-preview,.bench-preview h2,.bench-footer").evaluateAll(
    els => els.map(el => Math.round(el.getBoundingClientRect().y))
  );
  const link = scene.getByRole("link", { name: "Open ticket", exact: true });
  const anchor = await link.boundingBox();
  const before = await positions();
  await shot(page, "grove-done");
  await button("Inspect Add offline maps").click();
  const loading = await positions();
  assert.deepEqual(await link.boundingBox(), anchor);
  resume.resolve();
  await scene.getByText(/1.6k tokens/).waitFor();
  assert.deepEqual(loading, before);
  assert.deepEqual(await positions(), before);
  assert.doesNotMatch(await scene.innerText(), /Requested|Reported|Default model|Fake agent/);
  assert.equal(await button("Models").count() + await button("Status").count(), 0);

  await button("Back to line").click();
  await button("Inspect Save recent searches").click();
  assert.equal(await link.getAttribute("href"), "/tickets/12");
  assert.deepEqual(await link.boundingBox(), anchor);
  draft.resolve();
  await button("Start").waitFor();
  assert.deepEqual(await link.boundingBox(), anchor);
  await button("View 2 completed tickets").click();
  await button("Inspect Choose a layout").click();
  await scene.getByText(/1.5k tokens/).waitFor();
  assert.equal(await link.getAttribute("href"), "/tickets/11");
  assert.deepEqual(await link.boundingBox(), anchor);
});

test("a build shows its agent and only the reported settings on inspection", async (t) => {
  const { open, page, post, scene, button } = await owner(t, 1280);
  const { projects: [p] } = await post("/api/projects", { repos: ["grove"] });
  const { ticket: seed } = await post("/api/tickets", { project_id: p.id, title: "Trail markers", wanted: "Mark trails" });
  const turn = { agent: "fake", model: "planned", level: "low", model_seen: "Trail Pro", level_seen: "high" };
  const ticket = { ...seed, state: "working", sessions: [{ agent: "fake", state: "working", turns: [turn] }] };
  await page.route("**/api/tickets", r => r.fulfill({ json: { tickets: [ticket] } }));
  await page.route("**/api/tickets/" + ticket.id, r => r.fulfill({ json: { ticket } }));
  await open();
  await button("Inspect Trail markers").click();
  const card = scene.getByRole("group", { name: "Ticket preview" });
  await card.getByText(/Trail Pro/).first().waitFor();
  assert.match(await card.innerText(), /Fake agent.*Trail Pro.*High/s);
  assert.doesNotMatch(await card.innerText(), /planned|Requested|Reported/);
  await shot(page, "grove-working");
});

test("a quiet factory rests as the mark until Foreman is engaged", async (t) => {
  const { page, open, post, button } = await owner(t);
  await projectsWithDrafts(page, post, ["grove", "trail"]);
  await open();
  await button("Open grove").waitFor();
  assert.ok(await button("Unfold Foreman").isVisible());
  await button("Unfold Foreman").click();
  await button("Fold into F").waitFor();
  await page.keyboard.press("Enter");
  await button("Unfold Foreman").waitFor();
  await button("Open grove").click();
  await button("Fold into F").waitFor();
});

test("the F and the avatar follow the cursor without moving the work", async (t) => {
  const { open, page, post, button, scene } = await owner(t, 1440);
  await projectsWithDrafts(page, post, ["grove", "trail"]);
  await open();
  const project = button("Open grove");
  await project.waitFor();
  const tile = await project.boundingBox();
  const stage = await scene.locator(".bench-stage").boundingBox();
  const mark = scene.locator(".bench-avatar");
  for (const name of ["Unfold Foreman", "Fold into F"]) {
    await button(name).waitFor();
    for (const direction of [1, -1]) {
      await page.mouse.move(stage.x + stage.width * (0.5 + direction * 0.4), stage.y + 60);
      await page.waitForFunction(({ direction, center }) => {
        const box = document.querySelector(".bench-avatar").getBoundingClientRect();
        return (box.left + box.width / 2 - center) * direction > 42;
      }, { direction, center: stage.x + stage.width / 2 }, { timeout: 1800 });
    }
    assert.deepEqual(await project.boundingBox(), tile);
    await mark.click();
  }
  await button("Unfold Foreman").waitFor();
});

test("the draft card stays in the dock through placement, edits and review", async (t) => {
  const { page, post, open, scene, button } = await owner(t, 1440);
  await post("/api/projects", { repos: ["grove", "trail"] });
  await open();
  const field = scene.getByRole("textbox", { name: "Describe your work" });
  await field.fill("Add offline maps. Let walkers download a trail before leaving home.");
  const dock = await scene.locator(".bc-field").boundingBox();
  assert.equal(await scene.locator("[data-card]").count(), 0);
  await button("Continue").click();
  const card = scene.getByRole("group", { name: "New ticket", exact: true });
  await button("Choose grove").waitFor();
  assert.equal(await card.getAttribute("data-card"), "draft");
  const frame = await card.elementHandle();
  const anchored = async () => {
    assert.equal(await frame.evaluate(el => el.isConnected), true);
    const box = await card.boundingBox();
    assert.deepEqual([box.x, box.width, box.y + box.height], [dock.x, dock.width, dock.y + dock.height]);
  };
  await anchored();
  await shot(page, "draft-placement");
  await button("Choose grove").click();
  await button("Start").waitFor();
  await anchored();
  assert.match(await card.locator(".bench-meta").innerText(), /grove.*Draft/is);
  assert.equal(await card.locator(".bench-card-title h2").innerText(), "Add offline maps");
  assert.equal(await card.locator(".bench-footer button.primary").innerText(), "Start");
  assert.ok(await card.locator(".bench-footer").getByText("Save as draft").isVisible());
  await shot(page, "draft-review");
  assert.equal(await button("Change destination").innerText(), "grove");
  for (const name of ["Edit title", "Edit description", "Change destination"]) {
    const control = button(name);
    assert.equal(await control.getAttribute("aria-description"), await control.textContent(), name);
  }
  await button("Edit description").click();
  await anchored();
  await card.getByRole("textbox", { name: "Description" }).fill("Download walks for offline use.");
  await button("Apply").click();
  assert.equal(await button("Edit description").innerText(), "Download walks for offline use.");
  await button("+ Add what done looks like").click();
  await card.getByRole("textbox", { name: "What done looks like" }).fill("Works in airplane mode.");
  await button("Apply").click();
  await button("Auto-merge").click();
  await button("More options").click();
  const priority = card.getByRole("checkbox", { name: "Priority" });
  await priority.check();
  // The tick shows while the pointer is still on the box, not only once it leaves (T-84).
  assert.ok(await priority.evaluate(el => {
    const tick = getComputedStyle(el.querySelector("svg")).stroke;
    return el.matches(":hover") && tick !== getComputedStyle(el).backgroundColor;
  }), "the Priority tick stands out from its box while hovered");
  await button("Fewer options").click();
  await button("Change destination").click();
  await button("Choose trail").click();
  await button("My approval").waitFor();
  await anchored();
  for (const width of [390, 320]) {
    await page.setViewportSize({ width, height: 844 });
    await waitForBenchWidth(page);
    const rect = await card.boundingBox();
    assert.ok(rect.x >= 0 && rect.x + rect.width <= width);
    assert.ok(await card.evaluate(el => el.scrollWidth <= el.clientWidth && document.documentElement.scrollWidth <= innerWidth));
    await shot(page, "draft-review-" + width);
    // On a phone the draft is a sheet over the page's tabs (T-38): its footer is in view, and on top of them.
    assert.ok(rect.y + rect.height <= 844, "draft footer is in view at " + width);
    const save = await card.locator(".bench-footer button.primary").boundingBox();
    assert.ok(await page.evaluate(([x, y]) => !!document.elementFromPoint(x, y)?.closest(".bc-review"),
      [save.x + save.width / 2, save.y + save.height / 2]), "draft footer clears mobile navigation at " + width);
  }
  const created = page.waitForResponse(r => r.request().method() === "POST" && r.url().endsWith("/api/tickets"));
  await button("Save as draft").click();
  const response = await created;
  const body = response.request().postDataJSON();
  assert.equal(body.start, false);
  assert.equal(body.priority, true);
  assert.equal(body.approval, true);
  assert.equal(body.done_when, "Works in airplane mode.");
  assert.equal(body.wanted, "Download walks for offline use.");
  assert.equal((await response.json()).ticket.project, "trail");
});

test("each Bench title and status selects its own work across both rows", async (t) => {
  const { page, open, scene, post, button } = await owner(t, 1440);
  const { projects: [project] } = await post("/api/projects", { repos: ["grove", "trail"] });
  for (let i = 1; i <= 6; i++) {
    await post("/api/tickets", { project_id: project.id, title: "Map " + i, wanted: "Map", start: false });
    await post("/api/tickets", { kind: "idea", title: "Walk " + i, wanted: "Walk", start: false });
  }
  await grouped(page, true);
  await open();
  const missed = [];
  for (const [width, height] of [[1440, 900], [390, 685]]) {
    await page.setViewportSize({ width, height });
    for (const [action, type] of [["Ideation", "sketch"], ["Open grove", "ticket"]]) {
      await button(action).click();
      if (type === "ticket") await button("Up next · 6 tickets").click();
      const tiles = scene.locator(".bench-piece." + type);
      await tiles.nth(5).waitFor();
      const labels = tiles.locator(".bench-name, .bench-sub");
      assert.equal(await labels.count(), 12);
      await labels.first().scrollIntoViewIfNeeded();
      const wrong = await labels.evaluateAll((items) => items.flatMap((label) => {
        const { left, top, width, height } = label.getBoundingClientRect();
        const tile = label.closest("button");
        const hit = document.elementFromPoint(left + width / 2, top + height / 2)?.closest("button");
        return tile === hit ? [] : [tile.id + " " + label.innerText + " hit " + hit?.id];
      }));
      missed.push(...wrong.map((msg) => width + " " + msg));
      if (type === "ticket") await button("Back to line").click();
      await button(type === "sketch" ? "Project" : "Back to all projects").click();
    }
  }
  assert.deepEqual(missed, []);
});

test("only matching projects appear, but a first ticket can go to an empty project", async (t) => {
  const { page, post, open, scene, button } = await owner(t);
  await grouped(page);
  const { projects: [active] } = await post("/api/projects", { repos: ["atlas", "grove"] });
  await post("/api/tickets", { project_id: active.id, title: "Trail", wanted: "Trail", start: false });
  await open();
  await scene.getByText("No tickets match these filters.").waitFor();
  assert.equal(await scene.locator(".bench-piece").count(), 0);
  await page.getByRole("button", { name: "Show", exact: true }).click();
  await page.getByRole("menuitemcheckbox", { name: /Drafts/ }).click();
  await page.keyboard.press("Escape");
  await button("Open atlas").waitFor();
  assert.equal(await button("Open grove").count(), 0);
  await scene.getByRole("textbox", { name: "Describe your work" }).fill("First walk");
  await button("Continue").click();
  await button("Choose grove").click();
  assert.equal(await button("Change destination").innerText(), "grove");
});

test("Bench Done expires 24 hours after completion, including idle projects, without hiding Board history", async (t) => {
  const { page, post, open, button, visit } = await owner(t, 1440);
  const { projects: [a, b] } = await post("/api/projects", { repos: ["atlas", "grove"] });
  const { ticket } = await post("/api/tickets", { project_id: a.id, title: "Map", wanted: "Map", start: false });
  const now = Date.parse("2026-12-25T12:00:00Z");
  const cutoff = now - 24 * 60 * 60 * 1000;
  const row = (id, project, title, when) => ({
    ...ticket, id, key: "T-" + id, project_id: project.id, project: project.name, title, state: "done",
    phase_since: new Date(when).toISOString(), updated_at: new Date(now).toISOString(),
  });
  const tickets = [
    row(1, a, "Old map", cutoff - 1000),
    row(2, a, "Exactly one day", cutoff),
    row(3, a, "Recent map", cutoff + 5000),
    { ...row(4, b, "Older build", cutoff - 1000), state: "working" },
    { ...row(5, b, "Legacy record", now), phase_since: undefined },
  ];
  await page.route("**/api/tickets", r => r.fulfill({ json: { tickets } }));
  await page.clock.install({ time: new Date(now - 1000) });
  await page.clock.pauseAt(new Date(now));
  await open();
  await button("Build · 1 ticket").waitFor();
  assert.equal(await button("Done · 2 tickets").count(), 1);
  await button("View 2 completed tickets").click();
  assert.equal(await button("Inspect Recent map").count(), 1);
  assert.equal(await button("Inspect Legacy record").count(), 1);
  await button("Back to line").click();
  const key = button("Highlight " + a.name);
  const remaining = button("Inspect Older build").locator(".line-id");
  await key.hover();
  assert.equal(await remaining.evaluate(el => el.style.opacity), "0.35");
  await page.clock.fastForward(5000);
  await key.waitFor({ state: "detached" });
  assert.equal(await remaining.evaluate(el => el.style.opacity), "1");
  await page.getByRole("switch", { name: "Group by project" }).click();
  assert.equal(await button("Open " + a.name).count(), 0);
  assert.ok(await button("Open " + b.name).isVisible());
  await page.getByRole("button", { name: "Show", exact: true }).click();
  await page.getByRole("menuitemcheckbox", { name: /Done · last 24h.*1/ }).waitFor();
  await page.keyboard.press("Escape");
  await visit("By stage");
  await page.getByText("Old map", { exact: true }).waitFor();
  await page.getByText("Exactly one day", { exact: true }).waitFor();
});

test("Show repaints the Bench before the menu closes and removes filtered previews", async (t) => {
  const { page, post, open, scene, button } = await owner(t);
  const { projects: [p] } = await post("/api/projects", { repos: ["atlas"] });
  const { ticket } = await post("/api/tickets", { project_id: p.id, title: "Draft map", wanted: "Trail", start: false });
  const done = { ...ticket, id: 99, key: "T-99", state: "done", title: "Choose a layout" };
  await page.route("**/api/tickets", r => r.fulfill({ json: { tickets: [ticket, done] } }));
  await page.emulateMedia({ reducedMotion: "reduce" });
  await open();
  await button("Inspect Choose a layout").waitFor();
  const show = page.getByRole("button", { name: "Show", exact: true });
  await show.click();
  for (const name of [/Drafts/, /Done/]) {
    const before = await page.locator(".bench-stage canvas").evaluate(c => c.toDataURL());
    await page.getByRole("menuitemcheckbox", { name }).click();
    await page.waitForFunction(old => document.querySelector(".bench-stage canvas").toDataURL() !== old, before, { timeout: 1500 });
    assert.ok(await page.getByRole("menu").isVisible());
  }
  await page.keyboard.press("Escape");
  await button("Inspect Draft map").click();
  await button("Start").waitFor();
  await show.click();
  await page.getByRole("menuitemcheckbox", { name: /Drafts/ }).click();
  await page.locator(".bench-preview").waitFor({ state: "detached" });
  await page.keyboard.press("Escape");
  assert.equal(await button("Back to all projects").count(), 0);
  await scene.getByText("No tickets match these filters.").waitFor();
});

test("a draft can start directly from its hidden-draft confirmation", async (t) => {
  const { page, open, post, scene, button } = await owner(t);
  await post("/api/projects", { repos: ["grove"] });
  await open();
  await scene.getByRole("textbox", { name: "Describe your work" }).fill("Clear map cache");
  await button("Continue").click();
  await button("Save as draft").click();
  await button("Show drafts").waitFor();
  const start = button("Start");
  assert.ok(await start.isVisible());
  const path = await scene.getByRole("link", { name: "Open ticket" }).getAttribute("href");
  const started = page.waitForResponse(r => r.url().endsWith("/api" + path + "/start") && r.request().method() === "POST");
  await start.click();
  assert.equal((await started).status(), 200);
  await button("Inspect Clear map cache").waitFor();
  // Opening Home saves nothing by itself, so the device may have no saved choices at all.
  assert.equal(await page.evaluate(() => JSON.parse(localStorage.getItem("factory.home.tickets") ?? "{}").drafts === true), false);
});

test("issue drafts explain assignment and only an eligible ticket can start", async (t) => {
  const { page, open, post, scene, button } = await owner(t);
  const { projects: [p] } = await post("/api/projects", { repos: ["grove"] });
  const { ticket } = await post("/api/tickets", { project_id: p.id, title: "Save map", wanted: "Trail", start: false });
  const issue = { ...ticket, source: "github", worker: "sam", assignees: [], mine: false };
  const other = { ...issue, id: 91, title: "Print map", assignees: ["jules"] };
  await grouped(page, true);
  await page.route("**/api/tickets", r => r.fulfill({ json: { tickets: [issue, other] } }));
  await page.route(/\/api\/tickets\/\d+$/, r => r.fulfill({ json: { ticket: r.request().url().endsWith("/91") ? other : issue } }));
  const starts = [];
  await page.route("**/api/tickets/*/start", r => {
    starts.push(new URL(r.request().url()).pathname);
    return r.fulfill({ json: { ticket: { ...issue, state: "ready" } } });
  });
  await open();
  await button("View 2 drafts").click();
  await button("Inspect Print map").click();
  await scene.getByText(/assigned only to @sam/i).waitFor();
  assert.ok(await button("Start").isDisabled());
  await button("Inspect Save map").click();
  await scene.getByText(/assigns this issue to @sam/i).waitFor();
  await button("Start").click();
  await scene.getByText("Work queued.").waitFor();
  assert.deepEqual(starts, ["/api/tickets/" + issue.id + "/start"]);
});

test("each project opens its own stable conveyor", async (t) => {
  const { page, open, scene, button, post } = await owner(t, 1440);
  await grouped(page);
  const { projects } = await post("/api/projects", { repos: ["atlas", "grove", "relay"] });
  const { ticket } = await post("/api/tickets", { project_id: projects[0].id, title: "Seed", wanted: "Seed" });
  const names = [
    "Offline maps",
    "Save searches",
    "Trail profiles",
    "GPS drift",
    "Route history",
    "Photo pins",
    "Trail alerts",
    "Print a guide",
    "Map legend",
    "Route sharing",
    "Cache limit",
    "Elevation",
  ];
  const tickets = projects.flatMap((p, i) =>
    names.slice(0, [2, 12, 6][i]).map((title, j) => ({
      ...ticket,
      id: 100 * (i + 1) + j,
      key: "T-" + (10 + j),
      project_id: p.id,
      project: p.name,
      repo: p.name,
      title,
      wanted: "Details for " + title,
      state: ["working", "done", "checks", "ready"][j % 4],
    })),
  );
  const needs_you = [210, 100].map((id) => {
    const row = tickets.find((t) => t.id === id);
    return {
      ticket_id: id,
      ticket_kind: row.kind,
      project_id: row.project_id,
      project: row.project,
      title: row.title,
      key: row.key,
      kind: "choice",
      next_step: "Choose",
      since: row.created_at,
      choice: { id, question: "Choose for " + row.project, options: ["Yes", "No"] },
    };
  });
  await page.route("**/api/overview", (r) =>
    r.fulfill({ json: { needs_you, working: [], up_next: [], done_today: [], suggested: [] } }),
  );
  await page.route("**/api/tickets", (r) => r.fulfill({ json: { tickets } }));
  await page.route(/\/api\/tickets\/\d+$/, (r) =>
    r.fulfill({
      json: {
        ticket: tickets.find((t) =>
          r
            .request()
            .url()
            .endsWith("/" + t.id),
        ),
      },
    }),
  );
  await page.emulateMedia({ reducedMotion: "reduce" });
  await open();
  const pieces = scene.locator(".bench-piece.ticket");
  const stations = () =>
    scene.locator(".line-station").evaluateAll((nodes) => nodes.map((node) => [node.style.left, node.style.top]));
  await button("Open atlas").waitFor();
  await shot(page, "conveyor-overview");
  assert.equal(await pieces.count(), 0);
  await button("Open atlas").click();
  await pieces.nth(1).waitFor();
  assert.equal(await pieces.count(), 2);
  const sparse = await stations();
  await shot(page, "conveyor-two");
  await button("Back to all projects").click();
  await button("Open relay").click();
  await button("Build · 2 tickets").waitFor();
  assert.deepEqual(await stations(), sparse);
  await shot(page, "conveyor-six");
  await button("Back to all projects").click();
  await button("Open grove").click();
  await button("Checks · 3 tickets").waitFor();
  await shot(page, "conveyor-twelve");
  const rear = button("Inspect Trail profiles");
  const rest = await rear.boundingBox();
  await rear.hover();
  await rear.click();
  const card = scene.getByRole("group", { name: "Ticket preview" });
  await card.getByText("Details for Trail profiles").waitFor();
  assert.deepEqual(await rear.boundingBox(), rest);
  assert.equal(await card.getByRole("link", { name: "Open ticket" }).getAttribute("href"), "/tickets/202");
  await button("Checks · 3 tickets").click();
  await rear.click();
  await button("Next ticket").click();
  await card.getByText("Details for Trail alerts").waitFor();
  for (const width of [390, 320, 1440]) {
    await page.setViewportSize({ width, height: 844 });
    await waitForBenchWidth(page);
    assert.equal(await card.getByRole("link", { name: "Open ticket" }).getAttribute("href"), "/tickets/206");
    assert.ok(await button("Inspect Trail alerts").isVisible());
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
    await shot(page, "conveyor-" + width);
  }
  await button("Close preview").click();
  const selected = button("Inspect Trail alerts");
  assert.ok(await selected.evaluate((el) => document.activeElement === el));
  await selected.click();
  await button("Next ticket").click();
  await card.getByText("Choose for grove").waitFor();
  await button("Next decision").click();
  await card.getByText("Choose for atlas").waitFor();
  await page.setViewportSize({ width: 320, height: 844 });
  await waitForBenchWidth(page);
  await button("Close preview").click();
  const original = button("Inspect Cache limit");
  await original.waitFor();
  assert.ok(await original.evaluate((el) => document.activeElement === el));
  await button("Back to line").click();
  await button("Back to all projects").click();
  await button("Open atlas").click();
  await button("Build · 1 ticket").waitFor();
  assert.equal(await card.count(), 0);
});

test("desktop zoom scales the drawing and targets together, leaving the dock and narrow views alone", async (t) => {
  const { page, post, scene, button, open } = await owner(t, 1440);
  const [p] = await projectsWithDrafts(page, post, ["grove"]);
  await post("/api/tickets", { project_id: p.id, title: "Maps", wanted: "Map", start: false });
  await page.route("**/api/tickets", async (r) => {
    const { tickets } = await (await r.fetch()).json();
    const ready = { ...tickets[0], id: 101, key: "T-101", title: "Ready", state: "ready" };
    await r.fulfill({ json: { tickets: [...tickets, ready] } });
  });
  await page.emulateMedia({ reducedMotion: "reduce" });
  await open();
  const pile = button("View 2 drafts");
  await pile.waitFor();
  await button("Inspect Ready").waitFor();
  const original = await pile.boundingBox();
  const field = scene.locator(".bc-field");
  const width = (await field.boundingBox()).width;
  await button("Zoom in on Bench").click();
  const bigger = await pile.boundingBox();
  assert.ok(bigger.width > original.width && bigger.x < original.x - 24);
  assert.equal((await field.boundingBox()).width, width);
  const canvas = scene.locator("canvas");
  assert.ok(await canvas.evaluate(c => Math.abs(c.width - c.getBoundingClientRect().width * devicePixelRatio) < 2));
  await shot(page, "bench-zoom");
  await pile.click();
  assert.equal(await scene.locator(".bench-piece.ticket").count(), 2);
  await button("Inspect Maps").click();
  await button("Reset Bench zoom").click();
  assert.equal(await button("Inspect Maps").getAttribute("aria-pressed"), "true");
  await button("Back to line").click();
  assert.equal((await pile.boundingBox()).width, original.width);
  await button("Zoom in on Bench").click();
  await page.setViewportSize({ width: 320, height: 844 });
  await waitForBenchWidth(page);
  assert.equal((await pile.boundingBox()).width, 44);
  assert.equal(await button("Reset Bench zoom").count(), 0);
  assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
  await inView(page, field, "the composer is in view");
  await shot(page, "bench-stack-phone");
});

test("draft and done stacks turn only on selection and retain the front ticket on close", async (t) => {
  const { page, post, scene, button, open } = await owner(t, 1440);
  const [p] = await projectsWithDrafts(page, post, ["grove"]);
  const { ticket } = await post("/api/tickets", { project_id: p.id, title: "Seed", wanted: "Map", start: false });
  const tickets = ["draft", "done"].flatMap((state, j) => Array.from({ length: 6 }, (_, i) => ({
    ...ticket, id: j * 6 + i + 1, key: "T-" + (j * 6 + i + 1), state, title: state + " " + i,
  })));
  await page.route("**/api/tickets", r => r.fulfill({ json: { tickets } }));
  await page.route(/\/api\/tickets\/\d+$/, r =>
    r.fulfill({ json: { ticket: tickets[Number(r.request().url().split("/").pop()) - 1] } }),
  );
  await open();
  await button("Done · 6 tickets").waitFor();
  assert.equal(await scene.locator(".line-piece").count(), 2);
  await shot(page, "bench-stacks");
  for (const state of ["draft", "done"]) {
    if (state === "done") await page.emulateMedia({ reducedMotion: "reduce" });
    await button(state === "draft" ? "View 6 drafts" : "View 6 completed tickets").click();
    const rear = button("Inspect " + state + " 3");
    const front = button("Inspect " + state + " 0");
    const at = async el => el.evaluate(n => [parseFloat(n.style.left), parseFloat(n.style.top)]);
    const [x, y] = await at(front);
    const before = await at(rear);
    assert.ok(before[1] < y - 200);
    await rear.hover();
    assert.deepEqual(await at(rear), before);
    await rear.click();
    const forward = el => el.evaluate((n, [x, y]) =>
      Math.abs(parseFloat(n.style.left) - x) < 0.1 && Math.abs(parseFloat(n.style.top) - y) < 0.1, [x, y]);
    if (state === "draft") {
      await page.waitForFunction(([start, end]) => {
        const y = parseFloat(document.querySelector('.bench-conveyor [aria-pressed="true"]').style.top);
        return y > start + 5 && y < end - 5;
      }, [before[1], y]);
    } else assert.ok(await forward(rear));
    await page.waitForFunction(y => Math.abs(parseFloat(document.querySelector('.bench-conveyor [aria-pressed="true"]').style.top) - y) < 0.01, y);
    assert.ok(await forward(rear));
    await shot(page, "bench-station-" + state);
    await button("Next ticket").click();
    const next = button("Inspect " + state + " 4");
    await button("Close preview").click();
    await page.waitForFunction(([x, y, id]) => {
      const el = document.activeElement;
      return el.id === id && Math.abs(parseFloat(el.style.top) - y) < 0.01 &&
        Math.abs(parseFloat(el.style.left) - x) < 0.1;
    }, [x, y, await next.getAttribute("id")]);
    assert.ok(await forward(next));
    await button("Back to line").click();
  }
});

test("one project opens directly and stays still when switching or closing previews", async (t) => {
  const { page, post, scene, button, open } = await owner(t, 1200);
  const [p] = await projectsWithDrafts(page, post, ["grove"]);
  for (const title of ["Cache", "Map"]) {
    await post("/api/tickets", { project_id: p.id, title, wanted: title, start: false });
  }
  await open();
  await button("Up next · 3 tickets").waitFor();
  assert.equal(await button("Back to all projects").count(), 0);
  assert.equal(await page.getByRole("switch", { name: "Group by project" }).count(), 0);
  const positions = () =>
    scene.locator(".line-piece").evaluateAll((nodes) => nodes.map((n) => [n.id, n.style.left, n.style.top]));
  const before = await positions();
  await button("View 3 drafts").click();
  await button("Inspect Map").click();
  await button("Inspect Cache").click();
  await button("Close preview").click();
  await button("Back to line").click();
  assert.deepEqual(await positions(), before);
});

test("grouping survives reload and preserves a combined selection and Board filter", async (t) => {
  const { page, post, scene, button, open } = await owner(t, 1200);
  const { projects } = await post("/api/projects", { repos: ["atlas", "grove", "empty"] });
  const [a, b] = projects;
  for (const p of [a, b])
    await post("/api/tickets", { project_id: p.id, title: p.name + " task", wanted: "Map", start: false });
  await page.addInitScript((id) => {
    if (!localStorage.getItem("factory.home.tickets"))
      localStorage.setItem("factory.home.tickets", JSON.stringify({ drafts: true, project: id }));
  }, a.id);
  await open();
  const toggle = page.getByRole("switch", { name: "Group by project" });
  await toggle.waitFor();
  assert.equal(await toggle.getAttribute("aria-checked"), "false");
  await button("Up next · 2 tickets").waitFor();
  const piece = scene.getByRole("button", { name: new RegExp("Inspect .*" + b.name + " task") });
  const stack = button("View 2 drafts");
  const before = await stack.boundingBox();
  const key = button("Highlight " + a.name);
  await key.click();
  assert.equal(await key.getAttribute("aria-pressed"), "true");
  assert.deepEqual(await stack.boundingBox(), before);
  await stack.click();
  await piece.click();
  const link = scene.getByRole("link", { name: "Open ticket", exact: true });
  const href = await link.getAttribute("href");
  await button("Pin preview").click();
  await toggle.click();
  await button("Open " + a.name).waitFor();
  assert.equal(await button("Open " + projects[2].name).count(), 0);
  assert.equal(await link.getAttribute("href"), href);
  await button("Unpin preview").waitFor();
  await toggle.click();
  assert.equal(await link.getAttribute("href"), href);
  await toggle.click();
  await page.reload();
  await button("Open " + a.name).waitFor();
  assert.equal(await toggle.getAttribute("aria-checked"), "true");
  assert.equal(await page.evaluate(() => JSON.parse(localStorage.getItem("factory.home.tickets")).project), a.id);
});

test("highlighting and regrouping leave the draft and its destination up to the owner", async (t) => {
  const { page, post, scene, button, open } = await owner(t, 1200);
  await projectsWithDrafts(page, post, ["atlas", "grove"]);
  await open();
  const toggle = page.getByRole("switch", { name: "Group by project" });
  await toggle.click();
  await button("Highlight grove").click();
  const field = scene.getByRole("textbox", { name: "Describe your work" });
  await field.fill("Make trail notes available offline");
  await toggle.click();
  await button("Open atlas").waitFor();
  await toggle.click();
  assert.equal(await field.inputValue(), "Make trail notes available offline");
  await button("Continue").click();
  await button("Choose atlas").click();
  await button("Start").waitFor();
  assert.match(await scene.locator(".bench-meta").innerText(), /atlas.*Draft/is);
});

test("station search reaches thirty with two running checks, thirteen queued and a live departure", async (t) => {
  const { page, post, open, scene, button } = await owner(t, 1200);
  const {
    projects: [p],
  } = await post("/api/projects", { repos: ["grove"] });
  const { ticket } = await post("/api/tickets", { project_id: p.id, title: "Test", wanted: "Map", start: false });
  const rows = Array.from({ length: 30 }, (_, i) => ({
    ...ticket,
    id: 100 + i,
    key: "T-" + (i + 1),
    title: "Trail " + (i + 1),
    state: "checks",
    check_activity: i < 2 ? "running" : "queued",
  }));
  let count = 15;
  await page.route("**/api/tickets", (r) => r.fulfill({ json: { tickets: rows.slice(0, count) } }));
  await page.route(/\/api\/tickets\/\d+$/, (r) =>
    r.fulfill({
      json: {
        ticket: rows.find((row) =>
          r
            .request()
            .url()
            .endsWith("/" + row.id),
        ),
      },
    }),
  );
  await open();
  await button("Checks · 15 tickets").waitFor();
  await scene.getByText("2 running · 13 queued", { exact: true }).waitFor();
  await shot(page, "production-fifteen");
  const refresh = () =>
    post("/api/tickets", { project_id: p.id, title: "Trigger " + count, wanted: "Map", start: false });
  count = 30;
  await refresh();
  await button("Checks · 30 tickets").waitFor();
  await shot(page, "production-thirty");
  const overflow = await scene.locator(".line-station#bench-station-checks small").last().innerText();
  const omitted = Number(overflow.match(/\d+/)[0]);
  assert.equal(omitted + (await scene.locator(".line-piece").count()), 30);
  await button("View " + omitted + " more at Checks").click();
  const search = scene.getByRole("searchbox", { name: "Search station" });
  await search.fill("t-30");
  await scene.getByRole("button", { name: /Inspect .*Trail 30/ }).click();
  const link = scene.getByRole("link", { name: "Open ticket", exact: true });
  assert.equal(await link.getAttribute("href"), "/tickets/129");
  rows[29].state = "working";
  await refresh();
  await button("Follow to Build").waitFor();
  assert.equal(await search.inputValue(), "t-30");
  assert.equal(await link.getAttribute("href"), "/tickets/129");
  await button("Follow to Build").click();
  assert.equal(await search.inputValue(), "");
  await button("Close preview").click();
  assert.ok(await button("Inspect Trail 30").evaluate((el) => el === document.activeElement));
  await button("Back to line").click();
  await button("Build · 1 ticket").waitFor();
});

test("busy line accounts for 7 + 5 + 4 across the factory without reading details", async (t) => {
  const { page, post, scene, open, button } = await owner(t, 1440);
  const { projects } = await post("/api/projects", { repos: ["grove", "atlas", "relay"] });
  const { ticket } = await post("/api/tickets", {
    project_id: projects[0].id,
    title: "Seed",
    wanted: "Seed",
    start: false,
  });
  const rows = [
    ["grove", "working", "checks", "needs_owner", "approval", "ready", "draft", "done"],
    ["atlas", "working", "working", "needs_owner", "checks", "ready"],
    ["relay", "approval", "ready", "checks", "checks"],
  ].flatMap(([name, ...states], i) =>
    states.map((state, j) => {
      const id = 41 + [0, 7, 12][i] + j;
      return {
        ...ticket,
        id,
        key: "T-" + id,
        project: name,
        project_id: projects.find((p) => p.name === name).id,
        title: "Trail " + id,
        state,
        check_activity: state === "checks" ? (id === 56 ? "queued" : "running") : null,
      };
    }),
  );
  const needs_you = rows
    .filter((row) => ["needs_owner", "approval"].includes(row.state))
    .map((row) => ({
      ...row,
      ticket_id: row.id,
      ticket_kind: "ship",
      kind: row.state === "approval" ? "approval" : "question",
      since: row.created_at,
      next_step: row.state === "approval" ? "Review this change" : "Which route should we use?",
    }));
  const sessions = rows
    .filter((row) => row.state === "working")
    .map((row) => ({ ticket_id: row.id, state: "working", id: row.id }));
  const details = [];
  page.on("request", (r) => {
    if (/\/api\/tickets\/\d+$/.test(r.url())) details.push(r.url());
  });
  await page.route("**/api/overview", (r) =>
    r.fulfill({ json: { needs_you, working: [], up_next: [], done_today: [], suggested: [] } }),
  );
  await page.route("**/api/tickets", (r) => r.fulfill({ json: { tickets: rows } }));
  await page.route("**/api/sessions?live=1", (r) => r.fulfill({ json: { sessions } }));
  await page.addInitScript(() => localStorage.setItem("factory.home.tickets", JSON.stringify({ drafts: true })));
  await open();
  await button("Build · 3 tickets").waitFor();
  await scene.getByText("3 running · 1 queued", { exact: true }).waitFor();
  for (const [project, count] of [
    ["grove", 7],
    ["atlas", 5],
    ["relay", 4],
  ]) {
    assert.equal(await button("Highlight " + project).getAttribute("aria-description"), count + " tickets");
  }
  const toggle = page.getByRole("switch", { name: "Group by project" });
  for (const width of [1440, 768, 390, 320]) {
    await page.setViewportSize({ width, height: 900 });
    await waitForBenchWidth(page);
    await shot(page, "production-busy-" + width);
    if (width === 1440) {
      assert.ok((await scene.locator(".line-id").count()) >= 10, "busy packages keep visible identities");
    }
    if (width < 400) await inView(page, scene.locator(".bc-field"), "the composer is in view");
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
    assert.deepEqual(
      await scene.locator(".line-piece, .line-station:enabled").evaluateAll((list) =>
        list.flatMap((el) => {
          const box = el.getBoundingClientRect();
          const hit = document.elementFromPoint(box.x + box.width / 2, box.y + box.height / 2)?.closest("button");
          return hit === el ? [] : [el.id + " hit " + hit?.id];
        }),
      ),
      [],
    );
  }
  await button("Highlight atlas").click();
  await page.setViewportSize({ width: 1440, height: 900 });
  await waitForBenchWidth(page);
  await shot(page, "production-highlighted");
  await toggle.click();
  await button("Open grove").waitFor();
  await shot(page, "production-platforms");
  assert.match(await button("Open grove").getAttribute("aria-description"), /7 tickets · 2 active · 2 need you/);
  assert.deepEqual(details, []);
});

test("station idle returns to the preferred root and holds an unfinished search", async (t) => {
  const { page, post, open, button, scene } = await owner(t, 1200);
  await projectsWithDrafts(page, post, ["grove", "atlas"]);
  await page.clock.install();
  await open();
  await button("Open grove").click();
  await button("Up next · 1 ticket").click();
  await page.mouse.move(1, 1);
  await page.clock.fastForward(13000);
  await button("Open grove").waitFor();
  await page.getByRole("switch", { name: "Group by project" }).click();
  await button("Up next · 2 tickets").click();
  const search = scene.getByRole("searchbox");
  await search.fill("atlas");
  await page.clock.fastForward(13000);
  assert.equal(await search.inputValue(), "atlas");
  await button("Clear search").click();
  await page.mouse.move(1, 1);
  await page.clock.fastForward(13000);
  await button("Up next · 2 tickets").waitFor();
});

test("station keyboard navigation survives remount, a page boundary and resizing", async (t) => {
  const { page, post, scene, open, button } = await owner(t, 1440);
  const {
    projects: [p],
  } = await post("/api/projects", { repos: ["grove"] });
  const { ticket } = await post("/api/tickets", { project_id: p.id, title: "Seed", wanted: "Map", start: false });
  const tickets = Array.from({ length: 15 }, (_, i) => ({
    ...ticket,
    id: i + 1,
    title: "Walk " + (i + 1),
    key: "T-" + (i + 1),
    state: "ready",
  }));
  tickets[13].waiting_on = ["T-1"];
  tickets[13].depends_on = [tickets[0]];
  await page.route("**/api/tickets", (r) => r.fulfill({ json: { tickets } }));
  await page.route(/\/api\/tickets\/\d+$/, (r) =>
    r.fulfill({ json: { ticket: tickets[Number(r.request().url().split("/").pop()) - 1] } }),
  );
  await open();
  await button("Up next · 15 tickets").click();
  await button("Inspect Walk 12").click();
  const next = button("Next ticket");
  await next.press("Enter");
  await scene.getByRole("heading", { name: "Walk 13", exact: true }).waitFor();
  assert.ok(await next.evaluate((el) => el === document.activeElement));
  await page.keyboard.press("Enter");
  await scene.getByRole("heading", { name: "Walk 14", exact: true }).waitFor();
  await button("Inspect dependency T-1").waitFor();
  await page.setViewportSize({ width: 320, height: 900 });
  await waitForBenchWidth(page);
  await button("Close preview").click();
  const piece = button("Inspect Walk 14");
  await piece.waitFor();
  assert.ok(await piece.evaluate((el) => el === document.activeElement));
  await piece.click();
  await button("Inspect dependency T-1").click();
  await scene.getByRole("heading", { name: "Walk 1", exact: true }).waitFor();
  assert.equal(new URL(page.url()).pathname, "/");
});

test("hidden work settles after the first new list instead of showing stale activity", async (t) => {
  const { page, post, scene, button, open } = await owner(t, 1200);
  const {
    projects: [p],
  } = await post("/api/projects", { repos: ["atlas"] });
  const { ticket } = await post("/api/tickets", { project_id: p.id, title: "Tests", wanted: "Test", start: false });
  const row = { ...ticket, state: "checks", check_activity: "running" };
  const pending = Promise.withResolvers();
  let suspend = false;
  await page.route("**/api/tickets", async (r) => {
    if (suspend) await pending.promise;
    await r.fulfill({ json: { tickets: [row] } });
  });
  // The page reads the list when it opens, and once more when its live connection first says hello. Replies are held
  // only once the page has both and has drawn them: a read still on its way would hold back the one the reopened tab
  // makes, and one that lands after the tab is shown again would be shown as new.
  const opened = Promise.withResolvers();
  let answered = 0;
  page.on("requestfinished", (r) => {
    if (r.url().endsWith("/api/tickets") && ++answered === 2) opened.resolve();
  });
  await open();
  await scene.getByText("1 running", { exact: true }).waitFor();
  await opened.promise;
  await page.evaluate(() => new Promise((drawn) => requestAnimationFrame(() => setTimeout(drawn))));
  const visibility = (hidden) =>
    page.evaluate((hidden) => {
      Object.defineProperty(document, "hidden", { configurable: true, value: hidden });
      document.dispatchEvent(new Event("visibilitychange"));
    }, hidden);
  suspend = true;
  await visibility(true);
  row.check_activity = "queued";
  const read = page.waitForRequest((r) => r.url().endsWith("/api/tickets"));
  await visibility(false);
  await read;
  const old = await scene.getByText("1 running", { exact: true }).count();
  pending.resolve();
  assert.equal(old, 0);
  await scene.getByText("1 queued", { exact: true }).waitFor();
  await button("Inspect Tests").click();
  await scene.locator(".bench-preview").getByText("Checks queued").waitFor();
});

test("touch on a 2x phone, 15 running checks, thirty queued, old engines and dense keyboard access", async (t) => {
  const { page, post, open, scene, button } = await owner(t, 390, 2);
  const {
    projects: [p],
  } = await post("/api/projects", { repos: ["grove"] });
  const { ticket } = await post("/api/tickets", { project_id: p.id, title: "Seed", wanted: "Map", start: false });
  const rows = Array.from({ length: 30 }, (_, i) => ({
    ...ticket,
    id: 100 + i,
    key: "T-" + (i + 1),
    title: "Trail " + (i + 1),
    state: "checks",
    check_activity: "running",
  }));
  let count = 15;
  await page.route("**/api/tickets", (r) => r.fulfill({ json: { tickets: rows.slice(0, count) } }));
  await page.route(/\/api\/tickets\/\d+$/, (r) =>
    r.fulfill({
      json: {
        ticket: rows.find((x) =>
          r
            .request()
            .url()
            .endsWith("/" + x.id),
        ),
      },
    }),
  );
  await open();
  await scene.getByText("15 running", { exact: true }).waitFor();
  const refresh = () =>
    post("/api/tickets", { project_id: p.id, title: "Reload " + rows[0].state, wanted: "Refresh", start: false });
  count = 30;
  for (const row of rows) row.check_activity = "queued";
  await refresh();
  await scene.getByText("30 queued", { exact: true }).waitFor();
  await page.emulateMedia({ reducedMotion: "reduce" });
  for (const row of rows) delete row.check_activity;
  await refresh();
  await scene.getByText("30 queued", { exact: true }).waitFor({ state: "hidden" });
  assert.equal(await scene.getByText(/running/).count(), 0);
  for (const [state, station] of [
    ["checks", "Checks"],
    ["working", "Build"],
    ["needs_owner", "Question"],
    ["approval", "Approval"],
  ]) {
    for (const row of rows) row.state = state;
    await refresh();
    await button(station + " · 30 tickets").tap();
    const search = scene.getByRole("searchbox", { name: "Search station" });
    await search.fill("t-30");
    const result = button("Inspect Trail 30");
    await result.focus();
    await page.keyboard.press("Enter");
    await scene.getByRole("heading", { name: "Trail 30", exact: true }).waitFor();
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
    await button("Close preview").tap();
    await button("Back to line").tap();
    await button("Close text entry").waitFor({ state: "hidden" });
  }
});

test("selected project disappears while viewing its line", async (t) => {
  const { page, post, open, scene, button } = await owner(t, 768);
  const projects = await projectsWithDrafts(page, post, ["atlas", "grove", "relay"]);
  let shown = projects;
  await page.route("**/api/projects", (r) => r.fulfill({ json: { projects: shown } }));
  await open();
  await button("Open atlas").click();
  await button("Inspect Trail").click();
  shown = projects.filter((p) => p.name !== "atlas");
  await post("/api/projects", { repos: ["newproject"] });
  await scene.getByText("This project is no longer available.").waitFor();
  await button("Open grove").waitFor();
  assert.equal(await button("Open atlas").count(), 0);
  assert.equal(await scene.getByRole("link", { name: "Open ticket" }).count(), 0);
});

test("a question, repair and request for approval leave the inspected ticket alone", async (t) => {
  const { page, post, open, button, scene } = await owner(t, 1440);
  const {
    projects: [p],
  } = await post("/api/projects", { repos: ["grove"] });
  const { ticket } = await post("/api/tickets", {
    project_id: p.id,
    title: "Seed",
    wanted: "Something to do",
    start: false,
  });
  const selected = { ...ticket, title: "Trail notes", state: "ready" };
  const item = { ...ticket, id: 59, key: "T-59", title: "Repair maps", state: "working" };
  const writes = [];
  page.on("request", (r) => {
    if (r.method() !== "GET") writes.push(r.url());
  });
  await page.route("**/api/tickets", (r) => r.fulfill({ json: { tickets: [selected, item] } }));
  await page.route(/\/api\/tickets\/\d+$/, (r) =>
    r.fulfill({ json: { ticket: r.request().url().endsWith("/59") ? item : selected } }),
  );
  await page.route("**/api/overview", (r) => {
    const needs_you = ["needs_owner", "approval"].includes(item.state)
      ? [
          {
            ...item,
            ticket_id: item.id,
            ticket_kind: item.kind,
            kind: item.state === "approval" ? "approval" : "question",
            since: item.created_at,
            next_step: "Review this change",
          },
        ]
      : [];
    return r.fulfill({ json: { needs_you, working: [], up_next: [], done_today: [], suggested: [] } });
  });
  await open();
  await button("Inspect Trail notes").click();
  await button("Pin preview").click();
  const link = scene.getByRole("link", { name: "Open ticket", exact: true });
  await link.focus();
  for (const [state, station, activity] of [
    ["needs_owner", "Question"],
    ["working", "Build"],
    ["checks", "Checks", "running"],
    ["checks", "Checks", "failed"],
    ["working", "Build"],
    ["checks", "Checks", "running"],
    ["approval", "Approval"],
  ]) {
    item.state = state;
    item.check_activity = activity;
    await post("/api/tickets", { project_id: p.id, title: "Trigger " + state, wanted: "Map", start: false });
    await button(station + " · 1 ticket").waitFor();
    if (activity === "running") await scene.getByText("1 running", { exact: true }).waitFor();
    if (activity === "failed") await scene.getByText("1 running", { exact: true }).waitFor({ state: "hidden" });
    assert.equal(await link.getAttribute("href"), "/tickets/" + selected.id);
    assert.ok(await link.evaluate((el) => el === document.activeElement));
  }
  await button("Inspect Repair maps").click();
  await button("Request changes").waitFor();
  assert.equal(await link.getAttribute("href"), "/tickets/59");
  assert.equal(await scene.getByRole("button", { name: /approve|merge/i }).count(), 0);
  assert.deepEqual(writes, []);
});

test("the main Bench never stacks ordinary tickets or a lone request with other work", async (t) => {
  const { page, post, scene, open, button } = await owner(t, 390);
  const { projects: [project] } = await post("/api/projects", { repos: ["atlas"] });
  const { ticket: seed } = await post("/api/tickets", {
    project_id: project.id, title: "Trail maps", wanted: "Save maps offline", start: false,
  });
  const tickets = ["Trail maps", "Map labels", "Route colours"].map((title, i) => ({
    ...seed, id: i + 1, key: "T-" + (i + 1), title, state: i ? "checks" : "working",
  }));
  const requests = tickets.slice(1).map(t => ({
    kind: "choice", ticket_kind: "ship", ticket_id: t.id, title: t.title, key: t.key,
    project_id: project.id, project: project.name, next_step: "Choose",
    choice: { id: t.id, question: "Change " + t.title + "?", options: ["Yes", "No"] },
  }));
  await page.route("**/api/tickets", r => r.fulfill({ json: { tickets } }));
  await page.route(/\/api\/tickets\/\d+$/, r => r.fulfill({
    json: { ticket: tickets.find(t => r.request().url().endsWith("/" + t.id)) },
  }));
  await page.route("**/api/overview", r => r.fulfill({
    json: { needs_you: requests, working: [], up_next: [], done_today: [], suggested: [] },
  }));
  const card = scene.locator(".bench-preview");
  async function single(title) {
    await card.getByRole("heading", { name: title }).waitFor();
    assert.equal(await scene.locator(".bench-under, .bench-swipe, .bench-card-nav .bench-step").count(), 0);
    await button("Maximize card").click();
    await button("Restore card").click();
    await button("Close preview").click();
  }
  await open();
  await scene.getByRole("region", { name: "Needs you 2" }).waitFor();
  await button("Inspect Trail maps").click();
  await single("Trail maps");
  await button("Inspect Map labels").click();
  await button("Next decision").click();
  await card.getByText("Change Route colours?").waitFor();
  await button("Close preview").click();

  requests.pop();
  await page.reload();
  await scene.getByRole("region", { name: "Needs you 1" }).getByText("Change Map labels?").click();
  await single("Map labels");

  requests.pop();
  await page.reload();
  await button("Inspect Map labels").click();
  await single("Map labels");
  await button("Checks · 2 tickets").click();
  await button("Inspect Map labels").click();
  await button("Next ticket").click();
  await card.getByRole("heading", { name: "Route colours" }).waitFor();
});

test("a phone drag reveals the next decision, snaps back or switches, and keeps full screen", async (t) => {
  const { page, post, scene, open, button } = await owner(t, 390);
  const { projects: [project] } = await post("/api/projects", { repos: ["storefront"] });
  const { ticket } = await post("/api/tickets", {
    project_id: project.id, title: "Orders", wanted: "Export orders", start: false,
  });
  const needs_you = ["Export all? " + "Long explanation. ".repeat(90), "Keep the search?", "Flag low stock?"]
    .map((question, id) => ({
      kind: "choice", ticket_kind: "ship", ticket_id: ticket.id, title: ticket.title, key: ticket.key,
      project_id: project.id, project: project.name, next_step: "Choose",
      choice: { id: id + 1, question, options: ["Yes", "No"] },
    }));
  await page.route("**/api/overview", r => r.fulfill({
    json: { needs_you, working: [], up_next: [], done_today: [], suggested: [] },
  }));
  await open();
  await scene.locator(".bench-requests button").first().click();
  const card = scene.locator(".bench-preview");
  const body = card.locator(".bench-summary");
  await body.getByText(/Export all/).waitFor();
  await inView(page, card.locator(".bench-footer"), "actions remain visible");
  const cdp = await page.context().newCDPSession(page);
  const touch = (type, x, y) => cdp.send("Input.dispatchTouchEvent", {
    type, touchPoints: type === "touchEnd" ? [] : [{ x, y }],
  });
  const { y, height } = await body.boundingBox();
  const middle = y + height / 2;
  await touch("touchStart", 180, middle + 50);
  await touch("touchMove", 180, middle - 50);
  await touch("touchEnd");
  await page.waitForFunction(() => document.querySelector(".bench-summary").scrollTop > 0);
  await touch("touchStart", 260, middle);
  await touch("touchMove", 210, middle);
  await page.waitForFunction(() => document.querySelector(".bench-preview").getBoundingClientRect().left < 0);
  await scene.locator(".bench-under").getByText("Keep the search?").waitFor();
  await touch("touchEnd");
  await page.waitForFunction(() => getComputedStyle(document.querySelector(".bench-preview")).transform === "none");
  assert.ok(await button("Previous decision").isDisabled());
  await touch("touchStart", 260, middle);
  await touch("touchMove", 110, middle);
  await touch("touchEnd");
  await body.getByText("Keep the search?").waitFor();
  await button("Maximize card").click();
  await touch("touchStart", 80, 350);
  await touch("touchMove", 240, 350);
  await touch("touchEnd");
  await body.getByText(/Export all/).waitFor();
  assert.deepEqual(await card.boundingBox(), { x: 0, y: 0, width: 390, height: 900 });
  await button("Restore card").click();
  assert.ok((await card.boundingBox()).height < 900);
});
