import { useQueryClient } from "@tanstack/react-query";
import clsx from "clsx";
import { ChevronsUpDown, LogOut, Menu, Moon, PanelLeftClose, PanelLeftOpen, Sun, X } from "lucide-react";
import type { ReactNode } from "react";
import { Link, NavLink, useNavigate } from "react-router";
import { NAV, NAV_GROUPS, SETTINGS, type NavItem } from "../app/nav";
import { api } from "../lib/api";
import { useBadges, type Badges } from "../lib/badges";
import { t } from "../lib/i18n";
import { useAuth, useCan, useWorkspaces } from "../lib/session";
import { forget } from "../lib/storage";
import { useTheme } from "../lib/theme";
import { toastError } from "../lib/toast";
import { Drawer } from "./Dialog";
import { Mark } from "./Logo";
import { ThemeSwatches } from "./ThemePicker";
import { IconButton, Tip } from "./ui";

function WorkspaceSwitcher({ rail }: { rail?: boolean }) {
  const { data } = useWorkspaces();
  const client = useQueryClient();
  const navigate = useNavigate();
  const isAdmin = useCan("ADMIN");
  const current = data?.items.find((item) => item.id === data.current_id);
  const change = async (value: string) => {
    if (value === "new") return navigate("/onboarding");
    try {
      await api.post(`/workspaces/${value}/switch`);
      await client.invalidateQueries();
    } catch (error) {
      toastError(error);
    }
  };
  // In the rail the same select lies, invisible, over the first letter of the workspace.
  return (
    <div className={clsx("relative", rail && "mx-auto size-10")}>
      {rail && (
        <span aria-hidden className="grid size-10 place-items-center rounded-md border border-line bg-surface font-semibold">
          {current?.name[0]?.toUpperCase()}
        </span>
      )}
      <select
        aria-label={t("common.workspace")}
        title={current?.name}
        value={data?.current_id ?? ""}
        onChange={(event) => void change(event.target.value)}
        className={clsx("rounded-md text-base font-medium", rail ? "absolute inset-0 size-full opacity-0 focus-visible:opacity-100" : "h-(--control-h) w-full appearance-none truncate border border-line bg-surface ps-3 pe-8 hover:border-line-strong max-md:text-lg")}
      >
        {data?.items.map((item) => (
          <option key={item.id} value={item.id}>
            {item.name}
          </option>
        ))}
        {isAdmin && <option value="new">+ {t("common.newWorkspace")}</option>}
      </select>
      {!rail && <ChevronsUpDown className="pointer-events-none absolute end-2.5 top-1/2 size-4 -translate-y-1/2 text-ink-muted" aria-hidden />}
    </div>
  );
}

const live = (item: NavItem, badges?: Badges) => (item.to === "/browser" ? badges?.browser : null);
const countOf = (item: NavItem, badges?: Badges) => (item.count && badges ? badges[item.count] : 0);

/** A still dot: the browser is working, or waits for a person. */
const BrowserDot = ({ state, className }: { state: NonNullable<Badges["browser"]>; className?: string }) => (
  <span className={clsx("size-2 rounded-full", state === "needs_human" ? "bg-warning" : "bg-info", className)} role="img" aria-label={t(`common.nav.${state}`)} />
);

function Item({ item, rail, badges, onPick }: { item: NavItem; rail?: boolean; badges?: Badges; onPick?: () => void }) {
  const count = countOf(item, badges);
  const state = live(item, badges);
  const label = t(item.label);
  return (
    <Tip off={!rail} label={<>{label} {count > 0 && <span className="tnum text-ink-muted">{count}</span>}</>}>
      <NavLink
        to={item.to}
        end={item.to === "/"}
        onClick={onPick}
        className={({ isActive }) =>
          clsx(
            "press relative flex items-center rounded-md",
            rail ? "mx-auto size-10 justify-center" : "h-9 gap-2.5 ps-3 pe-2.5 max-md:h-11",
            isActive
              ? "bg-surface font-medium text-ink before:absolute before:inset-y-1.5 before:start-0 before:w-0.5 before:rounded-full before:bg-accent"
              : "text-ink-secondary hover:bg-surface hover:text-ink",
          )
        }
      >
        <item.icon className={clsx("shrink-0", rail ? "size-5" : "size-4")} aria-hidden />
        <span className={clsx("min-w-0 flex-1 truncate", rail && "sr-only")}>{label}</span>
        {state && <BrowserDot state={state} className={rail ? "absolute end-1.5 top-1.5" : ""} />}
        {count > 0 &&
          (rail ? (
            <>
              <span className="absolute end-1.5 top-1.5 size-1.5 rounded-full bg-accent" aria-hidden />
              <span className="sr-only">{count}</span>
            </>
          ) : (
            <span className="tnum text-xs text-ink-muted">{count}</span>
          ))}
      </NavLink>
    </Tip>
  );
}

function Navigation({ rail, onPick }: { rail?: boolean; onPick?: () => void }) {
  const badges = useBadges();
  return (
    <nav aria-label={t("common.nav.label")} className="grid gap-4">
      {NAV_GROUPS.map((group) => (
        <div key={group.id} role="group" aria-label={t(`common.nav.groups.${group.id}`)} className="grid gap-0.5">
          {rail ? <span className="mx-auto mb-1.5 h-px w-6 bg-line first:hidden" aria-hidden /> : <span className="px-3 pb-1 text-xs text-ink-muted" aria-hidden>{t(`common.nav.groups.${group.id}`)}</span>}
          {group.items.map((item) => (
            <Item key={item.to} item={item} rail={rail} badges={badges} onPick={onPick} />
          ))}
        </div>
      ))}
    </nav>
  );
}

function useSignOut() {
  const client = useQueryClient();
  return async () => {
    await api.post("/auth/logout").catch(toastError);
    client.clear();
    forget("scoutos.palette.recents", "scoutos.noteDraft."); // a shared computer keeps nothing of this person
    location.assign("/login");
  };
}

function Polarity() {
  const { polarity, togglePolarity } = useTheme();
  return (
    <IconButton label={t(polarity === "dark" ? "common.toLight" : "common.toDark")} className="hover:bg-surface" onClick={togglePolarity}>
      {polarity === "dark" ? <Sun className="size-4" /> : <Moon className="size-4" />}
    </IconButton>
  );
}

const Connection = ({ connected, rail }: { connected: boolean; rail?: boolean }) => {
  const label = t(connected ? "common.live" : "common.offline");
  return (
    <Tip off={!rail} label={label}>
      <span role="status" className={clsx("flex items-center gap-2 text-sm text-ink-secondary", rail && "size-10 justify-center")}>
        <span className={clsx("size-2 rounded-full", connected ? "bg-positive" : "bg-warning")} aria-hidden />
        <span className={rail ? "sr-only" : undefined}>{label}</span>
      </span>
    </Tip>
  );
};

/** The menu beside the page. `onCollapse` is missing where the width leaves no choice. */
export function Sidebar({ connected, rail, onCollapse }: { connected: boolean; rail: boolean; onCollapse?: () => void }) {
  const { data: auth } = useAuth();
  const signOut = useSignOut();
  const collapse = onCollapse && (
    <IconButton label={`${t(rail ? "common.nav.expand" : "common.nav.collapse")} ([)`} className="hover:bg-surface" onClick={onCollapse}>
      {rail ? <PanelLeftOpen className="size-4 rtl:-scale-x-100" /> : <PanelLeftClose className="size-4 rtl:-scale-x-100" />}
    </IconButton>
  );
  const leave = (
    <IconButton label={t("common.signOut")} className="hover:bg-surface" onClick={() => void signOut()}>
      <LogOut className="size-4 rtl:-scale-x-100" />
    </IconButton>
  );
  return (
    <div className={clsx("scroll-slim flex h-full flex-col gap-4 overflow-y-auto overflow-x-hidden", rail ? "px-3 py-3" : "p-3")}>
      <Link to="/" aria-label={rail ? t("common.app") : undefined} className={clsx("flex items-center gap-2.5 rounded-md text-lg font-semibold", rail ? "mx-auto pt-1" : "px-1.5 pt-1.5")}>
        <Mark /> {!rail && t("common.app")}
      </Link>
      <WorkspaceSwitcher rail={rail} />
      <Navigation rail={rail} />
      <div className={clsx("mt-auto grid gap-1.5 border-t border-line pt-3", rail && "justify-items-center")}>
        <Item item={SETTINGS} rail={rail} />
        {rail ? (
          <>
            <Connection connected={connected} rail />
            <Polarity />
            {collapse}
            {leave}
          </>
        ) : (
          <>
            <div className="flex items-center justify-between ps-3">
              <Connection connected={connected} />
              <span className="flex">
                <Polarity />
                {collapse}
              </span>
            </div>
            <div className="flex items-center justify-between gap-1 ps-3">
              <span className="min-w-0 truncate text-sm font-medium">{auth?.user?.username}</span>
              {leave}
            </div>
          </>
        )}
      </div>
    </div>
  );
}

/** Everything that does not fit in the tab bar of a phone. */
export function MenuDrawer({ connected, onClose }: { connected: boolean; onClose: () => void }) {
  const { data: auth } = useAuth();
  const signOut = useSignOut();
  return (
    <Drawer side="start" label={t("common.menu")} onClose={onClose} className="w-[min(280px,84vw)] bg-sunken">
      <div className="flex h-full flex-col gap-4 overflow-y-auto p-3 pb-[max(0.75rem,env(safe-area-inset-bottom))]">
        <div className="flex items-center justify-between ps-1.5">
          <span className="flex items-center gap-2.5 text-lg font-semibold">
            <Mark /> {t("common.app")}
          </span>
          <IconButton label={t("common.close")} onClick={onClose}>
            <X className="size-5" />
          </IconButton>
        </div>
        <WorkspaceSwitcher />
        <Navigation onPick={onClose} />
        <div className="mt-auto grid gap-3 border-t border-line pt-3">
          <Item item={SETTINGS} onPick={onClose} />
          <div className="px-3">
            <ThemeSwatches />
          </div>
          <div className="flex items-center justify-between gap-2 ps-3">
            <span className="min-w-0 truncate text-sm font-medium">{auth?.user?.username}</span>
            <span className="flex items-center gap-2">
              <Connection connected={connected} />
              <IconButton label={t("common.signOut")} onClick={() => void signOut()}>
                <LogOut className="size-4 rtl:-scale-x-100" />
              </IconButton>
            </span>
          </div>
        </div>
      </div>
    </Drawer>
  );
}

const tabClass = "flex min-h-(--nav-h) flex-col items-center justify-center gap-1 text-xs focus-visible:-outline-offset-2";

const TabIcon = ({ icon: Icon, children }: { icon: NavItem["icon"]; children?: ReactNode }) => (
  <span className="relative">
    <Icon className="size-5" aria-hidden />
    {children}
  </span>
);

export function TabBar({ onMore }: { onMore: () => void }) {
  const badges = useBadges();
  return (
    <nav aria-label={t("common.nav.label")} className="fixed inset-x-0 bottom-0 z-20 grid grid-cols-5 border-t border-line bg-canvas pb-[env(safe-area-inset-bottom)] md:hidden">
      {NAV.filter((item) => item.tab).map((item) => {
        const count = countOf(item, badges);
        return (
          <NavLink key={item.to} to={item.to} end={item.to === "/"} className={({ isActive }) => clsx(tabClass, isActive ? "font-medium text-accent" : "text-ink-secondary")}>
            <TabIcon icon={item.icon}>
              {count > 0 && <span className="tnum absolute -end-3 -top-1.5 min-w-4 rounded-full border border-line bg-elevated px-1 text-center text-xs leading-4 font-medium text-ink">{count > 99 ? "99+" : count}</span>}
            </TabIcon>
            {t(item.tab!)}
          </NavLink>
        );
      })}
      <button type="button" aria-haspopup="dialog" onClick={onMore} className={clsx(tabClass, "text-ink-secondary")}>
        <TabIcon icon={Menu}>{badges?.browser && <BrowserDot state={badges.browser} className="absolute -end-1 -top-0.5" />}</TabIcon>
        {t("common.more")}
      </button>
    </nav>
  );
}
