import clsx from "clsx";
import { useState } from "react";
import { usePhone } from "../hooks/useMedia";
import { groupMarks, type Mark } from "../lib/marks";
import { shortDay } from "../lib/format";

/** Where the lines of PercentLine are inside its box: beside the scale, and above the dates. */
const PLOT = { left: 44, right: 4, top: 6, bottom: 30 };

/** Quiet lines over a chart, on the days something changed. Point at a dot, or Tab to it, to read what that was. */
export function ChartMarks({ days, marks }: { days: string[]; marks: Mark[] }) {
  const [open, setOpen] = useState<string>();
  const groups = groupMarks(days, marks, usePhone() ? 6 : 4);
  return (
    <div className="pointer-events-none absolute" style={PLOT}>
      {groups.map(({ at, items }) => {
        const key = items[0].day;
        const text = items.map((item) => `${shortDay(item.day)}: ${item.text}`);
        return (
          <span key={key} className="absolute inset-y-0" style={{ left: `${at * 100}%` }} onPointerLeave={() => setOpen(undefined)}>
            <span aria-hidden className={clsx("absolute inset-y-0 w-px -translate-x-1/2", open === key ? "bg-ink-secondary" : "bg-line-strong/60")} />
            <button
              type="button"
              aria-label={text.join(". ")}
              className="pointer-events-auto absolute -top-3 grid size-6 -translate-x-1/2 place-items-center rounded-full max-md:-top-5.5 max-md:size-11"
              onPointerEnter={() => setOpen(key)}
              onFocus={() => setOpen(key)}
              onBlur={() => setOpen(undefined)}
              onKeyDown={(event) => event.key === "Escape" && setOpen(undefined)}
            >
              <span aria-hidden className="size-2 rounded-full bg-ink-secondary ring-2 ring-surface" />
            </button>
            {open === key && (
              <span aria-hidden className={clsx("rise pointer-events-auto absolute top-2.5 z-20 grid w-56 gap-1.5 rounded-md border border-line bg-elevated px-3 py-2 text-xs shadow-overlay", at < 0.34 ? "-translate-x-3" : at > 0.66 ? "-translate-x-[calc(100%-0.75rem)]" : "-translate-x-1/2")}>
                {items.map((item) => (
                  <span key={item.day + item.text}>
                    <span className="font-semibold tnum">{shortDay(item.day)}</span> {item.text}
                  </span>
                ))}
              </span>
            )}
          </span>
        );
      })}
    </div>
  );
}
