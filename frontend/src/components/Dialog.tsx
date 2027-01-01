import clsx from "clsx";
import { useRef, type ReactNode } from "react";
import { useFocusTrap } from "../hooks/useFocusTrap";
import { BottomSheet, type SheetProps } from "./BottomSheet";

/** A dialog in the middle of the screen. On a phone it is a sheet that comes up from the bottom. */
export function Modal({ open, wide, ...props }: Omit<SheetProps, "desktop"> & { open: boolean; wide?: boolean | "full" }) {
  if (!open) return null;
  return <BottomSheet {...props} desktop={clsx("md:pop md:max-h-[calc(100dvh-2rem)] md:rounded-lg", wide === "full" ? "md:max-w-6xl" : wide ? "md:max-w-3xl" : "md:max-w-lg")} />;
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
