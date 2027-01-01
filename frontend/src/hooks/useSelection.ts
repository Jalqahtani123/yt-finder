import { useMemo, useRef, useState } from "react";

export type Checked = boolean | "mixed";

/** Chosen rows of a list, in the order the list shows them. What is no longer in the list is no longer chosen. */
export function useSelection<K extends string | number>(order: readonly K[]) {
  const [marked, setMarked] = useState<ReadonlySet<K>>(new Set());
  const anchor = useRef<K | null>(null);
  const ids = useMemo(() => order.filter((id) => marked.has(id)), [order, marked]);
  const chosen = useMemo(() => new Set(ids), [ids]);

  /** With Shift, everything between the last row that was clicked and this one becomes what this one becomes. */
  const toggle = (id: K, shift = false) => {
    const on = !chosen.has(id);
    const from = anchor.current === null ? -1 : order.indexOf(anchor.current);
    const to = order.indexOf(id);
    const range = shift && from >= 0 && to >= 0 ? order.slice(Math.min(from, to), Math.max(from, to) + 1) : [id];
    const next = new Set(chosen);
    for (const one of range) {
      if (on) next.add(one);
      else next.delete(one);
    }
    anchor.current = id;
    if (shift) window.getSelection()?.removeAllRanges(); // Shift also marks text, which is not meant here
    setMarked(next);
  };
  const clear = () => {
    anchor.current = null;
    setMarked(new Set());
  };
  const all: Checked = ids.length === 0 ? false : ids.length === order.length ? true : "mixed";
  return { ids, has: (id: K) => chosen.has(id), toggle, clear, all, toggleAll: () => (all === true ? clear() : setMarked(new Set(order))) };
}
