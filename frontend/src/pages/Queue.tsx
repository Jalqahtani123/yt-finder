import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import clsx from "clsx";
import { AppWindow, ArrowLeft, Check, ExternalLink, SkipForward, Star, Undo2, X } from "lucide-react";
import { useCallback, useEffect, useRef, useState, type PointerEvent, type ReactNode } from "react";
import { useNavigate, useSearchParams } from "react-router";
import { CreatorCard, Score } from "../components/CreatorCard";
import { PageHeader } from "../components/Shell";
import { Avatar, Button, Empty, Input, Kbd, LoadError, Modal, PageSkeleton, Select, Switch, Tabs, Textarea } from "../components/ui";
import { api } from "../lib/api";
import { compact, languageName } from "../lib/format";
import { t, type MessageKey } from "../lib/i18n";
import { useCan } from "../lib/session";
import { toast, toastError } from "../lib/toast";
import type { Creator } from "../lib/types";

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

function RejectModal({ creator, onClose, onSubmit }: { creator: Creator; onClose: () => void; onSubmit: (d: Omit<Decision, "creator">) => void }) {
  const [reason, setReason] = useState("");
  const [note, setNote] = useState("");
  const [ban, setBan] = useState(false);
  const ready = reason && (reason !== "CUSTOM_NOTE" || note.trim());
  return (
    <Modal
      open
      onClose={onClose}
      title={t("queue.rejectModal.title", { name: creator.title })}
      footer={
        <>
          <Button onClick={onClose}>{t("common.cancel")}</Button>
          <Button type="submit" form="reject" variant="danger" disabled={!ready}>
            {t(ban ? "queue.rejectModal.submitBan" : "queue.rejectModal.submit")}
          </Button>
        </>
      }
    >
      <form
        id="reject"
        className="grid gap-4"
        onSubmit={(event) => {
          event.preventDefault();
          if (ready) onSubmit({ action: ban ? "ban" : "reject", reason, note });
        }}
        onKeyDown={(event) => {
          const choice = REASONS[Number(event.key) - 1];
          if (choice && !(event.target instanceof HTMLTextAreaElement)) setReason(choice);
          if (event.key === "Enter" && !(event.target instanceof HTMLTextAreaElement)) {
            event.preventDefault();
            event.currentTarget.requestSubmit();
          }
        }}
      >
        <div role="radiogroup" aria-label={t("queue.rejectModal.title", { name: creator.title })} className="grid gap-1.5 sm:grid-cols-2">
          {REASONS.map((code, index) => (
            <button
              key={code}
              type="button"
              role="radio"
              autoFocus={index === 0}
              aria-checked={reason === code}
              onClick={() => setReason(code)}
              className={clsx("flex h-10 items-center gap-2.5 rounded-md border px-3 text-left text-sm transition-colors", reason === code ? "border-ink bg-sunken font-medium" : "border-line hover:border-line-strong")}
            >
              <Kbd>{index + 1}</Kbd>
              {t(`queue.reasons.${code}`)}
            </button>
          ))}
        </div>
        <label className="grid gap-1.5 text-[13px] font-medium">
          <span>
            {t("queue.rejectModal.note")} {reason !== "CUSTOM_NOTE" && <span className="font-normal text-faint">({t("common.optional")})</span>}
          </span>
          <Textarea rows={2} maxLength={500} value={note} placeholder={t("queue.rejectModal.notePlaceholder")} onChange={(event) => setNote(event.target.value)} className="font-normal" />
        </label>
        <div className="flex items-start gap-3">
          <Switch checked={ban} onChange={setBan} label={t("queue.rejectModal.ban")} />
          <div className="text-[13px]">
            <div className="font-medium">{t("queue.rejectModal.ban")}</div>
            <div className="text-muted">{t("queue.rejectModal.banHelp")}</div>
          </div>
        </div>
      </form>
    </Modal>
  );
}

/** Touch only: drag right to approve, left to reject. Vertical scrolling is left alone. */
function Swipe({ enabled, onRight, onLeft, children }: { enabled: boolean; onRight: () => void; onLeft: () => void; children: ReactNode }) {
  const start = useRef<{ x: number; y: number } | null>(null);
  const [dx, setDx] = useState(0);
  const end = () => {
    if (dx > 110) onRight();
    else if (dx < -110) onLeft();
    start.current = null;
    setDx(0);
  };
  const move = (event: PointerEvent) => {
    if (!start.current) return;
    const x = event.clientX - start.current.x;
    if (Math.abs(event.clientY - start.current.y) > Math.abs(x) && Math.abs(dx) < 12) return;
    setDx(x);
  };
  return (
    <div
      className="relative"
      style={{ touchAction: "pan-y" }}
      onPointerDown={(event) => {
        if (enabled && event.pointerType === "touch") start.current = { x: event.clientX, y: event.clientY };
      }}
      onPointerMove={move}
      onPointerUp={end}
      onPointerCancel={() => {
        start.current = null;
        setDx(0);
      }}
    >
      {Math.abs(dx) > 24 && (
        <div className={clsx("absolute inset-x-0 top-16 z-10 flex px-6 text-lg font-semibold", dx > 0 ? "justify-start text-good" : "justify-end text-bad")} aria-hidden>
          <span className={clsx("rounded-md border-2 border-current bg-raised px-3 py-1 transition-opacity", Math.abs(dx) < 110 && "opacity-50")}>{t(dx > 0 ? "queue.approve" : "queue.reject")}</span>
        </div>
      )}
      <div style={dx ? { transform: `translateX(${dx}px) rotate(${dx / 60}deg)` } : { transition: "transform 0.2s" }}>{children}</div>
    </div>
  );
}

function Rail({ items, current, onPick }: { items: Creator[]; current?: number; onPick: (id: number) => void }) {
  const active = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    void active.current?.scrollIntoView({ block: "nearest" });
  }, [current]);
  return (
    <ul className="scroll-slim divide-y divide-line overflow-y-auto rounded-lg border border-line bg-surface lg:sticky lg:top-18 lg:max-h-[calc(100dvh-6rem)]">
      {items.map((item) => (
        <li key={item.id}>
          <button
            ref={item.id === current ? active : undefined}
            type="button"
            aria-current={item.id === current}
            onClick={() => onPick(item.id)}
            className={clsx("flex w-full items-center gap-3 px-3 py-2.5 text-left transition-colors", item.id === current ? "bg-sunken" : "hover:bg-sunken/60")}
          >
            <Avatar name={item.title} src={item.avatar_url} size={32} />
            <span className="min-w-0 flex-1">
              <span className="block truncate text-sm font-medium">{item.title}</span>
              <span className="block truncate text-xs text-muted">
                {compact(item.subscribers)}, {languageName(item.spoken_language) || t("common.unknown")}
              </span>
            </span>
            <Score value={item.ai_score} />
          </button>
        </li>
      ))}
    </ul>
  );
}

export default function Queue() {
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
      <span className="ml-auto flex gap-1">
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
            items={items}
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
            items={STATUSES.map((id) => ({ id, label: t(`queue.tabs.${id}`), count: list.data?.counts[id] ?? 0 }))}
          />
        </div>
      )}
      {body()}
      {status === "pending" && !direct && canReview && !!items.length && <p className="mt-3 text-center text-xs text-faint max-lg:hidden">{t("queue.shortcuts")}</p>}
      {rejecting && (
        <RejectModal
          creator={rejecting}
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
