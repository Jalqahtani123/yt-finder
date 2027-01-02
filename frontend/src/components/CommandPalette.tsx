import { useQueryClient } from "@tanstack/react-query";
import { Archive, Bookmark, ChevronRight, CornerDownLeft, DatabaseBackup, Download, Keyboard, ListPlus, Palette, PanelLeft, Pause, Play, Puzzle, Rows3, RotateCw, Search, Settings2 } from "lucide-react";
import { useEffect, useId, useMemo, useRef, useState, type ReactNode } from "react";
import { useNavigate } from "react-router";
import { NAV } from "../app/nav";
import { useFocusTrap } from "../hooks/useFocusTrap";
import { api } from "../lib/api";
import { useCurrent } from "../lib/current";
import { openExport } from "../lib/exporting";
import { t } from "../lib/i18n";
import { actionName, canRun, usePluginAction, usePlugins } from "../lib/plugins";
import { useSavedViews } from "../lib/savedViews";
import { hrefOf, useSearch } from "../lib/search";
import { useCan } from "../lib/session";
import { readJson, writeJson } from "../lib/storage";
import { THEMES, useTheme } from "../lib/theme";
import { toast, toastError } from "../lib/toast";
import { forAdmins, SECTIONS } from "../pages/settings/list";
import { actionsFor } from "./PluginActions";
import { groupName, HitLine } from "./SearchResults";
import { Kbd } from "./ui";

interface Command {
  id: string;
  group: string;
  label: string;
  face: ReactNode;
  /** More words to find it by. */
  also?: string;
  keys?: string;
  /** Opens a list of its own instead of doing something. */
  page?: "finders";
  /** Offered again at the top. Left out for what is about one lead. */
  again?: boolean;
  run?: () => void;
}

const RECENT = "scoutos.palette.recents";
const recents = (): string[] => {
  const stored = readJson(RECENT);
  return Array.isArray(stored) ? stored.filter((id): id is string => typeof id === "string").slice(0, 5) : [];
};

/** Every word has to be somewhere in it, in any order. */
const fits = (command: Command, words: string[]) => {
  const text = `${command.label} ${command.group} ${command.also ?? ""}`.toLowerCase();
  return words.every((word) => text.includes(word));
};

export function CommandPalette({ open, onClose, onShortcuts, onSidebar }: { open: boolean; onClose: () => void; onShortcuts: () => void; onSidebar?: () => void }) {
  return open ? <PaletteBody onClose={onClose} onShortcuts={onShortcuts} onSidebar={onSidebar} /> : null;
}

function useCommands(onShortcuts: () => void, onSidebar?: () => void): { root: Command[]; finders: Command[] } {
  const navigate = useNavigate();
  const client = useQueryClient();
  const canReview = useCan("REVIEWER");
  const isAdmin = useCan("ADMIN");
  const plugins = usePlugins().data;
  const current = useCurrent();
  const { mutate: runAction } = usePluginAction();
  const { views } = useSavedViews();
  const { theme, setTheme, density, setDensity } = useTheme();
  return useMemo(() => {
    const go = (to: string) => () => void navigate(to);
    const call = (path: string, done: string | null, key: string) => () =>
      void api
        .post(path)
        .then(() => {
          if (done) toast(done);
          return client.invalidateQueries({ queryKey: [key] });
        })
        .catch(toastError);
    const icon = "size-4 text-ink-secondary";
    const root: Command[] = [];

    const context = t("common.palette.context");
    if (canReview && current)
      // Actions that ask something first are left to the lead's own menu, where it is asked.
      for (const action of actionsFor(plugins?.actions ?? [], current.type))
        if (!action.confirm) root.push({ id: `do-${action.plugin_id}-${action.id}`, group: context, label: t("common.palette.forCurrent", { action: actionName(action), title: current.title }), face: <ListPlus className={icon} />, run: () => runAction({ action, ref: current.ref }) });

    const quick = t("common.palette.actions");
    const add = (command: Omit<Command, "group">) => root.push({ group: quick, again: true, ...command });
    const finders = canReview ? (plugins?.items.filter(canRun) ?? []).map((plugin): Command => ({ id: `run-${plugin.id}`, group: t("common.palette.finders"), label: t("common.palette.runPlugin", { name: plugin.name }), face: <Puzzle className={icon} />, again: true, run: go(`/plugins?run=${plugin.id}`) })) : [];
    if (finders.length) add({ id: "finders", label: t("common.palette.runFinder"), face: <Puzzle className={icon} />, page: "finders", again: false });
    if (canReview) {
      add({ id: "once", label: t("dashboard.engine.once"), face: <RotateCw className={icon} />, run: call("/engine/run-once", null, "dashboard") });
      add({ id: "start", label: t("common.palette.startEngine"), face: <Play className={icon} />, run: call("/engine/start", t("dashboard.engine.running"), "dashboard") });
      add({ id: "pause", label: t("common.palette.pauseEngine"), face: <Pause className={icon} />, run: call("/engine/pause", t("dashboard.engine.idle"), "dashboard") });
    }
    for (const item of THEMES) if (item.id !== theme) add({ id: `theme-${item.id}`, label: t("common.palette.theme", { name: t(item.label) }), also: t("appearance.theme"), face: <Palette className={icon} />, run: () => setTheme(item.id) });
    add({ id: "density", label: t("common.palette.density", { name: t(density === "compact" ? "appearance.comfortable" : "appearance.compact") }), face: <Rows3 className={icon} />, run: () => setDensity(density === "compact" ? "comfortable" : "compact") });
    if (onSidebar) add({ id: "sidebar", label: t("shortcuts.sidebar"), face: <PanelLeft className={icon} />, keys: "[", run: onSidebar });
    add({ id: "export-view", label: t("common.palette.exportView"), face: <Download className={icon} />, run: () => openExport() });
    if (isAdmin) {
      add({ id: "export", label: t("common.palette.exportBackup"), face: <Archive className={icon} />, run: go("/settings/backups?export=1") });
      add({ id: "backup", label: t("common.palette.backup"), face: <DatabaseBackup className={icon} />, run: call("/backups", t("common.palette.backedUp"), "backups") });
    }
    add({ id: "shortcuts", label: t("shortcuts.title"), face: <Keyboard className={icon} />, keys: "?", run: onShortcuts });

    for (const view of views) root.push({ id: `view-${view.id}`, group: t("queue.views.title"), again: true, label: view.name, also: t("queue.title"), face: <Bookmark className={icon} />, run: go(`/queue?${view.query}`) });
    const jump = t("common.palette.go");
    for (const item of NAV) root.push({ id: item.to, group: jump, again: true, label: t(item.label), face: <item.icon className={icon} />, keys: `G ${item.chord.toUpperCase()}`, run: go(item.to) });
    for (const section of SECTIONS) if (isAdmin || !forAdmins(section)) root.push({ id: `settings-${section.id}`, group: jump, again: true, label: t("common.palette.settings", { name: t(`settings.sections.${section.id}`) }), face: <Settings2 className={icon} />, run: go(`/settings/${section.id}`) });
    return { root, finders };
  }, [navigate, client, canReview, isAdmin, plugins, current, runAction, theme, setTheme, density, setDensity, onShortcuts, onSidebar, views]);
}

function PaletteBody({ onClose, onShortcuts, onSidebar }: { onClose: () => void; onShortcuts: () => void; onSidebar?: () => void }) {
  const id = useId();
  const navigate = useNavigate();
  const dialog = useRef<HTMLDialogElement>(null);
  const list = useRef<HTMLDivElement>(null);
  const [typed, setTyped] = useState("");
  const [index, setIndex] = useState(0);
  const [page, setPage] = useState<"root" | "finders">("root");
  const [earlier] = useState(recents);
  const { root, finders } = useCommands(onShortcuts, onSidebar);
  const { needle, hits } = useSearch(page === "root" ? typed : "", 4);
  useFocusTrap(dialog, true, onClose, (node) => node.querySelector("input"));

  const words = typed.toLowerCase().split(/\s+/).filter(Boolean);
  const source = page === "finders" ? finders : [...root, ...(words.length ? finders : [])];
  const shown: Command[] = [
    ...(page === "root" && !words.length ? earlier.flatMap((key) => [...root, ...finders].filter((command) => command.id === key).map((command) => ({ ...command, id: `again-${key}`, group: t("common.palette.recent") }))) : []),
    ...source.filter((command) => fits(command, words)),
    ...(words.length ? hits.map((hit): Command => ({ id: `hit-${hit.kind}-${hit.id}`, group: groupName(hit.kind), label: hit.title, face: <HitLine hit={hit} typed={needle} />, run: () => void navigate(hrefOf(hit)) })) : []),
  ];
  const active = Math.min(index, Math.max(0, shown.length - 1));
  useEffect(() => {
    void list.current?.querySelector("[aria-selected=true]")?.scrollIntoView({ block: "nearest" });
  }, [active]);

  const turnTo = (next: "root" | "finders") => {
    setPage(next);
    setTyped("");
    setIndex(0);
  };
  const choose = (command: Command | undefined) => {
    if (!command) return;
    if (command.page) return turnTo(command.page);
    const key = command.id.replace(/^again-/, "");
    if (command.again) writeJson(RECENT, [key, ...recents().filter((other) => other !== key)].slice(0, 5));
    onClose();
    command.run?.();
  };

  return (
    <dialog
      ref={dialog}
      aria-modal="true"
      aria-label={t("common.palette.title")}
      onMouseDown={(event) => event.target === dialog.current && onClose()}
      className="pop mx-auto mt-[12vh] w-[calc(100vw-2rem)] max-w-xl overflow-hidden rounded-lg bg-elevated p-0 shadow-overlay max-md:mt-3"
    >
      <div className="flex items-center gap-2.5 border-b border-line px-4">
        <Search className="size-4 shrink-0 text-ink-muted" aria-hidden />
        {page === "finders" && <span className="shrink-0 rounded bg-sunken px-2 py-0.5 text-sm text-ink-secondary">{t("common.palette.finders")}</span>}
        <input
          role="combobox"
          aria-expanded="true"
          aria-controls={`${id}-list`}
          aria-autocomplete="list"
          aria-activedescendant={shown[active] ? `${id}-${shown[active].id}` : undefined}
          aria-label={t("common.palette.title")}
          value={typed}
          placeholder={t(page === "finders" ? "common.palette.whichFinder" : "common.palette.open")}
          autoComplete="off"
          spellCheck={false}
          onChange={(event) => {
            setTyped(event.target.value);
            setIndex(0);
          }}
          onKeyDown={(event) => {
            const count = Math.max(1, shown.length);
            if (event.key === "ArrowDown") setIndex((active + 1) % count);
            else if (event.key === "ArrowUp") setIndex((active - 1 + count) % count);
            else if (event.key === "Home") setIndex(0);
            else if (event.key === "End") setIndex(count - 1);
            else if (event.key === "Enter") choose(shown[active]);
            else if (event.key === "Backspace" && !typed && page !== "root") turnTo("root");
            else return;
            event.preventDefault();
          }}
          className="h-12 w-full min-w-0 bg-transparent text-lg outline-none placeholder:text-ink-muted"
        />
      </div>
      <div ref={list} id={`${id}-list`} role="listbox" aria-label={t("common.palette.title")} className="scroll-slim max-h-[min(24rem,60dvh)] overflow-y-auto p-1.5">
        {[...new Set(shown.map((command) => command.group))].map((group) => (
          <div key={group} role="group" aria-label={group}>
            <p aria-hidden className="px-2.5 pt-2 pb-1 text-xs text-ink-muted">
              {group}
            </p>
            {shown.map((command, at) =>
              command.group === group ? (
                <div
                  key={command.id}
                  id={`${id}-${command.id}`}
                  role="option"
                  aria-selected={at === active}
                  onPointerMove={() => setIndex(at)}
                  onClick={() => choose(command)}
                  className={`flex min-h-9 cursor-pointer items-center gap-2.5 rounded-md px-2.5 py-1.5 text-base max-md:min-h-11 ${at === active ? "bg-sunken" : ""}`}
                >
                  {command.face}
                  {!command.id.startsWith("hit-") && <span className="min-w-0 flex-1 truncate">{command.label}</span>}
                  {command.keys && <Kbd className="max-md:hidden">{command.keys}</Kbd>}
                  {command.page ? <ChevronRight className="size-4 text-ink-muted rtl:-scale-x-100" aria-hidden /> : at === active && <CornerDownLeft className="size-3.5 text-ink-muted max-md:hidden" aria-hidden />}
                </div>
              ) : null,
            )}
          </div>
        ))}
        {!shown.length && <p className="px-3 py-8 text-center text-sm text-ink-secondary">{t("common.palette.empty", { query: typed })}</p>}
      </div>
    </dialog>
  );
}
