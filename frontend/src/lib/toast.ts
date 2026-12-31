import { useSyncExternalStore } from "react";

export interface Toast {
  id: number;
  tone: "good" | "bad" | "info";
  message: string;
  action?: { label: string; run: () => void };
}

let toasts: Toast[] = [];
let nextId = 1;
const listeners = new Set<() => void>();
const publish = (next: Toast[]) => {
  toasts = next;
  listeners.forEach((notify) => notify());
};

export const dismiss = (id: number) => publish(toasts.filter((item) => item.id !== id));

export function toast(message: string, tone: Toast["tone"] = "good", action?: Toast["action"]): void {
  const id = nextId++;
  publish([...toasts.slice(-3), { id, tone, message, action }]);
  setTimeout(() => dismiss(id), action || tone === "bad" ? 7000 : 3500);
}

export const toastError = (error: unknown) => toast(error instanceof Error ? error.message : String(error), "bad");

export const useToasts = (): Toast[] =>
  useSyncExternalStore(
    (notify) => {
      listeners.add(notify);
      return () => listeners.delete(notify);
    },
    () => toasts,
  );
