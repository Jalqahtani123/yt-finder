import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router";
import { NetworkMap } from "../../components/NetworkMap";
import { Badge, Empty, LoadError, PageSkeleton, Panel } from "../../components/ui";
import { api } from "../../lib/api";
import { compact } from "../../lib/format";
import { t } from "../../lib/i18n";
import type { CreatorNetwork } from "../../lib/types";

export function Network() {
  const { data, error, refetch } = useQuery({ queryKey: ["network"], queryFn: () => api.get<CreatorNetwork>("/network") });
  if (error && !data) return <LoadError error={error} retry={() => void refetch()} />;
  if (!data) return <PageSkeleton />;
  if (!data.clusters.length)
    return (
      <Panel title={t("settings.network.title")} hint={t("settings.network.hint")}>
        <Empty art="radar" title={t("settings.network.empty")}>
          {t("settings.network.emptyHelp")}
        </Empty>
      </Panel>
    );
  return (
    <>
      <Panel title={t("settings.network.title")} hint={t("settings.network.hint")}>
        <NetworkMap data={data} />
      </Panel>
      <Panel flush title={t("settings.network.clusters")}>
        <ul>
          {data.clusters.map((cluster) => (
            <li key={cluster.members[0].id} className="border-t border-line px-4 py-3">
              <p className="flex flex-wrap items-baseline gap-x-2 font-medium">
                {t("settings.network.around", { name: cluster.name })}
                <span className="text-[13px] font-normal text-muted">
                  {t("settings.network.summary", { members: cluster.members.length, approved: cluster.approved, reach: compact(cluster.reach) })}
                </span>
              </p>
              <div className="mt-2 flex flex-wrap gap-1.5">
                {cluster.members.map((member) => (
                  <Link key={member.id} to={`/queue?creator=${member.id}`} className="hover:opacity-75">
                    <Badge tone={member.status === "approved" ? "good" : "neutral"}>{member.title}</Badge>
                  </Link>
                ))}
              </div>
            </li>
          ))}
        </ul>
      </Panel>
    </>
  );
}
