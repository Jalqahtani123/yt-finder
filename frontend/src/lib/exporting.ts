import { useEffect, useSyncExternalStore } from "react";

export type Dataset = "creators" | "entities" | "outreach";

/** What a page shows now, so that exactly this can be exported from its own button, the bulk bar or the palette. */
export interface View {
  dataset: Dataset;
  /** The address part that filters its list. */
  query?: string;
  /** Rows by id, for a list that is filtered in the browser. They also hold for the outreach log. */
  ids?: number[];
}
interface State {
  view: View | null;
  /** Open, and with which rows were marked. */
  open: { selected: number[] } | null;
}

let state: State = { view: null, open: null };
const listeners = new Set<() => void>();
function set(next: Partial<State>) {
  state = { ...state, ...next };
  listeners.forEach((notify) => notify());
}

export function useExportable(view: View | null): void {
  const text = JSON.stringify(view);
  useEffect(() => {
    set({ view: JSON.parse(text) as View | null });
    return () => set({ view: null });
  }, [text]);
}

export const openExport = (selected: number[] = []) => set({ open: { selected } });
export const closeExport = () => set({ open: null });
export const useExporting = (): State =>
  useSyncExternalStore(
    (notify) => {
      listeners.add(notify);
      return () => listeners.delete(notify);
    },
    () => state,
  );

const LISTS = ["tag", "platform", "integrity", "attr"];
/** "&min_score=70&tag=a&tag=b" as the values the export takes. */
export function filtersOf(query: string): Record<string, unknown> {
  const found: Record<string, unknown> = {};
  for (const [name, value] of new URLSearchParams(query)) {
    if (LISTS.includes(name)) found[name] = [...((found[name] as string[] | undefined) ?? []), value];
    else found[name] = name === "min_score" ? Number(value) : name === "reverse" ? value === "true" : value;
  }
  return found;
}

/** One value as it reads in a small table. */
export function shown(value: unknown): string {
  if (value === null || value === undefined) return "";
  if (Array.isArray(value)) return value.map(String).join("; ");
  if (typeof value === "object") return Object.entries(value).map(([key, item]) => `${key}: ${Array.isArray(item) ? item.join(", ") : String(item)}`).join("; ");
  return String(value);
}
