"use client";

import Link from "next/link";
import { useEffect, useMemo, useState } from "react";

import {
  api,
  ApiError,
  type Artifact,
  type Build,
  type BuildManifest,
  type PreviewChatMessage,
  type PreviewInfo,
  type ReviewReport,
} from "@/lib/api";
import { StatusPill } from "@/components/status-pill";

type TreeNode = { name: string; path: string; children: TreeNode[] };

function buildTree(paths: string[]): TreeNode[] {
  const roots: TreeNode[] = [];
  for (const path of paths) {
    const parts = path.split("/");
    let level = roots;
    let prefix = "";
    parts.forEach((part, index) => {
      prefix = prefix ? `${prefix}/${part}` : part;
      let node = level.find((candidate) => candidate.name === part);
      if (!node) {
        node = { name: part, path: prefix, children: [] };
        level.push(node);
      }
      if (index < parts.length - 1) {
        level = node.children;
      }
    });
  }
  const sort = (nodes: TreeNode[]): TreeNode[] =>
    nodes
      .map((node) => ({ ...node, children: sort(node.children) }))
      .sort((left, right) => {
        const leftFile = left.children.length === 0;
        const rightFile = right.children.length === 0;
        if (leftFile === rightFile) return left.name.localeCompare(right.name);
        return leftFile ? 1 : -1;
      });
  return sort(roots);
}

function Tree({
  nodes,
  selected,
  onSelect,
  depth = 0,
}: {
  nodes: TreeNode[];
  selected: string | null;
  onSelect: (path: string) => void;
  depth?: number;
}) {
  return (
    <ul className={depth === 0 ? "space-y-1" : "ml-3 space-y-1 border-l border-slate-800 pl-2"}>
      {nodes.map((node) =>
        node.children.length > 0 ? (
          <li key={node.path}>
            <p className="py-0.5 text-[11px] font-semibold uppercase tracking-wide text-slate-500">
              {node.name}
            </p>
            <Tree nodes={node.children} selected={selected} onSelect={onSelect} depth={depth + 1} />
          </li>
        ) : (
          <li key={node.path}>
            <button
              type="button"
              onClick={() => onSelect(node.path)}
              className={`w-full truncate rounded px-1.5 py-1 text-left font-mono text-[11px] ${
                selected === node.path ? "bg-indigo-500/20 text-indigo-200" : "text-slate-300 hover:bg-slate-800/60"
              }`}
            >
              {node.name}
            </button>
          </li>
        ),
      )}
    </ul>
  );
}

export function Explorer({ projectId }: { projectId: string }) {
  const [build, setBuild] = useState<Build | null>(null);
  const [artifacts, setArtifacts] = useState<Artifact[]>([]);
  const [manifest, setManifest] = useState<BuildManifest | null>(null);
  const [review, setReview] = useState<ReviewReport | null>(null);
  const [previewInfo, setPreviewInfo] = useState<PreviewInfo | null>(null);
  const [previewMode, setPreviewMode] = useState<"none" | "web" | "emulator">("web");
  const [previewRev, setPreviewRev] = useState(1);
  const [emulatorDevice, setEmulatorDevice] = useState<"iphone" | "pixel">("pixel");
  const [emulatorStatus, setEmulatorStatus] = useState<string | null>(null);
  const [launchingEmulator, setLaunchingEmulator] = useState(false);
  const [chatInput, setChatInput] = useState("");
  const [chatBusy, setChatBusy] = useState(false);
  const [chatMessages, setChatMessages] = useState<PreviewChatMessage[]>([
    {
      role: "assistant",
      content:
        "Your app is live! Ask me to tweak colors, themes, titles, search bars, or layout and I will update the preview immediately.",
    },
  ]);
  const [files, setFiles] = useState<Record<string, string>>({});
  const [selected, setSelected] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loaded, setLoaded] = useState(false);

  useEffect(() => {
    async function load() {
      try {
        const builds = await api.listBuilds(projectId);
        const target =
          builds.find((row) => row.status === "completed") ?? builds[0] ?? null;
        setBuild(target);
        if (!target) {
          setLoaded(true);
          return;
        }
        const list = await api.listBuildArtifacts(target.id);
        setArtifacts(list);
        const manifestArtifact = list.find((artifact) => artifact.kind === "build-manifest");
        if (manifestArtifact) {
          setManifest(await api.artifactJson<BuildManifest>(manifestArtifact.id));
        }
        const reviewArtifact = list.find((artifact) => artifact.kind === "review-report");
        if (reviewArtifact) {
          setReview(await api.artifactJson<ReviewReport>(reviewArtifact.id));
        }
        if (target.status === "completed") {
          api
            .previewInfo(target.id)
            .then(setPreviewInfo)
            .catch(() => setPreviewInfo(null));
        }
        const listing = list.find((artifact) => artifact.kind === "source-listing");
        if (listing) {
          const payload = await api.artifactJson<{ files: Record<string, string> }>(listing.id);
          setFiles(payload.files ?? {});
          const first = Object.keys(payload.files ?? {}).sort()[0] ?? null;
          setSelected(first);
        }
      } catch (caught) {
        if (caught instanceof ApiError && caught.status === 401) {
          window.location.href = "/login";
          return;
        }
        setError(caught instanceof ApiError ? caught.message : "Could not load the export");
      } finally {
        setLoaded(true);
      }
    }
    void load();
  }, [projectId]);

  const tree = useMemo(() => buildTree(Object.keys(files)), [files]);
  const archive = artifacts.find((artifact) => artifact.kind === "application-archive") ?? null;
  const manifestArtifact = artifacts.find((artifact) => artifact.kind === "build-manifest") ?? null;
  const notices = artifacts.find((artifact) => artifact.kind === "build-manifest");
  const file = selected ? files[selected] ?? "" : "";

  async function sendPreviewEdit(promptText?: string) {
    if (!build) return;
    const message = (promptText ?? chatInput).trim();
    if (!message || chatBusy) return;
    const nextHistory: PreviewChatMessage[] = [...chatMessages, { role: "user", content: message }];
    setChatMessages(nextHistory);
    setChatInput("");
    setChatBusy(true);
    try {
      const response = await api.previewChat(build.id, message, nextHistory);
      setChatMessages((prev) => [...prev, { role: "assistant", content: response.reply }]);
      if (response.updated) {
        setPreviewRev((rev) => Math.max(rev + 1, response.revision + 1));
      }
    } catch (caught) {
      setChatMessages((prev) => [
        ...prev,
        {
          role: "assistant",
          content: caught instanceof ApiError ? `Could not apply change: ${caught.message}` : "Could not apply change.",
        },
      ]);
    } finally {
      setChatBusy(false);
    }
  }

  async function runOnEmulator() {
    if (!build) return;
    setLaunchingEmulator(true);
    setEmulatorStatus(null);
    try {
      const result = await api.launchEmulator(build.id);
      setEmulatorStatus(result.message ?? (result.launched ? "Emulator launched." : "Opened browser emulator."));
      setPreviewMode("emulator");
    } catch (caught) {
      setEmulatorStatus(caught instanceof ApiError ? caught.message : "Could not launch emulator");
      setPreviewMode("emulator");
    } finally {
      setLaunchingEmulator(false);
    }
  }

  if (!loaded) {
    return <p className="text-sm text-slate-400">Loading export…</p>;
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <Link
            href={`/projects/${projectId}/build`}
            className="text-xs uppercase tracking-wide text-slate-500 hover:text-slate-300"
          >
            ← Build timeline
          </Link>
          <h1 className="mt-2 text-2xl font-semibold">Explorer &amp; export</h1>
          <p className="mt-1 text-sm text-slate-400">
            Inspect every assembled file, its origin commit and the validation reports before you
            export the application.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-3">
          {build && <StatusPill value={build.status} />}
          {build?.status === "completed" && (
            <>
              <button
                type="button"
                className="btn-primary"
                onClick={() => setPreviewMode(previewMode === "web" ? "none" : "web")}
              >
                {previewMode === "web" ? "Hide preview" : "Preview in browser"}
              </button>
              <a
                className="btn-secondary"
                href={api.previewUrl(build.id, previewRev)}
                target="_blank"
                rel="noreferrer"
              >
                Open preview tab ↗
              </a>
              <button
                type="button"
                className={previewInfo?.is_mobile ? "btn-primary" : "btn-secondary"}
                disabled={launchingEmulator}
                onClick={() => void runOnEmulator()}
              >
                {launchingEmulator
                  ? "Launching emulator…"
                  : previewInfo?.is_mobile
                    ? "Run on emulator"
                    : "Mobile emulator"}
              </button>
              <a className="btn-secondary" href={api.codeDownloadUrl(build.id)}>
                Download code (.zip)
              </a>
              <a className="btn-primary" href={api.executableDownloadUrl(build.id)}>
                Download executable (.exe)
              </a>
            </>
          )}
          {!build && archive && (
            <a className="btn-secondary" href={api.artifactUrl(archive.id)}>
              Export (.zip)
            </a>
          )}
          {manifestArtifact && (
            <a className="btn-secondary" href={api.artifactUrl(manifestArtifact.id)}>
              Build manifest
            </a>
          )}
        </div>
      </div>

      {build?.status === "completed" && previewMode !== "none" && (
        <section className="card space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <h2 className="text-lg font-semibold">
                {previewMode === "emulator" ? "Mobile emulator preview" : "Live app preview & editor"}
              </h2>
              {emulatorStatus && <p className="text-xs text-indigo-300">{emulatorStatus}</p>}
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <button
                type="button"
                className={`btn-secondary px-2.5 py-1 text-xs ${previewMode === "web" ? "border-indigo-500 text-indigo-200" : ""}`}
                onClick={() => setPreviewMode("web")}
              >
                Desktop Web
              </button>
              <button
                type="button"
                className={`btn-secondary px-2.5 py-1 text-xs ${previewMode === "emulator" ? "border-indigo-500 text-indigo-200" : ""}`}
                onClick={() => setPreviewMode("emulator")}
              >
                Mobile Emulator
              </button>
              {previewMode === "emulator" && (
                <>
                  <button
                    type="button"
                    className={`btn-secondary px-2.5 py-1 text-xs ${emulatorDevice === "pixel" ? "border-indigo-500 text-indigo-200" : ""}`}
                    onClick={() => setEmulatorDevice("pixel")}
                  >
                    Pixel 8
                  </button>
                  <button
                    type="button"
                    className={`btn-secondary px-2.5 py-1 text-xs ${emulatorDevice === "iphone" ? "border-indigo-500 text-indigo-200" : ""}`}
                    onClick={() => setEmulatorDevice("iphone")}
                  >
                    iPhone 15
                  </button>
                </>
              )}
              <a
                className="btn-secondary px-2.5 py-1 text-xs"
                href={api.previewUrl(build.id, previewRev)}
                target="_blank"
                rel="noreferrer"
              >
                Full tab ↗
              </a>
              <button
                type="button"
                className="btn-secondary px-2.5 py-1 text-xs"
                onClick={() => setPreviewMode("none")}
              >
                Close
              </button>
            </div>
          </div>

          <div className="grid gap-4 xl:grid-cols-[1fr_340px]">
            <div>
              {previewMode === "emulator" ? (
                <div className="flex justify-center rounded-xl bg-slate-950/70 p-4">
                  <div
                    className="overflow-hidden rounded-[36px] border-[8px] border-slate-700 bg-slate-950 shadow-2xl"
                    style={{
                      width: emulatorDevice === "pixel" ? 412 : 393,
                      height: 680,
                    }}
                  >
                    <iframe
                      key={`emu-${previewRev}`}
                      title="Mobile emulator preview"
                      src={api.previewUrl(build.id, previewRev)}
                      className="h-full w-full border-0"
                    />
                  </div>
                </div>
              ) : (
                <div className="overflow-hidden rounded-xl border border-slate-800 bg-slate-950">
                  <iframe
                    key={`web-${previewRev}`}
                    title="Web application preview"
                    src={api.previewUrl(build.id, previewRev)}
                    className="h-[640px] w-full border-0"
                  />
                </div>
              )}
            </div>

            <aside className="flex h-[640px] flex-col rounded-xl border border-slate-800 bg-slate-950/70 p-3">
              <div className="border-b border-slate-800 pb-2">
                <h3 className="text-sm font-semibold text-slate-100">Customize with Agent</h3>
                <p className="text-[11px] text-slate-500">
                  Ask for changes here — updates apply live and are included in your code &amp; executable downloads.
                </p>
              </div>
              <div className="mt-2 flex flex-wrap gap-1.5">
                {[
                  "Switch theme to emerald green",
                  "Add a search bar",
                  "Switch to light mode",
                ].map((suggestion) => (
                  <button
                    key={suggestion}
                    type="button"
                    disabled={chatBusy}
                    onClick={() => void sendPreviewEdit(suggestion)}
                    className="rounded-full border border-slate-800 bg-slate-900 px-2.5 py-1 text-[11px] text-slate-300 hover:border-indigo-500 hover:text-indigo-200"
                  >
                    {suggestion}
                  </button>
                ))}
              </div>
              <div className="mt-3 flex-1 space-y-2 overflow-y-auto pr-1 text-xs">
                {chatMessages.map((msg, idx) => (
                  <div
                    key={`${msg.role}-${idx}`}
                    className={`rounded-lg px-3 py-2 ${
                      msg.role === "user"
                        ? "ml-6 bg-indigo-600/30 text-indigo-100 border border-indigo-500/40"
                        : "mr-4 bg-slate-900 text-slate-300 border border-slate-800"
                    }`}
                  >
                    <p className="mb-0.5 text-[10px] font-semibold uppercase tracking-wide text-slate-500">
                      {msg.role === "user" ? "You" : "Reforge Agent"}
                    </p>
                    <p className="whitespace-pre-wrap">{msg.content}</p>
                  </div>
                ))}
              </div>
              <form
                className="mt-3 flex gap-2 border-t border-slate-800 pt-2"
                onSubmit={(event) => {
                  event.preventDefault();
                  void sendPreviewEdit();
                }}
              >
                <input
                  className="input py-1.5 text-xs"
                  placeholder="Ask the agent to change the app…"
                  value={chatInput}
                  onChange={(event) => setChatInput(event.target.value)}
                  disabled={chatBusy}
                />
                <button
                  type="submit"
                  className="btn-primary px-3 py-1.5 text-xs"
                  disabled={chatBusy || !chatInput.trim()}
                >
                  {chatBusy ? "Applying…" : "Send"}
                </button>
              </form>
            </aside>
          </div>
        </section>
      )}

      {error && (
        <p className="rounded-xl border border-rose-800 bg-rose-950/40 px-4 py-3 text-sm text-rose-200">
          {error}
        </p>
      )}

      {!build || !manifest ? (
        <div className="card text-sm text-slate-400">
          Nothing to explore yet. Complete a build first.
        </div>
      ) : (
        <>
          <section className="card grid gap-4 md:grid-cols-5">
            <div>
              <p className="label">Extracted / Generated</p>
              <p className="text-lg font-semibold">
                {manifest.files.length} / {manifest.generated_files?.length ?? 0}
              </p>
            </div>
            <div>
              <p className="label">Sources</p>
              <p className="text-lg font-semibold">{manifest.sources.length}</p>
            </div>
            <div>
              <p className="label">Extracted ratio</p>
              <p className="text-lg font-semibold">
                {manifest.composition
                  ? `${Math.round(manifest.composition.extracted_to_total_ratio * 100)}%`
                  : "—"}
              </p>
            </div>
            <div>
              <p className="label">Review verdict</p>
              <p className="text-lg font-semibold">{review?.verdict ?? "—"}</p>
            </div>
            <div>
              <p className="label">Validation</p>
              <p className="text-lg font-semibold">
                {manifest.validation.build_passed ? "passed" : "not passed"}
              </p>
            </div>
          </section>

          {review && (
            <section className="card space-y-2">
              <div className="flex items-center justify-between gap-3">
                <h2 className="text-lg font-semibold">Independent review</h2>
                <StatusPill value={review.verdict} />
              </div>
              <p className="text-xs text-slate-400">
                Attribution: {review.attribution_complete ? "complete" : "incomplete"} · Architecture:{" "}
                {review.architecture_conformant ? "conformant" : "conflicts detected"} ·{" "}
                {review.findings.length} finding(s)
              </p>
              {review.findings.length > 0 && (
                <ul className="space-y-1.5 pt-2 text-xs text-slate-300">
                  {review.findings.map((finding, idx) => (
                    <li key={`${finding.category}-${idx}`} className="rounded border border-slate-800 px-2.5 py-1.5">
                      <span className="font-semibold uppercase text-amber-300">{finding.severity}</span>{" "}
                      <span className="text-slate-500">[{finding.category}]</span> {finding.message}
                    </li>
                  ))}
                </ul>
              )}
            </section>
          )}

          <div className="grid gap-6 lg:grid-cols-[260px_1fr]">
            <section className="card max-h-[560px] overflow-y-auto">
              <h2 className="mb-3 text-sm font-semibold uppercase tracking-wide text-slate-400">
                Files
              </h2>
              {tree.length === 0 ? (
                <p className="text-xs text-slate-500">No source listing artifact.</p>
              ) : (
                <Tree nodes={tree} selected={selected} onSelect={setSelected} />
              )}
            </section>
            <section className="card min-h-[300px]">
              <div className="mb-3 flex items-center justify-between">
                <h2 className="font-mono text-xs text-slate-400">{selected ?? "Select a file"}</h2>
                {selected && (
                  <button
                    className="btn-secondary px-2 py-1 text-[11px]"
                    type="button"
                    onClick={() => void navigator.clipboard?.writeText(file)}
                  >
                    Copy
                  </button>
                )}
              </div>
              <pre className="max-h-[480px] overflow-auto whitespace-pre-wrap rounded-lg bg-slate-950 p-3 font-mono text-[11px] leading-relaxed text-slate-300">
                {file || "This file is not part of the text listing."}
              </pre>
            </section>
          </div>

          <section className="card">
            <h2 className="text-lg font-semibold">Provenance</h2>
            <p className="text-xs text-slate-500">
              Every copied file keeps its origin repository, commit SHA and digests.
            </p>
            <div className="mt-4 overflow-x-auto">
              <table className="w-full text-left text-[11px]">
                <thead className="uppercase tracking-wide text-slate-500">
                  <tr>
                    <th className="pb-2 pr-3">Destination</th>
                    <th className="pb-2 pr-3">Origin</th>
                    <th className="pb-2 pr-3">License</th>
                    <th className="pb-2 pr-3">Change</th>
                    <th className="pb-2">Commit</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800 text-slate-300">
                  {manifest.files.map((row) => (
                    <tr key={`${row.repository}-${row.destination_path}`}>
                      <td className="py-2 pr-3 font-mono">{row.destination_path}</td>
                      <td className="py-2 pr-3 font-mono text-slate-500">
                        {row.repository.replace("https://example.invalid/fixtures/", "")}::
                        {row.original_path}
                      </td>
                      <td className="py-2 pr-3">{row.license_spdx ?? "unknown"}</td>
                      <td className="py-2 pr-3">
                        {row.original_digest === row.result_digest ? "unchanged copy" : "transformed"}
                      </td>
                      <td className="py-2 font-mono text-slate-500">{row.commit_sha.slice(0, 12)}…</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>

          <div className="grid gap-6 lg:grid-cols-2">
            <section className="card">
              <h2 className="text-lg font-semibold">Sources</h2>
              <ul className="mt-3 space-y-3 text-xs text-slate-300">
                {manifest.sources.map((source) => (
                  <li key={source.repository} className="rounded-lg border border-slate-800 p-3">
                    <p className="font-mono text-[11px] text-indigo-300">{source.repository}</p>
                    <p className="mt-1 text-slate-500">
                      {source.license ?? "unknown license"} · commit {source.commit_sha.slice(0, 12)}…
                    </p>
                    <p className="mt-1 text-slate-500">
                      {source.extracted_paths.length} extracted files
                    </p>
                  </li>
                ))}
              </ul>
            </section>

            <section className="card">
              <h2 className="text-lg font-semibold">Validation report</h2>
              <ul className="mt-3 space-y-2 text-xs text-slate-300">
                {Object.entries(manifest.validation.details).map(([name, outcome]) => (
                  <li key={name} className="flex items-center justify-between gap-3 border-b border-slate-800 pb-1">
                    <span className="font-mono text-[11px] text-slate-400">{name}</span>
                    <span className={outcome === "passed" ? "text-emerald-300" : "text-rose-300"}>
                      {outcome}
                    </span>
                  </li>
                ))}
              </ul>
              {notices && (
                <p className="mt-3 text-[11px] text-slate-500">
                  Third-party notices are included in the export as THIRD_PARTY_NOTICES.md.
                </p>
              )}
            </section>
          </div>
        </>
      )}
    </div>
  );
}
