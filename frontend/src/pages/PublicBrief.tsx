import { useQuery } from "@tanstack/react-query";
import { Printer } from "lucide-react";
import { useParams } from "react-router";
import { BriefView } from "../components/BriefView";
import { Empty } from "../components/Empty";
import { PageSkeleton } from "../components/ui";
import { api } from "../lib/api";
import { t } from "../lib/i18n";
import type { Brief } from "../lib/types";

/** What a creator sees when they open a shared brief. No account, no app chrome. */
export default function PublicBrief() {
  const { token = "" } = useParams();
  const { data, error } = useQuery({ queryKey: ["brief", token], queryFn: () => api.get<Brief>(`/briefs/${encodeURIComponent(token)}`) });
  return (
    <main className="mx-auto max-w-2xl px-5 py-10 sm:py-16">
      {error ? (
        <Empty mark="envelope-fold" title={t("outreach.brief.gone")}>{t("outreach.brief.goneHelp")}</Empty>
      ) : !data ? (
        <PageSkeleton />
      ) : (
        <>
          <title>{`${data.product} × ${data.creator}`}</title>
          <div data-printable>
            <h1 className="text-2xl font-semibold tracking-tight">
              {data.product} × {data.creator}
            </h1>
            {data.sender && <p className="mt-1 text-ink-secondary">{t("outreach.brief.from", { name: data.sender })}</p>}
            <div className="mt-8">
              <BriefView brief={data} />
            </div>
          </div>
          <p className="mt-10 flex gap-(--card-gap) border-t border-line pt-4 text-sm">
            {(["pdf", "md"] as const).map((format) => (
              <a key={format} download href={`/api/briefs/${token}/download?format=${format}`} className="text-accent hover:underline">
                {t(format === "pdf" ? "outreach.brief.pdf" : "outreach.brief.markdown")}
              </a>
            ))}
            <button type="button" className="ms-auto inline-flex min-h-6 items-center gap-1.5 text-accent hover:underline max-md:min-h-11" onClick={() => window.print()}>
              <Printer className="size-4" aria-hidden /> {t("outreach.brief.print")}
            </button>
          </p>
        </>
      )}
    </main>
  );
}
