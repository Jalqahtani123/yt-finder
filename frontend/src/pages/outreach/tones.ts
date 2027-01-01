import type { ReplyLabel } from "../../lib/types";

export const REPLY_TONE: Record<ReplyLabel, "positive" | "accent" | "danger" | "neutral"> = {
  INTERESTED: "positive",
  SENT_PRICE: "accent",
  NEEDS_INFO: "accent",
  DECLINED: "danger",
  AUTO_REPLY: "neutral",
};
