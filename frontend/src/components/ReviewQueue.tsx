import { useQuery, useQueryClient } from "@tanstack/react-query";
import clsx from "clsx";
import { AppWindow, ArrowLeft, Check, ExternalLink, SkipForward, Star, Undo2, X } from "lucide-react";
import { useCallback, useEffect, useState, type ReactNode } from "react";
import { useNavigate, useSearchParams } from "react-router";
import { api } from "../lib/api";
import { useSetCurrent } from "../lib/current";
import { t } from "../lib/i18n";
import { useReview, type Action, type Reviewable } from "../lib/review";
import { useCan } from "../lib/session";
import type { EntityKind } from "../lib/types";
import { PluginActions } from "./PluginActions";
import { Rail, RejectModal, Swipe, type RailItem } from "./review";
import { PageHeader } from "./Shell";
import { TypeSwitch } from "./TypeSwitch";
import { Empty, LoadError } from "./Empty";
import { Button, Input, LinkButton, PageSkeleton, Select, Tabs } from "./ui";

const STATUSES = ["pending", "approved", "rejected", "banned", "skipped", "filtered"] as const;
export type Status = (typeof STATUSES)[number];

interface Listing<T> {
  items: T[];
  total: number;
  counts: Partial<Record<Status, number>>;
}

interface Props<T extends Reviewable> {
  /** Where the results come from in the API. */
  path: "creators" | "entities";
  /** The address parameter that shows a single result. */
  param: "creator" | "entity";
  /** The type of result, for address, list and queries. Creators are the default and have none. */
  type?: string;
  /** Which set of texts to use. */
  texts: "queue" | "entities";
  sorts: { id: string; label: string }[];
  sortClass: string;
  /** More conditions for the list, as they go in the query. */
  filter?: string;
  filters?: (status: Status) => ReactNode;
  onTab?: () => void;
  reasons: { code: string; label: string }[];
  /** How plugins and the command palette refer to a result: its reference and type. */
  subject: (item: T) => [ref: string, type: EntityKind];
  rail: (item: T) => Pick<RailItem, "icon" | "note">;
  card: (item: T, actions: ReactNode) => ReactNode;
  approvedAction?: (item: T) => ReactNode;
}

/** The list, the card and every way to decide: buttons, keys and swipes. The same for creators and everything else. */
export function ReviewQueue<T extends Reviewable>({ path, param, type, texts, sorts, sortClass, filter = "", filters, onTab, reasons, subject, rail, card, approvedAction }: Props<T>) {
  const client = useQueryClient();
  const navigate = useNavigate();
  const canReview = useCan("REVIEWER");
  const [params, setParams] = useSearchParams();
  const base: Record<string, string> = type ? { type } : {};
  const status = STATUSES.find((s) => s === params.get("status")) ?? "pending";
  const direct = params.get(param);
  const [sort, setSort] = useState(sorts[0].id);
  const [search, setSearch] = useState("");
  const [selected, setSelected] = useState<number>();
  const [mobileOpen, setMobileOpen] = useState(false);
  const [rejecting, setRejecting] = useState<T | null>(null);

  const key = [path, "list", type, status, sort, search, filter];
  const list = useQuery({
    queryKey: key,
    queryFn: () => api.get<Listing<T>>(`/${path}?${type ? `type=${type}&` : ""}status=${status}&sort=${sort}&limit=60&search=${encodeURIComponent(search)}${filter}`),
    placeholderData: (previous, query) => (query?.queryKey[3] === status ? previous : undefined),
  });
  const single = useQuery({ queryKey: [path, "one", direct], queryFn: () => api.get<T>(`/${path}/${direct}`), enabled: !!direct });
  const [counts, setCounts] = useState(list.data?.counts); // kept while the next tab loads
  if (list.data && list.data.counts !== counts) setCounts(list.data.counts);
  const items = list.data?.items;
  const index = Math.max(0, items?.findIndex((item) => item.id === selected) ?? 0);
  const current = direct ? single.data : items?.[index];

  const hasPage = !!current && (path === "creators" || !!current.url);

  const { decide: { mutate, isPending }, undo } = useReview<T>(path, (item) => {
    if (item.id === current?.id && !direct) setSelected((items?.[index + 1] ?? items?.[index - 1])?.id);
    client.setQueryData<Listing<T>>(key, (old) => old && { ...old, items: old.items.filter((other) => other.id !== item.id) });
    window.scrollTo({ top: 0 });
  });
  const [ref, kind] = current ? subject(current) : [];
  useSetCurrent(ref, current?.title, kind);

  const act = useCallback(
    (action: Action) => {
      if (!current || !canReview || isPending) return;
      if (action === "reject") setRejecting(current);
      else mutate({ item: current, action });
    },
    [current, canReview, isPending, mutate, setRejecting],
  );

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      const target = event.target as HTMLElement;
      if (event.metaKey || event.ctrlKey || event.altKey || document.querySelector("dialog[open]") || target.closest("input, textarea, select")) return;
      const move = (step: number) => items && setSelected(items[Math.min(items.length - 1, Math.max(0, index + step))]?.id);
      const keys: Record<string, () => void> = {
        a: () => act(event.shiftKey ? "strong_approve" : "approve"),
        r: () => act("reject"),
        s: () => act("skip"),
        j: () => move(1),
        k: () => move(-1),
        " ": () => hasPage && window.open(current.url, "_blank", "noopener"),
      };
      const run = keys[event.key.toLowerCase()];
      if (!run || (event.key === " " && target.closest("button, a"))) return;
      event.preventDefault();
      run();
    };
    addEventListener("keydown", onKey);
    return () => removeEventListener("keydown", onKey);
  }, [act, current, hasPage, index, items]);

  const reviewable = !!current && ["pending", "skipped", "filtered"].includes(current.status);
  const openLabel = t(texts === "queue" ? "queue.openChannel" : "entities.open");
  const actions = current && ref && kind && (
    <footer className="sticky bottom-[calc(3.6rem+env(safe-area-inset-bottom))] flex flex-wrap items-center gap-2 border-t border-line bg-surface/95 row backdrop-blur-md lg:bottom-0">
      {canReview && reviewable && (
        <>
          <Button variant="positive" className="max-sm:flex-1" icon={<Check className="size-4" />} onClick={() => act("approve")}>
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
      {canReview && current.status === "approved" && approvedAction?.(current)}
      {canReview && !reviewable && (
        <Button icon={<Undo2 className="size-4" />} busy={undo.isPending} onClick={() => undo.mutate(current)}>
          {t("queue.undo")}
        </Button>
      )}
      <span className="ms-auto flex flex-wrap gap-1">
        <PluginActions subject={ref} type={kind} />
        {hasPage && canReview && (
          <Button variant="ghost" icon={<AppWindow className="size-4" />} aria-label={t("queue.check")} title={t("queue.check")} onClick={() => void navigate(`/browser?${param}=${current.id}`)}>
            <span className="max-xl:hidden">{t("queue.check")}</span>
          </Button>
        )}
        {hasPage && (
          <Button variant="ghost" icon={<ExternalLink className="size-4" />} aria-label={openLabel} title={openLabel} onClick={() => window.open(current.url, "_blank", "noopener")}>
            <span className="max-xl:hidden">{openLabel}</span>
          </Button>
        )}
      </span>
    </footer>
  );

  const body = () => {
    if (direct) {
      if (single.error) return <LoadError error={single.error} retry={() => void single.refetch()} />;
      return single.data ? card(single.data, actions) : <PageSkeleton />;
    }
    if (list.error && !list.data) return <LoadError error={list.error} retry={() => void list.refetch()} />;
    if (!items) return <PageSkeleton />;
    if (!items.length) {
      const searching = search || filter;
      return (
        <div className="rounded-lg border border-line bg-surface">
          {searching ? (
            <Empty mark="filter-slit" title={t("queue.noMatches")} action={<Button onClick={() => { setSearch(""); onTab?.(); }}>{t("queue.clearFilters")}</Button>}>
              {t("queue.noMatchesHelp")}
            </Empty>
          ) : status === "pending" ? (
            <Empty mark="inbox-lines" title={t("queue.empty")} action={<LinkButton variant="primary" to="/plugins">{t("queue.runFinder")}</LinkButton>}>
              {t("queue.emptyHelp")}
            </Empty>
          ) : (
            <Empty mark="inbox-lines" title={t("queue.emptyOther")} action={<Button onClick={() => setParams(base)}>{t("queue.backToReview")}</Button>}>
              {t("queue.emptyOtherHelp")}
            </Empty>
          )}
        </div>
      );
    }
    return (
      <div className="grid items-start gap-(--card-gap) lg:grid-cols-[17rem_minmax(0,1fr)]">
        <div className={clsx(status === "pending" ? "max-lg:hidden" : mobileOpen && "max-lg:hidden")}>
          <Rail
            items={items.map((item) => ({ id: item.id, title: item.title, score: item.ai_score, ...rail(item) }))}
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
            <Swipe key={current.id} enabled={canReview && reviewable} onRight={() => act("approve")} onLeft={() => act("reject")}>
              {card(current, actions)}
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
            <Button size="sm" icon={<ArrowLeft className="size-4" />} onClick={() => setParams(base)}>
              {t("queue.backToList")}
            </Button>
          ) : (
            <>
              <Input type="search" className="w-56 max-sm:w-full" value={search} placeholder={t(`${texts}.search`)} aria-label={t(`${texts}.search`)} onChange={(event) => setSearch(event.target.value)} />
              {filters?.(status)}
              <Select className={sortClass} value={sort} aria-label={t("queue.sort.label")} onChange={(event) => setSort(event.target.value)}>
                {sorts.map(({ id, label }) => (
                  <option key={id} value={id}>
                    {label}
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
              onTab?.();
              setParams(next === "pending" ? base : { ...base, status: next });
            }}
            items={STATUSES.map((id) => ({ id, label: t(`queue.tabs.${id}`), count: counts?.[id] ?? 0 }))}
          />
        </div>
      )}
      {body()}
      {status === "pending" && !direct && canReview && !!items?.length && <p className="mt-3 text-center text-xs text-ink-muted max-lg:hidden">{t(`${texts}.shortcuts`)}</p>}
      {rejecting && (
        <RejectModal
          name={rejecting.title}
          reasons={reasons}
          onClose={() => setRejecting(null)}
          onSubmit={(rejection) => {
            mutate({ item: rejecting, ...rejection });
            setRejecting(null);
          }}
        />
      )}
    </>
  );
}
