import * as React from "react";
import { ArrowLeft, ArrowRight, ZoomIn, ZoomOut } from "lucide-react";
import { PhaseOptions, type HomeWork } from "../components/board";
import { stationOf, stationName, type Station } from "./line";
import { Follow, ProjectKey, StationTools } from "./line-tools";
import { tint, useFactory } from "./factory";
import type { Signed } from "../components/shell";
import { SearchSelect } from "../components/ui/search-select";
import type { Ticket, Overview, NeedsYou } from "../lib/api";
import { useLiveConnection } from "../lib/live";
import { installed, ticketEnabled } from "../lib/modules";
import { CardStack } from "./stack";
import { BenchCard } from "./card";
import { ticketStateLabel } from "../components/ticket-state";
import type { Loaded } from "../lib/use-loaded";
import { Decisions, needKey, Pager } from "./decisions";
import { useDraft } from "./drafts";
import { Composer } from "./composer";
import { useNavigation } from "./navigation";
import { Preview } from "./preview";
import { Stage } from "./stage";
import { useAttention } from "./use-attention";
import { usePreview } from "./use-preview";
import "./bench.css";

type Props = { signed: Signed; work: HomeWork; overview: Loaded<Overview>; ready: boolean };
type StageName = "idle" | "typing" | "place" | "writing";

// A visibility or stream gap breaks continuity. The stream already refreshes
// a returning tab. A reconnect with no missed hints needs an explicit read.
function useFreshWork({ tickets, live }: HomeWork, connected: boolean) {
  const gap = !connected || document.hidden;
  const paused = React.useRef<{ tickets: typeof tickets.data; live: typeof live.data } | null>(null);
  const wasDown = React.useRef(false);
  React.useLayoutEffect(() => {
    if (gap) paused.current = { tickets: tickets.data, live: live.data };
    else if (paused.current && paused.current.tickets !== tickets.data && paused.current.live !== live.data)
      paused.current = null;
    if (connected && wasDown.current && !document.hidden) {
      tickets.reload();
      live.reload();
    }
    wasDown.current = !connected;
  }, [gap, connected, tickets.data, live.data, tickets.reload, live.reload]);
  const old = paused.current;
  return !gap && (!old || (old.tickets !== tickets.data && old.live !== live.data));
}

export function Bench({ signed, work, overview, ready }: Props) {
  const { tickets, repositories, live, prefs } = work;
  const {
    meta: { modules },
  } = signed;
  const extension = installed.find((m) => m.BenchSketch && modules[m.name]);
  const Sketch = extension?.BenchSketch;
  const nav = useNavigation();
  const { place, peek, go, inspect, close, removed } = nav;
  const [stage, setStage] = React.useState<StageName>("idle");
  const movement = React.useRef(-Infinity);
  const pointer = React.useRef({ x: 0, y: 0 });
  const [depth, setDepth] = React.useState(0);
  const [chosen, choose] = React.useState<number | null>(null);
  const { draft, setDraft } = useDraft();
  const [enlarged, enlarge] = React.useState(false);
  const [capacity, setCapacity] = React.useState(12);
  const [highlight, lock] = React.useState<number>();
  const [hoverProject, highlightProject] = React.useState<number>();
  const [queuePage, setQueuePage] = React.useState(0);
  const [receipt, confirm] = React.useState<Ticket | null>(null);
  const [arrival, arrive] = React.useState<Ticket | null>(null);
  const idea = Sketch && peek?.idea ? peek.id : null;
  // An idea written in an open project keeps that project in view: the idea belongs to it.
  const gallery =
    !!Sketch && (peek ? !!peek.idea : draft.mode === "idea" && draft.step === "words" && !place.project);
  const editing = !peek && stage !== "idle";
  const placing = editing && stage === "place";
  const writing = editing && stage === "writing";
  const connected = useLiveConnection();
  const trusted = useFreshWork(work, connected);
  const {
    projects,
    shownProjects,
    rows,
    ideas,
    needs,
    all,
    byProject,
    project,
    platforms,
    page,
    tiles,
    onLine,
    combined,
    drawing,
    station,
  } = useFactory(work, overview, signed.meta, place, peek, placing, trusted, gallery, capacity);
  const snapshotIds = React.useMemo(
    () => (tickets.data ? new Set(tickets.data.tickets.map((t) => t.id)) : undefined),
    [tickets.data],
  );
  // Only an opened station defines a ticket stack. The main line mixes unrelated work.
  const ticketIds: number[] = station ? [...page.all].filter((id): id is number => id !== null) : [];
  const ticketIndex = peek && !peek.related ? ticketIds.indexOf(peek.id) : -1;
  const noun = gallery ? "ideas" : "projects";
  const pending = !repositories.data || !tickets.data;
  const sources = [tickets, repositories, live, overview];
  const failed = sources.filter((s) => s.error || s.stale);
  const selected = peek && rows.find((t) => t.id === peek.id);
  const destination = selected && stationOf(selected.state);
  const draftsOnly = station === "up-next" && place.draftsOnly;
  const moved = station && destination && (station !== destination || (draftsOnly && selected.state !== "draft"));
  const ideaIndex = ideas.findIndex((t) => t.id === idea);
  const need = needs.find((n) => n.ticket_id === peek?.id && (!peek?.decision || needKey(n) === peek.decision));
  // The dock follows the selected project or Ideas. From a card, every pending
  // request is reachable, including separate choices on the same ticket.
  const queue = needs.filter((n) =>
    Sketch && draft.mode === "idea" ? n.ticket_kind === "idea" : !place.project || n.project_id === place.project,
  );
  const index = need ? needs.indexOf(need) : -1;
  const nextDecision = (peek?.decision || (idea && need)) &&
    (needs[index + 1] ?? needs.find((n) => n !== need && needKey(n) !== peek?.decision));
  const [full, setFull] = React.useState(false);
  if (full && !peek && !receipt) setFull(false);
  // Swiping and the arrows must always follow the same queue, even for two choices on one ticket.
  const pager = index >= 0 && needs.length > 1 ? {
    noun: "decision", index, total: needs.length,
    item: (i: number) => {
      const n = needs[i];
      return n && { ...n, summary: (n.kind === "choice" && n.choice?.question) || n.next_step };
    },
    onChange: (i: number) => {
      nav.focus.current = i > index ? "bench-next-decision" : "bench-previous-decision";
      jump(needs[i]);
    },
  } : idea && ideaIndex >= 0 ? {
    noun: "idea", index: ideaIndex, total: ideas.length,
    item: (i: number) => ideas[i], onChange: (i: number) => showIdea(ideas[i].id),
  } : ticketIndex >= 0 ? {
    noun: "ticket", index: ticketIndex, total: ticketIds.length,
    item: (i: number) => rows.find(t => t.id === ticketIds[i]), onChange: stepTicket,
  } : null;
  const stack = pager && pager.total > 1 ? pager : null;
  const cardNav = stack && <Pager {...stack} />;
  const attention = useAttention(
    full ||
      !!(station && place.query) ||
      !!peek?.pinned ||
      !!peek?.decision ||
      !!receipt ||
      !!need ||
      !!idea ||
      editing ||
      selected?.state === "needs_owner" ||
      selected?.state === "approval",
    () => {
      if (
        peek ||
        station ||
        highlight ||
        place.project ||
        place.projectsPage ||
        place.piecesPage ||
        place.ideasPage ||
        queuePage
      ) {
        nav.reset();
        clearHighlight();
        setQueuePage(0);
      }
    },
    needs.length > 0 || rows.some((t) => ["working", "ready", "checks"].includes(t.state)),
  );
  const hiddenDraft =
    receipt?.kind === "ship" &&
    receipt.state === "draft" &&
    !prefs.drafts &&
    (rows.find((t) => t.id === receipt.id) ?? receipt).state === "draft";
  const savedDraft = !peek && hiddenDraft ? receipt : null;
  const preview = selected || savedDraft;
  const clearReceipt = React.useCallback(() => confirm(null), []);
  const mode = writing ? "writing" : gallery ? "idea" : onLine ? "project" : "projects";
  const scope = [mode, project?.id, station, place.query, page.page, prefs.drafts, prefs.done].join("/");
  const zoomLabel = enlarged ? "Reset Bench zoom" : "Zoom in on Bench";
  const fresh = trusted && !pending && !failed.length && !attention.hidden;
  const detail = usePreview(idea && ideaIndex >= 0 ? idea : null, signed.onSignedOut, removed);
  const sketch = idea && detail.data?.id === idea ? detail.data : null;
  function refresh() {
    tickets.reload();
    overview.reload();
    repositories.reload();
    live.reload();
  }
  function created(ticket: Ticket) {
    confirm(ticket);
    if (ticket.kind === "idea") setDraft((d) => ({ ...d, mode: "idea" }));
    setStage("idle");
    refresh();
    attention.touch();
  }
  function clearHighlight() {
    lock(undefined);
    highlightProject(undefined);
  }
  function regroup() {
    work.change({ groupByProject: !prefs.groupByProject });
    clearHighlight();
    setQueuePage(0);
    const id = selected?.project_id;
    const trigger = selected
      ? prefs.groupByProject
        ? "bench-project-" + selected.id
        : "bench-projects-" + id
      : "bench-field";
    nav.reframe({ project: null, projectsPage: id ? platforms.locate(id) : 0, piecesPage: 0, trigger });
    attention.touch();
  }
  function openStation(next: Station, view?: "drafts" | "follow") {
    const follow = view === "follow";
    const piece = follow ? peek?.id : undefined;
    const target = {
      ...place,
      station: next,
      draftsOnly: view === "drafts",
      query: "",
      piece,
      piecesPage: 0,
      trigger: piece ? "bench-project-" + piece : "bench-station-" + next,
    };
    nav.focus.current = "bench-search";
    if (follow) nav.reframe(target);
    else go(target);
  }
  function leaveStation() {
    nav.focus.current = "bench-station-" + station;
    go({ station: undefined, query: undefined, piecesPage: 0 });
  }
  function openProject(id: number) {
    if (placing) {
      choose(id);
      return;
    }
    clearHighlight();
    nav.focus.current = "bench-back";
    go({
      project: id,
      station: undefined,
      query: undefined,
      piecesPage: 0,
      projectsPage: platforms.locate(id),
      trigger: "bench-projects-" + id,
    });
  }
  function select(id: number) {
    if (receipt) confirm(null);
    if (gallery) return showIdea(id);
    if (!onLine) return openProject(id);
    const location = { ...place, piece: id, piecesPage: page.locate(id), trigger: "bench-project-" + id };
    const request = needs.find((n) => n.ticket_id === id);
    inspect(id, location, location, { decision: request && needKey(request) });
  }
  function stepTicket(i: number) {
    if (ticketIds[i] === undefined) return;
    nav.focus.current = i > ticketIndex ? "bench-next-ticket" : "bench-previous-ticket";
    select(ticketIds[i]);
  }
  function jump(n: NeedsYou, trigger = "bench-request-" + needKey(n)) {
    const origin = peek?.origin ?? { ...place, trigger };
    const id = n.ticket_id;
    const projectId = n.project_id;
    const group = projectId ? byProject.get(projectId) : undefined;
    const pos = group?.findIndex((t) => t.id === id) ?? -1;
    const sketch = n.ticket_kind === "idea";
    inspect(
      id,
      {
        ...place,
        project: combined ? null : projectId,
        station: undefined,
        query: undefined,
        piecesPage: Math.max(0, Math.floor(pos / capacity)),
        projectsPage: projectId ? platforms.locate(projectId) : place.projectsPage,
        trigger: sketch ? "bench-idea-" + id : "bench-project-" + id,
      },
      origin,
      { idea: sketch, decision: needKey(n) },
    );
    attention.touch();
  }
  function showIdea(id: number) {
    const trigger = "bench-idea-" + id;
    inspect(
      id,
      { ...place, trigger },
      gallery
        ? { ...place, trigger, ideasPage: Math.max(0, Math.floor(ideas.findIndex((t) => t.id === id) / 6)) }
        : place,
      { idea: true },
    );
    attention.touch();
  }
  function showRelated(id: number) {
    const row = rows.find((t) => t.id === id);
    if (!row) {
      nav.tell("That item is no longer available.");
      return;
    }
    inspect(
      id,
      {
        ...place,
        station: undefined,
        query: undefined,
        project: combined ? null : row.project_id,
        trigger: "bench-project-" + id,
      },
      place,
      { related: true },
    );
  }
  function back() {
    nav.focus.current = project && prefs.groupByProject ? "bench-projects-" + project.id : "bench-field";
    go({ project: null, station: undefined, query: undefined, piecesPage: 0 });
  }
  // A project can disappear under a stationary pointer as its last completion expires.
  React.useEffect(() => {
    if (highlight && !byProject.has(highlight)) lock(undefined);
    if (hoverProject && !byProject.has(hoverProject)) highlightProject(undefined);
  }, [byProject, highlight, hoverProject]);
  const reconcile = React.useEffectEvent(() => {
    if (peek?.idea && !Sketch) return removed();
    if (receipt && !ticketEnabled(modules, receipt.kind)) confirm(null);
    if (pending || tickets.error || tickets.stale || repositories.error || repositories.stale) return;
    // A hint and the create response can arrive in either order. Wait for the canonical list
    // before selecting the receipt, so we never invent a second, optimistic piece.
    if (receipt && !hiddenDraft && ticketEnabled(modules, receipt.kind)) {
      if (receipt.kind === "idea" && ideas.some((t) => t.id === receipt.id)) {
        showIdea(receipt.id);
        arrive(receipt);
        confirm(null);
        return;
      }
      const id = receipt.project_id;
      const group = id ? byProject.get(id) : undefined;
      const i = group?.findIndex((t) => t.id === receipt.id) ?? -1;
      if (id && i >= 0 && projects.some((p) => p.id === id)) {
        inspect(receipt.id, {
          ...place,
          project: !prefs.groupByProject && !place.project ? null : id,
          station: undefined,
          query: undefined,
          piece: receipt.id,
          projectsPage: platforms.locate(id),
          piecesPage: Math.floor(i / capacity),
          trigger: "bench-project-" + receipt.id,
        });
        arrive(receipt);
        confirm(null);
        attention.touch();
        return;
      }
    }
    if (place.project && !placing && !gallery && !project) {
      back();
      nav.tell("This project is no longer available.");
      nav.focus.current = "bench-field";
      return;
    }
    if (
      (idea && ideaIndex < 0) ||
      (peek &&
        !idea &&
        (!selected ||
          (overview.data &&
            !need &&
            !peek.decision &&
            !peek.related &&
            // A ticket aging off the line can still be read in an open card.
            !(prefs.done && selected.state === "done") &&
            !byProject.get(selected.project_id ?? -1)?.some((t) => t.id === peek.id))))
    )
      removed();
  });
  React.useLayoutEffect(() => {
    reconcile();
  }, [
    tickets.data,
    repositories.data,
    overview.data,
    receipt,
    hiddenDraft,
    prefs.drafts,
    prefs.done,
    modules,
    placing,
    idea,
    gallery,
    peek,
  ]);
  React.useEffect(() => {
    if (!arrival) return;
    const timeout = setTimeout(() => arrive(null), 2200);
    return () => clearTimeout(timeout);
  }, [arrival]);
  const message = pending
    ? failed.length
      ? "Couldn’t load the factory"
      : "Loading the factory…"
    : station && !page.all.length && !writing
      ? place.query
        ? "No matching tickets"
        : "No tickets at this station."
      : !page.all.length && !writing
        ? gallery
          ? "Start with a thought below."
          : project || all.length || rows.some((t) => t.state === "done" && t.kind !== "idea")
            ? "No tickets match these filters."
            : projects.length
              ? "Describe your first ticket below."
              : Sketch
                ? "Start with an idea or add a project in Setup."
                : "Add a project in Setup to get started."
        : undefined;

  return (
    <>
      <div className="bench-tools">
        {projects.length > 1 && !gallery && !placing && !writing && (
          <button
            type="button"
            role="switch"
            aria-checked={prefs.groupByProject}
            className="bench-group"
            onClick={regroup}
          >
            <i />
            Group by project
          </button>
        )}
        {shownProjects.length > 10 && !gallery && !writing && (
          <SearchSelect
            size="chip"
            title="Find project"
            search="Search projects"
            value={String(project?.id ?? "all")}
            options={[
              { value: "all", label: "All projects" },
              ...shownProjects.map((p) => ({ value: String(p.id), label: p.name })),
            ]}
            onChange={(v) => (v === "all" ? back() : openProject(Number(v)))}
          />
        )}
        {!gallery && !writing && <PhaseOptions work={work} bench count={(s) => all.filter((t) => t.state === s).length} />}
      </div>
      <section
        className="bench"
        aria-label="Bench"
        tabIndex={-1}
        {...attention.events}
        onPointerLeave={() => {
          pointer.current.x = pointer.current.y = 0;
        }}
        onPointerMove={(e) => {
          if (attention.motion && e.pointerType !== "touch") {
            const bounds = e.currentTarget.getBoundingClientRect();
            pointer.current.x = (2 * (e.clientX - bounds.left)) / bounds.width - 1;
            pointer.current.y = (2 * (e.clientY - bounds.top)) / bounds.height - 1;
          }
          if (
            e.pointerType === "mouse" &&
            Math.abs(e.movementX) + Math.abs(e.movementY) > 2 &&
            e.timeStamp - movement.current > 200
          ) {
            movement.current = e.timeStamp;
            attention.reset();
          }
        }}
        onKeyDown={(e) => {
          if (
            station &&
            ticketIndex >= 0 &&
            !(e.target as Element).closest("input,textarea,select,[contenteditable]") &&
            (e.key === "ArrowLeft" || e.key === "ArrowRight")
          ) {
            const next = ticketIndex + (e.key === "ArrowLeft" ? -1 : 1);
            if (ticketIds[next] !== undefined) {
              e.preventDefault();
              stepTicket(next);
            }
          }
          if (
            e.key === "Escape" &&
            !writing &&
            !placing &&
            !e.defaultPrevented &&
            !attention.hidden &&
            !(e.target as Element).closest("input,textarea")
          ) {
            if (full) setFull(false);
            else if (peek) close();
            else if (receipt) confirm(null);
            else if (station) leaveStation();
            else if (highlight || hoverProject) clearHighlight();
            else if (project && projects.length > 1) back();
          }
        }}
      >
        {station && !writing && (
          <StationTools
            name={[project?.name, draftsOnly ? "Drafts" : stationName[station]].filter(Boolean).join(" · ")}
            query={place.query ?? ""}
            total={ticketIds.length}
            start={page.page * capacity + 1}
            end={page.page * capacity + page.visible.length}
            page={page.page}
            pages={page.pages}
            onQuery={(query) => go({ query, piecesPage: 0 })}
            onPage={(piecesPage) => go({ piecesPage })}
            back={leaveStation}
          />
        )}
        {!station && project && !writing && (
          <header className="bench-header">
            {projects.length > 1 ? (
              <button id="bench-back" className="bench-back" aria-label="Back to all projects" onClick={back}>
                <ArrowLeft size={15} />
                <span>{project.name}</span>
              </button>
            ) : (
              <span className="bench-back">
                <span>{project.name}</span>
              </span>
            )}
          </header>
        )}
        <div className="bench-surface" data-enlarged={enlarged || undefined}>
          {onLine && !writing && tiles.length > 0 && (
            <button
              type="button"
              className="bench-zoom"
              aria-label={zoomLabel}
              title={zoomLabel}
              onClick={() => enlarge(!enlarged)}
            >
              {enlarged ? <ZoomOut size={17} /> : <ZoomIn size={17} />}
            </button>
          )}
          <Stage
            mode={mode}
            groups={onLine && !writing && !station ? drawing : undefined}
            onStation={openStation}
            scope={scope}
            combined={combined}
            highlight={combined ? (hoverProject ?? highlight) : undefined}
            onCapacity={setCapacity}
            hidden={attention.hidden}
            motion={attention.motion}
            awake={attention.awake}
            pointer={pointer.current}
            onFold={attention.toggleMark}
            tiles={writing ? [] : tiles}
            typing={editing}
            depth={depth}
            target={mode === "projects" ? (selected?.project_id ?? null) : (idea ?? peek?.id ?? null)}
            onSelect={select}
            message={message}
            color={project ? tint(project.id) : undefined}
            arrival={arrival?.id}
            ticketIds={snapshotIds}
            handoff={arrival?.kind === "plan"}
            sketch={extension?.drawSketch}
            noteCount={sketch?.comments.length}
            complete={writing ? depth > 0.75 : sketch?.state === "done"}
            fresh={fresh}
            onPoint={attention.touch}
            onNeed={
              onLine || placing || gallery
                ? undefined
                : (id) => {
                    const n = needs.find((n) => n.project_id === id);
                    if (n) jump(n, "bench-need-" + id);
                  }
            }
          />
          {combined && !station && !writing && shownProjects.length > 0 && (
            <ProjectKey
              projects={shownProjects.map((p) => ({
                id: p.id,
                name: p.name,
                color: tint(p.id),
                count: byProject.get(p.id)?.length ?? 0,
              }))}
              locked={highlight}
              onLock={lock}
              onPreview={highlightProject}
            />
          )}
          {!onLine && !writing && page.pages > 1 && (
            <div className="bench-pages">
              <button
                aria-label={"Previous " + noun}
                disabled={page.prior === undefined}
                onClick={() => go({ [gallery ? "ideasPage" : "projectsPage"]: page.prior })}
              >
                <ArrowLeft size={14} />
              </button>
              {page.ordinal + 1} / {page.pages}
              <button
                aria-label={"Next " + noun}
                disabled={page.next === undefined}
                onClick={() => go({ [gallery ? "ideasPage" : "projectsPage"]: page.next })}
              >
                <ArrowRight size={14} />
              </button>
            </div>
          )}
        </div>
        <div className="bench-dock">
          <CardStack value={{ full, setFull, stack }}>
          {!connected && !pending && failed.length === 0 && (
            <p className="bench-message" role="status">
              Reconnecting. Activity may be out of date.
            </p>
          )}
          {failed.length > 0 && (
            <p className="bench-message" role="status">
              Some information may be out of date.{" "}
              <button onClick={() => failed.forEach((s) => s.reload())}>Retry</button>
            </p>
          )}
          {idea && sketch && detail.error && (
            <p role="status" className="bench-message">
              Couldn’t refresh this idea. <button onClick={detail.reload}>Retry</button>
            </p>
          )}
          {moved && <Follow station={destination} follow={() => openStation(destination, "follow")} />}
          {nav.notice && (
            <p role="status" className="bench-message">
              {nav.notice}
            </p>
          )}
          {idea && Sketch ? (
            sketch ? (
              <Sketch
                key={idea}
                signed={signed}
                ticket={sketch}
                onClose={() => close()}
                nav={cardNav}
                need={need}
                onNext={nextDecision ? () => jump(nextDecision) : undefined}
                stale={!trusted || !!detail.error || !!overview.stale || !!overview.error || !!tickets.stale || !!tickets.error}
                onInspect={showRelated}
                onChanged={() => {
                  refresh();
                  detail.reload();
                }}
                onPlan={created}
              />
            ) : selected ? (
              <BenchCard
                row={selected}
                status={ticketStateLabel(selected.state)}
                onClose={() => close()}
                nav={cardNav}
              >
                {detail.error ? <button onClick={detail.reload}>Retry loading idea</button> : <p>Loading idea…</p>}
              </BenchCard>
            ) : null
          ) : preview ? (
            <Preview
              key={preview.id + "/" + (peek?.decision ?? "")}
              nav={cardNav}
              decision={peek?.decision}
              onShowDrafts={savedDraft ? () => work.change({ drafts: true }) : undefined}
              onNext={nextDecision ? () => jump(nextDecision) : undefined}
              onChanged={refresh}
              onIdea={Sketch ? showIdea : undefined}
              onDependency={showRelated}
              ready={ready}
              stale={!trusted || !!overview.stale || !!overview.error || !!tickets.stale || !!tickets.error}
              row={preview}
              signed={signed}
              pinned={!!peek?.pinned}
              timed={!attention.hold}
              epoch={attention.epoch}
              need={need}
              onClose={savedDraft ? clearReceipt : () => close()}
              onPin={nav.pin}
              onRemoved={savedDraft ? clearReceipt : removed}
            />
          ) : receipt && ticketEnabled(modules, receipt.kind) ? (
            <BenchCard row={receipt} status={ticketStateLabel(receipt.state)} onClose={() => confirm(null)}>
              <p role="status">Saved.</p>
            </BenchCard>
          ) : (
            <>
              {!placing && !writing && (
                <Decisions items={queue} page={queuePage} onPage={setQueuePage} onSelect={jump} />
              )}
              <Composer
                signed={signed}
                projects={projects}
                projectId={project?.id ?? place.project}
                opened={place.project}
                ready={ready}
                onCreated={created}
                onStage={(s, n) => {
                  setStage(s);
                  setDepth(n);
                }}
                chosen={chosen}
                onChosen={() => choose(null)}
              />
            </>
          )}
          </CardStack>
        </div>
      </section>
    </>
  );
}
