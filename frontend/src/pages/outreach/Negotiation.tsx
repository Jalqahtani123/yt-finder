import { useMutation } from "@tanstack/react-query";
import clsx from "clsx";
import { useState, type FormEvent } from "react";
import { Badge, Button, Field, Input, Select, Textarea } from "../../components/ui";
import { api } from "../../lib/api";
import { compact, money } from "../../lib/format";
import { t } from "../../lib/i18n";
import { useCan } from "../../lib/session";
import { toast, toastError } from "../../lib/toast";
import type { Advice, Conversation, PriceEstimate, RateRow, VideoFormat } from "../../lib/types";
import { useChange } from "../../lib/useChange";
import { FORMATS } from "./formats";

const VERDICT_TONE = { good: "good", fair: "good", high: "warn", too_high: "bad", unknown: "neutral" } as const;

/** Where a quote falls against the fair range, on one shared scale. */
function PriceScale({ fair, quote, currency }: { fair: PriceEstimate; quote: number | null; currency: string }) {
  const max = Math.max(fair.price_high * 1.35, (quote ?? 0) * 1.1);
  const at = (value: number) => `${(100 * value) / max}%`;
  return (
    <div className="pt-1 pb-5" aria-hidden>
      <div className="relative h-2 rounded-full bg-sunken">
        <span className="absolute inset-y-0 rounded-full bg-(--series-1)" style={{ left: at(fair.price_low), width: at(fair.price_high - fair.price_low) }} />
        {quote !== null && <span className="absolute -inset-y-1 w-0.5 rounded bg-ink ring-2 ring-raised" style={{ left: at(quote) }} />}
        {quote !== null && (
          <span className="absolute top-3.5 -translate-x-1/2 text-xs font-medium whitespace-nowrap" style={{ left: `clamp(2.5rem, ${at(quote)}, calc(100% - 2.5rem))` }}>
            {money(quote, currency)}
          </span>
        )}
      </div>
    </div>
  );
}

function Options({ advice, creatorId, currency }: { advice: Advice; creatorId: number; currency: string }) {
  const canEdit = useCan("REVIEWER");
  const change = useChange("outreach");
  if (advice.verdict === "unknown")
    return <p className="text-[13px] text-muted">{advice.reason === "currency" ? t("outreach.negotiation.currency", { currency: advice.currency, ours: currency }) : t("outreach.negotiation.noViews")}</p>;
  return (
    <ul className="grid gap-2">
      {advice.options.map((option) => (
        <li key={option.id} className={clsx("rounded-md border p-3", option.id === advice.recommended ? "border-accent" : "border-line")}>
          <div className="flex flex-wrap items-center justify-between gap-x-2 gap-y-1 text-[13px]">
            <span className="flex items-center gap-1.5 font-medium">
              {t(`outreach.negotiation.${option.id}`)} {option.id === advice.recommended && <Badge tone="accent">{t("outreach.negotiation.suggested")}</Badge>}
            </span>
            <span className="tabular-nums">
              {option.id === "hybrid"
                ? t("outreach.negotiation.hybridPrice", { base: money(option.price, currency), bonus: money(option.bonus ?? 0, currency, 2), cap: money(option.cap ?? 0, currency) })
                : money(option.price, currency)}
            </span>
          </div>
          <details className="mt-1.5 text-[13px]">
            <summary className="text-muted hover:text-ink">{t("outreach.conversation.message")}</summary>
            <p className="mt-1.5 whitespace-pre-wrap text-muted">{option.message}</p>
            {canEdit && (
              <Button size="sm" className="mt-2" busy={change.isPending} onClick={() => change.mutate(() => api.post(`/outreach/${creatorId}/messages`, { text: option.message }), { onSuccess: () => toast(t("outreach.negotiation.used")) })}>
                {t("outreach.negotiation.use")}
              </Button>
            )}
          </details>
        </li>
      ))}
    </ul>
  );
}

export function Negotiation({ data, currency }: { data: Conversation; currency: string }) {
  const initial = (data.creator.recommended_format || "integration") as VideoFormat;
  const [format, setFormat] = useState<VideoFormat>(data.advice?.format ?? initial);
  const [quote, setQuote] = useState(data.advice?.currency === currency ? String(data.advice.quote) : "");
  const [advice, setAdvice] = useState<Advice | null>(data.advice);
  const [card, setCard] = useState("");
  const id = data.creator.id;
  const compare = useMutation({
    mutationFn: (wanted: VideoFormat) => api.post<Advice>(`/outreach/${id}/negotiate`, { price: Number(quote), format: wanted }),
    onSuccess: setAdvice,
    onError: toastError,
  });
  const read = useMutation({ mutationFn: () => api.post<RateRow[]>(`/outreach/${id}/rate-card`, { text: card }), onError: toastError });
  const fair = data.fair[format];
  const shown = advice?.format === format ? advice : null;
  return (
    <aside className="grid min-w-0 content-start gap-4 border-line max-lg:border-t max-lg:pt-4 lg:border-l lg:pl-6">
      <section>
        <div className="flex items-start justify-between gap-2">
          <div>
            <h3 className="text-[13px] font-medium text-muted">{t("outreach.negotiation.fair")}</h3>
            <p className="text-lg font-semibold tabular-nums">
              {money(fair.price_low, currency)} – {money(fair.price_high, currency)}
            </p>
          </div>
          <Select
            aria-label={t("outreach.negotiation.format")}
            className="h-8 max-w-42 text-[13px]"
            value={format}
            onChange={(e) => {
              const next = e.target.value as VideoFormat;
              setFormat(next);
              if (Number(quote) > 0) compare.mutate(next);
            }}
          >
            {FORMATS.map((item) => (
              <option key={item} value={item}>
                {t(`outreach.formats.${item}`)}
              </option>
            ))}
          </Select>
        </div>
        <PriceScale fair={fair} quote={shown?.currency === currency ? shown.quote : null} currency={currency} />
        <p className="text-[13px] text-muted">
          {t("outreach.negotiation.for", { views: compact(fair.expected_views) })}, {t("outreach.negotiation.cpm", { low: money(fair.cpm_low, currency, 2), high: money(fair.cpm_high, currency, 2) })}
        </p>
        <details className="mt-1 text-[13px]">
          <summary className="text-muted hover:text-ink">{t("outreach.negotiation.why")}</summary>
          <dl className="mt-1.5 grid grid-cols-[1fr_auto] gap-x-3 gap-y-1">
            {fair.factors.map((factor) => (
              <div key={factor.label} className="contents">
                <dt className="text-muted">{factor.label}</dt>
                <dd className="text-right font-mono text-xs leading-5">{factor.value}</dd>
              </div>
            ))}
          </dl>
        </details>
      </section>
      <form
        className="flex items-end gap-2"
        onSubmit={(event: FormEvent) => {
          event.preventDefault();
          compare.mutate(format);
        }}
      >
        <div className="flex-1">
          <Field label={`${t("outreach.negotiation.quote")} (${currency})`}>{(field) => <Input id={field} type="number" min={1} step="any" required value={quote} onChange={(e) => setQuote(e.target.value)} />}</Field>
        </div>
        <Button type="submit" busy={compare.isPending}>
          {t("outreach.negotiation.check")}
        </Button>
      </form>
      {shown && (
        <section className="grid gap-2.5">
          <p className="flex flex-wrap items-center gap-2 text-[13px] text-muted">
            <Badge tone={VERDICT_TONE[shown.verdict]}>{t(`outreach.negotiation.verdicts.${shown.verdict}`)}</Badge>
            {shown.quote_cpm !== null && shown.verdict !== "unknown" && t("outreach.negotiation.theirCpm", { cpm: money(shown.quote_cpm, currency, 2) })}
          </p>
          <Options advice={shown} creatorId={id} currency={currency} />
        </section>
      )}
      <details className="text-[13px]">
        <summary className="font-medium">{t("outreach.negotiation.rateCard")}</summary>
        <div className="mt-2 grid gap-2">
          <Textarea aria-label={t("outreach.negotiation.rateCard")} placeholder={"Integration $400\nDedicated $1,200"} value={card} onChange={(e) => setCard(e.target.value)} />
          <p className="text-muted">{t("outreach.negotiation.rateCardHelp")}</p>
          <Button size="sm" className="justify-self-start" disabled={!card.trim()} busy={read.isPending} onClick={() => read.mutate()}>
            {t("outreach.negotiation.readCard")}
          </Button>
          {read.data?.map((row) => (
            <div key={row.line} className="border-t border-line pt-2">
              <p className="flex items-start justify-between gap-2">
                <span className="min-w-0 truncate" title={row.line}>{row.line}</span>
                <Badge tone={VERDICT_TONE[row.verdict]}>{t(`outreach.negotiation.verdicts.${row.verdict}`)}</Badge>
              </p>
              <p className="text-muted">
                {t("outreach.negotiation.fair")}: {money(row.fair.price_low, currency)} – {money(row.fair.price_high, currency)}
                {!row.format_found && ` (${t("outreach.negotiation.unknownFormat", { format: t(`outreach.formats.${row.format}`) })})`}
              </p>
            </div>
          ))}
        </div>
      </details>
    </aside>
  );
}
