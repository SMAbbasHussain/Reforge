export function createSession(userId: string): { token: string } {
  return { token: `session-${userId}` };
}
