"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useMemo, useState } from "react";

import {
  api,
  ApiError,
  type Approval,
  type BlueprintVersion,
  type Build,
  type Candidate,
  type Project,
} from "@/lib/api";
import type { Blueprint } from "@/lib/generated/blueprint";
import { StatusPill } from "@/components/status-pill";

const DEFAULT_IDEA =
  "Build a messaging application with authentication, direct messages and file sharing";

type Loaded = {
  project: Project;
  versions: BlueprintVersion[];
  candidates: Candidate[];
  approvals: Approval[];
  builds: Build[];
};

export function PlanningWorkspace({ projectId }: { projectId: string }) {
  const router = useRouter();
  const [data, setData] = useState<Loaded | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [idea, setIdea] = useState(DEFAULT_IDEA);
  const [ideaInitialized, setIdeaInitialized] = useState(false);
  const [showJsonEditor, setShowJsonEditor] = useState(false);
  const [editor, setEditor] = useState<string | null>(null);
  const [comment, setComment] = useState("");

  const load = useCallback(async () => {
    try {
      const project = await api.getProject(projectId);
      const [versions, candidates, approvals, builds] = await Promise.all([
        api.listBlueprints(projectId),
        api.listCandidates(projectId),
        api.listApprovals(projectId),
        api.listBuilds(projectId),
      ]);
      setData({ project, versions, candidates, approvals, builds });
      if (!ideaInitialized && project.description.trim().length > 0) {
        setIdea(project.description);
        setIdeaInitialized(true);
      }
      setError(null);
    } catch (caught) {
      if (caught instanceof ApiError && caught.status === 401) {
        router.replace("/login");
        return;
      }
      setError(caught instanceof ApiError ? caught.message : "Could not load the project");
    }
  }, [projectId, router, ideaInitialized]);

  useEffect(() => {
    void load();
  }, [load]);

  const current = useMemo<BlueprintVersion | null>(() => {
    if (!data || data.versions.length === 0) return null;
    return (
      data.versions.find((version) => version.id === data.project.current_blueprint_version_id) ??
      data.versions[data.versions.length - 1]
    );
  }, [data]);

  useEffect(() => {
    if (current && editor === null) {
      setEditor(JSON.stringify(current.document, null, 2));
    }
  }, [current, editor]);

  const document = current?.document;
  const modules = document?.modules ?? [];
  const requirements = document?.requirements ?? [];
  const edges = document?.module_dependencies ?? [];

  const approval = useMemo(() => {
    if (!data || !current) return null;
    return (
      data.approvals.find(
        (row) =>
          row.approval_type === "blueprint" &&
          row.subject_blueprint_version_id === current.id &&
          row.status === "granted",
      ) ?? null
    );
  }, [data, current]);

  const pendingBuild = data?.builds.find((build) =>
    ["pending", "running", "paused"].includes(build.status),
  );
  const latestBuild = pendingBuild ?? data?.builds[0] ?? null;

  async function act(label: string, action: () => Promise<unknown>) {
    setBusy(label);
    setError(null);
    setNotice(null);
    try {
      await action();
      await load();
    } catch (caught) {
      if (caught instanceof ApiError) {
        const details =
          caught.details && typeof caught.details === "object"
            ? JSON.stringify(caught.details, null, 2)
            : "";
        setError(`${caught.message}${details ? `\n${details}` : ""}`);
      } else {
        setError("The request failed");
      }
    } finally {
      setBusy(null);
    }
  }

  const generate = () =>
    act("plan", async () => {
      const result = await api.startPlanning(projectId, idea);
      setEditor(null);
      setNotice(
        `Blueprint version ${result.version ?? "?"} created with ${result.modules.length} modules.`,
      );
    });

  const saveEdits = () =>
    act("save", async () => {
      if (!current || editor === null) return;
      let parsed: Blueprint;
      try {
        parsed = JSON.parse(editor) as Blueprint;
      } catch {
        throw new ApiError(422, "invalid_json", "The blueprint editor does not contain valid JSON");
      }
      const version = await api.editBlueprint(current.id, parsed);
      setEditor(null);
      setNotice(
        `Saved version ${version.version}${version.is_material ? " (material change: needs new approval)" : ""}.`,
      );
    });

  const decide = (decision: "granted" | "rejected") =>
    act("decide", async () => {
      if (!current) return;
      await api.approveBlueprint(current.id, decision, comment || undefined);
      setComment("");
      setNotice(decision === "granted" ? "Blueprint approved." : "Blueprint rejected.");
    });

  const discover = () =>
    act("discovery", async () => {
      if (!current) return;
      const result = await api.discover(current.id);
      setNotice(
        `Diagnostics complete for ${Object.keys(result.modules).length} modules. Compare candidates below.`,
      );
    });

  const startBuild = () =>
    act("build", async () => {
      const build = await api.createBuild(projectId, true);
      router.push(`/projects/${projectId}/build?build=${build.id}`);
    });

  const decideApproval = (approvalId: string, decision: "granted" | "rejected") =>
    act(`approval-${approvalId}`, async () => {
      await api.decideApproval(approvalId, decision, comment || undefined);
      setComment("");
      setNotice(`Approval ${decision}.`);
    });

  if (!data) {
    return error ? (
      <p className="rounded-xl border border-rose-800 bg-rose-950/40 px-4 py-3 text-sm text-rose-200">
        {error}
      </p>
    ) : (
      <p className="text-sm text-slate-400">Loading project…</p>
    );
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <Link href="/" className="text-xs uppercase tracking-wide text-slate-500 hover:text-slate-300">
            ← Projects
          </Link>
          <h1 className="mt-2 text-2xl font-semibold">{data.project.name}</h1>
          <p className="mt-1 max-w-2xl text-sm text-slate-400">
            {data.project.description || "No description provided."}
          </p>
        </div>
        <div className="flex items-center gap-3">
          <StatusPill value={data.project.status} />
          {current && <span className="chip">v{current.version}</span>}
        </div>
      </div>

      {error && (
        <pre className="whitespace-pre-wrap rounded-xl border border-rose-800 bg-rose-950/40 px-4 py-3 text-xs text-rose-200">
          {error}
        </pre>
      )}
      {notice && (
        <p className="rounded-xl border border-emerald-800 bg-emerald-950/30 px-4 py-3 text-sm text-emerald-200">
          {notice}
        </p>
      )}

      <section className="card space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h2 className="text-lg font-semibold">Planning Mode</h2>
          <span className="text-[11px] uppercase tracking-wide text-slate-500">
            research only — nothing is cloned or executed
          </span>
        </div>
        <div>
          <label className="label" htmlFor="idea">
            Product idea
          </label>
          <textarea
            id="idea"
            className="input min-h-[92px]"
            value={idea}
            onChange={(event) => setIdea(event.target.value)}
          />
        </div>
        <div className="flex flex-wrap gap-3">
          <button
            className="btn-primary"
            type="button"
            onClick={() => void generate()}
            disabled={busy !== null || idea.trim().length < 3}
          >
            {busy === "plan" ? "Planning…" : current ? "Generate new version" : "Generate blueprint"}
          </button>
          {data.project.current_blueprint_version_id && (
            <span className="self-center text-xs text-slate-500">
              {requirements.length} requirements · {modules.length} modules
            </span>
          )}
        </div>
      </section>

      {current && document && (
        <>
          <section className="card border-indigo-500/30 bg-indigo-950/20 space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 className="text-lg font-semibold text-indigo-100">
                What Reforge gathered from your idea
              </h2>
              <span className="chip">Blueprint v{current.version}</span>
            </div>
            <p className="text-sm text-slate-300">
              {document.project?.description || data.project.description || idea}
            </p>
            <div className="grid gap-3 pt-1 sm:grid-cols-2 lg:grid-cols-4 text-xs">
              <div className="rounded-lg border border-slate-800 bg-slate-950/60 p-3">
                <p className="text-slate-500 uppercase tracking-wide">Platforms</p>
                <p className="mt-1 font-semibold text-slate-100">
                  {(document.project?.targets ?? ["web"]).join(", ")}
                </p>
              </div>
              <div className="rounded-lg border border-slate-800 bg-slate-950/60 p-3">
                <p className="text-slate-500 uppercase tracking-wide">Scope</p>
                <p className="mt-1 font-semibold text-slate-100">
                  {requirements.length} requirements · {modules.length} modules
                </p>
              </div>
              <div className="rounded-lg border border-slate-800 bg-slate-950/60 p-3">
                <p className="text-slate-500 uppercase tracking-wide">Target Chassis</p>
                <p className="mt-1 font-semibold text-slate-100">
                  {String(document.target_chassis?.framework ?? "nextjs")} /{" "}
                  {String(document.target_chassis?.orm ?? "drizzle")}
                </p>
              </div>
              <div className="rounded-lg border border-slate-800 bg-slate-950/60 p-3">
                <p className="text-slate-500 uppercase tracking-wide">License &amp; Approval</p>
                <p className="mt-1 font-semibold text-slate-100">
                  {String(document.target_license ?? "PROPRIETARY")} ·{" "}
                  {approval ? "Approved" : "Needs approval"}
                </p>
              </div>
            </div>
          </section>

          <div className="grid gap-6 lg:grid-cols-[2fr_1fr]">
            <section className="card space-y-4">
              <h2 className="text-lg font-semibold">Requirements</h2>
              {requirements.length === 0 ? (
                <p className="text-sm text-slate-400">No requirements recorded.</p>
              ) : (
                <ul className="space-y-3">
                  {requirements.map((requirement) => (
                    <li key={requirement.id} className="rounded-lg border border-slate-800 p-3">
                      <div className="flex items-center gap-2 text-[11px] uppercase tracking-wide text-slate-500">
                        <span>{requirement.type ?? "functional"}</span>
                        <span>·</span>
                        <span>{requirement.priority ?? "should"}</span>
                        <span className="ml-auto">
                          {Math.round((requirement.confidence ?? 0) * 100)}%
                        </span>
                      </div>
                      <p className="mt-1 text-sm text-slate-100">{requirement.statement}</p>
                      {(requirement.acceptance_criteria ?? []).length > 0 && (
                        <ul className="mt-2 space-y-1 text-xs text-slate-400">
                          {(requirement.acceptance_criteria ?? []).map((criterion) => (
                            <li key={criterion.id}>✓ {criterion.statement}</li>
                          ))}
                        </ul>
                      )}
                    </li>
                  ))}
                </ul>
              )}
            </section>

            <section className="card space-y-4">
              <h2 className="text-lg font-semibold">Decisions</h2>
              <dl className="space-y-2 text-sm">
                <div className="flex justify-between gap-3">
                  <dt className="text-slate-400">Stack</dt>
                  <dd className="text-right">
                    {String(document.architecture?.stack?.language ?? "typescript")} ·{" "}
                    {String(document.architecture?.stack?.runtime ?? "node")}
                  </dd>
                </div>
                <div className="flex justify-between gap-3">
                  <dt className="text-slate-400">Target license</dt>
                  <dd className="text-right font-mono text-xs">
                    {String(document.target_license ?? data.project.target_license ?? "PROPRIETARY")}
                  </dd>
                </div>
                <div className="flex justify-between gap-3">
                  <dt className="text-slate-400">Target chassis</dt>
                  <dd className="text-right text-xs">
                    {String(document.target_chassis?.framework ?? "nextjs")} ·{" "}
                    {String(document.target_chassis?.orm ?? "drizzle")} ·{" "}
                    {String(document.target_chassis?.styling ?? "tailwind")}
                  </dd>
                </div>
                <div className="flex justify-between gap-3">
                  <dt className="text-slate-400">Integration</dt>
                  <dd className="text-right">
                    {String(document.architecture?.integration_strategy ?? "composition_spectrum")}
                  </dd>
                </div>
                <div className="flex justify-between gap-3">
                  <dt className="text-slate-400">Risks</dt>
                  <dd className="text-right">{(document.risks ?? []).length}</dd>
                </div>
                <div className="flex justify-between gap-3">
                  <dt className="text-slate-400">Open questions</dt>
                  <dd className="text-right">{(document.open_questions ?? []).length}</dd>
                </div>
              </dl>
              {(document.open_questions ?? []).length > 0 && (
                <ul className="space-y-1.5 border-t border-slate-800 pt-3 text-xs text-slate-400">
                  {(document.open_questions ?? []).map((item) => (
                    <li key={item.id}>
                      <span className="font-semibold text-indigo-300">?</span> {item.question}
                    </li>
                  ))}
                </ul>
              )}
              {(document.risks ?? []).length > 0 && (
                <ul className="space-y-2 border-t border-slate-800 pt-3 text-xs text-slate-400">
                  {(document.risks ?? []).map((risk) => (
                    <li key={risk.id}>
                      <span className="font-semibold text-slate-200">{risk.severity}</span> —{" "}
                      {risk.description}
                    </li>
                  ))}
                </ul>
              )}
            </section>
          </div>

          <section className="card space-y-5">
            <div className="flex items-center justify-between">
              <h2 className="text-lg font-semibold">Module graph</h2>
              <span className="text-xs text-slate-500">{edges.length} dependencies</span>
            </div>
            <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
              {modules.map((module) => (
                <div key={module.id} className="rounded-xl border border-slate-800 bg-slate-950/60 p-4">
                  <div className="flex items-center justify-between gap-2">
                    <h3 className="text-sm font-semibold">{module.name}</h3>
                    <div className="flex items-center gap-1.5">
                      <span className="chip">{module.composition_strategy ?? "extract"}</span>
                      <span className="chip">{module.id}</span>
                    </div>
                  </div>
                  <p className="mt-1 text-xs text-slate-400">{module.purpose}</p>
                  <div className="mt-3 space-y-1 text-[11px] text-slate-400">
                    {(module.provides ?? []).length > 0 && (
                      <p>
                        <span className="text-slate-500">provides </span>
                        {(module.provides ?? []).map((item) => (
                          <span key={item} className="chip mr-1">
                            {item}
                          </span>
                        ))}
                      </p>
                    )}
                    {(module.requires ?? []).length > 0 && (
                      <p>
                        <span className="text-slate-500">requires </span>
                        {(module.requires ?? []).map((item) => (
                          <span key={item} className="chip mr-1">
                            {item}
                          </span>
                        ))}
                      </p>
                    )}
                  </div>
                </div>
              ))}
            </div>
            {edges.length > 0 && (
              <ul className="flex flex-wrap gap-2 text-[11px] text-slate-400">
                {edges.map((edge) => (
                  <li
                    key={`${edge.source_module_id}-${edge.target_module_id}`}
                    className="rounded-md border border-slate-800 px-2 py-1"
                  >
                    {edge.source_module_id} → {edge.target_module_id}
                  </li>
                ))}
              </ul>
            )}
          </section>

          <section className="card space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <h2 className="text-lg font-semibold">Advanced blueprint JSON editor</h2>
                <p className="text-xs text-slate-500">
                  Optional: edit the raw blueprint JSON directly. Material changes create a new version requiring fresh approval.
                </p>
              </div>
              <div className="flex gap-2">
                <button
                  className="btn-secondary"
                  type="button"
                  onClick={() => setShowJsonEditor((prev) => !prev)}
                >
                  {showJsonEditor ? "Hide JSON editor" : "Edit JSON"}
                </button>
                {showJsonEditor && (
                  <>
                    <button
                      className="btn-secondary"
                      type="button"
                      onClick={() => setEditor(JSON.stringify(document, null, 2))}
                      disabled={busy !== null}
                    >
                      Reset
                    </button>
                    <button
                      className="btn-primary"
                      type="button"
                      onClick={() => void saveEdits()}
                      disabled={busy !== null || editor === null}
                    >
                      {busy === "save" ? "Saving…" : "Save as new version"}
                    </button>
                  </>
                )}
              </div>
            </div>
            {showJsonEditor && (
              <textarea
                className="input min-h-[260px] font-mono text-xs"
                spellCheck={false}
                value={editor ?? ""}
                onChange={(event) => setEditor(event.target.value)}
              />
            )}
            {current.change_summary?.changed_sections &&
              current.change_summary.changed_sections.length > 0 && (
                <p className="text-[11px] text-slate-500">
                  v{current.version} changed: {current.change_summary.changed_sections.join(", ")}
                </p>
              )}
          </section>

          <section className="card space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <h2 className="text-lg font-semibold">Approval</h2>
                <p className="text-xs text-slate-500">
                  Build Mode extracts and integrates third-party source; it never starts without a
                  granted approval bound to this exact version.
                </p>
              </div>
              <StatusPill value={approval ? "granted" : "pending"} />
            </div>
            <input
              className="input"
              placeholder="Optional decision comment"
              value={comment}
              onChange={(event) => setComment(event.target.value)}
            />
            <div className="flex flex-wrap gap-3">
              <button
                className="btn-primary"
                type="button"
                onClick={() => void decide("granted")}
                disabled={busy !== null || approval !== null}
              >
                {busy === "decide" ? "Recording…" : approval ? "Approved" : "Approve blueprint"}
              </button>
              <button
                className="btn-danger"
                type="button"
                onClick={() => void decide("rejected")}
                disabled={busy !== null || approval !== null}
              >
                Reject
              </button>
            </div>
            {data.approvals.length > 0 && (
              <ul className="divide-y divide-slate-800 text-xs text-slate-400">
                {data.approvals.map((row) => (
                  <li key={row.id} className="flex flex-wrap items-center gap-2 py-2">
                    <StatusPill value={row.status} />
                    <span>{row.approval_type}</span>
                    <span className="text-slate-600">
                      {new Date(row.requested_at).toLocaleString()}
                    </span>
                    {row.decision_comment && <span className="text-slate-500">— {row.decision_comment}</span>}
                    {row.status === "pending" && row.approval_type !== "blueprint" && (
                      <span className="ml-auto flex gap-2">
                        <button
                          className="btn-secondary px-2 py-1 text-[11px]"
                          type="button"
                          onClick={() => void decideApproval(row.id, "granted")}
                          disabled={busy !== null}
                        >
                          Grant
                        </button>
                        <button
                          className="btn-danger px-2 py-1 text-[11px]"
                          type="button"
                          onClick={() => void decideApproval(row.id, "rejected")}
                          disabled={busy !== null}
                        >
                          Reject
                        </button>
                      </span>
                    )}
                  </li>
                ))}
              </ul>
            )}
          </section>

          <section className="card space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <h2 className="text-lg font-semibold">Candidate discovery</h2>
                <p className="text-xs text-slate-500">
                  Every module is searched from several perspectives; only the existing knowledge
                  base is consulted before GitHub.
                </p>
              </div>
              <button
                className="btn-secondary"
                type="button"
                onClick={() => void discover()}
                disabled={busy !== null}
              >
                {busy === "discovery" ? "Searching…" : "Run discovery"}
              </button>
            </div>
            {data.candidates.length === 0 ? (
              <p className="text-sm text-slate-400">No candidates evaluated yet.</p>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead className="text-[11px] uppercase tracking-wide text-slate-500">
                    <tr>
                      <th className="pb-2 pr-3">Module</th>
                      <th className="pb-2 pr-3">Repository</th>
                      <th className="pb-2 pr-3">License</th>
                      <th className="pb-2 pr-3">Rank</th>
                      <th className="pb-2 pr-3">Score</th>
                      <th className="pb-2 pr-3">Chassis</th>
                      <th className="pb-2 pr-3">Decision</th>
                      <th className="pb-2">Evidence</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-800 text-slate-300">
                    {data.candidates.map((candidate) => (
                      <tr key={candidate.id}>
                        <td className="py-2 pr-3">{candidate.module_id}</td>
                        <td className="py-2 pr-3">
                          <a
                            className="text-indigo-300 hover:text-indigo-200"
                            href={candidate.repository.canonical_url}
                            target="_blank"
                            rel="noreferrer"
                          >
                            {candidate.repository.owner}/{candidate.repository.name}
                          </a>
                        </td>
                        <td className="py-2 pr-3">{candidate.repository.license_spdx ?? "unknown"}</td>
                        <td className="py-2 pr-3">#{candidate.rank}</td>
                        <td className="py-2 pr-3">{Number(candidate.scores.total ?? 0).toFixed(2)}</td>
                        <td className="py-2 pr-3">
                          {Number(candidate.chassis_alignment ?? candidate.scores.chassis_alignment ?? 0).toFixed(2)}
                        </td>
                        <td className="py-2 pr-3">{candidate.decision}</td>
                        <td className="py-2 text-slate-500">
                          {String(
                            (candidate.evidence.matched_terms as unknown[] | undefined)?.join(", ") ??
                              candidate.decision_reason,
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>

          <section className="card flex flex-wrap items-center justify-between gap-4">
            <div>
              <h2 className="text-lg font-semibold">Build Mode</h2>
              <p className="text-xs text-slate-500">
                {approval
                  ? "The current version is approved. Start the composed build."
                  : "Approve the current blueprint version to unlock Build Mode."}
              </p>
              {latestBuild && (
                <p className="mt-2 flex items-center gap-2 text-xs text-slate-400">
                  Latest build <StatusPill value={latestBuild.status} />
                  {latestBuild.current_stage && <span>at {latestBuild.current_stage}</span>}
                </p>
              )}
            </div>
            <div className="flex flex-wrap gap-3">
              <Link href={`/projects/${projectId}/build`} className="btn-secondary">
                Build timeline
              </Link>
              {approval && !pendingBuild && (
                <button
                  className="btn-primary"
                  type="button"
                  onClick={() => void startBuild()}
                  disabled={busy !== null}
                >
                  {busy === "build" ? "Starting…" : "Start build"}
                </button>
              )}
              {pendingBuild && (
                <Link href={`/projects/${projectId}/build`} className="btn-primary">
                  Open running build
                </Link>
              )}
            </div>
          </section>
        </>
      )}
    </div>
  );
}
