import { TriangleAlert } from "lucide-react";
import type { ReactNode } from "react";
import { t } from "../lib/i18n";
import { Countdown } from "./Countdown";

export type TroubleKind = "quota" | "units" | "refused" | "busy" | "noBrowser" | "mcp";

/** A service that does not work right now: what happened, what still works, and the one thing to do about it. */
export function Trouble({ kind, name = "", detail, until, children }: { kind: TroubleKind; name?: string; detail?: string; until?: string | number | null; children?: ReactNode }) {
  return (
    <div role="status" data-trouble={kind} className="flex gap-2.5 rounded-lg border border-line bg-warning-soft px-3.5 py-3 text-sm">
      <TriangleAlert className="mt-0.5 size-4 shrink-0 text-warning" aria-hidden />
      <div className="min-w-0 flex-1">
        <p className="font-medium break-words">{t(`errors.trouble.${kind}.what`, { name })}</p>
        {detail && <p className="break-words text-ink-secondary">{detail}</p>}
        <p className="mt-0.5 text-ink-secondary">{t(`errors.trouble.${kind}.works`)}</p>
        <div className="mt-1.5 flex flex-wrap items-center gap-x-3 gap-y-1.5">
          <p className="min-w-0 basis-56 grow">
            {t(`errors.trouble.${kind}.next`)}
            {until && (
              <>
                {" "}
                {t("errors.trouble.left")} <Countdown to={until} />.
              </>
            )}
          </p>
          {children}
        </div>
      </div>
    </div>
  );
}
