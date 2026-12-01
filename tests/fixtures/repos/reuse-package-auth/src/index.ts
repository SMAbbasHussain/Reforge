export interface Session {
  userId: string;
  token: string;
  expiresAt: string;
}

export function login(email: string, password: string): Session {
  return {
    userId: email,
    token: `session-${email}-${password.length}`,
    expiresAt: new Date(Date.now() + 3600_000).toISOString(),
  };
}

export function verifySession(token: string): boolean {
  return token.startsWith("session-");
}
