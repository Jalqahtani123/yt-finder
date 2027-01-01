import { Menu, Search } from "lucide-react";
import { useCallback, useEffect, useState, type ReactNode } from "react";
import { useLocation } from "react-router";
import { useKeys } from "../hooks/useKeys";
import { useMedia } from "../hooks/useMedia";
import { useLiveEvents } from "../lib/events";
import { t } from "../lib/i18n";
import { useAuth, useWorkspace } from "../lib/session";
import { read, write } from "../lib/storage";
import { CommandPalette } from "./CommandPalette";
import { MenuDrawer, Sidebar, TabBar } from "./Sidebar";
import { Badge, IconButton, Kbd } from "./ui";
import { UpdateBanner } from "./Updates";

const COLLAPSED = "scoutos.sidebar.collapsed";

export function Shell({ children }: { children: ReactNode }) {
  const { data: auth } = useAuth();
  const workspace = useWorkspace();
  const connected = useLiveEvents(workspace?.id);
  const { pathname } = useLocation();
  const roomy = useMedia("(min-width: 64rem)");
  const [collapsed, setCollapsed] = useState(() => read(COLLAPSED) === "true");
  const [menu, setMenu] = useState(false);
  const [palette, setPalette] = useState(false);
  const rail = !roomy || collapsed;
  const mac = /Mac|iP/.test(navigator.userAgent);

  const collapse = useCallback(
    () =>
      setCollapsed((was) => {
        write(COLLAPSED, String(!was));
        return !was;
      }),
    [],
  );
  useKeys((event) => {
    if (event.key !== "[" || !roomy) return false;
    collapse();
    return true;
  });
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        setPalette((value) => !value);
      }
    };
    addEventListener("keydown", onKey);
    return () => removeEventListener("keydown", onKey);
  }, []);

  return (
    <div className={rail ? "min-h-dvh md:ps-16" : "min-h-dvh md:ps-62"}>
      <a href="#main" className="sr-only focus:not-sr-only focus:fixed focus:start-2 focus:top-2 focus:z-50 focus:rounded-md focus:bg-elevated focus:px-3 focus:py-2 focus:shadow-overlay">
        {t("common.skip")}
      </a>
      <aside className={`fixed inset-y-0 start-0 z-20 hidden border-e border-line bg-sunken md:block ${rail ? "w-16" : "w-62"}`}>
        <Sidebar connected={connected} rail={rail} onCollapse={roomy ? collapse : undefined} />
      </aside>
      <header className="sticky top-0 z-10 flex h-13 items-center gap-2 border-b border-line bg-canvas px-3 sm:px-5">
        <IconButton className="-ms-1.5 md:hidden" label={t("common.menu")} aria-haspopup="dialog" onClick={() => setMenu(true)}>
          <Menu className="size-5" />
        </IconButton>
        <button
          type="button"
          onClick={() => setPalette(true)}
          className="press flex h-(--control-h) min-w-0 flex-1 items-center gap-2 rounded-md border border-line bg-surface px-2.5 text-sm text-ink-muted hover:border-line-strong sm:max-w-80 md:h-8"
        >
          <Search className="size-3.5 shrink-0" aria-hidden />
          <span className="flex-1 truncate text-start">{t("common.palette.open")}</span>
          <span className="hidden sm:block">
            <Kbd>{mac ? "⌘K" : "Ctrl K"}</Kbd>
          </span>
        </button>
        <div className="ms-auto flex items-center gap-2">
          {workspace?.is_demo && <Badge tone="accent">{t("common.demo")}</Badge>}
          {auth?.dry_run && (
            <Badge tone="warning" title={t("common.dryRunHelp")}>
              {t("common.dryRun")}
            </Badge>
          )}
        </div>
      </header>
      <UpdateBanner />
      <main id="main" tabIndex={-1} className="mx-auto max-w-7xl px-3 pt-5 pb-[calc(5.5rem+env(safe-area-inset-bottom))] outline-none sm:px-5 md:pb-10">
        {children}
      </main>
      <TabBar onMore={() => setMenu(true)} />
      {menu && <MenuDrawer key={pathname} connected={connected} onClose={() => setMenu(false)} />}
      <CommandPalette open={palette} onClose={() => setPalette(false)} />
    </div>
  );
}

export function PageHeader({ title, lead, actions }: { title: string; lead?: string; actions?: ReactNode }) {
  return (
    <div className="mb-5 flex flex-wrap items-end justify-between gap-3">
      <div className="min-w-0">
        <h1 className="text-2xl font-semibold">{title}</h1>
        {lead && <p className="mt-1 max-w-2xl text-ink-secondary">{lead}</p>}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </div>
  );
}
