import { useSearchParams } from "react-router";
import { PageHeader } from "../components/Shell";
import { Tabs } from "../components/ui";
import { t } from "../lib/i18n";
import { Calendar } from "./outreach/Calendar";
import { Pipeline } from "./outreach/Pipeline";
import { Promos } from "./outreach/Promos";
import { Templates } from "./outreach/Templates";

const TABS = { pipeline: Pipeline, templates: Templates, promos: Promos, calendar: Calendar };
type Tab = keyof typeof TABS;

export default function Outreach() {
  const [params, setParams] = useSearchParams();
  const wanted = params.get("tab") ?? "";
  const tab: Tab = wanted in TABS ? (wanted as Tab) : "pipeline";
  const Current = TABS[tab];
  return (
    <>
      <PageHeader title={t("outreach.title")} />
      <Tabs
        label={t("outreach.title")}
        value={tab}
        onChange={(id) => setParams(id === "pipeline" ? {} : { tab: id })}
        items={(Object.keys(TABS) as Tab[]).map((id) => ({ id, label: t(`outreach.tabs.${id}`) }))}
      />
      <div className="mt-4 grid gap-(--card-gap)">
        <Current />
      </div>
    </>
  );
}
