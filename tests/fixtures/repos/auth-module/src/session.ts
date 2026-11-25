export interface Session {
  readonly userId: string;
  readonly token: string;
  readonly expiresAt: number;
}

export function createSession(userId: string, ttlMs = 86_400_000): Session {
  return {
    userId,
    token: `sess_${userId}_${ttlMs}`,
    expiresAt: Date.now() + ttlMs,
  };
}

export function isExpired(session: Session, now = Date.now()): boolean {
  return session.expiresAt <= now;
}
