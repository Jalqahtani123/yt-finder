import { useQueryClient } from "@tanstack/react-query";
import { t } from "./i18n";
import { toast, toastError, type Toast } from "./toast";

interface Undoable {
  run: () => Promise<unknown>;
  undo: () => Promise<unknown>;
  /** A function if it depends on what the server answered. */
  message: string | (() => string);
  tone?: Toast["tone"];
}

/** Do something that can be taken back: refetch what it touched, then offer Undo for a few seconds.
 *  This does not belong to a component, because the row it was started from is often gone by then. */
export function useUndoable(...keys: string[]) {
  const client = useQueryClient();
  const refresh = () => Promise.all(keys.map((key) => client.invalidateQueries({ queryKey: [key] })));
  const attempt = async (work: () => Promise<unknown>) => {
    try {
      await work();
      return true;
    } catch (error) {
      toastError(error);
      return false;
    } finally {
      void refresh();
    }
  };
  return async ({ run, undo, message, tone = "info" }: Undoable): Promise<boolean> => {
    const done = await attempt(run);
    if (done) toast(typeof message === "string" ? message : message(), tone, { label: t("common.undo"), run: () => attempt(undo) });
    return done;
  };
}
