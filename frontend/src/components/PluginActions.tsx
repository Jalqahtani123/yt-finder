import { Puzzle } from "lucide-react";
import { useState, type ReactNode } from "react";
import { t } from "../lib/i18n";
import { actionName, usePluginAction, usePlugins } from "../lib/plugins";
import { useCan } from "../lib/session";
import type { EntityKind, PluginAction } from "../lib/types";
import { Modal } from "./Dialog";
import type { MenuItem } from "./MoreMenu";
import { Button } from "./ui";

export const actionsFor = (actions: PluginAction[], type: string) => actions.filter((action) => !action.entity_type || action.entity_type === type);

/** What plugins that are on can do with one result, as menu items, and the question some of them ask first. */
export function usePluginItems(subject: string, type: EntityKind): { items: MenuItem[]; busy: boolean; dialog: ReactNode } {
  const { data } = usePlugins();
  const allowed = useCan("REVIEWER");
  const run = usePluginAction();
  const [asking, setAsking] = useState<PluginAction | null>(null);
  const actions = allowed ? actionsFor(data?.actions ?? [], type) : [];
  const start = (action: PluginAction) => run.mutate({ action, ref: subject });
  return {
    busy: run.isPending,
    items: actions.map((action) => ({ id: `${action.plugin_id}-${action.id}`, label: actionName(action), icon: <Puzzle className="size-4" />, run: () => (action.confirm ? setAsking(action) : start(action)) })),
    dialog: asking && (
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
                start(asking);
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
    ),
  };
}
