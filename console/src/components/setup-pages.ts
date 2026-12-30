/* The Settings menu and the additional destinations reachable by search or a saved link. */
import {
  BlocksIcon, GaugeIcon, GlobeIcon, HardDriveIcon, HistoryIcon, InfoIcon, KeyRoundIcon,
  FolderIcon, RouteIcon, SlidersHorizontalIcon, WebhookIcon, type LucideIcon,
} from "lucide-react";
import { installed } from "../lib/modules";

export type SetupCount = "projects" | "accounts" | "machines";
export type SetupMark = "newer";
export type SetupPage = { to: string; label: string; icon: LucideIcon; count?: SetupCount; mark?: SetupMark; words?: string };

const contributions = (group: string) =>
  installed.flatMap(({ setup }) => setup?.group === group ? [setup] : []);

export const SETUP_PROJECTS = "/setup/projects";
export const SETUP_PROVIDERS = "/setup/providers";
export const SETUP_ROUTING = "/setup/model-routing";
export const SETUP_ABOUT = "/setup/about";
export const INTEGRATIONS = "/setup/integrations";
export const TOKENS = INTEGRATIONS + "/tokens";

const modules = { to: "/setup/modules", label: "Modules", icon: BlocksIcon, words: "built-in enable disable configure" };

export const setupGroups = () => [
  {
    name: "Preferences",
    pages: contributions("Preferences"),
  },
  {
    name: "Projects & agents",
    pages: [
      { to: SETUP_PROJECTS, label: "Projects", icon: FolderIcon, count: "projects",
        words: "repositories add rename safety floor issues setup script image prepare rebuild environment variables" },
      { to: SETUP_ROUTING, label: "Model routing", icon: RouteIcon,
        words: "default agent default model reasoning difficulty assess classification automatic order allowance simple normal hard premium" },
      { to: SETUP_PROVIDERS, label: "Providers", icon: KeyRoundIcon, count: "accounts",
        words: "accounts credentials sign in api key allowance" },
      ...contributions("Projects"),
    ],
  },
  {
    name: "Factory",
    pages: [
      { to: "/setup/general", label: "General", icon: SlidersHorizontalIcon, words: "settings pause queue slots" },
      modules,
      { to: "/setup/limits", label: "Limits", icon: GaugeIcon,
        words: "settings minutes turn job after the merge image build memory processors processes" },
      { to: "/setup/storage", label: "Storage", icon: HardDriveIcon,
        words: "settings cleanup clean up now sizes disk room working copies images build cache days" },
      { to: "/setup/history", label: "Settings history", icon: HistoryIcon, words: "settings changes" },
    ],
  },
  {
    name: "Connections & access",
    pages: [
      ...contributions("Connections"),
      { to: INTEGRATIONS, label: "Integrations", icon: WebhookIcon, words: "outbound events webhooks address signing secret" },
      { to: "/setup/public-address", label: "Public address", icon: GlobeIcon },
    ],
  },
  {
    name: "Foreman",
    pages: [
      { to: SETUP_ABOUT, label: "About", icon: InfoIcon, mark: "newer",
        words: "version newer updates update release commit build" },
    ],
  },
] as const satisfies readonly { name: string; pages: readonly SetupPage[] }[];

export type SetupName = ReturnType<typeof setupGroups>[number]["pages"][number]["label"];

export const setupPages = (): readonly SetupPage[] => [
  ...setupGroups().flatMap((group) => [...group.pages]),
  ...contributions("Modules"),
  { to: TOKENS, label: "API tokens", icon: KeyRoundIcon, words: "bearer access read write revoke" },
];

/** Keep the parent highlighted for a project, an integration tab or a module's own screen. */
export const setupPageAt = (path: string): SetupPage | undefined =>
  contributions("Modules").some((page) => page.to === path) ? modules :
    setupPages().find((page) => path === page.to || path.startsWith(page.to + "/"));
