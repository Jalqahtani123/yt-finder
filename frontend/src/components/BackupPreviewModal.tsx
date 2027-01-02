import { Check, CircleAlert, KeyRound, LoaderCircle, TriangleAlert } from "lucide-react";
import { bytes, dateTime, whole } from "../lib/format";
import { t, tCode } from "../lib/i18n";
import type { Inspection } from "../lib/types";
import { Modal } from "./Dialog";
import { Badge, Button } from "./ui";

/** A receipt of what is in a backup, before anything is replaced. `fresh` is the setup page, with nothing to lose yet. */
export function BackupPreviewModal({ found, fresh, working, onConfirm, onClose }: { found: Inspection; fresh?: boolean; working?: string; onConfirm: () => void; onClose: () => void }) {
  const other = found.app_version && found.app_version !== found.current_version;
  return (
    <Modal
      open
      onClose={() => !working && onClose()}
      title={t(!found.valid ? "backup.titleBlocked" : fresh ? "backup.titleFresh" : "backup.title")}
      footer={
        <>
          <Button onClick={onClose} disabled={!!working}>
            {t("common.cancel")}
          </Button>
          <Button variant={fresh ? "primary" : "danger"} disabled={!found.valid} busy={!!working} onClick={onConfirm}>
            {t("backup.confirm")}
          </Button>
        </>
      }
    >
      <div data-part="receipt" className="grid gap-3.5 text-sm">
        {found.blockers.map((text) => (
          <p key={text} role="alert" className="flex gap-2.5 rounded-md bg-danger-soft px-3 py-2.5">
            <CircleAlert className="mt-0.5 size-4 shrink-0 text-danger" aria-hidden /> {text}
          </p>
        ))}
        {found.backup_created_at && (
          <p>
            <span className="block text-base font-medium">{t("backup.made", { when: dateTime(found.backup_created_at) })}</span>
            <span className="text-ink-secondary">
              {t("backup.version", { version: found.app_version })}. {other && found.compatible && t("backup.here", { version: found.current_version })}
            </span>
          </p>
        )}
        {found.app_version && (
          <p className="flex flex-wrap gap-2">
            <Badge tone={found.compatible ? "positive" : "danger"} icon={found.compatible ? <Check className="size-3" aria-hidden /> : undefined}>
              {t(found.compatible ? "backup.compatible" : "backup.incompatible")}
            </Badge>
            <Badge tone={found.encryption_key_included ? "positive" : "warning"} icon={<KeyRound className="size-3" aria-hidden />}>
              {t("backup.key", { answer: t(found.encryption_key_included ? "backup.yes" : "backup.no") })}
            </Badge>
          </p>
        )}
        {Object.keys(found.record_counts).length > 0 && (
          <dl aria-label={t("backup.contents")} className="grid grid-cols-[1fr_auto] gap-y-1 rounded-md border border-line bg-sunken px-3.5 py-2.5">
            {Object.entries(found.record_counts).map(([name, count]) => (
              <div key={name} className="contents">
                <dt className="text-ink-secondary">{tCode("backup.records", name)}</dt>
                <dd className="text-end font-medium tnum">{whole(count)}</dd>
              </div>
            ))}
          </dl>
        )}
        <p className="text-ink-secondary">{t("backup.size", { archive: bytes(found.archive_size_bytes), unpacked: bytes(found.uncompressed_size_bytes), count: whole(found.file_count) })}</p>
        {found.warnings.map((text) => (
          <p key={text} className="flex gap-2.5 rounded-md bg-warning-soft px-3 py-2.5">
            <TriangleAlert className="mt-0.5 size-4 shrink-0 text-warning" aria-hidden /> {text}
          </p>
        ))}
        {found.valid && (
          <>
            {!fresh && <p>{t("settings.transfer.replaces")}</p>}
            <p>
              {t("settings.transfer.fresh")} {found.settings_env_included && t("backup.settings")}
            </p>
            <p className="text-ink-secondary">{found.dry_run_note}</p>
          </>
        )}
        {working && (
          <p role="status" className="flex items-center gap-2 font-medium">
            <LoaderCircle className="size-4 animate-spin" aria-hidden /> {working}
          </p>
        )}
      </div>
    </Modal>
  );
}
