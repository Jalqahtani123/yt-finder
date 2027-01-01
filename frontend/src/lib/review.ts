import { useMutation, useQueryClient, type QueryClient } from "@tanstack/react-query";
import { api } from "./api";
import { t, tCode } from "./i18n";
import { toast, toastError } from "./toast";
import type { Entity } from "./types";

export type Action = "approve" | "strong_approve" | "reject" | "ban" | "skip";
const DONE = { approve: "queue.approved", strong_approve: "queue.approved", reject: "queue.rejected", ban: "queue.banned", skip: "queue.skipped" } as const;

/** What a creator and every other result have in common. */
export type Reviewable = Pick<Entity, "id" | "title" | "url" | "ai_score"> & { status: string };

const refresh = (client: QueryClient, path: string) => {
  for (const name of [path, "dashboard", "learning", "outreach", "badges"]) void client.invalidateQueries({ queryKey: [name] });
};

/** Decisions on one result, shared by the queues and the map. */
export function useReview<T extends Reviewable>(path: "creators" | "entities", onDecided?: (item: T) => void) {
  const client = useQueryClient();
  /** A moment after a decision: exactly that one is taken back, and the lead is what it was before. */
  const takeBack = async (item: T, event: number) => {
    try {
      const { status } = await api.post<{ status: string }>(`/feedback/${event}/undo?kind=${path === "creators" ? "creator" : "entity"}`);
      toast(t(status === "pending" ? "queue.undone" : "queue.undoneTo", { name: item.title, status: tCode("queue.tabs", status).toLowerCase() }), "info");
    } catch (error) {
      toastError(error);
    } finally {
      refresh(client, path); // also after a failure, so the page shows what is really there
    }
  };
  /** Any time later: back to the queue, to be looked at again. */
  const undo = useMutation({
    mutationFn: (item: T) => api.post(`/${path}/${item.id}/undo`),
    onSuccess: (_, item) => toast(t("queue.undone", { name: item.title }), "info"),
    onError: toastError,
    onSettled: () => refresh(client, path),
  });
  const decide = useMutation({
    mutationFn: ({ item, ...body }: { item: T; action: Action; reason?: string; note?: string }) => api.post<{ event_id: number }>(`/${path}/${item.id}/feedback`, body),
    onMutate: ({ item }) => onDecided?.(item),
    onSuccess: ({ event_id }, { item, action }) => toast(t(DONE[action], { name: item.title }), "positive", { label: t("common.undo"), run: () => takeBack(item, event_id) }),
    onError: toastError,
    onSettled: () => refresh(client, path),
  });
  return { decide, undo };
}
