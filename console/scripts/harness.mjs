// What every journey needs: a real Engine of its own, and a place to save screenshots.
//
//   FACTORY_ENGINE_CMD  the command that starts the Engine, run in ../engine (default: uv run python -m factory)
//   FACTORY_SHOTS       a folder to save a screenshot of each page in (default: none are saved)
import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { once } from "node:events";
import { existsSync } from "node:fs";
import { mkdir, mkdtemp, rm } from "node:fs/promises";
import { createServer } from "node:net";
import { after } from "node:test";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";
import { setTimeout as delay } from "node:timers/promises";
import { chromium } from "playwright";

const consoleDir = fileURLToPath(new URL("..", import.meta.url));
const engineDir = join(consoleDir, "..", "engine");
const dist = join(consoleDir, "dist");
const shots = process.env.FACTORY_SHOTS;

/** Whether screenshots are being saved, for a journey that would open more pages only to take them. */
export const savingShots = Boolean(shots);

/** Save a screenshot of the page under this name, if a folder was given. `options` are Playwright's. */
export async function shot(page, name, options = {}) {
  if (!shots) return;
  await mkdir(shots, { recursive: true });
  await page.screenshot({ path: join(shots, `${name}.png`), ...options });
}

async function freePort() {
  const server = createServer().listen(0, "127.0.0.1");
  await once(server, "listening");
  const { port } = server.address();
  server.close();
  await once(server, "close");
  return port;
}

/** Stop the page's requests before stopping the Engine. Node skips later after hooks if one fails,
    so register one stack that runs every cleanup in reverse order and still reports errors. */
export async function startJourney(t, env = {}) {
  const cleanup = new AsyncDisposableStack();
  t.after(() => cleanup.disposeAsync());
  const engine = await startEngine(env);
  cleanup.defer(() => engine.stop());
  const browser = await chromium.launch();
  cleanup.defer(() => browser.close());
  return { engine, browser, cleanup };
}

// Starting an Engine takes about a second and a half, most of it Python loading its modules, and a file's journeys
// run one after another. So each Engine handed out starts the next one, which then starts while that journey runs.
// Every journey still gets an Engine and a data folder of its own, started by the same command, that nothing else
// has used. A spare goes only to a journey asking for the same command and environment; any other is stopped. The
// file's last spare is stopped once its journeys are done, and a spare that failed to start fails the journey
// that takes it, with the same error it would have met starting its own.
let spare = null; // { key, engine: a promise of what startEngine answers, stop }
const discarded = new Set(); // spares being stopped, waited for before the file ends

function engineKey(env) {
  return JSON.stringify({ ...process.env, ...env });
}

function discardSpare() {
  if (!spare) return;
  const stopping = spare.stop().finally(() => discarded.delete(stopping));
  stopping.catch(() => {}); // reported by the hook below
  discarded.add(stopping);
  spare = null;
}

after(async () => {
  discardSpare();
  await Promise.all([...discarded]);
});

/** Start an Engine on a free port with an empty data folder, serving the built Console. `env` is added to its
    environment (FACTORY_DEV: "1" for development mode). The answer has:
      base        the Console's address
      until       wait for something to become true, giving up with the Engine's output if it does not
      setupCode   the newest setup code the Engine printed
      stop        stop the Engine and remove its data folder; call it when the journey ends, pass or fail */
export async function startEngine(env = {}) {
  assert.ok(existsSync(join(dist, "index.html")), "The Console is not built. Run `pnpm build` first.");
  const key = engineKey(env);
  let next;
  if (spare?.key === key) {
    next = spare;
    spare = null;
  } else {
    discardSpare();
    next = launchEngine(key, env);
  }
  spare = launchEngine(key, env);
  return next.engine;
}

function launchEngine(key, env) {
  let stopEngine = null;
  let cancelled = false;
  const engine = bootEngine(env, (stop) => {
    stopEngine = stop;
    return cancelled;
  });
  engine.catch(() => {}); // a spare nobody takes may fail unwatched; one that is taken fails its journey
  function stop() {
    cancelled = true;
    // Stopped before its process was there: its start stops it, and this waits for that.
    return stopEngine ? stopEngine() : engine.then(() => stopEngine(), () => stopEngine?.());
  }
  return { key, engine, stop };
}

async function bootEngine(env, started) {
  const dataDir = await mkdtemp(join(tmpdir(), "factory-journey-"));
  const port = await freePort();
  const base = `http://127.0.0.1:${port}`;
  let output = "";
  const engine = spawn(process.env.FACTORY_ENGINE_CMD || "exec uv run python -m factory", {
    cwd: engineDir, shell: true, detached: true, stdio: ["ignore", "pipe", "pipe"],
    env: { ...process.env, FACTORY_DATA: dataDir, FACTORY_PORT: String(port), FACTORY_HOST: "127.0.0.1", FACTORY_STATIC: dist, ...env },
  });
  engine.stdout.on("data", (chunk) => { output += chunk; });
  engine.stderr.on("data", (chunk) => { output += chunk; });

  const gone = () => engine.exitCode !== null || engine.signalCode !== null;

  // A launcher can exit while Python is still writing to SQLite. Signal the whole group
  // even after the launcher exits. Signal 0 checks for remaining processes without killing any.
  function signal(name) {
    try {
      return process.kill(-engine.pid, name);
    } catch (error) {
      if (error.code === "ESRCH") return false;
      throw error;
    }
  }

  async function stopGroup(name) {
    if (!signal(name)) return true;
    const deadline = Date.now() + 5_000;
    while (signal(0)) {
      if (Date.now() >= deadline) return false;
      await delay(25);
    }
    return true;
  }
  const atExit = () => signal("SIGKILL"); // if this process is stopped before `stop` is called
  process.on("exit", atExit);

  let stopping;
  async function stopOnce() {
    if (!(await stopGroup("SIGTERM")) && !(await stopGroup("SIGKILL"))) {
      throw new Error(`The Engine is still running. Kept its data at ${dataDir}.`);
    }
    process.off("exit", atExit);
    await rm(dataDir, { recursive: true, force: true });
  }
  // Once only: a spare can be stopped while it is still starting, and its start then stops it too.
  const stop = () => (stopping ??= stopOnce());
  if (started(stop)) {
    await stop();
    throw new Error("The spare Engine was stopped before it started.");
  }

  async function until(what, check, ms = 30_000) {
    const end = Date.now() + ms;
    for (;;) {
      const got = await check();
      if (got) return got;
      if (gone()) throw new Error(`The Engine stopped (exit ${engine.exitCode}) before ${what}.\n${output}`);
      if (Date.now() > end) throw new Error(`Gave up waiting for ${what}.\n${output}`);
      await new Promise((r) => setTimeout(r, 100));
    }
  }

  const setupCode = () => output.match(/Setup code:\s+(\S+)/g)?.at(-1)?.split(/\s+/).at(-1);

  try {
    await until("the Engine answered /api/health", () => fetch(`${base}/api/health`).then((r) => r.ok, () => false));
  } catch (e) {
    await stop();
    throw e;
  }
  return { base, until, setupCode, stop };
}
