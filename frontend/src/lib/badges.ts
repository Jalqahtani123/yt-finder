import { useQuery } from "@tanstack/react-query";
import { api } from "./api";

/** The few live numbers the menu shows. Server events keep them current. */
export interface Badges {
  pending: number;
  drafts: number;
  browser: "running" | "needs_human" | null;
}

export const useBadges = () => useQuery({ queryKey: ["badges"], queryFn: () => api.get<Badges>("/badges"), staleTime: 15_000 }).data;
