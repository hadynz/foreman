import type { Sketch } from "../../bench/draw";
import { alpha, blend, clamp, ease, hot, ice, off, seq, steel, tau, white, type Point } from "../../bench/mark";

const { sin, cos, min, round, PI } = Math;
const periwinkle = "#b8a5ff";

/** Newly accepted ideas rise from the composer. A confirmed plan reverses the layers into plates. */
export const drawSketch: Sketch = ({
  c,
  brush,
  cube,
  time,
  tx,
  size: s,
  center,
  height,
  id,
  notes,
  noteAge,
  age,
  at,
  destination,
  color,
}) => {
  const { path, dot, lamp, led, ring, brackets, drawPart } = brush;
  const t = destination ? 9 : age;
  const collapse = destination ? ease(clamp(age / 0.77)) : 0;
  const travel = destination ? ease(clamp((age - 0.74) / 0.96)) : 0;
  const start: Point = at ? [...at] : [center, s < 0.9 ? 222 : 220];
  const q = destination ? blend(start, destination, travel) : start;
  q[1] -= sin(PI * travel) * 74;
  const grip = ease(clamp(t / 0.375)) * (1 - ease(clamp((t - 0.98) / 0.43)));
  const paper = blend([center, height - 2], off(q, 0, -40 * s), ease(clamp((t - 0.38) / 0.63)));
  const aim = grip || t < 1.14 ? null : off(q, 0, -30 * s * (1 - collapse));

  function layers() {
    const age = t - 0.98,
      w = s * (1 - 0.72 * collapse),
      breath = sin(time * 1.6);
    const u = ease(clamp(age / 0.68)),
      fan = ease(clamp((age - 0.4) / 0.95)) * (1 - collapse);
    const stretch = 1 + 0.085 * sin(clamp(noteAge / 0.79) * PI);
    const r = 86 * w * stretch,
      base = off(q, 0, (30 + breath * 2) * fan * s);
    lamp(base, r * 1.47, ice, 0.125 * u, 0.48);
    brackets(base, 102 * s, 49 * s, steel, 0.42 * fan, 0.09);
    if (t < 0.98) return;
    const kind = (id + notes) % 3,
      writing = ease(clamp((age - 0.78) / 1.28));
    const plane = (layer: number, x: number, y: number): Point => {
      const a = (layer - 1) * (0.17 + sin(time * 0.77) * 0.047) * fan + sin(time * 0.62) * 0.036 * fan + tx * 0.05;
      const X = (x - y) * 0.5,
        Y = (x + y) * 0.5;
      return [
        q[0] + r * (X * cos(a) - Y * sin(a)),
        base[1] + r * (X * sin(a) + Y * cos(a)) * 0.48 - layer * (31 + 3 * breath) * fan * s,
      ];
    };
    for (let l = 0; l < 3; l++) {
      const show = l ? ease(clamp((age - 0.32 - l * 0.15) / 0.52)) : u;
      if (show < 0.002) continue;
      const sq = [
        [-1, -1],
        [1, -1],
        [1, 1],
        [-1, 1],
        [-1, -1],
      ].map(([x, y]) => plane(l, x, y));
      const tone = [ice, periwinkle, hot][l];
      if (l)
        for (let corner = 0; corner < 4; corner++) {
          const a = [
            [-1, -1],
            [1, -1],
            [1, 1],
            [-1, 1],
          ][corner];
          c.setLineDash([2, 5]);
          path([plane(l - 1, a[0], a[1]), plane(l, a[0], a[1])], steel, fan * 0.53, 0.88);
          c.setLineDash([]);
        }
      if (show > 0.98) path(sq, tone, 0.18, 0.75, true, alpha(tone, 0.064));
      drawPart(sq, show, tone, l === 2 ? 0.94 : 0.72, l === 2 ? 1.4 : 1.1);
      const gridK = fan * show;
      if (l === 0)
        for (let a = -0.75; a < 1; a += 0.25) {
          path([plane(l, -1, a), plane(l, 1, a)], ice, 0.21 * gridK, 0.7);
          path([plane(l, a, -1), plane(l, a, 1)], ice, 0.21 * gridK, 0.7);
        }
      if (l === 1)
        for (let n = 0; n < 3; n++) {
          const rail = seq(65, (i) => {
            const a = (i * tau) / 64,
              rr = 0.31 + n * 0.16 + sin(3 * a + kind + time * 0.42) * 0.068 + cos(2 * a) * 0.058;
            return plane(l, rr * cos(a), rr * sin(a));
          });
          drawPart(rail, writing, periwinkle, 0.74 * fan, 0.98);
        }
      if (l === 2) {
        const route = seq(99, (i) => {
          const a = (i * tau) / 98;
          return plane(l, 0.74 * cos(a + kind * 0.53), 0.63 * sin(a * (kind + 1) + 0.56 + 0.26 * sin(time * 0.9)));
        });
        drawPart(route, writing, hot, fan * 0.97, 1.55);
        if (writing > 0.97) {
          led(route[round(((time * 0.145) % 1) * 98)], 2.45, white, fan);
          for (let n = 0; n < 4; n++) dot(sq[n], 1.8, tone, fan);
        }
      }
    }
    const spark = off(base, 0, -62 * fan * s);
    lamp(spark, 24, hot, 0.34 * (1 - writing) * fan);
    if (notes && fan > 0.1) {
      const count = min(8, notes);
      for (let i = 0; i < count; i++) {
        const a = ((i + 1) * tau) / (count + 1) + 0.28;
        const origin = plane(
          2,
          0.74 * cos(a + kind * 0.53),
          0.63 * sin(a * (kind + 1) + 0.56 + 0.26 * sin(time * 0.9)),
        );
        const end = off(origin, 0, -10 * s);
        path([origin, end], ice, 0.77 * writing);
        led(end, 2.3, white, fan * writing);
        ring(end, 4.9, ice, 0.62 * writing);
      }
    }
    if (noteAge < 1) ring(q, (30 + noteAge * 86) * s, ice, 1 - noteAge, 1, 0.48);
  }

  c.save();
  c.globalAlpha *= 1 - travel;
  layers();
  c.restore();
  if (t < 1.035) {
    lamp(paper, 24, hot, 0.22);
    led(paper, 2.8, hot);
    ring(paper, 6 + grip * 2, ice, 0.63, 1, 0.5);
  }
  if (collapse > 0.01) {
    const f = collapse * (1 - ease(clamp((travel - 0.81) / 0.19)));
    for (let l = 0; l < 3; l++) cube(off(q, 0, -l * 4 * collapse), 19, 1.45, color, f);
    led(q, 2.5, color, f);
  }
  return { grip, paper, aim, travel };
};
