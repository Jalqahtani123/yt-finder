import { useQuery } from "@tanstack/react-query";
import type { ReactNode } from "react";
import { api } from "../lib/api";
import { humanize } from "../lib/entities";
import { ago, compact, languageName, percent } from "../lib/format";
import { t } from "../lib/i18n";
import type { Creator, Entity, ScorePart } from "../lib/types";
import { Skeleton } from "./ui";

/* What the two sides of a decision are based on. Shown when asked for. */

const Block = ({ title, children }: { title: string; children: ReactNode }) => (
  <div className="min-w-0">
    <h4 className="mb-1.5 text-sm font-semibold text-ink">{title}</h4>
    {children}
  </div>
);

const Facts = ({ rows }: { rows: [string, ReactNode][] }) => (
  <dl className="grid grid-cols-[auto_minmax(0,1fr)] gap-x-4 gap-y-1">
    {rows.map(([label, value]) => (
      <div key={label} className="contents">
        <dt className="text-ink-secondary">{label}</dt>
        <dd className="break-words text-ink tnum">{value}</dd>
      </div>
    ))}
  </dl>
);

const Lines = ({ items }: { items: string[] }) => (
  <ul className="grid list-disc gap-1 ps-4 text-ink marker:text-ink-muted">
    {items.map((item) => (
      <li key={item} className="break-words">
        {item}
      </li>
    ))}
  </ul>
);

const rulesOf = (parts: ScorePart[]) => parts.flatMap((part) => (part.rule ? [part.rule] : []));

export function CreatorEvidence({ creator, open }: { creator: Creator; open: boolean }) {
  // The list leaves out what the videos say, because it is long. It is fetched for the one that is opened.
  const { data, isLoading } = useQuery({ queryKey: ["creators", "one", String(creator.id)], queryFn: () => api.get<Creator>(`/creators/${creator.id}`), enabled: open && !creator.excerpts });
  const excerpts = creator.excerpts ?? data?.excerpts;
  const rules = [...(creator.filtered_reason ? [creator.filtered_reason] : []), ...rulesOf(creator.score_parts)];
  const metrics: [string, ReactNode][] = [
    [t("queue.stats.subscribers"), creator.subscribers ? compact(creator.subscribers) : t("common.unknown")],
    [t("queue.stats.views"), `${compact(creator.avg_views)}${creator.view_sub_ratio ? `, ${t("queue.stats.ofSubs", { percent: percent(creator.view_sub_ratio) })}` : ""}`],
    [t("queue.stats.engagement"), percent(creator.engagement_rate, 1)],
    [t("queue.stats.shorts"), percent(creator.shorts_ratio)],
    [t("queue.stats.cadence"), `${t("queue.stats.perWeek", { count: creator.uploads_per_week.toFixed(1) })}${creator.last_upload_at ? `, ${ago(creator.last_upload_at)}` : ""}`],
    [t("queue.speaks"), creator.spoken_confidence > 0 ? `${languageName(creator.spoken_language)}, ${t("queue.confidence", { percent: percent(creator.spoken_confidence) })}` : t("queue.why.noCaptions")],
  ];
  return (
    <div className="grid gap-x-8 gap-y-5 @lg:grid-cols-2">
      <Block title={t("queue.debate.metrics")}>
        <Facts rows={metrics} />
      </Block>
      <Block title={t("queue.debate.said")}>
        {isLoading ? (
          <Skeleton className="h-16" />
        ) : excerpts?.length ? (
          <div className="grid gap-2.5">
            {excerpts.map((excerpt) => (
              <figure key={excerpt.title}>
                <blockquote className="line-clamp-4 border-s-2 border-line-strong ps-3 text-ink">{excerpt.text}</blockquote>
                <figcaption className="mt-1 ps-3.5 text-xs text-ink-secondary">{[excerpt.title, languageName(excerpt.language)].filter(Boolean).join(" · ")}</figcaption>
              </figure>
            ))}
          </div>
        ) : (
          <p className="text-ink-secondary">{t("queue.debate.noTranscript")}</p>
        )}
      </Block>
      {creator.integrity_notes.length > 0 && (
        <Block title={t("queue.debate.integrity")}>
          <Lines items={creator.integrity_notes} />
        </Block>
      )}
      {rules.length > 0 && (
        <Block title={t("queue.debate.rules")}>
          <Lines items={rules} />
        </Block>
      )}
    </div>
  );
}

export function EntityEvidence({ entity }: { entity: Entity }) {
  const rules = [...(entity.filtered_reason ? [entity.filtered_reason] : []), ...rulesOf(entity.score_parts)];
  return (
    <div className="grid gap-x-8 gap-y-5 @lg:grid-cols-2">
      <Block title={t("entities.origin")}>
        <Facts
          rows={[
            [t("entities.source"), humanize(entity.source_plugin)],
            [t("entities.reference"), entity.external_id],
            [t("entities.found"), ago(entity.discovered_at)],
          ]}
        />
      </Block>
      {entity.ai_reason && (
        <Block title={t("entities.why")}>
          <p className="text-ink">{entity.ai_reason}</p>
        </Block>
      )}
      {rules.length > 0 && (
        <Block title={t("queue.debate.rules")}>
          <Lines items={rules} />
        </Block>
      )}
    </div>
  );
}
