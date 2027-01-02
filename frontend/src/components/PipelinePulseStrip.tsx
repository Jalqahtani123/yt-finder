import clsx from "clsx";
import { ChevronRight } from "lucide-react";
import { Fragment } from "react";
import { useNavigate } from "react-router";
import { useFade } from "../hooks/useFade";
import { percent, whole } from "../lib/format";
import { t } from "../lib/i18n";
import type { EntityKind, PipelineStage } from "../lib/types";

const STAGES: { id: PipelineStage; of?: PipelineStage; to: string }[] = [
  { id: "found", to: "/queue?tab=all" },
  { id: "screened", of: "found", to: "/queue?tab=screened" },
  { id: "needs_review", of: "screened", to: "/queue?tab=pending" },
  { id: "approved", of: "screened", to: "/queue?tab=approved" },
  { id: "contacted", of: "approved", to: "/outreach?stage=contacted" },
  { id: "replied", of: "contacted", to: "/outreach?stage=replied" },
];

/** How far everything has got. Each stage opens the list behind its number. */
export function PipelinePulseStrip({ counts, type }: { counts: Record<PipelineStage, number>; type: EntityKind }) {
  const navigate = useNavigate();
  const { ref, style } = useFade<HTMLDivElement>();
  const open = (to: string) => void navigate(to.startsWith("/queue") && type !== "creator" ? `${to}&type=${type}` : to);
  return (
    <nav aria-label={t("dashboard.pipeline.label")} className="min-w-0 rounded-lg border border-line bg-surface">
      <div ref={ref} style={style} className="flex snap-x snap-proximity overflow-x-auto rounded-lg [scrollbar-width:none]">
        {STAGES.map(({ id, of, to }, index) => (
          <Fragment key={id}>
            {index > 0 && (
              <span aria-hidden className="relative z-10 w-px shrink-0 bg-line">
                <ChevronRight className="absolute -start-2 top-1/2 size-4 -translate-y-1/2 rounded-full bg-surface text-ink-muted rtl:-scale-x-100" />
              </span>
            )}
            <button type="button" onClick={() => open(to)} className="group min-w-36 flex-1 snap-start px-(--card-p) py-3 text-start hover:bg-sunken focus-visible:-outline-offset-2">
              <span className="block text-xs text-ink-muted group-hover:text-ink-secondary">{t(`dashboard.pipeline.${id}`)}</span>
              <span className="block text-xl font-semibold tracking-tight tnum">{whole(counts[id])}</span>
              <span className="block min-h-4 text-xs text-ink-secondary tnum">{of && counts[of] > 0 ? t("dashboard.pipeline.share", { percent: percent(counts[id] / counts[of]), stage: t(`dashboard.pipeline.${of}`).toLowerCase() }) : ""}</span>
              <span aria-hidden className="mt-2 block h-0.5 overflow-hidden rounded-full bg-sunken">
                <span className={clsx("grow-x block h-full rounded-full bg-accent", !counts[id] && "hidden")} style={{ width: `${Math.max(2, (100 * counts[id]) / Math.max(1, counts.found))}%` }} />
              </span>
            </button>
          </Fragment>
        ))}
      </div>
    </nav>
  );
}
