import { useQuery, useQueryClient } from "@tanstack/react-query";
import clsx from "clsx";
import { Files } from "lucide-react";
import { useState } from "react";
import { api } from "../lib/api";
import { ago, compact, region, whole } from "../lib/format";
import { t, tCode } from "../lib/i18n";
import { idOf, pathOf } from "../lib/lead";
import { useCan } from "../lib/session";
import { toast, toastError } from "../lib/toast";
import type { DuplicatePair, DuplicateSide, EntityKind } from "../lib/types";
import { useUndoable } from "../lib/undo";
import { Modal } from "./Dialog";
import { Badge, Button } from "./ui";

interface Pairs {
  pairs: DuplicatePair[];
  total: number;
}
const TOUCHED = ["duplicates", "creators", "entities", "notes", "outreach", "promos", "dashboard", "learning", "badges", "tags", "search"];
const WRITTEN = ["contacted", "replied", "booked", "declined"];
const useDuplicates = (query: string, enabled = true) => useQuery({ queryKey: ["duplicates", query], queryFn: () => api.get<Pairs>(`/duplicates?${query}`), enabled, staleTime: 30_000 });

/** What is compared, in this order. A group without a choice belongs to both and is kept from both. */
const ROWS: { key: string; fixed?: true; read: (side: DuplicateSide) => string }[] = [
  { key: "title", read: (side) => side.title },
  { key: "source", read: (side) => [side.platform, side.handle, side.url.replace(/^https?:\/\/(www\.)?/, "")].filter(Boolean).join(" · ") },
  { key: "email", read: (side) => side.email },
  { key: "phone", read: (side) => side.phone ?? "" },
  { key: "discord", read: (side) => side.discord },
  { key: "instagram", read: (side) => side.instagram ?? "" },
  { key: "twitter", read: (side) => side.twitter ?? "" },
  { key: "country", read: (side) => (side.entity_type === "creator" ? region(side.country) : "") },
  { key: "place", read: (side) => (side.entity_type === "creator" ? "" : [side.city, region(side.country)].filter(Boolean).join(", ")) },
  { key: "metrics", read: (side) => (side.subscribers === undefined ? "" : t("duplicates.metrics", { subscribers: compact(side.subscribers), views: compact(side.avg_views ?? 0) })) },
  { key: "details", read: (side) => (side.details === undefined ? "" : t("duplicates.detailCount", { count: side.details })) },
  { key: "score", read: (side) => String(side.ai_score) },
  { key: "status", read: (side) => [tCode("queue.tabs", side.status), side.status === "approved" && side.stage && side.stage !== "approved" && tCode("outreach.stages", side.stage)].filter(Boolean).join(", ") },
  { key: "notes", fixed: true, read: (side) => whole(side.notes) },
  { key: "messages", fixed: true, read: (side) => whole(side.messages) },
  { key: "promos", fixed: true, read: (side) => whole(side.promos) },
];

/** Two leads side by side. What differs is marked and can be chosen, and nothing happens before a button is pressed. */
export function DuplicateCompareModal({ pair, onClose, onDone }: { pair: DuplicatePair; onClose: () => void; onDone?: (ref: string) => void }) {
  const client = useQueryClient();
  const undoable = useUndoable(...TOUCHED);
  const canReview = useCan("REVIEWER");
  const { first, second } = pair;
  const [picks, setPicks] = useState(pair.picks);
  const [busy, setBusy] = useState(false);
  const written = [first, second].some((side) => WRITTEN.includes(side.stage) && side.status === "approved");
  const body = { kind: pair.kind, first_id: first.id, second_id: second.id };
  const resolve = <T,>(action: string, more: object = {}) => api.post<T>("/duplicates/resolve", { ...body, action, ...more });

  const merge = async () => {
    setBusy(true);
    try {
      const { ref } = await resolve<{ ref: string }>("merge", { picks: Object.fromEntries(Object.entries(picks).filter(([name]) => name !== "keep")) });
      toast(t("duplicates.merged", { name: (picks.title === first.id ? first : second).title }));
      onClose();
      onDone?.(ref);
    } catch (error) {
      toastError(error);
      setBusy(false);
    }
    TOUCHED.forEach((key) => void client.invalidateQueries({ queryKey: [key] }));
  };
  const keepBoth = () => {
    onClose();
    void undoable({ run: () => resolve("keep_both"), undo: () => resolve("reopen"), message: t("duplicates.kept") });
  };
  const skip = () => {
    onClose();
    let event = 0;
    void undoable({
      run: () => resolve<{ event_id: number }>("skip_new").then((answer) => (event = answer.event_id)),
      undo: () => api.post(`/feedback/${event}/undo?kind=${pair.kind}`),
      message: t("duplicates.skipped", { name: second.title }),
    });
  };
  const sides = [first, second] as const;
  return (
    <Modal
      open
      wide
      onClose={onClose}
      title={t("duplicates.title")}
      footer={
        canReview && (
          <>
            {second.status === "pending" && <Button onClick={skip} disabled={busy}>{t("duplicates.skipNew")}</Button>}
            <Button onClick={keepBoth} disabled={busy}>{t("duplicates.keepBoth")}</Button>
            <Button variant="primary" busy={busy} onClick={() => void merge()}>{t("duplicates.merge")}</Button>
          </>
        )
      }
    >
      <p className="flex flex-wrap items-center gap-2 text-sm">
        <Badge tone="warning">{t(`duplicates.levels.${pair.level}`)}</Badge>
        {pair.reasons.map((reason) => t(`duplicates.reasons.${reason}`)).join(" · ")}
      </p>
      {canReview && <p className="mt-2 text-sm text-ink-secondary">{t("duplicates.choose")}</p>}
      <div data-part="compare" className="mt-4 grid grid-cols-2 gap-x-2 md:grid-cols-[6.5rem_minmax(0,1fr)_minmax(0,1fr)]">
        <span className="max-md:hidden" />
        {sides.map((side, index) => (
          <p key={side.id} className="px-2.5 pb-1.5 text-sm">
            <span className="block font-medium">{t(index ? "duplicates.newer" : "duplicates.older")}</span>
            <span className="text-ink-secondary">{ago(side.found_at)}</span>
          </p>
        ))}
        {ROWS.map(({ key, fixed, read }) => {
          const values = sides.map(read);
          if (values.every((value) => !value || (fixed && value === "0"))) return null;
          const differ = values[0] !== values[1];
          const choosable = canReview && !fixed && differ && values.every(Boolean) && !(key === "status" && written);
          return (
            <div key={key} role={choosable ? "radiogroup" : "group"} aria-label={tCode("duplicates.fields", key)} className="col-span-full grid grid-cols-subgrid gap-y-0.5 border-t border-line py-1.5 text-sm">
              <span className="text-ink-secondary max-md:col-span-full max-md:px-2.5 md:self-center">{tCode("duplicates.fields", key)}</span>
              {sides.map((side, index) => {
                const look = clsx("flex min-h-8 items-center gap-2 rounded-md px-2.5 py-1 [overflow-wrap:anywhere]", differ && !fixed && "bg-warning-soft", choosable && "cursor-pointer max-md:min-h-11");
                return choosable ? (
                  <label key={side.id} className={clsx(look, picks[key] === side.id && "font-medium ring-1 ring-line-strong ring-inset")}>
                    <input type="radio" name={`pick-${key}`} className="size-4 shrink-0" checked={picks[key] === side.id} onChange={() => setPicks({ ...picks, [key]: side.id })} />
                    {values[index]}
                  </label>
                ) : (
                  <span key={side.id} className={clsx(look, fixed && "tnum")}>
                    {values[index] || "–"}
                  </span>
                );
              })}
            </div>
          );
        })}
      </div>
      <p className="mt-4 text-sm text-ink-secondary">
        {t("duplicates.bothKept")} {written && t("duplicates.written")} {canReview && t("duplicates.final")}
      </p>
    </Modal>
  );
}

const Banner = ({ text, sub, onOpen }: { text: string; sub: string; onOpen: () => void }) => (
  <div data-part="duplicate" className="flex items-center gap-3 border-b border-line bg-warning-soft row text-sm">
    <Files className="size-4 shrink-0 text-warning" aria-hidden />
    <p className="min-w-0 flex-1">
      <span className="block font-medium">{text}</span>
      <span className="[overflow-wrap:anywhere]">{sub}</span>
    </p>
    <Button size="sm" onClick={onOpen}>
      {t("duplicates.compare")}
    </Button>
  </div>
);

/** Says calmly that this lead may be here already. Shown in its card and its details. */
export function DuplicateBanner({ lead, onDone }: { lead: string; onDone?: (ref: string) => void }) {
  const id = Number(idOf(lead));
  const { data } = useDuplicates(`${pathOf(lead) === "creators" ? "creator_id" : "entity_id"}=${id}`);
  const [open, setOpen] = useState<DuplicatePair | null>(null);
  const pair = data?.pairs[0];
  const other = pair && (pair.first.id === id ? pair.second : pair.first);
  return (
    <>
      {pair && other && (
        <Banner
          text={data.total > 1 ? t("duplicates.bannerMany", { count: data.total }) : t("duplicates.banner")}
          sub={[other.title, tCode("queue.tabs", other.status), t(`duplicates.reasons.${pair.reasons[0]}`)].join(" · ")}
          onOpen={() => setOpen(pair)}
        />
      )}
      {open && <DuplicateCompareModal pair={open} onClose={() => setOpen(null)} onDone={onDone} />}
    </>
  );
}

/** All pairs that still need somebody, behind one small button. */
export function DuplicatePill({ query, type, text }: { query: string; type?: EntityKind; text?: (count: number) => string }) {
  const { data } = useDuplicates(`${query}&limit=50`);
  const [listed, setListed] = useState(false);
  const [open, setOpen] = useState<DuplicatePair | null>(null);
  const pairs = (data?.pairs ?? []).filter((pair) => !type || pair.first.entity_type === type);
  const count = pairs.length === data?.pairs.length ? data.total : pairs.length;
  if (listed && data && !count) setListed(false); // or the list would come back by itself with the next pair
  return (
    <>
      {count > 0 && (
        <button type="button" onClick={() => setListed(true)} className="press inline-flex min-h-7 items-center gap-1.5 rounded-full border border-line bg-warning-soft px-3 text-sm hover:border-line-strong max-md:min-h-11">
          <Files className="size-3.5 text-warning" aria-hidden />
          {text ? text(count) : count === 1 ? t("duplicates.one") : t("duplicates.many", { count: whole(count) })}
        </button>
      )}
      {listed && count > 0 && (
        <Modal open wide onClose={() => setListed(false)} title={t("duplicates.list")}>
          <p className="mb-2 text-sm text-ink-secondary">{t("duplicates.listHelp")}</p>
          <ul className="divide-y divide-line">
            {pairs.map((pair) => (
              <li key={`${pair.kind}-${pair.first.id}-${pair.second.id}`} className="flex items-center gap-3 py-2.5">
                <span className="min-w-0 flex-1">
                  <span className="block font-medium break-words">{pair.first.title === pair.second.title ? pair.second.title : `${pair.second.title} / ${pair.first.title}`}</span>
                  <span className="text-sm text-ink-secondary">{pair.reasons.map((reason) => t(`duplicates.reasons.${reason}`)).join(" · ")}</span>
                </span>
                <Badge tone={pair.level === "exact" ? "warning" : "neutral"}>{t(`duplicates.levels.${pair.level}`)}</Badge>
                <Button size="sm" onClick={() => setOpen(pair)}>
                  {t("duplicates.compare")}
                </Button>
              </li>
            ))}
          </ul>
        </Modal>
      )}
      {open && <DuplicateCompareModal pair={open} onClose={() => setOpen(null)} />}
    </>
  );
}
