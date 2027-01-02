import { useInfiniteQuery, useQuery } from "@tanstack/react-query";
import { CircleAlert, Download, Save } from "lucide-react";
import { DataTable } from "../../components/DataTable";
import { Empty, LoadError } from "../../components/Empty";
import { HealthTiles } from "../../components/HealthTiles";
import { Badge, Button, PageSkeleton, Panel } from "../../components/ui";
import { ExportButton, ImportButton } from "../../components/Transfer";
import { UpdatesPanel } from "../../components/Updates";
import { api } from "../../lib/api";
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

const detail = (entry: AuditEntry) => Object.entries(entry.detail).map(([key, value]) => `${key}: ${typeof value === "string" ? value : JSON.stringify(value)}`).join(", ");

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
        head={{ id: "action", label: t("settings.audit.action"), cell: (entry) => <span className="font-mono text-sm font-normal">{entry.action}</span> }}
        columns={[
          { id: "who", label: t("settings.audit.who"), cell: (entry) => entry.actor },
          { id: "when", label: t("settings.audit.when"), cell: (entry) => <time dateTime={entry.created_at} title={dateTime(entry.created_at)}>{ago(entry.created_at)}</time>, className: "text-ink-secondary whitespace-nowrap" },
          { id: "detail", label: t("settings.audit.detail"), cell: (entry) => detail(entry), className: "w-1/2 text-sm text-ink-secondary [overflow-wrap:anywhere]" },
        ]}
      />
      {!data.pages[0]?.items.length && <Empty title={t("settings.audit.empty")}>{t("settings.audit.emptyHelp")}</Empty>}
      {hasNextPage && <div className="border-t border-line p-2 text-center"><Button size="sm" variant="ghost" busy={isFetchingNextPage} onClick={() => void fetchNextPage()}>{t("settings.audit.more")}</Button></div>}
    </Panel>
  );
}
