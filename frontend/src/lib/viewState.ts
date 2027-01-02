import { KINDS } from "./entities";
import { fromParams, NO_FILTERS, toParams, type LeadFilters } from "./filters";
import { forget, readJson, writeJson } from "./storage";
import type { EntityKind } from "./types";

/** How each page was left, per workspace. Only what it looks like, never what is in it. */
export interface View {
  queue: { type: EntityKind; tab: string; sort: string; reversed: boolean; filters: LeadFilters; width: number };
  map: { at: { lat: number; lng: number; zoom: number } | null; list: boolean | null; hidden: string[]; radius: number; width: number };
  browser: { width: number };
  outreach: { tab: string; layout: "board" | "table"; filters: LeadFilters };
  learning: { type: EntityKind; tab: string };
  dashboard: { type: EntityKind; days: 7 | 30 };
}
type Section = keyof View;

/** Of the pane beside the main one. */
export const LIST_WIDTH = { min: 260, usual: 272, max: 520 };
export const USUAL: View = {
  queue: { type: "creator", tab: "pending", sort: "score", reversed: false, filters: NO_FILTERS, width: LIST_WIDTH.usual },
  map: { at: null, list: null, hidden: [], radius: 1500, width: 320 },
  browser: { width: 320 },
  outreach: { tab: "pipeline", layout: "board", filters: NO_FILTERS },
  learning: { type: "creator", tab: "rules" },
  dashboard: { type: "creator", days: 30 },
};

/* Stored text can be old, edited by hand or cut off. Each value is checked, and a wrong one becomes the usual one. */
type Loose = Record<string, unknown>;
const object = (value: unknown): Loose => (typeof value === "object" && value !== null && !Array.isArray(value) ? (value as Loose) : {});
const number = (value: unknown, low: number, high: number): number | null => (typeof value === "number" && Number.isFinite(value) && value >= low && value <= high ? value : null);
const width = (value: unknown, usual: number) => number(value, LIST_WIDTH.min, LIST_WIDTH.max) ?? usual;
const word = (value: unknown, usual: string) => (typeof value === "string" && /^[a-z_]{1,20}$/.test(value) ? value : usual);
const kind = (value: unknown): EntityKind => KINDS.find((item) => item === value) ?? "creator";
/** Through the same reader as an address, which drops whatever it does not know. */
function filters(value: unknown): LeadFilters {
  const raw = object(value);
  const words = (list: unknown) => (Array.isArray(list) ? list.filter((item): item is string => typeof item === "string" && item.length <= 200).slice(0, 20) : []);
  const picks = Object.fromEntries(Object.entries(object(raw.picks)).map(([key, values]) => [key, words(values)]));
  return fromParams(new URLSearchParams(toParams({ score: number(raw.score, 0, 100) ?? 0, contact: word(raw.contact, "") as LeadFilters["contact"], notes: word(raw.notes, "") as LeadFilters["notes"], tags: words(raw.tags), picks })));
}

export function clean(stored: unknown): View {
  const all = object(stored);
  const [queue, map, browser, outreach, learning, dashboard] = (["queue", "map", "browser", "outreach", "learning", "dashboard"] as const).map((section) => object(all[section]));
  const at = object(map.at);
  const [lat, lng, zoom] = [number(at.lat, -90, 90), number(at.lng, -180, 180), number(at.zoom, 2, 19)];
  return {
    queue: {
      type: kind(queue.type),
      tab: word(queue.tab, USUAL.queue.tab),
      sort: word(queue.sort, USUAL.queue.sort),
      reversed: queue.reversed === true,
      filters: filters(queue.filters),
      width: width(queue.width, USUAL.queue.width),
    },
    map: {
      at: lat !== null && lng !== null && zoom !== null ? { lat, lng, zoom } : null,
      list: typeof map.list === "boolean" ? map.list : null,
      hidden: Array.isArray(map.hidden) ? map.hidden.map((item) => word(item, "")).filter(Boolean).slice(0, 6) : [],
      radius: number(map.radius, 100, 50_000) ?? USUAL.map.radius,
      width: width(map.width, USUAL.map.width),
    },
    browser: { width: width(browser.width, USUAL.browser.width) },
    outreach: { tab: word(outreach.tab, USUAL.outreach.tab), layout: outreach.layout === "table" ? "table" : "board", filters: filters(outreach.filters) },
    learning: { type: kind(learning.type), tab: word(learning.tab, USUAL.learning.tab) },
    dashboard: { type: kind(dashboard.type), days: dashboard.days === 7 ? 7 : 30 },
  };
}

const PREFIX = "scoutos.view.";
const keyOf = (workspace: number) => `${PREFIX}${workspace}.v1`;
const views = new Map<number, View>();
const waiting = new Map<number, number>();

export function viewOf(workspace: number): View {
  const known = views.get(workspace) ?? clean(readJson(keyOf(workspace)));
  views.set(workspace, known);
  return known;
}

function save(workspace: number): void {
  waiting.delete(workspace);
  const view = views.get(workspace);
  if (view) writeJson(keyOf(workspace), view);
}

/** Remember part of a page. Moving the map or a divider changes it many times a second, so it is written at most every 300 ms. */
export function remember<S extends Section>(workspace: number | undefined, section: S, part: Partial<View[S]>): void {
  if (!workspace) return;
  const view = viewOf(workspace);
  views.set(workspace, { ...view, [section]: { ...view[section], ...part } });
  if (!waiting.has(workspace)) waiting.set(workspace, window.setTimeout(() => save(workspace), 300));
}

// Nothing is lost when the page is closed in between.
addEventListener("pagehide", () => [...waiting.keys()].forEach(save));

/** Back to how ScoutOS looks at first. The theme, density and every kind of data stay. */
export function resetViews(): void {
  waiting.forEach((timer) => clearTimeout(timer));
  waiting.clear();
  views.clear();
  forget(PREFIX, "scoutos.hints.", "scoutos.export.columns.", "scoutos.palette.recents");
}
