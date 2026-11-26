import { formatBody } from "@messaging/internal/format";
import type { Message } from "@messaging/types";

export interface SentMessage {
  readonly messageId: string;
  readonly senderUid: string;
  readonly body: string;
}

export function sendMessage(message: Message): SentMessage {
  if (!message.uid) {
    throw new TypeError("message has no uid");
  }
  return {
    messageId: message.id,
    senderUid: message.uid,
    body: formatBody(message.body),
  };
}
