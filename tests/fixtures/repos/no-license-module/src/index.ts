export interface Notification {
  readonly userId: string;
  readonly kind: string;
  readonly payload: Record<string, unknown>;
}

export function notify(userId: string, kind: string, payload: Record<string, unknown>): Notification {
  if (!userId) {
    throw new Error('notification requires a recipient');
  }
  return { userId, kind, payload };
}
