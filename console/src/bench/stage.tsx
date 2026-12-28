import * as React from "react";
import { centres, conveyor, radius, ticketCapacity, ticketSlot } from "./layout";
import { captions } from "./line-labels";
import { layoutLine } from "./line-layout";
import { stationName, stations, type Line, type Station } from "./line";
import { mountScene, type Scene } from "./draw";

export type Tile = Omit<Scene["items"][number], "x" | "y"> & {
  name: string;
  label: string;
  detail: React.ReactNode;
  description: string;
  count?: number;
  ticketKey?: string;
};

type Props = Omit<Scene, "width" | "height" | "items" | "belt" | "line"> & {
  tiles: (Tile | null)[];
  groups?: Line;
  onStation?: (station: Station, view?: "drafts") => void;
  onPoint: () => void;
  onCapacity: (capacity: number) => void;
  onFold: () => void;
  onNeed?: (id: number) => void;
  onSelect: (id: number) => void;
  message?: string;
};

// Only explicit selection moves the belt. Keep the last position on close and
// take the short way around, including when the user changes direction mid-turn.
function useTurn(order: string, count: number, index: number, animate: boolean) {
  const [turn, setTurn] = React.useState(0);
  const current = React.useRef(0);
  const previous = React.useRef("");
  const destination = React.useRef(0);
  React.useLayoutEffect(() => {
    const changed = previous.current !== order;
    previous.current = order;
    const publish = (value: number) => {
      current.current = value;
      setTurn(value);
    };
    // Closing a card during a turn must not strand pieces between stations.
    if (changed || index >= 0) destination.current = Math.max(0, index);
    const to = destination.current;
    if (changed || !animate || !order) {
      publish(to);
      return;
    }
    const from = current.current;
    const distance = to - from - count * Math.round((to - from) / count);
    if (!distance) return;
    const start = performance.now();
    let frame: number;
    const advance = (time: number) => {
      const t = Math.min(1, Math.max(0, (time - start) / 440));
      publish(t === 1 ? to : from + distance * t * t * (3 - 2 * t));
      if (t < 1) frame = requestAnimationFrame(advance);
    };
    frame = requestAnimationFrame(advance);
    return () => cancelAnimationFrame(frame);
  }, [order, count, index, animate]);
  return turn;
}

/** One set of coordinates for both the drawing and the keyboard-accessible controls. */
export function Stage({
  tiles,
  groups,
  onStation,
  onPoint,
  onCapacity,
  onFold,
  onNeed,
  onSelect,
  message,
  ...scene
}: Props) {
  const ref = React.useRef<HTMLCanvasElement>(null);
  const avatar = React.useRef<HTMLButtonElement>(null);
  const engine = React.useRef<ReturnType<typeof mountScene>>(null);
  const [{ width, height }, size] = React.useState({ width: 0, height: 0 });
  const [failed, fail] = React.useState(false);
  const [hover, point] = React.useState<number | null>(null);
  const [aimed, aimAt] = React.useState<Station>();
  const targets = React.useRef(new Map<number, HTMLButtonElement>());
  const moveTarget = React.useCallback((id: number, x: number, y: number, travelling = false) => {
    const el = targets.current.get(id);
    if (el) {
      el.toggleAttribute("data-travelling", travelling);
      el.style.left = x + "px";
      el.style.top = y + "px";
    }
  }, []);
  const gallery = scene.mode === "idea";
  const project = scene.mode === "project" || gallery;
  const compact = width < 560;
  const fallback = failed || width < 264;
  const group = scene.mode === "project" ? tiles.filter((t): t is Tile => t !== null) : [];
  const production = !!groups && group.length > 0;
  const loop = !production && group.length > 0;
  const line = React.useMemo(
    () => (production && !fallback && height >= 300 ? layoutLine(width, height, groups) : undefined),
    [production, fallback, width, height, groups],
  );
  const fullSize = production || (loop && !compact);
  const maxHeight = fullSize
    ? 480
    : loop
      ? Math.min(418, 270 + group.length * 17)
      : scene.mode === "writing"
        ? 288
        : compact
          ? tiles.length <= 4
            ? 370
            : project
              ? 375
              : 439
          : tiles.length <= (project ? 3 : 5)
            ? 340
            : 411;
  const minHeight = fullSize
    ? "var(--line-min-height, 390px)"
    : loop
      ? group.length <= 4
        ? 248
        : group.length <= 6
          ? 304
          : 314
      : scene.mode === "writing"
        ? 184
        : compact
          ? !project && tiles.length > 4
            ? 364
            : tiles.length > 2
              ? 294
              : 240
          : tiles.length > (project ? 3 : 5)
            ? 351
            : 275;
  const tileWidth =
    width * (compact && tiles.length <= 4 ? 0.45 : project ? 0.295 : compact ? 0.235 : tiles.length <= 4 ? 0.22 : 0.18);
  const belt = loop && !fallback && height > 160 ? conveyor(width, height, group.length) : undefined;
  const turn = useTurn(
    belt ? group.map((t) => t.id).join("/") : "",
    group.length,
    belt && group.length > 2 ? group.findIndex((t) => t.id === scene.target) : -1,
    scene.motion && !scene.hidden,
  );
  const visible = scene.mode === "project" ? group : tiles;
  const locations = belt || line ? [] : centres(width, visible.length, project, height);
  const parts = new Map(group.map((t) => [t.id, t]));
  const labels = line && captions(line, width, height, parts);
  const stacks = new Map(line?.pieces.filter((p) => p.stack).map((p) => [p.id, p]));
  const spillParts: NonNullable<Scene["spillParts"]> = new Map();
  function addLayer(id: number) {
    const item = parts.get(id);
    if (item) spillParts.set(id, { ...item.parts[0], color: item.color });
  }
  for (const p of line?.spill ?? []) addLayer(p.id);
  const items = line
    ? line.pieces.map(({ id, x, y, stack }) => {
        const tile = parts.get(id)!;
        if (!stack) return { ...tile, x, y, slot: null };
        // Keep requests and highlighted projects visible even when buried in a pile.
        const top =
          stack.find((key) => parts.get(key)?.need) ??
          stack.find((key) => parts.get(key)?.parts[0].project === scene.highlight) ??
          id;
        for (const key of stack.slice(-4)) if (key !== top) addLayer(key);
        return { ...parts.get(top)!, id, x, y, slot: null };
      })
    : belt
      ? group.map((tile, i) => {
          const slot = ticketSlot(belt, i - turn);
          return { ...tile, x: slot.x, y: slot.y, slot };
        })
      : visible.flatMap((tile, i) => (tile ? [{ ...tile, ...locations[i], slot: null }] : []));
  const selectedStack = line?.pieces.find((p) => scene.target !== null && p.stack?.includes(scene.target));
  const selection = selectedStack?.id ?? scene.target;
  const target = belt && selection !== null ? selection : items.some((t) => t.id === hover) ? hover : selection;
  const activity: Partial<Record<Station, number>> = {};
  if (groups) for (const [station, members] of groups) activity[station] = members.filter((p) => p.active).length;
  const aim = scene.awake && !scene.typing && items.find((t) => t.id === target);
  const input = {
    ...scene,
    belt,
    line,
    moveTarget,
    activity,
    spillParts,
    aim: aimed && line?.anchors[aimed],
    items,
    target,
    width,
    height,
  };
  React.useLayoutEffect(() => {
    const canvas = ref.current!;
    const el = canvas.parentElement!;
    const measure = () => {
      size({ width: el.clientWidth, height: el.clientHeight });
      if (el.clientWidth) onCapacity(ticketCapacity(el.clientWidth));
    };
    const resize = new ResizeObserver(measure);
    measure();
    resize.observe(el);
    try {
      engine.current = mountScene(canvas, (x, y) => {
        if (avatar.current) avatar.current.style.transform = `translate3d(${x}px, ${y}px, 0) translate(-50%, -50%)`;
      });
    } catch {
      engine.current = null;
    }
    if (!engine.current) fail(true);
    return () => {
      resize.disconnect();
      engine.current?.destroy();
      engine.current = null;
    };
  }, [onCapacity]);
  React.useLayoutEffect(() => {
    if (!width || !height || failed) return;
    // A change of density can resize the stage before the ResizeObserver fires.
    // Align the canvas and its buttons together before the first frame of that layout.
    const el = ref.current!.parentElement!;
    if (height !== el.clientHeight || width !== el.clientWidth) {
      size({ width: el.clientWidth, height: el.clientHeight });
      return;
    }
    try {
      engine.current?.update({ ...input, hidden: scene.hidden || fallback });
    } catch {
      engine.current?.destroy();
      engine.current = null;
      fail(true);
    }
  });
  return (
    <div
      className={"bench-stage" + (fallback ? " bench-text" : line ? " bench-line" : belt ? " bench-conveyor" : "")}
      style={fallback ? undefined : { minHeight, maxHeight }}
      onPointerLeave={() => point(null)}
    >
      <canvas ref={ref} aria-hidden="true" hidden={fallback} />
      {!fallback && (
        <button
          ref={avatar}
          type="button"
          aria-label={scene.awake ? "Fold into F" : "Unfold Foreman"}
          className="bench-avatar"
          style={(line || belt) && height < 360 ? { width: 76, height: 72 } : undefined}
          onClick={onFold}
        />
      )}
      {line?.labels.map(({ station, overflow }) => {
        const spill = line.spill.filter((p) => p.station === station);
        if (!spill.length) return null;
        const left = Math.min(...spill.map((p) => p.x - p.r));
        const right = Math.max(...spill.map((p) => p.x + p.r));
        const top = Math.min(...spill.map((p) => p.y - 2 * p.r));
        const bottom = Math.max(...spill.map((p) => p.y + p.r));
        return (
          <button
            key={"overflow-" + station}
            type="button"
            className="line-spill"
            aria-label={"View " + overflow + " more at " + stationName[station]}
            style={{ left, top, width: right - left, height: bottom - top }}
            onPointerEnter={() => aimAt(station)}
            onPointerLeave={() => aimAt(undefined)}
            onFocus={() => {
              aimAt(station);
              onPoint();
            }}
            onBlur={() => aimAt(undefined)}
            onClick={() => {
              aimAt(undefined);
              onStation?.(station);
            }}
          />
        );
      })}
      {production &&
        groups &&
        (
          line?.labels ?? (fallback ? stations.map((station) => ({ station, x: 0, y: 0, width: 0, overflow: 0 })) : [])
        ).map(({ station, x, y, width: span, overflow }) => {
          const members = groups.get(station)!;
          const count = members.length;
          if (fallback && !count) return null;
          const active = activity[station] ?? 0;
          const queued = station === "checks" ? members.filter((p) => parts.get(p.row.id)?.parts[0].queued).length : 0;
          const needs = members.filter((p) => p.need).length;
          const detail = [active ? active + " running" : "", queued ? queued + " queued" : ""]
            .filter(Boolean)
            .join(" · ");
          const selected = members.some((p) => p.row.id === scene.target);
          const label = stationName[station] + " · " + count + (count === 1 ? " ticket" : " tickets");
          const summary = [detail, needs ? needs + " need you" : "", overflow ? overflow + " more in this station" : ""]
            .filter(Boolean)
            .join(" · ");
          return (
            <button
              type="button"
              key={station}
              id={"bench-station-" + station}
              className={"line-station" + (needs ? " attention" : active ? " running" : "")}
              aria-label={label}
              aria-description={summary || undefined}
              disabled={!count}
              data-selected={selected || undefined}
              style={fallback ? undefined : { left: x, top: y, width: span }}
              onPointerEnter={() => aimAt(station)}
              onPointerLeave={() => aimAt(undefined)}
              onFocus={() => {
                aimAt(station);
                onPoint();
              }}
              onBlur={() => aimAt(undefined)}
              onClick={() => {
                aimAt(undefined);
                onStation?.(station);
              }}
            >
              <span>
                {stationName[station]}
                {count > 0 && <strong>{count}</strong>}
              </span>
              {detail && <small>{detail}</small>}
              {overflow > 0 && <small>+{overflow} more</small>}
            </button>
          );
        })}
      {items.map(({ x, y, id, label, name, description, detail, count, need, ticketKey, slot }) => {
        if (line) {
          const selected = selection === id;
          const pile = stacks.get(id);
          const drafts = pile?.station === "up-next";
          const pileLabel = pile && "View " + pile.stack!.length + (drafts ? " drafts" : " completed tickets");
          const lit = hover === id;
          const caption = labels?.get(id);
          const dim = scene.highlight !== undefined && scene.highlight !== parts.get(id)?.parts[0].project && !need;
          return (
            <button
              key={"line-" + id}
              type="button"
              id={"bench-project-" + id}
              ref={(el) => {
                if (el) targets.current.set(id, el);
                else targets.current.delete(id);
              }}
              className={"bench-piece ticket line-piece" + (lit ? " lit" : "")}
              style={{ left: x, top: y }}
              aria-label={pileLabel ?? label}
              aria-description={pile ? undefined : description}
              aria-pressed={selected}
              onPointerEnter={(e) => {
                if (e.pointerType !== "touch") {
                  point(id);
                  onPoint();
                }
              }}
              onPointerLeave={() => point(null)}
              onFocus={() => {
                point(id);
                onPoint();
              }}
              onBlur={() => point(null)}
              onClick={() => (pile ? onStation?.(pile.station, drafts ? "drafts" : undefined) : onSelect(id))}
            >
              {caption && (
                <span
                  className={"line-id" + (need ? " attention" : "")}
                  style={{ left: 22 + caption.dx, top: 32 + caption.dy, width: caption.width, opacity: dim ? 0.35 : 1 }}
                >
                  {caption.text}
                </span>
              )}
              <span
                className={"line-tip" + (y < height / 2 ? " below" : "")}
                style={{ left: 22 + Math.max(0, 92 - x) - Math.max(0, x + 92 - width) }}
              >
                <span className={"bench-name" + (need ? " attention" : "")}>
                  <span>{pileLabel ?? name}</span>
                </span>
                {!pile && <span className="bench-sub">{detail}</span>}
                {!pile && scene.combined && (
                  <span className="line-project">{description.split(" · ").slice(0, 2).join(" · ")}</span>
                )}
              </span>
            </button>
          );
        }
        const brief = belt?.dense && slot && !slot.front && !need && hover !== id && scene.target !== id;
        return (
          <button
            key={id}
            type="button"
            id={"bench-" + scene.mode + "-" + id}
            aria-label={label}
            aria-pressed={slot ? scene.target === id : undefined}
            aria-description={description}
            title={name + " · " + description}
            className={
              "bench-piece" + (gallery ? " sketch" : project ? " ticket" : "") + (aim && aim.id !== id ? " quiet" : "")
            }
            style={
              fallback
                ? undefined
                : slot
                  ? { left: x, top: y, zIndex: hover === id ? 2 : undefined }
                  : {
                      left: x,
                      top: y,
                      width: Math.max(44, tileWidth),
                      // Keep the first row's labels above the transparent padding of the row below.
                      zIndex: project && y === locations[0].y ? 1 : undefined,
                      ...(!project ? { paddingTop: (compact ? 46 : 60) + radius(width, tiles.length) * 0.49 + 7 } : {}),
                    }
            }
            onPointerMove={(e) => {
              // Enter can also fire when a new tile replaces one under a stationary pointer.
              if (e.pointerType === "mouse" && (e.movementX || e.movementY) && hover !== id) {
                point(id);
                onPoint();
              }
            }}
            onPointerLeave={() => point(null)}
            onFocus={(e) => {
              point(id);
              if (e.currentTarget.matches(":focus-visible")) onPoint();
            }}
            onBlur={() => point(null)}
            onClick={() => onSelect(id)}
          >
            <span
              className={slot ? "belt-caption" + (slot.back ? " rear" : slot.side ? " side" : "") : "bench-caption"}
              style={
                slot && belt
                  ? {
                      width: slot.side ? (belt.small ? 56 : 104) : slot.labelWidth,
                      ...(slot.side
                        ? { left: x < belt.cx ? "100%" : "auto", right: x < belt.cx ? "auto" : "100%" }
                        : {}),
                    }
                  : undefined
              }
            >
              <span className={"bench-name" + (brief ? " identifier" : "") + (slot && need ? " attention" : "")}>
                <span>{brief ? ticketKey : name}</span>
                {count !== undefined && (
                  <small className={need ? "attention" : ""}>
                    {need ? "• " : ""}
                    {count}
                  </small>
                )}
              </span>
              {detail && !belt?.dense && <span className={"bench-sub" + (need ? " attention" : "")}>{detail}</span>}
            </span>
          </button>
        );
      })}
      {onNeed &&
        items
          .filter((t) => t.need)
          .map((t) => (
            <button
              key={t.id}
              id={"bench-need-" + t.id}
              className="bench-beacon"
              aria-label={"Inspect first need in " + t.name}
              style={fallback ? undefined : { left: t.x, top: t.y - radius(width, tiles.length) }}
              onClick={() => onNeed(t.id)}
            >
              {fallback ? t.name + " needs you" : ""}
            </button>
          ))}
      {message && <p className="bench-empty">{message}</p>}
    </div>
  );
}
