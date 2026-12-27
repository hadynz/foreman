import type { Piece, Station } from "./line";

type Point = { x: number; y: number };
type Box = Point & { width: number; height: number };
type Package = Point & { station: Station; id: number; r: number };
type Label = Point & { station: Station; width: number; overflow: number };
export type Rail = { cx: number; cy: number; rx: number; ry: number };
export type LineLayout = {
  rail: Rail;
  anchors: Record<Station, Point>;
  labels: Label[];
  pieces: (Package & { stack?: number[] })[];
  spill: (Package & { stack: boolean })[];
};

export function pointAt(r: Rail, degrees: number) {
  const a = (degrees * Math.PI) / 180;
  return { x: r.cx + r.rx * Math.cos(a), y: r.cy + r.ry * Math.sin(a) };
}

export function density(n: number, small: boolean) {
  if (!n) return "empty";
  if (n <= 3) return "pieces";
  if (n <= 8) return "lane";
  return small || n > 15 ? "stack" : "lanes";
}

const { min, max, abs } = Math;
// Anchor, earliest and latest angle for each stretch of the open rail.
const arc = {
  "up-next": [154, 115, 185],
  build: [230, 207, 266],
  checks: [319, 282, 346],
  done: [411, 382, 431],
} as const;

// Stay within this station's stretch of rail. Try each side of the anchor in turn.
function* neighbours(rail: Rail, station: Station, p: Point) {
  if (station === "question" || station === "approval") {
    for (const dx of [-48, 48]) yield { x: p.x + dx, y: p.y + dx * (station === "question" ? 0.04 : -0.24) };
    return;
  }
  const [angle, start, end] = arc[station];
  for (let d = 1; d <= max(angle - start, end - angle); d++) {
    if (angle - d >= start) yield pointAt(rail, angle - d);
    if (angle + d <= end) yield pointAt(rail, angle + d);
  }
}

/** The Stage uses labelled rows below 264px and guarantees at least 300px of drawing height. */
export function layoutLine(width: number, height: number, groups: ReadonlyMap<Station, Piece[]>): LineLayout {
  const short = height < 360;
  const small = width < 510 || short;
  const quiet = width < 510 && [...groups.values()].reduce((n, members) => n + members.length, 0) < 4;
  // Compress the rail vertically on short stages, leaving space for the tool above Build
  // and a full label beneath Done. The mark also shrinks at the same height breakpoint.
  const cx = width / 2,
    cy = height * 0.54 - max(0, 360 - height) * 0.12;
  const rx = min(width * (quiet ? 0.335 : 0.35), 269);
  const ry = min(quiet ? 110 : 114, (quiet ? 98 : 100) + (height - 300) * 0.35);
  const rail = { cx, cy, rx, ry };
  const inset = max(25, cx - rx - (small ? 21 : 34));
  const anchors = {
    "up-next": pointAt(rail, arc["up-next"][0]),
    build: pointAt(rail, arc.build[0]),
    question: { x: inset, y: cy - (small ? 64 : ry + 2) },
    checks: pointAt(rail, arc.checks[0]),
    approval: { x: width - inset, y: cy + (small ? -20 : ry * 0.04) },
    done: pointAt(rail, arc.done[0]),
  };
  const labels: Label[] = [];
  const pieces: LineLayout["pieces"] = [];
  const spill: LineLayout["spill"] = [];
  const occupied: Box[] = [{ x: cx, y: cy - 4, width: short ? 84 : 112, height: short ? 84 : 108 }];
  const fits = (b: Box) =>
    b.x >= b.width / 2 &&
    b.x <= width - b.width / 2 &&
    b.y >= b.height / 2 &&
    b.y <= height - b.height / 2 &&
    occupied.every((a) => abs(a.x - b.x) >= (a.width + b.width) / 2 || abs(a.y - b.y) >= (a.height + b.height) / 2);

  function label(station: Station, x: number, y: number, w: number) {
    x = min(width - w / 2 - 2, max(w / 2 + 2, x));
    labels.push({ station, x, y, width: w, overflow: groups.get(station)?.length ?? 0 });
    occupied.push({ x, y, width: w, height: 44 });
  }
  const siding = min(102, cx - 60);
  const top = max(23, cy - ry * 0.8 - 77);
  label("up-next", cx - rx * 0.8, min(height - 23, cy + ry + (short ? 28 : 20)), small ? 90 : 108);
  label("build", small ? anchors.build.x : max(anchors.build.x, inset + 111, 164), top, small ? 90 : 110);
  label("question", inset, anchors.question.y + (small ? 43 : -56), siding);
  label("checks", anchors.checks.x, top, small ? 124 : 146);
  label("approval", width - inset, anchors.approval.y + (small ? 41 : 51), siding);
  label("done", cx + rx * 0.6, min(height - 23, cy + ry + 31), small ? 82 : 100);

  // Reserve each anchor before measuring neighbouring slots. A real vacancy
  // stays available until the next arrival, unless a smaller viewport needs it.
  const target = (p: Point) => ({ x: p.x, y: p.y - 10, width: 44, height: 44 });
  const positions = new Map<Station, Point[]>();
  for (const { station } of labels) {
    const p = anchors[station];
    const box = target(p);
    const free = fits(box);
    positions.set(station, free ? [p] : []);
    if (free) occupied.push(box);
  }
  // A parked pile takes one slot. Keep ready work and its overflow independent of drafts.
  const queuesByStation = new Map(groups);
  for (const label of labels) {
    const { station } = label;
    let members = groups.get(station)!;
    if (!members.length) continue;
    const parked =
      station === "done" ? members : station === "up-next" ? members.filter((p) => p.row.state === "draft") : [];
    let stack: number[] | undefined;
    if (parked.length) {
      if (parked.length > 1) stack = parked.map((p) => p.row.id);
      const ready = station === "done" ? [] : members.filter((p) => p.row.state !== "draft");
      members = [parked.at(-1)!, ...ready].map((p, slot) => ({ ...p, slot }));
      queuesByStation.set(station, members);
      label.overflow = members.length;
    }
    const capacity = width >= 650 && (station === "up-next" || station === "checks") ? 4 : 3;
    const points = positions.get(station)!;
    const wanted = min(capacity, (members.at(-1)?.slot ?? members.length - 1) + 1);
    for (const p of neighbours(rail, station, anchors[station])) {
      if (points.length >= wanted) break;
      const box = target(p);
      if (!fits(box)) continue;
      points.push(p);
      occupied.push(box);
    }
    const visible = members.slice(0, points.length);
    const fitsSlots = (visible.at(-1)?.slot ?? 0) < points.length;
    visible.forEach(({ row, slot }, i) => {
      const p = points[fitsSlots ? (slot ?? i) : i];
      pieces.push({ ...p, station, id: row.id, r: small ? 13 : 17, stack: i === 0 ? stack : undefined });
    });
    label.overflow -= visible.length;
  }

  // Reserve a compact stack for every crowded station before trying larger feeders.
  // The label owns these IDs, so no miniature ever needs its own tiny control.
  const queues = labels
    .filter((l) => l.overflow)
    .map((l) => {
      const placeQueue = (gap: number) =>
        feeder(anchors[l.station], l, queuesByStation.get(l.station)!, rail, small, gap, fits);
      const stack = placeQueue(0);
      if (stack) occupied.push(stack.box);
      return { label: l, placeQueue, stack };
    });
  for (const { label, placeQueue, stack } of queues) {
    const mode = density(queuesByStation.get(label.station)!.length, small);
    if (mode === "stack") {
      if (stack) spill.push(...stack.spill);
      continue;
    }
    if (stack) occupied.splice(occupied.indexOf(stack.box), 1);
    const queue = placeQueue(18) ?? placeQueue(15) ?? placeQueue(12) ?? stack;
    if (queue) {
      occupied.push(queue.box);
      spill.push(...queue.spill);
    }
  }
  return { rail, anchors, pieces, labels, spill };
}

function feeder(
  base: Point,
  label: Label,
  members: Piece[],
  rail: Rail,
  small: boolean,
  gap: number,
  fits: (b: Box) => boolean,
) {
  const { station, overflow } = label;
  const { cx, cy, ry } = rail;
  const side = base.x < cx ? -1 : 1;
  const stack = gap === 0;
  const count = stack ? min(4, overflow) : overflow;
  const rows = density(members.length, small) === "lanes" ? Math.ceil(Math.sqrt(count * 0.64)) : 1;
  const cols = Math.ceil(count / rows);
  const r = stack ? (small ? 8 : 10) : gap * 0.54;
  const offsets = Array.from({ length: count }, (_, i) => {
    const row = i % rows,
      col = Math.floor(i / rows);
    return {
      x: stack ? 0 : side * (col - row - (cols - rows) / 2) * gap,
      y: stack ? -i * r * 0.65 : -(col + row) * gap * 0.47,
    };
  });
  const height = 3 * r - min(...offsets.map((p) => p.y));
  const width = 2 * r + (cols + rows - 2) * gap;
  const dx = side * (width / 2 + 24);
  const dy = height / 2 + 24;
  const options = [
    [dx, 0],
    [-dx, 0],
    [0, -dy],
    [0, dy],
    [dx, -dy],
    [-dx, -dy],
    [dx, dy],
    [-dx, dy],
    [dx, -dy / 2],
    [-dx, -dy / 2],
    [dx / 3, -dy],
    [-dx / 3, -dy],
  ];
  const candidates = options.map(([x, y]) => ({ x: base.x + x, y: base.y - 10 + y }));
  if (station === "checks" || station === "build") {
    const behind = { x: cx + side * max(width / 2 + 2, rail.rx * 0.22), y: cy - ry - height / 2 - 27 };
    if (small || count <= 2) candidates.push(behind);
    else {
      // Try a narrower rear lane before allowing this queue to project into the oval.
      if (gap > 12 && !fits({ ...behind, width, height })) return;
      candidates.unshift(behind);
    }
  }
  const origin = candidates.find((p) => fits({ ...p, width, height }));
  if (!origin) return;
  const spill = offsets.map((p, i) => ({
    // A bounded pile shows its top layers so new arrivals can land on it.
    id: members[members.length - count + i].row.id,
    station,
    stack,
    r,
    x: origin.x + p.x,
    y: origin.y + height / 2 - r + p.y,
  }));
  return { box: { ...origin, width, height }, spill };
}
