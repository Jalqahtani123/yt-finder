import { useQuery } from "@tanstack/react-query";
import clsx from "clsx";
import { Check, CircleDashed, Copy, Download, FileText, Pencil, RefreshCw, ShieldAlert, ShieldCheck, RotateCw, Trash2, TriangleAlert, Video } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router";
import { BriefView } from "../../components/BriefView";
import { ChartPanel, RankedBars } from "../../components/charts";
import { Modal } from "../../components/Dialog";
import { Empty, LoadError } from "../../components/Empty";
import { Avatar, Badge, Button, IconButton, LinkButton, PageSkeleton, Panel } from "../../components/ui";
import { api } from "../../lib/api";
import { copyText } from "../../lib/copy";
import { ago, compact, dateTime, money, whole } from "../../lib/format";
import { t } from "../../lib/i18n";
import { useCan, useWorkspace } from "../../lib/session";
import type { Brief, Promo, PromoResult, Snapshot } from "../../lib/types";
import { useChange } from "../../lib/useChange";
import { EditPromo, LiveDialog } from "./PromoForms";

const STATUS_TONE = { booked: "accent", live: "positive", completed: "neutral", cancelled: "neutral" } as const;
const SHOT = {
  pending: [CircleDashed, "text-ink-muted"],
  ok: [Check, "text-positive"],
  missing_link: [TriangleAlert, "text-danger"],
  gone: [TriangleAlert, "text-danger"],
  missed: [CircleDashed, "text-ink-muted"],
} as const;

function Shot({ shot }: { shot: Snapshot }) {
  const [Icon, color] = SHOT[shot.status];
  const text = t(`outreach.promos.snapshot.${shot.status}`, { when: ago(shot.due_at) });
  return (
    <li className="min-w-24 text-xs" title={shot.taken_at ? dateTime(shot.taken_at) : dateTime(shot.due_at)}>
      <span className="flex items-center gap-1 font-medium">
        <Icon className={clsx("size-3.5", color)} aria-hidden /> {shot.label}
      </span>
      <span className="block text-ink-secondary">{shot.status === "ok" && shot.views !== null ? t("outreach.promos.views", { count: compact(shot.views) }) : text}</span>
      {shot.status === "ok" && <span className="sr-only">{text}</span>}
    </li>
  );
}

function BriefDialog({ promo, onClose }: { promo: Promo; onClose: () => void }) {
  const canEdit = useCan("REVIEWER");
  const change = useChange("promos");
  const { data, error, refetch } = useQuery({ queryKey: ["promos", promo.id, "brief"], queryFn: () => api.get<Brief>(`/promos/${promo.id}/brief`) });
  const file = `/api/briefs/${promo.share_token}/download?format=`;
  const link = "inline-flex h-9 items-center gap-2 rounded-md border border-line-strong bg-surface px-3.5 text-base font-medium hover:bg-sunken";
  return (
    <Modal
      open
      wide
      onClose={onClose}
      title={t("outreach.brief.title", { name: promo.title })}
      footer={
        <>
          <p className="me-auto self-center text-sm text-ink-secondary">{t("outreach.brief.linkHelp")}</p>
          {canEdit && <Button variant="ghost" icon={<RotateCw className="size-4" />} busy={change.isPending} onClick={() => change.mutate(() => api.post(`/promos/${promo.id}/hooks`))}>{t("outreach.brief.newHooks")}</Button>}
          <a className={link} href={`${file}md`} download><Download className="size-4" aria-hidden />{t("outreach.brief.markdown")}</a>
          <a className={link} href={`${file}pdf`} download><Download className="size-4" aria-hidden />{t("outreach.brief.pdf")}</a>
          <Button variant="primary" icon={<Copy className="size-4" />} onClick={() => void copyText(`${location.origin}/b/${promo.share_token}`)}>{t("outreach.brief.copyLink")}</Button>
        </>
      }
    >
      {error && !data ? <LoadError error={error} retry={() => void refetch()} /> : data ? <BriefView brief={data} /> : <PageSkeleton />}
    </Modal>
  );
}

function Row({ promo, result, onOpen }: { promo: Promo; result?: PromoResult; onOpen: (kind: "brief" | "edit" | "live") => void }) {
  const canEdit = useCan("REVIEWER");
  const canDelete = useCan("ADMIN");
  const change = useChange("promos", "outreach", "campaigns");
  const active = promo.status === "live" && promo.snapshots.some((shot) => shot.status === "pending");
  const numbers: [string, string][] = result
    ? [
        [t("outreach.promos.signups"), whole(result.signups)],
        [t("outreach.promos.retained"), whole(result.retained_d7)],
        [t("outreach.promos.cost"), result.cost_per_retained === null ? "–" : money(result.cost_per_retained, promo.currency, 2)],
        [t("outreach.promos.return"), result.return === null ? "–" : `${result.return.toFixed(2)}×`],
      ]
    : [];
  return (
    <li className={clsx("grid gap-3 border-t border-line row", promo.status === "cancelled" && "opacity-60")}>
      <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
        <Avatar name={promo.title} src={promo.avatar_url} size={32} />
        <div className="min-w-0 flex-1 basis-48">
          <p className="flex flex-wrap items-center gap-2 font-medium">
            {promo.title} <Badge tone={STATUS_TONE[promo.status]}>{t(`outreach.promos.statuses.${promo.status}`)}</Badge>
            {promo.video_url && (
              <Badge tone={promo.guard_status === "alert" ? "danger" : promo.guard_status === "ok" ? "positive" : "neutral"} icon={promo.guard_status === "alert" ? <ShieldAlert className="size-3" /> : <ShieldCheck className="size-3" />}>
                {t(`outreach.promos.guard.${promo.guard_status}`)}
              </Badge>
            )}
          </p>
          <p className="text-sm text-ink-secondary">
            {promo.price ? money(promo.price, promo.currency) : t("outreach.promos.unset")} · {t(`outreach.formats.${promo.format}`)} · <span className="font-mono text-xs">{promo.tracking_code}</span>
            {promo.drop_at && ` · ${dateTime(promo.drop_at)}`}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-1">
          {canEdit && promo.status === "booked" && <Button size="sm" icon={<Video className="size-4" />} onClick={() => onOpen("live")}>{t("outreach.promos.live")}</Button>}
          {canEdit && active && <Button size="sm" icon={<RefreshCw className="size-3.5" />} busy={change.isPending} onClick={() => change.mutate(() => api.post(`/promos/${promo.id}/check`))}>{t("outreach.promos.check")}</Button>}
          <Button size="sm" icon={<FileText className="size-4" />} onClick={() => onOpen("brief")}>{t("outreach.promos.brief")}</Button>
          {canEdit && <IconButton label={`${t("common.edit")} ${promo.title}`} onClick={() => onOpen("edit")}><Pencil className="size-4" /></IconButton>}
          {canDelete && <IconButton label={`${t("outreach.promos.delete")}: ${promo.title}`} onClick={() => change.mutate(() => api.delete(`/promos/${promo.id}`))}><Trash2 className="size-4" /></IconButton>}
        </div>
      </div>
      {(promo.snapshots.length > 0 || numbers.length > 0) && (
        <div className="flex flex-wrap justify-between gap-x-8 gap-y-3 sm:ps-11">
          {promo.snapshots.length > 0 && <ul aria-label={t("outreach.promos.checks")} className="flex flex-wrap gap-x-5 gap-y-2">{promo.snapshots.map((shot) => <Shot key={shot.label} shot={shot} />)}</ul>}
          {numbers.length > 0 && (
            <dl className="flex flex-wrap gap-x-6 gap-y-2 text-xs">
              {numbers.map(([label, value]) => (
                <div key={label}>
                  <dt className="text-ink-secondary">{label}</dt>
                  <dd className="font-medium tnum">{value}</dd>
                </div>
              ))}
            </dl>
          )}
        </div>
      )}
    </li>
  );
}

export function Promos() {
  const workspace = useWorkspace();
  const [open, setOpen] = useState<{ id: number; kind: "brief" | "edit" | "live" } | null>(null);
  const { data, error, refetch } = useQuery({ queryKey: ["promos"], queryFn: () => api.get<{ items: Promo[]; results: PromoResult[] }>("/promos") });
  if (error && !data) return <LoadError error={error} retry={() => void refetch()} />;
  if (!data) return <PageSkeleton />;
  if (!data.items.length)
    return (
      <Panel>
        <Empty mark="bookmark-tab" title={t("outreach.promos.empty")} action={<LinkButton variant="primary" to="/outreach">{t("outreach.promos.openPipeline")}</LinkButton>}>{t("outreach.promos.emptyHelp")}</Empty>
      </Panel>
    );
  const currency = workspace?.currency ?? "USD";
  const kpi = (workspace?.kpi_label || "user").toLowerCase();
  const ranked = data.results.filter((row) => row.cost_per_retained !== null).slice(0, 8);
  const sum = (key: "signups" | "retained_d7" | "revenue") => data.results.reduce((total, row) => total + row[key], 0);
  const spend = data.items.filter((item) => item.status !== "cancelled").reduce((total, item) => total + item.price, 0);
  const totals = [
    ["spend", money(spend, currency)],
    ["signups", whole(sum("signups"))],
    ["retained", whole(sum("retained_d7"))],
    ["revenue", money(sum("revenue"), currency)],
  ] as const;
  const selected = data.items.find((item) => item.id === open?.id);
  const close = () => setOpen(null);
  return (
    <>
      <div className="grid gap-(--card-gap) lg:grid-cols-[minmax(0,1fr)_20rem]">
        <ChartPanel
          title={t("outreach.promos.results", { kpi })}
          hint={t("outreach.promos.resultsHint")}
          columns={[t("outreach.creator"), t("outreach.promos.cost")]}
          rows={ranked.map((row) => [row.title, money(row.cost_per_retained ?? 0, currency, 2)])}
          empty={ranked.length ? undefined : t("outreach.promos.noResults")}
        >
          <RankedBars rows={ranked.map((row) => ({ label: row.title, value: row.cost_per_retained ?? 0, note: money(row.cost_per_retained ?? 0, currency, 2) }))} />
        </ChartPanel>
        <Panel className="grid content-between">
          <dl className="grid grid-cols-2 gap-x-4 gap-y-4">
            {totals.map(([key, value]) => (
              <div key={key}>
                <dt className="text-sm text-ink-secondary">{t(`outreach.promos.totals.${key}`)}</dt>
                <dd className="text-xl font-semibold tnum">{value}</dd>
              </div>
            ))}
          </dl>
          <Link to="/settings/tracking" className="tap mt-4 inline-block text-sm font-medium text-accent hover:underline">
            {t("outreach.promos.setup")}
          </Link>
        </Panel>
      </div>
      <Panel flush title={t("outreach.promos.list")}>
        <ul>
          {data.items.map((promo) => (
            <Row key={promo.id} promo={promo} result={data.results.find((row) => row.promo_id === promo.id)} onOpen={(kind) => setOpen({ id: promo.id, kind })} />
          ))}
        </ul>
      </Panel>
      {selected && open?.kind === "brief" && <BriefDialog promo={selected} onClose={close} />}
      {selected && open?.kind === "edit" && <EditPromo promo={selected} onClose={close} />}
      {selected && open?.kind === "live" && <LiveDialog promo={selected} onClose={close} />}
    </>
  );
}
