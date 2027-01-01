import { useInfiniteQuery } from "@tanstack/react-query";
import clsx from "clsx";
import { ArrowDownWideNarrow, ArrowUpNarrowWide, ChevronRight } from "lucide-react";
import { useState } from "react";
import { api } from "../lib/api";
import { ago, dateTime } from "../lib/format";
import { t } from "../lib/i18n";
import { headline } from "../lib/timeline";
import type { TimelineEvent } from "../lib/types";
import { LoadError } from "./Empty";
import { Badge, Button, Skeleton, type Tone } from "./ui";

const KINDS = ["", "decisions", "browser", "outreach", "notes", "checks"] as const;
const DOT: Record<Tone, string> = { neutral: "bg-ink-muted", accent: "bg-accent", positive: "bg-positive", warning: "bg-warning", danger: "bg-danger", info: "bg-info" };

interface Page {
  items: TimelineEvent[];
  next_cursor: string | null;
}

function Row({ event, last }: { event: TimelineEvent; last: boolean }) {
  const [open, setOpen] = useState(false);
  const { text, tone } = headline(event);
  const taken = event.values.taken_back === true;
  const line = (
    <span className={clsx("min-w-0 flex-1 break-words", taken && "text-ink-secondary line-through")}>{text}</span>
  );
  return (
    <li className="relative ps-6 pb-4 last:pb-0">
      {!last && <span aria-hidden className="absolute start-[5.5px] top-4 -bottom-1 w-px bg-line" />}
      <span aria-hidden className={clsx("absolute start-0 top-1 size-3 rounded-full ring-2 ring-surface", DOT[tone])} />
      <div className="flex items-start gap-2 text-base leading-5">
        {event.detail ? (
          <button type="button" aria-expanded={open} onClick={() => setOpen(!open)} className="group tap flex min-w-0 flex-1 items-start gap-1 rounded text-start hover:text-accent">
            {line}
            <ChevronRight aria-hidden className={clsx("mt-0.5 size-4 shrink-0 text-ink-muted transition-transform duration-(--dur-fast) rtl:-scale-x-100", open && "rotate-90")} />
          </button>
        ) : (
          line
        )}
        {taken && <Badge>{t("queue.timeline.undone")}</Badge>}
      </div>
      <time dateTime={event.at} title={event.at} className="text-xs text-ink-muted tnum">
        {event.actor ? t("queue.timeline.by", { actor: event.actor, when: ago(event.at) }) : ago(event.at)}
        <span className="sr-only"> ({dateTime(event.at)})</span>
      </time>
      {open && <p className="rise mt-1 border-s-2 border-line-strong ps-3 text-sm break-words whitespace-pre-wrap text-ink-secondary">{event.detail}</p>}
    </li>
  );
}

/** Everything on record about one lead, in order. */
export function ActivityTimeline({ path, id }: { path: "creators" | "entities"; id: number }) {
  const [kind, setKind] = useState<(typeof KINDS)[number]>("");
  const [oldest, setOldest] = useState(false);
  const { data, error, refetch, hasNextPage, fetchNextPage, isFetchingNextPage } = useInfiniteQuery({
    queryKey: [path, "timeline", id, kind, oldest],
    queryFn: ({ pageParam }) => api.get<Page>(`/${path}/${id}/timeline?kind=${kind}&oldest=${oldest}&cursor=${encodeURIComponent(pageParam)}`),
    initialPageParam: "",
    getNextPageParam: (page) => page.next_cursor ?? undefined,
  });
  const events = data?.pages.flatMap((page) => page.items);
  return (
    <section data-part="timeline" aria-label={t("queue.timeline.title")} className="p-(--card-p)">
      <div className="flex items-center justify-between gap-3">
        <h3 className="text-sm font-semibold">{t("queue.timeline.title")}</h3>
        <Button variant="ghost" size="sm" className="-me-2" icon={oldest ? <ArrowUpNarrowWide className="size-4" /> : <ArrowDownWideNarrow className="size-4" />} onClick={() => setOldest(!oldest)}>
          {t(oldest ? "queue.timeline.oldest" : "queue.timeline.newest")}
        </Button>
      </div>
      <div role="group" aria-label={t("queue.timeline.show")} className="mt-2 mb-4 flex flex-wrap gap-1.5">
        {KINDS.map((id) => (
          <button
            key={id}
            type="button"
            aria-pressed={kind === id}
            onClick={() => setKind(id)}
            className={clsx("press h-7 rounded-full border px-2.5 text-sm max-md:h-11 max-md:px-3.5", kind === id ? "border-accent bg-accent-soft font-medium text-accent" : "border-line text-ink-secondary hover:border-line-strong hover:text-ink")}
          >
            {t(`queue.timeline.${id || "all"}`)}
          </button>
        ))}
      </div>
      {error && !events ? (
        <LoadError error={error} retry={() => void refetch()} />
      ) : !events ? (
        <div className="grid gap-3">
          <Skeleton className="h-8" />
          <Skeleton className="h-8" />
        </div>
      ) : events.length ? (
        <ol>
          {events.map((event, index) => (
            <Row key={event.id} event={event} last={index === events.length - 1} />
          ))}
        </ol>
      ) : (
        <p className="text-sm text-ink-secondary">{t("queue.timeline.empty")}</p>
      )}
      {hasNextPage && (
        <Button size="sm" className="mt-4" busy={isFetchingNextPage} onClick={() => void fetchNextPage()}>
          {t("queue.timeline.more")}
        </Button>
      )}
    </section>
  );
}
