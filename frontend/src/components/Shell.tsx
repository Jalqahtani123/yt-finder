import { useQueryClient } from "@tanstack/react-query";
import clsx from "clsx";
import { ChevronsUpDown, LogOut, Menu, Moon, Search, Sun, X } from "lucide-react";
import { useEffect, useState, type ReactNode } from "react";
import { Link, NavLink, useLocation, useNavigate } from "react-router";
import { NAV } from "../app/nav";
import { api } from "../lib/api";
import { useLiveEvents } from "../lib/events";
import { t } from "../lib/i18n";
import { useAuth, useCan, useWorkspace, useWorkspaces } from "../lib/session";
import { toggleTheme, useTheme } from "../lib/theme";
import { toastError } from "../lib/toast";
import { CommandPalette } from "./CommandPalette";
import { Mark } from "./Logo";
import { Badge, IconButton, Kbd } from "./ui";
import { UpdateBanner } from "./Updates";

function WorkspaceSwitcher() {
  const { data } = useWorkspaces();
  const client = useQueryClient();
  const navigate = useNavigate();
  const isAdmin = useCan("ADMIN");
  const change = async (value: string) => {
    if (value === "new") return navigate("/onboarding");
    try {
      await api.post(`/workspaces/${value}/switch`);
      await client.invalidateQueries();
    } catch (error) {
      toastError(error);
    }
  };
  return (
    <div className="relative">
      <select
        aria-label={t("common.workspace")}
        value={data?.current_id ?? ""}
        onChange={(event) => void change(event.target.value)}
        className="h-9 w-full appearance-none truncate rounded-md border border-line bg-surface pr-8 pl-3 text-sm font-medium hover:border-line-strong"
      >
        {data?.items.map((item) => (
          <option key={item.id} value={item.id}>
            {item.name}
          </option>
        ))}
        {isAdmin && <option value="new">+ {t("common.newWorkspace")}</option>}
      </select>
      <ChevronsUpDown className="pointer-events-none absolute top-2.5 right-2.5 size-4 text-faint" aria-hidden />
    </div>
  );
}

const linkClass = ({ isActive }: { isActive: boolean }) =>
  clsx(
    "flex h-9 items-center gap-2.5 rounded-md px-2.5 text-sm transition-colors",
    isActive ? "bg-sunken font-medium text-ink" : "text-muted hover:bg-sunken hover:text-ink",
  );

function Sidebar({ connected }: { connected: boolean }) {
  const { data: auth } = useAuth();
  const client = useQueryClient();
  const theme = useTheme();
  const signOut = async () => {
    await api.post("/auth/logout").catch(toastError);
    client.clear();
    location.assign("/login");
  };
  return (
    <div className="flex h-full flex-col gap-4 p-3">
      <Link to="/" className="flex items-center gap-2.5 px-1.5 pt-1.5 text-[15px] font-semibold tracking-tight">
        <Mark /> {t("common.app")}
      </Link>
      <WorkspaceSwitcher />
      <nav aria-label={t("common.nav.label")} className="grid gap-0.5">
        {NAV.map((item) => (
          <NavLink key={item.to} to={item.to} end={item.to === "/"} className={linkClass}>
            <item.icon className="size-4 shrink-0" aria-hidden />
            {t(item.label)}
          </NavLink>
        ))}
      </nav>
      <div className="mt-auto grid gap-2 border-t border-line pt-3">
        <div className="flex items-center gap-2 px-1.5 text-[13px] text-muted" role="status">
          <span className={clsx("size-2 rounded-full", connected ? "bg-good" : "bg-warn")} aria-hidden />
          {t(connected ? "common.live" : "common.offline")}
        </div>
        <div className="flex items-center justify-between gap-1 pl-1.5">
          <span className="min-w-0 truncate text-[13px] font-medium">{auth?.user?.username}</span>
          <span className="flex">
            <IconButton label={t("common.theme")} onClick={toggleTheme}>
              {theme === "dark" ? <Sun className="size-4" /> : <Moon className="size-4" />}
            </IconButton>
            <IconButton label={t("common.signOut")} onClick={() => void signOut()}>
              <LogOut className="size-4" />
            </IconButton>
          </span>
        </div>
      </div>
    </div>
  );
}

export function Shell({ children }: { children: ReactNode }) {
  const { data: auth } = useAuth();
  const workspace = useWorkspace();
  const connected = useLiveEvents(workspace?.id);
  const { pathname } = useLocation();
  const [menuPath, setMenuPath] = useState<string | null>(null);
  const [palette, setPalette] = useState(false);
  const menuOpen = menuPath === pathname; // navigating closes the menu
  const mac = /Mac|iP/.test(navigator.userAgent);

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
    <div className="min-h-dvh lg:pl-60">
      <a href="#main" className="sr-only focus:not-sr-only focus:fixed focus:top-2 focus:left-2 focus:z-50 focus:rounded focus:bg-raised focus:px-3 focus:py-2">
        Skip to content
      </a>
      <aside className="fixed inset-y-0 left-0 z-20 hidden w-60 border-r border-line bg-bg lg:block">
        <Sidebar connected={connected} />
      </aside>
      {menuOpen && (
        <div className="fixed inset-0 z-40 lg:hidden">
          <button type="button" aria-label={t("common.close")} className="absolute inset-0 bg-black/45" onClick={() => setMenuPath(null)} />
          <aside className="absolute inset-y-0 left-0 w-72 max-w-[85vw] border-r border-line bg-bg">
            <Sidebar connected={connected} />
          </aside>
        </div>
      )}
      <header className="sticky top-0 z-10 flex h-13 items-center gap-2 border-b border-line bg-bg/85 px-3 backdrop-blur-md sm:px-5">
        <IconButton className="lg:hidden" label={t("common.menu")} onClick={() => setMenuPath(menuOpen ? null : pathname)}>
          {menuOpen ? <X className="size-5" /> : <Menu className="size-5" />}
        </IconButton>
        <button
          type="button"
          onClick={() => setPalette(true)}
          className="flex h-8 min-w-0 flex-1 items-center gap-2 rounded-md border border-line bg-surface px-2.5 text-[13px] text-faint transition hover:border-line-strong sm:max-w-72"
        >
          <Search className="size-3.5 shrink-0" aria-hidden />
          <span className="flex-1 truncate text-left">{t("common.palette.open")}</span>
          <span className="hidden sm:block">
            <Kbd>{mac ? "⌘K" : "Ctrl K"}</Kbd>
          </span>
        </button>
        <div className="ml-auto flex items-center gap-2">
          {workspace?.is_demo && <Badge tone="accent">{t("common.demo")}</Badge>}
          {auth?.dry_run && (
            <span title={t("common.dryRunHelp")}>
              <Badge tone="warn">{t("common.dryRun")}</Badge>
            </span>
          )}
        </div>
      </header>
      <UpdateBanner />
      <main id="main" className="mx-auto max-w-7xl px-3 pt-5 pb-24 sm:px-5 lg:pb-10">
        {children}
      </main>
      <nav aria-label={t("common.nav.label")} className="fixed inset-x-0 bottom-0 z-20 grid grid-cols-5 border-t border-line bg-bg/95 pb-[env(safe-area-inset-bottom)] backdrop-blur-md lg:hidden">
        {NAV.filter((item) => item.mobile).map((item) => (
          <NavLink key={item.to} to={item.to} end={item.to === "/"} className={({ isActive }) => clsx("flex flex-col items-center gap-1 py-2 text-[11px]", isActive ? "text-ink" : "text-faint")}>
            <item.icon className="size-5" aria-hidden />
            {t(item.mobile!)}
          </NavLink>
        ))}
      </nav>
      <CommandPalette open={palette} onClose={() => setPalette(false)} />
    </div>
  );
}

export function PageHeader({ title, lead, actions }: { title: string; lead?: string; actions?: ReactNode }) {
  return (
    <div className="mb-5 flex flex-wrap items-end justify-between gap-3">
      <div className="min-w-0">
        <h1 className="text-xl font-semibold tracking-tight">{title}</h1>
        {lead && <p className="mt-0.5 max-w-2xl text-muted">{lead}</p>}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </div>
  );
}
