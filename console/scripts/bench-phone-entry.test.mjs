import assert from "node:assert/strict";
import { test } from "node:test";
import { chromium } from "playwright";
import { startEngine } from "./harness.mjs";

async function signedIn(t, viewport, phone) {
  const engine = await startEngine({ FACTORY_DEV: "1" });
  t.after(() => engine.stop());
  const browser = await chromium.launch();
  t.after(() => browser.close());
  const page = await browser.newPage({ viewport, isMobile: phone, hasTouch: phone });
  page.setDefaultTimeout(6000);
  const r = await page.request.post(engine.base + "/api/setup/claim", {
    headers: { "X-Factory-Request": "1" },
    data: { name: "Sam", password: "a long enough password", code: await engine.until("setup code", engine.setupCode) },
  });
  assert.ok(r.ok());
  await page.goto(engine.base + "/");
  return page;
}

// What is on top at the middle of a box: the entry itself, or the page's bar behind it.
const MENU = 'button[aria-haspopup="dialog"][aria-label^="Menu"]';
const coveredBy = (page, selector) => page.evaluate((sel) => {
  const box = document.querySelector(sel).getBoundingClientRect();
  const top = document.elementFromPoint(box.x + box.width / 2, box.y + box.height / 2);
  return !!top?.closest(".bc-entry");
}, selector);

test("on a phone, typing a bench idea takes the whole screen", async (t) => {
  // The height is what a phone leaves over once its keyboard is up.
  const page = await signedIn(t, { width: 390, height: 520 }, true);
  const field = page.locator("#bench-field");
  const entry = page.locator(".bc-entry");
  await field.waitFor();
  assert.equal(await entry.getAttribute("data-focused"), null);
  const menu = page.getByRole("button", { name: /^Menu/ });
  assert.equal(await coveredBy(page, MENU), false);

  await field.tap();
  await page.waitForFunction(() => document.querySelector(".bc-entry")?.dataset.focused !== undefined);
  assert.ok(await coveredBy(page, MENU), "the page's bar is behind the entry");
  const box = await entry.boundingBox();
  assert.deepEqual([box.x, box.y, box.width, box.height], [0, 0, 390, 520]);

  // More text grows nothing: the field keeps its size and scrolls inside itself, and the page does not scroll.
  const before = await field.boundingBox();
  await field.fill("A line of what I want.\n".repeat(60));
  const after = await field.boundingBox();
  assert.equal(after.height, before.height);
  assert.ok(await field.evaluate((el) => el.scrollHeight > el.clientHeight));
  assert.equal(await page.evaluate(() => document.scrollingElement.scrollHeight), 520);

  // Idea, Project and Continue are at the bottom of the field and do not end the typing.
  const modes = page.getByRole("group", { name: "Work context" });
  const go = page.getByRole("button", { name: "Continue" });
  const goBox = await go.boundingBox();
  assert.ok(goBox.y > after.y + after.height - 4, "Continue is under the text");
  assert.ok((await modes.boundingBox()).y > after.y + after.height - 4, "Idea and Project are under the text");
  const idea = page.getByRole("button", { name: "Idea", exact: true });
  if (await idea.count()) {
    await idea.tap();
    assert.notEqual(await entry.getAttribute("data-focused"), null);
  }

  // Close puts the page's bar back and keeps the words.
  await page.getByRole("button", { name: "Close text entry" }).tap();
  await page.waitForFunction(() => document.querySelector(".bc-entry")?.dataset.focused === undefined);
  assert.equal(await coveredBy(page, MENU), false);
  assert.ok((await field.inputValue()).startsWith("A line of what I want."));
  await menu.waitFor();
});

test("on a wide screen, the entry is left as it was", async (t) => {
  const page = await signedIn(t, { width: 1024, height: 700 }, false);
  const field = page.locator("#bench-field");
  await field.click();
  assert.equal(await page.locator(".bc-entry").evaluate((el) => getComputedStyle(el).position), "static");
  assert.equal(await page.getByRole("button", { name: "Close text entry" }).isVisible(), false);
});

// On an iPhone a tapped button takes no focus: the field loses focus to nothing before the tap's click arrives.
const iphoneTaps = () => {
  document.addEventListener("pointerdown", (e) => {
    if (e.target.closest("button") && document.activeElement !== document.body) document.activeElement?.blur();
  }, true);
  document.addEventListener("mousedown", (e) => { if (e.target.closest("button")) e.preventDefault(); }, true);
};

test("on an iPhone, Next and Apply land: each step stays open until its own button is tapped", async (t) => {
  const page = await signedIn(t, { width: 390, height: 520 }, true);
  await page.addInitScript(iphoneTaps);
  const r = await page.request.post(new URL("/api/projects", page.url()).href, {
    headers: { "X-Factory-Request": "1" }, data: { repos: ["kitchen"] },
  });
  assert.ok(r.ok());
  await page.reload();
  const field = page.locator("#bench-field");
  await field.tap();
  await field.fill("Share a shopping list with the household.");
  const bar = page.locator(".bc-entry .bc-sheetbar p");
  assert.equal(await bar.innerText(), "New ticket\nStep 1 of 2 · Describe");

  // The tap blurs the field first. The sheet stays, so Next is still under the finger and the review opens.
  await page.getByRole("button", { name: "Continue" }).tap();
  const review = page.getByRole("group", { name: "New ticket" });
  await review.waitFor();
  assert.equal(await review.locator(".bc-sheetbar p").innerText(), "New ticket\nStep 2 of 2 · Review");
  assert.deepEqual(Object.values(await review.boundingBox()), [0, 0, 390, 520], "the review is a sheet too");
  const start = await page.getByRole("button", { name: "Start" }).boundingBox();
  assert.ok(start.y + start.height <= 520, "Start stays in view");

  // Editing the description: a full sheet, the cursor at the end, and Apply above the keyboard keeps the words.
  await page.getByRole("button", { name: "Edit description" }).tap();
  const box = page.getByRole("textbox", { name: "Description" });
  const words = "Share a shopping list with the household.";
  assert.deepEqual(await box.evaluate((el) => [el.selectionStart, el.selectionEnd]), [words.length, words.length]);
  await box.pressSequentially(" Ticking an item crosses it off for everyone.");
  const apply = await page.getByRole("button", { name: "Apply" }).boundingBox();
  assert.ok(apply.y + apply.height <= 520, "Apply is above the keyboard");
  await page.getByRole("button", { name: "Apply" }).tap();
  await page.getByRole("button", { name: "Edit description" }).waitFor();
  assert.equal(await page.getByRole("button", { name: "Edit description" }).getAttribute("aria-description"),
    words + " Ticking an item crosses it off for everyone.");
  assert.equal(await box.count(), 0);
});

test("on a phone, Idea and Project switch in place and do not open the sheet", async (t) => {
  const page = await signedIn(t, { width: 390, height: 700 }, true);
  await page.request.post(new URL("/api/projects", page.url()).href, {
    headers: { "X-Factory-Request": "1" }, data: { repos: ["kitchen"] },
  });
  await page.reload();
  const field = page.locator("#bench-field");
  const entry = page.locator(".bc-entry");
  await field.waitFor();
  const idea = page.getByRole("button", { name: "Idea", exact: true });
  const project = page.getByRole("button", { name: "Project", exact: true });
  await idea.tap();
  assert.equal(await idea.getAttribute("aria-pressed"), "true");
  assert.equal(await entry.getAttribute("data-focused"), null);
  await project.tap();
  assert.equal(await project.getAttribute("aria-pressed"), "true");
  assert.equal(await entry.getAttribute("data-focused"), null);

  // In the sheet the header, the placeholder and the hint each say something different.
  await field.tap();
  await page.waitForFunction(() => document.querySelector(".bc-entry")?.dataset.focused !== undefined);
  await idea.tap();
  assert.notEqual(await entry.getAttribute("data-focused"), null, "the sheet stays open when switching inside it");
  const said = async () => [
    await page.locator(".bc-label").innerText(),
    await field.getAttribute("placeholder"),
    await page.locator(".bc-hint-line").innerText(),
  ];
  const [label, placeholder, hint] = await said();
  assert.equal(new Set([label.toLowerCase(), placeholder.toLowerCase(), hint.toLowerCase()]).size, 3);
  assert.notEqual(placeholder, "What would you like to explore?");
  await project.tap();
  const [label2, placeholder2] = await said();
  assert.notEqual(label2, label);
  assert.notEqual(placeholder2, placeholder);
});
