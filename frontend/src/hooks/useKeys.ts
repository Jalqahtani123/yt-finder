import { useEffect, useRef } from "react";

/** Single keys are commands only while nobody is typing and no dialog is open. */
export const busyElsewhere = (event: KeyboardEvent): boolean =>
  event.defaultPrevented ||
  event.metaKey ||
  event.ctrlKey ||
  event.altKey ||
  !!document.querySelector("dialog[open]") ||
  (event.target instanceof Element && !!event.target.closest('input, textarea, select, [contenteditable="true"], [role="application"]'));

/** Run something for a key pressed anywhere on the page. Return true from the handler when the key was used. */
export function useKeys(handler: (event: KeyboardEvent) => boolean | void, always = false) {
  const latest = useRef(handler);
  useEffect(() => {
    latest.current = handler;
  });
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (!always && busyElsewhere(event)) return;
      if (latest.current(event)) event.preventDefault();
    };
    addEventListener("keydown", onKey);
    return () => removeEventListener("keydown", onKey);
  }, [always]);
}
