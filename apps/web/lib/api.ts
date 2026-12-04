import type { Blueprint, ModuleIntegration } from "./generated/blueprint";

export type User = {
  id: string;
  email: string;
  display_name: string;
  account_status: string;
  created_at: string;
};

export type Project = {
  id: string;
  name: string;
  description: string;
  status: string;
  target_license?: string;
  current_blueprint_version_id: string | null;
  created_at: string;
  updated_at: string;
};

export type BlueprintVersion = {
  id: string;
  project_id: string;
  version: number;
  schema_version: string;
  is_material: boolean;
  change_summary: { changed_sections?: string[]; material?: boolean };
  document: Blueprint;
  created_by: string;
  created_at: string;
};

export type Approval = {
  id: string;
  project_id: string;
  approval_type: string;
  status: string;
  decision: string | null;
  payload: Record<string, unknown>;
  subject_blueprint_version_id: string | null;
  requested_at: string;
  decided_at: string | null;
  decision_comment: string | null;
};

export type Repository = {
  id: string;
  provider: string;
  owner: string;
  name: string;
  canonical_url: string;
  description: string;
  license_spdx: string | null;
  stars: number;
  archived: boolean;
  default_branch: string;
};

export type Candidate = {
  id: string;
  module_id: string;
  repository_id: string;
  decision: string;
  rank: number;
  chassis_alignment?: number;
  scores: Record<string, number>;
  evidence: Record<string, unknown>;
  decision_reason: string;
  repository: Repository;
};

export type PlanningResult = {
  workflow_id: string;
  status: string;
  blueprint_version_id: string | null;
  version: number | null;
  modules: string[];
  requirements: number;
  open_questions: unknown[];
};

export type DiscoveryResult = {
  workflow_id: string | null;
  modules: Record<string, unknown>;
  selection: Record<string, unknown>;
  budgets: Record<string, { queries?: number; candidates?: number }>;
  reuse_plans?: Record<string, ReusePlan>;
  reuse_changes?: ReuseChange[];
  blueprint_version_id?: string | null;
  blueprint_version?: number | null;
  requires_approval?: boolean;
};

export type ReusePlan = {
  module_id: string;
  mode: string;
  priority: number;
  strategy: string;
  reason: string;
  dependency: { name: string; version: string } | null;
  integration: ModuleIntegration;
};

export type ReuseChange = {
  module_id: string;
  from_strategy: string;
  to_strategy: string;
  mode: string;
  priority: number;
  reason: string;
};

export type CheckProgress = {
  check: string;
  category: string;
  status: string;
  exit_code?: number;
  output?: string;
};

export type StageDetail = {
  checks?: CheckProgress[];
  current_check?: string | null;
  checks_passed?: number;
  checks_failed?: number;
  [key: string]: unknown;
};

export type StageInfo = {
  status?: string;
  attempts?: number;
  error?: string;
  duration_ms?: number;
  started_at?: string;
  completed_at?: string;
  failed_at?: string;
  detail?: StageDetail;
};

export type Build = {
  id: string;
  project_id: string;
  blueprint_version_id: string;
  status: string;
  current_stage: string | null;
  stages: Record<string, StageInfo>;
  metrics?: Record<string, unknown>;
  started_at: string | null;
  completed_at: string | null;
  failure_summary: string | null;
  repair_attempts: number;
  pause_requested?: boolean;
  cancel_requested?: boolean;
};

export type Artifact = {
  id: string;
  project_id: string;
  build_id: string | null;
  kind: string;
  storage_location: string;
  content_digest: string;
  size_bytes: number;
  metadata_json: Record<string, unknown>;
  created_at: string;
};

export type AgentTask = {
  id: string;
  agent_type: string;
  task_type: string;
  status: string;
  attempt: number;
  error: string | null;
  started_at: string | null;
  completed_at: string | null;
};

export type EventRow = {
  id: number;
  type: string;
  payload: Record<string, unknown>;
  created_at: string | null;
  build_id?: string | null;
};

export type ManifestFile = {
  repository: string;
  commit_sha: string;
  original_path: string;
  destination_path: string;
  original_digest: string;
  result_digest: string;
  license_spdx: string | null;
};

export type EmulatorDevice = {
  platform: string;
  id: string;
  name: string;
};

export type PreviewInfo = {
  build_id: string;
  status: string;
  targets: string[];
  is_web: boolean;
  is_mobile: boolean;
  preview_url: string;
  available_emulators: EmulatorDevice[];
};

export type EmulatorLaunchResult = {
  mode: "local_emulator" | "browser_emulator";
  launched: boolean;
  preview_url: string;
  platform?: string;
  device?: string;
  message?: string;
};

export type PreviewChatMessage = {
  role: "user" | "assistant";
  content: string;
};

export type PreviewChatResponse = {
  reply: string;
  updated: boolean;
  revision: number;
  preview_url: string;
  project_name: string;
};

export type BlueprintPresentation = {
  project_title?: string;
  project_summary?: string;
  review_heading?: string;
  review_subheading?: string;
  overview_heading?: string;
  requirements_heading?: string;
  requirements_subheading?: string;
  modules_heading?: string;
  modules_subheading?: string;
  questions_heading?: string;
  risks_heading?: string;
};

export type ProductVerificationReport = {
  satisfied: boolean;
  alignment_score: number;
  summary: string;
  requirements_checked: {
    id: string;
    statement: string;
    satisfied: boolean;
    evidence?: string;
    gap?: string;
  }[];
  modules_checked: {
    id: string;
    name: string;
    represented: boolean;
    evidence?: string;
  }[];
  missing_features: string[];
  mismatches: string[];
  auto_repaired: boolean;
  repair_summary?: string | null;
};

export type CleanupReport = {
  removed_files: string[];
  removed_modules: string[];
  pruned_references: { file: string; reference: string; reason: string }[];
  removed_shims: string[];
  removed_directories: string[];
  removed_file_count: number;
  pruned_reference_count: number;
  summary: string;
};

export type ReviewFinding = {
  severity: "info" | "low" | "medium" | "high" | "critical";
  category: string;
  path?: string | null;
  message: string;
};

export type ReviewReport = {
  verdict: "pass" | "needs_changes" | "fail";
  findings: ReviewFinding[];
  attribution_complete: boolean;
  architecture_conformant: boolean;
};

export type BuildManifest = {
  manifest_version: string;
  project_id: string;
  build_id: string;
  blueprint_version: number;
  target: Record<string, string>;
  sources: {
    repository: string;
    commit_sha: string;
    license: string | null;
    extracted_paths: string[];
  }[];
  files: ManifestFile[];
  generated_files?: {
    path: string;
    digest: string;
    composition_strategy: string;
    module_id: string;
    reason?: string;
  }[];
  module_composition?: Record<string, string>;
  integrations?: {
    module_id: string;
    repository: string;
    mode: string;
    priority: number;
    license: string | null;
    dependency: Record<string, string>;
    base_url: string | null;
    env_vars: string[];
    service: Record<string, string>;
    glue_files: string[];
    reason: string;
  }[];
  composition?: {
    extracted_lines: number;
    generated_glue_lines: number;
    total_lines: number;
    extracted_to_total_ratio: number;
    glue_to_extracted_ratio: number;
    build_passed: boolean;
    composition_strategies: Record<string, number>;
  };
  transformations: { destination_path: string; transformation_type: string }[];
  validation: {
    build_passed: boolean;
    unit_tests_passed: boolean;
    integration_tests_passed: boolean;
    end_to_end_passed: boolean;
    details: Record<string, string>;
  };
  created_at: string;
};

export type ProviderPreset = {
  slug: string;
  label: string;
  base_url: string;
  default_model: string;
  supports_embeddings: boolean;
  requires_base_url: boolean;
};

export type ProviderCredential = {
  id: string;
  provider: string;
  label: string;
  scope: "user" | "project";
  project_id: string | null;
  base_url: string | null;
  models: Record<string, string>;
  key_hint: string;
  enabled: boolean;
  last_tested_at: string | null;
  last_test_status: string | null;
  last_test_error: string | null;
  created_at: string;
  updated_at: string;
};

export type ProviderStatus = {
  byok_enabled: boolean;
  server_fallback_allowed: boolean;
  active_source: "user" | "project" | "server";
  active_provider: string;
  active_models: Record<string, string>;
  credential_id: string | null;
  credentials: ProviderCredential[];
  presets: ProviderPreset[];
};

export type ProviderTestResult = {
  ok: boolean;
  provider: string;
  latency_ms: number;
  error: string | null;
};

export type SaveProviderKeyPayload = {
  provider: string;
  api_key: string;
  label?: string;
  base_url?: string | null;
  project_id?: string | null;
  models?: Record<string, string>;
  enabled?: boolean;
};

export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
    message: string,
    readonly details?: unknown,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

type RequestOptions = {
  method?: string;
  body?: unknown;
  signal?: AbortSignal;
  timeoutMs?: number;
};

type ErrorEnvelope = {
  error?: { code?: string; message?: string; details?: unknown };
};

const DEFAULT_TIMEOUT_MS = 30_000;
const LONG_OP_TIMEOUT_MS = 180_000;

function composeSignal(
  callerSignal?: AbortSignal,
  timeoutMs = DEFAULT_TIMEOUT_MS,
): {
  signal: AbortSignal;
  didTimeout: () => boolean;
  didCallerAbort: () => boolean;
  cleanup: () => void;
} {
  const controller = new AbortController();
  let timedOut = false;
  let callerAborted = Boolean(callerSignal?.aborted);

  const onCallerAbort = () => {
    callerAborted = true;
    controller.abort();
  };

  if (callerSignal) {
    if (callerSignal.aborted) {
      callerAborted = true;
      controller.abort();
    } else {
      callerSignal.addEventListener("abort", onCallerAbort, { once: true });
    }
  }

  const timer =
    timeoutMs > 0
      ? setTimeout(() => {
          timedOut = true;
          controller.abort();
        }, timeoutMs)
      : undefined;

  return {
    signal: controller.signal,
    didTimeout: () => timedOut,
    didCallerAbort: () => callerAborted,
    cleanup: () => {
      if (timer !== undefined) clearTimeout(timer);
      callerSignal?.removeEventListener("abort", onCallerAbort);
    },
  };
}

async function request<T>(
  path: string,
  options: RequestOptions = {},
): Promise<T> {
  const { signal, didTimeout, didCallerAbort, cleanup } = composeSignal(
    options.signal,
    options.timeoutMs ?? DEFAULT_TIMEOUT_MS,
  );
  try {
    const response = await fetch(path, {
      method: options.method ?? "GET",
      credentials: "include",
      cache: "no-store",
      signal,
      headers:
        options.body === undefined
          ? undefined
          : { "Content-Type": "application/json" },
      body:
        options.body === undefined ? undefined : JSON.stringify(options.body),
    });
    if (!response.ok) {
      let body: ErrorEnvelope | null = null;
      try {
        body = (await response.json()) as ErrorEnvelope;
      } catch {
        body = null;
      }
      throw new ApiError(
        response.status,
        body?.error?.code ?? "request_failed",
        body?.error?.message ?? response.statusText,
        body?.error?.details,
      );
    }
    if (response.status === 204) {
      return undefined as T;
    }
    return (await response.json()) as T;
  } catch (caught) {
    if (caught instanceof ApiError) throw caught;
    if (didCallerAbort()) {
      throw new ApiError(
        0,
        "request_aborted",
        "Stopped waiting in your browser. The server may still finish in the background.",
      );
    }
    if (didTimeout()) {
      throw new ApiError(
        408,
        "request_timeout",
        "The server took longer than expected to respond. Your work is still preserved here — refresh or check status before retrying.",
      );
    }
    throw caught;
  } finally {
    cleanup();
  }
}

async function artifactBody(
  artifactId: string,
  signal?: AbortSignal,
): Promise<Response> {
  const composed = composeSignal(signal, 60_000);
  try {
    const response = await fetch(`/api/artifacts/${artifactId}/content`, {
      credentials: "include",
      cache: "no-store",
      signal: composed.signal,
    });
    if (!response.ok) {
      throw new ApiError(
        response.status,
        "artifact_unavailable",
        "artifact could not be read",
      );
    }
    return response;
  } catch (caught) {
    if (caught instanceof ApiError) throw caught;
    if (composed.didTimeout()) {
      throw new ApiError(
        408,
        "request_timeout",
        "Reading the artifact timed out. Please try again.",
      );
    }
    throw caught;
  } finally {
    composed.cleanup();
  }
}

export const api = {
  me: () => request<User>("/api/auth/me"),
  login: (email: string, password: string) =>
    request<User>("/api/auth/login", {
      method: "POST",
      body: { email, password },
    }),
  register: (email: string, password: string, display_name: string) =>
    request<User>("/api/auth/register", {
      method: "POST",
      body: { email, password, display_name },
    }),
  logout: () =>
    request<{ message: string }>("/api/auth/logout", { method: "POST" }),

  listProjects: () => request<Project[]>("/api/projects"),
  createProject: (name: string, description: string) =>
    request<Project>("/api/projects", {
      method: "POST",
      body: { name, description },
    }),
  getProject: (projectId: string) =>
    request<Project>(`/api/projects/${projectId}`),
  deleteProject: (projectId: string) =>
    request<{ message: string }>(`/api/projects/${projectId}`, {
      method: "DELETE",
    }),

  listBlueprints: (projectId: string) =>
    request<BlueprintVersion[]>(`/api/projects/${projectId}/blueprints`),
  editBlueprint: (blueprintId: string, document: Blueprint) =>
    request<BlueprintVersion>(`/api/blueprints/${blueprintId}`, {
      method: "PATCH",
      body: { document, created_by: "user" },
    }),
  approveBlueprint: (
    blueprintId: string,
    decision: "granted" | "rejected",
    comment?: string,
  ) =>
    request<Approval>(`/api/blueprints/${blueprintId}/approve`, {
      method: "POST",
      body: { decision, comment },
    }),
  discover: (
    blueprintId: string,
    repositoryUrls?: string[],
    options?: { signal?: AbortSignal },
  ) =>
    request<DiscoveryResult>(`/api/blueprints/${blueprintId}/discovery`, {
      method: "POST",
      body: repositoryUrls?.length ? { repository_urls: repositoryUrls } : {},
      signal: options?.signal,
      timeoutMs: LONG_OP_TIMEOUT_MS,
    }),

  startPlanning: (
    projectId: string,
    idea: string,
    repositoryUrls?: string[],
    options?: { signal?: AbortSignal },
  ) =>
    request<PlanningResult>(`/api/projects/${projectId}/planning/start`, {
      method: "POST",
      body: {
        idea,
        constraints: {},
        repository_urls: repositoryUrls ?? [],
      },
      signal: options?.signal,
      timeoutMs: LONG_OP_TIMEOUT_MS,
    }),

  listCandidates: (projectId: string, moduleId?: string) =>
    request<Candidate[]>(
      `/api/projects/${projectId}/candidates${moduleId ? `?module_id=${encodeURIComponent(moduleId)}` : ""}`,
    ),
  listApprovals: (projectId: string) =>
    request<Approval[]>(`/api/projects/${projectId}/approvals`),
  decideApproval: (
    approvalId: string,
    decision: "granted" | "rejected",
    comment?: string,
  ) =>
    request<Approval>(`/api/approvals/${approvalId}/decision`, {
      method: "POST",
      body: { decision, comment },
    }),
  listActivity: (projectId: string) =>
    request<AgentTask[]>(`/api/projects/${projectId}/activity`),
  replayEvents: (projectId: string) =>
    request<EventRow[]>(`/api/projects/${projectId}/events/replay`),

  listBuilds: (projectId: string) =>
    request<Build[]>(`/api/projects/${projectId}/builds`),
  getBuild: (buildId: string) => request<Build>(`/api/builds/${buildId}`),
  createBuild: (projectId: string, autoStart = true) =>
    request<Build>(`/api/projects/${projectId}/builds`, {
      method: "POST",
      body: { auto_start: autoStart },
    }),
  runBuild: (buildId: string) =>
    request<Build>(`/api/builds/${buildId}/run`, { method: "POST" }),
  pauseBuild: (buildId: string) =>
    request<Build>(`/api/builds/${buildId}/pause`, { method: "POST" }),
  resumeBuild: (buildId: string) =>
    request<Build>(`/api/builds/${buildId}/resume`, { method: "POST" }),
  retryBuild: (buildId: string, stage?: string) =>
    request<Build>(`/api/builds/${buildId}/retry`, {
      method: "POST",
      body: { stage: stage ?? null, auto_start: true },
    }),
  cancelBuild: (buildId: string) =>
    request<Build>(`/api/builds/${buildId}/cancel`, { method: "POST" }),

  listBuildArtifacts: (buildId: string) =>
    request<Artifact[]>(`/api/builds/${buildId}/artifacts`),
  previewInfo: (buildId: string) =>
    request<PreviewInfo>(`/api/builds/${buildId}/preview-info`),
  previewUrl: (buildId: string, rev?: number) =>
    rev
      ? `/api/builds/${buildId}/preview?rev=${rev}`
      : `/api/builds/${buildId}/preview`,
  previewChat: (
    buildId: string,
    message: string,
    history: PreviewChatMessage[],
    options?: { signal?: AbortSignal },
  ) =>
    request<PreviewChatResponse>(`/api/builds/${buildId}/preview/chat`, {
      method: "POST",
      body: { message, history },
      signal: options?.signal,
      timeoutMs: LONG_OP_TIMEOUT_MS,
    }),
  codeDownloadUrl: (buildId: string) => `/api/builds/${buildId}/download/code`,
  executableDownloadUrl: (buildId: string) =>
    `/api/builds/${buildId}/download/executable`,
  launchEmulator: (buildId: string, platform?: string, deviceId?: string) =>
    request<EmulatorLaunchResult>(`/api/builds/${buildId}/emulator/launch`, {
      method: "POST",
      body: { platform: platform ?? null, device_id: deviceId ?? null },
    }),
  artifactJson: async <T>(artifactId: string): Promise<T> =>
    (await (await artifactBody(artifactId)).json()) as T,
  artifactText: async (artifactId: string): Promise<string> =>
    (await artifactBody(artifactId)).text(),
  artifactUrl: (artifactId: string) => `/api/artifacts/${artifactId}/content`,

  providerStatus: (projectId?: string) =>
    request<ProviderStatus>(
      `/api/provider-keys/status${projectId ? `?project_id=${encodeURIComponent(projectId)}` : ""}`,
    ),
  listProviderKeys: () => request<ProviderCredential[]>("/api/provider-keys"),
  saveProviderKey: (payload: SaveProviderKeyPayload) =>
    request<ProviderCredential>("/api/provider-keys", {
      method: "POST",
      body: payload,
    }),
  deleteProviderKey: (credentialId: string) =>
    request<{ message: string }>(
      `/api/provider-keys/${encodeURIComponent(credentialId)}`,
      { method: "DELETE" },
    ),
  testProviderKey: (credentialId: string) =>
    request<ProviderTestResult>(
      `/api/provider-keys/${encodeURIComponent(credentialId)}/test`,
      { method: "POST", timeoutMs: 60_000 },
    ),
};
