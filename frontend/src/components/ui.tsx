import clsx from "clsx";
import { Check, CircleAlert, Info, LoaderCircle, X } from "lucide-react";
import {
  useEffect,
  useId,
  useRef,
  useState,
  type ButtonHTMLAttributes,
  type InputHTMLAttributes,
  type ReactNode,
  type SelectHTMLAttributes,
  type TextareaHTMLAttributes,
} from "react";
import { t } from "../lib/i18n";
import { dismiss, useToasts } from "../lib/toast";

type Tone = "neutral" | "accent" | "good" | "warn" | "bad";

const BUTTON = {
  primary: "bg-ink text-bg hover:opacity-88",
  secondary: "border border-line-strong bg-surface text-ink hover:bg-sunken",
  ghost: "text-muted hover:bg-sunken hover:text-ink",
  good: "bg-good text-bg hover:opacity-90",
  danger: "border border-bad/40 bg-bad-soft text-bad hover:border-bad",
};

interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: keyof typeof BUTTON;
  size?: "sm" | "md";
  busy?: boolean;
  icon?: ReactNode;
}

export function Button({ variant = "secondary", size = "md", busy, icon, children, className, ...rest }: ButtonProps) {
  return (
    <button
      type="button"
      {...rest}
      disabled={rest.disabled || busy}
      className={clsx(
        "inline-flex shrink-0 items-center justify-center gap-2 rounded-md font-medium whitespace-nowrap transition active:scale-[0.98] disabled:opacity-50 disabled:active:scale-100",
        size === "sm" ? "h-8 px-2.5 text-[13px]" : "h-9 px-3.5 text-sm",
        BUTTON[variant],
        className,
      )}
    >
      {busy ? <LoaderCircle className="size-4 animate-spin" aria-hidden /> : icon}
      {children}
    </button>
  );
}

export function IconButton({
  label,
  children,
  className,
  ...rest
}: ButtonHTMLAttributes<HTMLButtonElement> & { label: string }) {
  return (
    <button
      type="button"
      aria-label={label}
      title={label}
      {...rest}
      className={clsx(
        "inline-flex size-9 shrink-0 items-center justify-center rounded-md text-muted transition hover:bg-sunken hover:text-ink disabled:opacity-50",
        className,
      )}
    >
      {children}
    </button>
  );
}

const BADGE: Record<Tone, string> = {
  neutral: "bg-sunken text-muted",
  accent: "bg-accent-soft text-accent",
  good: "bg-good-soft text-good",
  warn: "bg-warn-soft text-warn",
  bad: "bg-bad-soft text-bad",
};

export function Badge({ tone = "neutral", icon, children }: { tone?: Tone; icon?: ReactNode; children: ReactNode }) {
  return (
    <span className={clsx("inline-flex items-center gap-1 rounded px-1.5 py-0.5 text-xs font-medium whitespace-nowrap", BADGE[tone])}>
      {icon}
      {children}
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
        <header className="flex items-start justify-between gap-x-4 gap-y-2 px-4 pt-3.5 pb-3">
          <div className="min-w-0">
            <h2 className="text-sm font-semibold">{title}</h2>
            {hint && <p className="mt-0.5 text-[13px] text-muted">{hint}</p>}
          </div>
          {actions && <div className="flex shrink-0 flex-wrap items-center justify-end gap-2">{actions}</div>}
        </header>
      )}
      <div className={clsx(!flush && "px-4 pb-4", !title && !actions && !flush && "pt-4")}>{children}</div>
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
      <label htmlFor={id} className="text-[13px] font-medium">
        {label}
      </label>
      {children(id)}
      {error ? <p className="text-[13px] text-bad">{error}</p> : help && <p className="text-[13px] text-muted">{help}</p>}
    </div>
  );
}

export const Input = ({ className, ...rest }: InputHTMLAttributes<HTMLInputElement>) => (
  <input {...rest} className={clsx("control", className)} />
);
export const Textarea = ({ className, ...rest }: TextareaHTMLAttributes<HTMLTextAreaElement>) => (
  <textarea rows={4} {...rest} className={clsx("control scroll-slim", className)} />
);
export const Select = ({ className, ...rest }: SelectHTMLAttributes<HTMLSelectElement>) => (
  <select {...rest} className={clsx("control pr-8", className)} />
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
  return (
    <button
      type="button"
      role="switch"
      aria-checked={checked}
      aria-label={label}
      disabled={disabled}
      onClick={() => onChange(!checked)}
      className={clsx(
        "relative h-5 w-9 shrink-0 rounded-full transition-colors disabled:opacity-50",
        checked ? "bg-accent" : "bg-line-strong",
      )}
    >
      <span className={clsx("absolute top-0.5 left-0.5 size-4 rounded-full bg-white shadow-sm transition-transform", checked && "translate-x-4")} />
    </button>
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
  const strip = useRef<HTMLDivElement>(null);
  const [more, setMore] = useState({ left: false, right: false });
  useEffect(() => {
    const node = strip.current;
    if (!node) return;
    const measure = () => {
      const left = node.scrollLeft > 2;
      const right = node.scrollLeft + node.clientWidth < node.scrollWidth - 2;
      setMore((was) => (was.left === left && was.right === right ? was : { left, right }));
    };
    const sizes = new ResizeObserver(measure);
    for (const item of [node, ...node.children]) sizes.observe(item);
    node.addEventListener("scroll", measure, { passive: true });
    return () => {
      sizes.disconnect();
      node.removeEventListener("scroll", measure);
    };
  }, [items.length]);
  useEffect(() => {
    const node = strip.current;
    const tab = node?.querySelector<HTMLElement>("[aria-selected=true]");
    if (node && tab) node.scrollTo({ left: tab.offsetLeft - (node.clientWidth - tab.offsetWidth) / 2, behavior: "smooth" });
  }, [value]);
  const fade = `linear-gradient(to right, ${more.left ? "transparent, #000 2.5rem" : "#000 0"}, ${more.right ? "#000 calc(100% - 2.5rem), transparent" : "#000 100%"})`;
  return (
    <div
      ref={strip}
      role="tablist"
      aria-label={label}
      className="relative flex gap-1 overflow-x-auto border-b border-line [scrollbar-width:none] max-sm:gap-0"
      style={more.left || more.right ? { maskImage: fade } : undefined}
    >
      {items.map((item) => (
        <button
          key={item.id}
          type="button"
          role="tab"
          aria-selected={value === item.id}
          onClick={() => onChange(item.id)}
          className={clsx(
            "-mb-px flex items-center gap-1.5 border-b-2 px-3 py-2 text-sm whitespace-nowrap transition-colors max-sm:gap-1 max-sm:px-2 max-sm:text-[13px]",
            value === item.id ? "border-ink font-medium text-ink" : "border-transparent text-muted hover:text-ink",
          )}
        >
          {item.label}
          {item.count !== undefined && <span className="font-mono text-xs text-faint">{item.count}</span>}
        </button>
      ))}
    </div>
  );
}

export function Modal({
  open,
  onClose,
  title,
  children,
  footer,
  wide,
}: {
  open: boolean;
  onClose: () => void;
  title: string;
  children: ReactNode;
  footer?: ReactNode;
  wide?: boolean | "full";
}) {
  const ref = useRef<HTMLDialogElement>(null);
  const heading = useId();
  useEffect(() => {
    const dialog = ref.current;
    if (!open || !dialog || dialog.open) return;
    dialog.showModal();
    // showModal focuses the close button; start in the content instead.
    dialog.querySelector<HTMLElement>("[data-body] :is(input:not([readonly]), select, textarea, button):not(:disabled)")?.focus();
  }, [open]);
  if (!open) return null;
  return (
    <dialog
      ref={ref}
      aria-labelledby={heading}
      onCancel={(event) => {
        event.preventDefault();
        onClose();
      }}
      onMouseDown={(event) => event.target === ref.current && onClose()}
      className={clsx(
        "rise m-auto max-h-[calc(100dvh-2rem)] w-[calc(100vw-2rem)] rounded-xl border border-line bg-raised p-0 shadow-pop max-sm:mb-4",
        wide === "full" ? "max-w-6xl" : wide ? "max-w-3xl" : "max-w-lg",
      )}
    >
      <div className="flex max-h-[calc(100dvh-2rem)] flex-col">
        <header className="flex items-center justify-between gap-4 border-b border-line py-2.5 pr-2.5 pl-5">
          <h2 id={heading} className="font-semibold">
            {title}
          </h2>
          <IconButton label={t("common.close")} onClick={onClose}>
            <X className="size-4" />
          </IconButton>
        </header>
        <div data-body className="scroll-slim min-h-0 flex-1 overflow-y-auto px-5 py-4">{children}</div>
        {footer && <footer className="flex flex-wrap justify-end gap-2 border-t border-line px-5 py-3">{footer}</footer>}
      </div>
    </dialog>
  );
}

export const Skeleton = ({ className }: { className?: string }) => (
  <div className={clsx("skeleton", className)} aria-hidden />
);

export function PageSkeleton() {
  return (
    <div className="grid gap-4" role="status" aria-label={t("common.loading")}>
      <Skeleton className="h-24" />
      <div className="grid gap-4 lg:grid-cols-2">
        <Skeleton className="h-64" />
        <Skeleton className="h-64" />
      </div>
    </div>
  );
}

/** Small line drawings, one per kind of emptiness, drawn from the product's own radar mark. */
const ART: Record<string, ReactNode> = {
  radar: (
    <>
      <circle cx="60" cy="40" r="28" />
      <circle cx="60" cy="40" r="15" />
      <path d="M60 40 L81 21" className="stroke-accent" />
      <circle cx="60" cy="40" r="2" className="fill-accent stroke-none" />
      <circle cx="75" cy="50" r="2.5" className="fill-line-strong stroke-none" />
    </>
  ),
  inbox: (
    <>
      <path d="M32 44 L42 18 H78 L88 44 V64 H32 Z" />
      <path d="M32 44 H50 Q52 52 60 52 Q68 52 70 44 H88" />
      <path d="M52 32 L58 38 L69 26" className="stroke-accent" />
    </>
  ),
  browser: (
    <>
      <rect x="26" y="14" width="68" height="52" rx="5" />
      <path d="M26 26 H94" />
      <rect x="40" y="38" width="26" height="12" rx="2" className="stroke-accent" strokeDasharray="4 3" />
    </>
  ),
  list: (
    <>
      <path d="M44 24 H90 M44 40 H90 M44 56 H74" />
      <circle cx="32" cy="24" r="3" />
      <circle cx="32" cy="40" r="3" className="stroke-accent" />
      <circle cx="32" cy="56" r="3" />
    </>
  ),
};

export function Empty({
  art = "list",
  title,
  children,
  action,
}: {
  art?: keyof typeof ART;
  title: string;
  children?: ReactNode;
  action?: ReactNode;
}) {
  return (
    <div className="flex flex-col items-center px-4 py-10 text-center">
      <svg viewBox="0 0 120 80" className="mb-3 h-20 fill-none stroke-line-strong" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" aria-hidden>
        {ART[art]}
      </svg>
      <p className="font-medium">{title}</p>
      {children && <p className="mt-1 max-w-sm text-[13px] text-muted">{children}</p>}
      {action && <div className="mt-4">{action}</div>}
    </div>
  );
}

export function LoadError({ error, retry }: { error: unknown; retry: () => void }) {
  return (
    <Empty title={t("common.loadFailed")} action={<Button onClick={retry}>{t("common.retry")}</Button>}>
      {error instanceof Error ? error.message : ""}
    </Empty>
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
      style={{ ...style, fontSize: size * 0.36, backgroundColor: `oklch(0.52 0.09 ${hue})` }}
      className="inline-flex shrink-0 items-center justify-center rounded-full font-semibold text-white"
    >
      {name.split(/\s+/).slice(0, 2).map((word) => word[0]?.toUpperCase()).join("")}
    </span>
  );
}

export const Kbd = ({ children }: { children: ReactNode }) => (
  <kbd className="rounded border border-line bg-sunken px-1.5 font-mono text-[11px] leading-5 text-muted">{children}</kbd>
);

export function Toaster() {
  const toasts = useToasts();
  const icon = { good: <Check className="size-4 text-good" />, bad: <CircleAlert className="size-4 text-bad" />, info: <Info className="size-4 text-accent" /> };
  return (
    <div aria-live="polite" className="toaster pointer-events-none fixed inset-x-4 bottom-20 z-50 flex flex-col items-center gap-2 md:inset-x-auto md:right-5 md:bottom-5 md:items-end">
      {toasts.map((item) => (
        <div key={item.id} className="rise pointer-events-auto flex max-w-sm items-center gap-2.5 rounded-lg border border-line bg-raised py-2 pr-2 pl-3 text-sm shadow-pop">
          <span className="shrink-0">{icon[item.tone]}</span>
          <span className="min-w-0 break-words">{item.message}</span>
          {item.action && (
            <Button
              size="sm"
              variant="ghost"
              onClick={() => {
                item.action?.run();
                dismiss(item.id);
              }}
            >
              {item.action.label}
            </Button>
          )}
          <IconButton label={t("common.dismiss")} className="size-7" onClick={() => dismiss(item.id)}>
            <X className="size-3.5" />
          </IconButton>
        </div>
      ))}
    </div>
  );
}
