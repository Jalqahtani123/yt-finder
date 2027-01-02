import { useEffect, useMemo } from "react";
import { useSearchParams } from "react-router";
import { fromParams, putFilters, toParams, type LeadFilters } from "../lib/filters";
import { KINDS } from "../lib/entities";
import { useWorkspace } from "../lib/session";
import type { EntityKind } from "../lib/types";
import { remember, USUAL, viewOf, type View } from "../lib/viewState";

type Paged = "queue" | "outreach" | "learning" | "dashboard";

/** The address of a page as it was left. "" when that is how it looks at first. */
function addressOf(section: Paged, view: View): string {
  const params = new URLSearchParams();
  const put = (name: string, value: string, usual: string) => value !== usual && params.set(name, value);
  if (section === "queue") {
    const { type, tab, sort, reversed, filters } = view.queue;
    put("type", type, USUAL.queue.type);
    put("tab", tab, USUAL.queue.tab);
    put("sort", sort, USUAL.queue.sort);
    put("reverse", String(reversed), "false");
    for (const [name, value] of toParams(filters)) params.append(name, value);
  } else if (section === "outreach") {
    const { tab, layout, filters } = view.outreach;
    put("tab", tab, USUAL.outreach.tab);
    put("layout", layout, USUAL.outreach.layout);
    for (const [name, value] of toParams(filters)) params.append(name, value);
  } else if (section === "learning") {
    put("type", view.learning.type, USUAL.learning.type);
    put("tab", view.learning.tab, USUAL.learning.tab);
  } else {
    put("type", view.dashboard.type, USUAL.dashboard.type);
    put("days", String(view.dashboard.days), String(USUAL.dashboard.days));
  }
  return params.toString();
}

/** What an address says about a page, to be remembered. */
function partOf(section: Paged, params: URLSearchParams): Partial<View[Paged]> {
  const type = params.get("type") ?? "creator";
  if (section === "queue") return { type, tab: params.get("tab") ?? params.get("status") ?? USUAL.queue.tab, sort: params.get("sort") ?? USUAL.queue.sort, reversed: params.get("reverse") === "true", filters: fromParams(params) } as Partial<View["queue"]>;
  if (section === "outreach") return { tab: params.get("tab") ?? USUAL.outreach.tab, layout: params.get("layout") === "table" ? "table" : "board", filters: fromParams(params) };
  if (section === "learning") return { type, tab: params.get("tab") ?? USUAL.learning.tab } as Partial<View["learning"]>;
  return { type, days: params.get("days") === "7" ? 7 : 30 } as Partial<View["dashboard"]>;
}

/** One lead on its own is not a view to come back to. */
const SINGLE = ["creator", "entity", "focus"];

/** Opens a page the way it was left. An address that says anything always wins, so a shared link shows exactly what it
 *  describes. Returns the address to go to instead, if there is one. */
export function useSavedView(section: Paged): string | null {
  const [params] = useSearchParams();
  const workspace = useWorkspace()?.id;
  const text = params.toString();
  useEffect(() => {
    const now = new URLSearchParams(text);
    if (text && !SINGLE.some((name) => now.has(name))) remember(workspace, section, partOf(section, now));
  }, [section, text, workspace]);
  return !text && workspace ? addressOf(section, viewOf(workspace)) || null : null;
}

/** For controls that change the address: remember the change at once, so an empty address is not taken for "as it was". */
export function useViewParams(section?: Paged) {
  const [params, setParams] = useSearchParams();
  const workspace = useWorkspace()?.id;
  const change = (edit: (next: URLSearchParams) => void, replace = true) =>
    setParams(
      () => {
        // The router offers the address as it was last drawn. After two quick changes that is one change behind.
        const next = new URLSearchParams(window.location.search);
        edit(next);
        if (section && !SINGLE.some((name) => next.has(name))) remember(workspace, section, partOf(section, next));
        return next;
      },
      { replace },
    );
  return [params, change] as const;
}

/** The filters live in the address, so a view can be linked to and the back button returns to it. */
export function useFilters(section?: Paged): [LeadFilters, (next: LeadFilters) => void] {
  const [params, change] = useViewParams(section);
  const text = params.toString();
  const filters = useMemo(() => fromParams(new URLSearchParams(text)), [text]);
  return [filters, (next) => change((address) => putFilters(address, next))];
}

/** The type a page is showing, kept in the address so links and the back button work. Each type has its own filters. */
export function useEntityType(section?: Paged): [EntityKind, (next: EntityKind) => void] {
  const [params, change] = useViewParams(section);
  const type = KINDS.find((kind) => kind === params.get("type")) ?? "creator";
  const set = (next: EntityKind) =>
    change((address) => {
      const days = address.get("days");
      for (const name of [...address.keys()]) address.delete(name);
      if (next !== "creator") address.set("type", next);
      if (days) address.set("days", days);
    }, false);
  return [type, set];
}
