import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import clsx from "clsx";
import { CircleAlert, CircleCheck, Dot, Pause, Play, RotateCw, TriangleAlert } from "lucide-react";
import type { ReactNode } from "react";
import { Link } from "react-router";
import { ChartPanel, DailyBars, Meter, PercentLine, RankedBars } from "../components/charts";
import { Discover } from "../components/Discover";
import { PageHeader } from "../components/Shell";
import { TypeSwitch } from "../components/TypeSwitch";
import { Button, Empty, LoadError, PageSkeleton, Panel } from "../components/ui";
import { api } from "../lib/api";
import { humanize, useEntityType } from "../lib/entities";
import { ago, clock, languageName, region, shortDay, whole } from "../lib/format";
import { t, tCode } from "../lib/i18n";
import { useCan } from "../lib/session";
import { toastError } from "../lib/toast";
import type { Activity, Dashboard as Data, EngineStatus } from "../lib/types";

function EngineBar({ engine }: { engine: EngineStatus }) {
  const client = useQueryClient();
  const allowed = useCan("REVIEWER");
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
    <div className="flex flex-wrap items-center gap-x-3 gap-y-3 border-b border-line px-4 py-3">
      <span className="relative flex size-2.5" aria-hidden>
        {state === "cycling" && <span className="absolute inset-0 animate-ping rounded-full bg-accent opacity-60" />}
        <span className={clsx("relative size-2.5 rounded-full", { idle: "bg-line-strong", running: "bg-good", cycling: "bg-accent" }[state])} />
      </span>
      <div className="min-w-0 flex-1 basis-52" role="status">
        <span className="font-medium">{t(`dashboard.engine.${state}`)}</span>
        <span className="ml-2 text-[13px] text-muted">{help}</span>
      </div>
      {allowed && (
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
      )}
    </div>
  );
}

function Stat({ label, value, note, className }: { label: string; value: ReactNode; note?: ReactNode; className?: string }) {
  return (
    <div className={clsx("min-w-0 bg-surface px-4 py-3.5", className)}>
      <div className="text-[13px] text-muted">{label}</div>
      <div className="mt-0.5 text-2xl font-semibold tracking-tight tabular-nums">{value}</div>
      <div className="min-h-5 text-[13px] text-faint">{note}</div>
    </div>
  );
}

const LEVEL_ICON = {
  info: <Dot className="size-4 text-faint" />,
  success: <CircleCheck className="size-4 text-good" />,
  warning: <TriangleAlert className="size-4 text-warn" />,
  error: <CircleAlert className="size-4 text-bad" />,
};

function Ticker({ items }: { items: Activity[] }) {
  return (
    <Panel title={t("dashboard.ticker.title")} flush className="lg:absolute lg:inset-0 lg:flex lg:flex-col lg:[&>div]:min-h-0 lg:[&>div]:flex-1">
      {items.length ? (
        <ol className="scroll-slim max-h-96 overflow-y-auto border-t border-line lg:h-full lg:max-h-none" aria-live="polite">
          {items.map((item) => (
            <li key={item.id} className="rise flex gap-2.5 border-b border-line px-4 py-2 text-[13px] last:border-0">
              <span className="mt-0.5 shrink-0">{LEVEL_ICON[item.level]}</span>
              <span className="min-w-0 flex-1 break-words">{item.message}</span>
              <time dateTime={item.created_at} className="shrink-0 font-mono text-xs leading-5 text-faint">
                {clock(item.created_at)}
              </time>
            </li>
          ))}
        </ol>
      ) : (
        <Empty art="radar" title={t("dashboard.ticker.empty")}>
          {t("dashboard.ticker.emptyHelp")}
        </Empty>
      )}
    </Panel>
  );
}

const nameOf = (key: string, format: (code: string) => string) =>
  key === "unknown" ? t("common.unknown") : key === "other" ? t("common.other") : format(key) || key;

export default function Dashboard() {
  const [type] = useEntityType();
  const creators = type === "creator";
  const { data, error, refetch } = useQuery({ queryKey: ["dashboard", type], queryFn: () => api.get<Data>(`/dashboard?entity_type=${type}`), refetchInterval: 60_000 });
  if (error && !data) return <LoadError error={error} retry={() => void refetch()} />;
  if (!data) return <PageSkeleton />;
  const { kpis, quota, trends } = data;
  const hasFound = trends.some((row) => row.found);
  const hasPrecision = trends.some((row) => row.precision !== null);
  return (
    <>
      <PageHeader
        title={t("dashboard.title")}
        actions={
          kpis.pending > 0 && (
            <Link to={creators ? "/queue" : `/queue?type=${type}`} className="text-[13px] font-medium text-accent hover:underline">
              {t("dashboard.kpi.pending", { count: whole(kpis.pending) })}
            </Link>
          )
        }
      />
      <TypeSwitch />
      <div className="grid gap-4">
        <Discover />
        <section className="overflow-hidden rounded-lg border border-line bg-surface">
          {creators && <EngineBar engine={data.engine} />}
          <div className={clsx("grid grid-cols-2 gap-px bg-line sm:grid-cols-3", creators ? "xl:grid-cols-[repeat(5,1fr)_minmax(15rem,1.5fr)]" : "xl:grid-cols-5")}>
            <Stat label={t("dashboard.kpi.total")} value={whole(kpis.total_found)} />
            <Stat label={t("dashboard.kpi.today")} value={whole(kpis.found_today)} />
            <Stat label={t("dashboard.kpi.approved")} value={whole(kpis.approved)} />
            <Stat label={t("dashboard.kpi.punished")} value={whole(kpis.punished)} note={t("dashboard.kpi.avoided", { count: whole(kpis.avoided) })} />
            <Stat
              className={creators ? undefined : "max-xl:col-span-2"}
              label={t("dashboard.kpi.precision")}
              value={kpis.precision === null ? "–" : `${kpis.precision}%`}
              note={t("dashboard.kpi.ofReviewed", { count: whole(kpis.approved + kpis.punished) })}
            />
            {creators && <div className="grid content-center gap-2 bg-surface px-4 py-3.5 max-xl:col-span-full max-sm:col-span-1 max-sm:col-start-2 sm:max-xl:col-span-1" title={t("dashboard.quota.resets", { when: ago(quota.resets_at) })}>
              <Meter label={t("dashboard.quota.search")} {...quota.search} alert={quota.search.exhausted} />
              <Meter label={t("dashboard.quota.general")} {...quota.general} alert={quota.general.exhausted} />
            </div>}
          </div>
        </section>
        {data.ai.provider === "none" && !data.ai.demo && (
          <p className="text-[13px] text-muted">
            {t("dashboard.noAi")}{" "}
            <Link to="/integrations" className="text-accent hover:underline">
              {t("dashboard.connectAi")}
            </Link>
          </p>
        )}
        <div className="grid gap-4 lg:grid-cols-[minmax(0,5fr)_minmax(0,3fr)]">
          <div className="grid content-start gap-4">
            <ChartPanel
              title={t("dashboard.charts.precision")}
              hint={t(creators ? "dashboard.charts.precisionHint" : "dashboard.charts.precisionHintAny")}
              columns={[t("dashboard.charts.day"), t("dashboard.charts.precision")]}
              rows={trends.map((row) => [shortDay(row.day), row.precision === null ? "–" : `${row.precision}%`])}
              empty={hasPrecision ? undefined : t("dashboard.charts.noPrecision")}
            >
              <PercentLine data={trends.map((row) => ({ day: row.day, value: row.precision }))} series={t("dashboard.charts.precision")} />
            </ChartPanel>
            <ChartPanel
              title={t(creators ? "dashboard.charts.found" : "dashboard.charts.foundAny")}
              columns={[t("dashboard.charts.day"), t("dashboard.charts.foundSeries")]}
              rows={trends.map((row) => [shortDay(row.day), row.found])}
              empty={hasFound ? undefined : t(creators ? "dashboard.charts.empty" : "dashboard.charts.emptyAny")}
            >
              <DailyBars data={trends.map((row) => ({ day: row.day, value: row.found }))} series={t("dashboard.charts.foundSeries")} />
            </ChartPanel>
          </div>
          <div className="relative">
            <Ticker items={data.activity} />
          </div>
        </div>
        <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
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
