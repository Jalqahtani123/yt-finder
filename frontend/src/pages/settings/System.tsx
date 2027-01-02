import { useInfiniteQuery, useQuery } from "@tanstack/react-query";
import { ArrowRight, CircleAlert, Download, Save } from "lucide-react";
import { useState } from "react";
import { DataTable } from "../../components/DataTable";
import { DigestButtons } from "../../components/Digest";
import { Empty, LoadError } from "../../components/Empty";
import { HealthTiles } from "../../components/HealthTiles";
import { Badge, Button, Disclosure, PageSkeleton, Panel, Segmented } from "../../components/ui";
import { ExportButton, ImportButton } from "../../components/Transfer";
import { UpdatesPanel } from "../../components/Updates";
import { api } from "../../lib/api";
import { describe } from "../../lib/audit";
import { ago, bytes, dateTime } from "../../lib/format";
import { t, tCode } from "../../lib/i18n";
import type { AuditEntry, Diagnostics } from "../../lib/types";
import { useChange } from "../../lib/useChange";

export function Backups() {
  const change = useChange("backups", "diagnostics");
  const { data, error, refetch } = useQuery({ queryKey: ["backups"], queryFn: () => api.get<{ items: { name: string; size: number; created_at: string }[]; retention_days: number }>("/backups") });
  if (error && !data) return <LoadError error={error} retry={() => void refetch()} />;
  if (!data) return <PageSkeleton />;
  return (
    <>
      <Panel title={t("settings.transfer.title")} hint={t("settings.transfer.hint")}>
        <div className="flex flex-wrap gap-2">
          <ExportButton />
          <ImportButton />
        </div>
      </Panel>
      <Panel flush title={t("settings.backups.title")} hint={t("settings.backups.hint", { days: data.retention_days })} actions={<Button size="sm" icon={<Save className="size-4" />} busy={change.isPending} onClick={() => change.mutate(() => api.post("/backups"))}>{t("settings.backups.now")}</Button>}>
        <p className="border-t border-line bg-warning-soft row">{t("settings.backups.key")}</p>
        <ul>
          {data.items.map((item) => (
            <li key={item.name} className="flex items-center gap-3 border-t border-line py-1.5 pe-2 ps-4 text-sm">
              <span className="flex-1">{dateTime(item.created_at)}</span>
              <span className="text-ink-secondary tnum">{bytes(item.size)}</span>
              <a href={`/api/backups/${item.name}`} download aria-label={`${t("settings.backups.download")} ${item.name}`} className="inline-flex size-(--control-h) items-center justify-center rounded-md text-ink-secondary hover:bg-sunken hover:text-ink"><Download className="size-4" /></a>
            </li>
          ))}
        </ul>
        {!data.items.length && <Empty mark="bookmark-tab" title={t("settings.backups.empty")} action={<Button busy={change.isPending} onClick={() => change.mutate(() => api.post("/backups"))}>{t("settings.backups.now")}</Button>}>{t("settings.backups.emptyHelp")}</Empty>}
      </Panel>
    </>
  );
}

export function Health() {
  const [days, setDays] = useState<7 | 30>(7);
  const { data, error, refetch } = useQuery({ queryKey: ["diagnostics"], queryFn: () => api.get<Diagnostics>("/system/diagnostics"), refetchInterval: 30_000 });
  if (error && !data) return <LoadError error={error} retry={() => void refetch()} />;
  if (!data) return <PageSkeleton />;
  const trouble = Object.entries(data.checks).filter(([, value]) => value !== "ok");
  return (
    <>
      <Panel title={t("settings.health.title")} hint={t("settings.health.hint")} actions={<Badge tone={data.status === "ok" ? "positive" : "danger"}>{t(`settings.health.statuses.${data.status}`)}</Badge>}>
        {trouble.length > 0 && (
          <ul className="mb-4 grid gap-1.5 text-sm">
            {trouble.map(([name, value]) => (
              <li key={name} className="flex items-center gap-2">
                <CircleAlert className="size-4 shrink-0 text-danger" aria-hidden /> {tCode("settings.health.checks", name)}: {value}
              </li>
            ))}
          </ul>
        )}
        <HealthTiles data={data} />
      </Panel>
      <Panel title={t("dashboard.digest.title")} hint={t("dashboard.digest.help")}>
        <div className="flex flex-wrap items-center gap-3">
          <Segmented label={t("dashboard.charts.range")} value={String(days)} onChange={(next) => setDays(next === "7" ? 7 : 30)} items={["7", "30"].map((count) => ({ id: count, label: t("dashboard.charts.days", { count }) }))} />
          <DigestButtons days={days} />
        </div>
      </Panel>
      <div id="updates" className="scroll-mt-20">
        <UpdatesPanel />
      </div>
      <div className="grid gap-(--card-gap) md:grid-cols-2">
        <Panel title={t("settings.health.jobs")}>
          <dl className="grid grid-cols-[1fr_auto] gap-y-1.5 text-sm">
            {Object.entries(data.jobs).map(([name, at]) => (
              <div key={name} className="contents">
                <dt>{tCode("settings.health.jobNames", name)}</dt>
                <dd className="text-ink-secondary">{ago(at)}</dd>
              </div>
            ))}
          </dl>
          {!Object.keys(data.jobs).length && <p className="text-sm text-ink-secondary">{t("settings.health.noJobs")}</p>}
        </Panel>
        <Panel title={t("settings.health.switches")}>
          <dl className="grid grid-cols-[1fr_auto] gap-y-1.5 text-sm">
            {Object.entries(data.switches).map(([name, on]) => (
              <div key={name} className="contents">
                <dt className="font-mono text-xs leading-5">{name.toUpperCase()}</dt>
                <dd className={on ? "font-medium" : "text-ink-secondary"}>{t(on ? "settings.health.on" : "settings.health.off")}</dd>
              </div>
            ))}
          </dl>
        </Panel>
      </div>
    </>
  );
}

/** What happened in words, and what changed. The data behind it is one click away, for whoever looks into a problem. */
function What({ entry }: { entry: AuditEntry }) {
  const { text, changes, note } = describe(entry);
  const raw = { action: entry.action, entity_type: entry.entity_type, entity_id: entry.entity_id, ip: entry.ip, ...entry.detail };
  return (
    <div className="max-w-[70ch] font-normal">
      <p className="font-medium [overflow-wrap:anywhere]">{text}</p>
      {changes.length > 0 && (
        <ul className="mt-1 grid gap-0.5 text-sm">
          {changes.map(({ label, from, to }) => (
            <li key={label} className="flex flex-wrap items-center gap-x-1.5">
              <span className="text-ink-secondary">{label}:</span>
              <del className="text-ink-muted decoration-line-strong">{from}</del>
              <ArrowRight className="size-3.5 text-ink-muted rtl:-scale-x-100" aria-hidden />
              <ins className="font-medium no-underline">{to}</ins>
            </li>
          ))}
        </ul>
      )}
      {note && <p className="mt-0.5 text-sm text-ink-secondary [overflow-wrap:anywhere]">{note}</p>}
      <Disclosure className="mt-1 text-sm" label={t("audit.raw")}>
        <dl className="mt-1 grid grid-cols-[auto_minmax(0,1fr)] gap-x-4 gap-y-0.5 rounded-md bg-sunken p-2.5 font-mono text-xs">
          {Object.entries(raw).map(([key, value]) => (
            <div key={key} className="contents">
              <dt className="text-ink-secondary">{key}</dt>
              <dd className="[overflow-wrap:anywhere]">{typeof value === "string" ? value : JSON.stringify(value)}</dd>
            </div>
          ))}
        </dl>
      </Disclosure>
    </div>
  );
}

export function Audit() {
  const { data, error, refetch, hasNextPage, fetchNextPage, isFetchingNextPage } = useInfiniteQuery({
    queryKey: ["audit"],
    queryFn: ({ pageParam }) => api.get<{ items: AuditEntry[]; next: number | null }>(`/audit${pageParam ? `?before=${pageParam}` : ""}`),
    initialPageParam: 0,
    getNextPageParam: (page) => page.next,
  });
  if (error && !data) return <LoadError error={error} retry={() => void refetch()} />;
  if (!data) return <PageSkeleton />;
  return (
    <Panel flush title={t("settings.audit.title")} hint={t("settings.audit.hint")}>
      <DataTable
        label={t("settings.audit.title")}
        rows={data.pages.flatMap((page) => page.items)}
        rowKey={(entry) => entry.id}
        head={{ id: "action", label: t("settings.audit.action"), cell: (entry) => <What entry={entry} /> }}
        columns={[
          { id: "who", label: t("settings.audit.who"), cell: (entry) => entry.actor },
          { id: "when", label: t("settings.audit.when"), cell: (entry) => <time dateTime={entry.created_at} title={dateTime(entry.created_at)}>{ago(entry.created_at)}</time>, className: "text-ink-secondary whitespace-nowrap" },
        ]}
      />
      {!data.pages[0]?.items.length && <Empty title={t("settings.audit.empty")}>{t("settings.audit.emptyHelp")}</Empty>}
      {hasNextPage && <div className="border-t border-line p-2 text-center"><Button size="sm" variant="ghost" busy={isFetchingNextPage} onClick={() => void fetchNextPage()}>{t("settings.audit.more")}</Button></div>}
    </Panel>
  );
}
