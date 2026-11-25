export interface RawMessage {
  readonly messageId: string;
  readonly chatId: string;
  readonly uid: string;
  readonly body: string;
  readonly createdAt: string;
}
