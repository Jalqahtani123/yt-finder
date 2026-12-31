import { useQuery } from "@tanstack/react-query";
import { api } from "./api";
import type { AuthState, Role, Workspace } from "./types";

const RANK: Record<Role, number> = { READ_ONLY: 0, REVIEWER: 1, ADMIN: 2 };

export const useAuth = () =>
  useQuery({ queryKey: ["auth"], queryFn: () => api.get<AuthState>("/auth/state"), staleTime: 60_000, retry: 1, retryDelay: 400 });

export const useWorkspaces = (enabled = true) =>
  useQuery({
    queryKey: ["workspaces"],
    queryFn: () => api.get<{ current_id: number | null; items: Workspace[] }>("/workspaces"),
    enabled,
    staleTime: 60_000,
  });

export function useWorkspace(): Workspace | undefined {
  const { data } = useWorkspaces();
  return data?.items.find((item) => item.id === data.current_id);
}

/** Hides controls the server would refuse anyway. The server is what enforces roles. */
export function useCan(role: Role): boolean {
  const user = useAuth().data?.user;
  return user ? RANK[user.role] >= RANK[role] : false;
}
