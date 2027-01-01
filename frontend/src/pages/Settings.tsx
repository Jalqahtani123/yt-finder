import clsx from "clsx";
import { NavLink, Navigate, useNavigate, useParams } from "react-router";
import { PageHeader } from "../components/Shell";
import { Select } from "../components/ui";
import { t } from "../lib/i18n";
import { useCan } from "../lib/session";
import { forAdmins, SECTIONS, type SectionId } from "./settings/list";
import { PAGES } from "./settings/sections";

const GROUPS = ["scouting", "promotion", "system"] as const;

export default function Settings() {
  const { section = "workspace" } = useParams();
  const navigate = useNavigate();
  const isAdmin = useCan("ADMIN");
  const visible = SECTIONS.filter((item) => isAdmin || !forAdmins(item));
  const current = visible.find((item) => item.id === section);
  if (!current) return <Navigate to="/settings" replace />;
  const label = (id: SectionId) => t(`settings.sections.${id}`);
  const Page = PAGES[current.id];
  return (
    <>
      <PageHeader title={t("settings.title")} />
      <div className="grid gap-6 lg:grid-cols-[11rem_minmax(0,1fr)]">
        <Select aria-label={t("settings.title")} className="lg:hidden" value={current.id} onChange={(e) => void navigate(`/settings/${e.target.value}`)}>
          {GROUPS.map((group) => (
            <optgroup key={group} label={t(`settings.groups.${group}`)}>
              {visible.filter((item) => item.group === group).map((item) => (
                <option key={item.id} value={item.id}>
                  {label(item.id)}
                </option>
              ))}
            </optgroup>
          ))}
        </Select>
        <nav aria-label={t("settings.title")} className="hidden content-start gap-5 lg:grid">
          {GROUPS.filter((group) => visible.some((item) => item.group === group)).map((group) => (
            <div key={group} className="grid gap-0.5">
              <span className="px-2.5 pb-1 text-xs font-medium text-ink-muted">{t(`settings.groups.${group}`)}</span>
              {visible.filter((item) => item.group === group).map((item) => (
                <NavLink
                  key={item.id}
                  to={`/settings/${item.id}`}
                  aria-current={item.id === current.id ? "page" : undefined}
                  className={clsx("rounded-md px-2.5 py-1.5 text-base transition-colors", item.id === current.id ? "bg-sunken font-medium" : "text-ink-secondary hover:bg-sunken hover:text-ink")}
                >
                  {label(item.id)}
                </NavLink>
              ))}
            </div>
          ))}
        </nav>
        <div className="grid min-w-0 content-start gap-(--card-gap)">
          <Page />
        </div>
      </div>
    </>
  );
}
