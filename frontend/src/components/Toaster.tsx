import { Check, CircleAlert, Info, X } from "lucide-react";
import { useEffect, useState } from "react";
import { createPortal } from "react-dom";
import { t } from "../lib/i18n";
import { useTopLayer } from "../lib/layers";
import { dismiss, elapsed, hold, release, useToasts, type Toast } from "../lib/toast";
import { Button, IconButton } from "./ui";

const ICON = {
  positive: <Check className="size-4 text-positive" aria-hidden />,
  danger: <CircleAlert className="size-4 text-danger" aria-hidden />,
  info: <Info className="size-4 text-info" aria-hidden />,
};

function Item({ item }: { item: Toast }) {
  const [held, setHeld] = useState(false);
  const [passed] = useState(() => elapsed(item)); // the line goes on where it was if the message is drawn elsewhere
  // The message's own clock decides when it goes. The line under it only shows the same time, so it may be hidden.
  useEffect(() => (held ? hold(item.id) : release(item.id)), [held, item.id]);
  return (
    <div
      data-toast
      onPointerEnter={() => setHeld(true)}
      onPointerLeave={(event) => !event.currentTarget.contains(document.activeElement) && setHeld(false)}
      onFocus={() => setHeld(true)}
      onBlur={(event) => !event.currentTarget.contains(event.relatedTarget) && setHeld(false)}
      onKeyDown={(event) => {
        if (event.key !== "Escape") return;
        event.preventDefault(); // it closes this message and nothing else
        dismiss(item.id);
      }}
      className="toast pointer-events-auto relative flex max-w-sm items-center gap-2.5 overflow-hidden rounded-md bg-elevated py-1.5 ps-3 pe-1.5 text-base shadow-overlay"
    >
      <span className="shrink-0">{ICON[item.tone]}</span>
      <span className="min-w-0 flex-1 py-1 break-words">{item.message}</span>
      {item.action && (
        <Button
          size="sm"
          onClick={() => {
            dismiss(item.id);
            void item.action?.run();
          }}
        >
          {item.action.label}
        </Button>
      )}
      <IconButton label={t("common.dismiss")} small onClick={() => dismiss(item.id)}>
        <X className="size-3.5" />
      </IconButton>
      {item.action && <span aria-hidden className="drain absolute inset-x-0 bottom-0 h-0.5 bg-accent" style={{ animationDuration: `${item.lasts}ms`, animationDelay: `${-passed}ms`, animationPlayState: held ? "paused" : "running" }} />}
    </div>
  );
}

/** Undo and results are announced when the reader is free, errors right away. */
export function Toaster() {
  const toasts = useToasts();
  const layer = useTopLayer();
  const urgent = toasts.filter((item) => item.tone === "danger");
  const calm = toasts.filter((item) => item.tone !== "danger");
  const messages = (
    <div className="toaster pointer-events-none fixed inset-x-4 bottom-[calc(5.5rem+env(safe-area-inset-bottom))] z-50 grid justify-items-center gap-2 transition-[bottom] md:inset-x-auto md:end-6 md:bottom-6 md:justify-items-end">
      <div role="alert" aria-live="assertive" className="grid justify-items-[inherit] gap-2">
        {urgent.map((item) => <Item key={item.id} item={item} />)}
      </div>
      <div role="status" aria-live="polite" className="grid justify-items-[inherit] gap-2">
        {calm.map((item) => <Item key={item.id} item={item} />)}
      </div>
    </div>
  );
  return layer ? createPortal(messages, layer) : messages;
}
