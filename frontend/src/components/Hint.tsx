import { X } from "lucide-react";
import { useState, type ReactNode } from "react";
import { t } from "../lib/i18n";
import { readJson, writeJson } from "../lib/storage";
import { IconButton } from "./ui";

const HIDDEN = "scoutos.hints.dismissed";
const hidden = (): string[] => {
  const saved = readJson(HIDDEN);
  return Array.isArray(saved) ? saved.filter((id) => typeof id === "string") : [];
};

/** One line of help where people first get stuck. Once closed it never comes back. */
export function Hint({ id, children }: { id: string; children: ReactNode }) {
  const [gone, setGone] = useState(() => hidden().includes(id));
  if (gone) return null;
  return (
    <p className="mb-3 flex items-center gap-2 rounded-md border border-line bg-surface py-1 ps-3 pe-1 text-sm text-ink-secondary">
      <span className="min-w-0 flex-1 py-1">{children}</span>
      <IconButton
        small
        label={t("common.hints.dismiss")}
        onClick={() => {
          writeJson(HIDDEN, [...new Set([...hidden(), id])]);
          setGone(true);
        }}
      >
        <X className="size-3.5" />
      </IconButton>
    </p>
  );
}
