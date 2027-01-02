import { useAuth } from "../lib/session";
import { t } from "../lib/i18n";

/** What the rehearsal keeps back, in the places where it matters. Nothing while ScoutOS works for real. */
export function DryRunNote({ className = "" }: { className?: string }) {
  if (!useAuth().data?.dry_run) return null;
  return (
    <p data-dryrun className={`rounded-lg border border-line bg-warning-soft px-3.5 py-2.5 text-sm ${className}`}>
      <span className="font-medium">{t("common.dryRunNote.title")}</span> <span className="text-ink-secondary">{t("common.dryRunNote.help")}</span>
    </p>
  );
}
