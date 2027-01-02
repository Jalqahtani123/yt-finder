import { useQuery } from "@tanstack/react-query";
import { Trash2 } from "lucide-react";
import { useState, type FormEvent } from "react";
import { DataTable } from "../../components/DataTable";
import { Empty, LoadError } from "../../components/Empty";
import { Button, IconButton, Input, PageSkeleton, Panel } from "../../components/ui";
import { Needs } from "../../components/Needs";
import { api } from "../../lib/api";
import { ago } from "../../lib/format";
import { t } from "../../lib/i18n";
import { useCan } from "../../lib/session";
import { useUndoable } from "../../lib/undo";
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
  const undoable = useUndoable("dnc", "outreach");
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
      <Needs role="REVIEWER">
        <form onSubmit={add} className="flex gap-2 border-t border-line row">
          <Input aria-label={t("settings.dnc.value")} placeholder={t("settings.dnc.placeholder")} required value={value} onChange={(e) => setValue(e.target.value)} />
          <Button type="submit" busy={change.isPending}>{t("common.add")}</Button>
        </form>
      </Needs>
      {data.length > 0 && (
        <DataTable
          label={t("settings.dnc.title")}
          rows={data}
          rowKey={(entry) => entry.id}
          head={{ id: "value", label: t("settings.dnc.value"), cell: (entry) => <span className="font-mono text-sm break-all">{entry.value}</span> }}
          columns={[
            { id: "reason", label: t("settings.blacklist.reason"), cell: (entry) => entry.reason, className: "text-ink-secondary" },
            { id: "added", label: t("settings.blacklist.added"), cell: (entry) => ago(entry.created_at), className: "text-ink-secondary whitespace-nowrap" },
          ]}
          actions={
            canEdit
              ? (entry) => (
                  <IconButton label={`${t("common.remove")} ${entry.value}`} onClick={() => void undoable({ run: () => api.delete(`/outreach/dnc/${entry.id}`), undo: () => api.post("/outreach/dnc", { value: entry.value, reason: entry.reason }), message: t("settings.dnc.removed", { value: entry.value }) })}>
                    <Trash2 className="size-4" />
                  </IconButton>
                )
              : undefined
          }
        />
      )}
      {!data.length && <Empty mark="envelope-fold" title={t("settings.dnc.empty")}>{t("settings.dnc.emptyHelp")}</Empty>}
    </Panel>
  );
}
