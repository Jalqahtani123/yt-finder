import clsx from "clsx";
import { ChevronRight, Eye, EyeOff, LoaderCircle } from "lucide-react";
import {
  useEffect,
  useId,
  useState,
  type ButtonHTMLAttributes,
  type InputHTMLAttributes,
  type KeyboardEvent,
  type ReactNode,
  type SelectHTMLAttributes,
  type TextareaHTMLAttributes,
} from "react";
import { createPortal } from "react-dom";
import { useLocked } from "../lib/locked";
import { toast } from "../lib/toast";
import { Link } from "react-router";
import { useFade } from "../hooks/useFade";
import { t } from "../lib/i18n";

export type Tone = "neutral" | "accent" | "positive" | "warning" | "danger" | "info";

const BUTTON = {
  primary: "bg-accent text-accent-ink hover:bg-accent-hover",
  secondary: "border border-line-strong bg-surface text-ink hover:bg-sunken",
  ghost: "text-ink-secondary hover:bg-sunken hover:text-ink",
  positive: "bg-positive text-canvas hover:brightness-108",
  danger: "border border-danger/50 bg-danger-soft text-danger hover:border-danger",
};
type Variant = keyof typeof BUTTON;
type Size = "sm" | "md";

/** The look of a button, for links that act like one. */
export const buttonClass = (variant: Variant = "secondary", size: Size = "md", className?: string) =>
  clsx(
    "press inline-flex shrink-0 items-center justify-center gap-2 rounded-md font-medium whitespace-nowrap disabled:opacity-50 aria-disabled:cursor-not-allowed aria-disabled:opacity-50",
    size === "sm" ? "h-(--control-h) px-3 text-sm md:h-[calc(var(--control-h)-4px)] md:px-2.5" : "h-(--control-h) px-3.5 text-base",
    BUTTON[variant],
    className,
  );

interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: Variant;
  size?: Size;
  busy?: boolean;
  icon?: ReactNode;
}

/** A control that a role is missing for stays in reach, so that it can say why it does nothing. */
function useLock(): ButtonHTMLAttributes<HTMLButtonElement> {
  const locked = useLocked();
  return locked ? { type: "button", disabled: false, title: locked, "aria-disabled": true, onClick: () => toast(locked, "info") } : {};
}

export function Button({ variant, size, busy, icon, children, className, ...rest }: ButtonProps) {
  return (
    <button type="button" {...rest} disabled={rest.disabled || busy} {...useLock()} className={buttonClass(variant, size, className)}>
      {busy ? <LoaderCircle className="size-4 animate-spin" aria-hidden /> : icon}
      {children}
    </button>
  );
}

export const LinkButton = ({ to, variant, size, icon, children, className }: { to: string; variant?: Variant; size?: Size; icon?: ReactNode; children: ReactNode; className?: string }) => (
  <Link to={to} className={buttonClass(variant, size, className)}>
    {icon}
    {children}
  </Link>
);

export function IconButton({ label, small, children, className, ...rest }: ButtonHTMLAttributes<HTMLButtonElement> & { label: string; small?: boolean }) {
  return (
    <button
      type="button"
      aria-label={label}
      title={label}
      {...rest}
      {...useLock()}
      className={clsx(
        "press inline-flex shrink-0 items-center justify-center rounded-md text-ink-secondary hover:bg-sunken hover:text-ink disabled:opacity-50 aria-disabled:cursor-not-allowed aria-disabled:opacity-50",
        small ? "hit size-8 md:size-7" : "size-(--control-h)",
        className,
      )}
    >
      {children}
    </button>
  );
}

const BADGE: Record<Tone, string> = {
  neutral: "bg-sunken text-ink-secondary",
  accent: "bg-accent-soft text-accent",
  positive: "bg-positive-soft text-positive",
  warning: "bg-warning-soft text-warning",
  danger: "bg-danger-soft text-danger",
  info: "bg-info-soft text-info",
};

export const badgeClass = (tone: Tone = "neutral") => clsx("inline-flex max-w-full items-center gap-1 rounded px-1.5 py-0.5 text-xs font-medium whitespace-nowrap", BADGE[tone]);

export function Badge({ tone = "neutral", icon, title, children }: { tone?: Tone; icon?: ReactNode; title?: string; children: ReactNode }) {
  return (
    <span title={title} className={badgeClass(tone)}>
      {icon}
      <span className="truncate">{children}</span>
    </span>
  );
}

export function Panel({
  title,
  hint,
  actions,
  children,
  className,
  flush,
}: {
  title?: ReactNode;
  hint?: ReactNode;
  actions?: ReactNode;
  children: ReactNode;
  className?: string;
  flush?: boolean;
}) {
  return (
    <section className={clsx("min-w-0 rounded-lg border border-line bg-surface", className)}>
      {(title || actions) && (
        <header className="flex items-start justify-between gap-x-4 gap-y-2 px-(--card-p) pt-3.5 pb-3">
          <div className="min-w-0">
            <h2 className="text-lg font-semibold">{title}</h2>
            {hint && <p className="mt-0.5 text-sm text-ink-secondary">{hint}</p>}
          </div>
          {actions && <div className="flex shrink-0 flex-wrap items-center justify-end gap-2">{actions}</div>}
        </header>
      )}
      <div className={clsx(!flush && "px-(--card-p) pb-(--card-p)", !title && !actions && !flush && "pt-(--card-p)")}>{children}</div>
    </section>
  );
}

export function Field({
  label,
  help,
  error,
  children,
}: {
  label: string;
  help?: ReactNode;
  error?: string;
  children: (id: string) => ReactNode;
}) {
  const id = useId();
  return (
    <div className="grid content-start gap-1.5">
      <label htmlFor={id} className="text-sm font-medium">
        {label}
      </label>
      {children(id)}
      {error ? <p className="text-sm text-danger">{error}</p> : help && <p className="text-sm text-ink-secondary">{help}</p>}
    </div>
  );
}

export const Input = ({ className, ...rest }: InputHTMLAttributes<HTMLInputElement>) => (
  <input {...rest} disabled={!!useLocked() || rest.disabled} className={clsx("control", className)} />
);
/** A key or a password that can be looked at while it is typed. What is saved is never sent back, so this only shows new text. */
export function SecretInput({ name, className, ...rest }: InputHTMLAttributes<HTMLInputElement> & { name: string }) {
  const [shown, setShown] = useState(false);
  const Icon = shown ? EyeOff : Eye;
  return (
    <span className="relative block">
      <Input autoComplete="off" spellCheck={false} {...rest} type={shown ? "text" : "password"} className={clsx("pe-11", className)} />
      <IconButton className="absolute end-0 top-0 max-md:size-11" label={t(shown ? "common.hideSecret" : "common.showSecret", { name })} onClick={() => setShown(!shown)}>
        <Icon className="size-4" aria-hidden />
      </IconButton>
    </span>
  );
}
export const Textarea = ({ className, ...rest }: TextareaHTMLAttributes<HTMLTextAreaElement>) => (
  <textarea rows={4} {...rest} disabled={!!useLocked() || rest.disabled} className={clsx("control scroll-slim", className)} />
);
export const Select = ({ className, ...rest }: SelectHTMLAttributes<HTMLSelectElement>) => (
  <select {...rest} disabled={!!useLocked() || rest.disabled} className={clsx("control pe-8", className)} />
);

export function Switch({
  checked,
  onChange,
  label,
  disabled,
}: {
  checked: boolean;
  onChange: (next: boolean) => void;
  label: string;
  disabled?: boolean;
}) {
  const locked = useLocked();
  return (
    <button
      type="button"
      role="switch"
      aria-checked={checked}
      aria-label={label}
      disabled={disabled}
      {...useLock()}
      onClick={() => (locked ? toast(locked, "info") : onChange(!checked))}
      className={clsx("hit h-5 w-9 shrink-0 rounded-full border transition-colors disabled:opacity-50 aria-disabled:cursor-not-allowed aria-disabled:opacity-50", checked ? "border-accent bg-accent" : "border-line-strong bg-sunken")}
    >
      <span
        className={clsx(
          "block size-3.5 translate-x-0.5 rounded-full transition-transform duration-(--dur-fast) ease-(--ease-spring-snappy) rtl:-translate-x-0.5",
          checked ? "translate-x-[1.125rem] bg-accent-ink rtl:-translate-x-[1.125rem]" : "bg-ink-muted",
        )}
      />
    </button>
  );
}

/** Arrow keys, Home and End inside a group of choices. Only the chosen one is a Tab stop. */
export function pickWithKeys<T>(event: KeyboardEvent<HTMLElement>, items: readonly T[], current: T, pick: (next: T) => void) {
  const at = items.indexOf(current);
  const back = document.documentElement.dir === "rtl" ? "ArrowRight" : "ArrowLeft";
  const forward = back === "ArrowLeft" ? "ArrowRight" : "ArrowLeft";
  const to = { [back]: at - 1, ArrowUp: at - 1, [forward]: at + 1, ArrowDown: at + 1, Home: 0, End: items.length - 1 }[event.key];
  if (to === undefined || !items.length) return;
  event.preventDefault();
  const index = (to + items.length) % items.length;
  pick(items[index]);
  event.currentTarget.querySelectorAll<HTMLElement>("[role=radio], [role=tab]")[index]?.focus();
}

/** One choice out of a few, all visible at once. */
export function Segmented<T extends string>({ value, onChange, items, label, className }: { value: T; onChange: (next: T) => void; items: { id: T; label: ReactNode }[]; label: string; className?: string }) {
  return (
    <div role="radiogroup" aria-label={label} onKeyDown={(event) => pickWithKeys(event, items.map((item) => item.id), value, onChange)} className={clsx("inline-flex rounded-md border border-line bg-sunken p-0.5", className)}>
      {items.map((item) => (
        <button
          key={item.id}
          type="button"
          role="radio"
          aria-checked={item.id === value}
          tabIndex={item.id === value ? 0 : -1}
          onClick={() => onChange(item.id)}
          className={clsx(
            "press flex h-[calc(var(--control-h)-6px)] flex-1 items-center justify-center gap-1.5 rounded-sm border px-3 text-sm whitespace-nowrap max-md:h-(--control-h)",
            item.id === value ? "border-line bg-elevated font-medium text-ink" : "border-transparent text-ink-secondary hover:text-ink",
          )}
        >
          {item.label}
        </button>
      ))}
    </div>
  );
}

export function Tabs<T extends string>({
  value,
  onChange,
  items,
  label,
}: {
  value: T;
  onChange: (next: T) => void;
  items: { id: T; label: string; count?: number }[];
  label: string;
}) {
  const { ref: strip, style } = useFade<HTMLDivElement>(items.length);
  useEffect(() => {
    const node = strip.current;
    const tab = node?.querySelector<HTMLElement>("[aria-selected=true]");
    if (node && tab) node.scrollTo({ left: tab.offsetLeft - (node.clientWidth - tab.offsetWidth) / 2, behavior: "smooth" });
  }, [value, strip]);
  return (
    <div
      ref={strip}
      role="tablist"
      aria-label={label}
      onKeyDown={(event) => pickWithKeys(event, items.map((item) => item.id), value, onChange)}
      className="relative flex gap-1 overflow-x-auto border-b border-line [scrollbar-width:none] max-sm:gap-0"
      style={style}
    >
      {items.map((item) => (
        <button
          key={item.id}
          type="button"
          role="tab"
          aria-selected={value === item.id}
          tabIndex={value === item.id ? 0 : -1}
          onClick={() => onChange(item.id)}
          className={clsx(
            "-mb-px flex items-center gap-1.5 border-b-2 px-3 py-2 whitespace-nowrap transition-colors focus-visible:-outline-offset-2 max-md:min-h-11 max-sm:gap-1 max-sm:text-sm",
            value === item.id ? "border-accent font-medium text-ink" : "border-transparent text-ink-secondary hover:text-ink",
          )}
        >
          {item.label}
          {item.count !== undefined && <span className="tnum text-xs text-ink-muted">{item.count}</span>}
        </button>
      ))}
    </div>
  );
}

/** Shows more when asked. What is folded away cannot be reached with Tab or read out. */
export function Disclosure({ label, children, className, open: initial = false, onToggle }: { label: ReactNode; children: ReactNode; className?: string; open?: boolean; onToggle?: (open: boolean) => void }) {
  const id = useId();
  const [open, setOpen] = useState(initial);
  return (
    <div className={className}>
      <button
        type="button"
        aria-expanded={open}
        aria-controls={id}
        onClick={() => {
          setOpen(!open);
          onToggle?.(!open);
        }}
        className="flex min-h-6 items-center gap-1.5 rounded text-start font-medium text-ink-secondary hover:text-ink max-md:min-h-11"
      >
        <ChevronRight className={clsx("size-4 shrink-0 transition-transform duration-(--dur-fast) rtl:-scale-x-100", open && "rotate-90")} aria-hidden />
        {label}
      </button>
      <div id={id} className="fold" data-open={open}>
        <div inert={!open}>{children}</div>
      </div>
    </div>
  );
}

/** A small label beside or above an icon that has no text. It is only for the eye: the control has its own accessible name. */
export function Tip({ label, children, off, above }: { label: ReactNode; children: ReactNode; off?: boolean; above?: boolean }) {
  const [at, setAt] = useState<{ top: number; left: number } | null>(null);
  if (off) return children;
  const show = (event: { currentTarget: HTMLElement }) => {
    const box = event.currentTarget.getBoundingClientRect();
    const rtl = document.documentElement.dir === "rtl";
    if (above) setAt({ top: box.top - 6, left: Math.min(innerWidth - 136, Math.max(136, box.left + box.width / 2)) });
    else setAt({ top: box.top + box.height / 2, left: rtl ? box.left - 8 : box.right + 8 });
  };
  return (
    <span className="block" onPointerEnter={show} onPointerLeave={() => setAt(null)} onFocus={show} onBlur={() => setAt(null)} onKeyDown={(event) => event.key === "Escape" && setAt(null)} onClick={() => setAt(null)}>
      {children}
      {at &&
        createPortal(
          <span aria-hidden style={{ top: at.top, left: at.left }} className={clsx("pointer-events-none fixed z-50 flex items-center gap-2 rounded-sm bg-elevated px-2.5 py-1.5 text-sm font-medium whitespace-nowrap shadow-overlay", above ? "max-w-64 -translate-x-1/2 -translate-y-full" : "-translate-y-1/2 rtl:-translate-x-full")}>
            {label}
          </span>,
          document.body,
        )}
    </span>
  );
}

const FILL = { accent: "bg-accent", positive: "bg-positive", warning: "bg-warning", danger: "bg-danger", muted: "bg-ink-muted" };

/** A share of a whole. The number always stands beside it, so this is hidden from screen readers. */
export function Bar({ share, tone = "accent", className }: { share: number; tone?: keyof typeof FILL; className?: string }) {
  return (
    <span aria-hidden className={clsx("block h-1.5 overflow-hidden rounded-full bg-sunken ring-1 ring-line ring-inset", className)}>
      {share > 0 && <span className={clsx("grow-x block h-full rounded-full", FILL[tone])} style={{ width: `${Math.min(100, Math.max(1.5, share * 100))}%` }} />}
    </span>
  );
}

export const Skeleton = ({ className }: { className?: string }) => (
  <div className={clsx("skeleton", className)} aria-hidden />
);

export function PageSkeleton() {
  return (
    <div className="grid gap-(--card-gap)" role="status" aria-label={t("common.loading")}>
      <Skeleton className="h-24" />
      <div className="grid gap-(--card-gap) lg:grid-cols-2">
        <Skeleton className="h-64" />
        <Skeleton className="h-64" />
      </div>
    </div>
  );
}

const HUES = [212, 24, 168, 40, 338, 130, 252, 2];

export function Avatar({ name, src, size = 40 }: { name: string; src?: string; size?: number }) {
  const hue = HUES[[...name].reduce((sum, char) => sum + char.charCodeAt(0), 0) % HUES.length];
  const style = { width: size, height: size };
  if (src) return <img src={src} alt="" style={style} referrerPolicy="no-referrer" className="shrink-0 rounded-full bg-sunken object-cover" />;
  return (
    <span
      aria-hidden
      style={{ ...style, fontSize: size * 0.36, backgroundColor: `oklch(0.5 0.07 ${hue})` }}
      className="inline-flex shrink-0 items-center justify-center rounded-full font-semibold text-white"
    >
      {name.split(/\s+/).slice(0, 2).map((word) => word[0]?.toUpperCase()).join("")}
    </span>
  );
}

/** A key next to what it does. Only where there is room and a real keyboard is likely. */
export const ShortcutHint = ({ keys }: { keys: string }) => (
  <kbd aria-hidden className="ms-0.5 rounded-sm border border-current/25 px-1 font-mono text-xs leading-4 font-normal opacity-80 max-lg:hidden pointer-coarse:hidden">
    {keys}
  </kbd>
);

export const Kbd = ({ children, className }: { children: ReactNode; className?: string }) => (
  <kbd className={clsx("rounded border border-line bg-sunken px-1.5 font-mono text-xs leading-5 text-ink-secondary", className)}>{children}</kbd>
);
