import assert from "node:assert/strict";
import test from "node:test";
import { INTAKE_MS, journey, measure, railPoint, sampleRoute, sampleTrip, treadOffset, updateJourneys } from "../src/bench/line-motion.ts";

test("treads move one projected pitch in 4.8 seconds, independently of package selection", () => {
  assert.deepEqual(
    [0, 1200, 2400, 4800].map((ms) => treadOffset(ms, 16, true)),
    [0, 4, 8, 0],
  );
  assert.equal(treadOffset(1200, 16, false), 0);
});

test("only observed changes with a known route move, including reopening and automatic merge", () => {
  for (const [from, to] of [
    ["checks", "checks"],
    ["build", "done"],
    ["done", "up-next"],
    [null, "build"],
  ]) {
    assert.equal(journey(from, to, true), null);
  }
  assert.equal(journey("checks", "build", false), null);
  for (const [from, to] of [
    ["up-next", "build"],
    ["build", "question"],
    ["question", "build"],
    ["build", "checks"],
    ["checks", "build"],
  ])
    assert.deepEqual(journey(from, to, true), [from, to]);
  assert.deepEqual(journey("checks", "approval", true), ["checks", "exit", "approval"]);
  assert.deepEqual(journey("approval", "done", true), ["approval", "exit", "done"]);
  assert.deepEqual(journey("checks", "done", true), ["checks", "exit", "done"]);
});

test("sampling follows projected distance and smoothstep, including repeated points and zero length", () => {
  const path = [
    [1, 1],
    [4, 1],
    [4, 1],
    [4, 6],
  ];
  assert.deepEqual(measure(path), [0, 3, 3, 8]);
  assert.deepEqual(sampleRoute(path, -1), [1, 1]);
  assert.deepEqual(sampleRoute(path, 250), [2.25, 1]);
  assert.deepEqual(sampleRoute(path, 500), [4, 2]);
  assert.deepEqual(sampleRoute(path, 1432), [4, 6]);
  assert.deepEqual(
    sampleRoute(
      [
        [5, 7],
        [5, 7],
      ],
      120,
    ),
    [5, 7],
  );
});

const rail = { cx: 220, cy: 200, rx: 160, ry: 90 };
function scene(station, extra = {}) {
  const angles = { "up-next": 154, build: 230, checks: 319, done: 411 };
  const deg = (angles[station] * Math.PI) / 180;
  const x = rail.cx + rail.rx * Math.cos(deg);
  const y = rail.cy + rail.ry * Math.sin(deg);
  return {
    width: 440,
    height: 400,
    fresh: true,
    motion: true,
    hidden: false,
    scope: "Factory",
    line: { rail, pieces: [{ station, id: 24, x, y, r: 14 }] },
    ...extra,
  };
}
const build = scene("build");
const checks = scene("checks");
const pos = ({ x, y }) => [x, y];

test("first paint, same-phase updates, gaps, aggregate changes and replacement scopes settle immediately", () => {
  for (const before of [
    undefined,
    checks,
    { ...build, hidden: true },
    { ...build, fresh: false },
    { ...build, motion: false },
    { ...build, scope: "Grove" },
    { ...build, width: 560 },
    { ...build, height: 340 },
    { ...build, line: { rail, pieces: [] } },
  ]) {
    assert.equal(updateJourneys(before, checks, new Map(), 0).size, 0);
  }
  const current = updateJourneys(build, checks, new Map(), 0);
  for (const override of [{ hidden: true }, { motion: false }, { fresh: false }, { line: undefined }]) {
    assert.equal(updateJourneys(checks, { ...checks, ...override }, current, 100).size, 0);
  }
});

test("a confirmed ticket enters from the dock and follows the belt even if Build picks it up immediately", () => {
  const intake = { ...scene("up-next"), arrival: 24 };
  const writing = { ...build, mode: "writing", line: undefined, height: 240, scope: "draft" };
  const incoming = updateJourneys(writing, intake, new Map(), 100);
  const trip = incoming.get(24);
  assert.ok(trip);
  assert.deepEqual(trip.points[0], railPoint(rail, 112));
  assert.deepEqual(trip.points.at(-1), pos(intake.line.pieces[0]));
  assert.deepEqual(sampleTrip(trip, 100), [rail.cx, intake.height - 14]);
  assert.deepEqual(sampleTrip(trip, 100 + INTAKE_MS), railPoint(rail, 112));
  const pickedUp = updateJourneys(intake, build, incoming, 300).get(24);
  assert.deepEqual(sampleTrip(pickedUp, 300), sampleTrip(trip, 300));
  assert.deepEqual(sampleTrip(pickedUp, 100 + INTAKE_MS + 1000), pos(build.line.pieces[0]));
  const mid = sampleTrip(pickedUp, 100 + INTAKE_MS + 500);
  assert.ok(mid[0] < rail.cx - 0.8 * rail.rx, "follow the left curve around Foreman");
  for (const change of [{ motion: false }, { hidden: true }, { fresh: false }, { handoff: true }]) {
    assert.equal(updateJourneys(writing, { ...intake, ...change }, new Map(), 100).size, 0);
  }
});

test("only new live IDs enter, never first reads, old hidden drafts or filter and scope changes", () => {
  const prior = { ...build, mode: "project", ticketIds: new Set(), line: undefined, height: 275 };
  const next = { ...build, mode: "project", ticketIds: new Set([24]) };
  const incoming = updateJourneys(prior, next, new Map(), 100);
  assert.ok(incoming.has(24));
  const receipt = { ...next, arrival: 24 };
  assert.equal(updateJourneys(next, receipt, incoming, 350).get(24), incoming.get(24));
  assert.equal(updateJourneys(receipt, receipt, new Map(), 5000).size, 0);
  for (const before of [
    undefined,
    { ...prior, ticketIds: next.ticketIds },
    { ...prior, scope: "other" },
    { ...prior, hidden: true },
    { ...prior, fresh: false },
    { ...prior, motion: false },
  ]) {
    assert.equal(updateJourneys(before, next, new Map(), 0).size, 0);
  }
});

test("a new ticket in a busy queue follows the rail before joining the feeder", () => {
  const prior = { ...build, mode: "project", line: { rail, pieces: [] }, ticketIds: new Set() };
  const queue = { ...build.line.pieces[0], x: 130, y: 50, stack: false };
  const line = { rail, pieces: [], spill: [queue], anchors: { build: build.line.pieces[0] } };
  const next = { ...prior, line, ticketIds: new Set([24]) };
  const trip = updateJourneys(prior, next, new Map(), 0).get(24);
  assert.ok(trip);
  assert.deepEqual(trip.points.at(-2), pos(line.anchors.build));
  assert.deepEqual(trip.points.at(-1), pos(queue));
});

test("a repair retraces the open arc and rapid retargeting continues from the drawn position", () => {
  const initial = updateJourneys(build, checks, new Map(), 100);
  const trip = initial.get(24);
  assert.deepEqual(sampleRoute(trip.points, 0), pos(build.line.pieces[0]));
  assert.deepEqual(sampleRoute(trip.points, 1000), pos(checks.line.pieces[0]));
  const middle = sampleRoute(trip.points, 500);
  assert.ok(middle[1] < 112, "the package stays on the back rail");
  const unchanged = updateJourneys(checks, { ...checks, target: 24 }, initial, 500);
  assert.equal(unchanged.get(24).started, 100);
  const interrupted = updateJourneys(checks, build, unchanged, 600).get(24);
  assert.deepEqual(sampleRoute(interrupted.points, 0), middle);
  assert.ok(sampleRoute(interrupted.points, 300)[0] < middle[0]);
  const reverse = updateJourneys(checks, build, new Map(), 0).get(24);
  assert.ok(sampleRoute(reverse.points, 500)[1] < 112);
});

test("a question uses the Build junction even when the departing package is at the end of the gantry", () => {
  const at = (station, [x, y]) => scene(station, { line: { rail, pieces: [{ id: 24, station, x, y }] } });
  const source = at("build", railPoint(rail, 251));
  const siding = at("question", [35, 82]);
  const branch = updateJourneys(source, siding, new Map(), 0).get(24);
  const returning = updateJourneys(siding, source, new Map(), 0).get(24);
  assert.deepEqual(branch.points.at(-2), railPoint(rail, 230));
  assert.deepEqual(returning.points[1], railPoint(rail, 230));
});

// Exercise the real Canvas and RAF driver without a service, live sessions or timing sleeps.
test("one shared scanner, stationary packages, aligned travelling targets and no background RAF", async (t) => {
  const { build: bundle } = await import("vite");
  const { chromium } = await import("playwright");
  const [compiled] = await bundle({
    configFile: false,
    logLevel: "silent",
    build: {
      write: false,
      lib: { entry: new URL("../src/bench/draw.ts", import.meta.url).pathname, name: "draw", formats: ["iife"] },
    },
  });
  const browser = await chromium.launch();
  t.after(() => browser.close());
  const page = await browser.newPage();
  await page.addScriptTag({ content: compiled.output[0].code });
  const results = await page.evaluate(
    ({ build, checks }) => {
      const canvas = document.createElement("canvas");
      const c = canvas.getContext("2d");
      let now = 0,
        frame,
        planes = 0,
        path = [],
        treads = [],
        moves = [];
      performance.now = () => now;
      window.requestAnimationFrame = (fn) => {
        frame = fn;
        return 1;
      };
      window.cancelAnimationFrame = () => {
        frame = undefined;
      };
      const observe = (name, log) => {
        const native = c[name].bind(c);
        c[name] = (...args) => {
          log(...args);
          return native(...args);
        };
      };
      observe("clearRect", () => {
        planes = 0;
        treads = [];
      });
      observe("createLinearGradient", () => planes++);
      observe("beginPath", () => (path = []));
      observe("moveTo", (x, y) => path.push([x, y]));
      observe("stroke", () => {
        if (path.length > 20) treads = path;
      });
      let mark;
      const app = draw.mountScene(canvas, (x, y) => (mark = [Math.round(x), Math.round(y)]));
      const input = (snapshot, active = true) => {
        const piece = snapshot.line.pieces[0];
        const { x, y, id, station } = piece;
        return {
          ...snapshot,
          awake: true,
          typing: false,
          mode: "project",
          target: null,
          moveTarget: (...args) => moves.push(args),
          line: {
            ...snapshot.line,
            spill: [],
            labels: [],
            anchors: {
              question: { x: 35, y: 82 },
              approval: { x: 410, y: 191 },
            },
          },
          activity: { [station]: active ? 15 : 0 },
          items: [
            {
              id,
              x,
              y,
              color: "#80ecd2",
              need: false,
              parts: [
                {
                  id,
                  kind: "ship",
                  state: station === "build" ? "working" : "checks",
                  need: false,
                  active,
                  station,
                },
              ],
            },
          ],
        };
      };
      const tick = (ms) => {
        now = ms;
        frame(ms);
      };
      app.update(input(checks));
      const initial = treads,
        scanning = planes;
      tick(2400);
      const half = treads;
      tick(4800);
      const full = treads,
        stationary = moves.length;
      app.update(input(checks, false));
      tick(4900);
      const queued = planes;
      app.update(input(build));
      tick(5400);
      const midpoint = moves.at(-1);
      tick(5900);
      const end = moves.at(-1);
      app.update({ ...input(checks), hidden: true });
      const paused = frame === undefined;
      app.update({ ...input(checks), motion: false, fresh: false });
      const reduced = frame === undefined,
        stale = planes;
      // The short layout reserves just 76 × 72px of clear space for the unfolded mark.
      const compact = { ...input(checks, false), width: 1040, height: 300, motion: false };
      const rail = { cx: 520, cy: 150, rx: 240, ry: 96 };
      const excess = () => {
        const strip = c.getImageData(mark[0] - 38, mark[1] - 52, 76, 16).data;
        return strip.filter((alpha, i) => i % 4 === 3 && alpha > 90).length;
      };
      app.update({ ...compact, line: { ...compact.line, rail } });
      const lineOverflow = excess();
      app.update({ ...compact, line: undefined, belt: { ...rail, count: 2, small: false, dense: false } });
      const ringOverflow = excess();
      // Moving a station target must repaint the package in the same layout pass.
      const ring = { ...compact, line: undefined, motion: true, belt: { ...rail, count: 3, small: false, dense: false } };
      app.update(ring);
      const resting = canvas.toDataURL();
      app.update({ ...ring, items: [{ ...ring.items[0], x: 520, y: 246 }] });
      const turned = resting !== canvas.toDataURL();
      const done = { ...input(checks, false), items: [{ ...ring.items[0], x: 320, y: 270 }] };
      done.line.pieces = [{ id: 24, station: "done", x: 320, y: 270, r: 17, stack: [9, 24] }];
      done.items[0].parts[0].station = "done";
      done.items[0].parts[0].state = "done";
      done.spillParts = new Map([[9, { ...done.items[0].parts[0], id: 9, color: "#a1d9ff" }]]);
      app.update(input(checks));
      moves = [];
      app.update(done);
      tick(6400);
      const stackMoves = moves.length;
      app.destroy();
      return {
        initial,
        half,
        full,
        scanning,
        queued,
        stationary,
        midpoint,
        end,
        paused,
        reduced,
        stale,
        lineOverflow,
        ringOverflow,
        turned,
        stackMoves,
      };
    },
    { build, checks },
  );
  assert.equal(results.scanning, 1);
  assert.equal(results.queued, 0);
  assert.equal(results.stale, 0);
  assert.ok(results.initial.length > 20);
  assert.notDeepEqual(results.initial, results.half);
  assert.deepEqual(results.initial, results.full);
  assert.equal(results.stationary, 0);
  assert.ok(results.midpoint[2] < 112);
  assert.deepEqual(results.end, [24, ...pos(build.line.pieces[0])]);
  assert.equal(results.paused, true);
  assert.equal(results.reduced, true);
  assert.equal(results.lineOverflow, 0);
  assert.equal(results.ringOverflow, 0);
  assert.ok(results.turned);
  assert.equal(results.stackMoves, 0, "an arriving package leaves the stack button in place");
});
