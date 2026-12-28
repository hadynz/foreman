// The stand-in host only reports running, passed and failed. Supply the other check
// outcomes at the ticket boundary, including the same checks in the build details.
import assert from "node:assert/strict";
import { test } from "node:test";
import { chromium } from "playwright";
import { startEngine } from "./harness.mjs";

test("checks, runs, builds and phases distinguish active work from waits and terminal outcomes", async (t) => {
  const engine = await startEngine({ FACTORY_DEV: "1" });
  t.after(() => engine.stop());
  const browser = await chromium.launch();
  t.after(() => browser.close());
  const page = await browser.newPage({ viewport: { width: 375, height: 800 } });
  page.setDefaultTimeout(5000);
  async function post(path, data) {
    const response = await page.request.post(engine.base + path, { headers: { "X-Factory-Request": "1" }, data });
    assert.ok(response.ok(), path);
    return response.json();
  }
  await post("/api/setup/claim", {
    name: "Sam", password: "a long enough password", code: await engine.until("a setup code", engine.setupCode),
  });
  const { projects: [project] } = await post("/api/projects", { repos: ["kitchen"] });
  const { ticket } = await post("/api/tickets", { project_id: project.id, title: "Menu", wanted: "Write the menu.", start: false });
  const at = ticket.created_at;
  const check = (name, conclusion, status = "completed") => ({ name, conclusion, status, url: "" });
  const checks = [
    { ...check("Lint", "success"), url: "https://example.com/lint" },
    check("Tests", "failure"), check("Timeout", "timed_out"), check("Packaging", "cancelled"),
    check("Optional", "skipped"), check("Advisory", "neutral"), check("Later", null, "queued"),
    check("Live", null, "in_progress"), check("Unrecognised", null, "other"),
  ];
  const failed = checks.slice(1, 4);
  const build = { id: 7, kind: "checks", head_commit: "abcdef1", queued_at: at, state: "failed",
    failed: failed.map(({ name, conclusion, url }) => ({ name, conclusion, url })),
    seconds: 20, ticket_title: ticket.title, ticket_key: ticket.key };
  ticket.builds = [build];
  ticket.change = { title: "New menu", branch: "menu", body: "", checks };
  ticket.after_merge = { state: "failed", commit: "abcdef1", merged_at: at, summary: "Tests failed.",
    failed, runs: checks.slice(0, 6) };
  const path = "/tickets/" + ticket.id;
  await page.route("**/api" + path, (route) => route.fulfill({ json: { ticket } }));
  await page.route("**/api/builds/7", (route) => route.fulfill({ json: { build } }));
  const list = (name) => page.getByRole("list", { name, exact: true });
  async function marks(name, expected) {
    if (name === "Phases" || name === "Builds") {
      await page.locator("summary").getByText(name, { exact: true }).click();
    }
    await list(name).waitFor();
    const rows = list(name).getByRole("listitem");
    assert.equal(await rows.count(), expected.length, name);
    assert.deepEqual(await rows.evaluateAll((items) => items.map((row) =>
      row.querySelector('[role="img"]')?.getAttribute("aria-label"))), expected, name);
  }
  async function visit(...states) {
    ticket.state = states.at(-1);
    ticket.phases = states.map((state) => ({ state, at, by: "Sam",
      check_outcome: state === "checks" && build.ended_at ? "failed" : undefined }));
    await page.goto(engine.base + path);
  }
  await visit("ready", "working", "checks");
  const ended = ["Completed", "Failed", "Failed", "Cancelled", "Skipped", "Skipped"];
  await marks("Checks", [...ended, "Waiting", "Running", "Unknown"]);
  await marks("Phases", ["Completed", "Completed", "Running"]);
  assert.equal(await list("Checks").getByRole("link", { name: "Lint" }).getAttribute("href"), checks[0].url);
  await list("Checks").getByText("Queued", { exact: true }).waitFor();
  const animations = () => list("Checks").evaluate((el) => el.getAnimations({ subtree: true }).length);
  assert.equal(await animations(), 1);
  await page.emulateMedia({ reducedMotion: "reduce" });
  assert.equal(await animations(), 0);
  await marks("What failed after the merge", ended.slice(1, 4));
  await page.getByText("Everything that ran (6)").click();
  await marks("Everything that ran after the merge", ended);
  await marks("Builds", ["Failed"]);
  await list("Builds").getByRole("button", { name: "Checks" }).click();
  await marks("Failed checks", ended.slice(1, 4));
  await list("Failed checks").getByText("timed out", { exact: true }).waitFor();
  const record = { ...ticket.after_merge, id: 1, ticket_id: ticket.id, ticket_key: ticket.key,
    ticket_title: ticket.title, ticket_kind: "ship", project: project.name, repo: "kitchen" };
  await page.route("**/api/after-merge?*", (route) => route.fulfill({
    json: { records: [record], next_before: null, problems: [] },
  }));
  await page.goto(engine.base + "/after-merge");
  await marks("What failed after the merge of " + ticket.key, ended.slice(1, 4));

  ticket.change.checks = [];
  await visit("working", "checks");
  const waiting = page.getByText("Waiting for checks to be reported.");
  await waiting.getByRole("img", { name: "Waiting" }).waitFor();
  ticket.change.checks = [checks[6]];
  await visit("working", "checks");
  await marks("Phases", ["Completed", "Waiting"]);
  await visit("working", "checks", "approval");
  await marks("Phases", ["Completed", "Completed", "Waiting"]);
  build.ended_at = at;
  await visit("working", "checks", "working");
  await marks("Phases", ["Completed", "Failed", "Waiting"]);
  const job = { ...build, id: 8, key: "J-8", kind: "job", command: "make test | tail", state: "failed",
    machine: "mac", exit_code: 65, diagnostics: "export-attachments", diagnostics_exit_code: 0,
    log: "test failed", gets: ["attachments"], waited_seconds: 0 };
  const retry = { ...job, id: 9, key: "J-9", state: "done", exit_code: 0, diagnostics_exit_code: 9 };
  await page.route("**/api/builds/8", (route) => route.fulfill({ json: { build: job } }));
  ticket.builds = [retry, job];
  await page.reload();
  await marks("Builds", ["Completed", "Failed"]);
  await list("Builds").getByText("Diagnostics exited 9").waitFor();
  await list("Builds").getByRole("button", { name: job.command }).last().click();
  const details = page.getByRole("dialog");
  await details.getByText("65", { exact: true }).waitFor();
  await details.getByText("Diagnostics exited 0", { exact: true }).waitFor();
  await details.getByText(job.diagnostics, { exact: true }).waitFor();
  ticket.builds = []; // Machines off. The core phase keeps its outcome.
  assert.equal(ticket.phases[1].check_outcome, "failed");
  await page.reload();
  await marks("Phases", ["Completed", "Failed", "Waiting"]);
  const session = { id: 8, state: "working", agent: "fake", turns: [], started_at: at };
  ticket.sessions = [session];
  await page.route("**/api/sessions/8/events?*", (route) => route.fulfill({
    json: { state: session.state, events: [], turns: [] },
  }));
  await visit("working");
  await marks("Phases", ["Running"]);
  session.build_wait_since = at;
  await visit("working");
  await marks("Phases", ["Waiting"]);
  session.state = "failed";
  session.ended_at = at;
  await visit("working", "needs_owner");
  await marks("Phases", ["Failed", "Waiting"]);
  ticket.sessions = [];
  await visit("working", "closed");
  await marks("Phases", ["Cancelled", "Cancelled"]);
  ticket.after_merge = { ...ticket.after_merge, state: "gave_up", failed: [], runs: [checks[7]] };
  await visit("done");
  await marks("Phases", ["Completed"]);
  await page.getByText("Everything that ran (1)").click();
  await marks("Everything that ran after the merge", ["Unknown"]);
  await list("Everything that ran after the merge").getByText("Last seen running").waitFor();
});
