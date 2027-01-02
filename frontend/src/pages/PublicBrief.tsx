import { useQuery } from "@tanstack/react-query";
import { Download, Moon, Printer, Sun } from "lucide-react";
import { useParams } from "react-router";
import { BriefView } from "../components/BriefView";
import { Empty } from "../components/Empty";
import { Button, buttonClass, IconButton, PageSkeleton } from "../components/ui";
import { api } from "../lib/api";
import { t } from "../lib/i18n";
import { useTheme } from "../lib/theme";
import type { Brief } from "../lib/types";

/** What a creator sees when they open a shared brief: one sheet to read, print and tick off. No account, no app around it. */
export default function PublicBrief() {
  const { token = "" } = useParams();
  const { polarity, togglePolarity } = useTheme();
  const { data, error } = useQuery({ queryKey: ["brief", token], queryFn: () => api.get<Brief>(`/briefs/${encodeURIComponent(token)}`) });
  return (
    <main className="mx-auto max-w-[calc(68ch+2.5rem)] px-5 py-8 text-reading sm:py-14">
      {error ? (
        <Empty mark="envelope-fold" title={t("outreach.brief.gone")}>{t("outreach.brief.goneHelp")}</Empty>
      ) : !data ? (
        <PageSkeleton />
      ) : (
        <>
          <title>{`${data.product} × ${data.creator}`}</title>
          <div className="mb-6 flex items-center justify-end gap-1">
            <Button size="sm" variant="ghost" icon={<Printer className="size-4" />} onClick={() => window.print()}>
              {t("outreach.brief.print")}
            </Button>
            <IconButton label={t(polarity === "light" ? "outreach.brief.dark" : "outreach.brief.light")} onClick={togglePolarity}>
              {polarity === "light" ? <Moon className="size-4" /> : <Sun className="size-4" />}
            </IconButton>
          </div>
          <div data-printable>
            <header className="mb-8 border-b border-line-strong pb-5">
              <h1 className="text-3xl font-semibold text-balance">
                {data.product} × {data.creator}
              </h1>
              {data.sender && <p className="mt-1.5 text-ink-secondary">{t("outreach.brief.from", { name: data.sender })}</p>}
            </header>
            <BriefView brief={data} token={token} />
          </div>
          <p className="mt-10 flex flex-wrap items-center gap-1 border-t border-line pt-4 text-sm text-ink-secondary">
            <span className="me-auto">{t("outreach.brief.save")}</span>
            {(["pdf", "md"] as const).map((format) => (
              <a key={format} download href={`/api/briefs/${token}/download?format=${format}`} className={buttonClass("ghost", "sm")}>
                <Download className="size-4" aria-hidden /> {t(format === "pdf" ? "outreach.brief.pdf" : "outreach.brief.markdown")}
              </a>
            ))}
          </p>
        </>
      )}
    </main>
  );
}
