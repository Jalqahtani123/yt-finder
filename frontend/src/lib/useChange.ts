import { useMutation, useQueryClient } from "@tanstack/react-query";
import { toastError } from "./toast";

/** Run one request, then refetch the data it touched. Failures show as a toast. */
export function useChange(...keys: string[]) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (run: () => Promise<unknown>) => run(),
    onSuccess: () => Promise.all(keys.map((key) => client.invalidateQueries({ queryKey: [key] }))),
    onError: toastError,
  });
}

/** "a, b,c" -> ["a", "b", "c"] */
export const splitList = (text: string) => [...new Set(text.split(/[,\n]/).map((part) => part.trim()).filter(Boolean))];
