import { ListPlus } from "lucide-react";
import { useState } from "react";
import { t } from "../lib/i18n";
import { actionName, usePluginAction, usePlugins } from "../lib/plugins";
import { useCan } from "../lib/session";
import type { EntityKind, PluginAction } from "../lib/types";
import { Modal } from "./Dialog";
import { Button, Select } from "./ui";

export const actionsFor = (actions: PluginAction[], type: string) => actions.filter((action) => !action.entity_type || action.entity_type === type);

/** What enabled plugins can do with one result. One button, or a menu when there are several. */
export function PluginActions({ subject, type }: { subject: string; type: EntityKind }) {
  const { data } = usePlugins();
  const allowed = useCan("REVIEWER");
  const run = usePluginAction();
  const [asking, setAsking] = useState<PluginAction | null>(null);
  const actions = actionsFor(data?.actions ?? [], type);
  if (!allowed || !actions.length) return null;
  const choose = (action: PluginAction) => (action.confirm ? setAsking(action) : run.mutate({ action, ref: subject }));
  return (
    <>
      {actions.length === 1 ? (
        <Button variant="ghost" icon={<ListPlus className="size-4" />} busy={run.isPending} title={actionName(actions[0])} onClick={() => choose(actions[0])}>
          {actions[0].label || t("plugins.enrich")}
        </Button>
      ) : (
        <Select
          aria-label={t("plugins.actions")}
          className="w-37 border-transparent! bg-transparent! text-ink-secondary"
          disabled={run.isPending}
          value=""
          onChange={(event) => {
            const action = actions[Number(event.target.value)];
            if (action) choose(action);
          }}
        >
          <option value="">{run.isPending ? t("plugins.working") : t("plugins.actions")}</option>
          {actions.map((action, index) => (
            <option key={`${action.plugin_id}-${action.id}`} value={index}>
              {actionName(action)}
            </option>
          ))}
        </Select>
      )}
      {asking && (
        <Modal
          open
          onClose={() => setAsking(null)}
          title={actionName(asking)}
          footer={
            <>
              <Button onClick={() => setAsking(null)}>{t("common.cancel")}</Button>
              <Button
                variant="primary"
                onClick={() => {
                  run.mutate({ action: asking, ref: subject });
                  setAsking(null);
                }}
              >
                {asking.label}
              </Button>
            </>
          }
        >
          <p>{asking.confirm}</p>
        </Modal>
      )}
    </>
  );
}
