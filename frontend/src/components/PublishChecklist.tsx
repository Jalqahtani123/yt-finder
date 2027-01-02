import { useState } from "react";
import { t } from "../lib/i18n";
import { readJson, writeJson } from "../lib/storage";
import type { Brief } from "../lib/types";

const KEY = "scoutos.brief.checks.";

/** What to look at before the video goes live. The ticks are for the reader alone: they stay in this browser. */
export function PublishChecklist({ brief, token }: { brief: Brief; token?: string }) {
  const points = [
    { id: "disclosure", text: brief.disclosure },
    { id: "first", text: t("outreach.brief.checkFirst") },
    { id: "opens", text: t("outreach.brief.checkOpens") },
    { id: "keep", text: t("outreach.brief.keepLink") },
  ];
  const [done, setDone] = useState<string[]>(() => {
    const stored = token ? readJson(KEY + token) : null;
    return Array.isArray(stored) ? points.map((point) => point.id).filter((id) => stored.includes(id)) : [];
  });
  const toggle = (id: string) => {
    const next = done.includes(id) ? done.filter((other) => other !== id) : [...done, id];
    setDone(next);
    if (token) writeJson(KEY + token, next);
  };
  return (
    <>
      <ul className="divide-y divide-line border-y border-line">
        {points.map(({ id, text }) => (
          <li key={id}>
            <label className="flex min-h-11 cursor-pointer items-start gap-3 py-2.5 print:min-h-0 print:py-1.5">
              <input type="checkbox" className="mt-0.5 size-4.5 shrink-0 accent-(--accent)" checked={done.includes(id)} onChange={() => toggle(id)} />
              <span className={done.includes(id) ? "text-ink-secondary" : undefined}>{text}</span>
            </label>
          </li>
        ))}
      </ul>
      <p className="mt-2 text-sm text-ink-secondary print:hidden">
        <span className="tnum" role="status">
          {t("outreach.brief.checked", { done: done.length, total: points.length })}
        </span>{" "}
        {t("outreach.brief.checkedHere")}
      </p>
    </>
  );
}
