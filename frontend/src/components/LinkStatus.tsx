import { useMutation, useQueryClient } from "@tanstack/react-query";
import clsx from "clsx";
import { CircleAlert, CircleCheck, Clock, RefreshCw, TriangleAlert } from "lucide-react";
import { api } from "../lib/api";
import { compact } from "../lib/format";
import { t } from "../lib/i18n";
import { linkStatus, shotStatus, type LinkState } from "../lib/linkStatus";
import { useCan } from "../lib/session";
import { toast, toastError } from "../lib/toast";
import type { Promo, Snapshot } from "../lib/types";
import { Sparkline } from "./Sparkline";
import { Button, Tip } from "./ui";

const LOOK = {
  live: { icon: CircleCheck, badge: "bg-positive-soft text-positive", dot: "border-positive bg-positive" },
  missing: { icon: TriangleAlert, badge: "bg-danger-soft text-danger", dot: "border-danger bg-danger" },
  pending: { icon: Clock, badge: "bg-warning-soft text-warning", dot: "border-line-strong bg-surface" },
  failed: { icon: CircleAlert, badge: "border border-danger text-danger", dot: "border-danger bg-surface" },
} satisfies Record<LinkState, unknown>;

const PLANNED = ["T+1h", "T+24h", "T+7d", "T+30d"];
const inOrder = (snapshots: Snapshot[]) => PLANNED.flatMap((label) => snapshots.filter((shot) => shot.label === label));

const numbers = (shot: Snapshot) => t("outreach.links.numbers", { views: compact(shot.views ?? 0), likes: compact(shot.likes), comments: compact(shot.comments) });

function Milestone({ shot, last }: { shot: Snapshot; last: boolean }) {
  const { state, text } = shotStatus(shot);
  const say = [`${shot.label}: ${t(`outreach.links.${state}`)}`, text, ...(state === "live" ? [numbers(shot)] : [])];
  return (
    <li className={clsx("relative flex flex-col items-start", !last && "flex-1")}>
      {!last && <span aria-hidden className="absolute start-3 end-0 top-[11px] h-px bg-line-strong" />}
      <Tip above label={<span className="grid gap-0.5 whitespace-normal">{say.map((line, index) => <span key={line} className={clsx(index > 0 && "font-normal text-ink-secondary")}>{line}</span>)}</span>}>
        <button type="button" aria-label={say.join(". ")} className="hit relative flex size-6 items-center justify-center rounded-full">
          <span aria-hidden className={clsx("size-3 rounded-full border-2 ring-2 ring-surface", LOOK[state].dot)} />
        </button>
      </Tip>
      <span aria-hidden className="text-xs text-ink-secondary tnum">{shot.label}</span>
    </li>
  );
}

/** Whether the sponsor link is still in the video, with the button to look again and the planned checks. */
export function LinkStatus({ promo }: { promo: Promo }) {
  const client = useQueryClient();
  const allowed = useCan("REVIEWER");
  const check = useMutation({
    mutationFn: () => api.post<Promo>(`/promos/${promo.id}/check`),
    onSuccess: () => toast(t("outreach.links.rechecked")),
    onError: toastError,
    onSettled: () => Promise.all(["promos", "creators", "entities", "outreach"].map((key) => client.invalidateQueries({ queryKey: [key] }))),
  });
  const status = linkStatus(promo);
  if (!status) return null;
  const { icon: Icon, badge } = LOOK[status.state];
  const planned = inOrder(promo.snapshots);
  const views = planned.filter((shot) => shot.taken_at && shot.views !== null).map((shot) => shot.views ?? 0);
  return (
    <div data-part="link" className="flex flex-wrap items-center gap-x-6 gap-y-3">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
        <div role="status">
          <span className={clsx("inline-flex items-center gap-1.5 rounded px-2 py-0.5 text-sm font-medium", badge)}>
            <Icon className="size-3.5" aria-hidden /> {t(`outreach.links.${status.state}`)}
          </span>
          <p title={status.exact} className="mt-1 text-xs text-ink-secondary tnum">
            {status.text} <span className="sr-only">({status.exact})</span>
          </p>
        </div>
        {allowed && promo.video_url && (
          <Button size="sm" icon={<RefreshCw className="size-3.5" />} busy={check.isPending} onClick={() => check.mutate()}>
            {t("outreach.links.recheck")}
          </Button>
        )}
      </div>
      {planned.length > 0 && (
        <ol aria-label={t("outreach.links.planned")} className="flex w-60 max-w-full">
          {planned.map((shot, index) => (
            <Milestone key={shot.label} shot={shot} last={index === planned.length - 1} />
          ))}
        </ol>
      )}
      {views.length > 0 && (
        <p className="flex items-center gap-2 text-xs text-ink-secondary">
          <Sparkline values={views} tone="positive" area />
          <span>
            <span className="block font-medium text-ink tnum">{t("outreach.promos.views", { count: compact(views.at(-1)!) })}</span>
            {t("outreach.links.views")}
          </span>
        </p>
      )}
    </div>
  );
}
