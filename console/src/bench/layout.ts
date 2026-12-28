// The canvas, labels and amber hit targets share the same geometry.
export function centres(width: number, count: number, project: boolean, height = 460) {
  const small = width < 560;
  const rows = small && count <= 4 ? [2, 2] : project ? [3, 3] : small ? [3, 4, 3] : [5, 5];
  const result: { x: number; y: number }[] = [];
  for (const [row, limit] of rows.entries()) {
    const n = Math.min(limit, count - result.length);
    if (n <= 0) break;
    const dx = width * Math.min(small ? 0.46 : 0.31, 0.9 / n);
    const bottom = height - (project ? (small ? 73 : 85) : small ? 54 : 62);
    const y =
      count <= rows[0]
        ? Math.min(226, bottom)
        : small && rows.length === 3
          ? Math.min(166, bottom - 172) + row * Math.min(105, Math.max(86, (bottom - 166) / 2))
          : small
            ? Math.min(165, bottom - 102) + row * Math.min(128, Math.max(102, bottom - 165))
            : Math.min(198, bottom - 115) + row * Math.min(135, Math.max(115, bottom - 198));
    for (let i = 0; i < n; i++) result.push({ x: width / 2 + (i - (n - 1) / 2) * dx, y });
  }
  return result;
}

export function radius(width: number, count: number) {
  return width < 560
    ? count <= 4
      ? Math.min(55, width * 0.16)
      : Math.min(44, width * 0.104)
    : count <= 4
      ? Math.min(72, width * 0.102)
      : Math.min(58, width * 0.082);
}

// Use the actual space beside the Console navigation, not the browser width.
export function ticketCapacity(width: number) {
  return width >= 600 ? 12 : width >= 336 ? 8 : 6;
}

export function conveyor(width: number, height: number, count: number) {
  const small = width < 560;
  const dense = count > 6;
  // Opening a station gives the packages room around the mark, even on the last page.
  const rx = small ? Math.min(100 + (count - 1) * 24, width / 2 - 43) : Math.min(310, width / 2 - 68);
  const ry = Math.min(small ? 67 + count * 5 : 133, (height - (dense ? 116 : 140)) / 2);
  return { cx: width / 2, cy: height / 2 + 12, rx, ry, count, dense, small };
}

export type Conveyor = ReturnType<typeof conveyor>;

/** Slot zero faces the owner. A pair shares the near side of a short loop. */
export function ticketSlot(track: Conveyor, index: number) {
  const { cx, cy, rx, ry, count, dense, small } = track;
  const angle = count === 2 ? (index - 0.5) * Math.PI * 0.7 : (index * Math.PI * 2) / count;
  const depth = Math.cos(angle);
  const x = cx + rx * Math.sin(angle);
  const y = cy + ry * depth;
  const side = dense && Math.abs(depth) < 0.24;
  const back = depth < -0.24;
  const front = depth > 0.4;
  const gap = count <= 2 ? rx * 1.8 : count <= 6 ? rx * 0.84 : rx * (count <= 8 ? 0.66 : 0.36);
  const labelWidth = Math.min(2 * Math.min(x, 2 * cx - x) - 4, Math.max(54, gap), small ? 130 : 184);
  return { x, y, side, back, front, labelWidth };
}
