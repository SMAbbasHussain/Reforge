import type { RawMessage } from './message.js';

export interface Conversation {
  readonly id: string;
  readonly participants: string[];
}

const conversations = new Map<string, Conversation>();

export function createConversation(id: string, participants: string[]): Conversation {
  if (participants.length === 0) {
    throw new Error('a conversation needs at least one participant');
  }
  const conversation: Conversation = { id, participants: [...participants] };
  conversations.set(id, conversation);
  return conversation;
}

export function sendMessage(message: RawMessage): RawMessage {
  if (!message.uid) {
    throw new Error('message is missing a sender');
  }
  const conversation = conversations.get(message.chatId);
  if (!conversation) {
    throw new Error('unknown conversation');
  }
  return message;
}

export function history(id: string, messages: RawMessage[]): RawMessage[] {
  return messages.filter((message) => message.chatId === id);
}
