import { useSyncExternalStore } from "react";

/* While a dialog is open, the browser makes everything outside it inert. What has to stay usable, such as Undo in a
   message, is therefore drawn inside the dialog on top. */
let layers: HTMLElement[] = [];
const listeners = new Set<() => void>();
const set = (next: HTMLElement[]) => {
  layers = next;
  listeners.forEach((notify) => notify());
};

export function addLayer(node: HTMLElement): () => void {
  set([...layers, node]);
  return () => set(layers.filter((layer) => layer !== node));
}

export const useTopLayer = (): HTMLElement | undefined =>
  useSyncExternalStore(
    (notify) => {
      listeners.add(notify);
      return () => listeners.delete(notify);
    },
    () => layers.at(-1),
  );
