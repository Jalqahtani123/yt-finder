import { AppWindow, Blocks, FlaskConical, ListChecks, Puzzle, Radar, Send, Settings2, type LucideIcon } from "lucide-react";
import type { MessageKey } from "../lib/i18n";

export const NAV: { to: string; label: MessageKey; icon: LucideIcon; mobile?: boolean }[] = [
  { to: "/", label: "common.nav.home", icon: Radar, mobile: true },
  { to: "/queue", label: "common.nav.queue", icon: ListChecks, mobile: true },
  { to: "/browser", label: "common.nav.browser", icon: AppWindow },
  { to: "/outreach", label: "common.nav.outreach", icon: Send, mobile: true },
  { to: "/learning", label: "common.nav.learning", icon: FlaskConical, mobile: true },
  { to: "/plugins", label: "common.nav.plugins", icon: Puzzle },
  { to: "/integrations", label: "common.nav.integrations", icon: Blocks },
  { to: "/settings", label: "common.nav.settings", icon: Settings2 },
];
