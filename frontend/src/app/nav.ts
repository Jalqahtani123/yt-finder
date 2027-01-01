import { AppWindow, Blocks, FlaskConical, ListChecks, Map as MapIcon, Puzzle, Radar, Send, Settings2, type LucideIcon } from "lucide-react";
import type { Badges } from "../lib/badges";
import type { MessageKey } from "../lib/i18n";

export interface NavItem {
  to: string;
  label: MessageKey;
  icon: LucideIcon;
  /** Press G, then this. */
  chord: string;
  count?: keyof Omit<Badges, "browser">;
  /** A shorter name for the tab bar of a phone. Only these four are in it. */
  tab?: MessageKey;
}

export const NAV_GROUPS: { id: "discover" | "act" | "extend"; items: NavItem[] }[] = [
  {
    id: "discover",
    items: [
      { to: "/", label: "common.nav.home", icon: Radar, chord: "d", tab: "common.nav.short.home" },
      { to: "/queue", label: "common.nav.queue", icon: ListChecks, chord: "q", count: "pending", tab: "common.nav.short.queue" },
      { to: "/map", label: "common.nav.map", icon: MapIcon, chord: "m", tab: "common.nav.map" },
      { to: "/browser", label: "common.nav.browser", icon: AppWindow, chord: "b" },
    ],
  },
  {
    id: "act",
    items: [
      { to: "/outreach", label: "common.nav.outreach", icon: Send, chord: "o", count: "drafts", tab: "common.nav.outreach" },
      { to: "/learning", label: "common.nav.learning", icon: FlaskConical, chord: "l" },
    ],
  },
  {
    id: "extend",
    items: [
      { to: "/plugins", label: "common.nav.plugins", icon: Puzzle, chord: "p" },
      { to: "/integrations", label: "common.nav.integrations", icon: Blocks, chord: "i" },
    ],
  },
];
export const SETTINGS: NavItem = { to: "/settings", label: "common.nav.settings", icon: Settings2, chord: "s" };
export const NAV: NavItem[] = [...NAV_GROUPS.flatMap((group) => group.items), SETTINGS];
