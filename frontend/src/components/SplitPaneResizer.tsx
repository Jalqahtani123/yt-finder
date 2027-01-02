import clsx from "clsx";
import { useRef, useState, type CSSProperties, type KeyboardEvent, type PointerEvent } from "react";
import { useWorkspace } from "../lib/session";
import { LIST_WIDTH, remember, USUAL, viewOf } from "../lib/viewState";

type Split = "queue" | "map" | "browser";

/** How wide the pane beside the main one is, remembered per workspace and page. */
export function usePane(split: Split) {
  const workspace = useWorkspace()?.id;
  const [chosen, setChosen] = useState<number>();
  const width = chosen ?? (workspace ? viewOf(workspace) : USUAL)[split].width;
  const resize = (next: number) => {
    const fitting = Math.round(Math.min(LIST_WIDTH.max, Math.max(LIST_WIDTH.min, next)));
    setChosen(fitting);
    remember(workspace, split, { width: fitting });
  };
  // Never more than half of the page, also in a small window.
  return { width, resize, reset: () => resize(USUAL[split].width), style: { "--pane": `min(${width}px, 50%)` } as CSSProperties };
}

interface Props {
  label: string;
  width: number;
  onResize: (next: number) => void;
  onReset: () => void;
  /** Which side the pane with that width is on. */
  pane: "start" | "end";
  className?: string;
}

/** The line between two panes. Drag it, or focus it and use the arrow keys, Home and End. A double click sets it back. */
export function SplitPaneResizer({ label, width, onResize, onReset, pane, className }: Props) {
  const from = useRef<{ x: number; width: number } | null>(null);
  /** Which way is wider: to the right for a pane on the left, and the other way round in right-to-left pages. */
  const sign = () => (pane === "start" ? 1 : -1) * (document.documentElement.dir === "rtl" ? -1 : 1);
  const keys = (event: KeyboardEvent) => {
    const step = event.shiftKey ? 48 : 16;
    const next = { ArrowRight: width + sign() * step, ArrowLeft: width - sign() * step, Home: LIST_WIDTH.min, End: LIST_WIDTH.max }[event.key];
    if (next === undefined) return;
    event.preventDefault();
    onResize(next);
  };
  const drag = (event: PointerEvent<HTMLDivElement>) => {
    if (from.current) onResize(from.current.width + sign() * (event.clientX - from.current.x));
  };
  return (
    <div
      role="separator"
      tabIndex={0}
      aria-orientation="vertical"
      aria-label={label}
      aria-valuemin={LIST_WIDTH.min}
      aria-valuemax={LIST_WIDTH.max}
      aria-valuenow={width}
      onKeyDown={keys}
      onDoubleClick={onReset}
      onPointerDown={(event) => {
        if (event.button) return;
        event.currentTarget.setPointerCapture(event.pointerId);
        from.current = { x: event.clientX, width };
      }}
      onPointerMove={drag}
      onPointerUp={() => (from.current = null)}
      onPointerCancel={() => (from.current = null)}
      className={clsx("group mx-[calc((var(--card-gap)-9px)/2)] flex w-[9px] shrink-0 cursor-col-resize touch-none justify-center self-stretch rounded-sm select-none", className)}
    >
      <span aria-hidden className="w-px bg-line transition-colors duration-(--dur-fast) group-hover:bg-accent group-focus-visible:w-0.5 group-focus-visible:bg-accent group-active:bg-accent" />
    </div>
  );
}
