import { useEffect, useState } from "react";

/** The time, kept up to date every second while there is something to count down to. */
export function useNow(until: number): number {
  const [now, setNow] = useState(() => Date.now());
  const running = now < until;
  useEffect(() => {
    if (!running) return;
    const timer = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(timer);
  }, [running, until]);
  return now;
}
