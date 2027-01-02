import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "./api";
import { t } from "./i18n";
import { toast } from "./toast";
import type { SavedView } from "./types";
import { useUndoable } from "./undo";

export const MAX_VIEWS = 20;
const KEYS = ["type", "tab", "sort", "reverse", "min_score", "contact", "notes", "tag", "attr", "platform", "integrity", "source", "city", "country"];
const NONE: SavedView[] = [];

/** What of an address makes a view, always in the same order, so that two can be compared. "" when nothing is set. */
export function viewQuery(params: URLSearchParams): string {
  const pairs = [...params].map(([name, value]): [string, string] => [name === "status" ? "tab" : name, value]);
  const kept = pairs.filter(([name, value]) => KEYS.includes(name) && value && !(name === "tab" && value === "pending") && !(name === "type" && value === "creator"));
  kept.sort((a, b) => KEYS.indexOf(a[0]) - KEYS.indexOf(b[0]) || (a[1] < b[1] ? -1 : a[1] > b[1] ? 1 : 0));
  return new URLSearchParams(kept).toString();
}

/** Named filters, sorting and type of the queue. They belong to the workspace, so the whole team has them. */
export function useSavedViews() {
  const client = useQueryClient();
  const attempt = useUndoable("saved-views");
  const load = () => api.get<{ views: SavedView[] }>("/settings/saved-views");
  const views = useQuery({ queryKey: ["saved-views"], queryFn: load, staleTime: 60_000 }).data?.views ?? NONE;
  /** The list is saved as a whole, so it is read again first: someone else may have added to it. */
  const edit = async (change: (now: SavedView[]) => SavedView[]) => {
    const now = (await load()).views;
    const next = await api.put<{ views: SavedView[] }>("/settings/saved-views", { views: change(now) });
    client.setQueryData(["saved-views"], next);
  };
  return {
    views,
    add: async (name: string, query: string) => {
      await edit((now) => [...now, { id: crypto.getRandomValues(new Uint32Array(2)).join("-"), name, query }]);
      toast(t("queue.views.saved", { name }));
    },
    remove: (view: SavedView) => {
      const at = views.indexOf(view);
      return attempt({
        run: () => edit((now) => now.filter((other) => other.id !== view.id)),
        undo: () => edit((now) => (now.some((other) => other.id === view.id) ? now : [...now.slice(0, at), view, ...now.slice(at)])),
        message: t("queue.views.removed", { name: view.name }),
      });
    },
  };
}
