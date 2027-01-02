import type { ReactNode } from "react";
import { dateTime, money } from "../lib/format";
import { t } from "../lib/i18n";
import type { Brief } from "../lib/types";
import { CopyButton } from "./CopyButton";
import { PublishChecklist } from "./PublishChecklist";

const Section = ({ title, actions, children }: { title: string; actions?: ReactNode; children: ReactNode }) => (
  <section className="print:break-inside-avoid">
    <div className="mb-2 flex flex-wrap items-center justify-between gap-x-4 gap-y-1">
      <h2 className="text-lg font-semibold">{title}</h2>
      {actions && <div className="-me-2.5 flex flex-wrap print:hidden">{actions}</div>}
    </div>
    {children}
  </section>
);

const Fact = ({ label, children, note }: { label: string; children: ReactNode; note?: ReactNode }) => (
  <div className="min-w-0 bg-surface px-4 py-3 print:px-0 print:py-1.5">
    <dt className="text-sm text-ink-secondary">{label}</dt>
    <dd className="mt-0.5 text-lg font-semibold tnum [overflow-wrap:anywhere]">{children}</dd>
    {note && <dd className="text-sm text-ink-secondary">{note}</dd>}
  </div>
);

/** When it goes live: where the creator is, or where the reader is if that is not known, and in UTC beside it. */
function GoesLive({ brief }: { brief: Brief }) {
  if (!brief.drop_at) return <Fact label={t("outreach.brief.live")}>{t("outreach.brief.tba")}</Fact>;
  const zone = brief.timezone === "UTC" ? Intl.DateTimeFormat().resolvedOptions().timeZone : brief.timezone;
  return (
    <>
      {zone !== "UTC" && (
        <Fact label={t("outreach.brief.yourTime")} note={zone.replace(/_/g, " ")}>
          {dateTime(brief.drop_at, zone)}
        </Fact>
      )}
      <Fact label={t("outreach.brief.live")} note="UTC">
        {dateTime(brief.drop_at, "UTC")}
      </Fact>
    </>
  );
}

/** With a token the ticks of the checklist are kept for the next visit. */
export function BriefView({ brief, token }: { brief: Brief; token?: string }) {
  return (
    <div className="grid gap-8 text-reading print:gap-5">
      {brief.pitch && (
        <Section title={t("outreach.brief.about", { product: brief.product })}>
          <p className="text-ink-secondary">{brief.pitch}</p>
          {brief.product_url && (
            <a href={brief.product_url} target="_blank" rel="noreferrer noopener" className="tap text-accent [overflow-wrap:anywhere] hover:underline">
              {brief.product_url}
            </a>
          )}
        </Section>
      )}
      <Section title={t("outreach.brief.glance")}>
        <dl className="grid gap-px overflow-hidden rounded-lg border border-line bg-line sm:grid-cols-2 print:grid-cols-2 print:gap-0 print:border-0">
          <GoesLive brief={brief} />
          {brief.price > 0 && <Fact label={t("outreach.brief.fee")}>{money(brief.price, brief.currency)}</Fact>}
          <Fact label={t("outreach.brief.code")}>
            <span className="font-mono">{brief.tracking_code}</span>
          </Fact>
          <div className="min-w-0 bg-surface px-4 py-3 sm:col-span-full print:col-span-full print:px-0 print:py-1.5">
            <dt className="text-sm text-ink-secondary">{t("outreach.brief.format")}</dt>
            <dd className="mt-0.5 font-medium">{brief.format_label}</dd>
          </div>
        </dl>
      </Section>
      <Section
        title={t("outreach.brief.snippet")}
        actions={
          <>
            <CopyButton size="sm" variant="ghost" text={brief.tracking_url} label={t("outreach.brief.copyTracking")} />
            <CopyButton size="sm" variant="ghost" text={brief.description_snippet} label={t("outreach.brief.copyBlock")} />
          </>
        }
      >
        <pre className="rounded-lg border border-line bg-sunken px-4 py-3 font-mono text-sm leading-relaxed [overflow-wrap:anywhere] whitespace-pre-wrap">{brief.description_snippet}</pre>
      </Section>
      <Section title={t("outreach.brief.hooks")}>
        <ol className="grid list-decimal gap-2 ps-5 marker:text-ink-muted">
          {brief.hooks.map((hook) => (
            <li key={hook} className="ps-1">
              {hook}
            </li>
          ))}
        </ol>
      </Section>
      {brief.notes && (
        <Section title={t("outreach.brief.notes")}>
          <p className="whitespace-pre-wrap">{brief.notes}</p>
        </Section>
      )}
      <Section title={t("outreach.brief.before")}>
        <PublishChecklist brief={brief} token={token} />
      </Section>
    </div>
  );
}
