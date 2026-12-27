import type { Station } from "./line";
import type { LineLayout } from "./line-layout";
import type { Conveyor } from "./layout";
import { linePainter } from "./line-draw";
import { updateJourneys, type Trip } from "./line-motion";
import { alpha, blend, clamp, ease, followDevice, hot, ice, mascot, mix, off, onAppearance, pen, type Pen, type Point } from "./mark";

export type Part = {
  id: number;
  kind: string;
  state: string;
  need: boolean;
  active: boolean;
  project?: number;
  station?: Station;
  queued?: boolean;
};
type Item = { id: number; x: number; y: number; color: string; need: boolean; parts: Part[] };
export type Cube = (foot: Point, radius: number, height: number, color: string, opacity?: number) => void;
export type Sketch = (input: {
  c: CanvasRenderingContext2D;
  brush: Pen;
  cube: Cube;
  time: number;
  tx: number;
  size: number;
  center: number;
  height: number;
  id: number;
  notes: number;
  noteAge: number;
  age: number;
  at?: Point;
  destination?: Point;
  color: string;
}) => { grip: number; paper: Point; aim: Point | null; travel: number };

export type Scene = {
  width: number;
  height: number;
  motion: boolean;
  hidden: boolean;
  awake: boolean;
  typing: boolean;
  mode: "projects" | "project" | "idea" | "writing";
  target: number | null;
  items: Item[];
  belt?: Conveyor;
  line?: LineLayout;
  highlight?: number;
  scope?: string;
  combined?: boolean;
  aim?: { x: number; y: number };
  activity?: Partial<Record<Station, number>>;
  spillParts?: Map<number, Part & { color: string }>;
  moveTarget?: (id: number, x: number, y: number, travelling?: boolean) => void;
  pointer?: { x: number; y: number };
  /** Only a confirmed creation has an arrival ID. An initial snapshot is already settled. */
  arrival?: number;
  /** Unfiltered snapshot so revealing a draft or changing views cannot create a package. */
  ticketIds?: ReadonlySet<number>;
  noteCount?: number;
  depth?: number;
  handoff?: boolean;
  complete?: boolean;
  color?: string;
  sketch?: Sketch;
  /** The data sources for this snapshot are current and connected. */
  fresh?: boolean;
};

const { sin, min, max, abs, exp, round, hypot } = Math;
export function openness(previous: number, awake: boolean, dt: number, motion: boolean) {
  if (!motion) return Number(awake);
  const step = clamp(dt, 0, 0.05) * 1.42;
  return clamp(previous + (awake ? step : -step));
}

const point = (item: { x: number; y: number }): Point => [item.x, item.y];

export function mountScene(canvas: HTMLCanvasElement, positionMark: (x: number, y: number) => void) {
  let context: CanvasRenderingContext2D | null;
  try {
    context = canvas.getContext("2d");
  } catch {
    return null;
  }
  if (!context) return null;
  const c = context;
  const brush = pen(c);
  const { path, lamp, led, ring, diamond, brackets, drawPart } = brush;
  const production = linePainter(c, brush, cube);
  let trips = new Map<number, Trip>();
  let scene: Scene;
  let frame: number | undefined,
    epoch = 0,
    last = 0,
    density = 1,
    zoom = 1,
    clock = 0,
    time = 1.3,
    open = 0;
  let tx = 0,
    ty = 0,
    listen = 0,
    following = 0,
    drift = 0,
    look = 0,
    ink = 0,
    elevation = 0,
    enteredAt = -10;
  let placedAt = -10,
    noteAt = -10,
    draftAt = -10;
  let sourceSketch: { id: number; notes: number; at?: Point } | undefined;

  function cube(p: Point, r: number, h: number, col: string, k = 1) {
    const b = [
        [0, -0.48],
        [1, 0],
        [0, 0.48],
        [-1, 0],
      ].map(([x, y]) => off(p, r * x, r * y)),
      u = b.map((q) => off(q, 0, -h));
    path(b, col, 0.35 * k, 0.95, true);
    path([b[0], u[0]], col, 0.22 * k);
    path([u[1], u[2], b[2], b[1]], col, 0.89 * k, 1.18, true, alpha(col, 0.115 * k));
    path([u[2], u[3], b[3], b[2]], col, 0.88 * k, 1.18, true, alpha(col, 0.064 * k));
    path(u, col, 0.98 * k, 1.2, true, alpha(col, 0.088 * k));
  }
  function spotlight(origin: Point, end: Point, col: string, s: number) {
    const dx = end[0] - origin[0],
      dy = end[1] - origin[1],
      len = hypot(dx, dy);
    if (len < 4) return;
    const along = (p: Point, d: number) => off(p, (d * dx) / len, (d * dy) / len);
    const across = (p: Point, d: number) => off(p, (-d * dy) / len, (d * dx) / len);
    const start = along(origin, min(len * 0.32, 31 * s));
    for (let i = 0; i < 4; i++) {
      const a = (15 - i * 2) * s,
        b = (32 - i * 4) * s;
      const g = c.createLinearGradient(...start, ...end);
      g.addColorStop(0, alpha(col, 0.12));
      g.addColorStop(0.67, alpha(col, 0.078));
      g.addColorStop(1, alpha(col, 0.034));
      path(
        [across(start, -a), across(start, a), across(end, b), along(end, 10 * s), across(end, -b)],
        col,
        i === 1 ? 0.12 : 0.001,
        1,
        true,
        g,
      );
    }
    lamp(end, 32 * s, col, 0.23, 0.58);
    const final = across(end, 2 * sin(time * 2.4));
    path([start, final], col, 0.45);
    led(blend(start, final, (time * 0.68) % 1), 1.85, col, 0.96);
  }

  function drawBillet(q: Point, s: number, tone: string, dt: number) {
    const speed = scene.motion ? 1 - exp(-dt * 5.8) : 1;
    ink = mix(ink, clamp(scene.depth ?? 0), speed);
    elevation = mix(elevation, scene.complete ? 1 : 0, speed);
    const len = ink * 54;
    const amount = ink,
      gap = 12 + elevation * 9,
      w = 58 * s;
    const sparkle = !scene.motion ? 0 : clamp(1 - (clock - draftAt) / 0.84);
    lamp(q, w * 2, tone, 0.14, 0.42);
    brackets(q, w * 1.43, w * 0.67, tone, 0.54, 0.23);
    c.save();
    c.setLineDash([3, 5]);
    path(diamond(q, w + 9, w * 0.48 + 4), tone, 0.44, 0.9, true);
    c.restore();
    cube(q, w, 3, tone, 0.72);
    const level = 9 + amount * 16 + elevation * 9;
    const roof = off(q, 0, -level - 5 - 1.9 * sin(time * 1.4));
    const base = diamond(q, w, w * 0.48),
      top = diamond(roof, w, w * 0.48);
    for (let i = 0; i < 4; i++) {
      c.setLineDash([2, 4]);
      path([base[i], top[i]], tone, 0.48);
      c.setLineDash([]);
      const t = clamp(len / 22);
      path([base[i], blend(base[i], top[i], t)], tone, 0.82 * t, 1.2);
    }
    const line = [...top, top[0]];
    drawPart(line, 0.16 + clamp(len / 20) * 0.84, tone, 0.95, 1.52);
    if (len > 0)
      for (let i = 0; i < 5; i++) {
        const f = (i + 1) / 6;
        drawPart([blend(top[0], top[3], f), blend(top[1], top[2], f)], clamp((len - i * 8) / 11), tone, 0.39, 1);
      }
    if (elevation > 0.01) cube(off(roof, 0, -gap * elevation * 0.5), w, 2, tone, elevation);
    if (sparkle) ring(q, w * (1.1 + (1 - sparkle) * 0.65), tone, sparkle, 0.95, 0.48);
    led(roof, 2, tone, 0.92);
    return roof;
  }

  function paint(dt: number, snap = false) {
    followDevice();
    const { width, height, mode, motion, awake, typing, pointer, items, arrival, line, belt } = scene;
    const project = mode === "project",
      home = mode === "projects",
      idea = mode === "idea";
    const small = width < 560,
      center = width / 2,
      topY = belt ? belt.cy - 15 : mode === "writing" ? min(78, height * 0.26) : small ? min(75, height * 0.185) : 85;
    const draftScale = mode === "writing" ? min(1, height / 250) : 1;
    const unit = clamp(width / 585, 0.77, 1.04);
    const k = snap || !motion ? 1 : 1 - exp(-dt * 7.1);
    const target = awake && !typing ? items.find((item) => item.id === scene.target) : undefined;
    const placement = project && arrival != null ? items.find((item) => item.id === arrival) : undefined;
    const age = clock - placedAt;
    const toPlan = Boolean(scene.handoff && placement && age < 1.7 && scene.sketch);
    open = openness(open, awake, dt, !snap && motion);
    // The folded mark still tracks the pointer. Ease out the extra travel while
    // inspecting a piece so its position and the beam remain the primary cue.
    tx = mix(tx, motion ? (pointer?.x ?? 0) : 0, k);
    ty = mix(ty, motion ? (pointer?.y ?? 0) : 0, k);
    drift = mix(drift, target || typing ? 0 : 1, k);
    listen = mix(listen, typing ? 1 : 0, k);
    c.clearRect(0, 0, width, height);
    let aim: Point | null = null;
    let color = scene.color ?? hot;
    let grip = 0,
      paper: Point = [center, height],
      travel = 1;
    if (target && idea) {
      aim = off(point(target), 0, -27);
      color = target.color;
    }
    if (mode === "writing") {
      color = scene.color ?? ice;
      aim = drawBillet([center, min(204, height - 42)], (small ? 0.81 : 0.92) * draftScale, color, dt);
    }
    if (idea && scene.sketch) {
      const sketch = scene.sketch;
      items.forEach((item) => {
        const selected = item.id === scene.target;
        const entering = item.id === arrival;
        c.save();
        c.globalAlpha = target && !selected ? 0.56 : 1;
        const result = sketch({
          c,
          brush,
          cube,
          time,
          tx,
          center,
          height,
          id: item.id,
          at: point(item),
          size:
            (small ? min(0.47, width / (items.length > 4 ? 681 : 490)) : min(0.65, width / 920)) *
            (selected ? 1.06 : 1),
          notes: selected ? (scene.noteCount ?? 0) : 0,
          noteAge: selected ? clock - noteAt : 10,
          age: entering ? age : 10,
          color: item.color,
        });
        c.restore();
        if (selected && entering) ({ grip, paper, aim } = result);
      });
    } else if (toPlan && scene.sketch) {
      const sketch = scene.sketch({
        c,
        brush,
        cube,
        time,
        tx,
        size: small ? 0.88 : 0.94,
        center,
        height,
        at: sourceSketch?.at,
        id: sourceSketch?.id ?? scene.target ?? arrival ?? 0,
        notes: sourceSketch?.notes ?? scene.noteCount ?? 0,
        noteAge: clock - noteAt,
        age,
        destination: toPlan && placement ? point(placement) : undefined,
        color: placement?.color ?? color,
      });
      ({ grip, paper, aim, travel } = sketch);
    }
    if (home || project) {
      c.save();
      c.globalAlpha = travel * mix(0.35, 1, ease(clamp((clock - enteredAt) / 0.42)));
      const focus = production(scene, motion ? clock * 1000 : 0, trips, target?.id);
      c.restore();
      if (!toPlan) aim = scene.aim ? point(scene.aim) : focus;
    }
    if (!awake) aim = null;
    const d = aim && !typing ? aim[0] - center : 0;
    look = mix(look, clamp(d / (width * 0.38), -1, 1), k);
    following = mix(following, d, k);
    let scale =
      draftScale *
      unit *
      (1 + 0.12 * (1 - open)) *
      (idea ? 0.94 : project || mode === "writing" ? 0.82 : small ? 0.81 : 0.91);
    const reach = mix(5, min(width * 0.14, 118), drift);
    let x = center + following * (small ? 0.55 : 0.68) * open + tx * reach;
    if (belt) {
      x = center + following * 0.07 + tx * 12;
      scale *= belt.small ? 0.86 : 0.95;
    }
    const rise = min(belt ? 6 : small ? 7 : 16, max(0, topY - 58 * scale - 6));
    let y = topY + ty * rise * drift + sin(time * 1.3) * 2 + listen * 6 + (typing ? 2 : 0) + (idea ? -6 : 0);
    const rail = line?.rail ?? (height < 360 ? belt : undefined);
    if (rail) {
      // Reserve the centre of the rail, including the folded mark's hit target.
      x = rail.cx + 3 * tx;
      y = rail.cy - 4 + 1.4 * ty + 1.6 * sin(time * 1.3);
      scale = height < 360 ? 0.55 : unit * (items.length < 4 ? 0.78 : 0.83);
    }
    if (grip) {
      scale = mix(scale, unit * 0.78, grip);
      x = mix(x, paper[0], grip);
      y = mix(y, paper[1] - 52 * scale, grip);
    }
    if (aim && open > 0.6 && (!typing || mode === "writing")) {
      spotlight([x, y], aim, home || project ? hot : color, scale);
    }
    const blink = motion ? clamp((abs(((time + 0.7) % 5.7) - 4.2) - 0.013) / 0.09) : 1;
    positionMark(x, y);
    mascot(c, brush, x, y, scale, {
      time,
      open,
      tx,
      ty,
      look,
      listen,
      typing: Number(typing),
      blink,
      grip,
      density,
      work: home || project ? 0.33 : 1,
    });
  }

  function tick(now: number) {
    frame = requestAnimationFrame(tick);
    if (now - last < 23) return;
    const dt = last ? clamp((now - last) / 1000, 0, 0.05) : 0;
    last = now;
    // Keep physical travel and tread cadence independent of frame skips and pointer activity.
    clock = max(clock, (now - epoch) / 1000);
    time = 1.3 + clock * 0.74;
    paint(dt);
  }

  function stop() {
    if (frame !== undefined) cancelAnimationFrame(frame);
    frame = undefined;
    last = 0;
    trips.clear();
  }

  function update(next: Scene) {
    const previous = scene;
    scene = next;
    if (next.hidden) {
      stop();
      return;
    }
    const { width, height, motion, mode, arrival } = next;
    const snap = !previous || previous.hidden || !previous.motion || !motion;
    if (snap) epoch = performance.now() - clock * 1000;
    // Stage zoom changes the logical layout size. Match the backing buffer to the
    // displayed pixels so the drawing stays as sharp as the overlaid controls.
    const dimensionsChanged = !previous || previous.hidden || width !== previous.width || height !== previous.height;
    if (dimensionsChanged) {
      zoom = Number(getComputedStyle(canvas.parentElement ?? canvas).zoom) || 1;
    }
    const d = min(2.5, window.devicePixelRatio || 1) * zoom;
    const resized = dimensionsChanged || density !== d;
    if (resized) {
      density = d;
      canvas.width = round(width * d);
      canvas.height = round(height * d);
      c.setTransform(d, 0, 0, d, 0, 0);
      c.lineJoin = c.lineCap = "round";
    }
    const changed = previous?.mode !== mode || !!previous.line !== !!next.line || !!previous.belt !== !!next.belt;
    trips = updateJourneys(previous, next, trips, clock * 1000);
    if (snap || changed) {
      enteredAt = !snap && next.fresh && previous.fresh ? clock : -10;
      placedAt = noteAt = draftAt = -10;
      ink = elevation = 0;
      if (!snap && mode === "writing") draftAt = clock;
    }
    if (resized || previous?.scope !== next.scope || !next.fresh) placedAt = -10;
    if (!snap && arrival != null && arrival !== previous.arrival && next.fresh) placedAt = clock;
    if (!next.handoff || snap || !next.sketch) sourceSketch = undefined;
    else if (previous.mode === "idea") {
      // Keep the same contours and note markers through a confirmed plan handoff.
      const source = previous.items.find((item) => item.id === previous.target);
      sourceSketch = {
        at: source && point(source),
        id: previous.target ?? previous.arrival ?? 0,
        notes: previous.noteCount ?? 0,
      };
    }
    if (mode === "idea" && !changed && next.target !== previous.target && arrival == null) {
      placedAt = noteAt = -10;
    }
    if (
      !snap &&
      mode === "idea" &&
      !changed &&
      next.target === previous.target &&
      (next.noteCount ?? 0) > (previous.noteCount ?? 0)
    )
      noteAt = clock;
    if (!motion) stop();
    // A station turn already runs on animation frames. Paint in the same layout pass
    // as its labels and buttons, including when paging or changing search results.
    const turned =
      next.belt &&
      (previous?.items.length !== next.items.length ||
        next.items.some((item, i) => {
          const old = previous.items[i];
          return old.id !== item.id || old.x !== item.x || old.y !== item.y;
        }));
    if (snap || changed || resized || turned || previous.fresh !== next.fresh || trips.size) paint(0, snap);
    if (motion && frame === undefined) frame = requestAnimationFrame(tick);
  }

  // A still drawing is painted again in the device's new appearance; a moving one changes on its next frame.
  const unwatch = onAppearance(() => {
    if (scene && !scene.hidden && frame === undefined) paint(0, true);
  });

  return {
    update,
    destroy() {
      stop();
      unwatch();
    },
  };
}
