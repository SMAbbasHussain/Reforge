const DRAFT_PREFIX = "reforge:draft:v1:";
const MAX_DRAFT_AGE_MS = 14 * 24 * 60 * 60 * 1000;

export type IdeaDraft = {
  idea: string;
  repoUrls: string[];
  updatedAt: string;
};

export type BlueprintJsonDraft = {
  editor: string;
  updatedAt: string;
};

function userSegment(userId?: string | null): string {
  return encodeURIComponent(userId && userId.trim() ? userId : "anon");
}

function draftStorageKey(
  userId: string | null | undefined,
  projectId: string,
  draftKey: string,
): string {
  return `${DRAFT_PREFIX}${userSegment(userId)}:${encodeURIComponent(projectId)}:${draftKey}`;
}

export function readDraft<T extends { updatedAt?: string }>(
  userId: string | null | undefined,
  projectId: string,
  draftKey: string,
  maxAgeMs = MAX_DRAFT_AGE_MS,
): T | null {
  if (typeof window === "undefined") return null;
  const key = draftStorageKey(userId, projectId, draftKey);
  try {
    const raw = window.localStorage.getItem(key);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as unknown;
    if (!parsed || typeof parsed !== "object") {
      window.localStorage.removeItem(key);
      return null;
    }
    const candidate = parsed as T;
    if (typeof candidate.updatedAt === "string") {
      const timestamp = Date.parse(candidate.updatedAt);
      if (Number.isNaN(timestamp) || Date.now() - timestamp > maxAgeMs) {
        window.localStorage.removeItem(key);
        return null;
      }
    }
    return candidate;
  } catch {
    try {
      window.localStorage.removeItem(key);
    } catch {
      // Ignore storage access restrictions.
    }
    return null;
  }
}

export function writeDraft<T>(
  userId: string | null | undefined,
  projectId: string,
  draftKey: string,
  value: T,
): boolean {
  if (typeof window === "undefined") return false;
  const key = draftStorageKey(userId, projectId, draftKey);
  try {
    window.localStorage.setItem(key, JSON.stringify(value));
    return true;
  } catch {
    return false;
  }
}

export function clearDraft(
  userId: string | null | undefined,
  projectId: string,
  draftKey: string,
): void {
  if (typeof window === "undefined") return;
  const key = draftStorageKey(userId, projectId, draftKey);
  try {
    window.localStorage.removeItem(key);
  } catch {
    // Ignore storage access restrictions.
  }
}

export function clearProjectDrafts(
  userId: string | null | undefined,
  projectId: string,
): void {
  clearDraft(userId, projectId, "idea");
  clearDraft(userId, projectId, "blueprint-json");
}

export function clearUserDrafts(userId?: string | null): void {
  if (typeof window === "undefined") return;
  const prefix = `${DRAFT_PREFIX}${userSegment(userId)}:`;
  try {
    const keysToDelete: string[] = [];
    for (let index = 0; index < window.localStorage.length; index++) {
      const key = window.localStorage.key(index);
      if (key && key.startsWith(prefix)) {
        keysToDelete.push(key);
      }
    }
    for (const key of keysToDelete) {
      window.localStorage.removeItem(key);
    }
  } catch {
    // Ignore storage access restrictions.
  }
}
