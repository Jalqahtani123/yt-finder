import { useQuery, useQueryClient } from "@tanstack/react-query";
import clsx from "clsx";
import { ArrowLeft, PanelRightOpen } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { useSearchParams } from "react-router";
import { usePhone } from "../hooks/useMedia";
import { api } from "../lib/api";
import { useSetCurrent } from "../lib/current";
import { isFiltered, NO_FILTERS, toQuery, useFilters } from "../lib/filters";
import { useFacets, useTags } from "../lib/facets";
import { compact, languageName } from "../lib/format";
import { t, tCode } from "../lib/i18n";
import { isEntity, reasonsFor, refOf, useLead, type Lead, type LeadPath } from "../lib/lead";
import { useReview, type Action } from "../lib/review";
import { useCan } from "../lib/session";
import type { EntityKind } from "../lib/types";
import { CreatorCard } from "./CreatorCard";
import { Empty, LoadError } from "./Empty";
import { EntityCard, KindTile, placeLine } from "./EntityCard";
import { FilterChipsBar } from "./FilterChipsBar";
import { canDecide, LeadActions } from "./LeadActions";
import { useLeadDrawer } from "./LeadDrawer";
import { Rail, RejectModal, Swipe, type RailItem } from "./review";
import { PageHeader } from "./Shell";
import { TypeSwitch } from "./TypeSwitch";
import { Avatar, Button, Input, LinkButton, PageSkeleton, Select, Tabs } from "./ui";

const TABS = ["pending", "approved", "rejected", "banned", "skipped", "filtered", "screened", "all"] as const;
type Tab = (typeof TABS)[number];
/** These hold leads in any state, so a decision does not take a lead out of them. */
const MIXED: Tab[] = ["screened", "all"];
const SORTS = { creators: ["score", "promo", "newest", "subscribers"], entities: ["score", "newest", "title"] } as const;

interface Listing {
  items: Lead[];
  total: number;
  counts: Partial<Record<string, number>>;
}

function tabCounts(counts: Listing["counts"] = {}): Record<Tab, number> {
  const all = Object.values(counts).reduce<number>((sum, count) => sum + (count ?? 0), 0);
  const filtered = counts.filtered ?? 0;
  return Object.fromEntries(TABS.map((tab) => [tab, tab === "all" ? all : tab === "screened" ? all - filtered : (counts[tab] ?? 0)])) as Record<Tab, number>;
}

function railItem(lead: Lead, mixed: boolean): RailItem {
  const note = isEntity(lead) ? [lead.subtitle, placeLine(lead)] : [compact(lead.subscribers), languageName(lead.spoken_language) || t("common.unknown")];
  return {
    id: lead.id,
    title: lead.title,
    score: lead.ai_score,
    icon: isEntity(lead) ? <KindTile type={lead.entity_type} /> : <Avatar name={lead.title} src={lead.avatar_url} size={32} />,
    note: [...(mixed ? [tCode("queue.tabs", lead.status)] : []), ...note].filter(Boolean).join(" · "),
  };
}

/** The list, the card and every way to decide: buttons, keys and swipes. The same for creators and everything else. */
export function ReviewQueue({ type }: { type: EntityKind }) {
  const creators = type === "creator";
  const path: LeadPath = creators ? "creators" : "entities";
  const param = creators ? "creator" : "entity";
  const texts = creators ? "queue" : "entities";
  const client = useQueryClient();
  const canReview = useCan("REVIEWER");
  const phone = usePhone();
  const [params, setParams] = useSearchParams();
  const base: Record<string, string> = creators ? {} : { type };
  const status = TABS.find((tab) => tab === (params.get("tab") ?? params.get("status"))) ?? "pending";
  const mixed = MIXED.includes(status);
  const direct = params.get(param);
  const [filters, setFilters] = useFilters();
  const facets = useFacets(type, status);
  const tags = useTags();
  const [sort, setSort] = useState<string>("score");
  const [search, setSearch] = useState("");
  const [selected, setSelected] = useState<number>();
  const [mobileOpen, setMobileOpen] = useState(false);
  const [rejecting, setRejecting] = useState<Lead | null>(null);
  const [drawer, openDrawer] = useLeadDrawer();

  const key = [path, "list", type, status, sort, search, toQuery(filters)];
  const list = useQuery({
    queryKey: key,
    queryFn: () => api.get<Listing>(`/${path}?${creators ? "" : `type=${type}&`}status=${status}&sort=${sort}&limit=60&search=${encodeURIComponent(search)}${toQuery(filters)}`),
    placeholderData: (previous, query) => (query?.queryKey[3] === status ? previous : undefined),
  });
  const single = useLead(direct ? `${param}:${direct}` : "");
  const [counts, setCounts] = useState(list.data?.counts); // kept while the next tab loads
  if (list.data && list.data.counts !== counts) setCounts(list.data.counts);
  const items = list.data?.items;
  const index = Math.max(0, items?.findIndex((item) => item.id === selected) ?? 0);
  const current = direct ? single.data : items?.[index];
  const hasPage = !!current?.url;

  const { decide: { mutate, isPending }, undo } = useReview<Lead>(path, (lead) => {
    if (mixed) return;
    if (lead.id === current?.id && !direct) setSelected((items?.[index + 1] ?? items?.[index - 1])?.id);
    client.setQueryData<Listing>(key, (old) => old && { ...old, items: old.items.filter((other) => other.id !== lead.id) });
    window.scrollTo({ top: 0 });
  });
  const ref = current && refOf(current);
  useSetCurrent(ref, current?.title, type);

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
        d: () => ref && openDrawer(ref),
        " ": () => hasPage && window.open(current.url, "_blank", "noopener"),
      };
      const run = keys[event.key.toLowerCase()];
      if (!run || (event.key === " " && target.closest("button, a"))) return;
      event.preventDefault();
      run();
    };
    addEventListener("keydown", onKey);
    return () => removeEventListener("keydown", onKey);
  }, [act, current, hasPage, index, items, openDrawer, ref]);

  const card = (lead: Lead) => {
    const actions = (
      <footer className="sticky bottom-[calc(3.6rem+env(safe-area-inset-bottom))] @container flex flex-wrap items-center gap-2 border-t border-line bg-surface row md:bottom-0">
        <LeadActions lead={lead} act={act} undo={() => undo.mutate(lead)} undoing={undo.isPending} busy={isPending} />
      </footer>
    );
    const details = (
      <Button variant="ghost" size="sm" className="-me-1.5 max-md:w-11" aria-label={t("queue.detailsFor", { name: lead.title })} icon={<PanelRightOpen className="size-4 rtl:-scale-x-100" />} onClick={() => openDrawer(refOf(lead))}>
        <span className="max-sm:hidden">{t("queue.details")}</span>
      </Button>
    );
    return isEntity(lead) ? <EntityCard entity={lead} actions={actions} details={details} /> : <CreatorCard creator={lead} actions={actions} details={details} />;
  };

  const show = (tab: Tab) => {
    setSelected(undefined);
    setMobileOpen(false);
    setParams((old) => {
      const next = new URLSearchParams(old);
      next.delete("status");
      if (tab === "pending") next.delete("tab");
      else next.set("tab", tab);
      return next;
    });
  };

  const body = () => {
    if (direct) {
      if (single.error) return <LoadError error={single.error} retry={() => void single.refetch()} />;
      return single.data ? card(single.data) : <PageSkeleton />;
    }
    if (list.error && !list.data) return <LoadError error={list.error} retry={() => void list.refetch()} />;
    if (!items) return <PageSkeleton />;
    if (!items.length)
      return (
        <div className="rounded-lg border border-line bg-surface">
          {search || isFiltered(filters) ? (
            <Empty mark="filter-slit" title={t("queue.noMatches")} action={<Button onClick={() => { setSearch(""); setFilters(NO_FILTERS); }}>{t("queue.clearFilters")}</Button>}>
              {t("queue.noMatchesHelp")}
            </Empty>
          ) : status === "pending" ? (
            <Empty mark="inbox-lines" title={t("queue.empty")} action={<LinkButton variant="primary" to="/plugins">{t("queue.runFinder")}</LinkButton>}>
              {t("queue.emptyHelp")}
            </Empty>
          ) : (
            <Empty mark="inbox-lines" title={t("queue.emptyOther")} action={<Button onClick={() => show("pending")}>{t("queue.backToReview")}</Button>}>
              {t("queue.emptyOtherHelp")}
            </Empty>
          )}
        </div>
      );
    return (
      <div className="grid items-start gap-(--card-gap) lg:grid-cols-[17rem_minmax(0,1fr)]">
        <div className={clsx(status === "pending" ? "max-lg:hidden" : mobileOpen && "max-lg:hidden")}>
          <Rail
            items={items.map((lead) => railItem(lead, mixed))}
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
            <Swipe key={current.id} enabled={canReview && canDecide(current)} onRight={() => act("approve")} onLeft={() => act("reject")}>
              {card(current)}
            </Swipe>
          )}
        </div>
      </div>
    );
  };

  const numbers = tabCounts(counts);
  const sorts = SORTS[path].map((id) => ({ value: id as string, label: tCode(`${texts}.sort`, id) }));
  const field = <Input type="search" className="min-w-0 max-md:flex-1 md:w-56" value={search} placeholder={t(`${texts}.search`)} aria-label={t(`${texts}.search`)} onChange={(event) => setSearch(event.target.value)} />;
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
            !phone && (
              <>
                {field}
                <Select className="w-36" value={sort} aria-label={t("queue.sort.label")} onChange={(event) => setSort(event.target.value)}>
                  {sorts.map(({ value, label }) => (
                    <option key={value} value={value}>
                      {label}
                    </option>
                  ))}
                </Select>
              </>
            )
          )
        }
      />
      {!direct && (
        <>
          <TypeSwitch />
          <Tabs label={t("queue.tabs.label")} value={status} onChange={show} items={TABS.map((id) => ({ id, label: t(`queue.tabs.${id}`), count: numbers[id] }))} />
          <FilterChipsBar className="my-3" value={filters} onChange={setFilters} facets={facets} tags={tags} total={list.data?.total} before={field} sort={{ value: sort, options: sorts, onChange: setSort }} />
        </>
      )}
      {body()}
      {status === "pending" && !direct && canReview && !!items?.length && <p className="mt-3 text-center text-xs text-ink-muted max-lg:hidden">{t(`${texts}.shortcuts`)}</p>}
      {rejecting && (
        <RejectModal
          name={rejecting.title}
          reasons={reasonsFor(path)}
          onClose={() => setRejecting(null)}
          onSubmit={(rejection) => {
            mutate({ item: rejecting, ...rejection });
            setRejecting(null);
          }}
        />
      )}
      {drawer}
    </>
  );
}
