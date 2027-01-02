import { Navigate } from "react-router";
import { DryRunNote } from "../components/DryRunNote";
import { PageHeader } from "../components/Shell";
import { Tabs } from "../components/ui";
import { useSavedView, useViewParams } from "../hooks/useSavedView";
import { t } from "../lib/i18n";
import { Calendar } from "./outreach/Calendar";
import { Pipeline } from "./outreach/Pipeline";
import { Promos } from "./outreach/Promos";
import { Templates } from "./outreach/Templates";

const TABS = { pipeline: Pipeline, templates: Templates, promos: Promos, calendar: Calendar };
type Tab = keyof typeof TABS;

export default function Outreach() {
  const saved = useSavedView("outreach");
  const [params, change] = useViewParams("outreach");
  const wanted = params.get("tab") ?? "";
  const tab: Tab = wanted in TABS ? (wanted as Tab) : "pipeline";
  const Current = TABS[tab];
  if (saved) return <Navigate to={{ search: saved }} replace />;
  return (
    <>
      <PageHeader title={t("outreach.title")} />
      <Tabs
        label={t("outreach.title")}
        value={tab}
        onChange={(id) => change((next) => (id === "pipeline" ? next.delete("tab") : next.set("tab", id)), false)}
        items={(Object.keys(TABS) as Tab[]).map((id) => ({ id, label: t(`outreach.tabs.${id}`) }))}
      />
      <div className="mt-4 grid gap-(--card-gap)">
        <DryRunNote />
        <Current />
      </div>
    </>
  );
}
