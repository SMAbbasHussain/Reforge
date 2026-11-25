export interface Credentials {
  readonly email: string;
  readonly password: string;
}

export function isValidPassword(password: string): boolean {
  return password.length >= 12 && /\d/.test(password);
}

export function normalizeEmail(email: string): string {
  return email.trim().toLowerCase();
}

export function checkCredentials(credentials: Credentials): boolean {
  return normalizeEmail(credentials.email).includes('@') && isValidPassword(credentials.password);
}
