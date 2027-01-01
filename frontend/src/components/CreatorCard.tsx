import clsx from "clsx";
import { AtSign, Copy, Film, Mail, MessageCircle, ShieldAlert, ShieldCheck, ShieldQuestion } from "lucide-react";
import type { ReactNode } from "react";
import { ago, compact, languageName, money, percent, region } from "../lib/format";
import { copyText } from "../lib/copy";
import { t, tCode } from "../lib/i18n";
import { useWorkspace } from "../lib/session";
import type { Creator } from "../lib/types";
import { Avatar, Badge } from "./ui";

const INTEGRITY = {
  verified: { tone: "positive", icon: <ShieldCheck className="size-3.5" /> },
  needs_review: { tone: "warning", icon: <ShieldQuestion className="size-3.5" /> },
  suspected: { tone: "danger", icon: <ShieldAlert className="size-3.5" /> },
} as const;

const IntegrityBadge = ({ creator }: { creator: Creator }) => (
  <span title={creator.integrity_notes.join(". ")}>
    <Badge {...INTEGRITY[creator.integrity_badge]}>{t(`queue.integrity.${creator.integrity_badge}`)}</Badge>
  </span>
);

export function Score({ value, large }: { value: number; large?: boolean }) {
  const tone = value >= 80 ? "text-positive" : value >= 55 ? "text-ink" : "text-danger";
  return <span className={clsx("font-semibold tnum", large ? "text-3xl tracking-tight" : "text-base", tone)}>{value}</span>;
}

function Stat({ label, value, note }: { label: string; value: ReactNode; note?: ReactNode }) {
  return (
    <div className="min-w-0 bg-surface px-4 py-2.5">
      <dt className="text-xs text-ink-secondary">{label}</dt>
      <dd className="truncate font-medium tnum">
        {value} {note && <span className="text-xs font-normal text-ink-muted">{note}</span>}
      </dd>
    </div>
  );
}

export function CopyLine({ icon, value }: { icon: ReactNode; value: string }) {
  const copy = () => void copyText(value);
  return (
    <button type="button" onClick={copy} aria-label={`${t("common.copy")} ${value}`} className="group tap flex max-w-full items-center gap-2 rounded text-start text-sm hover:text-accent">
      <span className="shrink-0 text-ink-muted">{icon}</span>
      <span className="min-w-0 truncate">{value}</span>
      <Copy className="size-3 shrink-0 text-ink-muted opacity-0 group-hover:opacity-100 group-focus-visible:opacity-100" />
    </button>
  );
}

function Gauge({ label, value, max = 100, bad }: { label: string; value: number; max?: number; bad?: boolean }) {
  return (
    <div className="grid grid-cols-[4.75rem_1fr_1.75rem] items-center gap-2 text-xs">
      <span className="text-ink-secondary">{label}</span>
      <span className="h-1.5 overflow-hidden rounded-full bg-sunken">
        <span className={clsx("block h-full rounded-full", bad ? (value >= 60 ? "bg-danger" : "bg-warning") : "bg-(--series-1)")} style={{ width: `${(100 * value) / max}%` }} />
      </span>
      <span className="text-end tnum">{value}</span>
    </div>
  );
}

function Agent({ name, summary, points, children }: { name: string; summary: string; points?: string[]; children: ReactNode }) {
  return (
    <section className="min-w-0 bg-surface p-4">
      <h3 className="mb-2.5 text-sm font-semibold">{name}</h3>
      <div className="grid gap-1.5">{children}</div>
      <p className="mt-3 text-sm text-ink-secondary">{summary}</p>
      {!!points?.length && (
        <ul className="mt-2 grid list-disc gap-1 ps-4 text-sm marker:text-ink-muted">
          {points.map((point) => (
            <li key={point}>{point}</li>
          ))}
        </ul>
      )}
    </section>
  );
}

const time = (seconds: number) => `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`;

export function CreatorCard({ creator, actions }: { creator: Creator; actions?: ReactNode }) {
  const currency = useWorkspace()?.currency;
  const { scout, auditor, closer } = creator.committee;
  const country = region(creator.country) || t("common.unknown");
  const spoken = languageName(creator.spoken_language) || t("common.unknown");
  const energy = creator.speech.energy;
  const price = (cpm: number) => money((creator.avg_views * cpm) / 1000, currency);
  return (
    <article className="overflow-clip rounded-lg border border-line bg-surface">
      <header className="flex items-start gap-3.5 p-4">
        <Avatar name={creator.title} src={creator.avatar_url} size={52} />
        <div className="min-w-0 flex-1">
          <h2 className="truncate text-xl leading-tight font-semibold">{creator.title}</h2>
          <a href={creator.url} target="_blank" rel="noreferrer" className="tap block max-w-full truncate text-sm text-ink-secondary hover:text-accent hover:underline">
            {creator.handle || creator.url}
          </a>
          <div className="mt-2 flex flex-wrap gap-1.5">
            <IntegrityBadge creator={creator} />
            {creator.platform !== "youtube" && <Badge>{creator.platform.charAt(0).toUpperCase() + creator.platform.slice(1)}</Badge>}
            {creator.source_type !== "search" && creator.source_type !== creator.platform && <Badge tone="accent">{creator.competitor ? t("queue.promotes", { name: creator.competitor }) : tCode("queue.sources", creator.source_type)}</Badge>}
            {creator.brand_safety.map((flag) => (
              <Badge key={flag} tone="danger">
                {tCode("queue.flags", flag)}
              </Badge>
            ))}
          </div>
        </div>
        <div className="shrink-0 text-end" title={t("queue.sort.score")}>
          <Score value={creator.ai_score} large />
          {creator.committee.mode && (
            <p className="text-xs text-ink-muted">
              {creator.committee.mode === "llm" ? t("queue.committee.llm", { model: creator.committee.model ?? "" }) : t("queue.committee.heuristic")}
            </p>
          )}
        </div>
      </header>

      <dl className="grid grid-cols-2 gap-px border-y border-line bg-line sm:grid-cols-4">
        <Stat label={t("queue.stats.subscribers")} value={creator.subscribers ? compact(creator.subscribers) : t("common.unknown")} />
        <Stat label={t("queue.stats.views")} value={compact(creator.avg_views)} note={creator.view_sub_ratio ? t("queue.stats.ofSubs", { percent: percent(creator.view_sub_ratio) }) : undefined} />
        <Stat label={t("queue.stats.engagement")} value={percent(creator.engagement_rate, 1)} />
        <Stat label={t("queue.stats.shorts")} value={percent(creator.shorts_ratio)} />
        <Stat label={t("queue.stats.cadence")} value={t("queue.stats.perWeek", { count: creator.uploads_per_week.toFixed(1) })} note={creator.last_upload_at ? ago(creator.last_upload_at) : undefined} />
        <Stat
          label={t("queue.speaks")}
          value={spoken}
          note={creator.spoken_confidence > 0 ? t("queue.confidence", { percent: percent(creator.spoken_confidence) }) : undefined}
        />
        <Stat label={t("queue.declared")} value={country} />
        <Stat label={t("queue.fairPrice")} value={`${price(creator.cpm_low)}–${price(creator.cpm_high)}`} note={tCode("queue.formats", creator.recommended_format)} />
      </dl>

      {creator.filtered_reason && <p className="border-b border-line bg-warning-soft px-4 py-2 text-sm text-warning">{creator.filtered_reason}</p>}

      {creator.pitch_hook && (
        <div className="border-b border-line px-4 py-3.5">
          <h3 className="mb-1 text-sm font-semibold">{t("queue.hook")}</h3>
          <p className="max-w-prose">{creator.pitch_hook}</p>
        </div>
      )}

      {scout && auditor && closer && (
        <div className="grid gap-px border-b border-line bg-line md:grid-cols-3">
          <Agent name={t("queue.committee.scout")} summary={scout.summary} points={scout.strengths}>
            <Gauge label={t("queue.committee.niche")} value={scout.niche_score} />
            <Gauge label={t("queue.committee.language")} value={scout.language_score} />
            <Gauge label={t("queue.committee.region")} value={scout.region_score} />
            {scout.thumbnail_polish && <Gauge label={t("queue.committee.thumbnails")} value={scout.thumbnail_polish} max={10} />}
          </Agent>
          <Agent
            name={t("queue.committee.auditor")}
            summary={auditor.objections.length ? "" : auditor.summary}
            points={[...auditor.objections, ...(auditor.similar_to_rejected ? [t("queue.committee.similar", { name: auditor.similar_to_rejected })] : [])]}
          >
            <Gauge label={t("queue.committee.risk")} value={auditor.risk_score} bad />
          </Agent>
          <Agent name={t("queue.committee.closer")} summary={closer.reasoning}>
            <Gauge label={t("queue.committee.score")} value={closer.ai_score} />
            <Gauge label={t("queue.committee.promo")} value={closer.promo_score} />
          </Agent>
        </div>
      )}

      <div className="grid gap-5 p-4 md:grid-cols-[1fr_2fr]">
        <section className="min-w-0">
          <h3 className="mb-2 text-sm font-semibold">{t("queue.contact")}</h3>
          <div className="grid justify-items-start gap-1.5">
            {creator.email && <CopyLine icon={<Mail className="size-3.5" />} value={creator.email} />}
            {creator.discord && <CopyLine icon={<MessageCircle className="size-3.5" />} value={creator.discord} />}
            {creator.twitter && <CopyLine icon={<AtSign className="size-3.5" />} value={`x.com/${creator.twitter}`} />}
            {creator.instagram && <CopyLine icon={<AtSign className="size-3.5" />} value={`instagram.com/${creator.instagram}`} />}
            {!creator.email && !creator.discord && !creator.twitter && !creator.instagram && <p className="text-sm text-ink-secondary">{t("queue.noContact")}</p>}
          </div>
          <div className="mt-3 grid gap-1 text-sm text-ink-secondary">
            {energy && energy !== "unknown" && <span>{tCode("queue.energy", energy)}{creator.speech.words_per_minute ? `, ${creator.speech.words_per_minute} wpm` : ""}</span>}
            {!!creator.speech.sponsors?.length && <span>{creator.speech.sponsors.join(", ")}</span>}
            {creator.linked.map((profile) => (
              <a key={profile.id} href={profile.url} target="_blank" rel="noreferrer" className="hover:text-accent hover:underline">
                {t("queue.alsoOn", { platform: profile.platform.charAt(0).toUpperCase() + profile.platform.slice(1), title: profile.title })}
              </a>
            ))}
            {creator.query && <span>{t("queue.foundBy", { query: creator.query })}</span>}
          </div>
        </section>
        <section className="min-w-0">
          <h3 className="mb-2 text-sm font-semibold">{t("queue.recent")}</h3>
          <ul className="grid grid-cols-2 gap-3 sm:grid-cols-4">
            {creator.videos.slice(0, 4).map((video) => (
              <li key={video.video_id} className="min-w-0">
                <div className="relative aspect-video overflow-hidden rounded-md bg-sunken">
                  {video.thumbnail_url ? (
                    <img src={video.thumbnail_url} alt="" loading="lazy" className={clsx("size-full", video.is_short ? "object-contain" : "object-cover")} />
                  ) : (
                    <Film className="absolute inset-0 m-auto size-5 text-line-strong" aria-hidden />
                  )}
                  <span className="absolute end-1 bottom-1 rounded bg-black/75 px-1 tnum text-xs text-white">{time(video.duration_seconds)}</span>
                </div>
                <p className="mt-1 line-clamp-2 text-xs">{video.title}</p>
                <p className="text-xs text-ink-muted">{compact(video.views)}</p>
              </li>
            ))}
          </ul>
        </section>
      </div>
      {actions}
    </article>
  );
}
