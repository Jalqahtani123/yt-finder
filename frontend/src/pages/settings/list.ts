/** The sections of the settings without their pages, for menus that only need the names. Order here is the order there. */
export const SECTIONS = [
  { id: "workspace", group: "scouting" },
  { id: "campaigns", group: "scouting" },
  { id: "competitors", group: "scouting" },
  { id: "network", group: "scouting" },
  { id: "blacklist", group: "scouting" },
  { id: "budget", group: "promotion" },
  { id: "tracking", group: "promotion", admin: true },
  { id: "dnc", group: "promotion" },
  { id: "appearance", group: "system" },
  { id: "features", group: "system" },
  { id: "alerts", group: "system" },
  { id: "team", group: "system" },
  { id: "backups", group: "system", admin: true },
  { id: "health", group: "system", admin: true },
  { id: "audit", group: "system", admin: true },
] as const satisfies readonly { id: string; group: "scouting" | "promotion" | "system"; admin?: true }[];

export type SectionId = (typeof SECTIONS)[number]["id"];
/** Whether only an administrator sees it. */
export const forAdmins = (section: (typeof SECTIONS)[number]): boolean => "admin" in section;
