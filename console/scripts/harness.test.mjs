import assert from "node:assert/strict";
import { test } from "node:test";
import { startJourney } from "./harness.mjs";

test("a cleanup error is reported and still shuts down the browser and Engine", async (t) => {
  const { browser, engine, cleanup } = await startJourney(t);
  const failure = new Error("failed to finish a page request");
  cleanup.defer(() => { throw failure; });

  await assert.rejects(cleanup.disposeAsync(), (error) => error === failure);
  assert.equal(browser.isConnected(), false);
  await assert.rejects(fetch(engine.base + "/api/health"), (error) => error.cause?.code === "ECONNREFUSED");
});
