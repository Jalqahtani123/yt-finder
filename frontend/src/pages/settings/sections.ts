import type { ComponentType } from "react";
import { Appearance } from "./Appearance";
import { Blacklist } from "./Blacklist";
import { Budget } from "./Budget";
import { Campaigns } from "./Campaigns";
import { Competitors } from "./Competitors";
import { DoNotContact } from "./DoNotContact";
import { Alerts, Features, WorkspaceProfile } from "./General";
import { Network } from "./Network";
import { Audit, Backups, Health } from "./System";
import { Team } from "./Team";
import { Tracking } from "./Tracking";

/** Order here is the order in the menu. */
export const SECTIONS: { id: string; group: "scouting" | "promotion" | "system"; component: ComponentType; admin?: boolean }[] = [
  { id: "workspace", group: "scouting", component: WorkspaceProfile },
  { id: "campaigns", group: "scouting", component: Campaigns },
  { id: "competitors", group: "scouting", component: Competitors },
  { id: "network", group: "scouting", component: Network },
  { id: "blacklist", group: "scouting", component: Blacklist },
  { id: "budget", group: "promotion", component: Budget },
  { id: "tracking", group: "promotion", component: Tracking, admin: true },
  { id: "dnc", group: "promotion", component: DoNotContact },
  { id: "appearance", group: "system", component: Appearance },
  { id: "features", group: "system", component: Features },
  { id: "alerts", group: "system", component: Alerts },
  { id: "team", group: "system", component: Team },
  { id: "backups", group: "system", component: Backups, admin: true },
  { id: "health", group: "system", component: Health, admin: true },
  { id: "audit", group: "system", component: Audit, admin: true },
];
