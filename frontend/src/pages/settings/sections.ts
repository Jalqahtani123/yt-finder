import type { ComponentType } from "react";
import { Blacklist } from "./Blacklist";
import { Campaigns } from "./Campaigns";
import { Competitors } from "./Competitors";
import { Alerts, Features, WorkspaceProfile } from "./General";
import { Network } from "./Network";

/** Order here is the order in the menu. */
export const SECTIONS: { id: string; group: "scouting" | "promotion" | "system"; component: ComponentType; admin?: boolean }[] = [
  { id: "workspace", group: "scouting", component: WorkspaceProfile },
  { id: "campaigns", group: "scouting", component: Campaigns },
  { id: "competitors", group: "scouting", component: Competitors },
  { id: "network", group: "scouting", component: Network },
  { id: "blacklist", group: "scouting", component: Blacklist },
  { id: "features", group: "system", component: Features },
  { id: "alerts", group: "system", component: Alerts },
];
