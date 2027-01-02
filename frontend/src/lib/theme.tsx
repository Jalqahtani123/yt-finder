import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { useMedia } from "../hooks/useMedia";
import type { MessageKey } from "./i18n";
import { read, write } from "./storage";

export type ThemeId = "graphite" | "paper" | "forest" | "midnight-ink";
export type DarkTheme = Exclude<ThemeId, "paper">;
export type Density = "comfortable" | "compact";

/** The colours are in styles/tokens.css only. A preview sets data-theme on itself to show them. */
export const THEMES: { id: ThemeId; label: MessageKey; description: MessageKey }[] = [
  { id: "graphite", label: "appearance.themes.graphite", description: "appearance.themes.graphiteHelp" },
  { id: "paper", label: "appearance.themes.paper", description: "appearance.themes.paperHelp" },
  { id: "forest", label: "appearance.themes.forest", description: "appearance.themes.forestHelp" },
  { id: "midnight-ink", label: "appearance.themes.midnight", description: "appearance.themes.midnightHelp" },
];

interface ThemeState {
  theme: ThemeId;
  polarity: "dark" | "light";
  followingSystem: boolean;
  lastDarkTheme: DarkTheme;
  density: Density;
  setTheme: (theme: ThemeId) => void;
  followSystem: () => void;
  togglePolarity: () => void;
  setDensity: (density: Density) => void;
}

/** A shared brief is read by someone outside. It starts like paper, and what they choose there stays there. */
const BRIEF = window.location.pathname.startsWith("/b/");
// public/theme.js reads the first and the last of these before the page is painted.
const THEME = BRIEF ? "scoutos.brief.theme" : "scoutos.theme";
const LAST_DARK = "scoutos.theme.lastDark";
const DENSITY = "scoutos.density";
const known = (value: string | null | undefined): ThemeId | null => THEMES.find((item) => item.id === value)?.id ?? null;
const dark = (): DarkTheme => {
  const saved = known(read(LAST_DARK));
  return saved && saved !== "paper" ? saved : "graphite";
};

function paint(theme: ThemeId) {
  const root = document.documentElement;
  if (root.dataset.theme !== theme) {
    root.classList.add("switching");
    requestAnimationFrame(() => requestAnimationFrame(() => root.classList.remove("switching")));
  }
  root.dataset.theme = theme;
  root.style.colorScheme = theme === "paper" ? "light" : "dark";
  const canvas = getComputedStyle(root).getPropertyValue("--bg-canvas").trim();
  if (canvas) document.querySelector('meta[name="theme-color"]')?.setAttribute("content", canvas);
}

const Context = createContext<ThemeState | null>(null);

export function ThemeProvider({ children }: { children: ReactNode }) {
  const [chosen, setChosen] = useState<ThemeId | null>(() => known(read(THEME)));
  const light = useMedia("(prefers-color-scheme: light)");
  const [lastDarkTheme, setLastDark] = useState<DarkTheme>(dark);
  const [density, setDensityState] = useState<Density>(() => (read(DENSITY) === "compact" ? "compact" : "comfortable"));
  const theme = chosen ?? (light || BRIEF ? "paper" : "graphite");

  useEffect(() => paint(theme), [theme]);

  useEffect(() => {
    const other = (event: StorageEvent) => {
      // Another tab changed it.
      if (event.key === THEME) setChosen(known(event.newValue));
      if (event.key === DENSITY) setDensityState(event.newValue === "compact" ? "compact" : "comfortable");
    };
    addEventListener("storage", other);
    return () => removeEventListener("storage", other);
  }, []);

  useEffect(() => {
    document.documentElement.dataset.density = density;
  }, [density]);

  const setTheme = useCallback((next: ThemeId) => {
    setChosen(next);
    write(THEME, next);
    if (next !== "paper" && !BRIEF) {
      setLastDark(next);
      write(LAST_DARK, next);
    }
  }, []);

  const value = useMemo<ThemeState>(
    () => ({
      theme,
      polarity: theme === "paper" ? "light" : "dark",
      followingSystem: chosen === null,
      lastDarkTheme,
      density,
      setTheme,
      followSystem: () => {
        setChosen(null);
        write(THEME, null);
      },
      togglePolarity: () => setTheme(theme === "paper" ? lastDarkTheme : "paper"),
      setDensity: (next) => {
        setDensityState(next);
        write(DENSITY, next);
      },
    }),
    [theme, chosen, lastDarkTheme, density, setTheme],
  );
  return <Context value={value}>{children}</Context>;
}

export function useTheme(): ThemeState {
  const state = useContext(Context);
  if (!state) throw new Error("useTheme needs a ThemeProvider above it");
  return state;
}
