import { useQuery, useQueryClient } from "@tanstack/react-query";
import clsx from "clsx";
import { ArrowDownWideNarrow, ArrowLeft, ArrowUpNarrowWide, Clock, ListChecks, PanelRightOpen, Pin, StickyNote } from "lucide-react";
import { useCallback, useState } from "react";
import { useMedia, usePhone } from "../hooks/useMedia";
import { useQueueShortcuts } from "../hooks/useQueueShortcuts";
import { useFilters, useViewParams } from "../hooks/useSavedView";
import { useSelection } from "../hooks/useSelection";
import { api } from "../lib/api";
import { useBulk } from "../lib/bulk";
import { useSetCurrent } from "../lib/current";
import { openExport, useExportable } from "../lib/exporting";
import { useFacets, useTags } from "../lib/facets";
import { isFiltered, NO_FILTERS, toQuery } from "../lib/filters";
import { compact, languageName, whole } from "../lib/format";
import { t, tCode } from "../lib/i18n";
import { isEntity, reasonsFor, refOf, useLead, type Lead, type LeadPath } from "../lib/lead";
import { useReview, type Action } from "../lib/review";
import { useCan } from "../lib/session";
import { useSnooze } from "../lib/snooze";
import { toast } from "../lib/toast";
import type { EntityKind } from "../lib/types";
import { BulkBar } from "./BulkBar";
import { CreatorCard, failedCheck } from "./CreatorCard";
import { DuplicatePill } from "./DuplicateBanner";
import { Empty, LoadError } from "./Empty";
import { EntityCard, KindTile, placeLine } from "./EntityCard";
import { FilterChipsBar } from "./FilterChipsBar";
import { canDecide, LeadActions } from "./LeadActions";
import { useLeadDrawer } from "./LeadDrawer";
import { Rail, type RailItem } from "./Rail";
import { RejectModal, Swipe } from "./review";
import { SavedViews, SaveView } from "./SavedViews";
import { PageHeader } from "./Shell";
import { openSkipMenu } from "./SkipMenu";
import { SplitPaneResizer, usePane } from "./SplitPaneResizer";
import { TypeSwitch } from "./TypeSwitch";
import { useWriter } from "./Writer";
import { Avatar, Button, IconButton, Input, LinkButton, PageSkeleton, Select, Tabs } from "./ui";

const TABS = ["pending", "snoozed", "approved", "rejected", "banned", "skipped", "filtered", "screened", "all"] as const;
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
    failed: isEntity(lead) ? lead.status === "banned" : failedCheck(lead),
    icon: isEntity(lead) ? <KindTile type={lead.entity_type} /> : <Avatar name={lead.title} src={lead.avatar_url} size={32} />,
    note: [...(mixed ? [tCode("queue.tabs", lead.status)] : []), ...note].filter(Boolean).join(" · "),
    marks: lead.pinned_note ? <Pin className="size-3 shrink-0" aria-label={t("queue.filters.noteChoices.pinned")} /> : lead.notes > 0 && <StickyNote className="size-3 shrink-0" aria-label={t("queue.filters.noteChoices.any")} />,
  };
}

/** The list, the card and every way to decide: buttons, keys, swipes and whole selections. The same for every type. */
export function ReviewQueue({ type }: { type: EntityKind }) {
  const creators = type === "creator";
  const path: LeadPath = creators ? "creators" : "entities";
  const param = creators ? "creator" : "entity";
  const texts = creators ? "queue" : "entities";
  const client = useQueryClient();
  const canReview = useCan("REVIEWER");
  const phone = usePhone();
  const roomy = useMedia("(min-width: 64rem)");
  const [params, change] = useViewParams("queue");
  const status = TABS.find((tab) => tab === (params.get("tab") ?? params.get("status"))) ?? "pending";
  const mixed = MIXED.includes(status);
  const asked = status === "snoozed" ? "pending" : status; // a snoozed lead still waits for a decision
  const direct = params.get(param) ?? params.get("focus");
  const sort = SORTS[path].find((id) => id === params.get("sort")) ?? "score";
  const reversed = params.get("reverse") === "true";
  const [filters, setFilters] = useFilters("queue");
  const facets = useFacets(type, asked);
  const tags = useTags();
  const [search, setSearch] = useState("");
  const [selected, setSelected] = useState<number>();
  const [mobileOpen, setMobileOpen] = useState(false);
  const [marking, setMarking] = useState(false);
  const [rejecting, setRejecting] = useState<Lead | null>(null);
  const [drawer, openDrawer] = useLeadDrawer(direct && params.has("details") ? `${param}:${direct}` : null);
  const writer = useWriter();

  const key = [path, "list", type, status, sort, reversed, search, toQuery(filters)];
  const list = useQuery({
    queryKey: key,
    queryFn: () => api.get<Listing>(`/${path}?${creators ? "" : `type=${type}&`}status=${asked}&snoozed=${status === "snoozed"}&sort=${sort}&reverse=${reversed}&limit=60&search=${encodeURIComponent(search)}${toQuery(filters)}`),
    placeholderData: (previous, query) => (query?.queryKey[3] === status ? previous : undefined),
  });
  const single = useLead(direct ? `${param}:${direct}` : "");
  const [counts, setCounts] = useState(list.data?.counts); // kept while the next tab loads
  if (list.data && list.data.counts !== counts) setCounts(list.data.counts);
  const items = list.data?.items;
  const index = Math.max(0, items?.findIndex((item) => item.id === selected) ?? 0);
  const current = direct ? single.data : items?.[index];
  const selection = useSelection((items ?? []).map((item) => item.id));

  const leave = (lead: Lead) => {
    if (lead.id === current?.id && !direct) setSelected((items?.[index + 1] ?? items?.[index - 1])?.id);
    client.setQueryData<Listing>(key, (old) => old && { ...old, items: old.items.filter((other) => other.id !== lead.id) });
    window.scrollTo({ top: 0 });
  };
  const { decide: { mutate, isPending }, undo } = useReview<Lead>(path, (lead) => !mixed && leave(lead));
  const { snooze } = useSnooze((lead) => status === "pending" && leave(lead));
  const ref = current && refOf(current);
  useExportable({ dataset: path, query: `${creators ? "" : `type=${type}&`}status=${asked}${status === "snoozed" ? "&snoozed=true" : ""}&sort=${sort}&reverse=${reversed}${search && `&search=${encodeURIComponent(search)}`}${toQuery(filters)}` });
  useSetCurrent(ref, current?.title, type);

  const act = useCallback(
    (action: Action) => {
      if (!current || !canReview || isPending) return;
      if (action === "reject") setRejecting(current);
      else mutate({ item: current, action });
    },
    [current, canReview, isPending, mutate, setRejecting],
  );
  const write = () => {
    if (!current || !canReview) return;
    if (current.status !== "approved") toast(t("queue.approveFirst", { name: current.title }), "info");
    else writer.start(current);
  };
  const bulk = useBulk(selection.ids.map((id) => `${param}:${id}`), selection.clear);
  const many = selection.ids.length > 0; // then a decision is about all of them
  useQueueShortcuts(
    {
      move: (step) => items && setSelected(items[Math.min(items.length - 1, Math.max(0, index + step))]?.id),
      approve: (strong) => (many ? bulk.approve() : act(strong ? "strong_approve" : "approve")),
      reject: () => (many ? bulk.ask("reject") : act("reject")),
      skip: () => !many && openSkipMenu(),
      details: () => ref && openDrawer(ref),
      write,
      mark: () => current && !direct && canReview && selection.toggle(current.id),
      open: () => current?.url && window.open(current.url, "_blank", "noopener"),
    },
    roomy && !direct,
  );

  const pane = usePane("queue");
  const waiting = counts?.snoozed ?? 0;

  const card = (lead: Lead) => {
    const actions = !many && (
      <footer className="@container sticky bottom-[calc(3.6rem+env(safe-area-inset-bottom))] flex flex-wrap items-center gap-2 border-t border-line bg-surface row md:bottom-0">
        <LeadActions hints snooze={(preset) => void snooze(lead, preset)} writer={writer} lead={lead} act={act} undo={() => undo.mutate(lead)} undoing={undo.isPending} busy={isPending} />
      </footer>
    );
    const details = (
      <Button variant="ghost" size="sm" className="-me-1.5 max-md:w-11" aria-label={t("queue.detailsFor", { name: lead.title })} icon={<PanelRightOpen className="size-4 rtl:-scale-x-100" />} onClick={() => openDrawer(refOf(lead))}>
        <span className="max-md:hidden">{t("queue.details")}</span>
      </Button>
    );
    return isEntity(lead) ? <EntityCard entity={lead} actions={actions} details={details} /> : <CreatorCard creator={lead} actions={actions} details={details} />;
  };

  const show = (tab: Tab) => {
    setSelected(undefined);
    setMobileOpen(false);
    selection.clear();
    change((next) => {
      next.delete("status");
      if (tab === "pending") next.delete("tab");
      else next.set("tab", tab);
    }, false);
  };
  const order = (name: "sort" | "reverse", value: string, usual: string) =>
    change((next) => {
      if (value === usual) next.delete(name);
      else next.set(name, value);
    });
  // On a phone the next lead to review fills the screen. Everything else, and marking, starts with the list.
  const listFirst = status !== "pending" || marking;
  const openOnPhone = mobileOpen && !marking;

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
          ) : status === "pending" && waiting > 0 ? (
            <Empty mark="clock-arc" title={t("queue.snooze.allTitle")} action={<Button variant="primary" onClick={() => show("snoozed")}>{t("queue.snooze.show")}</Button>}>
              {t("queue.snooze.allHelp")}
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
      <div style={pane.style} className="grid items-start gap-(--card-gap) lg:grid-cols-[var(--pane)_auto_minmax(0,1fr)] lg:gap-x-0">
        <Rail
          className={clsx((!listFirst || openOnPhone) && "max-lg:hidden")}
          items={items.map((lead) => railItem(lead, mixed))}
          total={list.data?.total ?? 0}
          current={current?.id}
          selection={canReview ? selection : undefined}
          marking={marking && phone}
          onPick={(id) => {
            setSelected(id);
            setMobileOpen(true);
          }}
          actions={
            <IconButton small label={t("queue.reverse")} aria-pressed={reversed} onClick={() => order("reverse", String(!reversed), "false")}>
              {reversed ? <ArrowUpNarrowWide className="size-4" /> : <ArrowDownWideNarrow className="size-4" />}
            </IconButton>
          }
        />
        <SplitPaneResizer className="max-lg:hidden" pane="start" label={t("queue.resize")} width={pane.width} onResize={pane.resize} onReset={pane.reset} />
        <div className={clsx("min-w-0", listFirst && !openOnPhone && "max-lg:hidden")}>
          {listFirst && (
            <Button variant="ghost" size="sm" className="mb-2 lg:hidden" icon={<ArrowLeft className="size-4 rtl:-scale-x-100" />} onClick={() => setMobileOpen(false)}>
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
  const setSort = (id: string) => order("sort", id, "score");
  const field = <Input type="search" className="min-w-0 max-md:flex-1 md:w-56" value={search} placeholder={t(`${texts}.search`)} aria-label={t(`${texts}.search`)} onChange={(event) => setSearch(event.target.value)} />;
  return (
    <>
      <PageHeader
        title={t("queue.title")}
        actions={
          direct ? (
            <Button
              size="sm"
              icon={<ArrowLeft className="size-4 rtl:-scale-x-100" />}
              onClick={() => change((next) => [param, "focus", "details"].forEach((name) => next.delete(name)), false)}
            >
              {t("queue.backToList")}
            </Button>
          ) : phone ? (
            canReview &&
            !!items?.length && (
              <Button
                size="sm"
                variant="ghost"
                icon={<ListChecks className="size-4" />}
                aria-pressed={marking}
                onClick={() => {
                  setMarking(!marking);
                  selection.clear();
                }}
              >
                {t(marking ? "queue.select.done" : "queue.select.start")}
              </Button>
            )
          ) : (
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
        }
      />
      {!direct && (
        <>
          <div className="flex flex-wrap items-center justify-between gap-x-3 gap-y-2">
            <TypeSwitch page="queue" />
            <span className="flex flex-wrap items-center gap-2">
              {status === "pending" && waiting > 0 && (
                <button type="button" className="press inline-flex min-h-7 items-center gap-1.5 rounded-full border border-line bg-surface px-2.5 text-sm text-ink-secondary hover:border-line-strong hover:text-ink max-md:min-h-11 max-md:px-3.5" onClick={() => show("snoozed")}>
                  <Clock className="size-3.5" aria-hidden /> {t("queue.tabs.snoozed")} <span className="tnum">{whole(waiting)}</span>
                </button>
              )}
              <DuplicatePill query={`kind=${param}`} type={type} />
            </span>
          </div>
          <SavedViews />
          <Tabs label={t("queue.tabs.label")} value={status} onChange={show} items={TABS.filter((id) => id !== "snoozed" || status === id).map((id) => ({ id, label: t(`queue.tabs.${id}`), count: numbers[id] }))} />
          <FilterChipsBar className="my-3" value={filters} onChange={setFilters} facets={facets} tags={tags} total={list.data?.total} before={field} after={<SaveView />} sort={{ value: sort, options: sorts, onChange: setSort }} />
        </>
      )}
      {body()}
      {!direct && canReview && !!items?.length && <p className="mt-3 text-center text-xs text-ink-muted max-lg:hidden">{t("queue.pressHelp")}</p>}
      {!direct && <BulkBar approve onExport={() => openExport(selection.ids)} bulk={bulk} reasons={reasonsFor(path)} onClear={selection.clear} />}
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
      {writer.dialog}
    </>
  );
}
