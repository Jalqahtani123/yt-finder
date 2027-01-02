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

/* The clock of each message. It belongs to the message and not to what shows it, which moves when a dialog opens. */
const clocks = new Map<number, { left: number; since: number; timer?: number }>();

export function dismiss(id: number): void {
  hold(id);
  clocks.delete(id);
  publish(toasts.filter((item) => item.id !== id));
}

/** Stop the clock while someone looks at the message, and go on with what was left. */
export function hold(id: number): void {
  const clock = clocks.get(id);
  if (!clock?.timer) return;
  window.clearTimeout(clock.timer);
  clock.timer = undefined;
  clock.left -= performance.now() - clock.since;
}
export function release(id: number): void {
  const clock = clocks.get(id);
  if (!clock || clock.timer) return;
  clock.since = performance.now();
  clock.timer = window.setTimeout(() => dismiss(id), clock.left);
}
/** How much of its time has passed, in milliseconds. */
export function elapsed(item: Toast): number {
  const clock = clocks.get(item.id);
  return clock ? item.lasts - clock.left + (clock.timer ? performance.now() - clock.since : 0) : 0;
}

/** With more than three at once, the oldest one makes room. */
export function toast(message: string, tone: Toast["tone"] = "positive", action?: Toast["action"]): void {
  const lasts = action ? UNDO_FOR : tone === "danger" ? 7000 : 3500;
  const id = nextId++;
  toasts.slice(0, 1 - MOST).forEach((old) => dismiss(old.id));
  clocks.set(id, { left: lasts, since: 0 });
  publish([...toasts, { id, tone, message, action, lasts }]);
  release(id);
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
