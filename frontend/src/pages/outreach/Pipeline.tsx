import { useQuery } from "@tanstack/react-query";
import clsx from "clsx";
import { ArrowRightLeft, Clock, Columns3, Download, ListChecks, MailWarning, Table2 } from "lucide-react";
import { useMemo, useState } from "react";
import { Link } from "react-router";
import { BulkBar } from "../../components/BulkBar";
import { DataTable } from "../../components/DataTable";
import { Empty, LoadError } from "../../components/Empty";
import { FilterChipsBar } from "../../components/FilterChipsBar";
import { MoreMenu } from "../../components/MoreMenu";
import { Tick } from "../../components/Rail";
import { Avatar, Badge, Button, IconButton, Input, LinkButton, PageSkeleton, Panel, Select } from "../../components/ui";
import { usePhone } from "../../hooks/useMedia";
import { useFilters, useViewParams } from "../../hooks/useSavedView";
import { useSelection } from "../../hooks/useSelection";
import { api } from "../../lib/api";
import { useBulk } from "../../lib/bulk";
import { openExport, useExportable } from "../../lib/exporting";
import { useTags } from "../../lib/facets";
import { NO_FILTERS, UNTAGGED, valueLabel, type Facet, type LeadFilters } from "../../lib/filters";
import { ago, compact, money } from "../../lib/format";
import { t } from "../../lib/i18n";
import { reasonsForAll } from "../../lib/lead";
import { useCan, useWorkspace } from "../../lib/session";
import type { OutreachBoard, OutreachItem, Stage } from "../../lib/types";
import { useChange } from "../../lib/useChange";
import { ConversationDialog } from "./Conversation";
import { BookDialog } from "./PromoForms";
import { REPLY_TONE } from "./tones";

const LINK = "font-medium text-accent hover:underline";

function Notice({ board }: { board: OutreachBoard }) {
  const [text, action, to] = !board.enabled
    ? [t("outreach.off"), t("outreach.turnOn"), "/settings/features"]
    : board.simulated
      ? [t("outreach.rehearsal")]
      : !board.email_provider
        ? [t("outreach.noAccount"), t("outreach.connect"), "/integrations"]
        : [];
  if (!text) return null;
  return (
    <p className="rounded-lg border border-line bg-sunken px-3.5 py-2.5 text-sm text-ink-secondary">
      {text} {to && <Link to={to} className={LINK}>{action}</Link>}
    </p>
  );
}

function priceText(item: OutreachItem, currency: string) {
  if (item.price) return t("outreach.agreed", { price: money(item.price, currency) });
  if (item.quote) return t("outreach.quoted", { price: money(item.quote.price, item.quote.currency) });
  return "";
}

function when(item: OutreachItem) {
  if (item.next_send_at) return t("outreach.sendsAt", { when: ago(item.next_send_at) });
  if (item.last_contact_at) return t("outreach.contacted", { when: ago(item.last_contact_at) });
  return "";
}

function Card({ item, currency, stages, onOpen, onMove }: { item: OutreachItem; currency: string; stages: Stage[] | null; onOpen: () => void; onMove: (stage: Stage) => void }) {
  const [price, time] = [priceText(item, currency), when(item)];
  return (
    <div className="group/card relative" draggable={!!stages} onDragStart={(event) => event.dataTransfer.setData("text/creator", String(item.id))}>
      <button type="button" onClick={onOpen} className="rise grid w-full gap-2 rounded-md border border-line bg-surface p-2.5 text-start hover:border-line-strong">
        <span className="flex min-w-0 items-center gap-2.5">
          <Avatar name={item.title} src={item.avatar_url} size={28} />
          <span className="min-w-0 flex-1">
            <span className="block truncate pe-6 text-sm font-medium max-md:pe-10">{item.title}</span>
            <span className="block truncate text-xs text-ink-secondary">
              {item.platform !== "entity" && `${t("outreach.views", { count: compact(item.avg_views) })} · `}
              {t("outreach.score", { score: item.ai_score })}
            </span>
          </span>
        </span>
        {(item.reply || price) && (
          <span className="flex flex-wrap items-center gap-1.5 text-xs">
            {item.reply && <Badge tone={REPLY_TONE[item.reply]}>{t(`outreach.replies.${item.reply}`)}</Badge>}
            {price && <span className="text-ink-secondary">{price}</span>}
          </span>
        )}
        {(time || !item.email || item.problem) && (
          <span className="flex items-center gap-1.5 text-xs text-ink-muted">
            {!item.email || item.problem ? <MailWarning className="size-3.5 shrink-0 text-warning" aria-hidden /> : <Clock className="size-3.5 shrink-0" aria-hidden />}
            <span className="truncate">{item.problem || (item.email ? time : t("outreach.noEmail"))}</span>
          </span>
        )}
      </button>
      {/* The same as dragging the card, for a keyboard or one finger. */}
      {stages && (
        <span className="absolute end-0.5 top-0.5">
          <MoreMenu
            label={t("outreach.moveCard", { name: item.title })}
            button={<ArrowRightLeft className="size-3.5" aria-hidden />}
            className="hit inline-flex size-7 items-center justify-center rounded-md text-ink-muted hover:bg-sunken hover:text-ink aria-expanded:bg-sunken max-md:size-11"
            items={stages.filter((stage) => stage !== item.stage).map((stage) => ({ id: stage, label: t(`outreach.stages.${stage}`), run: () => onMove(stage) }))}
          />
        </span>
      )}
    </div>
  );
}

/** "Got as far as contacted" holds everyone who was ever written to, whatever came of it. */
function passes(item: OutreachItem, { score, contact, notes, tags, picks }: LeadFilters): boolean {
  const reached = { contacted: item.contacted, replied: item.replied, booked: item.stage === "booked" }[picks.stage?.[0] ?? ""] ?? true;
  return (
    reached &&
    item.ai_score >= score &&
    (!contact || { email: !!item.email, chat: !!item.discord, missing: !item.email && !item.discord }[contact]) &&
    (!notes || (notes === "pinned" ? !!item.pinned_note : item.notes > 0)) &&
    (!tags.length || tags.some((tag) => (tag === UNTAGGED ? !item.tags.length : item.tags.some((own) => own.slug === tag)))) &&
    (!picks.platform?.length || picks.platform.includes(item.platform))
  );
}

function facetsOf(items: OutreachItem[]): Facet[] {
  const count = (test: (item: OutreachItem) => boolean) => items.filter(test).length;
  const platforms = [...new Set(items.map((item) => item.platform))];
  const reached = { contacted: count((item) => item.contacted), replied: count((item) => item.replied), booked: count((item) => item.stage === "booked") };
  return [
    { key: "stage", label: t("outreach.reached"), options: Object.entries(reached).map(([value, n]) => ({ value, label: valueLabel("stage", value), count: n })) },
    ...(platforms.length > 1 ? [{ key: "platform", label: t("queue.filters.platform"), multi: true, options: platforms.map((value) => ({ value, label: valueLabel("platform", value), count: count((item) => item.platform === value) })) }] : []),
  ];
}

const NOBODY: OutreachItem[] = [];

export function Pipeline() {
  const canEdit = useCan("REVIEWER");
  const phone = usePhone();
  const [params, setParams] = useViewParams("outreach");
  const change = useChange("outreach", "promos");
  const [filters, setFilters] = useFilters("outreach");
  // A number from the command center opens as a list, which shows who it counts.
  const layout = params.get("layout") === "table" || (filters.picks.stage && params.get("layout") !== "board") ? "table" : "board";
  const [filter, setFilter] = useState("");
  const [over, setOver] = useState<Stage | null>(null);
  const [mobileStage, setMobileStage] = useState<Stage>("approved");
  const [booking, setBooking] = useState<OutreachItem | null>(null);
  const [marking, setMarking] = useState(false);
  const { data, error, refetch } = useQuery({ queryKey: ["outreach", "board"], queryFn: () => api.get<OutreachBoard>("/outreach") });
  const currency = useWorkspace()?.currency ?? "USD";
  const tags = useTags();
  const all = data?.items ?? NOBODY;
  const facets = useMemo(() => facetsOf(all), [all]);
  const text = filter.trim().toLowerCase();
  const items = useMemo(() => all.filter((item) => passes(item, filters) && `${item.title} ${item.handle}`.toLowerCase().includes(text)), [all, filters, text]);
  const selection = useSelection(useMemo(() => items.map((item) => item.ref), [items]));
  const bulk = useBulk(selection.ids, selection.clear);
  useExportable({ dataset: "outreach", ids: items.map((item) => item.id) });
  const selected = items.filter((item) => selection.has(item.ref)).map((item) => item.id);
  if (error && !data) return <LoadError error={error} retry={() => void refetch()} />;
  if (!data) return <PageSkeleton />;
  if (!data.items.length)
    return (
      <Panel>
        <Empty mark="envelope-fold" title={t("outreach.empty")} action={<LinkButton variant="primary" to="/queue?tab=pending">{t("outreach.openQueue")}</LinkButton>}>
          {t("outreach.emptyHelp")}
        </Empty>
      </Panel>
    );

  const open = (id: number | null) =>
    setParams((next) => {
      next.delete("focus");
      if (id) next.set("creator", String(id));
      else next.delete("creator");
    }, false);
  const opened = Number(params.get("creator") ?? params.get("focus")) || null;
  const move = (id: number, stage: Stage) => {
    const item = data.items.find((row) => row.id === id);
    if (!item || item.stage === stage) return;
    if (stage === "booked" && item.price === null && item.platform !== "entity") setBooking(item);
    else change.mutate(() => api.patch(`/outreach/${id}/stage`, { stage }));
  };
  const field = <Input type="search" aria-label={t("outreach.search")} placeholder={t("outreach.search")} value={filter} onChange={(event) => setFilter(event.target.value)} className="min-w-0 flex-1 md:max-w-64" />;
  const table = layout === "table";
  const ticks = canEdit && (!phone || marking);

  return (
    <>
      <Notice board={data} />
      <div className="flex flex-wrap items-center gap-2">
        {!phone && field}
        {phone && !table && (
          <Select aria-label={t("outreach.stage")} className="min-w-0 flex-1" value={mobileStage} onChange={(event) => setMobileStage(event.target.value as Stage)}>
            {data.stages.map((stage) => (
              <option key={stage} value={stage}>
                {t(`outreach.stages.${stage}`)} ({items.filter((item) => item.stage === stage).length})
              </option>
            ))}
          </Select>
        )}
        {phone && table && canEdit && (
          <Button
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
        )}
        <span className="ms-auto flex items-center gap-1">
          <IconButton label={t(table ? "outreach.board" : "outreach.table")} onClick={() => setParams((next) => next.set("layout", table ? "board" : "table"))}>
            {table ? <Columns3 className="size-4" /> : <Table2 className="size-4" />}
          </IconButton>
          <Button size="sm" variant="ghost" icon={<Download className="size-4" />} onClick={() => openExport(selected)}>
            {t("export.open")}
          </Button>
        </span>
      </div>

      <FilterChipsBar before={field} value={filters} onChange={setFilters} facets={facets} tags={tags} total={items.length} />
      {!items.length ? (
        <Panel>
          <Empty mark="filter-slit" title={t("queue.noMatches")} action={<Button onClick={() => { setFilter(""); setFilters(NO_FILTERS); }}>{t("queue.clearFilters")}</Button>}>
            {t("queue.noMatchesHelp")}
          </Empty>
        </Panel>
      ) : table ? (
        <section className="overflow-hidden rounded-lg border border-line bg-surface [&>*]:border-t-0">
          <DataTable
            label={t("outreach.tabs.pipeline")}
            rows={items}
            rowKey={(item) => item.ref}
            lead={ticks ? { header: <Tick checked={selection.all} label={t("queue.select.all")} onToggle={selection.toggleAll} />, cell: (item) => <Tick checked={selection.has(item.ref)} label={t("queue.select.one", { name: item.title })} onToggle={(shift) => selection.toggle(item.ref, shift)} /> } : undefined}
            head={{
              id: "creator",
              label: t("outreach.creator"),
              cell: (item) => (
                <button type="button" onClick={() => (marking && phone ? selection.toggle(item.ref) : open(item.id))} className="flex min-h-6 items-center gap-2.5 text-start hover:text-accent max-md:-my-2.5 max-md:min-h-11">
                  <Avatar name={item.title} src={item.avatar_url} size={24} /> {item.title}
                </button>
              ),
            }}
            columns={[
              { id: "stage", label: t("outreach.stage"), cell: (item) => t(`outreach.stages.${item.stage}`) },
              { id: "reply", label: t("outreach.reply"), cell: (item) => item.reply && <Badge tone={REPLY_TONE[item.reply]}>{t(`outreach.replies.${item.reply}`)}</Badge> },
              { id: "price", label: t("outreach.price"), cell: (item) => priceText(item, currency), className: "text-ink-secondary" },
              { id: "last", label: t("outreach.lastContact"), cell: (item) => ago(item.last_contact_at), className: "text-ink-secondary" },
            ]}
          />
        </section>
      ) : (
        <div className="scroll-slim -mx-3 grid gap-3 overflow-x-auto px-3 pb-2 sm:-mx-5 sm:px-5 md:grid-cols-[repeat(6,minmax(12.5rem,1fr))]">
          {data.stages.map((stage) => {
            const column = items.filter((item) => item.stage === stage);
            return (
              <section
                key={stage}
                aria-label={t(`outreach.stages.${stage}`)}
                onDragOver={(event) => {
                  if (!canEdit) return;
                  event.preventDefault();
                  setOver(stage);
                }}
                onDragLeave={(event) => !event.currentTarget.contains(event.relatedTarget as Node | null) && setOver(null)}
                onDrop={(event) => {
                  event.preventDefault();
                  setOver(null);
                  if (canEdit) move(Number(event.dataTransfer.getData("text/creator")), stage);
                }}
                className={clsx("content-start gap-2 rounded-lg p-2 transition-colors md:grid md:min-h-72", over === stage ? "bg-accent-soft" : "bg-sunken/60", stage === mobileStage ? "grid" : "hidden")}
              >
                <h2 className="flex items-center justify-between px-1 pt-0.5 text-sm font-medium max-md:hidden">
                  {t(`outreach.stages.${stage}`)} <span className="tnum text-xs font-normal text-ink-muted">{column.length}</span>
                </h2>
                {column.map((item) => (
                  <Card key={item.id} item={item} currency={currency} stages={canEdit ? data.stages : null} onOpen={() => open(item.id)} onMove={(next) => move(item.id, next)} />
                ))}
                {!column.length && <p className="px-1 py-6 text-center text-xs text-ink-muted">{canEdit ? t("outreach.emptyColumn") : "–"}</p>}
              </section>
            );
          })}
        </div>
      )}
      {table && <BulkBar onExport={() => openExport(selected)} bulk={bulk} reasons={reasonsForAll(selection.ids)} onClear={selection.clear} />}
      {opened && <ConversationDialog key={opened} creatorId={opened} onClose={() => open(null)} />}
      {booking && <BookDialog creator={booking} suggested={booking.quote?.currency === currency ? booking.quote.price : null} onClose={() => setBooking(null)} />}
    </>
  );
}
