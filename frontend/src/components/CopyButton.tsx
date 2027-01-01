import { Check, Copy } from "lucide-react";
import { useEffect, useState } from "react";
import { toClipboard } from "../lib/copy";
import { t } from "../lib/i18n";
import { toastError } from "../lib/toast";
import { Button } from "./ui";

/** Copies a text and says so on the button itself for two seconds. */
export function CopyButton({ text, label, size, variant }: { text: string; label: string; size?: "sm" | "md"; variant?: "secondary" | "ghost" }) {
  const [copied, setCopied] = useState(0);
  useEffect(() => {
    if (!copied) return;
    const timer = setTimeout(() => setCopied(0), 2000);
    return () => clearTimeout(timer);
  }, [copied]);
  const copy = () => toClipboard(text).then(() => setCopied(Date.now()), toastError);
  return (
    <>
      <Button size={size} variant={variant} icon={copied ? <Check className="size-4 text-positive" /> : <Copy className="size-4" />} onClick={() => void copy()}>
        {copied ? t("common.copied") : label}
      </Button>
      <span aria-live="polite" className="sr-only">
        {copied ? t("common.copied") : ""}
      </span>
    </>
  );
}
