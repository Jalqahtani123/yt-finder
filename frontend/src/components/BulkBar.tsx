import { Check, Download, Tag, X } from "lucide-react";
import { useKeys } from "../hooks/useKeys";
import { usePhone } from "../hooks/useMedia";
import type { Bulk } from "../lib/bulk";
import { whole } from "../lib/format";
import { t } from "../lib/i18n";
import { BottomSheet } from "./BottomSheet";
import { Popover } from "./Popover";
import { RejectModal } from "./review";
import { TagPicker } from "./TagPicker";
import { Button, buttonClass, IconButton, ShortcutHint } from "./ui";

/** What can be done with every marked row. It floats above the page, and messages make room for it. */
export function BulkBar({ bulk, reasons, approve, onExport, onClear }: { bulk: Bulk; reasons: { code: string; label: string }[]; approve?: boolean; onExport: () => void; onClear: () => void }) {
  const phone = usePhone();
  const { refs, busy, asking, ask } = bulk;
  useKeys((event) => {
    if (event.key !== "Escape" || !refs.length) return false;
    onClear();
    return true;
  });
  if (!refs.length) return null;
  const count = whole(refs.length);
  const icon = <Tag className="size-4" />;
  return (
    <>
      <div
        data-bulkbar
        role="region"
        aria-label={t("queue.select.bar")}
        className="from-below fixed inset-x-3 bottom-[calc(var(--nav-h)+0.75rem+env(safe-area-inset-bottom))] z-30 mx-auto flex w-fit max-w-[calc(100vw-1.5rem)] items-center gap-1.5 rounded-lg bg-elevated py-1.5 ps-4 pe-1.5 shadow-overlay md:bottom-6"
      >
        <span aria-live="polite" className="me-2 text-base font-medium whitespace-nowrap tnum max-md:me-1">
          <span aria-hidden={phone} className="max-md:hidden">{t("queue.select.count", { count })}</span>
          <span className="md:hidden">
            {count} <span className="sr-only">{t("queue.select.chosen")}</span>
          </span>
        </span>
        {approve && (
          <Button size="sm" variant="positive" className="max-md:w-11" icon={<Check className="size-4" />} disabled={busy} aria-label={t("queue.approve")} onClick={bulk.approve}>
            {!phone && t("queue.approve")} <ShortcutHint keys="A" />
          </Button>
        )}
        <Button size="sm" variant="danger" className="max-md:w-11" icon={<X className="size-4" />} disabled={busy} aria-label={t("queue.reject")} onClick={() => ask("reject")}>
          {!phone && t("queue.reject")} {approve && <ShortcutHint keys="R" />}
        </Button>
        {phone ? (
          <Button size="sm" className="w-11" icon={icon} disabled={busy} aria-label={t("queue.select.addTag")} onClick={() => ask("tag")} />
        ) : (
          <Popover up label={t("queue.select.addTag")} buttonClass={buttonClass("secondary", "sm")} button={<>{icon} {t("queue.select.addTag")}</>}>
            {(close) => (
              <TagPicker
                onPick={(tag) => {
                  close();
                  bulk.tag(tag);
                }}
              />
            )}
          </Popover>
        )}
        <Button size="sm" className="max-md:w-11" icon={<Download className="size-4" />} aria-label={t("queue.select.export")} onClick={onExport}>
          {!phone && t("queue.select.export")}
        </Button>
        <IconButton label={t("queue.select.clear")} onClick={onClear}>
          <X className="size-4" />
        </IconButton>
      </div>
      {asking === "tag" && (
        <BottomSheet title={t("queue.select.addTag")} onClose={() => ask(null)}>
          <TagPicker onPick={bulk.tag} />
        </BottomSheet>
      )}
      {asking === "reject" && <RejectModal title={t("queue.rejectModal.titleMany", { count })} reasons={reasons} onClose={() => ask(null)} onSubmit={bulk.reject} />}
    </>
  );
}
