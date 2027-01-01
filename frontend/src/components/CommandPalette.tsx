import { useQuery, useQueryClient } from "@tanstack/react-query";
import { CornerDownLeft, Moon, Pause, Play, Puzzle, RotateCw, Search, ListPlus } from "lucide-react";
import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { useNavigate } from "react-router";
import { NAV } from "../app/nav";
import { api } from "../lib/api";
import { useCurrent } from "../lib/current";
import { t } from "../lib/i18n";
import { actionName, canRun, usePluginAction, usePlugins } from "../lib/plugins";
import { useCan } from "../lib/session";
import { useTheme } from "../lib/theme";
import { toastError } from "../lib/toast";
import type { Found } from "../lib/types";
import { KindTile } from "./EntityCard";
import { actionsFor } from "./PluginActions";
import { Avatar } from "./ui";

interface Command {
  id: string;
  group: string;
  label: string;
  icon: ReactNode;
  run: () => void;
}

export function CommandPalette({ open, onClose }: { open: boolean; onClose: () => void }) {
  return open ? <PaletteBody onClose={onClose} /> : null;
}

function PaletteBody({ onClose }: { onClose: () => void }) {
  const navigate = useNavigate();
  const client = useQueryClient();
  const canReview = useCan("REVIEWER");
  const plugins = usePlugins().data;
  const current = useCurrent();
  const { mutate: runAction } = usePluginAction();
  const { togglePolarity } = useTheme();
  const dialog = useRef<HTMLDialogElement>(null);
  const [query, setQuery] = useState("");
  const [index, setIndex] = useState(0);

  useEffect(() => {
    dialog.current?.showModal();
  }, []);

  const commands = useMemo<Command[]>(() => {
    const engine = (action: string) => () => {
      void api
        .post(`/engine/${action}`)
        .then(() => client.invalidateQueries({ queryKey: ["dashboard"] }))
        .catch(toastError);
    };
    const list: Command[] = NAV.map((item) => ({
      id: item.to,
      group: t("common.palette.go"),
      label: t(item.label),
      icon: <item.icon className="size-4" />,
      run: () => void navigate(item.to),
    }));
    const group = t("common.palette.actions");
    if (canReview) {
      // Plugin actions that need a confirmation are left to the queue, where it is asked.
      for (const action of current ? actionsFor(plugins?.actions ?? [], current.type) : [])
        if (!action.confirm)
          list.push({ id: `do-${action.plugin_id}-${action.id}`, group: t("common.palette.tools"), label: t("common.palette.forCurrent", { action: actionName(action), title: current!.title }), icon: <ListPlus className="size-4" />, run: () => runAction({ action, ref: current!.ref }) });
      for (const plugin of plugins?.items.filter(canRun) ?? []) list.push({ id: `run-${plugin.id}`, group: t("common.palette.tools"), label: t("common.palette.runPlugin", { name: plugin.name }), icon: <Puzzle className="size-4" />, run: () => void navigate(`/plugins?run=${plugin.id}`) });
      list.push(
        { id: "once", group, label: t("dashboard.engine.once"), icon: <RotateCw className="size-4" />, run: engine("run-once") },
        { id: "start", group, label: `${t("dashboard.engine.start")}: ${t("dashboard.engine.running")}`, icon: <Play className="size-4" />, run: engine("start") },
        { id: "pause", group, label: `${t("dashboard.engine.pause")}: ${t("dashboard.engine.idle")}`, icon: <Pause className="size-4" />, run: engine("pause") },
      );
    }
    list.push({ id: "theme", group, label: t("common.toLight"), icon: <Moon className="size-4" />, run: togglePolarity });
    return list;
  }, [navigate, client, canReview, plugins, current, runAction, togglePolarity]);

  const needle = query.trim().toLowerCase();
  const { data: found = [] } = useQuery({
    queryKey: ["entities", "search", needle],
    queryFn: () => api.get<Found[]>(`/entities/search?q=${encodeURIComponent(needle)}`),
    enabled: needle.length > 1,
  });
  const matches: Command[] = [
    ...commands.filter((command) => command.label.toLowerCase().includes(needle)),
    ...found.map((item) => ({
      id: item.ref.replace(":", "-"),
      group: t("common.palette.found"),
      label: `${item.title} ${item.subtitle}`,
      icon: item.entity_type === "creator" ? <Avatar name={item.title} size={20} /> : <KindTile type={item.entity_type} size={20} />,
      run: () => void navigate(item.entity_type === "creator" ? `/queue?creator=${item.id}` : `/queue?type=${item.entity_type}&entity=${item.id}`),
    })),
  ];
  const active = Math.min(index, Math.max(0, matches.length - 1));
  const choose = (command: Command | undefined) => {
    if (!command) return;
    onClose();
    command.run();
  };

  return (
    <dialog
      ref={dialog}
      aria-label={t("common.palette.title")}
      onCancel={(event) => {
        event.preventDefault();
        onClose();
      }}
      onMouseDown={(event) => event.target === dialog.current && onClose()}
      className="rise mx-auto mt-[12vh] w-[calc(100vw-2rem)] max-w-xl overflow-hidden rounded-xl border border-line bg-elevated p-0 shadow-pop"
    >
      <div className="flex items-center gap-2.5 border-b border-line px-4">
        <Search className="size-4 shrink-0 text-ink-muted" aria-hidden />
        <input
          autoFocus
          role="combobox"
          aria-expanded
          aria-controls="palette-list"
          aria-activedescendant={matches[active] ? `palette-${matches[active].id}` : undefined}
          value={query}
          placeholder={t("common.palette.open")}
          onChange={(event) => {
            setQuery(event.target.value);
            setIndex(0);
          }}
          onKeyDown={(event) => {
            if (event.key === "ArrowDown") setIndex((active + 1) % Math.max(1, matches.length));
            else if (event.key === "ArrowUp") setIndex((active - 1 + matches.length) % Math.max(1, matches.length));
            else if (event.key === "Enter") choose(matches[active]);
            else return;
            event.preventDefault();
          }}
          className="h-12 w-full bg-transparent text-lg outline-none placeholder:text-ink-muted"
        />
      </div>
      <ul id="palette-list" role="listbox" aria-label={t("common.palette.title")} className="scroll-slim max-h-80 overflow-y-auto p-1.5">
        {matches.map((command, i) => (
          <li key={command.id} role="presentation">
            {command.group !== matches[i - 1]?.group && <div className="px-2.5 pt-2 pb-1 text-xs text-ink-muted">{command.group}</div>}
            <button
              type="button"
              id={`palette-${command.id}`}
              role="option"
              aria-selected={i === active}
              tabIndex={-1}
              onMouseMove={() => setIndex(i)}
              onClick={() => choose(command)}
              className={`flex w-full items-center gap-2.5 rounded-md px-2.5 py-2 text-start text-base ${i === active ? "bg-sunken" : "text-ink-secondary"}`}
            >
              {command.icon}
              <span className="flex-1 truncate text-ink">{command.label}</span>
              {i === active && <CornerDownLeft className="size-3.5 text-ink-muted" aria-hidden />}
            </button>
          </li>
        ))}
        {!matches.length && <li className="px-3 py-8 text-center text-sm text-ink-secondary">{t("common.palette.empty", { query })}</li>}
      </ul>
    </dialog>
  );
}
