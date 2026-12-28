import type { Cube, Part, Scene } from "./draw";
import { radius } from "./layout";
import type { Station } from "./line";
import type { Rail } from "./line-layout";
import { measure, railPoint, sampleTrip, treadOffset, type Trip } from "./line-motion";
import { alpha, amber, blend, clamp, ease, hot, mix, off, seq, white, type Pen, type Point } from "./mark";

const { sin, cos, hypot, max, min } = Math;
const glow = "#74c5ff";
const angles: Record<Station, number> = {
  "up-next": 154,
  build: 230,
  question: 205,
  checks: 319,
  approval: 362,
  done: 411,
};
type Model = {
  part: Part;
  color: string;
  p: Point;
  r: number;
  h: number;
  active: boolean;
  selected?: boolean;
  stack?: boolean;
  thin?: boolean;
  mini?: boolean;
  pulse?: number;
};

function beltGeometry(rail: Rail, start: number, end: number, half: number, pitch: number) {
  const n = half < 9 ? 72 : 180;
  const points = (offset: number) => seq(n + 1, (i) => railPoint(rail, mix(start, end, i / n), offset));
  const distances = measure(points(0));
  const length = distances[n];
  return {
    outline: [...points(half), ...points(-half).reverse()],
    edge: points(half + min(half * 0.32, 3)),
    distances,
    length,
    n,
    pitch: length / max(1, Math.round(length / pitch)),
  };
}

/** One painter per stage. Only the projected belt geometry survives between layouts. */
export function linePainter(c: CanvasRenderingContext2D, brush: Pen, cube: Cube) {
  const { path, lamp, led, dot, ring, diamond, brackets, local } = brush;
  const belts = new Map<string, ReturnType<typeof beltGeometry>>();
  const moving = new Set<number>();

  function belt(rail: Rail, start: number, end: number, half: number, pitch: number, ms: number) {
    const { cx, cy, rx, ry } = rail;
    const key = [cx, cy, rx, ry, start, end, half, pitch].join("/");
    let g = belts.get(key);
    if (!g) {
      // At most ten platforms share the scene. Discard old sizes after resizes or paging.
      if (belts.size >= 20) belts.clear();
      g = beltGeometry(rail, start, end, half, pitch);
      belts.set(key, g);
    }
    path(g.outline, "#36505c", 0.82, 0.95, true, "#101b21");
    path(g.edge, "#243b44", 0.73, 0.9);
    // Invert projected arc length in one pass. Treads wrap at the open ends, never the packages.
    const { n, distances, length } = g;
    c.beginPath();
    let i = 1;
    for (let d = treadOffset(ms, g.pitch, true); d < length; d += g.pitch) {
      while (i < n && distances[i] < d) i++;
      const u = (d - distances[i - 1]) / (distances[i] - distances[i - 1]);
      const angle = mix(start, end, (i - 1 + u) / n);
      c.moveTo(...railPoint(rail, angle, -half + 1.4));
      c.lineTo(...railPoint(rail, angle, half - 1.4));
    }
    c.strokeStyle = alpha("#7daabd", 0.255);
    c.lineWidth = 0.85;
    c.stroke();
  }

  function feeder(q: Point, p: Point, w: number, lit = false) {
    const dx = p[0] - q[0],
      dy = p[1] - q[1],
      len = hypot(dx, dy);
    if (len < 1) return;
    const across = (v: Point, a: number) => off(v, (-dy / len) * a, (dx / len) * a);
    const col = lit ? "#996433" : "#405866";
    path(
      [across(q, w), across(p, w), across(p, -w), across(q, -w)],
      col,
      0.82,
      0.84,
      true,
      lit ? "#392b1c" : "#111d24",
    );
    for (let i = 5; i < len; i += 8) {
      const f = blend(q, p, i / len);
      path([across(f, 1 - w), across(f, w - 1)], col, 0.47, 0.8);
    }
  }

  function floor(line: NonNullable<Scene["line"]>, s: number, ms: number) {
    const { rail, anchors, pieces, spill } = line;
    belt(rail, 112, 433, 15 * s, 15 * s, ms);
    for (const a of [131, 193, 269, 347, 385]) {
      const [x, y] = railPoint(rail, a),
        [tx, ty] = railPoint(rail, a + 0.5);
      local(x, y, Math.atan2(ty - y, tx - x), s, () => {
        for (const dx of [-3, 2])
          path(
            [
              [dx - 2, -3],
              [dx + 1, 0],
              [dx - 2, 3],
            ],
            "#86a8ba",
            0.8,
            1.1,
          );
      });
    }
    for (const station of ["question", "approval"] as const) {
      const { x, y } = anchors[station];
      const p: Point = [x, y];
      const on = pieces.some((t) => t.station === station) || spill.some((t) => t.station === station);
      feeder(railPoint(rail, station === "question" ? 230 : 362), p, 4.4 * s, on);
      path(diamond(p, 24 * s, 11 * s), on ? amber : "#597281", 0.76, 1, true, on ? "#372919" : "#10191e");
      if (on) lamp(p, 54 * s, amber, 0.29, 0.5);
    }
    // A yard set behind the rail feeds the station through a short spur.
    for (const station of ["build", "checks"] as const) {
      const end = spill.filter((p) => p.station === station).sort((a, b) => b.y - a.y)[0];
      if (end && end.y < rail.cy - rail.ry) {
        const dx = (end.x - rail.cx) / rail.rx;
        const y = rail.cy - rail.ry * Math.sqrt(max(0, 1 - dx * dx));
        feeder([end.x, end.y], [end.x, y], end.r * 0.72);
      }
    }
    // Collinear packages share a feeder. Rows run in opposite directions on the two halves of the oval.
    const lanes = new Map<string, { start: Point; end: Point; r: number }>();
    for (const { x, y, r, stack, station } of spill) {
      if (stack) continue;
      const side = anchors[station].x < rail.cx ? -1 : 1;
      const key = station + "/" + Math.round(y + side * x * 0.47);
      const end: Point = [x + side * r, y - 0.47 * r];
      const lane = lanes.get(key);
      if (lane) lane.end = end;
      else lanes.set(key, { start: [x - side * r, y + 0.47 * r], end, r });
    }
    for (const { start, end, r } of lanes.values()) feeder(start, end, r * 0.72);
  }

  function beacon(p: Point, r: number) {
    lamp(p, r * 1.54, amber, 0.41);
    led(p, r * 0.19, amber);
    ring(p, r * 0.37, amber, 0.94, 1.1);
    ring(p, r * 0.56, amber, 0.36, 0.95);
  }

  function packageAt(m: Model, scene: Scene) {
    const { p, r, h, color, part, active, selected, mini, thin, pulse } = m;
    const need = part.need;
    const col = need
      ? amber
      : selected
        ? hot
        : active
          ? glow
          : mini
            ? color
            : part.state === "done"
              ? "#799aae"
              : "#a0bcd7";
    c.save();
    if (scene.highlight != null && !mini) {
      if (part.project === scene.highlight) lamp(p, r * 2.3, color, 0.49, 0.6);
      else if (!selected) c.globalAlpha *= need ? 0.72 : 0.27;
    }
    const top = off(p, 0, -h);
    const k = active ? 1 : need ? 0.89 : selected ? 0.75 : 0.095;
    lamp(p, r * 2.65, col, 0.29 * k, 0.56);
    if (part.state === "draft") c.setLineDash(mini ? [2, 2] : [3, 3]);
    // Opaque rear faces keep the rails and packages farther away from showing through.
    path(
      [off(top, 0, -r * 0.48), off(top, r, 0), off(p, r, 0), off(p, 0, r * 0.48), off(p, -r, 0), off(top, -r, 0)],
      col,
      0.55,
      0.55,
      true,
      "#0d171e",
    );
    if (part.kind === "plan") {
      for (let i = 0; i < 3; i++) cube(off(p, 0, -i * h * 0.43), r, h * 0.14, col);
    } else cube(p, r, h, col);
    c.setLineDash([]);
    if (selected && !mini) brackets(p, 1.52 * r, 0.72 * r, hot, 1, 0.28);
    if (active || need || selected) path(diamond(top, r, 0.48 * r), col, 1, 1.12, true, alpha(col, 0.2 * k));
    if (need && !thin && !mini) {
      const lampAt = off(p, 0, -r * 2.03);
      path([top, lampAt], amber, 0.64, 1);
      beacon(lampAt, r);
    } else if (part.state === "done") {
      path(
        [off(top, -r * 0.35, -r * 0.34), off(top, -r * 0.05, -r * 0.1), off(top, r * 0.41, -r * 0.6)],
        col,
        1,
        mini ? 1 : 1.6,
      );
    } else if (active && part.station === "checks" && !thin && !mini) {
      path([off(p, -r * 0.89, -h * 0.73), off(p, r * 0.89, -h * 0.73)], "#d5f1ff", 0.87, 1.3);
    } else if (part.queued && !thin && !mini) {
      for (const dx of [-2, 2]) path([off(top, dx, -r * 0.3), off(top, dx, r * 0.07)], col, 0.93, 1.35);
    }
    if (scene.combined && !mini) {
      const stripe = off(p, 0, r * 0.49 + 2);
      path([off(stripe, -r * 0.4, 0), off(stripe, r * 0.4, 0)], color, 1, 2.75);
    }
    if (pulse != null && pulse >= 0 && pulse < 1) ring(p, r * (1.4 + pulse), hot, 1 - pulse, 1.5, 0.48);
    c.restore();
  }

  function platform(item: Scene["items"][number], scene: Scene, ms: number, selected: boolean) {
    const { color, x, y, parts } = item;
    const p: Point = [x, y],
      r = radius(scene.width, scene.items.length);
    const rail = { cx: x, cy: y, rx: r * 0.696, ry: r * 0.32 };
    lamp(p, 1.28 * r, color, selected ? 0.33 : 0.11, 0.6);
    const corners = diamond(p, r * 1.02, r * 0.53);
    path(corners, color, selected ? 0.89 : 0.42, 1, true, alpha(color, 0.045));
    path([off(corners[3], 0, 2), off(corners[2], 0, 4), off(corners[1], 0, 2)], color, 0.36, 0.9);
    brackets(p, 1.02 * r, r * 0.53, color, selected ? 1 : 0.6, 0.22);
    belt(rail, 111, 433, r * 0.092, max(5, r * 0.106), ms);
    for (const station of ["build", "checks"] as const) {
      const build = station === "build";
      const q = railPoint(rail, build ? 205 : 292),
        f = railPoint(rail, build ? 255 : 340);
      const on = scene.fresh && parts.some((part) => part.station === station && part.active);
      const h = r * 0.22;
      path([q, off(q, 0, -h), off(f, 0, -h), f], on ? glow : color, on ? 0.88 : 0.4, 1.15);
      if (on) {
        const mid = blend(q, f, 0.52 + 0.28 * sin(ms * 0.00166 + item.id));
        path([off(mid, 0, -h), off(mid, 0, -h * 0.45)], color, 0.75, 1.5);
        led(off(mid, 0, -h * 0.45), 1.8, build ? "#ffe48b" : white, 0.96);
      }
    }
    const count = new Map<Station, number>();
    const models = parts.map((part) => {
      const station = part.station ?? "up-next";
      const index = count.get(station) ?? 0;
      count.set(station, index + 1);
      const angle = angles[station] + index * (station === "done" ? -22 : 22);
      return {
        part,
        color,
        p: railPoint(rail, angle, part.need ? r * 0.17 : 0),
        r: r * 0.108,
        h: r * 0.095,
        active: !!scene.fresh && part.active,
        mini: true,
      };
    });
    for (const m of models.sort((a, b) => a.p[1] - b.p[1])) packageAt(m, scene);
    if (item.need) {
      const light = off(p, 0, -r);
      path([off(p, 0, -r * 0.36), light], amber, 0.64);
      beacon(light, 16);
    }
  }

  // The arch sits behind the work. Return its single moving attachment to draw over the packages.
  function gantry(scene: Scene, models: Model[], station: "build" | "checks", s: number, ms: number) {
    const rail = scene.line!.rail;
    const build = station === "build";
    const targets = models.filter((m) => m.part.station === station && m.active && !m.thin);
    const on = scene.fresh && (targets.length > 0 || (scene.activity?.[station] ?? 0) > 0);
    const p = railPoint(rail, build ? 208 : 295),
      q = railPoint(rail, build ? 255 : 341);
    const h = (build ? 47 : 44) * s;
    const a = off(p, 0, -h),
      b = off(q, 0, -h);
    const col = on ? glow : "#5e7a8d",
      opacity = on ? 0.92 : 0.64;
    path([p, a, b, q], col, opacity, on ? 1.4 : 1.1);
    for (const f of [p, q]) path([off(f, -4 * s, 0), off(f, 4 * s, 0)], col, opacity, 1.6);
    for (const f of [a, b]) {
      if (on) led(f, 1.5 * s, "#c6eaff", 0.92);
      else dot(f, 1.35 * s, col);
    }
    const time = scene.motion ? ms / 1000 : 1.6;
    return () => {
      if (build) {
        const n = max(1, targets.length),
          i = Math.floor(time / 3.8) % n;
        const target = targets[i],
          previous = targets[(i + n - 1) % n];
        const pt = target ? blend(previous.p, target.p, ease(clamp((time % 3.8) / 0.56))) : blend(p, q, 0.5);
        const x = pt[0] + (on ? 5 * s * sin(time * 2) : 0);
        const top = blend(a, b, clamp((x - a[0]) / (b[0] - a[0])));
        const tip: Point = [x, on ? pt[1] - (target?.h ?? 14 * s) - 5 * s - 2 * s * sin(time * 6) : top[1] + h * 0.39];
        path([off(top, -5 * s, 2 * s), off(top, 5 * s, -2 * s)], on ? "#d5efff" : col, opacity, 2.8 * s);
        path([top, tip], col, opacity, 1.95 * s);
        ring(tip, 2.8 * s, on ? white : col, opacity, 1.25);
        if (!on || !target) return;
        const hit = off(tip, 0, 5 * s);
        lamp(hit, 25 * s, "#ffd161", 0.66, 0.86);
        led(hit, 2.15 * s, "#fff5b2");
        const burst = (time + sin(Math.floor(time / 4)) * 0.34) % 2.28;
        if (scene.motion && burst < 0.56) {
          const f = burst / 0.56;
          for (let j = 0; j < 7; j++) {
            const angle = 0.23 + j * 0.45 + 0.13 * sin(j + time * 2);
            const d = (11 + ((j * 7) % 12)) * s;
            const spark = (u: number) => off(hit, cos(angle) * d * u, -sin(angle) * d * u + 7 * u * u);
            path([spark(max(0, f - 0.24)), spark(f)], j % 2 ? "#fff8ca" : "#ffcd66", 1 - f * f, 1.35 * s);
          }
        }
      } else if (on) {
        const top = blend(a, b, 0.5 + 0.34 * sin(time * 1.7)),
          base = off(top, 0, h);
        const g = c.createLinearGradient(...top, ...base);
        g.addColorStop(0, alpha(glow, 0.36));
        g.addColorStop(1, alpha(glow, 0.09));
        const left = off(base, -16 * s, 7 * s),
          right = off(base, 16 * s, -7 * s);
        path([off(top, -5 * s, 0), off(top, 5 * s, 0), right, left], glow, 0.22, 0.9, true, g);
        path([off(top, -5 * s, -2 * s), off(top, 5 * s, 2 * s)], "#d2efff", 1, 2.4 * s);
        lamp(base, 30 * s, glow, 0.5, 0.46);
        path([left, right], "#dbf5ff", 0.96, 1.65);
      }
    };
  }

  return (scene: Scene, ms: number, trips: Map<number, Trip>, target?: number) => {
    const { line, items, belt: loop } = scene;
    let aim: Point | null = null;
    if (scene.mode === "projects") {
      for (const item of items) {
        const selected = item.id === target;
        platform(item, scene, ms, selected);
        if (selected) aim = [item.x, item.y - radius(scene.width, items.length) * 0.21];
      }
      moving.clear();
      return aim;
    }
    const s = clamp(scene.width / 590, 0.73, 1.04);
    if (line) floor(line, s, ms);
    if (loop) belt(loop, 0, 360, 15 * s, 15 * s, ms);
    const models: Model[] = [];
    function travel(id: number, x: number, y: number, r: number) {
      const trip = trips.get(id);
      const elapsed = trip ? ms - trip.started : Infinity;
      const p: Point = trip && elapsed < 1000 ? sampleTrip(trip, ms) : [x, y];
      if (trip?.origin && elapsed < 340) {
        if (elapsed < 0) lamp(p, r * 2.5, hot, 0.32, 0.48);
        else {
          const u = elapsed / 340;
          ring(trip.points[0], r * (0.9 + 1.6 * u), hot, 0.85 * (1 - u), 1.5, 0.48);
        }
      }
      if (trip && elapsed >= 1850) trips.delete(id);
      return { p, elapsed };
    }
    const pieces = new Map(line?.pieces.map((p) => [p.id, p]));
    for (const item of items) {
      const part = item.parts[0];
      if (!part) continue;
      const { id, x, y, color } = item;
      const piece = pieces.get(id);
      const r = piece?.r ?? 17.5 * s;
      const h = r * (part.state === "draft" || part.state === "ready" ? 0.62 : 0.88);
      const { p: position, elapsed } = travel(id, x, y, r);
      let p = position;
      if (!piece?.stack && elapsed < 1000) {
        moving.add(id);
        scene.moveTarget?.(id, ...p, true);
      } else if (moving.delete(id)) scene.moveTarget?.(id, x, y);
      const selected = id === target;
      if (piece?.stack) {
        // Bounded layers share one full-size target, even when hundreds of tickets are parked.
        const step = r * 0.4;
        const lower = piece.stack.slice(-4).filter((key) => key !== part.id).slice(-3);
        const lift = step * lower.length / 2;
        for (const [index, key] of lower.entries()) {
          const layer = scene.spillParts?.get(key);
          if (!layer) continue;
          models.push({
            part: layer, color: layer.color, p: [x, y + lift - index * step], r, h: step,
            active: false, thin: true, stack: true,
          });
        }
        p = off(p, 0, -lift);
      }
      if (selected) aim = off(p, 0, -h);
      const pulse = part.state === "done" ? (elapsed - 1000) / 850 : undefined;
      models.push({
        part, color, p, r, h, selected, pulse, stack: !!piece?.stack,
        active: !!scene.fresh && part.active && elapsed > 920,
      });
    }
    for (const id of moving) if (!pieces.has(id)) moving.delete(id);
    for (const { id, x, y, r, stack } of line?.spill ?? []) {
      const part = scene.spillParts?.get(id);
      if (!part) continue;
      const { p, elapsed } = travel(id, x, y, r);
      models.push({
        part,
        color: part.color,
        p,
        r,
        h: r * (stack ? 0.56 : 0.88),
        stack,
        thin: true,
        active: !!scene.fresh && part.active && elapsed > 920,
        selected: id === target,
      });
    }
    const machineScale = scene.height < 360 ? 0.64 : s;
    const tool = line && gantry(scene, models, "build", machineScale, ms);
    const scan = line && gantry(scene, models, "checks", machineScale, ms);
    models.sort((a, b) =>
      a.stack && b.stack && a.part.station === b.part.station ? b.p[1] - a.p[1] : a.p[1] - b.p[1],
    );
    for (const m of models) packageAt(m, scene);
    tool?.();
    scan?.();
    return aim;
  };
}
