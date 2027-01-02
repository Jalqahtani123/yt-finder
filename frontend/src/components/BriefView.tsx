import { Copy } from "lucide-react";
import type { ReactNode } from "react";
import { copyText } from "../lib/copy";
import { dateTime, money } from "../lib/format";
import { t } from "../lib/i18n";
import type { Brief } from "../lib/types";
import { IconButton } from "./ui";

const Section = ({ title, children }: { title: string; children: ReactNode }) => (
  <section className="print:break-inside-avoid">
    <h2 className="mb-1.5 text-base font-semibold">{title}</h2>
    {children}
  </section>
);

export function BriefView({ brief }: { brief: Brief }) {
  const facts: [string, ReactNode][] = [[t("outreach.brief.format"), brief.format_label]];
  if (brief.drop_at) {
    // Where the creator is. If that is not known, where the reader is.
    const zone = brief.timezone === "UTC" ? Intl.DateTimeFormat().resolvedOptions().timeZone : brief.timezone;
    facts.push([
      t("outreach.brief.live"),
      <>
        <span className="print:me-2">{dateTime(brief.drop_at, "UTC")} UTC</span>
        {zone !== "UTC" && <span className="block text-ink-secondary print:inline">{t("outreach.brief.yourTime", { time: dateTime(brief.drop_at, zone), zone: zone.replace(/_/g, " ") })}</span>}
      </>,
    ]);
  } else facts.push([t("outreach.brief.live"), t("outreach.brief.tba")]);
  if (brief.price) facts.push([t("outreach.brief.fee"), money(brief.price, brief.currency)]);
  facts.push([t("outreach.brief.code"), <span className="font-mono">{brief.tracking_code}</span>]);
  return (
    <div className="grid gap-6 text-base">
      {brief.pitch && (
        <Section title={t("outreach.brief.about", { product: brief.product })}>
          <p className="text-ink-secondary">{brief.pitch}</p>
          {brief.product_url && (
            <a href={brief.product_url} target="_blank" rel="noreferrer noopener" className="text-accent [overflow-wrap:anywhere] hover:underline">
              {brief.product_url}
            </a>
          )}
        </Section>
      )}
      <Section title={t("outreach.brief.glance")}>
        <dl className="grid grid-cols-[7rem_1fr] gap-y-1.5">
          {facts.map(([label, value]) => (
            <div key={label} className="contents">
              <dt className="text-ink-secondary">{label}</dt>
              <dd>{value}</dd>
            </div>
          ))}
        </dl>
      </Section>
      <Section title={t("outreach.brief.snippet")}>
        <div className="flex items-start gap-2 rounded-md border border-line bg-sunken py-1.5 pe-1.5 ps-3">
          <pre className="flex-1 py-1 font-mono text-sm [overflow-wrap:anywhere] whitespace-pre-wrap">{brief.description_snippet}</pre>
          <IconButton className="print:hidden" label={t("common.copy")} onClick={() => void copyText(brief.description_snippet)}>
            <Copy className="size-4" />
          </IconButton>
        </div>
      </Section>
      <Section title={t("outreach.brief.hooks")}>
        <ol className="grid list-decimal gap-1.5 ps-5 marker:text-ink-muted">
          {brief.hooks.map((hook) => (
            <li key={hook}>{hook}</li>
          ))}
        </ol>
      </Section>
      {brief.notes && (
        <Section title={t("outreach.brief.notes")}>
          <p className="whitespace-pre-wrap">{brief.notes}</p>
        </Section>
      )}
      <Section title={t("outreach.brief.before")}>
        <ul className="grid list-disc gap-1 ps-5 text-ink-secondary marker:text-ink-muted">
          <li>{brief.disclosure}</li>
          <li>{t("outreach.brief.keepLink")}</li>
        </ul>
      </Section>
    </div>
  );
}
