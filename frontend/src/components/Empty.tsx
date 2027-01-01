import type { ReactNode } from "react";
import { t } from "../lib/i18n";
import { Button } from "./ui";

/* One quiet line drawing per kind of emptiness. Each has a single accent shape: the thing that would be there. */
const MARKS = {
  "inbox-lines": (
    <>
      <path d="M10 38 17 14h30l7 24v12H10z" />
      <path d="M10 38h13c1 4 4 6 9 6s8-2 9-6h13" />
      <path className="stroke-ink-muted" d="M24 22h16M22 29h20" />
      <circle className="fill-accent stroke-none" cx="32" cy="44" r="2.5" />
    </>
  ),
  "filter-slit": (
    <>
      <path d="M12 14h40L37 32v16l-10 4V32z" />
      <path className="stroke-accent" d="M26 23h12" />
    </>
  ),
  "clock-arc": (
    <>
      <circle cx="32" cy="32" r="20" />
      <path className="stroke-ink-muted" d="M32 20v12l8 5" />
      <path className="stroke-accent" d="M32 12a20 20 0 0 1 17.3 10" />
    </>
  ),
  "compass-ring": (
    <>
      <circle cx="32" cy="32" r="21" />
      <circle className="stroke-ink-muted" cx="32" cy="32" r="12" />
      <path d="M32 7v6M32 51v6M7 32h6M51 32h6" />
      <path className="stroke-accent" d="m32 32 9-9" />
      <circle className="fill-accent stroke-none" cx="32" cy="32" r="2" />
    </>
  ),
  "viewport-frame": (
    <>
      <rect x="9" y="13" width="46" height="38" rx="4" />
      <path d="M9 22h46" />
      <path className="stroke-ink-muted" d="M17 43h12M17 37h20" />
      <rect className="stroke-accent" x="38" y="29" width="10" height="7" rx="1.5" strokeDasharray="3 2" />
    </>
  ),
  "envelope-fold": (
    <>
      <rect x="9" y="16" width="46" height="32" rx="3" />
      <path d="m10 18 22 17 22-17" />
      <path className="stroke-ink-muted" d="m10 47 15-15M54 47 39 32" />
      <circle className="fill-accent stroke-none" cx="32" cy="35" r="2.5" />
    </>
  ),
  "balance-rule": (
    <>
      <path d="M32 12v40M22 52h20" />
      <path className="stroke-ink-muted" d="M13 20h38" />
      <path d="m13 20-6 15h12zM51 20l-6 15h12z" />
      <circle className="fill-accent stroke-none" cx="32" cy="20" r="2.5" />
    </>
  ),
  "grid-socket": (
    <>
      <rect x="11" y="11" width="18" height="18" rx="3" />
      <rect x="35" y="11" width="18" height="18" rx="3" />
      <rect x="11" y="35" width="18" height="18" rx="3" />
      <rect className="stroke-accent" x="35" y="35" width="18" height="18" rx="3" strokeDasharray="4 3" />
    </>
  ),
  "margin-note": (
    <>
      <path d="M14 9h27l9 9v37H14z" />
      <path d="M41 9v9h9" />
      <path className="stroke-ink-muted" d="M27 28h16M27 35h16M27 42h10" />
      <path className="stroke-accent" d="M21 26v18" />
    </>
  ),
  "bookmark-tab": (
    <>
      <path d="M10 14h44v36H10z" />
      <path className="stroke-ink-muted" d="M17 25h16M17 33h22M17 41h12" />
      <path className="stroke-accent" d="M41 14h8v14l-4-3-4 3z" />
    </>
  ),
  "list-lines": (
    <>
      <path d="M24 18h30M24 32h30M24 46h20" />
      <circle cx="13" cy="18" r="3" />
      <circle className="fill-accent stroke-none" cx="13" cy="32" r="3" />
      <circle cx="13" cy="46" r="3" />
    </>
  ),
  "broken-link": (
    <>
      <path d="M28 20l4-4a11 11 0 0 1 16 16l-4 4M36 44l-4 4a11 11 0 0 1-16-16l4-4" />
      <path className="stroke-ink-muted" d="M26 12v-4M12 26H8M38 52v4M52 38h4" />
      <path className="stroke-accent" d="m27 37 10-10" />
    </>
  ),
};
export type Mark = keyof typeof MARKS;

interface EmptyProps {
  mark?: Mark;
  title: string;
  /** One calm sentence about what to do next. */
  children?: ReactNode;
  action?: ReactNode;
  more?: ReactNode;
}

export function Empty({ mark = "list-lines", title, children, action, more }: EmptyProps) {
  return (
    <div className="flex flex-col items-center px-4 py-10 text-center">
      <svg viewBox="0 0 64 64" className="mb-4 size-16 fill-none stroke-line-strong" strokeWidth="1.25" strokeLinecap="round" strokeLinejoin="round" aria-hidden>
        {MARKS[mark]}
      </svg>
      <p className="text-lg font-semibold">{title}</p>
      {children && <p className="mt-1 max-w-[42ch] text-ink-secondary">{children}</p>}
      {(action || more) && (
        <div className="mt-5 flex flex-wrap items-center justify-center gap-x-4 gap-y-2">
          {action}
          {more}
        </div>
      )}
    </div>
  );
}

export function LoadError({ error, retry }: { error: unknown; retry: () => void }) {
  return (
    <Empty mark="broken-link" title={t("common.loadFailed")} action={<Button onClick={retry}>{t("common.retry")}</Button>}>
      {error instanceof Error ? error.message : ""}
    </Empty>
  );
}
