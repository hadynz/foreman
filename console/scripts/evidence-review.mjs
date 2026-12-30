// Driven by engine/tests/test_evidence_journey.py with FACTORY_SHOTS set.
// The only stand-ins here are the three-book site and the Console's static file server.
import assert from "node:assert/strict";
import { readFile, rm } from "node:fs/promises";
import { join } from "node:path";
import { chromium } from "playwright";

const [stage, base, id, output] = process.argv.slice(2);
const phone = { width: 390, height: 844 };
const desktop = { width: 1280, height: 900 };
const browser = await chromium.launch();

async function capture(root, request) {
  const { width, height, steps } = request;
  const viewport = { width, height };
  const page = await browser.newPage({ viewport, deviceScaleFactor: request.scale, isMobile: request.mobile,
    recordVideo: steps ? { dir: root, size: viewport } : undefined });
  await page.route("http://reading.test/**", route => {
    const path = new URL(route.request().url()).pathname;
    assert.match(path, /^\/(v[12]\/)?index\.html$/);
    return route.fulfill({ path: join(root, path === "/index.html" ? "." : ".git", path) });
  });
  if (!steps) {
    await page.goto(request.address);
    process.stdout.write(await page.screenshot());
    return;
  }
  const titles = () => page.locator("strong").allTextContents();
  let before;
  for (const [verb, arg] of steps) {
    if (verb === "open") {
      await page.goto(arg);
      before = await titles();
    } else if (verb === "click") {
      await Promise.all([page.waitForEvent("load"), page.locator(arg).click()]);
    } else {
      assert.equal(verb, "wait");
      await page.waitForTimeout(Number(arg) * 1000); // recorded dwell time
    }
  }
  assert.equal(before.length, 3);
  assert.deepEqual(await titles(), before);
  await page.close();
  const path = await page.video().path();
  process.stdout.write(await readFile(path));
  await rm(path);
}

async function review(size, viewport) {
  const filming = size === "phone" && stage === "review";
  const page = await browser.newPage({ viewport, hasTouch: size === "phone", isMobile: size === "phone",
    recordVideo: filming ? { dir: output, size: viewport } : undefined });
  page.setDefaultTimeout(8000);
  const pause = (ms = 1100) => filming ? page.waitForTimeout(ms) : Promise.resolve();
  const shot = name => page.screenshot({ path: join(output, size + "-" + name + ".png") });
  const tab = name => page.getByRole("tab", { name });
  const button = name => page.getByRole("button", { name });
  const rows = page.getByRole("table", { name: "Criteria" }).locator("tbody tr");
  const viewer = page.getByRole("dialog");
  const history = page.locator("#earlier-evidence");
  const summary = page.getByRole("complementary", { name: "Evidence review" });
  const settle = async label => {
    await page.waitForFunction(prefix => document.activeElement?.getAttribute("aria-label")?.startsWith(prefix), label);
    assert.equal(await tab("Criteria 3").getAttribute("aria-selected"), "true");
  };
  const login = await page.request.post(base + "/api/sign-in", { headers: { "X-Factory-Request": "1" },
    data: { name: "Sam", password: "a long enough password" } });
  assert.ok(login.ok());
  await page.route(base + "/assets/*", route => route.fulfill({ path: join("dist", new URL(route.request().url()).pathname) }));
  await page.route(base + "/tickets/" + id, route => route.fulfill({ path: "dist/index.html" }));
  try {
    await page.goto(base + "/tickets/" + id);
    await rows.nth(2).waitFor();
    assert.equal(await rows.count(), 3);
    if (stage === "stale") {
      await summary.getByText(/Evidence from another revision/).waitFor();
      await rows.first().getByText("Unassessed").waitFor();
      await shot("stale");
      return;
    }
    await tab("Evidence 6").waitFor();
    await tab("Checks 3").waitFor();
    await rows.last().getByText("Unverified").waitFor();
    await shot("criteria");
    await pause(1800);
    const location = () => page.evaluate(() => [scrollY, document.querySelector("[data-page-scroll]").scrollTop]);
    const origin = await location();
    await button(/^Compare ·/).click();
    const divider = viewer.getByRole("slider");
    assert.equal(await divider.getAttribute("aria-valuenow"), "50");
    const { x, y, width, height } = await divider.boundingBox();
    await pause();
    await page.mouse.move(x + width / 2, y + height / 3);
    await page.mouse.down();
    for (const fraction of [0.96, 0.23]) {
      await page.mouse.move(x + width * fraction, y + height / 3, { steps: 22 });
      await pause(450);
    }
    await page.mouse.up();
    assert.ok(Number(await divider.getAttribute("aria-valuenow")) < 25);
    await shot("compare");
    await button("Design vs Built").click();
    await viewer.getByText(/Snapshot predates adjustments/).waitFor();
    await divider.press("End");
    await pause();
    await divider.press("Home");
    await pause();
    await page.goBack();
    await settle("Compare ·");
    assert.deepEqual(await location(), origin);
    await button(/^Recording ·/).click();
    await viewer.getByText(/Only test setup changed/).waitFor();
    await viewer.locator("video").evaluate(async video => {
      await video.play();
      await new Promise(resolve => video.addEventListener("ended", resolve, { once: true }));
    });
    await button("Close the viewer").click();
    await settle("Recording ·");
    await button(/^Output ·/).click();
    await viewer.locator("pre").getByText(/A Quiet Sky/).waitFor();
    assert.equal((await viewer.locator("pre").innerText()).trim(), "The Paper Sea\nOrchard Lane\nA Quiet Sky");
    await pause(1500);
    await button("Close the viewer").click();
    await settle("Output ·");
    await summary.getByText("Keep titles readable with large text").click();
    await page.waitForFunction(() => document.activeElement?.hasAttribute("data-criterion"));
    assert.ok(await rows.last().evaluate(el => el === document.activeElement));
    await pause();
    await tab("Evidence").click();
    await page.getByText("4 active · 2 earlier").waitFor();
    await page.getByRole("tabpanel").getByText("Progress: Percentages").waitFor();
    assert.equal(await history.evaluate(el => el.open), false);
    await page.getByRole("tabpanel").getByRole("img", { name: /Original design/ }).evaluate(img => img.decode());
    await page.locator("#ticket-review").evaluate(el => el.scrollIntoView({ block: "start" }));
    await shot("evidence");
    await pause(1600);
    await history.locator("summary").scrollIntoViewIfNeeded();
    await pause();
    await history.locator("summary").click();
    await history.getByText(/Earlier design/).waitFor();
    assert.equal(await history.locator("details").count(), 0);
    await history.scrollIntoViewIfNeeded();
    await pause(1300);
    await tab("Checks").click();
    await page.getByRole("table", { name: "Checks", exact: true }).getByText("Layout").waitFor();
    await page.locator("#ticket-review").evaluate(el => el.scrollIntoView({ block: "start" }));
    await shot("checks");
    await pause(1600);
    if (!filming) return;
    await button("Approve and merge").click();
    await viewer.getByText(/Revision /).waitFor();
    await pause(1400);
    await viewer.getByRole("button", { name: "Approve and merge" }).click();
    await button(/^Follow up$/).click();
    await page.getByRole("menuitem", { name: /Reopen this ticket/ }).click();
    await page.getByLabel("Say what to change").fill("Try large text on a device.");
    await pause();
    await button("Reopen ticket").click();
    await page.getByText("No change open in this round.").waitFor();
    await tab("Criteria").click();
    await rows.first().getByText("Unassessed").waitFor();
    assert.equal(await rows.getByText("Unassessed").count(), 3);
    await pause(1600);
    await button("Earlier evidence").click();
    await history.getByText(/Earlier design/).waitFor();
    await history.locator("summary").scrollIntoViewIfNeeded();
    await pause(1800);
  } catch (error) {
    await shot("failure");
    throw error;
  } finally {
    await page.close();
    if (filming) {
      await page.video().saveAs(join(output, "phone-review.webm"));
      await page.video().delete();
    }
  }
}

try {
  if (stage === "capture") await capture(base, JSON.parse(id));
  else {
    assert.match(base, /^http:\/\/127\.0\.0\.1:\d+$/);
    await review("desktop", desktop);
    await review("phone", phone);
  }
} finally {
  await browser.close();
}
