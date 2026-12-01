export interface Session {
  userId: string;
  token: string;
}

export function createSession(userId: string): Session {
  return { userId, token: `session-${userId}` };
}

export function startServer(port = 8080): number {
  return port;
}
