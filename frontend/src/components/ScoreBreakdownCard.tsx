import clsx from "clsx";
import { t } from "../lib/i18n";
import { scoreTone, TONE_TEXT, type Breakdown, type Factor } from "../lib/score";
import { Bar } from "./ui";

function Row({ factor }: { factor: Factor }) {
  const minus = factor.points < 0;
  const tone = minus ? (factor.points <= -20 ? "danger" : "warning") : "accent";
  return (
    <li className="min-w-0">
      <p className="flex items-baseline justify-between gap-3 text-sm">
        <span className={clsx("font-medium", factor.skipped && "text-ink-secondary")}>{factor.label}</span>
        <span className={clsx("font-medium tnum", minus ? (tone === "danger" ? "text-danger" : "text-warning") : "text-ink-secondary")}>{factor.skipped && !factor.points ? "–" : factor.shown}</span>
      </p>
      {factor.skipped ? <span aria-hidden className="mt-1.5 block h-1.5 rounded-full border border-dashed border-line-strong" /> : <Bar share={factor.share} tone={tone} className="mt-1.5" />}
      {factor.reason && <p className={clsx("mt-1 text-xs break-words", factor.skipped ? "text-ink-muted" : "text-ink-secondary")}>{factor.reason}</p>}
    </li>
  );
}

/** The score once, and what it is made of. */
export function ScoreBreakdownCard({ score, failed, breakdown }: { score: number; failed?: boolean; breakdown: Breakdown }) {
  const tone = scoreTone(score, failed);
  return (
    <section aria-label={t("queue.sort.score")} data-part="score" className="@container p-(--card-p)">
      <div className="grid gap-x-8 gap-y-4 @xl:grid-cols-[8rem_minmax(0,1fr)]">
        <div className="@max-xl:flex @max-xl:items-baseline @max-xl:gap-2.5">
          <h3 className="text-sm font-medium text-ink-secondary @max-xl:order-last @max-xl:ms-auto">{t("queue.sort.score")}</h3>
          <p className={clsx("text-3xl leading-none font-semibold tracking-tight tnum @xl:mt-1", TONE_TEXT[tone])}>{score}</p>
          <p className={clsx("text-sm font-medium @xl:mt-1.5", TONE_TEXT[tone])}>{t(`queue.verdicts.${tone}`)}</p>
        </div>
        <div className="grid min-w-0 content-start gap-3.5">
          {breakdown.factors.length > 0 && (
            <ul className="grid gap-x-8 gap-y-3.5 @md:grid-cols-2">
              {breakdown.factors.map((factor) => (
                <Row key={factor.id} factor={factor} />
              ))}
            </ul>
          )}
          <p className="text-xs text-ink-muted">{breakdown.notes.join(" · ")}</p>
        </div>
      </div>
    </section>
  );
}
