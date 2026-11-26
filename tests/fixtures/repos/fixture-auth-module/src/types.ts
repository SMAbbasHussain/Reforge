export interface User {
  readonly userId: string;
  readonly email?: string;
}

export function toUserId(user: User): string {
  return user.userId;
}
