import { useState } from "react";
import {
  ArrowRight,
  Braces,
  Check,
  ChevronRight,
  Clipboard,
  Code2,
  Download,
  FileCode2,
  FileJson,
  FileText,
  Folder,
  GitBranch,
  Search,
  ShieldCheck,
} from "lucide-react";
import { useDemo } from "../context";
import { sourceFiles } from "../data";
import { downloadSource, downloadText } from "../downloads";
import {
  Badge,
  Button,
  IconButton,
  PageTitle,
  ProgressSteps,
} from "../components/ui";

export function Explorer() {
  const { navigate, notify, projectName } = useDemo();
  const [file, setFile] = useState("src/app.ts");
  const [query, setQuery] = useState("");
  const [copied, setCopied] = useState(false);
  const [downloading, setDownloading] = useState(false);
  async function copy() {
    try {
      await navigator.clipboard.writeText(sourceFiles[file]);
      setCopied(true);
      notify(`${file} copied to the clipboard.`);
      setTimeout(() => setCopied(false), 2000);
    } catch {
      notify(
        "Clipboard access was unavailable. You can select the source text and copy it manually.",
        "error",
      );
    }
  }
  async function exportSource() {
    setDownloading(true);
    try {
      await downloadSource();
      notify(
        "Sample source archive downloaded. The files are illustrative, not a real build.",
      );
    } catch {
      notify(
        "The sample export could not be created. Please try again.",
        "error",
      );
    } finally {
      setDownloading(false);
    }
  }
  return (
    <>
      <ProgressSteps
        current={4}
        onStep={(step) =>
          navigate(
            (["idea", "blueprint", "discovery", "build", "explorer"] as const)[
              step
            ],
          )
        }
      />
      <PageTitle
        title="Nothing behind the curtain."
        description={`Explore ${projectName}, trace its origins, and take the source with you.`}
      >
        <Button
          variant="secondary"
          icon={ArrowRight}
          onClick={() => navigate("preview")}
        >
          Open app preview
        </Button>
        <Button icon={Download} busy={downloading} onClick={exportSource}>
          Download sample source
        </Button>
      </PageTitle>
      <div className="export-summary">
        <div>
          <ShieldCheck size={21} />
          <span>
            <strong>A clear trail, from source to app.</strong>
            <small>
              Review files, attribution, and the build manifest before
              exporting.
            </small>
          </span>
        </div>
        <Badge kind="accent">Source inspection preview</Badge>
      </div>
      <div className="explorer-layout">
        <aside className="file-tree">
          <div className="tree-heading">
            <Folder size={17} />
            <strong>{projectName.toLowerCase().replaceAll(" ", "-")}</strong>
          </div>
          <label className="search-field">
            <Search size={14} />
            <input
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Find a file…"
              aria-label="Search source files"
            />
          </label>
          <nav aria-label="Source files">
            {Object.keys(sourceFiles)
              .filter((path) =>
                path.toLowerCase().includes(query.toLowerCase()),
              )
              .map((path) => {
                const Icon = path.endsWith(".json")
                  ? FileJson
                  : path.endsWith(".md")
                    ? FileText
                    : FileCode2;
                return (
                  <button
                    type="button"
                    key={path}
                    className={file === path ? "active" : ""}
                    aria-current={file === path ? "true" : undefined}
                    onClick={() => {
                      setFile(path);
                      setCopied(false);
                    }}
                  >
                    <Icon size={15} />
                    <span>{path}</span>
                    <ChevronRight size={12} />
                  </button>
                );
              })}
          </nav>
          <div className="tree-note">
            <GitBranch size={14} />
            <span>
              Illustrative source tree
              <br />
              <small>7 files available to inspect</small>
            </span>
          </div>
        </aside>
        <section className="source-viewer" aria-label={`Source: ${file}`}>
          <div className="source-toolbar">
            <span>
              <Code2 size={15} />
              {file}
            </span>
            <IconButton
              icon={copied ? Check : Clipboard}
              label={copied ? "Source copied" : "Copy source file"}
              onClick={copy}
            />
          </div>
          <div className="source-code">
            <pre>
              {sourceFiles[file].split("\n").map((line, i) => (
                <span
                  className={`source-line ${line.trim().startsWith("//") ? "comment" : ""}`}
                  key={i}
                >
                  <span className="line-number" aria-hidden="true">
                    {i + 1}
                  </span>
                  <code>{line || " "}</code>
                </span>
              ))}
            </pre>
          </div>
          <div className="source-status">
            <span>
              {file.endsWith(".ts")
                ? "TypeScript"
                : file.endsWith(".json")
                  ? "JSON"
                  : "Markdown"}
              <span>UTF-8</span>
            </span>
            <span>Illustrative content</span>
          </div>
        </section>
      </div>
      <div className="export-bottom">
        <section className="attribution-strip">
          <GitBranch size={22} />
          <div>
            <h3>Every piece has a story.</h3>
            <p>
              Original repositories, pinned versions, licenses, and file digests
              stay with your source.
            </p>
          </div>
          <button
            type="button"
            className="text-link"
            onClick={() => {
              setFile("THIRD_PARTY_NOTICES.md");
              notify("Third-party attribution opened in the source viewer.");
              window.scrollTo({ top: 0, behavior: "instant" });
            }}
          >
            View attribution <ArrowRight size={14} />
          </button>
        </section>
        <div className="artifact-buttons">
          <Button
            variant="secondary"
            icon={Braces}
            onClick={() => {
              downloadText(
                "reforge-sample-manifest.json",
                sourceFiles["BUILD_MANIFEST.json"],
                "application/json",
              );
              notify("Illustrative manifest downloaded.");
            }}
          >
            Sample manifest
          </Button>
          <Button
            variant="secondary"
            disabled
            title="A real Reforge build is required for executable packaging"
            icon={Download}
          >
            Executable · real build required
          </Button>
        </div>
      </div>
    </>
  );
}
