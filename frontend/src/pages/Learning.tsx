import { useQuery } from "@tanstack/react-query";
import { Pause, Play, Trash2 } from "lucide-react";
import { useRef, useState } from "react";
import { Link, Navigate } from "react-router";
import { ChartMarks } from "../components/ChartMarks";
import { ChartPanel, DailyBars, PercentLine } from "../components/charts";
import { RunRow } from "../components/RunDialog";
import { PageHeader } from "../components/Shell";
import { TypeSwitch } from "../components/TypeSwitch";
import { DataTable } from "../components/DataTable";
import { Empty, LoadError } from "../components/Empty";
import { Sparkline } from "../components/Sparkline";
import { Badge, Button, IconButton, LinkButton, PageSkeleton, Panel, Tabs } from "../components/ui";
import { Needs } from "../components/Needs";
import { api } from "../lib/api";
import { useEntityType, useSavedView, useViewParams } from "../hooks/useSavedView";
import { ago, languageName, region, shortDay, whole } from "../lib/format";
import { t, tCode } from "../lib/i18n";
import { usePlugins, useRuns } from "../lib/plugins";
import { useCan } from "../lib/session";
import { ruleMarks } from "../lib/marks";
import { toast } from "../lib/toast";
import type { EntityKind, Example, Learning as Data, PluginRun, Rule, SearchQuery } from "../lib/types";
import { useChange } from "../lib/useChange";
import { Rules } from "./learning/Rules";

const QUERY_TONE = { boosted: "positive", active: "neutral", paused: "warning", retired: "danger" } as const;

function Searches({ queries }: { queries: SearchQuery[] }) {
  const change = useChange("learning");
  const canEdit = useCan("REVIEWER");
  const [text, setText] = useState("");
  const field = useRef<HTMLInputElement>(null);
  return (
    <Panel flush title={t("learning.searches.title")} hint={t("learning.searches.hint")}>
      <Needs role="REVIEWER">
        <form
          className="flex max-w-lg gap-2 px-4 pb-4"
          onSubmit={(event) => {
            event.preventDefault();
            change.mutate(() => api.post("/learning/queries", { text }), {
              onSuccess: () => {
                setText("");
                toast(t("common.saved"));
              },
            });
          }}
        >
          <input ref={field} className="control" value={text} maxLength={200} aria-label={t("learning.searches.add")} placeholder={t("learning.searches.placeholder")} onChange={(event) => setText(event.target.value)} />
          <Button type="submit" busy={change.isPending} disabled={text.trim().length < 2}>
            {t("learning.searches.add")}
          </Button>
        </form>
      </Needs>
      {queries.length ? (
        <DataTable
          label={t("learning.searches.title")}
          rows={queries}
          rowKey={(query) => query.id}
          head={{
            id: "text",
            label: t("learning.searches.search"),
            cell: (query) => (
              <>
                {query.text}
                {(query.region || query.language) && <span className="ms-2 text-xs font-normal text-ink-muted">{[region(query.region), languageName(query.language)].filter(Boolean).join(", ")}</span>}
              </>
            ),
          }}
          columns={[
            {
              id: "rate",
              label: t("learning.searches.precision"),
              cell: (query) =>
                query.precision === null ? (
                  <span className="text-ink-muted">–</span>
                ) : (
                  <span className="flex items-center gap-3">
                    <Sparkline values={query.trend} tone={query.precision >= 50 ? "positive" : "warning"} area />
                    <span className="tnum text-sm">
                      <span className="font-medium">{query.precision.toFixed(0)}%</span>{" "}
                      <span className="text-ink-muted" title={`${t("learning.searches.approved")} / ${t("learning.searches.rejected")}`}>
                        {query.approved}/{query.approved + query.rejected}
                      </span>
                    </span>
                  </span>
                ),
            },
            { id: "found", label: t("learning.searches.found"), cell: (query) => query.found, end: true },
            { id: "runs", label: t("learning.searches.runs"), cell: (query) => query.runs, end: true },
            { id: "status", label: t("learning.searches.status"), cell: (query) => <Badge tone={QUERY_TONE[query.status]}>{t(`learning.searches.statuses.${query.status}`)}</Badge> },
          ]}
          actions={
            canEdit
              ? (query) => {
                  const on = query.status === "active" || query.status === "boosted";
                  return (
                    <>
                      <IconButton label={`${t(on ? "learning.searches.pause" : "learning.searches.resume")}: ${query.text}`} onClick={() => change.mutate(() => api.patch(`/learning/queries/${query.id}`, { status: on ? "paused" : "active" }))}>
                        {on ? <Pause className="size-4" /> : <Play className="size-4" />}
                      </IconButton>
                      <IconButton label={`${t("common.delete")}: ${query.text}`} onClick={() => change.mutate(() => api.delete(`/learning/queries/${query.id}`))}>
                        <Trash2 className="size-4" />
                      </IconButton>
                    </>
                  );
                }
              : undefined
          }
        />
      ) : (
        <Empty mark="list-lines" title={t("learning.searches.empty")} action={<Needs role="REVIEWER"><Button onClick={() => field.current?.focus()}>{t("learning.searches.add")}</Button></Needs>}>{t("learning.searches.emptyHelp")}</Empty>
      )}
    </Panel>
  );
}

/** For everything but creators, each finder run is a search, ranked by how much of it was approved. */
function FinderRuns({ type }: { type: EntityKind }) {
  const { data = [] } = useRuns(`?entity_type=${type}`);
  const plugins = usePlugins().data?.items ?? [];
  const rate = (run: PluginRun) => ((run.approved ?? 0) + 1) / ((run.approved ?? 0) + (run.rejected ?? 0) + 2);
  return (
    <Panel flush title={t("learning.runs.title")} hint={t("learning.runs.hint")}>
      {data.length ? <ul>{[...data].sort((a, b) => rate(b) - rate(a)).map((run) => <RunRow key={run.id} run={run} plugin={plugins.find((plugin) => plugin.id === run.plugin_id)} />)}</ul> : <Empty mark="compass-ring" title={t("plugins.noRuns")} action={<LinkButton variant="primary" to="/plugins">{t("queue.runFinder")}</LinkButton>}>{t("plugins.noRunsHelp")}</Empty>}
    </Panel>
  );
}

function Examples({ title, items, empty, type }: { title: string; items: Example[]; empty: string; type: EntityKind }) {
  return (
    <Panel flush title={title}>
      {items.length ? (
        <ul>
          {items.map((item) => (
            <li key={item.ref ?? item.creator_id} className="border-t border-line row">
              <Link to={item.ref ? `/queue?type=${type}&entity=${item.ref.split(":")[1]}` : `/queue?creator=${item.creator_id}`} className="font-medium hover:underline">
                {item.title}
              </Link>
              <p className="mt-0.5 text-sm text-ink-secondary">{item.line.slice(item.title.length + 2)}</p>
            </li>
          ))}
        </ul>
      ) : (
        <p className="border-t border-line px-4 py-6 text-center text-sm text-ink-secondary">{empty}</p>
      )}
    </Panel>
  );
}

function Penalties({ items }: { items: Rule[] }) {
  if (!items.length)
    return (
      <Panel>
        <Empty mark="balance-rule" title={t("learning.penalties.empty")} action={<LinkButton variant="primary" to="/queue">{t("learning.review")}</LinkButton>}>{t("learning.penalties.emptyHelp")}</Empty>
      </Panel>
    );
  return (
    <Panel flush>
      <ul className="[&>li:first-child]:border-0">
        {items.map((rule) => (
          <li key={rule.id} className="flex flex-wrap items-center gap-x-3 gap-y-1 border-t border-line row">
            <span className="min-w-0 flex-1 basis-60 break-words">{rule.description}</span>
            <Badge>{tCode(rule.entity_type === "creator" ? "queue.reasons" : "entities.reasons", rule.reason_code)}</Badge>
            <span className="w-24 text-end text-sm text-ink-muted">{ago(rule.created_at)}</span>
          </li>
        ))}
      </ul>
    </Panel>
  );
}

/** Reviews in a week. With fewer, one decision moves the percentage a lot. */
const ENOUGH = 10;
const TABS = ["rules", "searches", "examples", "penalties"] as const;

export default function Learning() {
  const saved = useSavedView("learning");
  const [type] = useEntityType("learning");
  const [params, change] = useViewParams("learning");
  const { data, error, refetch } = useQuery({ queryKey: ["learning", type], queryFn: () => api.get<Data>(`/learning?entity_type=${type}`) });
  const tab = TABS.find((id) => id === params.get("tab")) ?? "rules";
  if (saved) return <Navigate to={{ search: saved }} replace />;
  if (error && !data) return <LoadError error={error} retry={() => void refetch()} />;
  if (!data) return <PageSkeleton />;
  const { summary, trends } = data;
  const has = (field: "avoided" | "punished") => trends.some((row) => row[field]);
  return (
    <>
      <PageHeader title={t("learning.title")} lead={t("learning.lead")} />
      <TypeSwitch page="learning" counts="none" />
      <dl className="mb-4 grid grid-cols-3 gap-px overflow-hidden rounded-lg border border-line bg-line">
        {[
          [t("learning.summary.precision"), summary.precision === null ? "–" : `${summary.precision}%`],
          [t("learning.summary.punishments"), whole(summary.punishments)],
          [t("learning.summary.avoided"), whole(summary.avoided)],
        ].map(([label, value]) => (
          <div key={label} className="bg-surface row">
            <dt className="text-sm text-ink-secondary">{label}</dt>
            <dd className="text-2xl font-semibold tracking-tight tnum">{value}</dd>
          </div>
        ))}
      </dl>
      <div className="mb-5 grid gap-(--card-gap) lg:grid-cols-3">
        <ChartPanel
          title={t("learning.charts.precision")}
          columns={[t("learning.charts.day"), t("learning.summary.precision")]}
          rows={trends.map((row) => [shortDay(row.day), row.precision === null ? "–" : `${row.precision}%`])}
          empty={trends.some((row) => row.precision !== null) ? undefined : t("learning.charts.noPrecision")}
        >
          <div className="relative">
            <PercentLine data={trends.map((row) => ({ day: row.day, value: row.precision, few: row.reviewed < ENOUGH }))} series={t("learning.summary.precision")} few={t("learning.charts.early")} />
            <ChartMarks days={trends.map((row) => row.day)} marks={ruleMarks([...data.filters, ...data.guidance])} />
          </div>
          {(trends.at(-1)?.reviewed ?? ENOUGH) < ENOUGH && <p className="mt-1 text-sm text-ink-secondary">{t("learning.charts.early")}</p>}
        </ChartPanel>
        <ChartPanel
          title={t("learning.charts.punished")}
          columns={[t("learning.charts.day"), t("learning.charts.punishedSeries")]}
          rows={trends.map((row) => [shortDay(row.day), row.punished])}
          empty={has("punished") ? undefined : t("learning.charts.noPunished")}
        >
          <DailyBars data={trends.map((row) => ({ day: row.day, value: row.punished }))} series={t("learning.charts.punishedSeries")} />
        </ChartPanel>
        <ChartPanel
          title={t("learning.charts.avoided")}
          columns={[t("learning.charts.day"), t("learning.charts.avoidedSeries")]}
          rows={trends.map((row) => [shortDay(row.day), row.avoided])}
          empty={has("avoided") ? undefined : t("learning.charts.noAvoided")}
        >
          <DailyBars data={trends.map((row) => ({ day: row.day, value: row.avoided }))} series={t("learning.charts.avoidedSeries")} />
        </ChartPanel>
      </div>
      <div className="mb-4">
        <Tabs
          label={t("learning.tabs.label")}
          value={tab}
          onChange={(id) => change((next) => (id === "rules" ? next.delete("tab") : next.set("tab", id)), false)}
          items={[
            { id: "rules", label: t("learning.tabs.rules"), count: data.filters.length + data.guidance.length },
            { id: "searches", label: t("learning.tabs.searches"), count: type === "creator" ? data.queries.length : undefined },
            { id: "examples", label: t("learning.tabs.examples"), count: data.examples.approved.length + data.examples.rejected.length },
            { id: "penalties", label: t("learning.tabs.penalties"), count: summary.punishments },
          ]}
        />
      </div>
      {tab === "rules" && <Rules key={type} data={data} type={type} />}
      {tab === "searches" && (type === "creator" ? <Searches queries={data.queries} /> : <FinderRuns type={type} />)}
      {tab === "examples" && (
        <>
          <p className="mb-3 text-ink-secondary">{t(type === "creator" ? "learning.examples.hint" : "learning.examples.hintAny")}</p>
          <div className="grid items-start gap-(--card-gap) lg:grid-cols-2">
            <Examples title={t("learning.examples.approved")} items={data.examples.approved} empty={t(type === "creator" ? "learning.examples.emptyApproved" : "learning.examples.emptyApprovedAny")} type={type} />
            <Examples title={t("learning.examples.rejected")} items={data.examples.rejected} empty={t(type === "creator" ? "learning.examples.emptyRejected" : "learning.examples.emptyRejectedAny")} type={type} />
          </div>
        </>
      )}
      {tab === "penalties" && <Penalties items={data.penalties} />}
    </>
  );
}
