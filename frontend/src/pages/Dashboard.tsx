import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import clsx from "clsx";
import { CircleAlert, CircleCheck, Dot, Pause, Play, RotateCw, TriangleAlert } from "lucide-react";
import type { ReactNode } from "react";
import { Link, Navigate } from "react-router";
import { ChartPanel, DailyBars, PercentLine, RankedBars } from "../components/charts";
import { DigestButtons } from "../components/Digest";
import { Discover } from "../components/Discover";
import { PipelinePulseStrip } from "../components/PipelinePulseStrip";
import { QuotaStrip } from "../components/QuotaStrip";
import { PageHeader } from "../components/Shell";
import { Sparkline } from "../components/Sparkline";
import { Trouble } from "../components/Trouble";
import { TypeSwitch } from "../components/TypeSwitch";
import { Empty, LoadError } from "../components/Empty";
import { Button, LinkButton, PageSkeleton, Panel, Segmented } from "../components/ui";
import { Needs } from "../components/Needs";
import { api } from "../lib/api";
import { useEntityType, useSavedView, useViewParams } from "../hooks/useSavedView";
import { humanize } from "../lib/entities";
import { ago, clock, languageName, region, shortDay, whole } from "../lib/format";
import { t, tCode } from "../lib/i18n";
import { toastError } from "../lib/toast";
import type { Activity, Dashboard as Data, EngineStatus } from "../lib/types";

function EngineBar({ engine }: { engine: EngineStatus }) {
  const client = useQueryClient();
  const act = useMutation({
    mutationFn: (action: string) => api.post(`/engine/${action}`),
    onError: toastError,
    onSettled: () => client.invalidateQueries({ queryKey: ["dashboard"] }),
  });
  const state = engine.cycling ? "cycling" : engine.running ? "running" : "idle";
  const help = {
    cycling: t("dashboard.engine.cyclingHelp"),
    running: engine.next_run_at ? t("dashboard.engine.next", { when: ago(engine.next_run_at) }) : "",
    idle: t("dashboard.engine.idleHelp"),
  }[state];
  return (
    <div className="flex flex-wrap items-center gap-x-3 gap-y-3 border-b border-line row">
      <span className={clsx("size-2.5 rounded-full", { idle: "bg-line-strong", running: "bg-positive", cycling: "bg-info" }[state])} aria-hidden />
      <div className="min-w-0 flex-1 basis-52" role="status">
        <span className="font-medium">{t(`dashboard.engine.${state}`)}</span>
        <span className="ms-2 text-sm text-ink-secondary">{help}</span>
      </div>
      <Needs role="REVIEWER">
        <div className="flex gap-2">
          <Button size="sm" disabled={engine.cycling || act.isPending} icon={<RotateCw className="size-3.5" />} onClick={() => act.mutate("run-once")}>
            {t("dashboard.engine.once")}
          </Button>
          {engine.running || engine.cycling ? (
            <Button size="sm" disabled={act.isPending} icon={<Pause className="size-3.5" />} onClick={() => act.mutate("pause")}>
              {t("dashboard.engine.pause")}
            </Button>
          ) : (
            <Button size="sm" variant="primary" disabled={act.isPending} icon={<Play className="size-3.5" />} onClick={() => act.mutate("start")}>
              {t("dashboard.engine.start")}
            </Button>
          )}
        </div>
      </Needs>
    </div>
  );
}

function Stat({ label, value, note, trend, tone, className }: { label: string; value: ReactNode; note?: ReactNode; trend?: number[]; tone?: "accent" | "positive" | "warning"; className?: string }) {
  return (
    <div className={clsx("min-w-0 bg-surface row", className)}>
      <div className="text-sm text-ink-secondary">{label}</div>
      <div className="mt-0.5 flex items-center justify-between gap-x-3 xl:block">
        <span className="text-2xl font-semibold tracking-tight tnum">{value}</span>
        {trend && <Sparkline values={trend} tone={tone} area className="xl:my-1" />}
      </div>
      <div className="min-h-5 text-sm text-ink-muted">{note}</div>
    </div>
  );
}

const LEVEL_ICON = {
  info: <Dot className="size-4 text-ink-muted" />,
  success: <CircleCheck className="size-4 text-positive" />,
  warning: <TriangleAlert className="size-4 text-warning" />,
  error: <CircleAlert className="size-4 text-danger" />,
};

function Ticker({ items }: { items: Activity[] }) {
  return (
    <Panel title={t("dashboard.ticker.title")} flush className="lg:absolute lg:inset-0 lg:flex lg:flex-col lg:[&>div]:min-h-0 lg:[&>div]:flex-1">
      {items.length ? (
        <ol className="scroll-slim max-h-96 overflow-y-auto border-t border-line lg:h-full lg:max-h-none" aria-live="polite">
          {items.map((item) => (
            <li key={item.id} className="rise flex gap-2.5 border-b border-line row last:border-0">
              <span className="mt-0.5 shrink-0">{LEVEL_ICON[item.level]}</span>
              <span className="min-w-0 flex-1 break-words">{item.message}</span>
              <time dateTime={item.created_at} className="tnum shrink-0 text-xs leading-5 text-ink-muted">
                {clock(item.created_at)}
              </time>
            </li>
          ))}
        </ol>
      ) : (
        <Empty mark="compass-ring" title={t("dashboard.ticker.empty")} action={<LinkButton to="/plugins">{t("queue.runFinder")}</LinkButton>}>
          {t("dashboard.ticker.emptyHelp")}
        </Empty>
      )}
    </Panel>
  );
}

const used = ({ used: count, limit }: { used: number; limit: number }) => t("dashboard.quota.of", { used: whole(count), limit: whole(limit) });
const nameOf = (key: string, format: (code: string) => string) =>
  key === "unknown" ? t("common.unknown") : key === "other" ? t("common.other") : format(key) || key;

export default function Dashboard() {
  const saved = useSavedView("dashboard");
  const [type] = useEntityType("dashboard");
  const [params, change] = useViewParams("dashboard");
  const days = params.get("days") === "7" ? 7 : 30;
  const creators = type === "creator";
  const { data, error, refetch } = useQuery({ queryKey: ["dashboard", type], queryFn: () => api.get<Data>(`/dashboard?entity_type=${type}`), refetchInterval: 60_000 });
  if (saved) return <Navigate to={{ search: saved }} replace />;
  if (error && !data) return <LoadError error={error} retry={() => void refetch()} />;
  if (!data) return <PageSkeleton />;
  const { kpis, quota, trends } = data;
  const range = trends.slice(-days);
  const hasFound = trends.some((row) => row.found);
  const sum = (key: "found" | "approved" | "punished") => trends.map((_, index) => trends.slice(0, index + 1).reduce((total, row) => total + row[key], 0));
  const hasPrecision = trends.some((row) => row.precision !== null);
  return (
    <>
      <PageHeader
        title={t("dashboard.title")}
        actions={
          kpis.pending > 0 && (
            <Link to={`/queue?${creators ? "" : `type=${type}&`}tab=pending`} className="tap text-sm font-medium text-accent hover:underline">
              {t("dashboard.kpi.pending", { count: whole(kpis.pending) })}
            </Link>
          )
        }
      />
      <TypeSwitch page="dashboard" />
      <div className="grid gap-(--card-gap)">
        {creators && data.youtube_problem && (
          <Trouble kind="refused">
            <LinkButton size="sm" to="/integrations?open=youtube">{t("errors.trouble.refused.action")}</LinkButton>
          </Trouble>
        )}
        {creators && (quota.search.exhausted || quota.general.exhausted) && (
          <Trouble kind={quota.search.exhausted ? "quota" : "units"} name={used(quota.search.exhausted ? quota.search : quota.general)} until={quota.resets_at}>
            <LinkButton size="sm" to="/queue">{t("errors.trouble.quota.action")}</LinkButton>
          </Trouble>
        )}
        <PipelinePulseStrip counts={data.pipeline} type={type} />
        <Discover />
        <section className="overflow-hidden rounded-lg border border-line bg-surface">
          {creators && <EngineBar engine={data.engine} />}
          <div className={clsx("grid grid-cols-2 gap-px bg-line sm:grid-cols-3", creators ? "xl:grid-cols-[repeat(5,1fr)_minmax(15rem,1.5fr)]" : "xl:grid-cols-5")}>
            <Stat label={t("dashboard.kpi.total")} value={whole(kpis.total_found)} trend={sum("found")} note={t("dashboard.kpi.month")} />
            <Stat label={t("dashboard.kpi.today")} value={whole(kpis.found_today)} trend={trends.slice(-7).map((row) => row.found)} note={t("dashboard.kpi.week")} />
            <Stat label={t("dashboard.kpi.approved")} value={whole(kpis.approved)} trend={sum("approved")} tone="positive" note={t("dashboard.kpi.month")} />
            <Stat label={t("dashboard.kpi.punished")} value={whole(kpis.punished)} trend={sum("punished")} tone="warning" note={t("dashboard.kpi.avoided", { count: whole(kpis.avoided) })} />
            <Stat
              className={creators ? undefined : "max-xl:col-span-2"}
              label={t("dashboard.kpi.precision")}
              value={kpis.precision === null ? "–" : `${kpis.precision}%`}
              trend={trends.flatMap((row) => (row.precision === null ? [] : [row.precision]))}
              note={t("dashboard.kpi.ofReviewed", { count: whole(kpis.approved + kpis.punished) })}
            />
            {creators && <div className="grid content-center gap-2 bg-surface row max-xl:col-span-full max-sm:col-span-1 max-sm:col-start-2 sm:max-xl:col-span-1"><QuotaStrip quota={quota} /></div>}
          </div>
        </section>
        {data.ai.provider === "none" && !data.ai.demo && (
          <p className="text-sm text-ink-secondary">
            {t("dashboard.noAi")}{" "}
            <Link to="/integrations" className="link">
              {t("dashboard.connectAi")}
            </Link>
          </p>
        )}
        <div className="grid gap-(--card-gap) lg:grid-cols-[minmax(0,5fr)_minmax(0,3fr)]">
          <div className="grid content-start gap-(--card-gap)">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <DigestButtons days={days} />
              <Segmented
                className="ms-auto"
                label={t("dashboard.charts.range")}
                value={String(days)}
                onChange={(next) => change((address) => (next === "30" ? address.delete("days") : address.set("days", next)))}
                items={["7", "30"].map((count) => ({ id: count, label: t("dashboard.charts.days", { count }) }))}
              />
            </div>
            <ChartPanel
              title={t("dashboard.charts.precision")}
              hint={t(creators ? "dashboard.charts.precisionHint" : "dashboard.charts.precisionHintAny")}
              columns={[t("dashboard.charts.day"), t("dashboard.charts.precision")]}
              rows={range.map((row) => [shortDay(row.day), row.precision === null ? "–" : `${row.precision}%`])}
              empty={hasPrecision ? undefined : t("dashboard.charts.noPrecision")}
            >
              <PercentLine data={range.map((row) => ({ day: row.day, value: row.precision }))} series={t("dashboard.charts.precision")} />
            </ChartPanel>
            <ChartPanel
              title={t(creators ? "dashboard.charts.found" : "dashboard.charts.foundAny")}
              columns={[t("dashboard.charts.day"), t("dashboard.charts.foundSeries")]}
              rows={range.map((row) => [shortDay(row.day), row.found])}
              empty={hasFound ? undefined : t(creators ? "dashboard.charts.empty" : "dashboard.charts.emptyAny")}
            >
              <DailyBars data={range.map((row) => ({ day: row.day, value: row.found }))} series={t("dashboard.charts.foundSeries")} />
            </ChartPanel>
          </div>
          <div className="relative">
            <Ticker items={data.activity} />
          </div>
        </div>
        <div className="grid gap-(--card-gap) md:grid-cols-2 xl:grid-cols-3">
          <Panel title={t(creators ? "dashboard.charts.reasons" : "dashboard.charts.reasonsAny")} className="md:max-xl:col-span-2">
            <RankedBars rows={data.reasons.map((row) => ({ label: tCode(creators ? "queue.reasons" : "entities.reasons", row.key), value: row.count }))} empty={t("dashboard.charts.noReasons")} />
          </Panel>
          {creators ? (
            <Panel title={t("dashboard.charts.languages")}>
              <RankedBars rows={data.languages.map((row) => ({ label: nameOf(row.key, languageName), value: row.count }))} empty={t("dashboard.charts.empty")} />
            </Panel>
          ) : (
            <Panel title={t(data.cities.some((row) => row.key !== "unknown") ? "dashboard.charts.cities" : "dashboard.charts.sources")}>
              <RankedBars rows={(data.cities.some((row) => row.key !== "unknown") ? data.cities : data.sources).map((row) => ({ label: nameOf(row.key, (key) => (data.sources.includes(row) ? humanize(key) : key)), value: row.count }))} empty={t("dashboard.charts.emptyAny")} />
            </Panel>
          )}
          <Panel title={t("dashboard.charts.regions")}>
            <RankedBars rows={data.regions.map((row) => ({ label: nameOf(row.key, region), value: row.count }))} empty={t("dashboard.charts.empty")} />
          </Panel>
        </div>
      </div>
    </>
  );
}
