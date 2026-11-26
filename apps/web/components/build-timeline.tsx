"use client";

import Link from "next/link";
import { useCallback, useEffect, useMemo, useState } from "react";

import {
  api,
  ApiError,
  type Artifact,
  type Build,
  type BuildManifest,
  type EventRow,
} from "@/lib/api";
import { StatusPill } from "@/components/status-pill";

const STAGES: { key: string; label: string }[] = [
  { key: "blueprint_validation", label: "Blueprint validation" },
  { key: "candidate_discovery", label: "Candidate discovery" },
  { key: "repository_acquisition", label: "Repository acquisition" },
  { key: "repository_analysis", label: "Repository analysis" },
  { key: "candidate_selection", label: "Candidate selection" },
  { key: "extraction_planning", label: "Extraction planning" },
  { key: "source_extraction", label: "Source extraction" },
  { key: "contract_generation", label: "Contract generation" },
  { key: "compatibility_adaptation", label: "Compatibility adaptation" },
  { key: "dependency_resolution", label: "Dependency resolution" },
  { key: "module_integration", label: "Module integration" },
  { key: "unit_validation", label: "Unit validation" },
  { key: "integration_validation", label: "Integration validation" },
  { key: "security_validation", label: "Security validation" },
  { key: "end_to_end_validation", label: "End-to-end validation" },
  { key: "artifact_packaging", label: "Artifact packaging" },
];

const EVENT_TYPES = [
  "build.started",
  "build.stage_started",
  "build.stage_completed",
  "build.paused",
  "build.resumed",
  "build.cancelled",
  "build.completed",
  "build.failed",
  "test.started",
  "test.passed",
  "test.failed",
  "approval.requested",
  "approval.granted",
  "approval.rejected",
  "artifact.created",
];

const ACTIVE = ["pending", "running"];

function stageTone(status: string | undefined): string {
  if (status === "completed") return "bg-emerald-400";
  if (status === "running") return "animate-pulse bg-violet-400";
  if (status === "failed") return "bg-rose-500";
  return "bg-slate-700";
}

export function BuildTimeline({ projectId }: { projectId: string }) {
  const [builds, setBuilds] = useState<Build[]>([]);
  const [build, setBuild] = useState<Build | null>(null);
  const [artifacts, setArtifacts] = useState<Artifact[]>([]);
  const [manifest, setManifest] = useState<BuildManifest | null>(null);
  const [events, setEvents] = useState<EventRow[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [loaded, setLoaded] = useState(false);

  const refresh = useCallback(async () => {
    const list = await api.listBuilds(projectId);
    setBuilds(list);
    const active =
      list.find((row) => ["pending", "running", "paused"].includes(row.status)) ?? list[0] ?? null;
    setBuild(active);
    if (active) {
      setArtifacts(await api.listBuildArtifacts(active.id));
    } else {
      setArtifacts([]);
    }
    setError(null);
    setLoaded(true);
  }, [projectId]);

  const fail = useCallback((caught: unknown) => {
    setError(caught instanceof ApiError ? caught.message : "Could not load build state");
  }, []);

  useEffect(() => {
    refresh().catch(fail);
  }, [refresh, fail]);

  useEffect(() => {
    api
      .replayEvents(projectId)
      .then((rows) => setEvents(rows.slice(-60)))
      .catch(() => setEvents([]));
  }, [projectId]);

  const status = build?.status;

  useEffect(() => {
    if (!status || !ACTIVE.includes(status)) return;
    const timer = setInterval(() => {
      refresh().catch(fail);
    }, 2500);
    return () => clearInterval(timer);
  }, [status, refresh, fail]);

  useEffect(() => {
    const source = new EventSource(`/api/projects/${projectId}/events`);
    const onEvent = (event: Event) => {
      const message = event as MessageEvent<string>;
      try {
        const parsed = JSON.parse(message.data) as EventRow;
        setEvents((previous) => {
          if (previous.some((row) => row.id === parsed.id)) {
            return previous;
          }
          return [...previous.slice(-99), parsed];
        });
      } catch {
        // ignore malformed frames; polling still reconciles the view
      }
      refresh().catch(fail);
    };
    for (const type of EVENT_TYPES) {
      source.addEventListener(type, onEvent);
    }
    return () => source.close();
  }, [projectId, refresh, fail]);

  const manifestArtifact = useMemo(
    () => artifacts.find((artifact) => artifact.kind === "build-manifest") ?? null,
    [artifacts],
  );

  useEffect(() => {
    if (!manifestArtifact) {
      setManifest(null);
      return;
    }
    api
      .artifactJson<BuildManifest>(manifestArtifact.id)
      .then(setManifest)
      .catch(() => setManifest(null));
  }, [manifestArtifact]);

  async function control(label: string, action: () => Promise<Build>) {
    setBusy(label);
    setError(null);
    try {
      await action();
      await refresh();
    } catch (caught) {
      fail(caught);
    } finally {
      setBusy(null);
    }
  }

  if (!loaded) {
    return <p className="text-sm text-slate-400">Loading build state…</p>;
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <Link
            href={`/projects/${projectId}`}
            className="text-xs uppercase tracking-wide text-slate-500 hover:text-slate-300"
          >
            ← Planning workspace
          </Link>
          <h1 className="mt-2 text-2xl font-semibold">Build timeline</h1>
          <p className="mt-1 text-sm text-slate-400">
            Sixteen durable stages, each with its own artifact, retries and validation report.
          </p>
        </div>
        <div className="flex items-center gap-3">
          {build && <StatusPill value={build.status} />}
          {build && <span className="chip">{build.id.slice(-8)}</span>}
        </div>
      </div>

      {error && (
        <p className="rounded-xl border border-rose-800 bg-rose-950/40 px-4 py-3 text-sm text-rose-200">
          {error}
        </p>
      )}

      {!build ? (
        <div className="card text-sm text-slate-400">
          No build exists yet. Approve a blueprint in the planning workspace, then start a build.
        </div>
      ) : (
        <>
          <section className="card flex flex-wrap items-center justify-between gap-4">
            <div className="text-sm text-slate-300">
              <p>
                {build.current_stage ? (
                  <>
                    Current stage <span className="font-semibold">{build.current_stage}</span>
                  </>
                ) : (
                  "No stage running"
                )}
              </p>
              <p className="mt-1 text-xs text-slate-500">
                {build.started_at ? `Started ${new Date(build.started_at).toLocaleString()}` : "Not started"}
                {build.completed_at ? ` · finished ${new Date(build.completed_at).toLocaleString()}` : ""}
                {` · repairs ${build.repair_attempts}`}
              </p>
              {build.failure_summary && (
                <p className="mt-2 whitespace-pre-wrap rounded-lg border border-amber-800 bg-amber-950/30 px-3 py-2 text-xs text-amber-200">
                  {build.failure_summary}
                </p>
              )}
            </div>
            <div className="flex flex-wrap gap-2">
              {build.status === "pending" && (
                <button
                  className="btn-secondary"
                  type="button"
                  onClick={() => void control("run", () => api.runBuild(build.id))}
                  disabled={busy !== null}
                >
                  Run inline
                </button>
              )}
              {build.status === "running" && (
                <button
                  className="btn-secondary"
                  type="button"
                  onClick={() => void control("pause", () => api.pauseBuild(build.id))}
                  disabled={busy !== null}
                >
                  Pause
                </button>
              )}
              {build.status === "paused" && (
                <button
                  className="btn-primary"
                  type="button"
                  onClick={() => void control("resume", () => api.resumeBuild(build.id))}
                  disabled={busy !== null}
                >
                  Resume
                </button>
              )}
              {build.status === "failed" && (
                <button
                  className="btn-primary"
                  type="button"
                  onClick={() =>
                    void control("retry", () =>
                      api.retryBuild(build.id, build.current_stage ?? undefined),
                    )
                  }
                  disabled={busy !== null}
                >
                  {busy === "retry" ? "Retrying…" : "Retry failed stage"}
                </button>
              )}
              {(build.status === "running" || build.status === "pending" || build.status === "paused") && (
                <button
                  className="btn-danger"
                  type="button"
                  onClick={() => void control("cancel", () => api.cancelBuild(build.id))}
                  disabled={busy !== null}
                >
                  Cancel
                </button>
              )}
              {build.status === "completed" && (
                <>
                  <Link href={`/projects/${projectId}/explorer`} className="btn-primary">
                    Preview &amp; customize app
                  </Link>
                  <a href={api.codeDownloadUrl(build.id)} className="btn-secondary">
                    Download code (.zip)
                  </a>
                  <a href={api.executableDownloadUrl(build.id)} className="btn-secondary">
                    Download executable (.exe)
                  </a>
                </>
              )}
            </div>
          </section>

          {builds.length > 1 && (
            <div className="flex flex-wrap gap-2 text-[11px] text-slate-400">
              {builds.map((row) => (
                <button
                  key={row.id}
                  type="button"
                  className={`rounded-md border px-2 py-1 ${
                    row.id === build.id ? "border-indigo-500 text-indigo-200" : "border-slate-800"
                  }`}
                  onClick={() => setBuild(row)}
                >
                  {row.started_at ? new Date(row.started_at).toLocaleString() : row.id.slice(-8)} ·{" "}
                  {row.status}
                </button>
              ))}
            </div>
          )}

          <section className="card">
            <h2 className="text-lg font-semibold">Stages</h2>
            <ol className="mt-4 space-y-1">
              {STAGES.map((stage) => {
                const info = build.stages[stage.key];
                const canRetryStage =
                  (build.status === "failed" || build.status === "paused") &&
                  (info?.status === "failed" || info?.status === "completed");
                return (
                  <li
                    key={stage.key}
                    className="rounded-lg px-2 py-1.5 text-sm hover:bg-slate-800/40"
                  >
                    <div className="flex items-center gap-3">
                      <span className={`h-2 w-2 rounded-full ${stageTone(info?.status)}`} />
                      <span className="flex-1 text-slate-200">{stage.label}</span>
                      {info?.attempts && info.attempts > 1 && (
                        <span className="text-[11px] text-amber-300">attempt {info.attempts}</span>
                      )}
                      {typeof info?.duration_ms === "number" && (
                        <span className="text-[11px] text-slate-500">{info.duration_ms} ms</span>
                      )}
                      {canRetryStage && (
                        <button
                          type="button"
                          className="btn-secondary px-2 py-0.5 text-[11px]"
                          disabled={busy !== null}
                          onClick={() =>
                            void control(`retry-${stage.key}`, () =>
                              api.retryBuild(build.id, stage.key),
                            )
                          }
                        >
                          Retry from here
                        </button>
                      )}
                      <span className="w-24 text-right text-[11px] uppercase tracking-wide text-slate-500">
                        {info?.status ?? "pending"}
                      </span>
                    </div>
                    {info?.error && (
                      <p className="mt-1 pl-5 font-mono text-[11px] text-rose-300">{info.error}</p>
                    )}
                  </li>
                );
              })}
            </ol>
          </section>

          <div className="grid gap-6 lg:grid-cols-2">
            <section className="card">
              <h2 className="text-lg font-semibold">Artifacts</h2>
              {artifacts.length === 0 ? (
                <p className="mt-2 text-sm text-slate-400">No artifacts produced yet.</p>
              ) : (
                <ul className="mt-3 divide-y divide-slate-800 text-sm">
                  {artifacts.map((artifact) => (
                    <li key={artifact.id} className="flex items-center justify-between gap-3 py-2">
                      <div>
                        <p className="text-slate-200">{artifact.kind}</p>
                        <p className="text-[11px] text-slate-500">
                          {(artifact.size_bytes / 1024).toFixed(1)} KB · {artifact.content_digest.slice(0, 12)}…
                        </p>
                      </div>
                      <a className="btn-secondary px-2 py-1 text-[11px]" href={api.artifactUrl(artifact.id)}>
                        Download
                      </a>
                    </li>
                  ))}
                </ul>
              )}
              {manifest && (
                <div className="mt-4 grid grid-cols-2 gap-2 text-xs text-slate-400">
                  <span>Build passed: {manifest.validation.build_passed ? "yes" : "no"}</span>
                  <span>Unit tests: {manifest.validation.unit_tests_passed ? "yes" : "no"}</span>
                  <span>Integration: {manifest.validation.integration_tests_passed ? "yes" : "no"}</span>
                  <span>End to end: {manifest.validation.end_to_end_passed ? "yes" : "no"}</span>
                </div>
              )}
            </section>

            <section className="card">
              <h2 className="text-lg font-semibold">Live events</h2>
              {events.length === 0 ? (
                <p className="mt-2 text-sm text-slate-400">Waiting for events…</p>
              ) : (
                <ul className="mt-3 max-h-[320px] space-y-2 overflow-y-auto text-xs">
                  {events
                    .slice()
                    .reverse()
                    .map((event) => (
                      <li key={`${event.id}-${event.type}`} className="rounded-md border border-slate-800 p-2">
                        <p className="font-mono text-[11px] text-indigo-300">{event.type}</p>
                        <p className="mt-1 break-words text-slate-500">
                          {JSON.stringify(event.payload).slice(0, 220)}
                        </p>
                      </li>
                    ))}
                </ul>
              )}
            </section>
          </div>
        </>
      )}
    </div>
  );
}
