import type { ReactNode } from "react";
import { t } from "../lib/i18n";
import { Locked } from "../lib/locked";
import { useAuth, useCan } from "../lib/session";
import type { Role } from "../lib/types";

/** Controls that take a role. Everyone sees them, and for someone without the role they are switched off and say why.
 *  The server is what enforces roles. */
export function Needs({ role, children }: { role: Role; children: ReactNode }) {
  const allowed = useCan(role);
  const viewer = useAuth().data?.user?.role === "READ_ONLY";
  return <Locked value={allowed ? null : t(viewer ? "common.viewOnly" : "common.adminOnly")}>{children}</Locked>;
}
