"use client";

import { useMemo, useRef, useState } from "react";
import {
  Check,
  ChevronDown,
  ChevronRight,
  ChevronsDownUp,
  ChevronsUpDown,
  Clipboard,
  Code2,
  FileCode2,
  FileJson,
  FileText,
  Folder,
  FolderOpen,
  FolderTree,
  Search,
  X,
} from "lucide-react";

type TreeFolder = {
  type: "folder";
  name: string;
  path: string;
  children: TreeNode[];
  fileCount: number;
};

type TreeFile = {
  type: "file";
  name: string;
  path: string;
};

type TreeNode = TreeFolder | TreeFile;

function buildFileTree(paths: string[]): {
  roots: TreeNode[];
  allFolderPaths: string[];
} {
  type MutableFolder = {
    name: string;
    path: string;
    folders: Map<string, MutableFolder>;
    files: TreeFile[];
  };

  const root: MutableFolder = {
    name: "",
    path: "",
    folders: new Map(),
    files: [],
  };
  const allFolderPaths: string[] = [];

  for (const rawPath of paths) {
    const parts = rawPath.split("/").filter(Boolean);
    if (!parts.length) continue;
    let cursor = root;
    for (let i = 0; i < parts.length - 1; i++) {
      const segment = parts[i];
      const folderPath = parts.slice(0, i + 1).join("/");
      let child = cursor.folders.get(segment);
      if (!child) {
        child = {
          name: segment,
          path: folderPath,
          folders: new Map(),
          files: [],
        };
        cursor.folders.set(segment, child);
        allFolderPaths.push(folderPath);
      }
      cursor = child;
    }
    cursor.files.push({
      type: "file",
      name: parts[parts.length - 1],
      path: rawPath,
    });
  }

  function finalize(folder: MutableFolder): {
    nodes: TreeNode[];
    count: number;
  } {
    const sortedFolders = [...folder.folders.values()].sort((a, b) =>
      a.name.localeCompare(b.name),
    );
    const sortedFiles = [...folder.files].sort((a, b) =>
      a.name.localeCompare(b.name),
    );
    const nodes: TreeNode[] = [];
    let count = sortedFiles.length;
    for (const sub of sortedFolders) {
      const nested = finalize(sub);
      count += nested.count;
      nodes.push({
        type: "folder",
        name: sub.name,
        path: sub.path,
        children: nested.nodes,
        fileCount: nested.count,
      });
    }
    nodes.push(...sortedFiles);
    return { nodes, count };
  }

  return { roots: finalize(root).nodes, allFolderPaths };
}

function fileIcon(path: string) {
  if (path.endsWith(".json")) return FileJson;
  if (path.endsWith(".md") || path.endsWith(".txt")) return FileText;
  return FileCode2;
}

function language(path: string) {
  const ext = path.split(".").pop()?.toLowerCase();
  return (
    (
      {
        ts: "TypeScript",
        tsx: "TypeScript / JSX",
        js: "JavaScript",
        mjs: "JavaScript",
        cjs: "JavaScript",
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

function defaultSelectedFile(paths: string[]): string | null {
  if (!paths.length) return null;
  const rootFiles = paths.filter((path) => !path.includes("/"));
  return (
    rootFiles.find((path) => /^README\.md$/i.test(path)) ??
    rootFiles.find((path) => path === "package.json") ??
    rootFiles.find((path) => path === "server.mjs") ??
    rootFiles[0] ??
    paths[0]
  );
}

export function SourceBrowser({ files }: { files: Record<string, string> }) {
  const paths = useMemo(() => Object.keys(files).sort(), [files]);
  const [selected, setSelected] = useState<string | null>(() =>
    defaultSelectedFile(paths),
  );
  // Keep every folder collapsed by default like VS Code Explorer on initial load.
  const [expanded, setExpanded] = useState<Set<string>>(() => new Set());
  const [query, setQuery] = useState("");
  const [copyStatus, setCopyStatus] = useState("");
  const [copyError, setCopyError] = useState(false);
  const viewer = useRef<HTMLElement>(null);

  const current =
    selected && Object.hasOwn(files, selected)
      ? selected
      : defaultSelectedFile(paths);
  const content = current ? files[current] : "";

  const trimmedQuery = query.trim().toLowerCase();
  const filteredPaths = useMemo(
    () =>
      trimmedQuery
        ? paths.filter((path) => path.toLowerCase().includes(trimmedQuery))
        : paths,
    [paths, trimmedQuery],
  );

  const { roots, allFolderPaths } = useMemo(
    () => buildFileTree(filteredPaths),
    [filteredPaths],
  );

  const allExpandedPaths = useMemo(
    () => buildFileTree(paths).allFolderPaths,
    [paths],
  );

  function toggleFolder(folderPath: string) {
    setExpanded((prev) => {
      const next = new Set(prev);
      if (next.has(folderPath)) next.delete(folderPath);
      else next.add(folderPath);
      return next;
    });
  }

  function collapseAll() {
    setExpanded(new Set());
  }

  function expandAll() {
    setExpanded(new Set(allExpandedPaths));
  }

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

  function renderNodes(nodes: TreeNode[], depth: number) {
    return nodes.map((node) => {
      if (node.type === "folder") {
        // When actively searching, expand matching branches so results are immediately visible.
        const isOpen = trimmedQuery ? true : expanded.has(node.path);
        const FolderIcon = isOpen ? FolderOpen : Folder;
        return (
          <div
            key={`dir:${node.path}`}
            role="treeitem"
            aria-expanded={isOpen}
            aria-selected="false"
            className="coven-tree-folder"
          >
            <button
              type="button"
              className={`coven-tree-row coven-tree-folder-row ${isOpen ? "is-open" : ""}`}
              style={{ paddingLeft: `${8 + depth * 14}px` }}
              onClick={() => toggleFolder(node.path)}
              title={`${node.path}/ (${node.fileCount} ${node.fileCount === 1 ? "file" : "files"})`}
            >
              <span className="coven-tree-chevron" aria-hidden="true">
                {isOpen ? (
                  <ChevronDown size={14} />
                ) : (
                  <ChevronRight size={14} />
                )}
              </span>
              <FolderIcon
                size={15}
                className="coven-tree-folder-icon"
                aria-hidden="true"
              />
              <span className="coven-tree-label">{node.name}</span>
              <span className="coven-tree-badge">{node.fileCount}</span>
            </button>
            {isOpen && (
              <div role="group" className="coven-tree-children">
                {renderNodes(node.children, depth + 1)}
              </div>
            )}
          </div>
        );
      }

      const Icon = fileIcon(node.path);
      const isSelected = current === node.path;
      return (
        <div
          key={`file:${node.path}`}
          role="treeitem"
          aria-selected={isSelected}
          className="coven-tree-file"
        >
          <button
            type="button"
            className={`coven-tree-row coven-tree-file-row ${isSelected ? "is-active" : ""}`}
            style={{ paddingLeft: `${24 + depth * 14}px` }}
            onClick={() => select(node.path)}
            aria-current={isSelected ? "true" : undefined}
            title={node.path}
          >
            <Icon
              size={14}
              className="coven-tree-file-icon"
              aria-hidden="true"
            />
            <span className="coven-tree-label">{node.name}</span>
          </button>
        </div>
      );
    });
  }

  return (
    <section aria-label="Source inspection" className="coven-source-section">
      <div className="coven-explorer-section-heading">
        <div>
          <h2>Every file, in the open.</h2>
          <p>
            Browse the cleaned application tree. Folders start collapsed so you
            can expand only what you want to inspect.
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
              <FolderTree size={16} aria-hidden="true" />
              <h3>Explorer</h3>
              <div className="coven-tree-actions">
                {allFolderPaths.length > 0 && (
                  <>
                    <button
                      type="button"
                      className="coven-tree-action-btn"
                      onClick={expandAll}
                      title="Expand all folders"
                      aria-label="Expand all folders"
                    >
                      <ChevronsUpDown size={14} aria-hidden="true" />
                    </button>
                    <button
                      type="button"
                      className="coven-tree-action-btn"
                      onClick={collapseAll}
                      title="Collapse all folders"
                      aria-label="Collapse all folders"
                    >
                      <ChevronsDownUp size={14} aria-hidden="true" />
                    </button>
                  </>
                )}
                <span className="coven-tree-total">{paths.length}</span>
              </div>
            </div>
            <label className="coven-file-search">
              <Search size={15} aria-hidden="true" />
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
              {filteredPaths.length} of {paths.length} files
            </p>
            <div
              role="tree"
              aria-label="Source file explorer"
              className="coven-file-tree"
            >
              {roots.length ? (
                renderNodes(roots, 0)
              ) : (
                <p className="coven-file-no-results">
                  No files match “{query}”. Try a filename or folder.
                </p>
              )}
            </div>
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
