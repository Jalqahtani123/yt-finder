import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import clsx from "clsx";
import { AppWindow, ArrowLeft, Check, ExternalLink, SkipForward, Star, Undo2, X } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { useNavigate, useSearchParams } from "react-router";
import { CreatorCard } from "../components/CreatorCard";
import { Rail, RejectModal, Swipe } from "../components/review";
import { PluginActions } from "../components/PluginActions";
import { PageHeader } from "../components/Shell";
import { TypeSwitch } from "../components/TypeSwitch";
import { Avatar, Button, Empty, Input, LoadError, PageSkeleton, Select, Tabs } from "../components/ui";
import { api } from "../lib/api";
import { useEntityType } from "../lib/entities";
import { compact, languageName } from "../lib/format";
import { t, type MessageKey } from "../lib/i18n";
import { useSetCurrent } from "../lib/current";
import { useCan } from "../lib/session";
import { toast, toastError } from "../lib/toast";
import type { Creator } from "../lib/types";
import { EntityQueue } from "./EntityQueue";

const STATUSES = ["pending", "approved", "rejected", "banned", "skipped", "filtered"] as const;
type Status = (typeof STATUSES)[number];
const SORTS = ["score", "promo", "newest", "subscribers"] as const;
const REASONS = ["WRONG_LANGUAGE", "WRONG_REGION", "LOW_QUALITY_OR_DEAD", "WRONG_NICHE", "TOO_BIG_OR_SMALL", "NO_CONTACT_INFO", "BAD_PROMO_FIT", "CUSTOM_NOTE"] as const;

interface Listing {
  items: Creator[];
  total: number;
  counts: Partial<Record<Status, number>>;
}
interface Decision {
  creator: Creator;
  action: "approve" | "strong_approve" | "reject" | "ban" | "skip";
  reason?: string;
  note?: string;
}
const NONE: Creator[] = [];
const DONE: Record<Decision["action"], MessageKey> = {
  approve: "queue.approved",
  strong_approve: "queue.approved",
  reject: "queue.rejected",
  ban: "queue.banned",
  skip: "queue.skipped",
};

function CreatorQueue() {
  const client = useQueryClient();
  const navigate = useNavigate();
  const canReview = useCan("REVIEWER");
  const [params, setParams] = useSearchParams();
  const status = (STATUSES.find((s) => s === params.get("status")) ?? "pending") as Status;
  const direct = params.get("creator");
  const [sort, setSort] = useState<(typeof SORTS)[number]>("score");
  const [search, setSearch] = useState("");
  const [selected, setSelected] = useState<number>();
  const [mobileOpen, setMobileOpen] = useState(false);
  const [rejecting, setRejecting] = useState<Creator | null>(null);

  const key = ["creators", "list", status, sort, search];
  const list = useQuery({
    queryKey: key,
    queryFn: () => api.get<Listing>(`/creators?status=${status}&sort=${sort}&limit=60&search=${encodeURIComponent(search)}`),
    placeholderData: (previous, query) => (query?.queryKey[2] === status ? previous : undefined),
  });
  const single = useQuery({ queryKey: ["creators", "one", direct], queryFn: () => api.get<Creator>(`/creators/${direct}`), enabled: !!direct });
  const [counts, setCounts] = useState(list.data?.counts); // kept while the next tab loads
  if (list.data && list.data.counts !== counts) setCounts(list.data.counts);
  const items = list.data?.items ?? NONE;
  const index = Math.max(0, items.findIndex((item) => item.id === selected));
  const current = direct ? single.data : items[index];

  const refresh = () => {
    for (const name of ["creators", "dashboard", "learning", "outreach"]) void client.invalidateQueries({ queryKey: [name] });
  };
  const undo = useMutation({
    mutationFn: (creator: Creator) => api.post(`/creators/${creator.id}/undo`),
    onSuccess: (_, creator) => {
      toast(t("queue.undone", { name: creator.title }), "info");
      refresh();
    },
    onError: toastError,
  });
  const decide = useMutation({
    mutationFn: ({ creator, ...body }: Decision) => api.post(`/creators/${creator.id}/feedback`, body),
    onMutate: ({ creator }) => {
      const next = items[index + 1] ?? items[index - 1];
      if (creator.id === current?.id && !direct) setSelected(next?.id);
      client.setQueryData<Listing>(key, (old) => old && { ...old, items: old.items.filter((item) => item.id !== creator.id) });
      window.scrollTo({ top: 0 });
    },
    onSuccess: (_, { creator, action }) =>
      toast(t(DONE[action], { name: creator.title }), "good", { label: t("common.undo"), run: () => undo.mutate(creator) }),
    onError: toastError,
    onSettled: refresh,
  });

  useSetCurrent(current && `creator:${current.id}`, current?.title, "creator");

  const act = useCallback(
    (action: Decision["action"]) => {
      if (!current || !canReview || decide.isPending) return;
      if (action === "reject") setRejecting(current);
      else decide.mutate({ creator: current, action });
    },
    [current, canReview, decide],
  );

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      const target = event.target as HTMLElement;
      if (event.metaKey || event.ctrlKey || event.altKey || document.querySelector("dialog[open]") || target.closest("input, textarea, select")) return;
      const move = (step: number) => setSelected(items[Math.min(items.length - 1, Math.max(0, index + step))]?.id);
      const keys: Record<string, () => void> = {
        a: () => act(event.shiftKey ? "strong_approve" : "approve"),
        r: () => act("reject"),
        s: () => act("skip"),
        j: () => move(1),
        k: () => move(-1),
        " ": () => current && window.open(current.url, "_blank", "noopener"),
      };
      const run = keys[event.key.toLowerCase()];
      if (!run || (event.key === " " && target.closest("button, a"))) return;
      event.preventDefault();
      run();
    };
    addEventListener("keydown", onKey);
    return () => removeEventListener("keydown", onKey);
  }, [act, current, index, items]);

  const reviewable = current && (current.status === "pending" || current.status === "skipped" || current.status === "filtered");
  const actions = current && (
    <footer className="sticky bottom-[calc(3.6rem+env(safe-area-inset-bottom))] flex flex-wrap items-center gap-2 border-t border-line bg-surface/95 px-4 py-3 backdrop-blur-md lg:bottom-0">
      {canReview && reviewable && (
        <>
          <Button variant="good" className="max-sm:flex-1" icon={<Check className="size-4" />} onClick={() => act("approve")}>
            {t("queue.approve")}
          </Button>
          <Button variant="danger" className="max-sm:flex-1" icon={<X className="size-4" />} onClick={() => act("reject")}>
            {t("queue.reject")}
          </Button>
          <Button className="max-sm:hidden" icon={<Star className="size-4" />} onClick={() => act("strong_approve")}>
            {t("queue.strong")}
          </Button>
          <Button variant="ghost" icon={<SkipForward className="size-4" />} aria-label={t("queue.skip")} onClick={() => act("skip")}>
            <span className="max-sm:hidden">{t("queue.skip")}</span>
          </Button>
        </>
      )}
      {canReview && !reviewable && (
        <Button icon={<Undo2 className="size-4" />} busy={undo.isPending} onClick={() => undo.mutate(current)}>
          {t("queue.undo")}
        </Button>
      )}
      <span className="ml-auto flex flex-wrap gap-1">
        <PluginActions subject={`creator:${current.id}`} type="creator" />
        {canReview && (
          <Button variant="ghost" icon={<AppWindow className="size-4" />} aria-label={t("queue.check")} title={t("queue.check")} onClick={() => void navigate(`/browser?creator=${current.id}`)}>
            <span className="max-xl:hidden">{t("queue.check")}</span>
          </Button>
        )}
        <Button variant="ghost" icon={<ExternalLink className="size-4" />} aria-label={t("queue.openChannel")} title={t("queue.openChannel")} onClick={() => window.open(current.url, "_blank", "noopener")}>
          <span className="max-xl:hidden">{t("queue.openChannel")}</span>
        </Button>
      </span>
    </footer>
  );

  const body = () => {
    if (direct) {
      if (single.error) return <LoadError error={single.error} retry={() => void single.refetch()} />;
      return single.data ? <CreatorCard creator={single.data} actions={actions} /> : <PageSkeleton />;
    }
    if (list.error && !list.data) return <LoadError error={list.error} retry={() => void list.refetch()} />;
    if (!list.data) return <PageSkeleton />;
    if (!items.length) {
      const title = search ? "queue.noMatches" : status === "pending" ? "queue.empty" : "queue.emptyOther";
      return (
        <div className="rounded-lg border border-line bg-surface">
          <Empty art="inbox" title={t(title)}>
            {status === "pending" && !search && t("queue.emptyHelp")}
          </Empty>
        </div>
      );
    }
    const swipeable = canReview && !!reviewable;
    return (
      <div className="grid items-start gap-4 lg:grid-cols-[17rem_minmax(0,1fr)]">
        <div className={clsx(status === "pending" ? "max-lg:hidden" : mobileOpen && "max-lg:hidden")}>
          <Rail
            items={items.map((item) => ({ id: item.id, title: item.title, score: item.ai_score, icon: <Avatar name={item.title} src={item.avatar_url} size={32} />, note: `${compact(item.subscribers)}, ${languageName(item.spoken_language) || t("common.unknown")}` }))}
            current={current?.id}
            onPick={(id) => {
              setSelected(id);
              setMobileOpen(true);
            }}
          />
        </div>
        <div className={clsx("min-w-0", status !== "pending" && !mobileOpen && "max-lg:hidden")}>
          {status !== "pending" && (
            <Button variant="ghost" size="sm" className="mb-2 lg:hidden" icon={<ArrowLeft className="size-4" />} onClick={() => setMobileOpen(false)}>
              {t("common.back")}
            </Button>
          )}
          {current && (
            <Swipe key={current.id} enabled={swipeable} onRight={() => act("approve")} onLeft={() => act("reject")}>
              <CreatorCard creator={current} actions={actions} />
            </Swipe>
          )}
        </div>
      </div>
    );
  };

  return (
    <>
      <PageHeader
        title={t("queue.title")}
        actions={
          direct ? (
            <Button size="sm" icon={<ArrowLeft className="size-4" />} onClick={() => setParams({})}>
              {t("queue.backToList")}
            </Button>
          ) : (
            <>
              <Input type="search" className="w-56 max-sm:w-full" value={search} placeholder={t("queue.search")} aria-label={t("queue.search")} onChange={(event) => setSearch(event.target.value)} />
              <Select className="w-36 max-sm:w-full" value={sort} aria-label={t("queue.sort.label")} onChange={(event) => setSort(event.target.value as typeof sort)}>
                {SORTS.map((id) => (
                  <option key={id} value={id}>
                    {t(`queue.sort.${id}`)}
                  </option>
                ))}
              </Select>
            </>
          )
        }
      />
      {!direct && <TypeSwitch />}
      {!direct && (
        <div className="mb-4">
          <Tabs
            label={t("queue.tabs.label")}
            value={status}
            onChange={(next) => {
              setSelected(undefined);
              setMobileOpen(false);
              setParams(next === "pending" ? {} : { status: next });
            }}
            items={STATUSES.map((id) => ({ id, label: t(`queue.tabs.${id}`), count: counts?.[id] ?? 0 }))}
          />
        </div>
      )}
      {body()}
      {status === "pending" && !direct && canReview && !!items.length && <p className="mt-3 text-center text-xs text-faint max-lg:hidden">{t("queue.shortcuts")}</p>}
      {rejecting && (
        <RejectModal
          name={rejecting.title}
          reasons={REASONS.map((code) => ({ code, label: t(`queue.reasons.${code}`) }))}
          onClose={() => setRejecting(null)}
          onSubmit={(body) => {
            decide.mutate({ creator: rejecting, ...body });
            setRejecting(null);
          }}
        />
      )}
    </>
  );
}

export default function Queue() {
  const [type] = useEntityType();
  return type === "creator" ? <CreatorQueue /> : <EntityQueue key={type} type={type} />;
}
