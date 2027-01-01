import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "./api";
import { t } from "./i18n";
import { toast, toastError } from "./toast";
import type { PluginAction, PluginItem, PluginList, PluginRun } from "./types";

export const usePlugins = () => useQuery({ queryKey: ["plugins"], queryFn: () => api.get<PluginList>("/plugins"), staleTime: 30_000 });

export const useRuns = (query = "") => useQuery({ queryKey: ["plugin-runs", query], queryFn: () => api.get<PluginRun[]>(`/plugins/runs${query}`) });

export const isActive = (run: PluginRun) => run.status === "queued" || run.status === "running";
export const canRun = (plugin: PluginItem) => plugin.enabled && plugin.capabilities.includes("search") && plugin.health !== "broken";
export const actionName = (action: PluginAction) => (action.id === "enrich" ? t("plugins.enrichWith", { name: action.plugin }) : action.label);

export function useStartRun(onStarted?: (id: number) => void) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ id, ...body }: { id: string; values: Record<string, unknown>; goal?: string; trigger?: "manual" | "map" }) => api.post<{ id: number }>(`/plugins/${id}/run`, body),
    onSuccess: ({ id }) => {
      void client.invalidateQueries({ queryKey: ["plugin-runs"] });
      onStarted?.(id);
    },
    onError: toastError,
  });
}

/** Run a plugin action, such as enriching, on one result. */
export function usePluginAction() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ action, ref }: { action: PluginAction; ref: string }) => api.post<{ message: string; changed: boolean }>(`/plugins/${action.plugin_id}/actions/${action.id}`, { ref }),
    onSuccess: ({ message, changed }) => {
      toast(message, changed ? "positive" : "info");
      for (const key of ["entities", "creators"]) void client.invalidateQueries({ queryKey: [key] });
    },
    onError: toastError,
  });
}
