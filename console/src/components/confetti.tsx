/* Confetti: a short burst of coloured paper over the page, for the moment a change merges while the owner is
   looking at its ticket. It is drawn by hand on a canvas that covers the screen and takes no presses, lasts about
   two seconds, and takes itself away. Where the device asks for less motion, nothing is drawn at all. */
import * as React from "react";

const LASTS = 2000;  // how long it plays, in milliseconds
const FADES = 500;   // how much of that, at the end, is spent fading out
const PIECES = 140;  // how many pieces of paper there are
const COLOURS = ["--ok", "--info", "--warn", "--accent", "--bad"]; // the theme's own colours, by their names

type Piece = {
  x: number; y: number; vx: number; vy: number; // where it is and how fast it moves, in pixels and pixels a second
  w: number; h: number; colour: string;
  turn: number; spin: number;                    // how far it has turned, and how fast it turns
  sway: number;                                  // where it is in its side-to-side drift
};

/** The pieces as they start: thrown up and inward from the two bottom corners. */
function thrown(width: number, height: number, colours: string[]): Piece[] {
  return Array.from({ length: PIECES }, (_, n) => {
    const left = n % 2 === 0;
    const angle = (left ? -Math.PI / 3 : (-2 * Math.PI) / 3) + (Math.random() - 0.5) * 0.9; // up and toward the middle
    const speed = (0.9 + Math.random() * 0.9) * Math.max(520, height * 0.95);
    return {
      x: left ? 0 : width, y: height,
      vx: Math.cos(angle) * speed * (width < 640 ? 0.55 : 1), vy: Math.sin(angle) * speed,
      w: 6 + Math.random() * 6, h: 4 + Math.random() * 4, colour: colours[n % colours.length],
      turn: Math.random() * Math.PI * 2, spin: (Math.random() - 0.5) * 14, sway: Math.random() * Math.PI * 2,
    };
  });
}

/** Plays once, from when it is put on the page. `onDone` is called when it is over, for the caller to take it off. */
export function Confetti({ onDone }: { onDone: () => void }) {
  const canvas = React.useRef<HTMLCanvasElement>(null);
  const done = React.useRef(onDone);
  done.current = onDone;
  const still = React.useMemo(() => window.matchMedia("(prefers-reduced-motion: reduce)").matches, []);

  React.useEffect(() => {
    const el = canvas.current;
    const pen = el?.getContext("2d");
    if (still || !el || !pen) {
      done.current();
      return;
    }
    const width = window.innerWidth;
    const height = window.innerHeight;
    const dense = Math.min(window.devicePixelRatio || 1, 2);
    el.width = width * dense;
    el.height = height * dense;
    pen.scale(dense, dense);
    const look = getComputedStyle(document.documentElement);
    const colours = COLOURS.map((name) => look.getPropertyValue(name).trim()).filter(Boolean);
    const pieces = thrown(width, height, colours.length > 0 ? colours : ["currentColor"]);

    let frame = 0;
    let began: number | null = null;
    let before = 0;
    const draw = (now: number) => {
      began ??= now;
      const age = now - began;
      const step = Math.min((now - (before || now)) / 1000, 0.05); // seconds since the last frame, and never a jump
      before = now;
      pen.clearRect(0, 0, width, height);
      if (age >= LASTS) return done.current();
      pen.globalAlpha = Math.min(1, (LASTS - age) / FADES);
      for (const piece of pieces) {
        piece.vy += 1500 * step;                  // it falls
        piece.vx *= 1 - 0.9 * step;               // the air slows it
        piece.vy *= 1 - 0.9 * step;
        piece.sway += 5 * step;
        piece.x += (piece.vx + Math.sin(piece.sway) * 40) * step;
        piece.y += piece.vy * step;
        piece.turn += piece.spin * step;
        pen.save();
        pen.translate(piece.x, piece.y);
        pen.rotate(piece.turn);
        pen.scale(1, Math.cos(piece.sway)); // it flutters: seen flat, then edge on
        pen.fillStyle = piece.colour;
        pen.fillRect(-piece.w / 2, -piece.h / 2, piece.w, piece.h);
        pen.restore();
      }
      frame = window.requestAnimationFrame(draw);
    };
    frame = window.requestAnimationFrame(draw);
    return () => window.cancelAnimationFrame(frame);
  }, [still]);

  if (still) return null;
  return <canvas ref={canvas} aria-hidden className="pointer-events-none fixed inset-0 z-[60] size-full" />;
}
