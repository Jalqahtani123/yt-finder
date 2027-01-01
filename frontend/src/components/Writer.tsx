import { useQueryClient } from "@tanstack/react-query";
import { lazy, Suspense, useState, type ReactNode } from "react";
import { api, ApiError } from "../lib/api";
import { isEntity, type Lead } from "../lib/lead";
import { toastError } from "../lib/toast";

const ConversationDialog = lazy(() => import("../pages/outreach/Conversation").then((page) => ({ default: page.ConversationDialog })));

export interface Writer {
  /** Open the conversation with an approved lead, with a first draft ready in it. */
  start: (lead: Lead) => void;
  busy: boolean;
  dialog: ReactNode;
}

/** Write to a lead without leaving the page it was found on. */
export function useWriter(): Writer {
  const client = useQueryClient();
  const [open, setOpen] = useState<number | null>(null);
  const [busy, setBusy] = useState(false);
  const start = async (lead: Lead) => {
    setBusy(true);
    try {
      if (isEntity(lead) && !lead.contact_id) setOpen((await api.post<{ creator_id: number }>(`/entities/${lead.id}/draft`)).creator_id);
      else {
        const contact = isEntity(lead) ? lead.contact_id! : lead.id;
        // Nothing has been written to them yet, so start with a draft. If someone just did, theirs is shown.
        if (!isEntity(lead) && ["", "approved"].includes(lead.stage))
          await api.post(`/outreach/${contact}/draft`, {}).catch((error: unknown) => {
            if (!(error instanceof ApiError && error.status === 409)) throw error;
          });
        setOpen(contact);
      }
      for (const key of ["outreach", "creators", "entities", "badges"]) void client.invalidateQueries({ queryKey: [key] });
    } catch (error) {
      toastError(error);
    } finally {
      setBusy(false);
    }
  };
  return {
    start: (lead) => void start(lead),
    busy,
    dialog: open !== null && (
      <Suspense fallback={null}>
        <ConversationDialog key={open} creatorId={open} onClose={() => setOpen(null)} />
      </Suspense>
    ),
  };
}
