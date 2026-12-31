import type { ReplyLabel } from "../../lib/types";

export const REPLY_TONE: Record<ReplyLabel, "good" | "accent" | "bad" | "neutral"> = {
  INTERESTED: "good",
  SENT_PRICE: "accent",
  NEEDS_INFO: "accent",
  DECLINED: "bad",
  AUTO_REPLY: "neutral",
};
