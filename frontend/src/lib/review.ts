import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router";
import { api } from "./api";
import { t } from "./i18n";
import { toast, toastError } from "./toast";
import type { Entity } from "./types";

export type Action = "approve" | "strong_approve" | "reject" | "ban" | "skip";
const DONE = { approve: "queue.approved", strong_approve: "queue.approved", reject: "queue.rejected", ban: "queue.banned", skip: "queue.skipped" } as const;

/** Decisions on one entity, shared by the queue and the map. */
export function useEntityReview(onDecided?: (entity: Entity) => void) {
  const client = useQueryClient();
  const navigate = useNavigate();
  const refresh = () => {
    for (const name of ["entities", "dashboard", "learning", "outreach"]) void client.invalidateQueries({ queryKey: [name] });
  };
  const undo = useMutation({
    mutationFn: (entity: Entity) => api.post(`/entities/${entity.id}/undo`),
    onSuccess: (_, entity) => toast(t("queue.undone", { name: entity.title }), "info"),
    onError: toastError,
    onSettled: refresh,
  });
  const decide = useMutation({
    mutationFn: ({ entity, ...body }: { entity: Entity; action: Action; reason?: string; note?: string }) => api.post<Entity>(`/entities/${entity.id}/feedback`, body),
    onMutate: ({ entity }) => onDecided?.(entity),
    onSuccess: (_, { entity, action }) => toast(t(DONE[action], { name: entity.title }), "good", { label: t("common.undo"), run: () => undo.mutate(entity) }),
    onError: toastError,
    onSettled: refresh,
  });
  const draft = useMutation({
    mutationFn: (entity: Entity) => api.post<{ creator_id: number }>(`/entities/${entity.id}/draft`),
    onSuccess: ({ creator_id }, entity) => {
      toast(t("entities.drafted", { name: entity.title }));
      refresh();
      void navigate(`/outreach?creator=${creator_id}`);
    },
    onError: toastError,
  });
  return { decide, undo, draft };
}
