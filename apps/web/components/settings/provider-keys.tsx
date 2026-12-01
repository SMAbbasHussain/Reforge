"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  ArrowLeft,
  CheckCircle2,
  CircleAlert,
  KeyRound,
  LoaderCircle,
  ShieldCheck,
  Trash2,
  Zap,
} from "lucide-react";
import {
  api,
  ApiError,
  type Project,
  type ProviderCredential,
  type ProviderStatus,
  type User,
} from "@/lib/api";
import { CovenHeader } from "@/components/coven/coven-header";

const TASK_LABELS: Record<string, string> = {
  planning: "Planning",
  analysis: "Repository analysis",
  selection: "Candidate selection",
  repair: "Build repair",
};

export function ProviderKeys() {
  const router = useRouter();
  const [user, setUser] = useState<User | null>(null);
  const [status, setStatus] = useState<ProviderStatus | null>(null);
  const [projects, setProjects] = useState<Project[]>([]);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState("");
  const [actionError, setActionError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState<string | null>(null);
  const [signingOut, setSigningOut] = useState(false);

  const [provider, setProvider] = useState("openai");
  const [label, setLabel] = useState("");
  const [apiKey, setApiKey] = useState("");
  const [baseUrl, setBaseUrl] = useState("");
  const [projectId, setProjectId] = useState("");
  const [planningModel, setPlanningModel] = useState("");
  const [analysisModel, setAnalysisModel] = useState("");
  const requestVersion = useRef(0);

  const load = useCallback(async () => {
    const version = ++requestVersion.current;
    setLoadError("");
    try {
      const [me, providerStatus, projectList] = await Promise.all([
        api.me(),
        api.providerStatus(),
        api.listProjects(),
      ]);
      if (version !== requestVersion.current) return;
      setUser(me);
      setStatus(providerStatus);
      setProjects(projectList);
    } catch (caught) {
      if (version !== requestVersion.current) return;
      if (caught instanceof ApiError && caught.status === 401) {
        router.replace("/login");
        return;
      }
      setLoadError(
        caught instanceof ApiError
          ? caught.message
          : "Could not load your provider settings.",
      );
    } finally {
      if (version === requestVersion.current) setLoading(false);
    }
  }, [router]);

  useEffect(() => {
    void load();
    return () => {
      requestVersion.current++;
    };
  }, [load]);

  const preset = useMemo(
    () => status?.presets.find((item) => item.slug === provider) ?? null,
    [status, provider],
  );

  async function save(event: React.FormEvent) {
    event.preventDefault();
    if (busy) return;
    if (!apiKey.trim()) {
      setActionError("Paste the API key for this provider.");
      return;
    }
    setBusy("save");
    setActionError("");
    setNotice("");
    try {
      const models: Record<string, string> = {};
      if (planningModel.trim()) models.planning = planningModel.trim();
      if (analysisModel.trim()) models.analysis = analysisModel.trim();
      await api.saveProviderKey({
        provider,
        api_key: apiKey.trim(),
        label: label.trim(),
        base_url: baseUrl.trim() || null,
        project_id: projectId || null,
        models,
      });
      setApiKey("");
      setNotice(
        projectId
          ? "Project key saved. Builds for this project now use it."
          : "Key saved. New planning and build runs now use your provider.",
      );
      const next = await api.providerStatus();
      setStatus(next);
    } catch (caught) {
      if (caught instanceof ApiError && caught.status === 401) {
        router.replace("/login");
        return;
      }
      setActionError(
        caught instanceof ApiError
          ? caught.message
          : "Could not save the provider key. Please try again.",
      );
    } finally {
      setBusy(null);
    }
  }

  async function testKey(credential: ProviderCredential) {
    if (busy) return;
    setBusy(`test:${credential.id}`);
    setActionError("");
    setNotice("");
    try {
      const result = await api.testProviderKey(credential.id);
      setNotice(
        result.ok
          ? `${credential.provider} replied in ${result.latency_ms} ms.`
          : `Connection failed: ${result.error ?? "unknown provider error"}`,
      );
      setStatus(await api.providerStatus());
    } catch (caught) {
      setActionError(
        caught instanceof ApiError ? caught.message : "The provider test could not run.",
      );
    } finally {
      setBusy(null);
    }
  }

  async function removeKey(credential: ProviderCredential) {
    if (busy) return;
    setBusy(`delete:${credential.id}`);
    setActionError("");
    setNotice("");
    try {
      await api.deleteProviderKey(credential.id);
      setNotice("Provider key deleted.");
      setStatus(await api.providerStatus());
    } catch (caught) {
      setActionError(
        caught instanceof ApiError ? caught.message : "Could not delete the provider key.",
      );
    } finally {
      setBusy(null);
    }
  }

  async function signOut() {
    if (signingOut) return;
    setSigningOut(true);
    try {
      await api.logout();
      router.replace("/login");
    } catch {
      setSigningOut(false);
    }
  }

  const credentials = status?.credentials ?? [];

  return (
    <div className="coven-workspace providers-workspace">
      <CovenHeader
        user={user}
        onSignOut={() => void signOut()}
        signingOut={signingOut}
        navigation={
          <Link href="/" className="is-current">
            <ArrowLeft size={17} aria-hidden="true" />
            Back to projects
          </Link>
        }
      />
      <main className="providers-main">
        <section className="providers-hero">
          <p className="coven-greeting">Settings / Bring your own key</p>
          <h1>
            Your models.
            <br />
            <em>Your keys.</em>
          </h1>
          <p>
            Reforge works with any OpenAI-compatible provider. Add your own key to
            run planning, analysis and repairs on your account, or leave it empty to
            use the server provider.
          </p>
          <p className="providers-shield">
            <ShieldCheck size={16} aria-hidden="true" />
            Keys are encrypted before storage and never shown again after saving.
          </p>
        </section>

        {actionError && (
          <div className="coven-alert" role="alert">
            <CircleAlert size={18} aria-hidden="true" />
            <p>{actionError}</p>
          </div>
        )}
        {loadError && (
          <div className="coven-alert" role="alert">
            <CircleAlert size={18} aria-hidden="true" />
            <p>{loadError}</p>
            <button type="button" className="coven-text-button" onClick={() => void load()}>
              Try again
            </button>
          </div>
        )}
        {notice && (
          <div className="coven-notice coven-notice-inline" role="status">
            <CheckCircle2 size={16} aria-hidden="true" />
            <span>{notice}</span>
          </div>
        )}

        {loading ? (
          <p className="providers-loading" role="status">
            <LoaderCircle size={18} className="coven-spin" aria-hidden="true" />
            Loading provider settings…
          </p>
        ) : (
          <div className="providers-grid">
            <section className="providers-card" aria-labelledby="add-key-title">
              <h2 id="add-key-title">Add a provider key</h2>
              <form className="coven-form-fields providers-form" onSubmit={save} aria-busy={busy === "save"}>
                <label htmlFor="provider">
                  Provider <span>Required</span>
                  <select
                    id="provider"
                    value={provider}
                    onChange={(event) => {
                      setProvider(event.target.value);
                      setBaseUrl("");
                    }}
                    disabled={busy !== null}
                  >
                    {(status?.presets ?? []).map((item) => (
                      <option key={item.slug} value={item.slug}>
                        {item.label}
                      </option>
                    ))}
                  </select>
                </label>
                <label htmlFor="api-key">
                  API key <span>Required</span>
                  <input
                    id="api-key"
                    type="password"
                    autoComplete="off"
                    spellCheck={false}
                    placeholder="sk-…"
                    value={apiKey}
                    onChange={(event) => setApiKey(event.target.value)}
                    disabled={busy !== null}
                  />
                </label>
                <label htmlFor="key-label">
                  Label <span>Optional</span>
                  <input
                    id="key-label"
                    placeholder={preset?.label ?? "Personal key"}
                    value={label}
                    onChange={(event) => setLabel(event.target.value)}
                    maxLength={120}
                    disabled={busy !== null}
                  />
                </label>
                <label htmlFor="base-url">
                  Base URL{" "}
                  <span>{preset?.requires_base_url ? "Required" : "Optional"}</span>
                  <input
                    id="base-url"
                    placeholder={preset?.base_url || "https://api.example.com/v1"}
                    value={baseUrl}
                    onChange={(event) => setBaseUrl(event.target.value)}
                    disabled={busy !== null}
                    required={preset?.requires_base_url}
                  />
                </label>
                <label htmlFor="project-scope">
                  Applies to <span>Optional</span>
                  <select
                    id="project-scope"
                    value={projectId}
                    onChange={(event) => setProjectId(event.target.value)}
                    disabled={busy !== null}
                  >
                    <option value="">Every project on my account</option>
                    {projects.map((project) => (
                      <option key={project.id} value={project.id}>
                        Only “{project.name}”
                      </option>
                    ))}
                  </select>
                </label>
                <div className="providers-models">
                  <label htmlFor="planning-model">
                    Planning model <span>Optional</span>
                    <input
                      id="planning-model"
                      placeholder={preset?.default_model || "provider default"}
                      value={planningModel}
                      onChange={(event) => setPlanningModel(event.target.value)}
                      disabled={busy !== null}
                    />
                  </label>
                  <label htmlFor="analysis-model">
                    Analysis model <span>Optional</span>
                    <input
                      id="analysis-model"
                      placeholder={preset?.default_model || "provider default"}
                      value={analysisModel}
                      onChange={(event) => setAnalysisModel(event.target.value)}
                      disabled={busy !== null}
                    />
                  </label>
                </div>
                <button className="coven-button" type="submit" disabled={busy !== null}>
                  {busy === "save" ? (
                    <LoaderCircle size={17} className="coven-spin" aria-hidden="true" />
                  ) : (
                    <KeyRound size={17} aria-hidden="true" />
                  )}
                  {busy === "save" ? "Saving key…" : "Save provider key"}
                </button>
              </form>
            </section>

            <section className="providers-card" aria-labelledby="active-provider-title">
              <h2 id="active-provider-title">Active provider</h2>
              <dl className="providers-active">
                <div>
                  <dt>Source</dt>
                  <dd>
                    <span className={`providers-badge providers-badge-${status?.active_source ?? "server"}`}>
                      {status?.active_source === "project"
                        ? "Project key"
                        : status?.active_source === "user"
                          ? "Your key"
                          : "Server default"}
                    </span>
                  </dd>
                </div>
                <div>
                  <dt>Provider</dt>
                  <dd>{status?.active_provider ?? "—"}</dd>
                </div>
              </dl>
              {status && (
                <ul className="providers-models-list">
                  {Object.entries(TASK_LABELS).map(([task, taskLabel]) => (
                    <li key={task}>
                      <span>{taskLabel}</span>
                      <code>{status.active_models[task] ?? "default"}</code>
                    </li>
                  ))}
                </ul>
              )}
              {status && !status.server_fallback_allowed && (
                <p className="providers-note">
                  Server fallback is disabled: work stops until you add a key.
                </p>
              )}

              <h3>Saved keys</h3>
              {credentials.length ? (
                <ul className="providers-key-list">
                  {credentials.map((credential) => {
                    const project = projects.find((item) => item.id === credential.project_id);
                    return (
                      <li key={credential.id} className="providers-key">
                        <div className="providers-key-heading">
                          <strong>{credential.label || credential.provider}</strong>
                          <span className="providers-badge">
                            {project ? project.name : "Account"}
                          </span>
                        </div>
                        <p>
                          {credential.provider} · {credential.key_hint}
                          {credential.last_test_status && (
                            <>
                              {" · "}
                              <span
                                className={
                                  credential.last_test_status === "ok"
                                    ? "coven-success-text"
                                    : "providers-error-text"
                                }
                              >
                                {credential.last_test_status === "ok" ? "verified" : "failed"}
                              </span>
                            </>
                          )}
                        </p>
                        <div className="providers-key-actions">
                          <button
                            type="button"
                            className="providers-secondary"
                            onClick={() => void testKey(credential)}
                            disabled={busy !== null}
                            aria-busy={busy === `test:${credential.id}`}
                          >
                            <Zap size={15} aria-hidden="true" />
                            {busy === `test:${credential.id}` ? "Testing…" : "Test"}
                          </button>
                          <button
                            type="button"
                            className="providers-secondary providers-danger"
                            onClick={() => void removeKey(credential)}
                            disabled={busy !== null}
                            aria-busy={busy === `delete:${credential.id}`}
                          >
                            <Trash2 size={15} aria-hidden="true" />
                            Delete
                          </button>
                        </div>
                      </li>
                    );
                  })}
                </ul>
              ) : (
                <p className="providers-note">
                  No personal keys yet. Reforge keeps using the server provider, and
                  you can add your own at any time.
                </p>
              )}
            </section>
          </div>
        )}
      </main>
    </div>
  );
}
