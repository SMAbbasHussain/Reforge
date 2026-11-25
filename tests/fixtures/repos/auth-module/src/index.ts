import { createSession, isExpired, type Session } from './session.js';

export interface AuthRequest {
  readonly email: string;
  readonly password: string;
}

export interface AuthResult {
  readonly userId: string;
  readonly session: Session;
}

export function authenticate(request: AuthRequest): AuthResult | null {
  if (!request.email.includes('@') || request.password.length < 8) {
    return null;
  }
  const local = request.email.split('@')[0];
  const userId = `user_${local}`;
  return { userId, session: createSession(userId) };
}

export function currentUser(session: Session | null): { userId: string } | null {
  if (!session || isExpired(session)) {
    return null;
  }
  return { userId: session.userId };
}
