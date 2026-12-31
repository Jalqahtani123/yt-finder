import { AppWindow, Blocks, FlaskConical, ListChecks, Map as MapIcon, Puzzle, Radar, Send, Settings2, type LucideIcon } from "lucide-react";
import type { MessageKey } from "../lib/i18n";

export const NAV: { to: string; label: MessageKey; icon: LucideIcon; mobile?: MessageKey }[] = [
  { to: "/", label: "common.nav.home", icon: Radar, mobile: "common.nav.short.home" },
  { to: "/queue", label: "common.nav.queue", icon: ListChecks, mobile: "common.nav.short.queue" },
  { to: "/map", label: "common.nav.map", icon: MapIcon, mobile: "common.nav.map" },
  { to: "/browser", label: "common.nav.browser", icon: AppWindow },
  { to: "/outreach", label: "common.nav.outreach", icon: Send, mobile: "common.nav.outreach" },
  { to: "/learning", label: "common.nav.learning", icon: FlaskConical, mobile: "common.nav.short.learning" },
  { to: "/plugins", label: "common.nav.plugins", icon: Puzzle },
  { to: "/integrations", label: "common.nav.integrations", icon: Blocks },
  { to: "/settings", label: "common.nav.settings", icon: Settings2 },
];
