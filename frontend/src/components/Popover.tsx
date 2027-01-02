import clsx from "clsx";
import { useEffect, useId, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import { useLocked } from "../lib/locked";
import { toast } from "../lib/toast";

const FOCUSABLE = "input:not([readonly], :disabled), button:not(:disabled), select, textarea, a[href]";

/** A button with a small panel under it. A click elsewhere, Escape or Tab past the end closes the panel. */
export function Popover({
  label,
  button,
  buttonLabel,
  buttonClass,
  children,
  className,
  up,
  end,
  id: name,
  disabled,
  wide,
}: {
  label: string;
  button: ReactNode;
  /** For a button that only shows an icon. */
  buttonLabel?: string;
  buttonClass?: string;
  children: (close: () => void) => ReactNode;
  className?: string;
  /** Above the button instead of under it. */
  up?: boolean;
  /** Ends where the button ends, for a button at the end of its row. */
  end?: boolean;
  /** For a button that a key opens, too. */
  id?: string;
  disabled?: boolean;
  /** Takes the room there is beside other buttons. */
  wide?: boolean;
}) {
  const id = useId();
  const buttonId = name ?? `${id}-button`;
  const locked = useLocked();
  const [open, setOpen] = useState(false);
  const root = useRef<HTMLSpanElement>(null);
  const panel = useRef<HTMLDivElement>(null);

  useLayoutEffect(() => {
    const node = panel.current;
    if (!open || !node) return;
    // Keep the panel on the screen when its button is near the edge.
    const box = node.getBoundingClientRect();
    const shift = Math.min(0, innerWidth - 12 - box.right) + Math.max(0, 12 - box.left);
    if (shift) node.style.marginInlineStart = `${document.documentElement.dir === "rtl" ? -shift : shift}px`;
    (node.querySelector<HTMLElement>("[data-first]") ?? node.querySelector<HTMLElement>(FOCUSABLE))?.focus({ preventScroll: true });
  }, [open]);

  const close = () => {
    setOpen(false);
    document.getElementById(buttonId)?.focus();
  };
  useEffect(() => {
    if (!open) return;
    const away = (event: Event) => !root.current?.contains(event.target as Node) && setOpen(false);
    const escape = (event: KeyboardEvent) => {
      if (event.key !== "Escape") return;
      event.stopPropagation();
      event.preventDefault();
      setOpen(false);
      document.getElementById(buttonId)?.focus();
    };
    addEventListener("pointerdown", away, true);
    addEventListener("focusin", away);
    addEventListener("keydown", escape, true);
    return () => {
      removeEventListener("pointerdown", away, true);
      removeEventListener("focusin", away);
      removeEventListener("keydown", escape, true);
    };
  }, [open, buttonId]);

  return (
    <span ref={root} className={clsx("relative inline-flex", wide && "flex-1")}>
      <button id={buttonId} type="button" disabled={disabled} aria-disabled={!!locked || undefined} aria-label={buttonLabel} title={locked ?? buttonLabel} aria-haspopup="dialog" aria-expanded={open} aria-controls={open ? `${id}-panel` : undefined} onClick={() => (locked ? toast(locked, "info") : setOpen(!open))} className={buttonClass}>
        {button}
      </button>
      {open && (
        <div ref={panel} id={`${id}-panel`} role="dialog" aria-label={label} className={clsx("pop absolute z-30 w-64 rounded-md bg-elevated p-2 shadow-overlay", end ? "end-0" : "start-0", up ? "bottom-full mb-1.5" : "top-full mt-1.5", className)}>
          {children(close)}
        </div>
      )}
    </span>
  );
}
