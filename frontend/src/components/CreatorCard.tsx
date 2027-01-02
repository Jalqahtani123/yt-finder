import clsx from "clsx";
import { AtSign, Copy, Film, Mail, MessageCircle, ShieldAlert, ShieldCheck, ShieldQuestion } from "lucide-react";
import type { ReactNode } from "react";
import { ago, compact, languageName, money, percent, region } from "../lib/format";
import { copyText } from "../lib/copy";
import { t, tCode } from "../lib/i18n";
import { useWorkspace } from "../lib/session";
import { creatorBreakdown, creatorDebate, scoreTone, TONE_TEXT } from "../lib/score";
import type { Creator } from "../lib/types";
import { DuplicateBanner } from "./DuplicateBanner";
import { TagBadges } from "./LeadTags";
import { Takeaway } from "./LeadNotesPanel";
import { AuditorDebateCard } from "./AuditorDebateCard";
import { CreatorEvidence } from "./Evidence";
import { ScoreBreakdownCard } from "./ScoreBreakdownCard";
import { Avatar, Badge } from "./ui";

const INTEGRITY = {
  verified: { tone: "positive", icon: <ShieldCheck className="size-3.5" /> },
  needs_review: { tone: "warning", icon: <ShieldQuestion className="size-3.5" /> },
  suspected: { tone: "danger", icon: <ShieldAlert className="size-3.5" /> },
} as const;

export const IntegrityBadge = ({ creator }: { creator: Creator }) => (
  <span title={creator.integrity_notes.join(". ")}>
    <Badge {...INTEGRITY[creator.integrity_badge]}>{t(`queue.integrity.${creator.integrity_badge}`)}</Badge>
  </span>
);

/** A score in a list. What it is made of is on the card. */
export function Score({ value, failed }: { value: number; failed?: boolean }) {
  return <span className={clsx("text-base font-semibold tnum", TONE_TEXT[scoreTone(value, failed)])}>{value}</span>;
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

const time = (seconds: number) => `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`;

/** A find that failed a check, whatever its score says. */
export const failedCheck = (creator: Creator) => creator.integrity_badge === "suspected" || creator.status === "banned";

/** The score, both sides and the fair price: everything that bears on the decision. */
export function CreatorVerdict({ creator }: { creator: Creator }) {
  const currency = useWorkspace()?.currency;
  return (
    <div className="divide-y divide-line">
      <ScoreBreakdownCard score={creator.ai_score} failed={failedCheck(creator)} breakdown={creatorBreakdown(creator)} />
      <AuditorDebateCard
        creator
        debate={creatorDebate(creator)}
        offer={
          creator.cpm_high > 0 && (
            <>
              <span>{t("queue.debate.price", { low: money(creator.cpm_low, currency), high: money(creator.cpm_high, currency) })}</span>
              <span>{t("queue.debate.format", { format: tCode("queue.formats", creator.recommended_format) })}</span>
            </>
          )
        }
        evidence={(open) => <CreatorEvidence creator={creator} open={open} />}
      />
    </div>
  );
}

export function CreatorContacts({ creator }: { creator: Creator }) {
  return (
    <div className="grid justify-items-start gap-1.5">
      {creator.email && <CopyLine icon={<Mail className="size-3.5" />} value={creator.email} />}
      {creator.discord && <CopyLine icon={<MessageCircle className="size-3.5" />} value={creator.discord} />}
      {creator.twitter && <CopyLine icon={<AtSign className="size-3.5" />} value={`x.com/${creator.twitter}`} />}
      {creator.instagram && <CopyLine icon={<AtSign className="size-3.5" />} value={`instagram.com/${creator.instagram}`} />}
      {!creator.email && !creator.discord && !creator.twitter && !creator.instagram && <p className="text-sm text-ink-secondary">{t("queue.noContact")}</p>}
    </div>
  );
}

export function CreatorCard({ creator, actions, details }: { creator: Creator; actions?: ReactNode; details?: ReactNode }) {
  const currency = useWorkspace()?.currency;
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
          <a href={creator.url} target="_blank" rel="noreferrer" className="hit inline-block max-w-full truncate text-sm text-ink-secondary hover:text-accent hover:underline">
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
            <TagBadges tags={creator.tags} />
          </div>
        </div>
        {details}
      </header>
      <DuplicateBanner lead={`creator:${creator.id}`} />
      <Takeaway text={creator.pinned_note} className="mx-4 mb-4" />

      {creator.filtered_reason && <p className="border-t border-line bg-warning-soft px-4 py-2 text-sm text-warning">{creator.filtered_reason}</p>}
      <div className="border-t border-line">
        <CreatorVerdict creator={creator} />
      </div>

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

      {creator.pitch_hook && (
        <div className="border-b border-line px-4 py-3.5">
          <h3 className="mb-1 text-sm font-semibold">{t("queue.hook")}</h3>
          <p className="max-w-prose">{creator.pitch_hook}</p>
        </div>
      )}

      <div className="grid gap-5 p-4 md:grid-cols-[1fr_2fr]">
        <section className="min-w-0">
          <h3 className="mb-2 text-sm font-semibold">{t("queue.contact")}</h3>
          <CreatorContacts creator={creator} />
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
