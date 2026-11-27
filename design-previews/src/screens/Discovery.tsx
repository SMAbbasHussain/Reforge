import { useMemo, useState } from "react";
import {
  ArrowRight,
  Check,
  ChevronDown,
  FileCode2,
  GitFork,
  Search,
  ShieldCheck,
  SlidersHorizontal,
  Star,
  X,
} from "lucide-react";
import { repositories } from "../data";
import { useDemo } from "../context";
import {
  Badge,
  Button,
  IconButton,
  PageTitle,
  ProgressSteps,
} from "../components/ui";

export function Discovery() {
  const { navigate, notify, startBuild, approved } = useDemo();
  const [query, setQuery] = useState("");
  const [module, setModule] = useState("All modules");
  const [compatible, setCompatible] = useState(false);
  const [busy, setBusy] = useState(false);
  const [inspected, setInspected] = useState<string | null>(null);
  const [selected, setSelected] = useState([
    "session-kit",
    "thread-core",
    "object-store",
  ]);
  const results = useMemo(
    () =>
      repositories.filter(
        (r) =>
          `${r.name} ${r.description}`
            .toLowerCase()
            .includes(query.toLowerCase()) &&
          (module === "All modules" || r.module === module) &&
          (!compatible || r.compatible),
      ),
    [query, module, compatible],
  );
  const detail = repositories.find((r) => r.name === inspected);
  function refresh() {
    setBusy(true);
    setTimeout(() => {
      setBusy(false);
      notify(
        "Sample discovery finished. Four illustrative candidates were evaluated.",
      );
    }, 850);
  }
  return (
    <>
      <ProgressSteps
        current={2}
        onStep={(step) =>
          navigate(
            (["idea", "blueprint", "discovery", "build", "explorer"] as const)[
              step
            ],
          )
        }
      />
      <PageTitle
        title="Good ideas meet good building blocks."
        description="Compare the source, understand the fit, and choose what belongs in your application."
      >
        <Button variant="secondary" icon={Search} busy={busy} onClick={refresh}>
          {busy ? "Evaluating candidates…" : "Refresh discovery"}
        </Button>
      </PageTitle>
      <div className="discovery-summary">
        <div>
          <ShieldCheck size={22} />
          <span>
            <strong>Thoughtfully reused. Clearly attributed.</strong>
            <small>
              Every candidate is checked for compatibility, license, and
              integration fit.
            </small>
          </span>
        </div>
        <Badge kind="accent">4 sample candidates</Badge>
      </div>
      <div className="discovery-layout">
        <section className="discovery-results">
          <div className="discovery-filters">
            <label className="search-field">
              <Search size={16} />
              <input
                aria-label="Search candidate repositories"
                placeholder="Search repositories…"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
              />
            </label>
            <label className="select-field">
              <SlidersHorizontal size={15} />
              <select
                aria-label="Filter by module"
                value={module}
                onChange={(e) => setModule(e.target.value)}
              >
                {[
                  "All modules",
                  "Authentication",
                  "Messaging",
                  "File sharing",
                ].map((m) => (
                  <option key={m}>{m}</option>
                ))}
              </select>
              <ChevronDown size={13} />
            </label>
            <label className="toggle-filter">
              <input
                type="checkbox"
                checked={compatible}
                onChange={(e) => setCompatible(e.target.checked)}
              />
              Compatible only
            </label>
          </div>
          <div
            className={`candidate-list ${busy ? "is-loading" : ""}`}
            aria-busy={busy}
          >
            <div className="candidate-list-head">
              <span>Repository & purpose</span>
              <span>License</span>
              <span>Fit</span>
              <span>Selection</span>
            </div>
            {results.map((repo) => (
              <article
                className={`candidate-row ${selected.includes(repo.name) ? "is-selected" : ""}`}
                key={repo.name}
              >
                <div className="candidate-description">
                  <span className="repo-symbol">
                    <GitFork size={21} />
                  </span>
                  <div>
                    <button
                      className="repo-name text-link"
                      type="button"
                      onClick={() => setInspected(repo.name)}
                    >
                      {repo.name}
                      <ArrowRight size={13} />
                    </button>
                    <p>{repo.description}</p>
                    <div className="repo-metadata">
                      <span>{repo.module}</span>
                      <span>
                        <Star size={12} />
                        {repo.stars}
                      </span>
                      <span>{repo.language}</span>
                    </div>
                  </div>
                </div>
                <div className="license-cell">
                  <span>{repo.license}</span>
                  {!repo.compatible && <small>Review needed</small>}
                </div>
                <div className="fit-cell">
                  <strong>
                    {repo.fit}
                    <span>%</span>
                  </strong>
                  <div>
                    <i style={{ width: `${repo.fit}%` }} />
                  </div>
                </div>
                <div className="selection-cell">
                  {repo.compatible ? (
                    <button
                      type="button"
                      className={`selection-button ${selected.includes(repo.name) ? "selected" : ""}`}
                      aria-pressed={selected.includes(repo.name)}
                      aria-label={`${selected.includes(repo.name) ? "Deselect" : "Select"} ${repo.name}`}
                      onClick={() => {
                        setSelected(
                          selected.includes(repo.name)
                            ? selected.filter((s) => s !== repo.name)
                            : [...selected, repo.name],
                        );
                        notify(
                          `${repo.name} ${selected.includes(repo.name) ? "removed from" : "added to"} the sample shortlist.`,
                        );
                      }}
                    >
                      {selected.includes(repo.name) ? (
                        <>
                          <Check size={14} />
                          Selected
                        </>
                      ) : (
                        "Select"
                      )}
                    </button>
                  ) : (
                    <Badge kind="warning">Needs review</Badge>
                  )}
                </div>
              </article>
            ))}
          </div>
          {!results.length && (
            <div className="empty-state">
              <Search size={25} />
              <h3>No matching candidates</h3>
              <p>Broaden your search or show all modules.</p>
              <Button
                variant="secondary"
                onClick={() => {
                  setQuery("");
                  setModule("All modules");
                  setCompatible(false);
                }}
              >
                Clear filters
              </Button>
            </div>
          )}
          <p className="data-caption">
            Illustrative repository names, stars, and fit scores. No live GitHub
            search is performed.
          </p>
        </section>
        <aside className="selection-panel panel">
          {detail ? (
            <>
              <div className="section-title">
                <h2>{detail.name}</h2>
                <IconButton
                  icon={X}
                  label="Close repository details"
                  onClick={() => setInspected(null)}
                />
              </div>
              <Badge kind={detail.compatible ? "success" : "warning"}>
                {detail.compatible
                  ? "Compatible candidate"
                  : "License review needed"}
              </Badge>
              <p>{detail.description}</p>
              <dl className="detail-list">
                <div>
                  <dt>Repository</dt>
                  <dd>
                    {detail.owner}/{detail.name}
                  </dd>
                </div>
                <div>
                  <dt>Module</dt>
                  <dd>{detail.module}</dd>
                </div>
                <div>
                  <dt>License</dt>
                  <dd>{detail.license}</dd>
                </div>
                <div>
                  <dt>Language</dt>
                  <dd>{detail.language}</dd>
                </div>
              </dl>
              <div className="info-note">
                <ShieldCheck size={17} />
                <p>
                  {detail.compatible
                    ? "This sample candidate fits the target architecture and license policy."
                    : "This sample candidate requires an explicit license decision before extraction."}
                </p>
              </div>
            </>
          ) : (
            <>
              <FileCode2 size={27} />
              <h2>A considered shortlist.</h2>
              <p>
                {selected.length} components selected for your sample
                application.
              </p>
              <ul className="selected-list">
                {selected.map((name) => (
                  <li key={name}>
                    <Check size={14} />
                    {name}
                  </li>
                ))}
              </ul>
              <div className="info-note">
                <ShieldCheck size={17} />
                <p>
                  Source versions and attribution will travel with your build.
                </p>
              </div>
              <Button
                icon={ArrowRight}
                disabled={!selected.length}
                onClick={startBuild}
              >
                {approved
                  ? "Build with these components"
                  : "Review & approve first"}
              </Button>
              {!approved && (
                <small>
                  Blueprint approval is required before the demo build.
                </small>
              )}
            </>
          )}
        </aside>
      </div>
    </>
  );
}
