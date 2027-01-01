import type { ComponentType } from "react";
import { Appearance } from "./Appearance";
import { Blacklist } from "./Blacklist";
import { Budget } from "./Budget";
import { Campaigns } from "./Campaigns";
import { Competitors } from "./Competitors";
import { DoNotContact } from "./DoNotContact";
import { Alerts, Features, WorkspaceProfile } from "./General";
import type { SectionId } from "./list";
import { Network } from "./Network";
import { Audit, Backups, Health } from "./System";
import { Team } from "./Team";
import { Tracking } from "./Tracking";

export const PAGES: Record<SectionId, ComponentType> = {
  workspace: WorkspaceProfile,
  campaigns: Campaigns,
  competitors: Competitors,
  network: Network,
  blacklist: Blacklist,
  budget: Budget,
  tracking: Tracking,
  dnc: DoNotContact,
  appearance: Appearance,
  features: Features,
  alerts: Alerts,
  team: Team,
  backups: Backups,
  health: Health,
  audit: Audit,
};
