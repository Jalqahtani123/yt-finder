import { useQueryClient } from "@tanstack/react-query";
import { CircleHelp, Menu } from "lucide-react";
import { useCallback, useEffect, useState, type ReactNode } from "react";
import { useLocation, useNavigate } from "react-router";
import { useChords } from "../hooks/useChords";
import { useKeys } from "../hooks/useKeys";
import { useMedia } from "../hooks/useMedia";
import { useLiveEvents } from "../lib/events";
import { t } from "../lib/i18n";
import { useAuth, useWorkspace, useWorkspaces } from "../lib/session";
import { read, write } from "../lib/storage";
import { CommandPalette } from "./CommandPalette";
import { ConnectionBanner } from "./ConnectionBanner";
import { ErrorBoundary } from "./ErrorBoundary";
import { ExportBuilderModal } from "./ExportBuilderModal";
import { QuickSearch } from "./QuickSearch";
import { ShortcutSheet } from "./ShortcutSheet";
import { MenuDrawer, Sidebar, TabBar } from "./Sidebar";
import { Badge, IconButton, PageSkeleton } from "./ui";
import { UpdateBanner } from "./Updates";

const COLLAPSED = "scoutos.sidebar.collapsed";

export function Shell({ children }: { children: ReactNode }) {
  const { data: auth } = useAuth();
  const workspace = useWorkspace();
  const workspaces = useWorkspaces();
  const { connected, lost, retry } = useLiveEvents(workspace?.id);
  const client = useQueryClient();
  const { pathname } = useLocation();
  const navigate = useNavigate();
  const roomy = useMedia("(min-width: 64rem)");
  const [collapsed, setCollapsed] = useState(() => read(COLLAPSED) === "true");
  const [menu, setMenu] = useState(false);
  const [palette, setPalette] = useState(false);
  const [keys, setKeys] = useState(false);
  const rail = !roomy || collapsed;
  const openPalette = useCallback(() => setPalette(true), []);
  const openKeys = useCallback(() => setKeys(true), []);
  const closeKeys = useCallback(() => setKeys(false), []);

  const collapse = useCallback(
    () =>
      setCollapsed((was) => {
        write(COLLAPSED, String(!was));
        return !was;
      }),
    [],
  );
  useChords((to) => void navigate(to));
  useKeys((event) => {
    if (event.key === "?") setKeys(true);
    else if (event.key === "[" && roomy) collapse();
    else return false;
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
        <QuickSearch onCommands={openPalette} />
        <div className="ms-auto flex items-center gap-2">
          {workspace?.is_demo && <Badge tone="accent">{t("common.demo")}</Badge>}
          {auth?.dry_run && (
            <Badge tone="warning" title={t("common.dryRunHelp")}>
              {t("common.dryRun")}
            </Badge>
          )}
          <IconButton className="max-md:hidden" label={t("shortcuts.title")} aria-haspopup="dialog" onClick={openKeys}>
            <CircleHelp className="size-4" />
          </IconButton>
        </div>
      </header>
      <ConnectionBanner lost={lost} retry={retry} />
      <UpdateBanner />
      <main id="main" tabIndex={-1} className="mx-auto max-w-7xl px-3 pt-5 pb-[calc(5.5rem+env(safe-area-inset-bottom))] outline-none sm:px-5 md:pb-10">
        {/* Money, languages and how a page was left all depend on the workspace. */}
        {workspaces.data || workspaces.error ? (
          <ErrorBoundary at={pathname} onReset={() => client.removeQueries({ type: "inactive" })}>
            {children}
          </ErrorBoundary>
        ) : (
          <PageSkeleton />
        )}
      </main>
      <TabBar onMore={() => setMenu(true)} />
      {menu && <MenuDrawer key={pathname} connected={connected} onClose={() => setMenu(false)} />}
      <CommandPalette open={palette} onClose={() => setPalette(false)} onShortcuts={openKeys} onSidebar={roomy ? collapse : undefined} />
      <ExportBuilderModal />
      {keys && <ShortcutSheet onClose={closeKeys} />}
    </div>
  );
}

export function PageHeader({ title, lead, actions }: { title: string; lead?: string; actions?: ReactNode }) {
  return (
    <div className={`mb-5 flex flex-wrap justify-between gap-3 ${lead ? "items-end" : "items-center"}`}>
      <div className="min-w-0">
        <h1 className="text-2xl font-semibold">{title}</h1>
        {lead && <p className="mt-1 max-w-2xl text-ink-secondary">{lead}</p>}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </div>
  );
}
