// Pictures pasted into the text boxes: a preview under the box, a cross that removes one, a click that opens one
// large, and the pictures kept with the ticket or the comment they were sent with. A real Engine, a real browser.
import assert from "node:assert/strict";
import { test } from "node:test";
import { chromium } from "playwright";
import { shot, startEngine } from "./harness.mjs";

/** The previews sit at the top of the box, inside its border, and are wide and low. */
async function assertInside(preview, box, what) {
  const inner = await preview.first().boundingBox();
  const outer = await box.boundingBox();
  assert.ok(inner.x >= outer.x && inner.x + inner.width <= outer.x + outer.width, what + ": inside the box, sideways");
  assert.ok(inner.y >= outer.y && inner.y + inner.height <= outer.y + outer.height, what + ": inside the box, down");
  assert.ok(inner.y - outer.y < 20, what + ": at the top of the box");
  assert.ok(inner.width >= 2 * inner.height && inner.height <= 56, what + ": a wide, low rectangle");
}

/** Paste a picture into the box the way a browser does: a paste event whose clipboard holds one image file. */
async function pastePicture(page, box, colour, name) {
  await box.evaluate(async (el, [colour, name]) => {
    const canvas = document.createElement("canvas");
    canvas.width = 320; canvas.height = 200;
    const draw = canvas.getContext("2d");
    draw.fillStyle = colour; draw.fillRect(0, 0, 320, 200);
    draw.fillStyle = "white"; draw.font = "32px sans-serif"; draw.fillText(name, 20, 110);
    const blob = await new Promise((done) => canvas.toBlob(done, "image/png"));
    const data = new DataTransfer();
    data.items.add(new File([blob], name, { type: "image/png" }));
    el.focus();
    el.dispatchEvent(new ClipboardEvent("paste", { clipboardData: data, bubbles: true, cancelable: true }));
  }, [colour, name]);
}

test("pictures pasted into the Bench box, a comment and a reply are previewed, removed, opened and kept", async (t) => {
  const engine = await startEngine({ FACTORY_DEV: "1" });
  let browser, page;
  t.after(async () => { await browser?.close(); await engine.stop(); });
  browser = await chromium.launch();
  page = await browser.newPage({ viewport: { width: 1100, height: 800 } });
  page.setDefaultTimeout(8000);
  const post = async (path, data) => {
    const answer = await page.request.post(engine.base + path, { headers: { "X-Factory-Request": "1" }, data });
    assert.ok(answer.ok(), path + " " + answer.status());
    return answer.json();
  };
  await post("/api/setup/claim", {
    name: "Sam", password: "a long enough password", code: await engine.until("setup code", engine.setupCode),
  });
  await post("/api/projects", { repos: ["garden-shop"] });
  await page.goto(engine.base + "/");

  // A picture pasted into the Bench box shows under it; a paste of words only goes to the box as before.
  const box = page.getByRole("textbox", { name: "Describe your work" });
  await box.waitFor();
  await box.fill("Make the shop banner look like this picture.");
  await pastePicture(page, box, "#1f6feb", "banner.png");
  const pictures = page.getByTestId("picture");
  await pictures.first().waitFor();
  assert.equal(await box.inputValue(), "Make the shop banner look like this picture.", "the file's name is not typed into the box");
  await pastePicture(page, box, "#d1242f", "footer.png");
  await page.waitForFunction(() => document.querySelectorAll("[data-testid=picture]").length === 2);
  await assertInside(pictures, page.locator(".bc-input"), "the Bench box");
  await shot(page, "pictures-bench-pasted");

  // A click on a picture opens it large; a click on the dark closes it. Escape closes it too.
  await page.getByRole("button", { name: "Open banner.png" }).click();
  const overlay = page.locator("[data-slot=picture-overlay]");
  await overlay.waitFor();
  const large = overlay.getByRole("img", { name: "banner.png" });
  await large.waitFor();
  assert.ok((await large.boundingBox()).width > 200, "the picture is shown large");
  await shot(page, "pictures-bench-overlay");
  await page.keyboard.press("Escape");
  await overlay.waitFor({ state: "detached" });
  await page.getByRole("button", { name: "Open footer.png" }).click();
  await overlay.waitFor();
  await overlay.click({ position: { x: 5, y: 400 } });
  await overlay.waitFor({ state: "detached" });

  // The cross takes a picture away.
  await page.getByRole("button", { name: "Remove footer.png" }).click();
  await page.waitForFunction(() => document.querySelectorAll("[data-testid=picture]").length === 1);
  assert.equal(await page.getByRole("button", { name: "Open footer.png" }).count(), 0);
  await shot(page, "pictures-bench-removed");

  // Sent with the ticket: its page shows the picture under what was wanted, and opens it.
  await page.getByRole("button", { name: "Continue" }).click();
  await page.getByRole("button", { name: "Save as draft" }).click();
  await page.getByRole("link", { name: "Open ticket" }).click(); // a draft is saved to the Bench, and opened from its card
  await page.waitForURL(/\/tickets\/\d+$/);
  const wanted = page.getByRole("list", { name: "Pictures" });
  await wanted.waitFor();
  assert.equal(await wanted.getByTestId("picture").count(), 1);
  await shot(page, "pictures-ticket-page");
  await wanted.getByRole("button", { name: "Open banner.png" }).click();
  await overlay.waitFor();
  await page.keyboard.press("Escape");
  await overlay.waitFor({ state: "detached" });
  const id = Number(page.url().split("/").at(-1));
  const { ticket } = await (await page.request.get(`${engine.base}/api/tickets/${id}`)).json();
  assert.equal(ticket.pictures.length, 1);
  const served = await page.request.get(engine.base + ticket.pictures[0].url);
  assert.equal(served.headers()["content-type"], "image/png");

  // A comment takes pictures too, and keeps them with that comment.
  await page.getByRole("button", { name: "Add a comment", exact: true }).click();
  const comment = page.getByLabel("Add a comment");
  await comment.waitFor();
  await comment.fill("Here is the footer as well.");
  await pastePicture(page, comment, "#2da44e", "footer-green.png");
  await page.getByTestId("picture").first().waitFor();
  await shot(page, "pictures-comment-pasted");
  await assertInside(page.locator("form").filter({ has: comment }).getByTestId("picture"), comment, "the comment box");
  await page.getByRole("button", { name: "Comment", exact: true }).click();
  const said = page.getByRole("listitem").filter({ hasText: "Here is the footer as well." });
  await said.getByRole("button", { name: "Open footer-green.png" }).waitFor();
  assert.equal(await comment.inputValue(), "");
  assert.equal(await page.getByRole("button", { name: /^Remove / }).count(), 0, "the box is empty again");
  await shot(page, "pictures-comment-sent");

  // Something that is not a picture is refused with a reason, and nothing is added.
  await comment.evaluate((el) => {
    const data = new DataTransfer();
    data.items.add(new File(["<svg/>"], "x.svg", { type: "image/svg+xml" }));
    el.dispatchEvent(new ClipboardEvent("paste", { clipboardData: data, bubbles: true, cancelable: true }));
  });
  await page.getByText("Paste a PNG, JPEG, GIF or WebP picture.").waitFor();
  assert.equal(await page.getByRole("button", { name: /^Remove / }).count(), 0);
});

test("on a phone the pictures have their own row above the hint, and still open large", async (t) => {
  const engine = await startEngine({ FACTORY_DEV: "1" });
  let browser;
  t.after(async () => { await browser?.close(); await engine.stop(); });
  browser = await chromium.launch();
  const context = await browser.newContext({ viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true });
  const page = await context.newPage();
  page.setDefaultTimeout(8000);
  const post = async (path, data) => {
    const answer = await page.request.post(engine.base + path, { headers: { "X-Factory-Request": "1" }, data });
    assert.ok(answer.ok(), path + " " + answer.status());
  };
  await post("/api/setup/claim", {
    name: "Sam", password: "a long enough password", code: await engine.until("setup code", engine.setupCode),
  });
  await post("/api/projects", { repos: ["garden-shop"] });
  await page.goto(engine.base + "/");
  const box = page.getByRole("textbox", { name: "Describe your work" });
  await box.tap();
  await box.fill("Make the banner look like this.");
  await pastePicture(page, box, "#1f6feb", "banner.png");
  await pastePicture(page, box, "#d1242f", "footer.png");
  await page.waitForFunction(() => document.querySelectorAll("[data-testid=picture]").length === 2);
  const strip = await page.getByTestId("pictures").boundingBox();
  assert.ok(strip.y > 0 && strip.y + strip.height < 844, "the pictures are on the screen");
  assert.ok(strip.y < (await box.boundingBox()).y, "the pictures are above the words");
  await shot(page, "pictures-phone-pasted");
  await page.getByRole("button", { name: "Open banner.png" }).tap();
  await page.locator("[data-slot=picture-overlay]").waitFor();
  await shot(page, "pictures-phone-overlay");
  await page.getByRole("button", { name: "Close the picture" }).tap();
  await page.locator("[data-slot=picture-overlay]").waitFor({ state: "detached" });
});

test("an answer to the agent's question, written on the Bench card, takes pictures too", async (t) => {
  const engine = await startEngine({ FACTORY_DEV: "1" });
  let browser;
  t.after(async () => { await browser?.close(); await engine.stop(); });
  browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: 1100, height: 800 } });
  page.setDefaultTimeout(8000);
  const post = async (path, data) => {
    const answer = await page.request.post(engine.base + path, { headers: { "X-Factory-Request": "1" }, data });
    assert.ok(answer.ok(), path + " " + answer.status());
    return answer.json();
  };
  await post("/api/setup/claim", {
    name: "Sam", password: "a long enough password", code: await engine.until("setup code", engine.setupCode),
  });
  const { projects: [project] } = await post("/api/projects", { repos: ["garden-shop"] });
  // Its words make the fake agent ask first.
  const { ticket } = await post("/api/tickets", {
    project_id: project.id, title: "Pick a colour", wanted: "There is an open question about the banner's colour.", start: true,
  });
  const read = async () => (await (await page.request.get(`${engine.base}/api/tickets/${ticket.id}`)).json()).ticket;
  await engine.until("the agent asks", async () => (await read()).state === "needs_owner");
  await page.goto(engine.base + "/");
  await page.getByRole("button", { name: /Pick a colour/ }).last().click();
  const answer = page.getByRole("textbox", { name: "Your answer" });
  await answer.fill("This green, please.");
  await pastePicture(page, answer, "#2da44e", "green.png");
  await page.getByTestId("picture").first().waitFor();
  await assertInside(page.getByTestId("picture"), answer, "the answer box");
  await shot(page, "pictures-bench-answer");
  await page.getByRole("button", { name: "Answer", exact: true }).click();
  await engine.until("the answer is on the ticket", async () => (await read()).comments.some((c) => c.who === "owner" && c.pictures?.length === 1));
});
