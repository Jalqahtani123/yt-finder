import { useQuery } from "@tanstack/react-query";
import { Gauge } from "lucide-react";
import { api } from "../lib/api";
import { t } from "../lib/i18n";
import type { Quota } from "../lib/types";
import { Meter } from "./charts";
import { Countdown } from "./Countdown";
import { Popover } from "./Popover";
import { buttonClass } from "./ui";

/** What is used of today's two YouTube allowances, and when they start again. */
export function QuotaStrip({ quota }: { quota: Quota }) {
  return (
    <div data-quota className="grid gap-2">
      <Meter label={t("dashboard.quota.search")} {...quota.search} alert={quota.search.exhausted} />
      <Meter label={t("dashboard.quota.general")} {...quota.general} alert={quota.general.exhausted} />
      <p className="text-xs text-ink-secondary">
        {t("dashboard.quota.resets")} <Countdown to={quota.resets_at} />
      </p>
    </div>
  );
}

function Limits() {
  const { data } = useQuery({ queryKey: ["quota"], queryFn: () => api.get<Quota>("/quota") });
  return (
    <div className="grid gap-3 p-1.5 text-sm">
      <section>
        <h3 className="mb-1.5 font-semibold">{t("dashboard.quota.youtube")}</h3>
        {data ? <QuotaStrip quota={data} /> : <p className="text-ink-secondary">{t("common.loading")}</p>}
        {data?.search.exhausted && <p className="mt-1.5 text-danger">{t("dashboard.quota.paused")}</p>}
      </section>
      <section className="border-t border-line pt-3">
        <h3 className="mb-0.5 font-semibold">{t("dashboard.quota.maps")}</h3>
        {/* A public service without a number to count against. What there is to say is how politely it is used. */}
        <p className="text-ink-secondary">{t("dashboard.quota.polite")}</p>
      </section>
    </div>
  );
}

export const LimitsButton = () => (
  <Popover
    end
    className="w-72"
    label={t("dashboard.quota.title")}
    buttonClass={buttonClass("secondary")}
    button={
      <>
        <Gauge className="size-4" aria-hidden /> {t("dashboard.quota.title")}
      </>
    }
  >
    {() => <Limits />}
  </Popover>
);
