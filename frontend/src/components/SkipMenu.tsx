import { BellRing, CalendarDays, CalendarPlus, SkipForward, Sunrise } from "lucide-react";
import { t } from "../lib/i18n";
import type { Lead } from "../lib/lead";
import { PRESETS, useSnooze, type Preset } from "../lib/snooze";
import { MoreMenu } from "./MoreMenu";
import { Button, buttonClass, ShortcutHint } from "./ui";

const ICON = { tomorrow: Sunrise, three_days: CalendarPlus, next_monday: CalendarDays };
export const SKIP_MENU = "lead-skip";
/** What the S key does: open the same choices as the button. */
export const openSkipMenu = () => document.getElementById(SKIP_MENU)?.click();

/** Not now: back at a better moment, or not at all. */
export function SkipMenu({ id, hint, busy, grow, onSnooze, onSkip }: { id?: string; hint?: boolean; busy?: boolean; grow?: boolean; onSnooze: (preset: Preset) => void; onSkip: () => void }) {
  return (
    <MoreMenu
      up
      start
      worded
      id={id}
      disabled={busy}
      label={t("queue.snooze.title")}
      className={buttonClass(grow ? "secondary" : "ghost", "md", grow ? "w-full" : undefined)}
      wide={grow}
      button={
        <>
          <SkipForward className="size-4" aria-hidden />
          <span className={grow ? undefined : "max-md:sr-only"}>{t("queue.skip")}</span> {hint && <ShortcutHint keys="S" />}
        </>
      }
      items={[
        ...PRESETS.map((preset) => {
          const Icon = ICON[preset];
          return { id: preset, label: t(`queue.snooze.${preset}`), icon: <Icon className="size-4" />, run: () => onSnooze(preset) };
        }),
        { id: "skip", label: t("queue.snooze.good"), icon: <SkipForward className="size-4" />, run: onSkip },
      ]}
      note={t("queue.snooze.zone")}
    />
  );
}

export function WakeButton({ lead }: { lead: Lead }) {
  const { wake } = useSnooze();
  return (
    <Button icon={<BellRing className="size-4" />} onClick={() => void wake(lead)}>
      {t("queue.snooze.wake")}
    </Button>
  );
}
