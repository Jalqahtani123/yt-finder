import { useQuery } from "@tanstack/react-query";
import { Trash2 } from "lucide-react";
import { useState, type FormEvent } from "react";
import { DataTable } from "../../components/DataTable";
import { Empty, LoadError } from "../../components/Empty";
import { Button, IconButton, Input, LinkButton, PageSkeleton, Panel, Select } from "../../components/ui";
import { Needs } from "../../components/Needs";
import { api } from "../../lib/api";
import { ago } from "../../lib/format";
import { t } from "../../lib/i18n";
import { useCan } from "../../lib/session";
import type { FraudEntry } from "../../lib/types";
import { useUndoable } from "../../lib/undo";
import { useChange } from "../../lib/useChange";

const KINDS = ["handle", "email", "discord", "domain"] as const;

export function Blacklist() {
  const canDelete = useCan("ADMIN");
  const change = useChange("fraud");
  const undoable = useUndoable("fraud");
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
      <Needs role="REVIEWER">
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
      </Needs>
      {data.length ? (
        <DataTable
          label={t("settings.blacklist.title")}
          rows={data}
          rowKey={(entry) => entry.id}
          head={{ id: "value", label: t("settings.blacklist.value"), cell: (entry) => <span className="font-mono text-sm break-all">{entry.value}</span> }}
          columns={[
            { id: "kind", label: t("settings.blacklist.kind"), cell: (entry) => t(`settings.blacklist.kinds.${entry.kind}`), className: "text-ink-secondary" },
            { id: "reason", label: t("settings.blacklist.reason"), cell: (entry) => entry.reason, className: "text-ink-secondary" },
            { id: "added", label: t("settings.blacklist.added"), cell: (entry) => ago(entry.created_at), className: "text-ink-secondary whitespace-nowrap" },
          ]}
          actions={
            canDelete
              ? (entry) => (
                  <IconButton label={`${t("common.remove")} ${entry.value}`} onClick={() => void undoable({ run: () => api.delete(`/fraud/${entry.id}`), undo: () => api.post(`/fraud/${entry.id}/restore`), message: t("settings.blacklist.removed", { value: entry.value }) })}>
                    <Trash2 className="size-4" />
                  </IconButton>
                )
              : undefined
          }
        />
      ) : (
        <Empty mark="filter-slit" title={t("settings.blacklist.empty")} action={<LinkButton to="/queue">{t("learning.review")}</LinkButton>}>{t("settings.blacklist.emptyHelp")}</Empty>
      )}
    </Panel>
  );
}
