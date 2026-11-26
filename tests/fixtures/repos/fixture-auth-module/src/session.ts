import type { User } from "./types.js";

export interface Session {
  readonly userId: string;
  readonly issuedAt: string;
}

export function createSession(user: User): Session {
  if (!user.userId) {
    throw new TypeError("user has no userId");
  }
  return { userId: user.userId, issuedAt: new Date(0).toISOString() };
}
