export interface OAuthProfile {
  readonly provider: string;
  readonly providerUserId: string;
  readonly email?: string;
}

export function linkProfile(profile: OAuthProfile): { userId: string; provider: string } {
  if (!profile.providerUserId) {
    throw new Error('provider user id is required');
  }
  return { userId: `oauth_${profile.provider}_${profile.providerUserId}`, provider: profile.provider };
}

export function callbackUrl(base: string, provider: string): string {
  return `${base.replace(/\/$/, '')}/auth/${provider}/callback`;
}
