import type { Scene } from "./draw";
import type { LineLayout, Rail } from "./line-layout";
import type { Point } from "./mark";

export function treadOffset(elapsedMs: number, pitch: number, motion: boolean) {
  return motion ? ((elapsedMs % 4800) / 4800) * pitch : 0;
}

const paths: Record<string, readonly string[]> = {
  "up-next/build": ["up-next", "build"],
  "build/question": ["build", "question"],
  "question/build": ["question", "build"],
  "build/checks": ["build", "checks"],
  "checks/build": ["checks", "build"],
  "checks/approval": ["checks", "exit", "approval"],
  "approval/done": ["approval", "exit", "done"],
  "checks/done": ["checks", "exit", "done"],
};

export function journey(from: string, to: string, continuous: boolean) {
  return continuous ? (paths[from + "/" + to] ?? null) : null;
}

export function railPoint({ cx, cy, rx, ry }: Rail, degrees: number, offset = 0): Point {
  const a = (degrees * Math.PI) / 180;
  return [cx + (rx + offset) * Math.cos(a), cy + (ry + 0.48 * offset) * Math.sin(a)];
}

export function measure(points: Point[]) {
  const distances = [0];
  for (let i = 1; i < points.length; i++) {
    const [x, y] = points[i];
    const [px, py] = points[i - 1];
    distances.push(distances[i - 1] + Math.hypot(x - px, y - py));
  }
  return distances;
}

export function sampleRoute(points: Point[], elapsedMs: number, distances = measure(points)): Point {
  const u = Math.min(1, Math.max(0, elapsedMs / 1000));
  const length = distances[distances.length - 1];
  if (!length || u === 1) return points[points.length - 1];
  if (u === 0) return points[0];
  const distance = u * u * (3 - 2 * u) * length;
  let i = 1;
  while (distances[i] < distance) i++;
  const f = (distance - distances[i - 1]) / (distances[i] - distances[i - 1]);
  const [x, y] = points[i - 1];
  return [x + (points[i][0] - x) * f, y + (points[i][1] - y) * f];
}

export const INTAKE_MS = 460;
// The rail clock starts at touchdown. A new package lifts out of the dock just before that.
export type Trip = { started: number; points: Point[]; distances: number[]; origin?: Point };

export function sampleTrip({ started, origin, points, distances }: Trip, now: number): Point {
  const elapsed = now - started;
  if (!origin || elapsed >= 0) return sampleRoute(points, elapsed, distances);
  const t = Math.max(0, 1 + elapsed / INTAKE_MS);
  const u = t * t * (3 - 2 * t);
  const [x, y] = origin;
  const [tx, ty] = points[0];
  const lift = 22 * 4 * t * (1 - t);
  return [x + (tx - x) * u, y + (ty - y) * u - lift];
}

function route(rail: Rail, start: Point, end: Point, stops: readonly string[]) {
  // Unwrap at the gap in front of the oval. A Checks → Build repair must retrace the far rail.
  const angle = ([x, y]: Point) => {
    const a = (Math.atan2((y - rail.cy) / rail.ry, (x - rail.cx) / rail.rx) * 180) / Math.PI;
    return a < 110 ? a + 360 : a;
  };
  const points = [start];
  const junction = (station: string, p: Point) =>
    station === "approval" ? 362 : station === "question" ? 230 : angle(p);
  const from = junction(stops[0], start);
  const to = junction(stops[stops.length - 1], end);
  const steps = Math.max(1, Math.ceil(Math.abs(to - from) / 2));
  for (let i = 0; i <= steps; i++) points.push(railPoint(rail, from + ((to - from) * i) / steps));
  points.push(end);
  return points;
}

const foot = ({ x, y }: { x: number; y: number }): Point => [x, y];

function destinations({ pieces, spill = [], anchors }: LineLayout) {
  // Small queued packages leave the belt at their station before joining the feeder.
  return [...pieces, ...spill.map((piece) => ({ ...piece, via: anchors[piece.station] }))];
}

/** A receipt may open a different line. Live arrivals need two snapshots of the same view. */
export function updateJourneys(previous: Scene | undefined, scene: Scene, trips: Map<number, Trip>, now: number) {
  const next = new Map<number, Trip>();
  if (
    !scene.line ||
    !previous ||
    !scene.fresh ||
    !previous.fresh ||
    scene.hidden ||
    previous.hidden ||
    !scene.motion ||
    !previous.motion
  )
    return next;
  const { rail } = scene.line;
  const sameView = scene.scope === previous.scope;
  const continuous = sameView && scene.width === previous.width && scene.height === previous.height;
  const before = new Map(previous.line ? destinations(previous.line).map((p) => [p.id, p]) : []);
  const priorIds = sameView && previous.mode === "project" ? previous.ticketIds : undefined;
  for (const piece of destinations(scene.line)) {
    const { id, station } = piece;
    const old = before.get(id);
    const trip = continuous ? trips.get(id) : undefined;
    if (trip && old?.station === station && old.x === piece.x && old.y === piece.y) {
      next.set(id, trip);
      continue;
    }

    const received = scene.arrival === id && previous.arrival !== id;
    const added = priorIds && !priorIds.has(id) && scene.ticketIds?.has(id);
    const entering = !trip && (received || added) && !(scene.handoff && scene.arrival === id);
    const end = foot("via" in piece ? piece.via : piece);
    let points: Point[];
    let started = now;
    let origin: Point | undefined;
    if (entering || (trip?.origin && now < trip.started)) {
      // A worker can pick up a ticket mid-lift. Change the route beyond intake without restarting it.
      origin = trip?.origin ?? [rail.cx, scene.height - 14];
      started = trip?.started ?? now + INTAKE_MS;
      points = route(rail, railPoint(rail, 112), end, ["up-next", station]);
    } else {
      if (!old || !continuous) continue;
      const stops = journey(old.station, station, true);
      if (!stops) continue;
      const start = trip ? sampleTrip(trip, now) : foot(old);
      points = route(rail, start, end, stops);
    }
    if ("via" in piece) points.push(foot(piece));
    next.set(id, { started, origin, points, distances: measure(points) });
  }
  return next;
}
