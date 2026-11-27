"use client";

import { useMemo, useRef, useState } from "react";
import {
  Check,
  Clipboard,
  Code2,
  FileCode2,
  FileJson,
  FileText,
  FolderTree,
  Search,
  X,
} from "lucide-react";

function language(path: string) {
  const ext = path.split(".").pop()?.toLowerCase();
  return (
    (
      {
        ts: "TypeScript",
        tsx: "TypeScript / JSX",
        js: "JavaScript",
        mjs: "JavaScript",
        json: "JSON",
        md: "Markdown",
        html: "HTML",
        css: "CSS",
        py: "Python",
        yaml: "YAML",
        yml: "YAML",
        sh: "Shell",
      } as Record<string, string>
    )[ext ?? ""] ?? "Plain text"
  );
}

export function SourceBrowser({ files }: { files: Record<string, string> }) {
  const paths = useMemo(() => Object.keys(files).sort(), [files]);
  const [selected, setSelected] = useState<string | null>(
    () => paths.find((path) => /README\.md$/i.test(path)) ?? paths[0] ?? null,
  );
  const [query, setQuery] = useState("");
  const [copyStatus, setCopyStatus] = useState("");
  const [copyError, setCopyError] = useState(false);
  const viewer = useRef<HTMLElement>(null);
  const current =
    selected && Object.hasOwn(files, selected) ? selected : (paths[0] ?? null);
  const content = current ? files[current] : "";
  const filtered = paths.filter((path) =>
    path.toLowerCase().includes(query.trim().toLowerCase()),
  );
  function select(path: string) {
    setSelected(path);
    setCopyStatus("");
    viewer.current?.focus({ preventScroll: true });
    if (window.matchMedia("(max-width: 760px)").matches)
      viewer.current?.scrollIntoView({ block: "start", behavior: "instant" });
  }
  async function copy() {
    try {
      if (!navigator.clipboard) throw new Error("Clipboard unavailable");
      await navigator.clipboard.writeText(content);
      setCopyError(false);
      setCopyStatus(`${current} copied to your clipboard.`);
    } catch {
      setCopyError(true);
      setCopyStatus(
        "Clipboard access is unavailable. Select the source text and copy it manually.",
      );
    }
  }
  return (
    <section aria-label="Source inspection" className="coven-source-section">
      <div className="coven-explorer-section-heading">
        <div>
          <h2>Every file, in the open.</h2>
          <p>
            This is the build-time text snapshot. Preview edits are included in
            current downloads; they do not rewrite this snapshot.
          </p>
        </div>
        <span className="coven-status">Read only</span>
      </div>
      {paths.length === 0 ? (
        <div className="coven-empty">
          <FolderTree size={30} aria-hidden="true" />
          <h3>No source listing is available.</h3>
          <p>
            You can still preview the application and download its current
            workspace.
          </p>
        </div>
      ) : (
        <div className="coven-source-layout">
          <div className="coven-source-files">
            <div className="coven-source-tree-title">
              <FolderTree size={17} aria-hidden="true" />
              <h3>Build files</h3>
              <span>{paths.length}</span>
            </div>
            <label className="coven-file-search">
              <Search size={16} aria-hidden="true" />
              <input
                value={query}
                onChange={(event) => setQuery(event.target.value)}
                placeholder="Find a file…"
                aria-label="Search source files"
              />
              {query && (
                <button
                  type="button"
                  aria-label="Clear file search"
                  onClick={() => setQuery("")}
                >
                  <X size={14} />
                </button>
              )}
            </label>
            <p className="coven-file-count" role="status">
              {filtered.length} of {paths.length} files
            </p>
            <nav aria-label="Source files">
              {filtered.map((path) => {
                const Icon = path.endsWith(".json")
                  ? FileJson
                  : path.endsWith(".md")
                    ? FileText
                    : FileCode2;
                const slash = path.lastIndexOf("/");
                return (
                  <button
                    type="button"
                    key={path}
                    onClick={() => select(path)}
                    aria-current={current === path ? "true" : undefined}
                    title={path}
                  >
                    <Icon size={16} aria-hidden="true" />
                    <span>
                      <strong>{path.slice(slash + 1)}</strong>
                      {slash >= 0 && <small>{path.slice(0, slash)}</small>}
                    </span>
                  </button>
                );
              })}
              {!filtered.length && (
                <p className="coven-file-no-results">
                  No files match “{query}”. Try a filename or folder.
                </p>
              )}
            </nav>
          </div>
          <section
            className="coven-source-viewer"
            ref={viewer}
            tabIndex={-1}
            aria-label={current ? `Source: ${current}` : "Source viewer"}
          >
            <div className="coven-source-toolbar">
              <h3>
                <Code2 size={16} aria-hidden="true" />
                <span>{current}</span>
              </h3>
              <button
                type="button"
                className="coven-text-button"
                onClick={() => void copy()}
              >
                {copyStatus && !copyError ? (
                  <Check size={15} aria-hidden="true" />
                ) : (
                  <Clipboard size={15} aria-hidden="true" />
                )}
                Copy file
              </button>
            </div>
            <pre
              tabIndex={0}
              aria-label="Source code"
              className="coven-source-code"
            >
              <code>
                {content.split("\n").map((line, index) => (
                  <span className="coven-code-line" key={index}>
                    <span className="coven-code-line-number" aria-hidden="true">
                      {index + 1}
                    </span>
                    <span>{line || " "}</span>
                  </span>
                ))}
              </code>
            </pre>
            <div className="coven-source-status">
              <span>{current && language(current)}</span>
              <span>{content.split("\n").length} lines · Build snapshot</span>
            </div>
            <p
              className={`coven-copy-feedback ${copyError ? "has-error" : ""}`}
              role={copyError ? "alert" : "status"}
            >
              {copyStatus}
            </p>
          </section>
        </div>
      )}
    </section>
  );
}
