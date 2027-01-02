import { useEffect, useRef, type RefObject } from "react";
import { addLayer } from "../lib/layers";

const FOCUSABLE = 'a[href], button, input:not([type="hidden"]), select, textarea, summary, [tabindex], [contenteditable="true"]';

/** What Tab can reach inside an element, in order. */
export const focusable = (within: HTMLElement): HTMLElement[] =>
  [...within.querySelectorAll<HTMLElement>(FOCUSABLE)].filter((node) => node.tabIndex >= 0 && !node.matches(":disabled") && !node.closest("[inert]") && node.getClientRects().length > 0);

/** Opens a <dialog> above the page, which makes everything behind it inert. Tab stays inside, Escape closes, and the
 *  focus goes back to what opened it. `start` picks what gets the focus first. */
export function useFocusTrap(ref: RefObject<HTMLDialogElement | null>, active: boolean, onClose: () => void, start?: (node: HTMLElement) => HTMLElement | null | undefined) {
  const latest = useRef({ onClose, start });
  useEffect(() => {
    latest.current = { onClose, start };
  });
  useEffect(() => {
    const node = ref.current;
    if (!active || !node) return;
    const opener = document.activeElement;
    if (!node.open) node.showModal();
    const leave = addLayer(node);
    const first = latest.current.start?.(node) ?? focusable(node)[0] ?? node;
    first.focus({ preventScroll: true });
    const cancel = (event: Event) => {
      if (event.target !== node) return; // a dialog inside this one
      event.preventDefault();
      latest.current.onClose();
    };
    const keys = (event: KeyboardEvent) => {
      if (event.key !== "Tab" || (event.target as HTMLElement).closest("dialog") !== node) return;
      const items = focusable(node);
      const edge = event.shiftKey ? items[0] : items.at(-1);
      if (items.length && document.activeElement !== edge && document.activeElement !== node) return;
      event.preventDefault();
      (event.shiftKey ? items.at(-1) : items[0])?.focus();
    };
    node.addEventListener("cancel", cancel);
    node.addEventListener("keydown", keys);
    return () => {
      leave();
      node.removeEventListener("cancel", cancel);
      node.removeEventListener("keydown", keys);
      if (opener instanceof HTMLElement && opener.isConnected) opener.focus({ preventScroll: true });
    };
  }, [active, ref]);
}
