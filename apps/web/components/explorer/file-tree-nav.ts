export type TreeFolder = {
  type: "folder";
  name: string;
  path: string;
  children: TreeNode[];
  fileCount: number;
};

export type TreeFile = {
  type: "file";
  name: string;
  path: string;
};

export type TreeNode = TreeFolder | TreeFile;

export type VisibleTreeItem = {
  type: "folder" | "file";
  path: string;
  name: string;
  depth: number;
  parentPath: string | null;
  hasChildren: boolean;
  isExpanded: boolean;
  level: number;
  setSize: number;
  posInSet: number;
};

export type TreeKeyAction =
  | { type: "none" }
  | { type: "focus"; path: string }
  | { type: "expand"; path: string }
  | { type: "collapse"; path: string }
  | { type: "toggle"; path: string }
  | { type: "select"; path: string }
  | { type: "expand_siblings"; paths: string[] };

export function buildFileTree(paths: string[]): {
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

export function flattenVisibleTree(
  nodes: TreeNode[],
  expanded: ReadonlySet<string>,
  isSearching: boolean,
): VisibleTreeItem[] {
  const result: VisibleTreeItem[] = [];

  function walk(
    items: TreeNode[],
    depth: number,
    parentPath: string | null,
  ): void {
    const setSize = items.length;
    items.forEach((node, index) => {
      const isFolder = node.type === "folder";
      const isExpanded =
        isFolder && (isSearching ? true : expanded.has(node.path));
      const hasChildren = isFolder && node.children.length > 0;
      result.push({
        type: node.type,
        path: node.path,
        name: node.name,
        depth,
        parentPath,
        hasChildren,
        isExpanded,
        level: depth + 1,
        setSize,
        posInSet: index + 1,
      });
      if (isFolder && isExpanded && node.children.length > 0) {
        walk(node.children, depth + 1, node.path);
      }
    });
  }

  walk(nodes, 0, null);
  return result;
}

export function resolveTreeKeyAction(
  key: string,
  focusedPath: string,
  visibleItems: VisibleTreeItem[],
): TreeKeyAction {
  if (!visibleItems.length) return { type: "none" };
  const idx = visibleItems.findIndex((item) => item.path === focusedPath);
  if (idx < 0) return { type: "none" };
  const current = visibleItems[idx];

  switch (key) {
    case "ArrowDown":
      return idx + 1 < visibleItems.length
        ? { type: "focus", path: visibleItems[idx + 1].path }
        : { type: "none" };
    case "ArrowUp":
      return idx > 0
        ? { type: "focus", path: visibleItems[idx - 1].path }
        : { type: "none" };
    case "Home":
      return { type: "focus", path: visibleItems[0].path };
    case "End":
      return {
        type: "focus",
        path: visibleItems[visibleItems.length - 1].path,
      };
    case "ArrowRight":
      if (current.type === "folder") {
        if (!current.isExpanded) {
          return { type: "expand", path: current.path };
        }
        if (
          current.hasChildren &&
          idx + 1 < visibleItems.length &&
          visibleItems[idx + 1].parentPath === current.path
        ) {
          return { type: "focus", path: visibleItems[idx + 1].path };
        }
      }
      return { type: "none" };
    case "ArrowLeft":
      if (current.type === "folder" && current.isExpanded) {
        return { type: "collapse", path: current.path };
      }
      if (current.parentPath !== null) {
        return { type: "focus", path: current.parentPath };
      }
      return { type: "none" };
    case "Enter":
    case " ":
      return current.type === "folder"
        ? { type: "toggle", path: current.path }
        : { type: "select", path: current.path };
    case "*": {
      const siblingFolders = visibleItems
        .filter(
          (item) =>
            item.parentPath === current.parentPath &&
            item.type === "folder" &&
            !item.isExpanded,
        )
        .map((item) => item.path);
      return siblingFolders.length
        ? { type: "expand_siblings", paths: siblingFolders }
        : { type: "none" };
    }
    default: {
      if (key.length === 1 && key !== " ") {
        const lower = key.toLowerCase();
        for (let offset = 1; offset <= visibleItems.length; offset++) {
          const candidate =
            visibleItems[(idx + offset) % visibleItems.length];
          if (candidate.name.toLowerCase().startsWith(lower)) {
            if (candidate.path === current.path) return { type: "none" };
            return { type: "focus", path: candidate.path };
          }
        }
      }
      return { type: "none" };
    }
  }
}
