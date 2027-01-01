import { useQuery } from "@tanstack/react-query";
import clsx from "clsx";
import { Clock, Columns3, Download, MailWarning, Table2 } from "lucide-react";
import { useState } from "react";
import { Link, useSearchParams } from "react-router";
import { Empty, LoadError } from "../../components/Empty";
import { Avatar, Badge, buttonClass, IconButton, Input, LinkButton, PageSkeleton, Panel, Select } from "../../components/ui";
import { api } from "../../lib/api";
import { ago, compact, money } from "../../lib/format";
import { t } from "../../lib/i18n";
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

function Card({ item, currency, draggable, onOpen }: { item: OutreachItem; currency: string; draggable: boolean; onOpen: () => void }) {
  const [price, time] = [priceText(item, currency), when(item)];
  return (
    <button
      type="button"
      draggable={draggable}
      onDragStart={(event) => event.dataTransfer.setData("text/creator", String(item.id))}
      onClick={onOpen}
      className="rise grid w-full gap-2 rounded-md border border-line bg-surface p-2.5 text-start transition hover:border-line-strong"
    >
      <span className="flex min-w-0 items-center gap-2.5">
        <Avatar name={item.title} src={item.avatar_url} size={28} />
        <span className="min-w-0 flex-1">
          <span className="block truncate text-sm font-medium">{item.title}</span>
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
  );
}

export function Pipeline() {
  const canEdit = useCan("REVIEWER");
  const [params, setParams] = useSearchParams();
  const change = useChange("outreach", "promos");
  const [view, setView] = useState<"board" | "table">("board");
  const [filter, setFilter] = useState("");
  const [over, setOver] = useState<Stage | null>(null);
  const [mobileStage, setMobileStage] = useState<Stage>("approved");
  const [booking, setBooking] = useState<OutreachItem | null>(null);
  const { data, error, refetch } = useQuery({ queryKey: ["outreach", "board"], queryFn: () => api.get<OutreachBoard>("/outreach") });
  const currency = useWorkspace()?.currency ?? "USD";
  if (error && !data) return <LoadError error={error} retry={() => void refetch()} />;
  if (!data) return <PageSkeleton />;
  if (!data.items.length)
    return (
      <Panel>
        <Empty mark="envelope-fold" title={t("outreach.empty")} action={<LinkButton variant="primary" to="/queue">{t("outreach.openQueue")}</LinkButton>}>
          {t("outreach.emptyHelp")}
        </Empty>
      </Panel>
    );

  const text = filter.trim().toLowerCase();
  const items = text ? data.items.filter((item) => `${item.title} ${item.handle}`.toLowerCase().includes(text)) : data.items;
  const open = (id: number) => setParams({ creator: String(id) });
  const opened = Number(params.get("creator")) || null;
  const move = (id: number, stage: Stage) => {
    const item = data.items.find((row) => row.id === id);
    if (!item || item.stage === stage) return;
    if (stage === "booked" && item.price === null && item.platform !== "entity") setBooking(item);
    else change.mutate(() => api.patch(`/outreach/${id}/stage`, { stage }));
  };

  return (
    <>
      <Notice board={data} />
      <div className="flex flex-wrap items-center gap-2">
        <Input type="search" aria-label={t("outreach.search")} placeholder={t("outreach.search")} value={filter} onChange={(e) => setFilter(e.target.value)} className="max-w-64 min-w-40 flex-1" />
        <Select aria-label={t("outreach.stage")} className={clsx("max-w-44 md:hidden", view === "table" && "hidden")} value={mobileStage} onChange={(e) => setMobileStage(e.target.value as Stage)}>
          {data.stages.map((stage) => (
            <option key={stage} value={stage}>
              {t(`outreach.stages.${stage}`)} ({items.filter((item) => item.stage === stage).length})
            </option>
          ))}
        </Select>
        <span className="ms-auto flex items-center gap-1">
          <IconButton label={t(view === "board" ? "outreach.table" : "outreach.board")} onClick={() => setView(view === "board" ? "table" : "board")}>
            {view === "board" ? <Table2 className="size-4" /> : <Columns3 className="size-4" />}
          </IconButton>
          {(["csv", "json"] as const).map((format) => (
            <a key={format} href={`/api/outreach/export?format=${format}`} download aria-label={`${t("outreach.export")} ${format.toUpperCase()}`} className={buttonClass("ghost", "sm")}>
              <Download className="size-3.5" aria-hidden /> {format.toUpperCase()}
            </a>
          ))}
        </span>
      </div>

      {view === "board" ? (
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
                  <Card key={item.id} item={item} currency={currency} draggable={canEdit} onOpen={() => open(item.id)} />
                ))}
                {!column.length && <p className="px-1 py-6 text-center text-xs text-ink-muted">{canEdit ? t("outreach.emptyColumn") : "–"}</p>}
              </section>
            );
          })}
        </div>
      ) : (
        <Panel flush className="overflow-hidden">
          <div className="scroll-slim overflow-x-auto">
            <table className="w-full min-w-2xl text-sm">
              <thead className="text-start text-ink-secondary">
                <tr>
                  {(["creator", "stage", "reply", "price", "lastContact"] as const).map((key) => (
                    <th key={key} className="row font-medium">
                      {t(`outreach.${key}`)}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {items.map((item) => (
                  <tr key={item.id} className="border-t border-line hover:bg-sunken/60">
                    <td className="row">
                      <button type="button" onClick={() => open(item.id)} className="flex items-center gap-2.5 text-start font-medium hover:text-accent">
                        <Avatar name={item.title} src={item.avatar_url} size={24} /> {item.title}
                      </button>
                    </td>
                    <td className="row">{t(`outreach.stages.${item.stage}`)}</td>
                    <td className="row">{item.reply && <Badge tone={REPLY_TONE[item.reply]}>{t(`outreach.replies.${item.reply}`)}</Badge>}</td>
                    <td className="row text-ink-secondary">{priceText(item, currency)}</td>
                    <td className="row text-ink-secondary">{ago(item.last_contact_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Panel>
      )}
      {opened && <ConversationDialog key={opened} creatorId={opened} stages={data.stages} simulated={data.simulated} enabled={data.enabled} currency={currency} onMove={(stage) => move(opened, stage)} onBook={() => setBooking(data.items.find((item) => item.id === opened) ?? null)} onClose={() => setParams({})} />}
      {booking && <BookDialog creator={booking} suggested={booking.quote?.currency === currency ? booking.quote.price : null} onClose={() => setBooking(null)} />}
    </>
  );
}
