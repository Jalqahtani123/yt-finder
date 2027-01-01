import { useEffect, useRef } from "react";

/** A checkbox takes no text, so the keys go on working after one was clicked. */
const WRITING = 'input:not([type="checkbox"]), textarea, select, [contenteditable="true"], [role="application"]';

/** The key was used already, belongs to the browser, or is part of what someone types. */
const taken = (event: KeyboardEvent): boolean =>
  event.defaultPrevented ||
  event.metaKey ||
  event.ctrlKey ||
  event.altKey ||
  (event.target instanceof Element && !!event.target.closest(WRITING));

/** The dialog that lies above all others, if any is open. */
const top = () => [...document.querySelectorAll<HTMLDialogElement>("dialog[open]")].at(-1);

/** Single keys are commands only while nobody is typing and no dialog is open. */
export const busyElsewhere = (event: KeyboardEvent): boolean => taken(event) || !!top();

/** Run something for a key pressed anywhere on the page. Return true from the handler when the key was used.
 *  With `inside`, the keys belong to the dialog that holds this element id, and work only while that one is on top. */
export function useKeys(handler: (event: KeyboardEvent) => boolean | void, inside?: string) {
  const latest = useRef(handler);
  useEffect(() => {
    latest.current = handler;
  });
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (inside ? taken(event) || !top()?.contains(document.getElementById(inside)) : busyElsewhere(event)) return;
      if (latest.current(event)) event.preventDefault();
    };
    addEventListener("keydown", onKey);
    return () => removeEventListener("keydown", onKey);
  }, [inside]);
}
