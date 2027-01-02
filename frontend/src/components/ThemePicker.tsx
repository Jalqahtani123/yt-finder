import clsx from "clsx";
import { Check } from "lucide-react";
import { t } from "../lib/i18n";
import { THEMES, useTheme, type ThemeId } from "../lib/theme";
import { pickWithKeys } from "./ui";

const IDS = THEMES.map((item) => item.id);

/** A tiny page in the colours of that theme. Setting data-theme on it is all it takes. */
const Specimen = ({ theme }: { theme: ThemeId }) => (
  <span data-theme={theme} className="flex h-20 overflow-hidden rounded-md border border-line bg-canvas" aria-hidden>
    <span className="w-6 border-e border-line bg-sunken" />
    <span className="grid flex-1 content-start gap-1.5 p-2">
      <span className="h-1.5 w-12 rounded-full bg-ink" />
      <span className="grid gap-1.5 rounded border border-line bg-surface p-1.5">
        <span className="h-1 w-full rounded-full bg-ink-muted" />
        <span className="flex items-center justify-between">
          <span className="h-2.5 w-8 rounded-full bg-accent" />
          <span className="size-2 rounded-full bg-positive" />
        </span>
      </span>
    </span>
  </span>
);

/** Four cards, for Settings. */
export function ThemeCards() {
  const { theme, setTheme } = useTheme();
  return (
    <div role="radiogroup" aria-label={t("appearance.theme")} onKeyDown={(event) => pickWithKeys(event, IDS, theme, setTheme)} className="grid grid-cols-2 gap-3 xl:grid-cols-4">
      {THEMES.map((item) => {
        const on = item.id === theme;
        return (
          <button
            key={item.id}
            type="button"
            role="radio"
            aria-checked={on}
            tabIndex={on ? 0 : -1}
            onClick={() => setTheme(item.id)}
            className={clsx("press grid content-start gap-2 rounded-lg border p-2 text-start", on ? "border-accent bg-accent-soft" : "border-line hover:border-line-strong")}
          >
            <Specimen theme={item.id} />
            <span className="px-0.5">
              <span className="flex items-center justify-between font-medium">
                {t(item.label)} {on && <Check className="size-4 text-accent" aria-hidden />}
              </span>
              <span className="block text-sm text-ink-secondary">{t(item.description)}</span>
            </span>
          </button>
        );
      })}
    </div>
  );
}

/** The same choice in one line, for the menu of a phone and the first step of the setup. */
export function ThemeSwatches({ names }: { names?: boolean }) {
  const { theme, setTheme } = useTheme();
  return (
    <div role="radiogroup" aria-label={t("appearance.theme")} onKeyDown={(event) => pickWithKeys(event, IDS, theme, setTheme)} className={clsx("flex gap-2", names && "flex-wrap")}>
      {THEMES.map((item) => {
        const on = item.id === theme;
        return (
          <button
            key={item.id}
            type="button"
            role="radio"
            aria-checked={on}
            aria-label={names ? undefined : t(item.label)}
            title={names ? undefined : t(item.label)}
            tabIndex={on ? 0 : -1}
            onClick={() => setTheme(item.id)}
            className={clsx("press flex min-h-11 items-center gap-2 rounded-md border p-1.5 md:min-h-0", names ? "pe-3 text-sm" : "min-w-11 flex-1 justify-center", on ? "border-accent bg-accent-soft font-medium" : "border-line hover:border-line-strong")}
          >
            <span data-theme={item.id} className="flex size-7 items-end justify-end rounded border border-line-strong bg-canvas p-1" aria-hidden>
              <span className="size-2.5 rounded-full bg-accent" />
            </span>
            {names && t(item.label)}
          </button>
        );
      })}
    </div>
  );
}
