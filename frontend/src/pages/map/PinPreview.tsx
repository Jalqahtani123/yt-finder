import clsx from "clsx";
import { Check, Globe, LoaderCircle, Mail, MessageCircle, Phone, Send, Undo2, X } from "lucide-react";
import type { ReactNode } from "react";
import { Handle, usePull } from "../../components/BottomSheet";
import { LoadError } from "../../components/Empty";
import { FieldValue, KindTile, placeLine, present } from "../../components/EntityCard";
import { canDecide } from "../../components/LeadActions";
import { lookOf } from "../../components/MapCanvas";
import { Badge, Bar, Button, IconButton, Kbd, Skeleton } from "../../components/ui";
import { SKIP_MENU, SkipMenu } from "../../components/SkipMenu";
import { useWriter } from "../../components/Writer";
import { Needs } from "../../components/Needs";
import { useFields } from "../../lib/entities";
import { ago } from "../../lib/format";
import { t } from "../../lib/i18n";
import type { Action } from "../../lib/review";
import { scoreTone, TONE_TEXT } from "../../lib/score";
import { useSnooze } from "../../lib/snooze";
import type { Entity, EntityField, MapPin } from "../../lib/types";

const PIN_TONE = { pending: "warning", shortlisted: "info", approved: "positive", contacted: "accent", rejected: "danger", scanning: "info" } as const;

const worth = (field: EntityField) => (field.type === "rating" ? 0 : field.key.includes("hours") ? 1 : field.type === "number" ? 2 : 3);

/** The one fact worth a glance: its rating or hours if the finder has them, otherwise when it was found. */
function KeyFact({ entity }: { entity: Entity }) {
  const fields = useFields(entity.entity_type).filter((field) => !field.badge && field.type !== "tags" && field.type !== "url" && present(entity.attributes[field.key]));
  const field = fields.sort((a, b) => worth(a) - worth(b)).at(0);
  return (
    <p className="flex justify-between gap-4 text-sm">
      <span className="shrink-0 text-ink-secondary">{field ? field.label : t("entities.found")}</span>
      <span className="truncate text-end">{field ? <FieldValue value={entity.attributes[field.key]} field={field} /> : ago(entity.discovered_at)}</span>
    </p>
  );
}

function Contacts({ entity }: { entity: Entity }) {
  const { email, phone, discord } = entity.contacts;
  const links: [string, ReactNode, string | undefined][] = [
    [email ?? "", <Mail key="i" className="size-4" />, `mailto:${email}`],
    [phone ?? "", <Phone key="i" className="size-4" />, `tel:${phone?.replace(/[^+\d]/g, "")}`],
    [entity.url, <Globe key="i" className="size-4" />, entity.url],
    [discord ?? "", <MessageCircle key="i" className="size-4" />, undefined],
  ];
  const shown = links.filter(([value]) => value);
  if (!shown.length) return <p className="text-sm text-ink-secondary">{t("entities.noContact")}</p>;
  const look = "press inline-flex size-(--control-h) items-center justify-center rounded-md border border-line text-ink-secondary";
  return (
    <p className="flex gap-1.5">
      {shown.map(([value, icon, href]) =>
        href ? (
          <a key={value} href={href} target={href.startsWith("http") ? "_blank" : undefined} rel="noreferrer noopener" aria-label={value} title={value} className={clsx(look, "hover:border-line-strong hover:text-ink")}>
            {icon}
          </a>
        ) : (
          <span key={value} role="img" aria-label={value} title={value} className={look}>
            {icon}
          </span>
        ),
      )}
    </p>
  );
}

/** What a pin is, and the quick decision. Everything else is one click further, in the details. */
export function PinPreview({ pin, entity, error, retry, act, undo, busy, onDetails, onClose }: { pin: MapPin; entity?: Entity; error: unknown; retry: () => void; act: (action: Action) => void; undo: () => void; busy: boolean; onDetails: () => void; onClose: () => void }) {
  const { snooze } = useSnooze();
  const writer = useWriter();
  const pull = usePull(onClose);
  const look = lookOf(pin);
  const score = entity?.ai_score ?? pin.score;
  const tone = scoreTone(score ?? 0, pin.status === "banned");
  return (
    <section
      aria-label={pin.title}
      data-part="preview"
      style={pull.style}
      className="rise scroll-slim absolute z-[1200] grid gap-3 bg-elevated p-(--card-p) shadow-overlay max-md:inset-x-0 max-md:bottom-0 max-md:max-h-full max-md:overflow-y-auto max-md:rounded-t-2xl max-md:pt-5 md:start-3 md:bottom-3 md:w-80 md:rounded-lg lg:bottom-9"
    >
      <header {...pull.handle} className="flex items-start gap-3 max-md:touch-none">
        <Handle />
        <KindTile type={pin.entity_type} size={36} />
        <div className="min-w-0 flex-1">
          <h2 className="leading-tight font-semibold break-words">{pin.title}</h2>
          <p className="text-sm break-words text-ink-secondary">{(entity ? [entity.subtitle, placeLine(entity)] : [pin.subtitle, pin.city]).filter(Boolean).join(" · ")}</p>
        </div>
        <IconButton label={t("map.close")} className="-mt-1.5 -me-1.5" onClick={onClose}>
          <X className="size-4" />
        </IconButton>
      </header>
      {pin.status === "scanning" ? (
        <p role="status" className="flex items-center gap-2.5 text-sm text-ink-secondary">
          <LoaderCircle className="size-4 shrink-0 animate-spin text-accent" aria-hidden /> {t("map.checking")}
        </p>
      ) : error && !entity ? (
        <LoadError error={error} retry={retry} />
      ) : (
        <>
          <div>
            <p className="flex items-center justify-between gap-3 text-sm">
              <span className="text-ink-secondary">{t("queue.sort.score")}</span>
              <span className="flex items-center gap-2">
                <Badge tone={PIN_TONE[look]}>{t(`map.status.${look}`)}</Badge>
                <span className={clsx("font-semibold tnum", TONE_TEXT[tone])}>{score}</span>
              </span>
            </p>
            <Bar share={(score ?? 0) / 100} tone={tone === "plain" ? "muted" : tone} className="mt-1.5" />
          </div>
          {entity ? (
            <>
              <KeyFact entity={entity} />
              <div className="flex items-center justify-between gap-2">
                <Contacts entity={entity} />
                <Button size="sm" variant="ghost" className="-me-2" onClick={onDetails}>
                  {t("map.details")}
                </Button>
              </div>
            </>
          ) : (
            <Skeleton className="h-16" />
          )}
          {entity && <Needs role="REVIEWER">
            <div className="flex gap-2">
              {canDecide(entity) ? (
                <>
                  <Button variant="positive" className="flex-1" icon={<Check className="size-4" />} disabled={busy} onClick={() => act("approve")}>
                    {t("queue.approve")} <Kbd className="max-lg:hidden">A</Kbd>
                  </Button>
                  <SkipMenu grow hint id={SKIP_MENU} busy={busy} onSnooze={(preset) => void snooze(entity, preset).then((done) => done && onClose())} onSkip={() => act("skip")} />
                </>
              ) : (
                <>
                  {entity.status === "approved" && (
                    <Button variant="primary" className="flex-1" icon={<Send className="size-4" />} busy={writer.busy} onClick={() => writer.start(entity)}>
                      {t(entity.contact_id ? "queue.openOutreach" : "entities.outreach")}
                    </Button>
                  )}
                  <Button className="flex-1" icon={<Undo2 className="size-4" />} disabled={busy} onClick={undo}>
                    {t("queue.undo")}
                  </Button>
                </>
              )}
            </div>
          </Needs>}
        </>
      )}
      {writer.dialog}
    </section>
  );
}
