import assert from "node:assert/strict";
import { existsSync } from "node:fs";
import { test } from "node:test";
import { startEngine, startJourney } from "./harness.mjs";

test("stop waits for the Engine even when the shell exits and the Engine ignores SIGTERM", async (t) => {
  // Keep a real shell in front of the server. Redirect its output so closed pipes alone cannot mean it stopped.
  const command = `node -e '
    process.on("SIGTERM", () => {});
    require("node:http").createServer((req, res) => {
      res.end(JSON.stringify({ pid: process.pid, dir: process.env.FACTORY_DATA }));
    }).listen(Number(process.env.FACTORY_PORT), "127.0.0.1");
  ' >/dev/null 2>&1 & wait`;
  const previous = process.env.FACTORY_ENGINE_CMD;
  process.env.FACTORY_ENGINE_CMD = command;
  t.after(() => {
    if (previous === undefined) delete process.env.FACTORY_ENGINE_CMD;
    else process.env.FACTORY_ENGINE_CMD = previous;
  });
  const engine = await startEngine({ FACTORY_DEV: "1" });
  const { pid, dir } = await (await fetch(engine.base + "/api/health")).json();
  try {
    await engine.stop();
    assert.throws(() => process.kill(pid, 0), { code: "ESRCH" }, "Engine still running after stop");
    assert.equal(existsSync(dir), false);
  } finally {
    try { process.kill(pid, "SIGKILL"); } catch (error) {
      if (error.code !== "ESRCH") throw error;
    }
  }
});

test("a cleanup error reaches the runner with Chromium already closed", async (t) => {
  let cleanup;
  const { engine, browser } = await startJourney({ after(fn) { cleanup = fn; } }, { FACTORY_DEV: "1" });
  t.after(() => browser.close());
  const stop = engine.stop;
  engine.stop = async () => {
    await stop();
    throw new Error("temporary store removal failed");
  };
  await assert.rejects(cleanup, /temporary store removal failed/);
  assert.equal(browser.isConnected(), false);
});

test("a cleanup error is reported and still shuts down the browser and Engine", async (t) => {
  const { browser, engine, cleanup } = await startJourney(t);
  const failure = new Error("failed to finish a page request");
  cleanup.defer(() => { throw failure; });

  await assert.rejects(cleanup.disposeAsync(), (error) => error === failure);
  assert.equal(browser.isConnected(), false);
  await assert.rejects(fetch(engine.base + "/api/health"), (error) => error.cause?.code === "ECONNREFUSED");
});
