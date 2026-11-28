const SEGMENT_RE = /^[A-Za-z0-9_.-]+$/;

export type RepoValidationResult =
  | { ok: true; url: string }
  | { ok: false; reason: string };

export type RepoBatchResult = {
  added: string[];
  duplicates: string[];
  invalid: { input: string; reason: string }[];
  overLimit: string[];
  nextUrls: string[];
};

function isValidSegment(segment: string): boolean {
  if (!segment || segment === "." || segment === "..") return false;
  return SEGMENT_RE.test(segment);
}

/**
 * Validate and normalize a GitHub repository reference to `https://github.com/owner/repo`.
 * Accepts `owner/repo` shorthand or `github.com/owner/repo(.git)` URLs.
 */
export function validateAndNormalizeRepo(raw: string): RepoValidationResult {
  const trimmed = raw.trim();
  if (!trimmed) {
    return {
      ok: false,
      reason: "Enter a GitHub repository as owner/repo or https://github.com/owner/repo.",
    };
  }

  // Reject anything containing whitespace inside a single entry.
  if (/\s/.test(trimmed)) {
    return {
      ok: false,
      reason: `"${trimmed}" contains spaces. Use owner/repo or https://github.com/owner/repo.`,
    };
  }

  // Plain owner/repo shorthand (no scheme, no domain prefix).
  if (!trimmed.includes("://") && !/^(?:www\.)?github\.com\//i.test(trimmed)) {
    if (!trimmed.includes("/")) {
      return {
        ok: false,
        reason: `"${trimmed}" is not a GitHub repository. Use owner/repo or https://github.com/owner/repo.`,
      };
    }
    if (trimmed.includes("?") || trimmed.includes("#")) {
      return {
        ok: false,
        reason: `Link only the repository root (owner/repo) without query parameters or fragments.`,
      };
    }
    const stripped = trimmed.replace(/\/+$/, "").replace(/\.git$/i, "");
    const parts = stripped.split("/");
    if (parts.length !== 2) {
      return {
        ok: false,
        reason: `"${trimmed}" has extra path segments. Link the repository root as owner/repo.`,
      };
    }
    const [owner, repo] = parts;
    if (!isValidSegment(owner) || !isValidSegment(repo)) {
      return {
        ok: false,
        reason: `"${trimmed}" contains invalid owner or repository characters.`,
      };
    }
    return { ok: true, url: `https://github.com/${owner}/${repo}` };
  }

  // Full or scheme-less GitHub URL.
  const candidate = trimmed.includes("://") ? trimmed : `https://${trimmed}`;
  let parsed: URL;
  try {
    parsed = new URL(candidate);
  } catch {
    return {
      ok: false,
      reason: `"${trimmed}" is not a valid URL. Use owner/repo or https://github.com/owner/repo.`,
    };
  }

  if (parsed.protocol !== "http:" && parsed.protocol !== "https:") {
    return {
      ok: false,
      reason: `Unsupported URL protocol in "${trimmed}". Use https://github.com/owner/repo.`,
    };
  }

  const host = parsed.hostname.toLowerCase();
  if (host !== "github.com" && host !== "www.github.com") {
    return {
      ok: false,
      reason: `Only GitHub repositories are supported (${parsed.hostname} is not github.com).`,
    };
  }

  if (parsed.search || parsed.hash) {
    return {
      ok: false,
      reason: `Link the repository root (https://github.com/owner/repo) without query strings or fragments.`,
    };
  }

  const pathParts = parsed.pathname.split("/").filter(Boolean);
  if (pathParts.length < 2) {
    return {
      ok: false,
      reason: `"${trimmed}" is missing the repository name. Use https://github.com/owner/repo.`,
    };
  }
  if (pathParts.length > 2) {
    return {
      ok: false,
      reason: `Link the repository root (https://github.com/${pathParts[0]}/${pathParts[1].replace(/\.git$/i, "")}) rather than a file or subpage.`,
    };
  }

  const owner = pathParts[0];
  const repo = pathParts[1].replace(/\.git$/i, "");
  if (!isValidSegment(owner) || !isValidSegment(repo)) {
    return {
      ok: false,
      reason: `"${trimmed}" contains invalid owner or repository characters.`,
    };
  }

  return { ok: true, url: `https://github.com/${owner}/${repo}` };
}

/**
 * Parse a user-entered string of whitespace/comma-separated repository links against existing chips.
 */
export function parseRepoInputBatch(
  raw: string,
  existing: string[],
  maxCount = 20,
): RepoBatchResult {
  const pieces = raw
    .split(/[\n,\s]+/)
    .map((item) => item.trim())
    .filter(Boolean);

  const seen = new Set(existing.map((url) => url.toLowerCase()));
  const nextUrls = [...existing];
  const added: string[] = [];
  const duplicates: string[] = [];
  const invalid: { input: string; reason: string }[] = [];
  const overLimit: string[] = [];

  for (const item of pieces) {
    const result = validateAndNormalizeRepo(item);
    if (!result.ok) {
      invalid.push({ input: item, reason: result.reason });
      continue;
    }
    const key = result.url.toLowerCase();
    if (seen.has(key)) {
      duplicates.push(result.url);
      continue;
    }
    if (nextUrls.length >= maxCount) {
      overLimit.push(item);
      continue;
    }
    seen.add(key);
    nextUrls.push(result.url);
    added.push(result.url);
  }

  return { added, duplicates, invalid, overLimit, nextUrls };
}
