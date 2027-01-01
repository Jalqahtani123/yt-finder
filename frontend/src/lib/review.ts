import { useMutation, useQueryClient, type QueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router";
import { api } from "./api";
import { t } from "./i18n";
import { toast, toastError } from "./toast";
import type { Entity } from "./types";

export type Action = "approve" | "strong_approve" | "reject" | "ban" | "skip";
const DONE = { approve: "queue.approved", strong_approve: "queue.approved", reject: "queue.rejected", ban: "queue.banned", skip: "queue.skipped" } as const;

/** What a creator and every other result have in common. */
export type Reviewable = Pick<Entity, "id" | "title" | "url" | "ai_score"> & { status: string };

const refresh = (client: QueryClient, path: string) => {
  for (const name of [path, "dashboard", "learning", "outreach"]) void client.invalidateQueries({ queryKey: [name] });
};

/** Decisions on one result, shared by the queues and the map. */
export function useReview<T extends Reviewable>(path: "creators" | "entities", onDecided?: (item: T) => void) {
  const client = useQueryClient();
  const undo = useMutation({
    mutationFn: (item: T) => api.post(`/${path}/${item.id}/undo`),
    onSuccess: (_, item) => toast(t("queue.undone", { name: item.title }), "info"),
    onError: toastError,
    onSettled: () => refresh(client, path),
  });
  const decide = useMutation({
    mutationFn: ({ item, ...body }: { item: T; action: Action; reason?: string; note?: string }) => api.post(`/${path}/${item.id}/feedback`, body),
    onMutate: ({ item }) => onDecided?.(item),
    onSuccess: (_, { item, action }) => toast(t(DONE[action], { name: item.title }), "positive", { label: t("common.undo"), run: () => undo.mutate(item) }),
    onError: toastError,
    onSettled: () => refresh(client, path),
  });
  return { decide, undo };
}

/** Start an email to an approved result. */
export function useDraft() {
  const client = useQueryClient();
  const navigate = useNavigate();
  return useMutation({
    mutationFn: (entity: Entity) => api.post<{ creator_id: number }>(`/entities/${entity.id}/draft`),
    onSuccess: ({ creator_id }, entity) => {
      toast(t("entities.drafted", { name: entity.title }));
      refresh(client, "entities");
      void navigate(`/outreach?creator=${creator_id}`);
    },
    onError: toastError,
  });
}
