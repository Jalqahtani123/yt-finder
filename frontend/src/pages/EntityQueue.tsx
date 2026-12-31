import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import clsx from "clsx";
import { AppWindow, ArrowLeft, Check, ExternalLink, Send, SkipForward, Star, Undo2, X } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { useNavigate, useSearchParams } from "react-router";
import { EntityCard, KindTile, placeLine } from "../components/EntityCard";
import { Rail, RejectModal, Swipe, type Rejection } from "../components/review";
import { PluginActions } from "../components/PluginActions";
import { PageHeader } from "../components/Shell";
import { TypeSwitch } from "../components/TypeSwitch";
import { Button, Empty, Input, LoadError, PageSkeleton, Select, Tabs } from "../components/ui";
import { api } from "../lib/api";
import { ENTITY_REASONS, humanize, useFields } from "../lib/entities";
import { region } from "../lib/format";
import { t, tCode } from "../lib/i18n";
import { useSetCurrent } from "../lib/current";
import { useCan } from "../lib/session";
import { toast, toastError } from "../lib/toast";
import type { Entity, EntityKind } from "../lib/types";

const STATUSES = ["pending", "approved", "rejected", "banned", "skipped", "filtered"] as const;
type Status = (typeof STATUSES)[number];
const SORTS = ["score", "newest", "title"] as const;
type Action = "approve" | "strong_approve" | "reject" | "ban" | "skip";
const DONE = { approve: "queue.approved", strong_approve: "queue.approved", reject: "queue.rejected", ban: "queue.banned", skip: "queue.skipped" } as const;

interface Listing {
  items: Entity[];
  total: number;
  counts: Partial<Record<Status, number>>;
}
const NONE: Entity[] = [];

/** Decisions on one entity, shared by the queue and the map. */
export function useEntityReview(onDecided?: (entity: Entity) => void) {
  const client = useQueryClient();
  const navigate = useNavigate();
  const refresh = () => {
    for (const name of ["entities", "dashboard", "learning", "outreach"]) void client.invalidateQueries({ queryKey: [name] });
  };
  const undo = useMutation({
    mutationFn: (entity: Entity) => api.post(`/entities/${entity.id}/undo`),
    onSuccess: (_, entity) => toast(t("queue.undone", { name: entity.title }), "info"),
    onError: toastError,
    onSettled: refresh,
  });
  const decide = useMutation({
    mutationFn: ({ entity, ...body }: { entity: Entity; action: Action; reason?: string; note?: string }) => api.post<Entity>(`/entities/${entity.id}/feedback`, body),
    onMutate: ({ entity }) => onDecided?.(entity),
    onSuccess: (_, { entity, action }) => toast(t(DONE[action], { name: entity.title }), "good", { label: t("common.undo"), run: () => undo.mutate(entity) }),
    onError: toastError,
    onSettled: refresh,
  });
  const draft = useMutation({
    mutationFn: (entity: Entity) => api.post<{ creator_id: number }>(`/entities/${entity.id}/draft`),
    onSuccess: ({ creator_id }, entity) => {
      toast(t("entities.drafted", { name: entity.title }));
      refresh();
      void navigate(`/outreach?creator=${creator_id}`);
    },
    onError: toastError,
  });
  return { decide, undo, draft };
}

export const REASON_CHOICES = ENTITY_REASONS.map((code) => ({ code, label: t(`entities.reasons.${code}`) }));

function Filters({ type, status, value, onChange }: { type: EntityKind; status: Status; value: string; onChange: (next: string) => void }) {
  const fields = useFields(type);
  const { data = {} } = useQuery({ queryKey: ["entities", "facets", type, status], queryFn: () => api.get<Record<string, { value: string; count: number }[]>>(`/entities/facets?type=${type}&status=${status}`) });
  const label = (name: string) => (name in { city: 1, country: 1, source: 1 } ? tCode("entities.filter", name) : (fields.find((field) => `attr.${field.key}` === name)?.label ?? humanize(name)).toLowerCase());
  const [name, ...rest] = value.split("=");
  return (
    <>
      {Object.entries(data).map(([key, options]) => (
        <Select key={key} className="w-40 max-sm:w-[calc(50%-0.25rem)]" aria-label={label(key)} value={name === key ? rest.join("=") : ""} onChange={(event) => onChange(event.target.value ? `${key}=${event.target.value}` : "")}>
          <option value="">{t("entities.filter.all", { name: label(key) })}</option>
          {options.map((option) => (
            <option key={option.value} value={option.value}>
              {key === "country" ? region(option.value) : key === "city" ? option.value : humanize(option.value)} ({option.count})
            </option>
          ))}
        </Select>
      ))}
    </>
  );
}

const filterQuery = (filter: string) => {
  const [name, ...rest] = filter.split("=");
  const value = encodeURIComponent(rest.join("="));
  if (!name) return "";
  return name.startsWith("attr.") ? `&attribute=${name.slice(5)}&value=${value}` : `&${name}=${value}`;
};

export function EntityQueue({ type }: { type: EntityKind }) {
  const client = useQueryClient();
  const navigate = useNavigate();
  const canReview = useCan("REVIEWER");
  const [params, setParams] = useSearchParams();
  const status = (STATUSES.find((s) => s === params.get("status")) ?? "pending") as Status;
  const direct = params.get("entity");
  const [sort, setSort] = useState<(typeof SORTS)[number]>("score");
  const [search, setSearch] = useState("");
  const [filter, setFilter] = useState("");
  const [selected, setSelected] = useState<number>();
  const [mobileOpen, setMobileOpen] = useState(false);
  const [rejecting, setRejecting] = useState<Entity | null>(null);

  const key = ["entities", "list", type, status, sort, search, filter];
  const list = useQuery({
    queryKey: key,
    queryFn: () => api.get<Listing>(`/entities?type=${type}&status=${status}&sort=${sort}&limit=60&search=${encodeURIComponent(search)}${filterQuery(filter)}`),
    placeholderData: (previous, query) => (query?.queryKey[3] === status ? previous : undefined),
  });
  const single = useQuery({ queryKey: ["entities", "one", direct], queryFn: () => api.get<Entity>(`/entities/${direct}`), enabled: !!direct });
  const items = list.data?.items ?? NONE;
  const index = Math.max(0, items.findIndex((item) => item.id === selected));
  const current = direct ? single.data : items[index];

  const { decide, undo, draft } = useEntityReview((entity) => {
    if (entity.id === current?.id && !direct) setSelected((items[index + 1] ?? items[index - 1])?.id);
    client.setQueryData<Listing>(key, (old) => old && { ...old, items: old.items.filter((item) => item.id !== entity.id) });
    window.scrollTo({ top: 0 });
  });
  useSetCurrent(current?.ref, current?.title, current?.entity_type);

  const act = useCallback(
    (action: Action) => {
      if (!current || !canReview || decide.isPending) return;
      if (action === "reject") setRejecting(current);
      else decide.mutate({ entity: current, action });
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
        " ": () => current?.url && window.open(current.url, "_blank", "noopener"),
      };
      const run = keys[event.key.toLowerCase()];
      if (!run || (event.key === " " && target.closest("button, a"))) return;
      event.preventDefault();
      run();
    };
    addEventListener("keydown", onKey);
    return () => removeEventListener("keydown", onKey);
  }, [act, current, index, items]);

  const reviewable = current && ["pending", "skipped", "filtered"].includes(current.status);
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
      {canReview && current.status === "approved" && (
        <Button variant="primary" icon={<Send className="size-4" />} busy={draft.isPending} onClick={() => (current.contact_id ? void navigate(`/outreach?creator=${current.contact_id}`) : draft.mutate(current))}>
          {t(current.contact_id ? "entities.openOutreach" : "entities.outreach")}
        </Button>
      )}
      {canReview && !reviewable && (
        <Button icon={<Undo2 className="size-4" />} busy={undo.isPending} onClick={() => undo.mutate(current)}>
          {t("queue.undo")}
        </Button>
      )}
      <span className="ml-auto flex flex-wrap gap-1">
        <PluginActions subject={current.ref} type={current.entity_type} />
        {current.url && (
          <>
          {canReview && (
            <Button variant="ghost" icon={<AppWindow className="size-4" />} aria-label={t("queue.check")} title={t("queue.check")} onClick={() => void navigate(`/browser?entity=${current.id}`)}>
              <span className="max-xl:hidden">{t("queue.check")}</span>
            </Button>
          )}
          <Button variant="ghost" icon={<ExternalLink className="size-4" />} aria-label={t("entities.open")} title={t("entities.open")} onClick={() => window.open(current.url, "_blank", "noopener")}>
            <span className="max-xl:hidden">{t("entities.open")}</span>
          </Button>
          </>
        )}
      </span>
    </footer>
  );

  const body = () => {
    if (direct) {
      if (single.error) return <LoadError error={single.error} retry={() => void single.refetch()} />;
      return single.data ? <EntityCard entity={single.data} actions={actions} /> : <PageSkeleton />;
    }
    if (list.error && !list.data) return <LoadError error={list.error} retry={() => void list.refetch()} />;
    if (!list.data) return <PageSkeleton />;
    if (!items.length) {
      const searching = search || filter;
      return (
        <div className="rounded-lg border border-line bg-surface">
          <Empty art="inbox" title={t(searching ? "entities.noMatches" : status === "pending" ? "entities.empty" : "queue.emptyOther")}>
            {status === "pending" && !searching && t("entities.emptyHelp")}
          </Empty>
        </div>
      );
    }
    return (
      <div className="grid items-start gap-4 lg:grid-cols-[17rem_minmax(0,1fr)]">
        <div className={clsx(status === "pending" ? "max-lg:hidden" : mobileOpen && "max-lg:hidden")}>
          <Rail
            items={items.map((item) => ({ id: item.id, title: item.title, score: item.ai_score, icon: <KindTile type={item.entity_type} />, note: [item.subtitle, placeLine(item)].filter(Boolean).join(" · ") }))}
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
            <Swipe key={current.id} enabled={canReview && !!reviewable} onRight={() => act("approve")} onLeft={() => act("reject")}>
              <EntityCard entity={current} actions={actions} />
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
            <Button size="sm" icon={<ArrowLeft className="size-4" />} onClick={() => setParams({ type })}>
              {t("queue.backToList")}
            </Button>
          ) : (
            <>
              <Input type="search" className="w-56 max-sm:w-full" value={search} placeholder={t("entities.search")} aria-label={t("entities.search")} onChange={(event) => setSearch(event.target.value)} />
              <Filters type={type} status={status} value={filter} onChange={setFilter} />
              <Select className="w-32 max-sm:w-[calc(50%-0.25rem)]" value={sort} aria-label={t("queue.sort.label")} onChange={(event) => setSort(event.target.value as typeof sort)}>
                {SORTS.map((id) => (
                  <option key={id} value={id}>
                    {t(`entities.sort.${id}`)}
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
              setFilter("");
              setParams(next === "pending" ? { type } : { type, status: next });
            }}
            items={STATUSES.map((id) => ({ id, label: t(`queue.tabs.${id}`), count: list.data?.counts[id] ?? 0 }))}
          />
        </div>
      )}
      {body()}
      {status === "pending" && !direct && canReview && !!items.length && <p className="mt-3 text-center text-xs text-faint max-lg:hidden">{t("entities.shortcuts")}</p>}
      {rejecting && (
        <RejectModal
          name={rejecting.title}
          reasons={REASON_CHOICES}
          onClose={() => setRejecting(null)}
          onSubmit={(rejection: Rejection) => {
            decide.mutate({ entity: rejecting, ...rejection });
            setRejecting(null);
          }}
        />
      )}
    </>
  );
}
