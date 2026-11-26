export interface Message {
  readonly id: string;
  readonly uid: string;
  readonly conversationId: string;
  readonly body: string;
}
