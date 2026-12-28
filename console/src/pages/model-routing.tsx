import * as React from "react";
import { api, difficulties, type Difficulty, type ModelRoute, type Picked, type SettingsAnswer } from "../lib/api";
import { levelLabel, routingModes, setUp } from "../lib/picks";
import { Link } from "../lib/router";
import { useLoaded } from "../lib/use-loaded";
import { useRequest } from "../lib/use-request";
import { Loaded } from "../components/loaded";
import { PickButton } from "../components/pick";
import { SavedSwitch, SettingRows } from "../components/setting-row";
import { settingSaver, Setup } from "../components/setup";
import { SETUP_PROVIDERS } from "../components/setup-pages";
import { asOwner, type Signed } from "../components/shell";
import { Alert } from "../components/ui/alert";
import { RowButton } from "../components/ui/row-button";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "../components/ui/select";

export function ModelRouting({ signed }: { signed: Signed }) {
  const answer = useLoaded(api.settings, signed.onSignedOut, ["settings", "accounts"]);
  const save = settingSaver(signed, answer.reload);
  return (
    <Setup page="Model routing"
           lead={"Choose how new conversations start. Most allowance left compares the lower of each account’s"
             + " five-hour and weekly percentages. Ties and missing readings use saved order."}>
      <Loaded from={answer}>
        {(data) => (
          <SettingRows className="max-w-160">
            {!data.agents.some(setUp) && (
              <p className="px-3 py-2 text-sm text-muted-foreground">
                No provider has an account yet.{" "}
                <Link to={SETUP_PROVIDERS + "?add"} className="text-primary underline">Add an account</Link>
                {" "}to choose its models here.
              </p>
            )}
            <div>
              <SavedSwitch label="Assess ticket difficulty" value={data.settings.classify_tickets}
                           onSave={(classify_tickets) => save({ classify_tickets })}
                           hint={"Automatic may send ticket text to the first eligible Simple provider in saved order,"
                             + " even if another provider does the work. This can use provider allowance."} />
              <details className="px-3 pb-2 text-sm text-muted-foreground">
                <summary className="cursor-pointer font-medium text-foreground">Which accounts can assess tickets?</summary>
                <p className="mt-1">
                  Claude Code accepts API keys and subscriptions. Codex API keys need a specific model in the Simple order.
                  Foreman skips ChatGPT subscriptions for assessment because it can’t disable all Codex tools with that sign-in.
                </p>
                <p className="mt-2">
                  If assessment is off, unavailable or fails, implementation from a completed plan in the same project
                  uses Normal. Other implementation uses Hard.
                </p>
              </details>
            </div>
            <Routes signed={signed} data={data} reload={answer.reload} />
          </SettingRows>
        )}
      </Loaded>
    </Setup>
  );
}

function Routes({ signed, data, reload }: { signed: Signed; data: SettingsAnswer; reload: () => void }) {
  // Use the saved route immediately. Restart background reads so an older response cannot undo it.
  const [routes, setRoutes] = React.useState(data.settings.model_routing);
  React.useEffect(() => setRoutes(data.settings.model_routing), [data.settings.model_routing]);
  const update = useRequest();
  const [saving, setSaving] = React.useState(false);
  const [editing, setEditing] = React.useState<Difficulty | null>(null);

  // Background refreshes may change the route while the shared picker is open.
  const openedRoute = React.useRef<ModelRoute | null>(null);

  function save(difficulty: Difficulty, route: ModelRoute, expected = routes[difficulty]) {
    return asOwner(signed, async () => {
      setSaving(true);
      try {
        const { settings } = await api.saveModelRoute(difficulty, expected, route);
        setRoutes(settings.model_routing);
      } finally {
        reload();
        setSaving(false);
      }
    });
  }

  return difficulties.map((difficulty) => {
    const title = levelLabel(difficulty);
    const route = routes[difficulty];
    const { order, mappings, mode = "order" } = route;
    // A provider with no account has nothing to offer. One already in the order stays, and says so.
    const available = data.agents.filter((a) => setUp(a) && !order.includes(a.name));
    function change(patch: Partial<ModelRoute>) {
      setEditing(difficulty);
      void update.run(() => save(difficulty, { ...route, ...patch }));
    }
    function move(index: number, offset: number) {
      const next = [...order];
      next.splice(index + offset, 0, ...next.splice(index, 1));
      change({ order: next });
    }
    function rememberRoute() {
      openedRoute.current = routes[difficulty];
    }
    function mapProvider(name: string, pick: Picked | null) {
      update.setError(null);
      const expected = openedRoute.current ?? routes[difficulty];
      const { order, mappings } = expected;
      const next = { ...mappings };
      if (pick) next[name] = pick;
      else delete next[name];
      const ordered = pick ? (order.includes(name) ? order : [...order, name]) : order.filter((a) => a !== name);
      return save(difficulty, { ...expected, mappings: next, order: ordered }, expected);
    }
    return (
      <section key={difficulty} aria-labelledby={`tier-${difficulty}`}
               className="grid grid-cols-[minmax(0,1fr)_auto] items-start gap-x-2 px-3 py-2 sm:grid-cols-[10rem_minmax(0,1fr)]">
        <div className="flex min-h-11 flex-wrap items-center gap-x-2 gap-y-1 sm:row-span-2 sm:min-h-8 sm:flex-col sm:items-start sm:justify-center">
          <div className="flex flex-wrap items-baseline gap-x-2">
            <h2 id={`tier-${difficulty}`} className="text-sm font-medium">{title}</h2>
            {difficulty === "premium" && <span className="text-xs text-muted-foreground">Manual only</span>}
          </div>
          {/* How to choose among providers says nothing while there are none. The saved choice is kept. */}
          {order.length > 0 && (
            <Select value={mode} disabled={saving}
                    onValueChange={(value) => change({ mode: value === "allowance" ? "allowance" : "order" })}>
              <SelectTrigger size="chip" aria-label={title + " routing"} className="gap-1 border-solid px-2 text-sm">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                {Object.entries(routingModes).map(([key, label]) => (
                  <SelectItem key={key} value={key}>{label}</SelectItem>
                ))}
              </SelectContent>
            </Select>
          )}
        </div>
        <div className="col-span-2 row-start-2 min-w-0 sm:col-span-1 sm:col-start-2 sm:row-start-1">
          {!order.length && <p className="flex min-h-8 items-center px-2 text-sm text-muted-foreground">No providers</p>}
          {order.map((name, index) => {
            const agent = data.agents.find((a) => a.name === name);
            const label = agent?.label ?? name;
            const actions = [
              { offset: -1, direction: "up" as const },
              { offset: 1, direction: "down" as const },
            ];
            return (
              <div key={name} className="flex items-center gap-1">
                <span className="w-4 shrink-0 text-center text-xs text-muted-foreground tabular-nums">{index + 1}</span>
                <div className="min-w-0 flex-1">
                  <PickButton inline onOpen={rememberRoute} label={title + " · " + label} agents={agent ? [agent] : []}
                              value={mappings[name] ?? null} clear="Clear mapping" disabled={saving}
                              onChoose={(pick) => mapProvider(name, pick)} />
                </div>
                {agent && !setUp(agent) && (
                  <span className="shrink-0 text-xs text-warn" title={`${label} has no account, so this entry is skipped.`}>
                    No account
                  </span>
                )}
                <div className="flex shrink-0 text-muted-foreground">
                  {actions.map(({ offset, direction }) => order[index + offset] && (
                    <RowButton key={direction} action={direction} label={`Move ${label} ${direction} in ${title}`}
                               disabled={saving} onClick={() => move(index, offset)} />
                  ))}
                  <RowButton action="unlist" label={`Remove ${label} from ${title}`}
                             hint="Remove from order and keep the saved model" disabled={saving}
                             onClick={() => change({ order: order.filter((a) => a !== name) })} />
                </div>
              </div>
            );
          })}
        </div>
        {available.length > 0 && (
          <div className="col-start-2 row-start-1 justify-self-end pt-2 sm:row-start-2 sm:justify-self-start sm:pt-0.5 sm:pl-7">
            <PickButton inline onOpen={rememberRoute} label={`Add provider to ${title}`} agents={available} value={null} disabled={saving}
                        adding={{ mappings, clear: (name) => mapProvider(name, null) }} clear="Clear mapping"
                        onChoose={(pick) => pick ? mapProvider(pick.agent, pick) : undefined} />
          </div>
        )}
        {editing === difficulty && update.error && <Alert className="col-span-full" variant="destructive">{update.error}</Alert>}
      </section>
    );
  });
}
