import clsx from "clsx";
import { useState, type ReactNode } from "react";
import { t } from "../lib/i18n";
import type { Debate } from "../lib/score";
import { Disclosure } from "./ui";

function Side({ title, points, empty, good, className }: { title: string; points: string[]; empty: string; good?: boolean; className?: string }) {
  return (
    <div className={clsx("min-w-0 border-t-2 px-(--card-p) py-3.5", good ? "border-t-positive" : "border-t-warning", className)}>
      <h3 className="flex items-center gap-2 text-sm font-semibold">
        <span aria-hidden className={clsx("size-1.5 rounded-full", good ? "bg-positive" : "bg-warning")} /> {title}
      </h3>
      {points.length ? (
        <ul className="mt-2 grid list-disc gap-1 ps-4 text-base marker:text-ink-muted">
          {points.map((point) => (
            <li key={point} className="break-words">
              {point}
            </li>
          ))}
        </ul>
      ) : (
        <p className="mt-2 text-base text-ink-secondary">{empty}</p>
      )}
    </div>
  );
}

/** Both sides of the decision, short enough to settle it in a few seconds. */
export function AuditorDebateCard({ debate, creator, offer, evidence }: { debate: Debate; creator?: boolean; offer?: ReactNode; evidence?: (open: boolean) => ReactNode }) {
  const [open, setOpen] = useState(false);
  return (
    <section data-part="debate" className="@container">
      <div className="grid @lg:grid-cols-2">
        <Side good title={t("queue.debate.fits")} points={debate.fits} empty={t("queue.debate.noFits")} />
        <Side title={t("queue.debate.risks")} points={debate.risks} empty={t(creator ? "queue.debate.noRisks" : "queue.debate.noRisksAny")} className="@lg:border-s @lg:border-s-line" />
      </div>
      {(debate.verdict || offer || evidence) && (
        <div className="grid gap-2 border-t border-line px-(--card-p) py-3">
          {debate.verdict && <p className="max-w-prose">{debate.verdict}</p>}
          {offer && <p className="flex flex-wrap gap-x-5 gap-y-1 text-sm text-ink-secondary tnum">{offer}</p>}
          {evidence && (
            <Disclosure className="text-sm" label={t(open ? "queue.debate.hide" : "queue.debate.show")} onToggle={setOpen}>
              <div className="pt-3 pb-1">{evidence(open)}</div>
            </Disclosure>
          )}
        </div>
      )}
    </section>
  );
}
