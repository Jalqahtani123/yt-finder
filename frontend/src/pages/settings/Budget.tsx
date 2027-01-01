import { useMutation, useQuery } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { Link } from "react-router";
import { Empty, LoadError } from "../../components/Empty";
import { Badge, Button, Field, Input, LinkButton, PageSkeleton, Panel } from "../../components/ui";
import { api } from "../../lib/api";
import { compact, money } from "../../lib/format";
import { t } from "../../lib/i18n";
import { useWorkspace } from "../../lib/session";
import { toastError } from "../../lib/toast";
import type { BudgetPlan, BudgetTier, Pacing } from "../../lib/types";

const TIERS: BudgetTier[] = ["anchor", "mid", "micro"];
const COLOR = { anchor: "bg-(--series-1)", mid: "bg-(--series-2)", micro: "bg-(--series-3)" };
const PACE_TONE = { over_budget: "danger", ahead: "warning", behind: "accent", on_pace: "positive", no_dates: "neutral" } as const;

function PacingPanel({ currency }: { currency: string }) {
  const { data, error, refetch } = useQuery({ queryKey: ["campaigns", "pacing"], queryFn: () => api.get<Pacing[]>("/budget/pacing") });
  if (error && !data) return <LoadError error={error} retry={() => void refetch()} />;
  if (!data) return <PageSkeleton />;
  return (
    <Panel flush title={t("settings.budget.pacing")} hint={t("settings.budget.pacingHint")}>
      {data.map((row) => (
        <div key={row.campaign_id} className="border-t border-line row">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="flex items-center gap-2 text-base font-medium">
              {row.name} <Badge tone={PACE_TONE[row.state]}>{t(`settings.budget.states.${row.state}`)}</Badge>
            </span>
            <span className="text-ink-secondary">
              {t("settings.campaigns.spent", { spent: money(row.spent, currency), budget: money(row.budget, currency) })}
              {row.days_left !== null && ` · ${t("settings.budget.daysLeft", { count: row.days_left })}`}
            </span>
          </div>
          <div className="relative mt-2 h-1.5 rounded-full bg-sunken">
            <span className="block h-full rounded-full bg-accent" style={{ width: `${Math.min(100, (100 * row.spent) / row.budget)}%` }} />
            {row.expected !== null && <span className="absolute -inset-y-1 w-0.5 bg-ink" style={{ left: `${(100 * row.expected) / row.budget}%` }} />}
          </div>
          {row.expected !== null && <p className="mt-1.5 text-ink-secondary">{t("settings.budget.expected", { amount: money(row.expected, currency) })}</p>}
        </div>
      ))}
      {!data.length && <Empty mark="balance-rule" title={t("settings.budget.noCampaigns")} action={<LinkButton to="/settings/campaigns">{t("settings.budget.openCampaigns")}</LinkButton>}>{t("settings.budget.noCampaignsHelp")}</Empty>}
    </Panel>
  );
}

export function Budget() {
  const currency = useWorkspace()?.currency ?? "USD";
  const [budget, setBudget] = useState("3000");
  const [split, setSplit] = useState<Record<BudgetTier, string> | null>(null);
  const plan = useMutation({
    mutationFn: (custom: Record<BudgetTier, string> | null) => api.post<BudgetPlan>("/budget/plan", { budget: Number(budget), ...(custom && Object.fromEntries(TIERS.map((tier) => [tier, Number(custom[tier])]))) }),
    onSuccess: (data) => setSplit(Object.fromEntries(data.tiers.map((tier) => [tier.tier, String(tier.share)])) as Record<BudgetTier, string>),
    onError: toastError,
  });
  const data = plan.data;
  const total = split ? TIERS.reduce((sum, tier) => sum + Number(split[tier]), 0) : 100;
  return (
    <>
      <Panel title={t("settings.budget.title")} hint={t("settings.budget.hint")}>
        <form
          className="flex flex-wrap items-end gap-3"
          onSubmit={(event: FormEvent) => {
            event.preventDefault();
            plan.mutate(split);
          }}
        >
          <div className="w-36"><Field label={`${t("settings.budget.total")} (${currency})`}>{(id) => <Input id={id} type="number" min={1} step="any" required value={budget} onChange={(e) => setBudget(e.target.value)} />}</Field></div>
          {split && TIERS.map((tier) => <div key={tier} className="w-24"><Field label={`${t(`settings.budget.tiers.${tier}`)} %`}>{(id) => <Input id={id} type="number" min={0} max={100} required value={split[tier]} onChange={(e) => setSplit({ ...split, [tier]: e.target.value })} />}</Field></div>)}
          <Button type="submit" variant="primary" busy={plan.isPending} disabled={Math.abs(total - 100) > 0.5}>{t("settings.budget.plan")}</Button>
          {split && <Button variant="ghost" onClick={() => plan.mutate(null)}>{t("settings.budget.suggested")}</Button>}
        </form>
        {Math.abs(total - 100) > 0.5 && <p className="mt-2 text-sm text-danger">{t("settings.budget.mustAdd", { total })}</p>}
        {data && (
          <div className="mt-5 grid gap-5">
            <p className="text-base">
              {t("settings.budget.summary", { planned: money(data.planned, currency), budget: money(data.budget, currency), views: compact(data.views) })}
              {data.cpm !== null && ` ${t("settings.budget.cpm", { cpm: money(data.cpm, currency, 2) })}`}{" "}
              <span className="text-ink-secondary">{t(data.learned ? "settings.budget.learned" : "settings.budget.default")}</span>
            </p>
            <div className="flex h-2.5 gap-0.5 overflow-hidden rounded-full" aria-hidden>
              {data.tiers.map((tier) => <span key={tier.tier} className={COLOR[tier.tier]} style={{ width: `${(100 * tier.planned) / data.budget}%` }} />)}
              <span className="flex-1 bg-sunken" />
            </div>
            <div className="grid gap-5 md:grid-cols-3">
              {data.tiers.map((tier) => (
                <section key={tier.tier} className="min-w-0 text-sm">
                  <h3 className="flex items-center gap-2 font-medium"><span className={`size-2.5 rounded-sm ${COLOR[tier.tier]}`} aria-hidden /> {t(`settings.budget.tiers.${tier.tier}`)}</h3>
                  <p className="mb-2 text-ink-secondary">{t(`settings.budget.sizes.${tier.tier}`)} · {money(tier.planned, currency)}</p>
                  <ul className="grid gap-1">
                    {tier.creators.map((creator) => (
                      <li key={creator.creator_id} className="flex justify-between gap-2">
                        <Link to={`/outreach?creator=${creator.creator_id}`} className="truncate hover:text-accent">{creator.title}</Link>
                        <span className="text-ink-secondary tnum">{money(creator.cost, currency)}</span>
                      </li>
                    ))}
                  </ul>
                  {!tier.creators.length && <p className="text-ink-secondary">{t(tier.available ? "settings.budget.tooSmall" : "settings.budget.none")}</p>}
                </section>
              ))}
            </div>
          </div>
        )}
      </Panel>
      <PacingPanel currency={currency} />
    </>
  );
}
