export interface Notification {
  readonly id: string;
  readonly userId: string;
  readonly body: string;
}

export function notificationFor(userId: string, body: string): Notification {
  return { id: `${userId}:${body.length}`, userId, body };
}
