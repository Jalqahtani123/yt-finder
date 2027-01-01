import clsx from "clsx";
import { useEffect, useRef, useState, type PointerEvent, type ReactNode } from "react";
import { t } from "../lib/i18n";
import { Score } from "./CreatorCard";
import { Modal } from "./Dialog";
import { Button, Kbd, Switch, Textarea } from "./ui";

/* The pieces every review queue shares, whatever is being reviewed. */

export interface Rejection {
  action: "reject" | "ban";
  reason: string;
  note: string;
}

export function RejectModal({ name, reasons, onClose, onSubmit }: { name: string; reasons: { code: string; label: string }[]; onClose: () => void; onSubmit: (rejection: Rejection) => void }) {
  const [reason, setReason] = useState("");
  const [note, setNote] = useState("");
  const [ban, setBan] = useState(false);
  const ready = reason && (reason !== "CUSTOM_NOTE" || note.trim());
  return (
    <Modal
      open
      onClose={onClose}
      title={t("queue.rejectModal.title", { name: name })}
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
        className="grid gap-(--card-gap)"
        onSubmit={(event) => {
          event.preventDefault();
          if (ready) onSubmit({ action: ban ? "ban" : "reject", reason, note });
        }}
        onKeyDown={(event) => {
          const choice = reasons[Number(event.key) - 1]?.code;
          if (choice && !(event.target instanceof HTMLTextAreaElement)) setReason(choice);
          if (event.key === "Enter" && !(event.target instanceof HTMLTextAreaElement)) {
            event.preventDefault();
            event.currentTarget.requestSubmit();
          }
        }}
      >
        <div role="radiogroup" aria-label={t("queue.rejectModal.title", { name: name })} className="grid gap-1.5 sm:grid-cols-2">
          {reasons.map(({ code, label }, index) => (
            <button
              key={code}
              type="button"
              role="radio"
              autoFocus={index === 0}
              aria-checked={reason === code}
              onClick={() => setReason(code)}
              className={clsx("flex h-10 items-center gap-2.5 rounded-md border px-3 text-start text-base transition-colors", reason === code ? "border-ink bg-sunken font-medium" : "border-line hover:border-line-strong")}
            >
              <Kbd>{index + 1}</Kbd>
              {label}
            </button>
          ))}
        </div>
        <label className="grid gap-1.5 text-sm font-medium">
          <span>
            {t("queue.rejectModal.note")} {reason !== "CUSTOM_NOTE" && <span className="font-normal text-ink-muted">({t("common.optional")})</span>}
          </span>
          <Textarea rows={2} maxLength={500} value={note} placeholder={t("queue.rejectModal.notePlaceholder")} onChange={(event) => setNote(event.target.value)} className="font-normal" />
        </label>
        <div className="flex items-start gap-3">
          <Switch checked={ban} onChange={setBan} label={t("queue.rejectModal.ban")} />
          <div className="text-sm">
            <div className="font-medium">{t("queue.rejectModal.ban")}</div>
            <div className="text-ink-secondary">{t("queue.rejectModal.banHelp")}</div>
          </div>
        </div>
      </form>
    </Modal>
  );
}

/** Touch only: drag right to approve, left to reject. Vertical scrolling is left alone. */
export function Swipe({ enabled, onRight, onLeft, children }: { enabled: boolean; onRight: () => void; onLeft: () => void; children: ReactNode }) {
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
        <div className={clsx("absolute inset-x-0 top-16 z-10 flex px-6 text-xl font-semibold", dx > 0 ? "justify-start text-positive" : "justify-end text-danger")} aria-hidden>
          <span className={clsx("rounded-md border-2 border-current bg-elevated px-3 py-1 transition-opacity", Math.abs(dx) < 110 && "opacity-50")}>{t(dx > 0 ? "queue.approve" : "queue.reject")}</span>
        </div>
      )}
      <div style={dx ? { transform: `translateX(${dx}px) rotate(${dx / 60}deg)` } : { transition: "transform 0.2s" }}>{children}</div>
    </div>
  );
}

export interface RailItem {
  id: number;
  title: string;
  note: string;
  score: number;
  icon: ReactNode;
}

export function Rail({ items, current, onPick }: { items: RailItem[]; current?: number; onPick: (id: number) => void }) {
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
            className={clsx("flex w-full items-center gap-3 px-3 py-2.5 text-start transition-colors", item.id === current ? "bg-sunken" : "hover:bg-sunken/60")}
          >
            {item.icon}
            <span className="min-w-0 flex-1">
              <span className="block truncate text-base font-medium">{item.title}</span>
              <span className="block truncate text-xs text-ink-secondary">{item.note}</span>
            </span>
            <Score value={item.score} />
          </button>
        </li>
      ))}
    </ul>
  );
}
