"use client";

import Link from "next/link";
import { useEffect, useMemo, useState } from "react";

import { api, ApiError, type Artifact, type Build, type BuildManifest } from "@/lib/api";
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
          {archive && (
            <a className="btn-primary" href={api.artifactUrl(archive.id)}>
              Export application (.zip)
            </a>
          )}
          {manifestArtifact && (
            <a className="btn-secondary" href={api.artifactUrl(manifestArtifact.id)}>
              Build manifest
            </a>
          )}
        </div>
      </div>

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
          <section className="card grid gap-4 md:grid-cols-4">
            <div>
              <p className="label">Files</p>
              <p className="text-lg font-semibold">{manifest.files.length}</p>
            </div>
            <div>
              <p className="label">Sources</p>
              <p className="text-lg font-semibold">{manifest.sources.length}</p>
            </div>
            <div>
              <p className="label">Blueprint version</p>
              <p className="text-lg font-semibold">v{manifest.blueprint_version}</p>
            </div>
            <div>
              <p className="label">Validation</p>
              <p className="text-lg font-semibold">
                {manifest.validation.build_passed ? "passed" : "not passed"}
              </p>
            </div>
          </section>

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
