import type { LineLayout } from "./line-layout";

/** Try a short title on a quiet line, then a key. Drop text before obscuring another target. */
export function captions(
  line: LineLayout,
  width: number,
  height: number,
  tickets: Map<number, { name: string; ticketKey?: string }>,
) {
  const taken = [
    ...line.labels.map((p) => ({ ...p, height: 32 })),
    ...line.pieces.map((p) => ({ ...p, y: p.y - 10, width: 42, height: 36 })),
    ...line.spill.map((p) => ({ ...p, y: p.y - p.r / 2, width: p.r * 2, height: p.r * 2 })),
    { x: line.rail.cx, y: line.rail.cy, width: 108, height: 104 },
  ];
  const result = new Map<number, { text: string; dx: number; dy: number; width: number }>();
  for (const p of line.pieces) {
    if (p.stack) continue;
    const ticket = tickets.get(p.id);
    if (!ticket?.ticketKey) continue;
    const options = [
      [0, 19],
      [0, -46],
      [1, -6],
      [-1, -6],
    ];
    const candidates = tickets.size <= 3 && width >= 510 ? [ticket.name, ticket.ticketKey] : [ticket.ticketKey];
    for (const text of candidates) {
      const span = Math.min(132, text.length * 7 + 4);
      const spot = options.find(([side, dy]) => {
        const x = p.x + side * (24 + span / 2),
          y = p.y + dy;
        return (
          x >= span / 2 &&
          x <= width - span / 2 &&
          y > 8 &&
          y < height - 8 &&
          taken.every((r) => Math.abs(x - r.x) >= (span + r.width) / 2 || Math.abs(y - r.y) >= (16 + r.height) / 2)
        );
      });
      if (spot) {
        const dx = spot[0] * (24 + span / 2),
          dy = spot[1];
        result.set(p.id, { text, dx, dy, width: span });
        taken.push({ x: p.x + dx, y: p.y + dy, width: span, height: 16 });
        break;
      }
    }
  }
  return result;
}
