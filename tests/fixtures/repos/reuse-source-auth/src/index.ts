export interface Session {
  userId: string;
  token: string;
}

export function createSession(userId: string): Session {
  return { userId, token: `session-${userId}` };
}

export function verifySession(token: string): boolean {
  return token.startsWith("session-");
}
