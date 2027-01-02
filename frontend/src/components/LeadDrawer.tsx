import { useQuery } from "@tanstack/react-query";
import { X } from "lucide-react";
import { useId, useState, type ReactNode } from "react";
import { Link } from "react-router";
import { useKeys } from "../hooks/useKeys";
import { api } from "../lib/api";
import { typeName } from "../lib/entities";
import { ago, compact, dateTime, languageName } from "../lib/format";
import { t, tCode } from "../lib/i18n";
import { idOf, isEntity, pathOf, reasonsFor, refOf, useLead, type Lead } from "../lib/lead";
import { useReview } from "../lib/review";
import { isSnoozed, useSnooze } from "../lib/snooze";
import type { Creator, Promo, PromoResult } from "../lib/types";
import { ActivityTimeline } from "./ActivityTimeline";
import { CreatorContacts, CreatorVerdict, IntegrityBadge } from "./CreatorCard";
import { Drawer } from "./Dialog";
import { LoadError } from "./Empty";
import { EntityContacts, EntityFacts, EntityVerdict, KindTile, placeLine } from "./EntityCard";
import { DuplicateBanner } from "./DuplicateBanner";
import { LeadActions } from "./LeadActions";
import { LeadTags } from "./LeadTags";
import { LeadNotesPanel, Takeaway } from "./LeadNotesPanel";
import { LinkStatus } from "./LinkStatus";
import { RejectModal } from "./review";
import { Sparkline } from "./Sparkline";
import { Avatar, Badge, IconButton, Skeleton, type Tone } from "./ui";
import { useWriter } from "./Writer";

const STATUS_TONE: Record<string, Tone> = { pending: "warning", approved: "positive", rejected: "danger", banned: "danger", skipped: "neutral", filtered: "neutral" };

const Section = ({ title, children }: { title?: string; children: ReactNode }) => (
  <section className="p-(--card-p)">
    {title && <h3 className="mb-2 text-sm font-semibold">{title}</h3>}
    {children}
  </section>
);

/** Views of the latest videos, oldest first. */
function Views({ creator }: { creator: Creator }) {
  const videos = creator.videos.filter((video) => video.published_at).sort((a, b) => a.published_at!.localeCompare(b.published_at!));
  if (!videos.length) return null;
  return (
    <Section title={t("queue.recent")}>
      <p className="flex items-center gap-3 text-sm text-ink-secondary">
        <Sparkline values={videos.map((video) => video.views)} area />
        {t("queue.viewsTrend", { count: videos.length, latest: compact(videos.at(-1)!.views), average: compact(creator.avg_views) })}
      </p>
    </Section>
  );
}

/** Whether their sponsored video still has the link. Only asked for when there can be one. */
function Booked({ creator }: { creator: Creator }) {
  const { data } = useQuery({ queryKey: ["promos"], queryFn: () => api.get<{ items: Promo[]; results: PromoResult[] }>("/promos"), enabled: creator.stage === "booked" });
  const promo = data?.items.find((item) => item.creator_id === creator.id && item.snapshots.length);
  return promo ? (
    <Section title={t("outreach.promos.checks")}>
      <LinkStatus promo={promo} />
    </Section>
  ) : null;
}

function Body({ lead }: { lead: Lead }) {
  return (
    <>
      {isEntity(lead) ? <EntityVerdict entity={lead} /> : <CreatorVerdict creator={lead} />}
      {!isEntity(lead) && <Booked creator={lead} />}
      {!isEntity(lead) && <Views creator={lead} />}
      <Section title={t("queue.contact")}>{isEntity(lead) ? <EntityContacts entity={lead} /> : <CreatorContacts creator={lead} />}</Section>
      {isEntity(lead) && Object.keys(lead.attributes).length > 0 && (
        <div className="@container">
          <EntityFacts entity={lead} />
        </div>
      )}
      <Section title={t("notes.title")}>
        <LeadNotesPanel lead={refOf(lead)} />
      </Section>
      <ActivityTimeline path={isEntity(lead) ? "entities" : "creators"} id={lead.id} />
    </>
  );
}

/** All there is to know about one lead, over whatever page it was opened from. */
export function LeadDrawer({ lead: ref, onClose }: { lead: string; onClose: () => void }) {
  const path = pathOf(ref);
  const { data: lead, error, refetch } = useLead(ref);
  const { decide, undo } = useReview<Lead>(path);
  const { snooze } = useSnooze();
  const [rejecting, setRejecting] = useState(false);
  const writer = useWriter();
  const id = useId();
  useKeys((event) => {
    if (event.key.toLowerCase() !== "d") return false;
    onClose(); // D opened it, so D closes it
    return true;
  }, id);
  const about = lead && (isEntity(lead) ? [lead.subtitle, placeLine(lead)] : [lead.handle, `${compact(lead.subscribers)} ${t("queue.stats.subscribers").toLowerCase()}`, languageName(lead.spoken_language)]).filter(Boolean).join(" · ");
  return (
    <Drawer side="end" onClose={onClose} label={lead ? t("queue.detailsFor", { name: lead.title }) : t("queue.details")} className="w-full bg-surface sm:max-w-xl">
      <div
        id={id}
        className="flex h-dvh flex-col"
        data-part="lead"
      >
        <header className="flex items-start gap-3 border-b border-line pt-[max(0.75rem,env(safe-area-inset-top))] pb-3 ps-(--card-p) pe-2">
          {lead && (isEntity(lead) ? <KindTile type={lead.entity_type} size={40} /> : <Avatar name={lead.title} src={lead.avatar_url} size={40} />)}
          <div className="min-w-0 flex-1">
            <h2 className="text-lg leading-tight font-semibold break-words">{lead?.title ?? t("common.loading")}</h2>
            <p className="text-sm break-words text-ink-secondary">{about}</p>
            {lead && (
              <p className="mt-1.5 flex flex-wrap gap-1.5">
                <Badge tone={STATUS_TONE[lead.status]}>{tCode("queue.tabs", lead.status)}</Badge>
                {isSnoozed(lead) && <Badge>{t("queue.snooze.until", { when: dateTime(lead.snoozed_until!) })}</Badge>}
                {isEntity(lead) ? <Badge>{typeName(lead.entity_type, undefined, true)}</Badge> : <IntegrityBadge creator={lead} />}
              </p>
            )}
            {lead && <LeadTags lead={lead} />}
            {lead && <Takeaway text={lead.pinned_note} className="mt-2.5" />}
          </div>
          <IconButton label={t("common.close")} onClick={onClose}>
            <X className="size-4" />
          </IconButton>
        </header>
        <div className="scroll-slim min-h-0 flex-1 divide-y divide-line overflow-y-auto">
          {error && !lead ? (
            <LoadError error={error} retry={() => void refetch()} />
          ) : lead ? (
            <>
              <DuplicateBanner lead={ref} onDone={(kept) => kept !== ref && onClose()} />
              <Body lead={lead} />
              <p className="p-(--card-p) text-sm text-ink-secondary">
                <Link to={`/queue?${isEntity(lead) ? `type=${lead.entity_type}&entity` : "creator"}=${idOf(ref)}`} onClick={onClose} className="tap font-medium text-accent hover:underline">
                  {t("map.openCard")}
                </Link>{" "}
                · {t("queue.foundWhen", { when: ago(isEntity(lead) ? lead.discovered_at : lead.found_at) })}
              </p>
            </>
          ) : (
            <div className="grid gap-4 p-(--card-p)">
              <Skeleton className="h-36" />
              <Skeleton className="h-40" />
              <Skeleton className="h-24" />
            </div>
          )}
        </div>
        {lead && (
          <footer className="@container flex flex-wrap items-center gap-2 border-t border-line px-(--card-p) pt-3 pb-[max(0.75rem,env(safe-area-inset-bottom))]">
            <LeadActions compact snooze={(preset) => void snooze(lead, preset)} writer={writer} lead={lead} busy={decide.isPending} undoing={undo.isPending} undo={() => undo.mutate(lead)} act={(action) => (action === "reject" ? setRejecting(true) : decide.mutate({ item: lead, action }))} />
          </footer>
        )}
      </div>
      {writer.dialog}
      {rejecting && lead && (
        <RejectModal
          name={lead.title}
          reasons={reasonsFor(path)}
          onClose={() => setRejecting(false)}
          onSubmit={(rejection) => {
            decide.mutate({ item: lead, ...rejection });
            setRejecting(false);
          }}
        />
      )}
    </Drawer>
  );
}

/** Opens the drawer for a lead and closes it again. */
export function useLeadDrawer(first: string | null = null): [ReactNode, (ref: string) => void] {
  const [ref, setRef] = useState(first);
  return [ref && <LeadDrawer key={ref} lead={ref} onClose={() => setRef(null)} />, setRef];
}
