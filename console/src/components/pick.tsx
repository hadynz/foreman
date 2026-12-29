/* The picker: one button that says what work will run with (the agent, its model and its reasoning level, or that
   nothing is picked), and one popup (a sheet on a phone) to change all three together. Only preferences are
   kept here. `onChoose` gets the new pick, or null for none. If it refuses, its words stay in the dialog.
   `inline`: the button alone, for a row that names it already (`components/setting-row`). */
import * as React from "react";
import { ChevronDownIcon, ChevronRightIcon, PlusIcon, StarIcon } from "lucide-react";
import { difficulties, type AgentInfo, type Difficulty, type Picked, type TicketChoice } from "../lib/api";
import { SelectField } from "./fields";
import { useFormStack } from "./setup";
import { levelLabel, levels, modelLabel, pickSays, setUp } from "../lib/picks";
import { ModelLabel } from "./model-label";
import { ProviderIcon } from "./provider-icon";
import { modelKey, readPreferences, savePreferences } from "../lib/pick-preferences";
import { usePopupPosition } from "../lib/use-popup-position";
import { useRequest } from "../lib/use-request";
import { cn } from "../lib/utils";
import { Alert } from "./ui/alert";
import { Button } from "./ui/button";
import { Input } from "./ui/input";
import { OptionItem, OptionList, OptionSearch } from "./ui/option-list";
import {
  ResponsiveDialog, ResponsiveDialogBody, ResponsiveDialogContent, ResponsiveDialogFooter,
  ResponsiveDialogTitle, ResponsiveDialogTrigger,
} from "./ui/responsive-dialog";

const OWN = ":own:";
const FAVOURITES = "favourites";
const SHORT_LIST = 4;

export const automatic: TicketChoice = { pick: null, difficulty: null, routing_agent: null };

export function TicketPicker({ value, onChoose, ...props }: {
  agents: AgentInfo[]; value: TicketChoice; fallback?: Picked | null;
  disabled?: boolean; error?: string | null; hint?: string;
  onChoose: (choice: TicketChoice) => void | Promise<void>;
}) {
  return <PickButton {...props} label="Agent" note={props.fallback !== undefined ? "next turn" : undefined}
                     ticket={value} value={value.pick}
                     onChoose={(pick, difficulty, routing_agent) => onChoose({ pick, difficulty, routing_agent })} />;
}

export function PickButton({
  label, note, hint, agents, value, fallback, none = "Default", noneMeans = "Nothing is picked, so the default is used.",
  clear = "Use the default", onChoose, error, disabled, inline, ticket, adding, onOpen,
}: {
  label: string; note?: string;            // the words above the button, as for any field
  hint?: string;                           // a line under the button saying what the pick is for
  inline?: boolean;                        // only the button: the words are beside it already
  onOpen?: () => void;
  adding?: { mappings: Record<string, Picked>; clear: (agent: string) => Promise<void> };
  agents: AgentInfo[];
  value: Picked | null;
  fallback?: Picked | null;                // the pick inherited when the ticket has none of its own
  none?: string;                           // what the button says with no pick
  noneMeans?: string;                      // the same, as a sentence in the dialog
  clear?: string;                          // the button that clears the pick
  ticket?: TicketChoice;                    // tickets can also follow a route instead of using an exact model
  onChoose: (pick: Picked | null, difficulty: Difficulty | null, provider: string | null) => void | Promise<void>;
  error?: string | null;                   // a refusal of the pick that came after the dialog closed
  disabled?: boolean;
}) {
  const id = React.useId();
  const [open, setOpen] = React.useState(false);
  const trigger = React.useRef<HTMLButtonElement>(null);
  const popup = usePopupPosition(open, trigger, 560, 500, 380);
  const initial = !ticket || value ? "exact" : ticket.difficulty ?? "automatic";
  const [mode, setMode] = React.useState<Difficulty | "automatic" | "exact">(initial);
  const [only, setOnly] = React.useState(ticket?.routing_agent ?? null);
  const [draft, setDraft] = React.useState<Picked | null>(value);
  const [query, setQuery] = React.useState("");
  const [custom, setCustom] = React.useState(false);
  const [filter, setFilter] = React.useState("");
  const [expanded, setExpanded] = React.useState(false);
  const [preferences, setPreferences] = React.useState(readPreferences);
  const list = React.useRef<HTMLDivElement>(null);
  const save = useRequest();
  useFormStack(open, () => opened(false));
  const current = value ?? fallback;
  // `agents` names every provider, for a saved pick's words. Only those set up are offered, along with the
  // provider of what is saved already, so that it can still be read and changed.
  const offered = agents.filter((a) => setUp(a) || a.name === current?.agent || a.name === ticket?.routing_agent);

  const agent = agents.find((a) => a.name === draft?.agent);
  const typed = draft?.model?.trim() || null; // a model typed by hand is saved without the spaces around it
  const exact = mode === "exact";
  const sameRoute = mode === initial && only === (ticket?.routing_agent ?? null);
  const same = draft?.agent === value?.agent && typed === (value?.model ?? null) && (draft?.level ?? null) === (value?.level ?? null);

  function initialPick(provider: AgentInfo) {
    return adding?.mappings[provider.name] ?? { agent: provider.name, model: null, level: null };
  }

  function opened(next: boolean) {
    if (save.busy) return;
    if (next) {
      onOpen?.();
      const saved = readPreferences();
      for (const mapped of Object.values(adding?.mappings ?? {})) {
        saved.levels[modelKey(mapped.agent, mapped.model)] = mapped.level;
      }
      if (current) saved.levels[modelKey(current.agent, current.model)] = current.level;
      setPreferences(saved);
      setMode(initial);
      setOnly(ticket?.routing_agent ?? null);
      const start = adding && offered.length ? initialPick(offered[0]) : current;
      setDraft(start ?? null);
      const catalogue = agents.find((a) => a.name === start?.agent)?.models;
      setCustom(Boolean(start?.model && !catalogue?.some((m) => m.id === start.model)));
      setFilter(start?.agent ?? offered[0]?.name ?? "");
      setExpanded(false);
      setQuery("");
      save.setError(null);
    }
    setOpen(next);
  }

  const choose = (pick: Picked | null, difficulty: Difficulty | null = null) => save.run(async () => {
    if (adding && !pick && draft) await adding.clear(draft.agent);
    else await onChoose(pick, difficulty, difficulty ? only : null);
    if (pick) savePreferences({ ...preferences, levels: {
      ...preferences.levels, [modelKey(pick.agent, pick.model)]: pick.level,
    } });
    setOpen(false);
  });

  function select(provider: AgentInfo, model: string | null, byHand = false) {
    // Typing can pass through a listed name on the way to a longer custom ID.
    setCustom(byHand);
    const remembered = preferences.levels[modelKey(provider.name, model?.trim() || null)];
    const level = remembered && levels(provider, model?.trim() || null).includes(remembered) ? remembered : null;
    setDraft({ agent: provider.name, model, level });
  }

  function toggleStar(key: string) {
    const next = { ...preferences, stars: preferences.stars.includes(key)
      ? preferences.stars.filter((star) => star !== key) : [...preferences.stars, key] };
    setPreferences(next);
    savePreferences({ ...readPreferences(), stars: next.stars });
  }

  const provider = offered.find((a) => a.name === filter);
  const q = query.trim().toLowerCase();
  const models = offered.flatMap((a) => {
    if (filter !== FAVOURITES && a !== provider) return [];
    const all = [{ id: null, label: "Default model" }, ...a.models];
    // A saved alias stays in the summary. Only offer the provider's current models here.
    return all.map((m) => ({ ...m, provider: a, key: modelKey(a.name, m.id) }));
  }).filter((m) => (filter !== FAVOURITES || preferences.stars.includes(m.key)) &&
    (!q || m.label.toLowerCase().includes(q) || m.id?.toLowerCase().includes(q)));
  const selected = agent && modelKey(agent.name, typed);
  const canExpand = !q && provider && provider.models.length > SHORT_LIST;
  const visible = canExpand && !expanded
    ? models.filter((m, i) => i <= SHORT_LIST || m.key === selected)
    : models;
  const supported = agent ? levels(agent, typed) : [];
  const recommended = agent?.models.find((m) => m.id === typed)?.default_level;
  const restriction = ticket?.routing_agent;
  const providerLabel = agents.find((a) => a.name === restriction)?.label ?? restriction;
  const routeLabel = ticket && initial !== "exact"
    ? [levelLabel(initial), providerLabel ? providerLabel + " only" : null].filter(Boolean).join(" · ")
    : null;
  const says = [routeLabel, current && pickSays(current, agents)].filter(Boolean).join(" · ") || none;
  const canClear = adding ? agent && adding.mappings[agent.name] : !ticket && value;
  return (
    <div className={inline ? "min-w-0" : undefined}>
      {!inline && (
        <p id={`${id}-label`} className="mb-1 text-sm leading-5 font-medium">
          {label}{note && <span className="font-normal text-muted-foreground"> ({note})</span>}
        </p>
      )}
      <ResponsiveDialog open={open} onOpenChange={opened}>
        <ResponsiveDialogTrigger asChild>
          {adding ? (
            <Button ref={trigger} aria-label={label} disabled={disabled} variant="outline" size="sm"
                    className="relative h-7 gap-1 px-2 text-xs text-muted-foreground after:absolute after:-inset-y-2 after:inset-x-0 sm:gap-1 sm:px-1.5 sm:after:hidden">
              <PlusIcon className="size-3" aria-hidden />Add
            </Button>
          ) : (
            <Button ref={trigger} variant="ghost" disabled={disabled}
                    {...(inline ? { "aria-label": `${label}: ${says}` } : { "aria-labelledby": `${id}-label ${id}-value` })}
                    aria-describedby={!inline && hint ? `${id}-hint` : undefined}
                    className="h-auto min-h-11 max-w-full justify-start px-2 py-1.5 text-left font-normal sm:h-auto sm:min-h-8 sm:px-2">
              <span id={`${id}-value`} className="flex min-w-0 flex-wrap items-center gap-x-2 gap-y-1 whitespace-normal">
                {routeLabel && <span>{routeLabel}</span>}
                {current ? <ModelLabel pick={current} agents={agents} /> : !routeLabel && none}
              </span>
              <ChevronDownIcon className="text-muted-foreground" aria-hidden />
            </Button>
          )}
        </ResponsiveDialogTrigger>
        <ResponsiveDialogContent popup={popup} aria-describedby={undefined}>
          <ResponsiveDialogTitle className="sr-only">{label}</ResponsiveDialogTitle>
          <ResponsiveDialogBody className="space-y-2 sm:px-2">
            {ticket && (
              <div className="grid gap-3 sm:grid-cols-2">
                <SelectField label="Routing" value={mode}
                             onChange={(next) => { setMode(next as typeof mode); setOnly(null); save.setError(null); }}
                             options={[{ value: "automatic", label: "Automatic" },
                               ...difficulties.map((d) => ({ value: d, label: levelLabel(d) })),
                               { value: "exact", label: "Exact model" }]} />
                {!exact && mode !== "automatic" && (
                  <SelectField label="Provider" value={only ?? OWN}
                               onChange={(name) => { setOnly(name === OWN ? null : name); save.setError(null); }}
                               options={[{ value: OWN, label: "Use model routing" },
                                 ...offered.map((a) => ({ value: a.name, label: a.label })),
                                 ...(only && !offered.some((a) => a.name === only)
                                   ? [{ value: only, label: agents.find((a) => a.name === only)?.label ?? only }] : [])]} />
                )}
              </div>
            )}
            {!exact ? (
              <p className="text-sm text-muted-foreground">
                {mode === "automatic" ? "Foreman can assess implementation tickets when work starts. Premium always requires a manual choice."
                  : only ? "Wait for this provider if it cannot run. Its mapping for this difficulty is required."
                  : "Foreman uses the routing mode and providers saved for this difficulty."}
              </p>
            ) : offered.length === 0 ? (
              <p className="text-sm text-muted-foreground">
                {agents.length === 0 ? "This factory has no agent to pick."
                  : "No provider has an account yet. Add one under Settings → Providers."}
              </p>
            ) : (
              <div className="overflow-hidden rounded-md border border-border sm:grid sm:grid-cols-[auto_minmax(0,1fr)_11rem]">
                <div role="group" aria-label="Providers" className="flex gap-1 overflow-x-auto border-b border-border bg-muted/40 p-1 sm:flex-col sm:border-r sm:border-b-0">
                  <Button size="icon" variant={filter === FAVOURITES ? "secondary" : "ghost"} aria-label="Favourites"
                          title="Favourites" aria-pressed={filter === FAVOURITES} onClick={() => { setFilter(FAVOURITES); setQuery(""); }}>
                    <StarIcon className={cn("size-4", filter === FAVOURITES && "fill-current text-warn")} aria-hidden />
                  </Button>
                  {offered.map((a) => (
                    <Button key={a.name} size="icon" variant={filter === a.name ? "outline" : "ghost"}
                            aria-label={a.label} title={a.label} aria-pressed={filter === a.name}
                            onClick={() => {
                              setFilter(a.name);
                              setExpanded(false);
                              setQuery("");
                              if (draft?.agent !== a.name) {
                                if (adding) {
                                  const next = initialPick(a);
                                  setDraft(next);
                                  setCustom(Boolean(next.model && !a.models.some((m) => m.id === next.model)));
                                } else select(a, null);
                              }
                            }}>
                      <ProviderIcon name={a.name} />
                    </Button>
                  ))}
                </div>
                <div className="min-w-0">
                  <OptionSearch value={query} onChange={(e) => setQuery(e.target.value)}
                                placeholder={provider ? "Search " + provider.label + " models" : "Search favourites"}
                                aria-label="Search models" onKeyDown={(e) => {
                                  if (e.key === "ArrowDown" || e.key === "Enter") {
                                    e.preventDefault();
                                    const first = list.current?.querySelector<HTMLButtonElement>('[role="radio"]');
                                    first?.focus();
                                    if (e.key === "Enter") first?.click();
                                  }
                                }} />
                  <OptionList ref={list} aria-label="Model" className="max-h-[30dvh] overflow-y-auto p-1 sm:max-h-[min(14rem,35dvh)]"
                              value={selected ?? ""} onValueChange={(key) => {
                                const m = models.find((item) => item.key === key);
                                if (m) select(m.provider, m.id);
                              }}>
                    {visible.map((m) => {
                      const starred = preferences.stars.includes(m.key);
                      const name = filter === FAVOURITES ? m.provider.label + " · " + m.label : m.label;
                      return (
                        <div key={m.key} className="flex items-center gap-1">
                          <OptionItem value={m.key} aria-label={name} className="min-w-0 flex-1">
                            <span className="mr-2 inline-block align-middle"><ProviderIcon name={m.provider.name} /></span>
                            {m.label}
                          </OptionItem>
                          {m.id && (
                            <Button size="icon" variant="ghost" className="text-muted-foreground"
                                    aria-label={starred ? "Remove " + name + " from favourites" : "Add " + name + " to favourites"}
                                    onClick={() => toggleStar(m.key)}>
                              <StarIcon aria-hidden className={cn("size-4", starred && "fill-current text-warn")} />
                            </Button>
                          )}
                        </div>
                      );
                    })}
                    {!models.length && <p className="px-2 py-3 text-sm text-muted-foreground">
                      {filter === FAVOURITES && !q ? "Star a model to see it here." : "No model matches."}
                    </p>}
                  </OptionList>
                  {provider && (canExpand || provider.source) && (
                    <div className="flex flex-wrap items-center justify-between gap-1 px-3 py-1.5 text-xs text-muted-foreground">
                      {canExpand && (
                        <button type="button" className="cursor-pointer py-1 text-sm hover:text-foreground"
                                aria-expanded={expanded} onClick={() => setExpanded(!expanded)}>
                          <ChevronRightIcon aria-hidden className={cn("mr-1 inline size-3.5", expanded && "rotate-90")} />
                          {expanded ? "Show fewer" : "Show more"}
                        </button>
                      )}
                      {provider.source && <span>{provider.source === "account" ? "From checked accounts" : "Suggested models"}</span>}
                    </div>
                  )}
                  {provider?.any_model && (
                    <div className="border-t border-border p-2">
                      <Input aria-label="Custom model" placeholder="Custom model" autoCapitalize="none" autoComplete="off"
                             spellCheck={false} value={custom && agent === provider ? draft?.model ?? "" : ""}
                             onChange={(e) => select(provider, e.target.value || null, true)} />
                    </div>
                  )}
                </div>
                <div className="border-t border-border p-2 sm:border-t-0 sm:border-l">
                  <div className="mb-2 flex flex-wrap items-baseline justify-between gap-1 border-b border-border px-2 pb-2">
                    <span className="text-sm font-medium">Reasoning</span>
                    {agent && typed && <span className="break-all text-xs text-muted-foreground">{modelLabel(agent, typed)}</span>}
                  </div>
                  {draft && agent && supported.length > 0 ? (
                    <OptionList aria-label="Reasoning" value={draft.level ?? OWN} className="grid grid-cols-2 sm:flex"
                                onValueChange={(name) => {
                                  const level = name === OWN ? null : name;
                                  setPreferences({ ...preferences, levels: { ...preferences.levels, [modelKey(agent.name, typed)]: level } });
                                  setDraft({ ...draft, level });
                                }}>
                      <OptionItem value={OWN}>Default{recommended && " (" + levelLabel(recommended) + ")"}</OptionItem>
                      {supported.map((level) => <OptionItem key={level} value={level}>{levelLabel(level)}</OptionItem>)}
                    </OptionList>
                  ) : (
                    <p className="px-2 text-sm text-muted-foreground">{draft && agent ? "No reasoning settings." : "Select a model."}</p>
                  )}
                </div>
              </div>
            )}
            {exact && !draft && <p className="text-sm text-muted-foreground">{noneMeans}</p>}
            {exact && draft && !agent && (
              <p className="text-sm text-warn">This factory no longer has the agent “{draft.agent}”. Pick another.</p>
            )}
            {exact && draft && agent && <ModelLabel className="text-sm" pick={draft} agents={agents} />}
            {(save.error ?? error) && <Alert variant="destructive">{save.error ?? error}</Alert>}
          </ResponsiveDialogBody>
          <ResponsiveDialogFooter className="sm:gap-1.5 sm:px-2 sm:pt-0 sm:pb-2">
            {canClear && (
              <Button variant="ghost" className="sm:mr-auto" disabled={save.busy} onClick={() => choose(null)}>
                {clear}
              </Button>
            )}
            <Button variant="ghost" disabled={save.busy} onClick={() => setOpen(false)}>Cancel</Button>
            <Button busy={save.busy} disabled={exact ? !draft || !agent || same : sameRoute}
                    onClick={() => exact ? draft && choose({ ...draft, model: typed })
                      : choose(null, mode === "automatic" ? null : mode)}>
              {save.busy ? "Saving…" : adding ? "Add provider" : "Use this"}
            </Button>
          </ResponsiveDialogFooter>
        </ResponsiveDialogContent>
      </ResponsiveDialog>
      {!inline && hint && <p id={`${id}-hint`} className="mt-1 text-sm break-words text-muted-foreground">{hint}</p>}
      {error && !open && <Alert variant="destructive" className="mt-2">{error}</Alert>}
    </div>
  );
}
