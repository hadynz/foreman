/** CSS-pixel drawing primitives shared by the hinged mark, the bench and optional sketches. */
export type Point = [number, number];
const { sin, cos, PI, hypot, min, max, round } = Math;
export const tau = PI * 2;
export const clamp = (x: number, a = 0, b = 1) => min(b, max(a, x));
export const mix = (a: number, b: number, t: number) => a * (1 - t) + b * t;
export const seq = <T>(n: number, f: (i: number) => T) => Array.from({ length: n }, (_, i) => f(i));
export const off = ([x, y]: Point, dx: number, dy: number): Point => [x + dx, y + dy];
export const blend = (a: Point, b: Point, t: number): Point => [mix(a[0], b[0], t), mix(a[1], b[1], t)];
export const ease = (t: number) => t * t * (3 - 2 * t);
export const white = "#e6f3ff",
  steel = "#9fb7ca",
  hot = "#80ecd2",
  amber = "#ffb365",
  back = "#0b0e11",
  ice = "#96d8fb";

/* Every colour drawn is named by its value on the dark plane. On a light device it is drawn as its pair here: darker,
   so that thin lines keep their contrast on a light plane, with the same meaning (amber waits on the owner, blue is
   working, mint is the Bench's own, and each project keeps its own hue). A colour with no pair is drawn as it is. */
const LIGHT: Record<string, string> = {
  [white]: "#1b2a35",
  [steel]: "#607a8c",
  [hot]: "#0a6f58",
  [amber]: "#9a5200",
  [ice]: "#1f6fa5",
  // The production line (line-draw.ts).
  "#74c5ff": "#1d6fc0", // working
  "#36505c": "#a3b4bf", // the belt's outline
  "#101b21": "#e2e9ee", // the belt's surface
  "#243b44": "#bccad3",
  "#7daabd": "#7d97a6", // the treads
  "#996433": "#b0763a", // a feeder with work waiting on it
  "#405866": "#a0b2bd",
  "#392b1c": "#f6e4cf",
  "#111d24": "#e4eaee",
  "#86a8ba": "#7891a2", // the direction marks
  "#597281": "#8ea3b0",
  "#372919": "#f7e6d1",
  "#10191e": "#e6ecf0",
  "#799aae": "#58778b", // done
  "#a0bcd7": "#4d6a80", // waiting
  "#0d171e": "#f6f8fa", // a package's back faces
  "#d5f1ff": "#1d6fc0",
  "#ffe48b": "#a86f00",
  "#5e7a8d": "#8399a8", // an idle gantry
  "#c6eaff": "#1d6fc0",
  "#d5efff": "#1d6fc0",
  "#ffd161": "#c98a00", // the welding light
  "#fff5b2": "#b07400",
  "#fff8ca": "#c98a00",
  "#ffcd66": "#b06d00",
  "#d2efff": "#1d6fc0",
  "#dbf5ff": "#1d6fc0",
  // The projects' hues (factory.tsx) and the ideas' sketch.
  "#b6a3fc": "#6a4fd6",
  "#a2ddae": "#2b7f41",
  "#91bcff": "#2f62c8",
  "#c0afff": "#7457d8",
  "#a1d9ff": "#1f6fa5",
  "#8aeadc": "#117a6d",
  "#baa1fa": "#7e52d8",
  "#b8a5ff": "#6b52d9",
};
const appearance = typeof matchMedia === "function" ? matchMedia("(prefers-color-scheme: light)") : null;
let light = false;
/** Read the device's appearance: once for each painted frame, so that the whole frame is in one. */
export function followDevice() {
  light = !!appearance?.matches;
}
/** Call `changed` when the device's appearance changes, for a drawing that is not repainted on every frame. */
export function onAppearance(changed: () => void) {
  appearance?.addEventListener("change", changed);
  return () => appearance?.removeEventListener("change", changed);
}
/** A colour as it is drawn on this plane: its light pair on a light one. */
export const shade = (s: string, onLight = light) => (onLight ? (LIGHT[s.slice(0, 7).toLowerCase()] ?? s) : s);
export const alpha = (s: string, a: number) =>
  shade(s).slice(0, 7) +
  round(clamp(a) * 255)
    .toString(16)
    .padStart(2, "0");

export function pen(c: CanvasRenderingContext2D) {
  function path(
    pts: Point[],
    col = steel,
    a = 0.72,
    w = 1,
    closed = false,
    f: string | CanvasGradient | null = null,
  ) {
    if (!pts.length || a < 0.001) return;
    c.beginPath();
    pts.forEach(([x, y], i) => (i ? c.lineTo(x, y) : c.moveTo(x, y)));
    if (closed) c.closePath();
    if (f) {
      c.fillStyle = typeof f === "string" ? shade(f) : f;
      c.fill();
    }
    c.strokeStyle = alpha(col, a);
    c.lineWidth = w;
    c.stroke();
  }
  function dot(q: Point, r: number, col: string, a = 1) {
    c.beginPath();
    c.arc(q[0], q[1], r, 0, tau);
    c.fillStyle = alpha(col, a);
    c.fill();
  }
  function lamp(q: Point, r: number, col: string, a = 0.27, flat = 1) {
    // A glow is light on a dark plane. On a light one it is a tint, kept faint so that it does not read as a shadow.
    if (light) a *= 0.45;
    if (a < 0.005) return;
    c.save();
    c.translate(q[0], q[1]);
    c.scale(1, flat);
    const g = c.createRadialGradient(0, 0, 0, 0, 0, r);
    g.addColorStop(0, alpha(col, a));
    g.addColorStop(0.4, alpha(col, a * 0.33));
    g.addColorStop(1, alpha(col, 0));
    c.fillStyle = g;
    c.fillRect(-r, -r, r * 2, r * 2);
    c.restore();
  }
  function led(q: Point, r: number, col = hot, a = 1) {
    lamp(q, r * 5, col, 0.52 * a);
    dot(q, r, col, a);
  }
  function ring(q: Point, r: number, col = steel, a = 0.82, w = 1, k = 1) {
    c.beginPath();
    c.ellipse(q[0], q[1], r, r * k, 0, 0, tau);
    c.strokeStyle = alpha(col, a);
    c.lineWidth = w;
    c.stroke();
  }
  function local(x: number, y: number, z: number, s: number, fn: () => void) {
    c.save();
    c.translate(x, y);
    c.rotate(z);
    c.scale(s, s);
    fn();
    c.restore();
  }
  function pin(q: Point, r: number, col = hot, a = 1) {
    ring(q, r, white, 0.86 * a, 1.05);
    ring(q, r * 0.62, col, 0.86 * a, 1.15);
    led(q, r * 0.21, col, a);
  }
  function diamond(q: Point, w: number, h: number) {
    return [
      [0, -h],
      [w, 0],
      [0, h],
      [-w, 0],
    ].map((p) => off(q, p[0], p[1]));
  }
  function brackets(q: Point, w: number, h: number, col: string, k = 1, f = 0.2) {
    const ds = diamond(q, w, h);
    for (let i = 0; i < 4; i++) {
      const d = ds[i];
      path([blend(d, ds[(i + 3) % 4], f), d, blend(d, ds[(i + 1) % 4], f)], col, k, 1.25);
      dot(d, 1.4, col, k);
    }
  }
  function drawPart(points: Point[], f: number, col: string, k: number, w = 1) {
    if (f <= 0) return;
    const n = (points.length - 1) * clamp(f),
      i = Math.floor(n),
      arr = points.slice(0, i + 1);
    if (i < points.length - 1) arr.push(blend(points[i], points[i + 1], n - i));
    path(arr, col, k, w);
    if (f < 1) led(arr[arr.length - 1], 1.8, col, k);
  }
  return { path, dot, lamp, led, ring, local, pin, diamond, brackets, drawPart };
}
export type Pen = ReturnType<typeof pen>;

type Pose = {
  time: number;
  open: number;
  tx: number;
  ty: number;
  look: number;
  listen: number;
  typing: number;
  blink: number;
  grip: number;
  density: number;
  work: number;
};

/** One perspective projection per mark. Both sides of each slab hinge around the same anchors. */
export function mascot(c: CanvasRenderingContext2D, brush: Pen, x: number, y: number, s: number, pose: Pose) {
  const { path, lamp, led, local, pin } = brush;
  const { time, open, tx, ty, look, listen, typing, blink, grip, density, work } = pose;
  const claw = 13 + listen * 13 + 3.2 * sin(time * 1.73) + work * (6 + 6 * cos(time * 3.45));
  const angle = -0.032 + sin(time * 1.25) * 0.05 + look * 0.13 + 0.103 * listen;
  const yaw = -0.25 + 0.135 * sin(time * 0.86) + look * 0.36 + tx * 0.24;
  const pitch = -0.195 + 0.07 * cos(time * 1.2) - ty * 0.19;
  function gaze(q: Point, sz: number, a = 1) {
    if (a < 0.01) return;
    local(q[0], q[1], 0, sz, () => {
      for (const s of [-1, 1]) {
        const x = s * (13.4 + 2.8 * listen) + tx * 5,
          y = ty * 3.6,
          openH = (5.8 + listen * 1.3 - work * 0.65) * blink;
        lamp([x, y], 21, white, 0.29 * a);
        c.shadowColor = alpha(white, 0.51 * a);
        c.shadowBlur = 8 * density;
        path(
          [
            [x, y - openH],
            [x, y + openH + 0.3],
          ],
          white,
          a,
          5.4,
        );
        c.shadowBlur = 0;
      }
    });
  }
  function pr(x: number, y: number, z = 0): Point {
    const a = x * cos(yaw) + z * sin(yaw),
      b = z * cos(yaw) - x * sin(yaw),
      d = y * cos(pitch) - b * sin(pitch),
      s = 610 / (610 + b);
    return [a * s, d * s];
  }
  function vertex(q: number[]) {
    return pr(q[0], q[1], q[2] || 0);
  }
  function slab(x: number, y: number, w: number, h: number, z: number, d: number, col = hot, k = 1, shear = 0.45) {
    const outline = (v: number) =>
        [
          [x, y, v],
          [x + w, y, v],
          [x + w - h * shear, y + h, v],
          [x - h * shear, y + h, v],
        ].map(vertex),
      b = outline(z - d),
      f = outline(z);
    path(b, col, k * 0.44, 1, true);
    for (let i = 0; i < 4; i++) path([b[i], f[i]], col, k * 0.66);
    path(f, white, k * 0.94, 1.25, true);
    [0.33, 0.66].forEach((t) => {
      path([blend(b[0], f[0], t), blend(b[1], f[1], t)], col, k * 0.3, 0.87);
      path([blend(b[1], f[1], t), blend(b[2], f[2], t)], col, k * 0.32, 0.85);
    });
    led(f[1], 1.85, col, k);
  }
  function logo(x: number, y: number, s: number, a = 1) {
    local(x, y, 0, s, () => {
      [109, 81, 49].forEach((w, i) => slab(-47, -46 + 34 * i, w, 23, 12, 24, hot, a, 0.55));
    });
  }
  function hinged(o: number, claw: number) {
    if (o < 0.002) {
      logo(0, 0, 1);
      return;
    }
    const a = ease(o),
      t = time,
      j = 6 * sin(t * 1.55),
      l = listen * 9 + typing * 3,
      top = -53 - l * 0.4;
    const shape = (s: number) => [
      [s * 10, top, 1],
      [s * (56 + l * 0.55), -13 - l * 0.8, 0],
      [s * (43 + claw * 0.3 + l * 0.72), 30 + j * 0.26, 3],
      [s * claw, 52 + j * 0.26, 10],
    ];
    for (const side of [-1, 1]) {
      const anchors = shape(side);
      const base = [
        [-47, -46, 109],
        [-47, -12, 81],
        [-47, 22, 49],
      ];
      for (let row = 0; row < 3; row++) {
        const [x, y, w] = base[row];
        const step = ease(clamp((o - (2 - row) * 0.055) / 0.89)),
          A = anchors[row],
          B = anchors[row + 1],
          dx = B[0] - A[0],
          dy = B[1] - A[1],
          len = hypot(dx, dy),
          nx = (dy / len) * side,
          ny = (-dx / len) * side;
        const widthA = [6.2, 8.5, 5.1][row],
          widthB = [8.5, 4.9, 2.7][row];
        const P0 = [x + w * 0.5, y, 11],
          P1 = [x + (side < 0 ? 0 : w), y, 11],
          P2 = [P1[0] - 12, y + 22, 11],
          P3 = [P0[0] - 12, y + 22, 11];
        // Interpolate in 3D before projecting the front and back rails.
        const f = [P0, P1, P2, P3],
          g = [
            [A[0] + nx * widthA, A[1] + ny * widthA, A[2] + 6],
            [B[0] + nx * widthB, B[1] + ny * widthB, B[2] + 6],
            [B[0] - nx * widthB, B[1] - ny * widthB, B[2] + 6],
            [A[0] - nx * widthA, A[1] - ny * widthA, A[2] + 6],
          ];
        const front = f.map((q, i) => q.map((v, j) => mix(v, g[i][j], step)));
        const make = (u: number) => front.map((q) => pr(q[0], q[1], q[2] - mix(22, 12, step) * u));
        const near = make(0),
          far = make(1);
        path(far, steel, 0.38, 1, true);
        for (let i = 0; i < 4; i++) path([near[i], far[i]], steel, 0.56, 1);
        path(near, row === 2 && a > 0.5 ? hot : white, 0.9, 1.26, true);
        for (const v of [0.32, 0.65]) {
          const rail = make(v);
          path(rail.slice(0, 3), hot, 0.42 * (1 - a) + 0.1, 0.85);
        }
        const c0 = blend(near[0], near[3], 0.5),
          c1 = blend(near[1], near[2], 0.5);
        path([blend(c0, c1, 0.2), blend(c0, c1, 0.8)], hot, a * 0.68, 1.22);
        const f0 = (time * (0.4 + work * 0.28) + row * 0.66 + (side === 1 ? 0.5 : 0)) % 1;
        if (row !== 2) led(blend(c0, c1, 0.18 + 0.64 * f0), 1.8, hot, a * (work + 0.12) * sin(PI * f0));
        led(near[1], 2, hot, 1 - a);
      }
      for (let k = 0; k < 3; k++) {
        const v = anchors[k];
        pin(pr(v[0], v[1], v[2] + 8), [6.8, 10, 5.9][k] * max(0.1, a), hot, a);
      }
      const v = anchors[3];
      led(pr(v[0], v[1], v[2] + 6), 2.4, hot, a);
      const turn = side < 0 ? PI : 0;
      const tick = (r: number, ang: number) => pr(r * cos(turn + ang), r * sin(turn + ang) - 2, 0);
      path(
        seq(40, (k) => tick(38, -0.58 + (1.16 * k) / 39)),
        steel,
        0.68 * a,
        1,
      );
      for (let k = 0; k < 9; k++) {
        const angle = (k - 4) * 0.133;
        path(
          [tick(k === 4 ? 30 : 34, angle), tick(37, angle)],
          k === 4 ? hot : steel,
          a * (k === 4 ? 0.92 : 0.62),
          1,
        );
      }
    }
    logo(0, top + 18, 0.205, a);
    gaze(pr(0, 1, 4), 1.05, ease(clamp((a - 0.36) / 0.6)));
  }
  local(x, y, angle, s, () => {
    lamp([0, 0], 90, hot, 0.046);
    hinged(open, mix(claw, 12, grip));
  });
}
