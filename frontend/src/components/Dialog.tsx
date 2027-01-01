import clsx from "clsx";
import { X } from "lucide-react";
import { useId, useRef, useState, type PointerEvent, type ReactNode } from "react";
import { useFocusTrap } from "../hooks/useFocusTrap";
import { t } from "../lib/i18n";
import { IconButton } from "./ui";

/** Start in the content, not on the close button. A read-only field is skipped, because focusing it selects nothing useful. */
const firstField = (node: HTMLElement) => node.querySelector<HTMLElement>("[data-body] :is(input:not([readonly], [type=hidden], [type=file]), select, textarea, button, a[href]):not(:disabled)");

/** Pull a sheet down by its handle to close it. The close button does the same with one tap. */
function usePull(onClose: () => void) {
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

interface ModalProps {
  open: boolean;
  onClose: () => void;
  title: string;
  children: ReactNode;
  footer?: ReactNode;
  wide?: boolean | "full";
  /** Read out with the title, such as a warning that is the point of the dialog. */
  describedBy?: string;
}

/** A dialog in the middle of the screen. On a phone it is a sheet that comes up from the bottom. */
export function Modal({ open, ...props }: ModalProps) {
  return open ? <OpenModal {...props} /> : null;
}

function OpenModal({ onClose, title, children, footer, wide, describedBy }: Omit<ModalProps, "open">) {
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
      className={clsx(
        "m-auto w-[calc(100vw-2rem)] bg-elevated p-0 shadow-overlay md:pop md:max-h-[calc(100dvh-2rem)] md:rounded-lg",
        "max-md:from-below max-md:mb-0 max-md:max-h-[88dvh] max-md:w-full max-md:max-w-none max-md:rounded-t-2xl",
        wide === "full" ? "md:max-w-6xl" : wide ? "md:max-w-3xl" : "md:max-w-lg",
      )}
    >
      <div className="flex max-h-[88dvh] flex-col md:max-h-[calc(100dvh-2rem)]">
        <header {...pull.handle} className="relative flex items-center justify-between gap-4 border-b border-line py-2 ps-5 pe-2 max-md:touch-none max-md:pt-4">
          <span className="absolute inset-x-0 top-1.5 mx-auto h-1 w-9 rounded-full bg-line-strong md:hidden" aria-hidden />
          <h2 id={heading} className="min-w-0 text-lg font-semibold break-words">
            {title}
          </h2>
          <IconButton label={t("common.closeDialog")} onClick={onClose}>
            <X className="size-4" />
          </IconButton>
        </header>
        <div data-body className="scroll-slim min-h-0 flex-1 overflow-y-auto px-5 py-4">{children}</div>
        {footer ? (
          <footer className="flex flex-wrap justify-end gap-2 border-t border-line px-5 pt-3 pb-[max(0.75rem,env(safe-area-inset-bottom))]">{footer}</footer>
        ) : (
          <div className="pb-[env(safe-area-inset-bottom)]" />
        )}
      </div>
    </dialog>
  );
}

/** A panel that slides in from one side and covers part of the page. */
export function Drawer({ side, onClose, label, className, children }: { side: "start" | "end"; onClose: () => void; label: string; className?: string; children: ReactNode }) {
  const ref = useRef<HTMLDialogElement>(null);
  useFocusTrap(ref, true, onClose);
  return (
    <dialog
      ref={ref}
      aria-modal="true"
      aria-label={label}
      onMouseDown={(event) => event.target === ref.current && onClose()}
      className={clsx("m-0 h-dvh max-h-none max-w-none border-line p-0 shadow-overlay", side === "start" ? "from-start me-auto border-e" : "from-end ms-auto border-s", className)}
    >
      {children}
    </dialog>
  );
}
