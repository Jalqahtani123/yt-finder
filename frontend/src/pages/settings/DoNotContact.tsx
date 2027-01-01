import { useQuery } from "@tanstack/react-query";
import { Trash2 } from "lucide-react";
import { useState, type FormEvent } from "react";
import { Empty, LoadError } from "../../components/Empty";
import { Button, IconButton, Input, PageSkeleton, Panel } from "../../components/ui";
import { api } from "../../lib/api";
import { ago } from "../../lib/format";
import { t } from "../../lib/i18n";
import { useCan } from "../../lib/session";
import { useChange } from "../../lib/useChange";

interface Entry {
  id: number;
  value: string;
  reason: string;
  created_at: string;
}

export function DoNotContact() {
  const canEdit = useCan("REVIEWER");
  const change = useChange("dnc", "outreach");
  const [value, setValue] = useState("");
  const { data, error, refetch } = useQuery({ queryKey: ["dnc"], queryFn: () => api.get<Entry[]>("/outreach/dnc") });
  if (error && !data) return <LoadError error={error} retry={() => void refetch()} />;
  if (!data) return <PageSkeleton />;
  const add = (event: FormEvent) => {
    event.preventDefault();
    change.mutate(() => api.post("/outreach/dnc", { value }), { onSuccess: () => setValue("") });
  };
  return (
    <Panel flush title={t("settings.dnc.title")} hint={t("settings.dnc.hint")}>
      {canEdit && (
        <form onSubmit={add} className="flex gap-2 border-t border-line row">
          <Input aria-label={t("settings.dnc.value")} placeholder={t("settings.dnc.placeholder")} required value={value} onChange={(e) => setValue(e.target.value)} />
          <Button type="submit" busy={change.isPending}>{t("common.add")}</Button>
        </form>
      )}
      <ul>
        {data.map((entry) => (
          <li key={entry.id} className="flex items-center gap-3 border-t border-line py-1.5 pe-2 ps-4 text-sm">
            <span className="min-w-0 flex-1 truncate font-mono text-xs">{entry.value}</span>
            <span className="min-w-0 flex-1 truncate text-ink-secondary max-sm:hidden">{entry.reason}</span>
            <span className="text-xs text-ink-muted">{ago(entry.created_at)}</span>
            {canEdit && <IconButton label={`${t("common.remove")} ${entry.value}`} onClick={() => change.mutate(() => api.delete(`/outreach/dnc/${entry.id}`))}><Trash2 className="size-4" /></IconButton>}
          </li>
        ))}
      </ul>
      {!data.length && <Empty mark="envelope-fold" title={t("settings.dnc.empty")}>{t("settings.dnc.emptyHelp")}</Empty>}
    </Panel>
  );
}
