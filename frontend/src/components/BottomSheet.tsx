import clsx from "clsx";
import { X } from "lucide-react";
import { useId, useRef, useState, type PointerEvent, type ReactNode } from "react";
import { useFocusTrap } from "../hooks/useFocusTrap";
import { t } from "../lib/i18n";
import { IconButton } from "./ui";

/** Start in the content, not on the close button. A read-only field is skipped, because focusing it selects nothing useful. */
const firstField = (node: HTMLElement) => node.querySelector<HTMLElement>("[data-body] :is(input:not([readonly], [type=hidden], [type=file]), select, textarea, button, a[href]):not(:disabled)");

/** Pull a sheet down by its handle to close it. The close button does the same with one tap. */
export function usePull(onClose: () => void) {
  const from = useRef<number | null>(null);
  const [dy, setDy] = useState(0);
  const end = () => {
    if (dy > 90) onClose();
    from.current = null;
    setDy(0);
  };
  return {
    style: dy ? { transform: `translateY(${dy}px)` } : undefined,
    handle: {
      onPointerDown: (event: PointerEvent) => {
        if (event.pointerType === "touch") from.current = event.clientY;
      },
      onPointerMove: (event: PointerEvent) => from.current !== null && setDy(Math.max(0, event.clientY - from.current)),
      onPointerUp: end,
      onPointerCancel: end,
    },
  };
}

/** Shows that a sheet can be pulled. */
export const Handle = () => <span className="absolute inset-x-0 top-1.5 mx-auto h-1 w-9 rounded-full bg-line-strong md:hidden" aria-hidden />;

export interface SheetProps {
  onClose: () => void;
  title: string;
  children: ReactNode;
  footer?: ReactNode;
  /** Read out with the title, such as a warning that is the point of the dialog. */
  describedBy?: string;
  /** There is nothing in it to press, so the keyboard scrolls the text itself. */
  reading?: boolean;
  /** How it looks from 768 pixels up. Without it, it stays at the bottom. */
  desktop?: string;
}

/** Comes up from the bottom edge, within reach of a thumb. Keeps the focus, closes with Escape, its button or a pull. */
export function BottomSheet({ onClose, title, children, footer, describedBy, reading, desktop }: SheetProps) {
  const ref = useRef<HTMLDialogElement>(null);
  const heading = useId();
  const pull = usePull(onClose);
  useFocusTrap(ref, true, onClose, firstField);
  return (
    <dialog
      ref={ref}
      aria-modal="true"
      aria-labelledby={heading}
      aria-describedby={describedBy}
      onMouseDown={(event) => event.target === ref.current && onClose()}
      style={pull.style}
      className={clsx("m-auto bg-elevated p-0 shadow-overlay", desktop ? `w-[calc(100vw-2rem)] max-md:from-below max-md:mb-0 max-md:max-h-[88dvh] max-md:w-full max-md:max-w-none max-md:rounded-t-2xl ${desktop}` : "from-below mb-0 max-h-[88dvh] w-full max-w-xl rounded-t-2xl max-md:max-w-none")}
    >
      <div className={clsx("flex max-h-[88dvh] flex-col", desktop && "md:max-h-[calc(100dvh-2rem)]")}>
        <header {...pull.handle} className="relative flex items-center justify-between gap-4 border-b border-line py-2 ps-5 pe-2 max-md:touch-none max-md:pt-4">
          <Handle />
          <h2 id={heading} className="min-w-0 text-lg font-semibold break-words">
            {title}
          </h2>
          <IconButton label={t("common.closeDialog")} onClick={onClose}>
            <X className="size-4" />
          </IconButton>
        </header>
        <div data-body {...(reading && { tabIndex: 0, role: "region", "aria-labelledby": heading })} className="scroll-slim min-h-0 flex-1 overflow-y-auto px-5 py-4">
          {children}
        </div>
        {footer ? <footer className="flex flex-wrap justify-end gap-2 border-t border-line px-5 pt-3 pb-[max(1rem,env(safe-area-inset-bottom))] md:pb-3">{footer}</footer> : <div className="pb-[env(safe-area-inset-bottom)]" />}
      </div>
    </dialog>
  );
}
