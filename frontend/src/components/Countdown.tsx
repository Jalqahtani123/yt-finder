import { useNow } from "../hooks/useNow";
import { left } from "../lib/format";

/** The time that is left, ticking quietly. Screen readers can look it up, but are not told every second. */
export function Countdown({ to }: { to: string | number }) {
  const until = new Date(to).getTime();
  return (
    <span role="timer" className="tnum">
      {left(until - useNow(until))}
    </span>
  );
}
