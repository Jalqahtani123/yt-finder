import { MonitorCog, RotateCcw } from "lucide-react";
import { ThemeCards } from "../../components/ThemePicker";
import { Avatar, Badge, Button, Panel, Segmented } from "../../components/ui";
import { t } from "../../lib/i18n";
import { useTheme } from "../../lib/theme";
import { toast } from "../../lib/toast";
import { resetViews } from "../../lib/viewState";

/** Two real rows, so the spacing can be judged before leaving the page. */
const Specimen = () => (
  <ul aria-label={t("appearance.specimen")} className="overflow-hidden rounded-md border border-line bg-canvas">
    {(["one", "two"] as const).map((id, index) => (
      <li key={id} className="row flex items-center gap-3 border-line not-first:border-t">
        <Avatar name={t(`appearance.example.${id}`)} size={28} />
        <span className="min-w-0 flex-1">
          <span className="block truncate font-medium">{t(`appearance.example.${id}`)}</span>
          <span className="block truncate text-xs text-ink-secondary">{t(`appearance.example.${id}Note`)}</span>
        </span>
        <Badge tone={index ? "positive" : "warning"}>{t(index ? "queue.tabs.approved" : "queue.tabs.pending")}</Badge>
        <span className="tnum font-semibold">{index ? 88 : 74}</span>
      </li>
    ))}
  </ul>
);

export function Appearance() {
  const { density, setDensity, followingSystem, followSystem } = useTheme();
  return (
    <>
      <Panel
        title={t("appearance.theme")}
        hint={t("appearance.hint")}
        actions={
          <Button size="sm" icon={<MonitorCog className="size-4" />} aria-pressed={followingSystem} disabled={followingSystem} title={t("appearance.systemHelp")} onClick={followSystem}>
            {t("appearance.system")}
          </Button>
        }
      >
        <ThemeCards />
        <p className="mt-3 text-sm text-ink-secondary">{t(followingSystem ? "appearance.systemOn" : "appearance.systemHelp")}</p>
      </Panel>
      <Panel
        title={t("appearance.density")}
        hint={t("appearance.densityHelp")}
        actions={<Segmented label={t("appearance.density")} value={density} onChange={setDensity} items={(["comfortable", "compact"] as const).map((id) => ({ id, label: t(`appearance.${id}`) }))} />}
      >
        <Specimen />
      </Panel>
      <Panel title={t("appearance.layout")} hint={t("appearance.layoutHelp")}>
        <Button
          size="sm"
          icon={<RotateCcw className="size-4" />}
          onClick={() => {
            resetViews();
            toast(t("appearance.layoutReset"));
          }}
        >
          {t("appearance.resetLayout")}
        </Button>
      </Panel>
    </>
  );
}
