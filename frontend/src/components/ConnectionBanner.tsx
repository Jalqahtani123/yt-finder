import { WifiOff } from "lucide-react";
import { useState } from "react";
import { t } from "../lib/i18n";
import { Button } from "./ui";

/** One quiet line while ScoutOS is out of reach. What was loaded stays on the page. */
export function ConnectionBanner({ lost, retry }: { lost: boolean; retry: () => Promise<void> }) {
  const [busy, setBusy] = useState(false);
  const again = async () => {
    setBusy(true);
    await retry();
    setBusy(false);
  };
  return (
    <div role="status" className={lost ? "flex items-center gap-2.5 border-b border-line bg-warning-soft py-1 pe-2 ps-3 text-sm sm:ps-5" : "sr-only"}>
      {lost && (
        <>
          <WifiOff className="size-4 shrink-0 text-warning" aria-hidden />
          <span className="min-w-0 flex-1">{t("errors.offline")}</span>
          <Button size="sm" variant="ghost" busy={busy} onClick={() => void again()}>
            {t("errors.retryNow")}
          </Button>
        </>
      )}
    </div>
  );
}
