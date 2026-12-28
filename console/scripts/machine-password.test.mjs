// The browser should never collect the machine password on HTTP or mix it into saved settings.
import assert from "node:assert/strict";
import { randomUUID } from "node:crypto";
import { join } from "node:path";
import { test } from "node:test";
import { chromium } from "playwright";

test("password entry follows fingerprint confirmation, clears on refusal and retries from Diagnostics", async (t) => {
  const browser = await chromium.launch();
  t.after(() => browser.close());
  const page = await browser.newPage({ viewport: { width: 390, height: 844 } });
  page.setDefaultTimeout(5000);
  const button = (name) => page.getByRole("button", { name, exact: true });
  const password = page.getByLabel("Machine password", { exact: true });
  const machine = {
    id: 7, name: "studio", os: "windows", host: "studio", port: 22, user: "builder", kind: "ssh",
    offers: [], projects: [], running: [], waiting: 0, jobs_at_once: 1, notes: "", ok: false,
    host_key_fingerprints: [], checks: [], desktop: { supported: true, ok: null }, message: "Connection failed",
  };
  const answers = {
    "/api/setup": { claimed: true }, "/api/me": { owner: { name: "Example" } },
    "/api/meta": { modules: { machines: true } }, "/api/projects": { projects: [] },
    "/api/machines": { machines: [machine], kinds: ["ssh"], systems: ["windows"] },
    "/api/machines/key": { windows_setup: { snippet: "Sample setup", manual: [] } },
    "/api/machines/7/fingerprint": { ...machine, fingerprint: "ED25519 SHA256:sample", challenge: "sample" },
    "/api/machines/7/confirm": { confirmation: "verified" },
    "/api/machines/7/check": { machine: { ...machine, ok: true } },
  };
  let attempts = 0;
  const sent = [];
  await page.route("**/*", async (route) => {
    const { pathname } = new URL(route.request().url());
    if (!pathname.startsWith("/api/")) {
      const asset = pathname.startsWith("/assets/") ? pathname : "index.html";
      return route.fulfill({ path: join(import.meta.dirname, "../dist", asset) });
    }
    if (route.request().method() === "POST") {
      const data = route.request().postDataJSON() || {};
      sent.push([pathname.split("/").at(-1), Object.hasOwn(data, "password")]);
      if (pathname.endsWith("/install-key")) {
        if (++attempts === 1) {
          return route.fulfill({ status: 400, json: { error: { code: "password_refused", message: "Sign-in refused." } } });
        }
        return route.fulfill({ json: { ok: true } });
      }
    }
    return answers[pathname] ? route.fulfill({ json: answers[pathname] }) : route.abort();
  });

  await page.goto("http://localhost/setup/machines");
  await button("Add a machine").click();
  const dialog = page.getByRole("dialog");
  await dialog.getByText(/Password setup needs HTTPS/).waitFor();
  await dialog.getByText("Sample setup").waitFor();
  assert.equal(await page.locator('input[type="password"]').count(), 0);
  await page.goto("https://localhost/setup/machines");
  await button("Use a password once").click();
  await dialog.getByText("ED25519 SHA256:sample").waitFor();
  assert.equal(await password.count(), 0);
  assert.ok(await button("Continue").isDisabled());
  await dialog.getByRole("checkbox").check();
  await button("Continue").click();
  await password.fill(randomUUID());
  await button("Add key and check").click();
  await dialog.getByText("Sign-in refused.").waitFor();
  assert.equal(await password.inputValue(), "");
  await password.fill(randomUUID());
  await button("Try again").click();
  await dialog.getByText("The factory signed in with its key.").waitFor();
  assert.deepEqual(sent.filter(([name]) => ["fingerprint", "confirm", "install-key", "check"].includes(name)), [
    ["fingerprint", false], ["confirm", false], ["install-key", true], ["install-key", true], ["check", false],
  ]);
});
