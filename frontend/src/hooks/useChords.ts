import { useEffect, useRef } from "react";
import { NAV } from "../app/nav";
import { busyElsewhere } from "./useKeys";

/** How long after G the second key still counts. */
const WINDOW = 800;

/** G, then a letter, goes to a page. It listens before everything else, because on a page such as the queue the second
 *  letter has a meaning of its own. Any other key is left alone. */
export function useChords(go: (to: string) => void) {
  const latest = useRef(go);
  useEffect(() => {
    latest.current = go;
  });
  useEffect(() => {
    let since = -Infinity;
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Shift") return;
      const waiting = event.timeStamp - since <= WINDOW;
      since = -Infinity;
      if (event.repeat || busyElsewhere(event)) return;
      const key = event.key.toLowerCase();
      const page = waiting && NAV.find((item) => item.chord === key);
      if (page) {
        event.preventDefault(); // used, so no other listener takes it
        latest.current(page.to);
      } else if (key === "g") since = event.timeStamp;
    };
    addEventListener("keydown", onKey, true);
    return () => removeEventListener("keydown", onKey, true);
  }, []);
}
