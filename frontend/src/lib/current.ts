import { useEffect, useSyncExternalStore } from "react";

/** What the person is looking at now, so the command palette can offer actions for it. */
export interface Current {
  ref: string;
  title: string;
  type: string;
}
let current: Current | null = null;
const listeners = new Set<() => void>();
const set = (next: Current | null) => {
  current = next;
  listeners.forEach((notify) => notify());
};

export function useSetCurrent(ref: string | undefined, title = "", type = ""): void {
  useEffect(() => {
    if (!ref) return;
    set({ ref, title, type });
    return () => set(null);
  }, [ref, title, type]);
}

export const useCurrent = () =>
  useSyncExternalStore(
    (notify) => {
      listeners.add(notify);
      return () => listeners.delete(notify);
    },
    () => current,
  );
