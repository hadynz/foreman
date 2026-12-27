import assert from "node:assert/strict";
import { test } from "node:test";
import { stations } from "../src/bench/line.ts";
import { density, layoutLine, pointAt } from "../src/bench/line-layout.ts";

function queues(...counts) {
  let id = 0;
  return new Map(
    stations.map((station, i) => [
      station,
      Array.from({ length: counts[i] ?? 0 }, () => ({ station, row: { id: ++id } })),
    ]),
  );
}

test("queue density starts at the station's own count", () => {
  assert.deepEqual(
    [0, 1, 2, 3, 4, 8, 9, 15, 16, 30].map((n) => density(n, false)),
    ["empty", "pieces", "pieces", "pieces", "lane", "lane", "lanes", "lanes", "stack", "stack"],
  );
  assert.equal(density(8, true), "lane");
  assert.equal(density(9, true), "stack");
});

test("the line has a fixed open arc, two sidings and a stable desktop footprint", () => {
  const { rail, anchors } = layoutLine(1100, 480, queues(4, 3, 2, 4, 2, 1));
  const quiet = layoutLine(1100, 480, queues(1, 1));
  assert.deepEqual(quiet.rail, rail);
  assert.deepEqual(quiet.anchors, anchors);
  assert.ok(layoutLine(335, 390, queues(1)).rail.rx < layoutLine(335, 390, queues(4)).rail.rx);
  assert.deepEqual(anchors["up-next"], pointAt(rail, 154));
  assert.deepEqual(anchors.build, pointAt(rail, 230));
  assert.deepEqual(anchors.checks, pointAt(rail, 319));
  assert.deepEqual(anchors.done, pointAt(rail, 411));
  assert.ok(anchors.question.x < anchors.build.x && anchors.question.y < rail.cy);
  assert.ok(anchors.approval.x > pointAt(rail, 362).x);
  assert.deepEqual(layoutLine(1100, 480, queues(0, 0, 0, 30)).anchors, anchors);
});

test("a lone draft arriving after a full ready queue still opens directly", () => {
  const work = queues(9);
  work.get("up-next").at(-1).row.state = "draft";
  const { pieces, spill } = layoutLine(960, 440, work);
  assert.ok(pieces.some((p) => p.id === 9 && !p.stack));
  assert.ok(spill.every((p) => p.id !== 9));
});

test("drafts and completions each occupy one stack, leaving ready packages on the line", () => {
  for (const width of [264, 390, 704, 960]) {
    for (const n of [2, 3, 12, 300]) {
      const work = queues(n + 1, 0, 0, 0, 0, n);
      const waiting = work.get("up-next");
      waiting.forEach((p, i) => (p.row.state = i === 1 ? "ready" : "draft"));
      const { pieces, labels, spill } = layoutLine(width, 390, work);
      assert.equal(pieces.length, 3);
      assert.equal(spill.length, 0);
      assert.ok(labels.every((l) => l.overflow === 0));
      assert.equal(pieces.find((p) => !p.stack).id, 2);
      for (const station of ["up-next", "done"]) {
        const stack = pieces.find((p) => p.station === station && p.stack);
        assert.deepEqual(stack.stack, work.get(station).filter((p) => p.row.state !== "ready").map((p) => p.row.id));
      }
    }
  }
});

function verify(width, height, groups) {
  const { rail, pieces, labels, anchors, spill } = layoutLine(width, height, groups);
  const targets = [
    { station: "mark", x: rail.cx, y: rail.cy - 4, width: height < 360 ? 84 : 112, height: height < 360 ? 84 : 108 },
    ...labels.map((label) => ({ ...label, height: 44 })),
    ...stations
      .filter((s) => !groups.get(s).length)
      .map((station) => ({ station, x: anchors[station].x, y: anchors[station].y - 10, width: 44, height: 44 })),
    ...pieces.map((p) => ({ ...p, y: p.y - 10, width: 44, height: 44 })),
  ];
  for (const [i, a] of targets.entries()) {
    assert.ok(a.width >= 44 && a.x >= a.width / 2 && a.x <= width - a.width / 2, JSON.stringify(a));
    assert.ok(a.y >= a.height / 2 && a.y <= height - a.height / 2, JSON.stringify(a));
    for (const b of targets.slice(i + 1)) {
      assert.ok(
        Math.abs(a.x - b.x) >= (a.width + b.width) / 2 || Math.abs(a.y - b.y) >= (a.height + b.height) / 2,
        width + " × " + height + " " + JSON.stringify([a, b]),
      );
    }
  }
  assert.equal(new Set([...pieces, ...spill].map((p) => p.id)).size, pieces.length + spill.length);
  for (const [station, members] of groups) {
    const shown = pieces.filter((p) => p.station === station);
    const overflow = labels.find((l) => l.station === station)?.overflow ?? 0;
    const ids = shown.flatMap((p) => p.stack ?? [p.id]);
    assert.equal(ids.length + overflow, members.length, station);
    assert.deepEqual(
      ids,
      members.slice(0, ids.length).map((p) => p.row.id),
    );
    if (members.length) assert.ok(shown.length >= 1, station + " needs an individual representative at " + width);
    for (const p of spill.filter((p) => p.station === station)) {
      assert.ok(members.slice(shown.length).some((m) => m.row.id === p.id));
      assert.ok(p.x >= p.r && p.x <= width - p.r && p.y >= 2 * p.r && p.y <= height - p.r);
    }
  }
}

test("the mark, all six station labels and individual targets stay clear at every density", () => {
  for (const width of [264, 288, 335, 390, 475, 510, 560, 704, 1100]) {
    for (const height of [300, 320, 359, 360, 390, 480]) {
      verify(width, height, queues());
      verify(width, height, queues(4, 3, 2, 4, 2, 1));
      for (const n of [1, 2, 3, 4, 8, 9, 15, 16, 30]) {
        verify(width, height, queues(...stations.map(() => n)));
        for (const focus of stations) verify(width, height, queues(...stations.map((s) => (s === focus ? n : 0))));
      }
    }
  }
});

test("small queues stay individually selectable where space permits", () => {
  for (const width of [650, 704, 1100]) {
    const busy = layoutLine(width, 440, queues(4, 3, 2, 4, 2, 1));
    assert.equal(busy.pieces.length, 16);
  }
  for (const width of [264, 335, 390, 560, 704]) {
    assert.equal(layoutLine(width, 390, queues(2)).pieces.length, 2);
    assert.equal(layoutLine(width, 390, queues(0, 0, 0, 2)).pieces.length, 2);
  }
});

test("a growing checks queue has a feeder, then several lanes, then a bounded stack", () => {
  const checks = (n, width = 704) => layoutLine(width, 440, queues(0, 0, 0, n));
  const lane = checks(8),
    yard = checks(15),
    stack = checks(300);
  assert.ok(lane.spill.length > 0 && lane.spill.every((p) => !p.stack));
  assert.ok(yard.spill.length > lane.spill.length && yard.spill.every((p) => !p.stack));
  assert.equal(yard.pieces.length + yard.spill.length, 15);
  assert.ok(stack.spill.length > 0 && stack.spill.length <= 4 && stack.spill.every((p) => p.stack));
  for (const layout of [lane, yard, stack, checks(15, 650), checks(30, 650)]) {
    assert.ok(layout.spill.every((p) => p.y < layout.rail.cy - layout.rail.ry));
  }
  assert.deepEqual(stack.pieces, checks(30).pieces);
  assert.equal(stack.spill.at(-1).id, 300, "the latest arrival lands on the top of a bounded stack");
  assert.ok(layoutLine(335, 390, queues(0, 0, 0, 9)).spill.some((p) => p.stack));
});

test("every crowded station has a visible local queue clear of other controls", () => {
  for (const width of [264, 288, 335, 390, 510, 560, 704, 1100]) {
    for (const n of [15, 30]) {
      const { anchors, pieces, labels, spill } = layoutLine(width, 390, queues(...stations.map(() => n)));
      for (const station of stations) {
        if (station === "done") {
          assert.equal(pieces.find((p) => p.station === station).stack.length, n);
          continue;
        }
        const layers = spill.filter((p) => p.station === station);
        assert.ok(layers.length && (n <= 15 || layers.length <= 4), station + " at " + width);
        const a = anchors[station];
        for (const p of layers) {
          assert.ok(Math.hypot(a.x - p.x, a.y - p.y) < 220);
          for (const b of [...labels, ...pieces.map((t) => ({ ...t, y: t.y - 10, width: 44 }))]) {
            assert.ok(Math.abs(b.x - p.x) >= b.width / 2 + p.r || Math.abs(b.y - (p.y - p.r / 2)) >= 22 + 1.5 * p.r);
          }
        }
      }
    }
  }
});

test("the third package stays put when the middle package leaves", () => {
  const groups = queues(2, 0, 0, 3);
  const checks = groups.get("checks");
  checks.forEach((p, slot) => (p.slot = slot));
  const position = () => layoutLine(900, 430, groups).pieces.find((p) => p.id === 5);
  const before = position();
  checks.splice(1, 1);
  assert.deepEqual(position(), before);
});
