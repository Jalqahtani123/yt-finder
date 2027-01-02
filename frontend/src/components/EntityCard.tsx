import { AtSign, Briefcase, Building2, CalendarDays, Globe, Mail, MapPin, MessageCircle, Package, Phone, Shapes, User, UserRound, type LucideIcon } from "lucide-react";
import type { ReactNode } from "react";
import { Link } from "react-router";
import { humanize, typeName, useFields } from "../lib/entities";
import { ago, dateTime, region } from "../lib/format";
import { t } from "../lib/i18n";
import { entityBreakdown, entityDebate } from "../lib/score";
import type { Entity, EntityField, EntityKind } from "../lib/types";
import { DuplicateBanner } from "./DuplicateBanner";
import { TagBadges } from "./LeadTags";
import { Takeaway } from "./LeadNotesPanel";
import { AuditorDebateCard } from "./AuditorDebateCard";
import { CopyLine } from "./CreatorCard";
import { EntityEvidence } from "./Evidence";
import { ScoreBreakdownCard } from "./ScoreBreakdownCard";
import { Badge } from "./ui";

export const KIND_ICON: Record<EntityKind, LucideIcon> = { creator: UserRound, business: Building2, place: MapPin, domain: Globe, product: Package, person: User, job: Briefcase, event: CalendarDays, custom: Shapes };

export function KindTile({ type, size = 32 }: { type: EntityKind; size?: number }) {
  const Icon = KIND_ICON[type];
  return (
    <span aria-hidden style={{ width: size, height: size }} className="inline-flex shrink-0 items-center justify-center rounded-md bg-accent-soft text-accent">
      <Icon style={{ width: size * 0.5, height: size * 0.5 }} />
    </span>
  );
}

/** Map and shop data uses codes such as "board_game_cafe". */
const isCode = (value: string) => /^[a-z0-9]+(_[a-z0-9]+)+$/.test(value);
const isUrl = (value: unknown): value is string => typeof value === "string" && /^https?:\/\//i.test(value);
const bare = (url: string) => url.replace(/^https?:\/\/(www\.)?/, "").replace(/\/$/, "");

const External = ({ href, children }: { href: string; children?: ReactNode }) => (
  <a href={href} target="_blank" rel="noreferrer noopener" className="break-all text-accent hover:underline">
    {children ?? bare(href)}
  </a>
);

/** One plugin-defined value, shown according to the type its plugin declared. */
export function FieldValue({ value, field }: { value: unknown; field?: EntityField }): ReactNode {
  if (Array.isArray(value))
    return (
      <span className="flex flex-wrap gap-1">
        {value.map((item) => (
          <Badge key={String(item)}>{String(item)}</Badge>
        ))}
      </span>
    );
  if (typeof value === "boolean") return t(value ? "entities.yes" : "entities.no");
  if (field?.type === "rating" && typeof value === "number") return t("entities.rating", { value: value.toFixed(1) });
  if (field?.type === "date" && typeof value === "string" && !Number.isNaN(Date.parse(value))) return dateTime(value);
  if (typeof value === "number") return new Intl.NumberFormat(undefined, { maximumFractionDigits: 2 }).format(value);
  if (isUrl(value)) return <External href={value} />;
  if (typeof value === "object") return JSON.stringify(value);
  return isCode(String(value)) ? humanize(String(value)) : String(value);
}

export const present = (value: unknown) => value !== null && value !== undefined && value !== "" && !(Array.isArray(value) && !value.length);

export function EntityFacts({ entity }: { entity: Entity }) {
  const fields = useFields(entity.entity_type);
  const declared = fields.filter((field) => present(entity.attributes[field.key]));
  const rest = Object.keys(entity.attributes).filter((key) => present(entity.attributes[key]) && !fields.some((field) => field.key === key));
  const rows: { key: string; label: string; field?: EntityField }[] = [...declared.map((field) => ({ key: field.key, label: field.label, field })), ...rest.map((key) => ({ key, label: humanize(key) }))];
  if (!rows.length) return null;
  return (
    <dl className="grid gap-px border-b border-line bg-line sm:grid-cols-2 @max-md:grid-cols-1">
      {rows.map(({ key, label, field }) => (
        <div key={key} className="min-w-0 bg-surface row last:odd:sm:col-span-2 @max-md:col-span-1">
          <dt className="text-xs text-ink-secondary">{label}</dt>
          <dd className="break-words">
            <FieldValue value={entity.attributes[key]} field={field} />
          </dd>
        </div>
      ))}
    </dl>
  );
}

export function EntityContacts({ entity }: { entity: Entity }) {
  const { email, phone, discord, socials = {} } = entity.contacts;
  const icon = "size-3.5";
  if (!email && !phone && !discord && !Object.keys(socials).length) return <p className="text-sm text-ink-secondary">{t("entities.noContact")}</p>;
  return (
    <div className="grid justify-items-start gap-1.5">
      {email && <CopyLine icon={<Mail className={icon} />} value={email} />}
      {phone && <CopyLine icon={<Phone className={icon} />} value={phone} />}
      {discord && <CopyLine icon={<MessageCircle className={icon} />} value={discord} />}
      {Object.entries(socials).map(([name, value]) => (
        <CopyLine key={name} icon={<AtSign className={icon} />} value={isUrl(value) ? bare(value) : `${name}: ${value}`} />
      ))}
    </div>
  );
}

export const placeLine = (entity: Pick<Entity, "city" | "country">) => [entity.city, region(entity.country)].filter(Boolean).join(", ");

/** The score and both sides of the decision. Nothing about prices for videos here. */
export function EntityVerdict({ entity }: { entity: Entity }) {
  return (
    <div className="divide-y divide-line">
      <ScoreBreakdownCard score={entity.ai_score} failed={entity.status === "banned"} breakdown={entityBreakdown(entity)} />
      <AuditorDebateCard debate={entityDebate(entity)} evidence={() => <EntityEvidence entity={entity} />} />
    </div>
  );
}

export function EntityCard({ entity, actions, details }: { entity: Entity; actions?: ReactNode; details?: ReactNode }) {
  const badges = useFields(entity.entity_type).filter((field) => field.badge && typeof entity.attributes[field.key] === "string");
  const where = placeLine(entity);
  return (
    <article className="@container overflow-clip rounded-lg border border-line bg-surface">
      <header className="flex items-start gap-3.5 p-(--card-p)">
        <KindTile type={entity.entity_type} size={48} />
        <div className="min-w-0 flex-1">
          <h2 className="text-xl leading-tight font-semibold break-words">{entity.title}</h2>
          {entity.subtitle && <p className="text-sm text-ink-secondary">{entity.subtitle}</p>}
          {entity.url && <p className="truncate text-sm"><External href={entity.url} /></p>}
          <div className="mt-2 flex flex-wrap gap-1.5">
            <Badge tone="accent">{typeName(entity.entity_type, undefined, true)}</Badge>
            {badges.map((field) => (
              <Badge key={field.key}>{humanize(String(entity.attributes[field.key]))}</Badge>
            ))}
            <TagBadges tags={entity.tags} />
          </div>
        </div>
        {details}
      </header>
      <DuplicateBanner lead={entity.ref} />
      <Takeaway text={entity.pinned_note} className="mx-(--card-p) mb-(--card-p)" />
      {entity.filtered_reason && <p className="border-t border-line bg-warning-soft row text-warning">{entity.filtered_reason}</p>}
      <div className="border-y border-line">
        <EntityVerdict entity={entity} />
      </div>
      <EntityFacts entity={entity} />
      <div className="grid gap-5 p-(--card-p) sm:grid-cols-2 @max-md:grid-cols-1">
        <section className="min-w-0">
          <h3 className="mb-2 text-sm font-semibold">{t("queue.contact")}</h3>
          <EntityContacts entity={entity} />
        </section>
        <section className="min-w-0 text-sm">
          <h3 className="mb-2 font-semibold">{t("entities.origin")}</h3>
          <div className="grid gap-1 text-ink-secondary">
            {where && <span>{where}</span>}
            {entity.lat !== null && (
              <Link to={`/map?focus=${entity.id}`} className="tap justify-self-start text-accent hover:underline">
                {t("map.showOnMap")}
              </Link>
            )}
            <span>{t("entities.foundBy", { source: humanize(entity.source_plugin), when: ago(entity.discovered_at) })}</span>
          </div>
        </section>
      </div>
      {actions}
    </article>
  );
}
