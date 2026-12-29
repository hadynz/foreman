// Build a copy so this can run alongside the browser journeys against the ordinary dist/.
import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { cpSync, mkdtempSync, readFileSync, readdirSync, rmSync, symlinkSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { test } from "node:test";
import { chromium } from "playwright";

const root = join(import.meta.dirname, "..");

function buildWithout(t, removed) {
  const cwd = mkdtempSync(join(tmpdir(), "factory-console-"));
  t.after(() => rmSync(cwd, { recursive: true, force: true }));
  symlinkSync(join(root, "node_modules"), join(cwd, "node_modules"), "dir");
  for (const name of ["index.html", "package.json", "public", "src", "tsconfig.json", "vite.config.ts"]) {
    cpSync(join(root, name), join(cwd, name), {
      recursive: true,
      filter: (path) => !removed.some((module) => path === join(root, "src/modules", module)),
    });
  }
  for (const [tool, ...args] of [["tsc", "--noEmit"], ["vite", "build"]]) {
    execFileSync(join(cwd, "node_modules/.bin", tool), args, { cwd });
  }
  const assets = join(cwd, "dist/assets");
  const bundle = readdirSync(assets).filter((name) => name.endsWith(".js"))
    .map((name) => readFileSync(join(assets, name), "utf8")).join("\n");
  return { dist: join(cwd, "dist"), bundle };
}

test("removing Run review drops its UI and leaves other built-ins in the Console", (t) => {
  const { bundle } = buildWithout(t, ["reviews"]);
  assert.ok(!bundle.includes("Run one now"));
  assert.ok(bundle.includes("Add a machine"));
});

test("the Console builds with no optional UI directories", async (t) => {
  const { dist, bundle } = buildWithout(t, ["reviews", "ideas", "machines", "web_push", "browser"]);
  assert.ok(bundle.includes("New ticket"));
  // Even when the Engine has all five, a reduced Console must not offer their pages or issue their reads.
  const browser = await chromium.launch();
  t.after(() => browser.close());
  const page = await browser.newPage();
  page.setDefaultTimeout(5000);
  const modules = { reviews: true, ideas: true, machines: true, web_push: true, browser: true };
  const answers = {
    "/api/setup": { claimed: true }, "/api/me": { owner: { name: "Sam" } },
    "/api/meta": { modules, version: "1.0" }, "/api/readiness": { ready: true, items: [] },
    "/api/overview": { needs_you: [], working: [], suggested: [] }, "/api/tickets": { tickets: [] },
    "/api/notifications": { notifications: [], unread: 0 }, "/api/sessions": { sessions: [] },
    "/api/activity": { day: "2026-12-20", items: [
      { kind: "job", text: "Past job", at: "2026-12-20T10:30:00Z", time: "23:30", zone: "NZDT (+13:00)", link: "/builds?id=7" },
      { kind: "phase", text: "Past ticket", at: "2026-12-20T11:30:00Z", time: "00:30", zone: "NZDT (+13:00)", link: "/tickets/3" },
    ] },
    "/api/projects": { projects: [] }, "/api/accounts": { accounts: [] }, "/api/connections": { connections: [] },
  };
  const reads = [];
  await page.route("**/*", (route) => {
    const { pathname } = new URL(route.request().url());
    if (pathname.startsWith("/api/")) {
      if (/^\/api\/(machines|reviews|builds|ideas-repository|push)\b/.test(pathname)) reads.push(pathname);
      return answers[pathname] ? route.fulfill({ json: answers[pathname] }) : route.abort();
    }
    return route.fulfill({ path: join(dist, pathname.startsWith("/assets/") ? pathname : "index.html") });
  });
  await page.goto("http://localhost/");
  const bench = page.getByRole("region", {name:"Bench",exact:true});
  await bench.getByRole("textbox", {name:"Describe your work"}).waitFor();
  await page.getByRole("button", { name: "Activity & reports" }).click();
  await page.getByRole("link", { name: "Routing report" }).waitFor();
  assert.equal(await page.getByRole("link", { name: /Ideas|Run review|Builds/ }).count(), 0);
  await page.getByRole("button", { name: "New", exact: true }).click();
  await page.getByRole("menuitem", { name: "New ticket" }).waitFor();
  assert.equal(await page.getByRole("menuitem", { name: "Ideation" }).count(), 0);
  await page.keyboard.press("Escape");
  assert.equal(await bench.getByRole("button",{name:/^(Ideas?|Ideation)$/}).count(),0);
  assert.equal(await bench.getByText(/prototype first/i).count(),0);
  await page.getByRole("link", { name: "By stage", exact: true }).click();
  await page.getByRole("heading", { name: "Needs you" }).waitFor();
  await page.getByRole("link", { name: "Settings", exact: true }).click();
  const setup = page.getByRole("navigation", { name: "Settings" });
  await setup.getByRole("link", { name: "Projects" }).waitFor();
  assert.equal(await setup.getByRole("link", { name: /Ideas|Machines|Notifications/ }).count(), 0);
  await page.goto("http://localhost/activity");
  await page.getByText("Past job").waitFor();
  assert.equal(await page.locator('a[href="/builds?id=7"]').count(), 0);
  assert.equal(await page.locator('a[href="/tickets/3"]').count(), 1);
  for (const path of ["/reviews", "/ideas/new", "/builds"]) {
    await page.goto("http://localhost" + path);
    await page.getByText("There is no page at this address.").waitFor();
  }
  assert.deepEqual(reads, []);
  for (const label of ["Run one now", "New idea", "Add a machine", "Tell me on this device", "Evidence browser", "factory-prototype", "The agent shows a prototype"]) {
    assert.ok(!bundle.includes(label), label);
  }
});
