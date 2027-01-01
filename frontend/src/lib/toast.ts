import { useSyncExternalStore } from "react";

export interface Toast {
  id: number;
  tone: "positive" | "danger" | "info";
  message: string;
  action?: { label: string; run: () => unknown };
  /** How long it stays, in milliseconds. Hovering or focusing it stops the clock. */
  lasts: number;
}

export const UNDO_FOR = 5000;
const MOST = 3;
let toasts: Toast[] = [];
let nextId = 1;
const listeners = new Set<() => void>();
const publish = (next: Toast[]) => {
  toasts = next;
  listeners.forEach((notify) => notify());
};

export const dismiss = (id: number) => publish(toasts.filter((item) => item.id !== id));

/** With more than three at once, the oldest one makes room. */
export function toast(message: string, tone: Toast["tone"] = "positive", action?: Toast["action"]): void {
  const lasts = action ? UNDO_FOR : tone === "danger" ? 7000 : 3500;
  publish([...toasts.slice(1 - MOST), { id: nextId++, tone, message, action, lasts }]);
}

export const toastError = (error: unknown) => toast(error instanceof Error ? error.message : String(error), "danger");

export const useToasts = (): Toast[] =>
  useSyncExternalStore(
    (notify) => {
      listeners.add(notify);
      return () => listeners.delete(notify);
    },
    () => toasts,
  );
