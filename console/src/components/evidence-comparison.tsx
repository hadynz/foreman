import * as React from "react";
import { ChevronsLeftRightIcon, PauseIcon, PlayIcon } from "lucide-react";
import { EvidenceVersion } from "./evidence-version";
import type { Evidence } from "../lib/api";
import { type Comparison, comparisonKind, sourceLabel } from "../lib/evidence";

const columns = "grid w-full max-w-5xl gap-4 sm:grid-cols-2 sm:gap-6";
const link = "inline-flex min-h-11 items-center text-[#c9bcff] underline underline-offset-4";
const notice = "w-full max-w-3xl rounded-md bg-[#222] px-3 py-2 text-[14px]";

function label(pair: Comparison, i: number) {
  return [pair.labels[i], pair.sides[i].id < 0 ? pair.sides[i].name : sourceLabel(pair.sides[i])].filter(Boolean).join(" · ");
}

export function EvidenceComparison({ comparison }: { comparison: Comparison }) {
  const kind = comparisonKind(comparison);
  return (
    <div className="flex h-full w-full flex-col items-center gap-2 overflow-y-auto overscroll-contain px-3 py-2 pb-[max(1rem,env(safe-area-inset-bottom))] text-[14px] [overflow-wrap:anywhere] sm:px-6">
      <div className="my-auto flex w-full shrink-0 flex-col items-center gap-3">
        {kind === "Pictures" ? <Pictures pair={comparison} />
          : kind === "Recordings" ? <Recordings pair={comparison} />
          : <Separate pair={comparison} render={file => file.media_type === "text/plain"
            ? <Output file={file} /> : <p>Open the original to see this file.</p>} />}
      </div>
      <div className="grid w-full max-w-3xl shrink-0 gap-x-6 border-t border-[#ffffff30] sm:grid-cols-2">
        {comparison.sides.map((file, i) => (
          <div key={file.id}>
            <div className="flex items-center justify-between gap-2">
              <strong>{label(comparison, i)}</strong>
              <a className={link + " shrink-0"} href={file.url} target="_blank" rel="noreferrer"
                 download={kind === "Files" ? file.name : undefined}
                 aria-label={`Original ${comparison.labels[i]} · ${file.name}`} title={file.name}>Original ↗</a>
            </div>
            <p className="whitespace-pre-wrap text-[#ccc]">{file.caption || file.name}</p>
            {(file.freshness || file.review?.role === "before") &&
              <EvidenceVersion item={file} className="mt-1 block text-[#fff] [&_strong]:text-[#fff]" />}
          </div>
        ))}
      </div>
    </div>
  );
}

function Separate({ pair, render }: {
  pair: Comparison; render: (file: Evidence, i: number) => React.ReactNode;
}) {
  return (
    <div className={columns}>
      {pair.sides.map((file, i) => (
        <figure key={file.id} className="min-w-0">
          <figcaption className="mb-1 font-semibold">{label(pair, i)}</figcaption>
          {render(file, i)}
        </figure>
      ))}
    </div>
  );
}

export function Output({ file }: { file: Evidence }) {
  const [text, setText] = React.useState<string>();
  const large = file.size > 128 * 1024;
  React.useEffect(() => {
    if (large) return;
    const controller = new AbortController();
    fetch(file.url, { signal: controller.signal }).then(response => {
      if (!response.ok) throw new Error();
      return response.text();
    }).then(value => setText(value || "Empty file")).catch(() => {
      if (!controller.signal.aborted) setText("Output unavailable. Try the original file.");
    });
    return () => controller.abort();
  }, [file.url, large]);
  if (large) return <p>Open the original to read this large output.</p>;
  return <pre tabIndex={0} className="max-h-[45dvh] overflow-auto rounded-lg bg-[#1e1e1e] p-4 leading-relaxed whitespace-pre-wrap">{text ?? "Loading output…"}</pre>;
}

type Size = { width: number; height: number };
function usePicture(url: string) {
  const [size, setSize] = React.useState<Size | null>();
  React.useEffect(() => {
    const image = new Image();
    image.onload = () => setSize({ width: image.naturalWidth, height: image.naturalHeight });
    image.onerror = () => setSize(null);
    image.src = url;
    return () => { image.onload = image.onerror = null; };
  }, [url]);
  return size;
}

function Pictures({ pair }: { pair: Comparison }) {
  const left = usePicture(pair.sides[0].url);
  const right = usePicture(pair.sides[1].url);
  const [position, move] = React.useState(50);
  const [mode, setMode] = React.useState<"left" | "divider" | "right" | "both">("divider");
  if (left === undefined || right === undefined) return <p role="status">Loading pictures…</p>;
  const problem = !left && !right ? "Neither picture could load. Try the original links."
    : !left || !right ? "A picture couldn’t load. You can still view the other file."
      : left.width !== right.width || left.height !== right.height
        ? "These pictures have different dimensions. Each keeps its original proportions." : null;
  const divider = mode === "divider";
  const split = mode === "left" ? 100 : mode === "right" ? 0 : position;
  const clamp = (value: number) => move(Math.max(0, Math.min(100, Math.round(value))));
  const drag = (e: React.PointerEvent) => {
    const box = e.currentTarget.getBoundingClientRect();
    clamp((e.clientX - box.left) / box.width * 100);
  };
  return <>
    {problem ? <p role="status" className={notice}>{problem}</p> :
      <div className="flex items-center gap-1" role="group" aria-label="Picture view">
        {(["left", "divider", "right", "both"] as const).map((value, i) => (
          <button key={value} type="button" aria-pressed={mode === value} onClick={() => setMode(value)}
                  className={"min-h-11 rounded-lg px-3 text-[#ccc] hover:bg-[#ffffff1a] aria-pressed:bg-[#292929] aria-pressed:font-semibold aria-pressed:text-[#fff] " +
                    (value === "both" ? "hidden sm:block" : "")}>
            {[pair.labels[0], "Divider", pair.labels[1], "Both"][i]}
          </button>
        ))}
      </div>}
    {problem || mode === "both" || !left ?
      <Separate pair={pair} render={(file, i) => (i ? right : left)
        ? <img src={file.url} alt={file.caption || file.name} className="mx-auto max-h-[60dvh] max-w-full object-contain" />
        : <p className={notice}>Picture unavailable</p>} />
      : <div className="max-w-full [--controls:392px] sm:[--controls:320px]"
             style={{ width: `min(${left.width}px, max(36dvh, 100dvh - var(--controls)) * ${left.width / left.height})` }}>
          <div className="mb-1 flex justify-between gap-2 text-[13px] text-[#ccc]">
            <span>{mode !== "right" && label(pair, 0)}</span><span>{mode !== "left" && label(pair, 1)}</span>
          </div>
          <div className={"relative select-none " + (divider ? "cursor-ew-resize touch-pinch-zoom" : "")}
               {...(divider ? {
                 role: "slider", tabIndex: 0, "aria-label": "Picture divider", "aria-valuemin": 0, "aria-valuemax": 100,
                 "aria-valuenow": position, "aria-valuetext": `${position}% ${pair.labels[0]}, ${100 - position}% ${pair.labels[1]}`,
                 onPointerDown: (e: React.PointerEvent) => {
                   if (!e.isPrimary || e.button !== 0) return;
                   e.currentTarget.setPointerCapture(e.pointerId);
                   drag(e);
                 },
                 onPointerMove: (e: React.PointerEvent) => { if (e.currentTarget.hasPointerCapture(e.pointerId)) drag(e); },
                 onKeyDown: (e: React.KeyboardEvent) => {
                   const values: Record<string, number> = {
                     ArrowLeft: position - 1, ArrowDown: position - 1, ArrowRight: position + 1, ArrowUp: position + 1,
                     Home: 0, End: 100, PageUp: position + 10, PageDown: position - 10,
                   };
                   if (Object.hasOwn(values, e.key)) { e.preventDefault(); clamp(values[e.key]); }
                 },
               } : {})}>
            {pair.sides.map((file, i) => (
              <img key={file.id} alt={file.caption || file.name} src={file.url} draggable={false}
                   className={"pointer-events-none block w-full " + (i ? "" : "absolute inset-0")}
                   style={{ clipPath: i ? `inset(0 0 0 ${split}%)` : `inset(0 ${100 - split}% 0 0)` }} />
            ))}
            {divider && <span className="pointer-events-none absolute inset-y-0 flex w-0.5 -translate-x-1/2 items-center justify-center bg-[#fff] shadow-[0_0_4px_#0008]"
                              style={{ left: position + "%" }}>
              <ChevronsLeftRightIcon className="size-8 shrink-0 rounded-full bg-[#fff] p-1.5 text-[#171717] shadow-[0_1px_6px_#0005]" />
            </span>}
          </div>
        </div>}
    {!problem && <div className="text-[13px] text-[#bbb] sm:hidden">
      {divider && "Drag on the picture · "}
      <button type="button" className={link} onClick={() => setMode(mode === "both" ? "divider" : "both")}>
        {mode === "both" ? "Back to divider" : "View separately"}
      </button>
    </div>}
  </>;
}

function clock(time: number) {
  return Math.floor(time / 60) + ":" + String(Math.floor(time % 60)).padStart(2, "0");
}

// Allow rounding at the ends of two captures. Once playback differs by a quarter
// second the shared clock would misrepresent what the two recordings show.
const durationTolerance = 0.1;
const driftTolerance = 0.25;

function Recordings({ pair }: { pair: Comparison }) {
  const players = React.useRef<Array<HTMLVideoElement>>([]);
  const [reason, setReason] = React.useState("");
  const [duration, setDuration] = React.useState(0);
  const [playing, setPlaying] = React.useState(false);
  const [time, setTime] = React.useState(0);
  const playRequest = React.useRef(0);
  const pause = () => {
    playRequest.current++;
    players.current.forEach(video => video.pause());
    setPlaying(false);
  };
  function separate(message: string) {
    pause();
    setReason(message);
  }
  React.useEffect(() => {
    const videos = [...players.current];
    return () => {
      playRequest.current++;
      videos.forEach(video => video.pause());
    };
  }, []);
  React.useEffect(() => {
    if (duration || reason) return;
    const timer = window.setTimeout(() => setReason("Playback information is unavailable. Try each recording separately."), 10000);
    return () => window.clearTimeout(timer);
  }, [duration, reason]);
  function metadata() {
    const [a, b] = players.current;
    if (!a?.readyState || !b?.readyState || reason) return;
    if (![a, b].every(v => Number.isFinite(v.duration) && v.duration > 0)) {
      separate("The recording length is unavailable. Use separate controls.");
    } else if (Math.abs(a.duration - b.duration) > durationTolerance) {
      separate("The recordings have different lengths. Play each separately.");
    } else {
      setDuration(Math.min(a.duration, b.duration));
    }
  }
  function seek(to: number) {
    try {
      players.current.forEach(video => { video.currentTime = to; });
      setTime(to);
      return true;
    } catch {
      separate("The recordings couldn’t seek together. Try each separately.");
      return false;
    }
  }
  async function play() {
    if (time >= duration && !seek(0)) return;
    const request = ++playRequest.current;
    setPlaying(true);
    try {
      await Promise.all(players.current.map(video => video.play()));
    } catch {
      if (request === playRequest.current) separate("The recordings couldn’t play together. Try each separately.");
    }
  }
  function update() {
    if (reason || !duration) return;
    const [a, b] = players.current;
    if (a.seeking || b.seeking) return;
    setTime(Math.min(duration, a.currentTime));
    if (Math.abs(a.currentTime - b.currentTime) > driftTolerance) {
      separate("Playback fell out of sync. Continue with separate controls.");
    }
  }
  return <>
    {reason && <p role="status" className={notice}>{reason}</p>}
    <Separate pair={pair} render={(file, i) => (
      <video ref={video => { if (video) players.current[i] = video; }} aria-label={label(pair, i)}
             src={file.url} playsInline controls={!!reason} preload="metadata"
             className="mx-auto max-h-[22dvh] w-full bg-[#121212] object-contain sm:max-h-[54dvh]"
             onLoadedMetadata={metadata} onDurationChange={metadata} onTimeUpdate={update}
             onError={() => separate(`${pair.labels[i]} couldn’t play. Try its original or play the other recording separately.`)}
             onEnded={() => { if (!reason) { pause(); setTime(duration); } }} />
    )} />
    {!reason && (duration ? <div className="flex w-full max-w-2xl items-center gap-3 tabular-nums">
      <button type="button" className="flex size-11 shrink-0 items-center justify-center rounded-full bg-[#292929]"
              aria-label={playing ? "Pause both" : "Play both"} onClick={playing ? pause : play}>
        {playing ? <PauseIcon /> : <PlayIcon />}
      </button>
      <input type="range" aria-label="Seek both recordings" aria-valuetext={clock(time)} min={0} max={duration}
             step="0.01" value={time} onChange={e => seek(e.target.valueAsNumber)} className="h-11 min-w-0 flex-1 accent-[#b8a7ff]" />
      <span>{clock(time)} / {clock(duration)}</span>
    </div> : <p role="status">Loading recordings…</p>)}
  </>;
}
