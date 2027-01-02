import { Check, Copy, Download } from "lucide-react";
import { useState } from "react";
import { api } from "../lib/api";
import { toClipboard } from "../lib/copy";
import { t } from "../lib/i18n";
import { toast, toastError } from "../lib/toast";
import { Button, buttonClass } from "./ui";

/** What happened lately as plain Markdown, to paste into a chat or a document. */
export function DigestButtons({ days }: { days: 7 | 30 }) {
  const [state, setState] = useState<"busy" | "done">();
  const copy = async () => {
    setState("busy");
    try {
      await toClipboard(api.get<{ markdown: string }>(`/digest?days=${days}`).then(({ markdown }) => markdown));
      setState("done");
      toast(t("common.copied"));
    } catch (error) {
      setState(undefined);
      toastError(error);
    }
  };
  return (
    <div className="flex flex-wrap gap-2">
      <Button size="sm" variant="ghost" busy={state === "busy"} icon={state === "done" ? <Check className="size-4 text-positive" /> : <Copy className="size-4" />} onClick={() => void copy()}>
        {t(days === 7 ? "dashboard.digest.copyWeek" : "dashboard.digest.copyMonth")}
      </Button>
      <a className={buttonClass("ghost", "sm")} href={`/api/digest?days=${days}&format=markdown`} download>
        <Download className="size-4" aria-hidden /> {t("dashboard.digest.download")}
      </a>
    </div>
  );
}
