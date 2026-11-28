"use client";

import { useMemo, useRef, useState, type KeyboardEvent } from "react";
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
import {
  buildFileTree,
  flattenVisibleTree,
  resolveTreeKeyAction,
  type TreeNode,
  type VisibleTreeItem,
} from "./file-tree-nav";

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
  const [focusedPath, setFocusedPath] = useState<string | null>(() =>
    defaultSelectedFile(paths),
  );
  const [query, setQuery] = useState("");
  const [copyStatus, setCopyStatus] = useState("");
  const [copyError, setCopyError] = useState(false);
  const viewer = useRef<HTMLElement>(null);
  const treeItemRefs = useRef<Map<string, HTMLDivElement>>(new Map());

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

  const visibleItems = useMemo(
    () => flattenVisibleTree(roots, expanded, Boolean(trimmedQuery)),
    [roots, expanded, trimmedQuery],
  );

  const visibleMeta = useMemo(
    () => new Map<string, VisibleTreeItem>(visibleItems.map((i) => [i.path, i])),
    [visibleItems],
  );

  const activeFocusPath = useMemo(() => {
    if (focusedPath && visibleMeta.has(focusedPath)) return focusedPath;
    if (current && visibleMeta.has(current)) return current;
    return visibleItems[0]?.path ?? null;
  }, [focusedPath, current, visibleMeta, visibleItems]);

  function focusTreeItem(path: string) {
    setFocusedPath(path);
    const el = treeItemRefs.current.get(path);
    el?.focus();
  }

  function setFolderExpanded(folderPath: string, open: boolean) {
    setExpanded((prev) => {
      const next = new Set(prev);
      if (open) next.add(folderPath);
      else next.delete(folderPath);
      return next;
    });
  }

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
    if (
      typeof window !== "undefined" &&
      window.matchMedia("(max-width: 760px)").matches
    ) {
      viewer.current?.scrollIntoView({ block: "start", behavior: "instant" });
    }
  }

  function handleTreeKeyDown(
    event: KeyboardEvent<HTMLDivElement>,
    nodePath: string,
  ) {
    if (event.metaKey || event.ctrlKey || event.altKey) return;
    const action = resolveTreeKeyAction(event.key, nodePath, visibleItems);
    if (action.type === "none") return;

    event.preventDefault();
    event.stopPropagation();

    switch (action.type) {
      case "focus":
        focusTreeItem(action.path);
        break;
      case "expand":
        if (!trimmedQuery) setFolderExpanded(action.path, true);
        break;
      case "collapse":
        if (!trimmedQuery) setFolderExpanded(action.path, false);
        break;
      case "toggle":
        if (!trimmedQuery) toggleFolder(action.path);
        break;
      case "select":
        setFocusedPath(action.path);
        select(action.path);
        break;
      case "expand_siblings":
        if (!trimmedQuery) {
          setExpanded((prev) => {
            const next = new Set(prev);
            for (const path of action.paths) next.add(path);
            return next;
          });
        }
        break;
    }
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

  function registerItemRef(path: string, element: HTMLDivElement | null) {
    if (element) treeItemRefs.current.set(path, element);
    else treeItemRefs.current.delete(path);
  }

  function renderNodes(nodes: TreeNode[], depth: number) {
    return nodes.map((node) => {
      const meta = visibleMeta.get(node.path);
      const isFocused = activeFocusPath === node.path;

      if (node.type === "folder") {
        // When actively searching, expand matching branches so results are immediately visible.
        const isOpen = trimmedQuery ? true : expanded.has(node.path);
        const FolderIcon = isOpen ? FolderOpen : Folder;
        return (
          <div
            key={`dir:${node.path}`}
            ref={(el) => registerItemRef(node.path, el)}
            role="treeitem"
            tabIndex={isFocused ? 0 : -1}
            aria-expanded={isOpen}
            aria-selected="false"
            aria-level={meta?.level ?? depth + 1}
            aria-setsize={meta?.setSize}
            aria-posinset={meta?.posInSet}
            className="coven-tree-folder"
            onFocus={(event) => {
              if (event.target === event.currentTarget) {
                setFocusedPath(node.path);
              }
            }}
            onKeyDown={(event) => handleTreeKeyDown(event, node.path)}
          >
            <div
              className={`coven-tree-row coven-tree-folder-row ${isOpen ? "is-open" : ""}`}
              style={{ paddingLeft: `${8 + depth * 14}px` }}
              onClick={(event) => {
                event.stopPropagation();
                focusTreeItem(node.path);
                if (!trimmedQuery) toggleFolder(node.path);
              }}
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
            </div>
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
          ref={(el) => registerItemRef(node.path, el)}
          role="treeitem"
          tabIndex={isFocused ? 0 : -1}
          aria-selected={isSelected}
          aria-level={meta?.level ?? depth + 1}
          aria-setsize={meta?.setSize}
          aria-posinset={meta?.posInSet}
          className="coven-tree-file"
          onFocus={(event) => {
            if (event.target === event.currentTarget) {
              setFocusedPath(node.path);
            }
          }}
          onKeyDown={(event) => handleTreeKeyDown(event, node.path)}
        >
          <div
            className={`coven-tree-row coven-tree-file-row ${isSelected ? "is-active" : ""}`}
            style={{ paddingLeft: `${24 + depth * 14}px` }}
            onClick={(event) => {
              event.stopPropagation();
              focusTreeItem(node.path);
              select(node.path);
            }}
            title={node.path}
          >
            <Icon
              size={14}
              className="coven-tree-file-icon"
              aria-hidden="true"
            />
            <span className="coven-tree-label">{node.name}</span>
          </div>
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
