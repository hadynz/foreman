import assert from "node:assert/strict";
import { test } from "node:test";
import { populatedPages, slots, windowOf } from "../src/bench/projection.ts";
test("IDs stay put through reordering, deletion, and overflow", () => {
  assert.deepEqual(slots([7, 8, 9], [9, 7, 8, 12]), [7, 8, 9, 12]);
  assert.deepEqual(slots([7, 8, 9], [9, 7, 12]), [7, 12, 9]);
  assert.deepEqual(slots([7, 8, 9], [9, 7]), [7, null, 9]);
  const ids = Array.from({ length: 11 }, (_, i) => i + 1);
  assert.deepEqual(windowOf(ids, 1, 10), [11]);
  assert.deepEqual(windowOf(ids, 1, 6), [7, 8, 9, 10, 11]);
  assert.deepEqual(slots([], [1, 1, 2]), [1, 2]);
});
import { centres, conveyor, ticketCapacity, ticketSlot } from "../src/bench/layout.ts";
test("a desktop station has more room than the main line even for a small queue", () => {
  const baseline = conveyor(960, 440, 6);
  assert.ok(baseline.rx > 269 && baseline.ry > 114);
  for (const count of [1, 2, 3]) {
    const ring = conveyor(960, 440, count);
    assert.equal(ring.rx, baseline.rx);
    assert.equal(ring.ry, baseline.ry);
  }
  assert.ok(conveyor(335, 304, 2).rx < baseline.rx);
});

test("every resting conveyor station has a reachable target and room for its label", () => {
  for (const width of [264, 288, 335, 336, 343, 560, 599, 600, 700, 960]) {
    for (let count = 2; count <= ticketCapacity(width); count++) {
      const track = conveyor(width, count === 2 ? 248 : count <= 6 ? 304 : 314, count);
      const points = Array.from({ length: count }, (_, i) => ticketSlot(track, i));
      for (const [i, p] of points.entries()) {
        assert.ok(p.x >= p.labelWidth / 2 && p.x <= width - p.labelWidth / 2);
        for (const q of points.slice(i + 1)) {
          assert.ok(Math.abs(p.x - q.x) >= 46 || Math.abs(p.y - q.y) >= 48, width + "px, " + count + " items");
        }
      }
    }
  }
});
test("ten platforms and six pieces have reachable centres", () => {
  for (const width of [288, 343, 712, 1100]) {
    for (const count of [0, 1, 2, 6, 10]) {
      const pts = centres(width, count, count === 6);
      assert.equal(pts.length, count);
      for (const [i, p] of pts.entries()) {
        assert.ok(p.x >= 22 && p.x <= width - 22);
        for (const q of pts.slice(i + 1)) assert.ok(Math.abs(p.x - q.x) >= 44 || Math.abs(p.y - q.y) >= 44);
      }
    }
  }
});
import { deadlines } from "../src/bench/attention.ts";
test("one clock, two deadlines, no early fold", () => {
  assert.deepEqual(deadlines(11999, true, false), { close: false, fold: false });
  assert.deepEqual(deadlines(12000, true, false), { close: true, fold: false });
  assert.deepEqual(deadlines(29999, false, false), { close: false, fold: false });
  assert.deepEqual(deadlines(30000, false, false), { close: false, fold: true });
  assert.deepEqual(deadlines(65000, true, true), { close: false, fold: false });
});
import { usage } from "../src/bench/usage.ts";
test("cached input, pending, missing, partial and real zero", () => {
  const cost = { turns: 2, turns_without_usage: 0, input_tokens: 15200, output_tokens: 3200, cached_tokens: 7900 };
  assert.equal(usage(cost, false), "18.4k tokens");
  assert.equal(usage({ ...cost, turns_without_usage: 1 }, true), "18.4k tokens · partial");
  assert.equal(usage({ ...cost, turns_without_usage: 2 }, true), "Usage pending");
  assert.equal(usage({ ...cost, turns_without_usage: 2 }, false), "Usage unavailable");
  assert.equal(usage({ ...cost, input_tokens: 0, output_tokens: 0, cached_tokens: 0 }, false), "0 tokens");
  assert.equal(usage(undefined, false), null);
});
import { shipRequest, titleFor, validWords } from "../src/lib/creation.ts";
test("ticket text, destination and explicit start", () => {
  const form = {
    title: "Maps",
    wanted: "Maps. Include islands.",
    done_when: "",
    project_id: 4,
    repo_id: 7,
    approval: false,
    priority: true,
    prototype_first: true,
    pick: null,
    difficulty: null,
    routing_agent: null,
  };
  assert.equal(titleFor(form.wanted), "Maps");
  assert.equal(validWords({ ...form, title: " " }), false);
  assert.equal(validWords({ ...form, wanted: "x".repeat(20001) }), false);
  assert.equal(validWords({ ...form, done_when: "x".repeat(20000) }), true);
  assert.equal(shipRequest(form, false, false).prototype_first, false);
  assert.equal(shipRequest(form, true, true).start, true);
  assert.equal(shipRequest(form, false, true).wanted, form.wanted);
});

test("a vacated middle page can be skipped in either direction", () => {
  const original = Array.from({ length: 13 }, (_, i) => i + 1);
  const remaining = slots(original, [1, 2, 3, 4, 5, 6, 13]);
  assert.deepEqual(populatedPages(remaining, 6), [0, 2]);
  assert.deepEqual(populatedPages([], 6), [0]);
});

import { matching, projectLine, stationOf, stationPage, stableLine } from "../src/bench/line.ts";
test("each ticket has one station, independent of activity and attention", () => {
  const states = ["draft", "ready", "working", "needs_owner", "checks", "approval", "done", "closed", "shelved"];
  assert.deepEqual(states.map(stationOf), [
    "up-next",
    "up-next",
    "build",
    "question",
    "checks",
    "approval",
    "done",
    null,
    null,
  ]);
  const rows = states.map((state, id) => ({ id, state, kind: "ship", project_id: 1 }));
  rows.push(
    rows[2],
    { ...rows[2], id: 11, kind: "idea" },
    { ...rows[2], id: 12, project_id: null },
    { ...rows[4], id: 13, check_activity: "running" },
    { ...rows[4], id: 14, check_activity: "queued" },
  );
  const line = (fresh) => projectLine(rows, new Set([2, 3]), new Set([2]), fresh);
  const groups = line(true);
  assert.equal([...groups.values()].flat().length, 9);
  assert.equal(groups.get("build")[0].active, true, "a non-blocking choice keeps the live session");
  assert.equal(groups.get("build")[0].need, true);
  assert.deepEqual(
    groups.get("checks").map((p) => p.active),
    [false, true, false],
  );
  assert.equal(
    [...line(false).values()].flat().some((p) => p.active),
    false,
  );
  const first = stableLine(new Map(), groups);
  assert.equal(first.get("checks")[0].row.id, 13);
  const next = stableLine(first, projectLine([...rows].reverse(), new Set(), new Set(), true));
  assert.deepEqual(
    next.get("checks").map((p) => p.row.id),
    [13, 4, 14],
  );
});

test("station search precedes paging and follows the selected identity on resize", () => {
  const rows = Array.from({ length: 30 }, (_, i) => ({
    id: i + 1,
    key: "T-" + (i + 1),
    title: "Offline maps",
    project: i === 29 ? "Atlas" : "Grove",
  }));
  assert.deepEqual(
    matching(rows, " ATLAS ").map((t) => t.id),
    [30],
  );
  assert.equal(matching(rows, "t-30")[0].id, 30);
  assert.equal(matching(rows, "offline").length, 30);
  assert.deepEqual(stationPage(rows, 0, 6, 30).visible, [25, 26, 27, 28, 29, 30]);
  assert.deepEqual(stationPage(rows, 100, 12).visible, [25, 26, 27, 28, 29, 30]);
  assert.equal(stationPage([], 1, 6).page, 0);
});

test("a vacancy survives until new work fills it, even across separate updates", () => {
  const rows = [1, 2, 3, 4].map((id) => ({ id, state: "checks", project_id: 1, kind: "ship" }));
  const snap = (prev, ids) =>
    stableLine(
      prev,
      projectLine(
        rows.filter((row) => ids.includes(row.id)),
        new Set(),
        new Set(),
        true,
      ),
    );
  const first = snap(new Map(), [1, 2, 3]);
  const second = snap(first, [1, 3]);
  const third = snap(second, [1, 3, 4]);
  assert.deepEqual(
    third.get("checks").map((p) => p.row.id),
    [1, 4, 3],
  );
  assert.equal(second.get("checks")[1].slot, 2);
});
