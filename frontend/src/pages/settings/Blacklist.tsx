import { useQuery } from "@tanstack/react-query";
import { Trash2 } from "lucide-react";
import { useState, type FormEvent } from "react";
import { Empty, LoadError } from "../../components/Empty";
import { Button, IconButton, Input, LinkButton, PageSkeleton, Panel, Select } from "../../components/ui";
import { api } from "../../lib/api";
import { ago } from "../../lib/format";
import { t } from "../../lib/i18n";
import { useCan } from "../../lib/session";
import type { FraudEntry } from "../../lib/types";
import { useChange } from "../../lib/useChange";

const KINDS = ["handle", "email", "discord", "domain"] as const;

export function Blacklist() {
  const canAdd = useCan("REVIEWER");
  const canDelete = useCan("ADMIN");
  const change = useChange("fraud");
  const [kind, setKind] = useState<(typeof KINDS)[number]>("handle");
  const [value, setValue] = useState("");
  const { data, error, refetch } = useQuery({ queryKey: ["fraud"], queryFn: () => api.get<FraudEntry[]>("/fraud") });
  if (error && !data) return <LoadError error={error} retry={() => void refetch()} />;
  if (!data) return <PageSkeleton />;
  const add = (event: FormEvent) => {
    event.preventDefault();
    change.mutate(() => api.post("/fraud", { kind, value }), { onSuccess: () => setValue("") });
  };
  return (
    <Panel flush title={t("settings.blacklist.title")} hint={t("settings.blacklist.hint")}>
      {canAdd && (
        <form onSubmit={add} className="flex flex-wrap gap-2 border-t border-line row">
          <Select aria-label={t("settings.blacklist.kind")} className="max-w-36" value={kind} onChange={(e) => setKind(e.target.value as typeof kind)}>
            {KINDS.map((item) => (
              <option key={item} value={item}>
                {t(`settings.blacklist.kinds.${item}`)}
              </option>
            ))}
          </Select>
          <Input aria-label={t("settings.blacklist.value")} placeholder={t(`settings.blacklist.examples.${kind}`)} required minLength={2} value={value} onChange={(e) => setValue(e.target.value)} className="min-w-40 flex-1" />
          <Button type="submit" busy={change.isPending}>
            {t("common.add")}
          </Button>
        </form>
      )}
      {data.length ? (
        <ul>
          {data.map((entry) => (
            <li key={entry.id} className="flex items-center gap-3 border-t border-line py-1.5 pe-2 ps-4 text-sm">
              <span className="w-16 shrink-0 text-ink-secondary">{t(`settings.blacklist.kinds.${entry.kind}`)}</span>
              <span className="min-w-0 flex-1 truncate font-mono text-xs">{entry.value}</span>
              <span className="min-w-0 flex-1 truncate text-ink-secondary max-sm:hidden">{entry.reason}</span>
              <span className="text-xs text-ink-muted max-sm:hidden">{ago(entry.created_at)}</span>
              {canDelete && (
                <IconButton label={`${t("common.remove")} ${entry.value}`} onClick={() => change.mutate(() => api.delete(`/fraud/${entry.id}`))}>
                  <Trash2 className="size-4" />
                </IconButton>
              )}
            </li>
          ))}
        </ul>
      ) : (
        <Empty mark="filter-slit" title={t("settings.blacklist.empty")} action={<LinkButton to="/queue">{t("learning.review")}</LinkButton>}>{t("settings.blacklist.emptyHelp")}</Empty>
      )}
    </Panel>
  );
}
