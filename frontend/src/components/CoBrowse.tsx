import clsx from "clsx";
import { Send, X } from "lucide-react";
import { useState, type FormEvent, type ReactNode } from "react";
import { api } from "../lib/api";
import { t } from "../lib/i18n";
import { toast, toastError } from "../lib/toast";
import type { AiCursor as Cursor, BrowserStep, PagePoint } from "../lib/types";
import { Button, Input } from "./ui";

/** The size of the page the browser streams. Every position on it is in these pixels. */
export const VIEW = { width: 1280, height: 800 };
export interface Spot {
  x: number;
  y: number;
}
const MAX_POINTS = 3;
const at = ({ x, y }: Spot) => ({ left: `${(100 * x) / VIEW.width}%`, top: `${(100 * y) / VIEW.height}%` });

const Arrow = ({ color }: { color: string }) => (
  <svg viewBox="0 0 24 24" className="absolute -top-0.5 -left-0.5 size-6 drop-shadow-md max-sm:size-5" aria-hidden>
    <path d="M3 2.5 20 10.2l-7.3 2.3L9.6 20z" fill={color} stroke="#fff" strokeWidth="1.8" strokeLinejoin="round" />
  </svg>
);

/** A label beside a cursor. It changes sides near the edges so it always stays on the page. */
function Pill({ x, y, color, children }: Spot & { color: string; children: ReactNode }) {
  return (
    <span
      className={clsx(
        "absolute flex w-max max-w-56 items-center gap-1.5 rounded-full border-2 bg-raised px-2 py-0.5 text-xs font-medium text-ink shadow-pop max-sm:max-w-40 max-sm:text-[11px]",
        x > VIEW.width * 0.66 ? "right-1" : "left-4",
        y > VIEW.height * 0.88 ? "bottom-1" : "top-4",
      )}
      style={{ borderColor: color }}
    >
      {children}
    </span>
  );
}

export function Highlight({ box, tone = "ai", label }: { box: NonNullable<BrowserStep["box"]>; tone?: "ai" | "you"; label?: number }) {
  const left = Math.max(0, box.x - 4);
  const top = Math.max(0, box.y - 4);
  const width = Math.min(VIEW.width, box.x + box.w + 4) - left;
  const height = Math.min(VIEW.height, box.y + box.h + 4) - top;
  if (width <= 0 || height <= 0) return null;
  return (
    <span
      data-highlight={tone}
      className={clsx("rise pointer-events-none absolute rounded border-2", tone === "ai" ? "border-(--series-2) bg-(--series-2)/15" : "border-dashed border-(--series-1) bg-(--series-1)/10")}
      style={{ ...at({ x: left, y: top }), width: `${(100 * width) / VIEW.width}%`, height: `${(100 * height) / VIEW.height}%` }}
    >
      {label !== undefined && <span className="absolute -top-2.5 -left-2.5 grid size-5 place-items-center rounded-full bg-accent text-[11px] font-semibold text-surface">{label}</span>}
    </span>
  );
}

export function AiCursor({ cursor, paused }: { cursor: Cursor; paused?: boolean }) {
  const busy = !paused && cursor.action !== "listening";
  const action = paused ? "paused" : cursor.action === "extracting" && !cursor.detail ? "extractingPage" : cursor.action;
  return (
    <span data-cursor="ai" className="pointer-events-none absolute z-10 transition-[left,top] duration-[450ms] ease-out" style={at(cursor)}>
      {cursor.press && <span key={cursor.seq} className="ripple absolute -top-5 -left-5 size-10 rounded-full border-2 border-(--series-2) bg-(--series-2)/25" />}
      <Arrow color="var(--series-2)" />
      <Pill {...cursor} color="var(--series-2)">
        <span className={clsx("size-1.5 shrink-0 rounded-full bg-(--series-2)", busy && "animate-pulse")} />
        <span className="truncate">{t(`browser.acts.${action}`, { detail: cursor.detail ?? "" }).trim()}</span>
      </Pill>
    </span>
  );
}

export const YourCursor = ({ x, y, resting }: Spot & { resting?: boolean }) => (
  <span data-cursor="you" className={clsx("pointer-events-none absolute z-20", resting && "opacity-60")} style={at({ x, y })}>
    <Arrow color="var(--series-1)" />
    <Pill x={x} y={y} color="var(--series-1)">
      {t("browser.you")}
    </Pill>
  </span>
);

/** What a person has pointed at, and the request they are writing about it. */
export function usePointing(sessionId: number, url: string) {
  const [picked, setPicked] = useState<{ url: string; points: PagePoint[] }>({ url, points: [] });
  const [rest, setRest] = useState<Spot>();
  const points = picked.url === url ? picked.points : []; // spots belong to the page they were on
  const look = (spot: Spot) => api.post<PagePoint | null>(`/browser/sessions/${sessionId}/points`, { x: spot.x, y: spot.y });
  return {
    points,
    rest,
    setRest,
    look,
    clear: () => setPicked({ url, points: [] }),
    remove: (id: number) => setPicked({ url, points: points.filter((point) => point.id !== id) }),
    add: async (spot: Spot) => {
      try {
        const point = await look(spot);
        if (!point) return toast(t("browser.ask.nothing"), "info");
        setPicked((before) => ({ url, points: [...(before.url === url ? before.points : []), point].slice(-MAX_POINTS) }));
      } catch (error) {
        toastError(error);
      }
    },
  };
}

const REFERS = /\b(this|that|these|those|here|there|it)\b/i;

export function AskBox({ sessionId, pointing, blocked }: { sessionId: number; pointing: ReturnType<typeof usePointing>; blocked: boolean }) {
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const { points, rest } = pointing;
  const ask = async (words: string) => {
    if (!words.trim() || busy) return;
    setBusy(true);
    try {
      let spots = points;
      if (!spots.length && rest && REFERS.test(words)) {
        const hovered = await pointing.look(rest); // "click that", with the pointer left resting on it
        if (hovered) spots = [hovered];
      }
      await api.post(`/browser/sessions/${sessionId}/ask`, { text: words.trim(), points: spots.map((point) => point.id) });
      setText("");
      pointing.clear();
      pointing.setRest(undefined);
    } catch (error) {
      toastError(error);
    } finally {
      setBusy(false);
    }
  };
  const quick = points.at(-1)?.editable ? (["fill"] as const) : (["click", "email", "read"] as const);
  return (
    <form
      className="grid gap-2 border-t border-line p-3 max-lg:order-first"
      onSubmit={(event: FormEvent) => {
        event.preventDefault();
        void ask(text);
      }}
    >
      {!!points.length && (
        <>
          <ul className="flex flex-wrap gap-1.5">
            {points.map((point, index) => (
              <li key={point.id} className="flex max-w-full items-center gap-1.5 rounded-full bg-accent-soft py-0.5 pr-1 pl-1 text-xs">
                <span className="grid size-4 shrink-0 place-items-center rounded-full bg-accent text-[10px] font-semibold text-surface">{index + 1}</span>
                <span className="truncate">{point.name}</span>
                <button type="button" className="grid size-5 shrink-0 place-items-center rounded-full hover:bg-sunken" aria-label={t("browser.ask.remove", { name: point.name })} onClick={() => pointing.remove(point.id)}>
                  <X className="size-3" />
                </button>
              </li>
            ))}
          </ul>
          <div className="flex flex-wrap gap-1.5">
            {quick.map((id) => (
              <Button key={id} size="sm" disabled={busy || blocked} onClick={() => void ask(t(`browser.ask.${id}`))}>
                {t(`browser.ask.${id}`)}
              </Button>
            ))}
          </div>
        </>
      )}
      <div className="flex gap-2">
        <Input
          id="ask-ai"
          value={text}
          maxLength={1000}
          disabled={blocked}
          autoComplete="off"
          aria-label={t("browser.ask.label")}
          placeholder={t(blocked ? "browser.ask.hands" : points.length ? "browser.ask.pointed" : "browser.ask.placeholder")}
          onChange={(event) => setText(event.target.value)}
        />
        <Button type="submit" variant="primary" busy={busy} disabled={blocked || !text.trim()} icon={<Send className="size-4" />}>
          {t("browser.ask.send")}
        </Button>
      </div>
    </form>
  );
}
