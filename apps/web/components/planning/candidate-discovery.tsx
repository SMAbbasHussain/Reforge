"use client";

import { useMemo, useState } from "react";
import {
  Boxes,
  Check,
  ChevronDown,
  CircleAlert,
  ExternalLink,
  FileCode2,
  GitFork,
  LoaderCircle,
  Search,
  Sparkles,
  Star,
} from "lucide-react";
import { OperationStatus } from "@/components/feedback/operation-status";
import type { Candidate } from "@/lib/api";
import type { ProjectPlanning } from "./use-project-planning";

type DecisionFilter =
  | "all"
  | "selected"
  | "user"
  | "shortlisted"
  | "rejected";

function stringList(value: unknown): string[] {
  if (!Array.isArray(value)) return [];
  return value.filter(
    (item): item is string => typeof item === "string" && !!item.trim(),
  );
}

function evidenceText(evidence: Record<string, unknown>, key: string): string {
  const val = evidence[key];
  return typeof val === "string" ? val.trim() : "";
}

function usageFilesFor(candidate: Candidate): string[] {
  const used = stringList(candidate.evidence.used_files);
  if (used.length) return used;
  const entries = stringList(candidate.evidence.entry_files);
  if (entries.length) return entries;
  return stringList(candidate.evidence.files_inspected).filter(
    (path) => path !== "package.json" && path !== "README.md",
  );
}

function whyTextFor(candidate: Candidate): string {
  return (
    evidenceText(candidate.evidence, "why_selected") ||
    candidate.decision_reason ||
    ""
  );
}

type RecommendedIntegration = {
  kind?: string;
  mode: string;
  priority?: number;
  rationale?: string;
  strategy?: string;
  requiresCredentials: boolean;
};

function integrationFor(candidate: Candidate): RecommendedIntegration | null {
  const raw = candidate.evidence.recommended_integration;
  if (!raw || typeof raw !== "object") return null;
  const record = raw as Record<string, unknown>;
  const mode = typeof record.mode === "string" ? record.mode : "";
  if (!mode || mode === "none") return null;
  return {
    kind: typeof record.kind === "string" ? record.kind : undefined,
    mode,
    priority: typeof record.priority === "number" ? record.priority : undefined,
    rationale: typeof record.rationale === "string" ? record.rationale : undefined,
    strategy: typeof record.strategy === "string" ? record.strategy : undefined,
    requiresCredentials: record.requires_credentials === true,
  };
}

function integrationLabel(integration: RecommendedIntegration): string {
  const mode = integration.mode.replaceAll("_", " ");
  return integration.priority
    ? `Via ${mode} · priority ${integration.priority}`
    : `Via ${mode}`;
}

function rejectionTextFor(candidate: Candidate): string {
  const direct =
    evidenceText(candidate.evidence, "rejection_reason") ||
    candidate.decision_reason;
  if (direct) return direct;
  const reasons = stringList(candidate.evidence.inspection_reasons);
  if (reasons.length) return `Rejected: ${reasons.join("; ")}.`;
  return "Rejected: lower fit or did not meet eligibility criteria for this module.";
}

export function CandidateDiscovery({ state }: { state: ProjectPlanning }) {
  const [search, setSearch] = useState("");
  const [filter, setFilter] = useState<DecisionFilter>("all");
  const allCandidates = state.data!.candidates;
  const modules = state.current!.document.modules ?? [];
  const moduleName = (moduleId: string) =>
    modules.find((module) => module.id === moduleId)?.name || moduleId;

  const selectedCandidates = useMemo(
    () =>
      allCandidates.filter(
        (candidate) =>
          candidate.decision === "selected" ||
          (candidate.decision !== "rejected" &&
            candidate.evidence.clone_approved === true),
      ),
    [allCandidates],
  );

  const counts = useMemo(() => {
    const selected = allCandidates.filter(
      (c) => c.decision === "selected",
    ).length;
    const user = allCandidates.filter(
      (c) => c.evidence.user_supplied === true,
    ).length;
    const shortlisted = allCandidates.filter((c) =>
      ["shortlisted", "needs_review"].includes(c.decision),
    ).length;
    const rejected = allCandidates.filter(
      (c) => c.decision === "rejected",
    ).length;
    return { all: allCandidates.length, selected, user, shortlisted, rejected };
  }, [allCandidates]);

  const candidates = useMemo(() => {
    const query = search.trim().toLowerCase();
    return allCandidates.filter((candidate) => {
      if (filter === "selected" && candidate.decision !== "selected")
        return false;
      if (filter === "user" && candidate.evidence.user_supplied !== true)
        return false;
      if (
        filter === "shortlisted" &&
        !["shortlisted", "needs_review"].includes(candidate.decision)
      )
        return false;
      if (filter === "rejected" && candidate.decision !== "rejected")
        return false;
      if (!query) return true;
      return `${candidate.repository.owner}/${candidate.repository.name} ${candidate.module_id} ${moduleName(candidate.module_id)} ${candidate.decision} ${candidate.decision_reason}`
        .toLowerCase()
        .includes(query);
    });
  }, [allCandidates, filter, search, modules]); // eslint-disable-line react-hooks/exhaustive-deps

  const discoverDisabled =
    state.busy !== null || !!state.loadError || !!state.pendingBuild;
  const discoverReason =
    state.busy === "discovery"
      ? ""
      : state.loadError
        ? "Refresh the workspace before running discovery."
        : state.pendingBuild
          ? "Discovery is unavailable while a build is active."
          : state.busy !== null
            ? "Wait for the current planning action to finish."
            : "";

  return (
    <section
      className="coven-planning-panel coven-discovery-panel"
      aria-labelledby="discovery-title"
    >
      <div className="coven-panel-heading">
        <div>
          <h2 id="discovery-title">Find the right building blocks.</h2>
          <p>
            See which repositories were chosen for each module, what was used
            from them, and why other candidates were rejected.
          </p>
        </div>
        <button
          className="coven-button"
          type="button"
          onClick={() => void state.discover()}
          disabled={discoverDisabled}
          aria-busy={state.busy === "discovery"}
        >
          {state.busy === "discovery" ? (
            <LoaderCircle size={16} className="coven-spin" aria-hidden="true" />
          ) : (
            <Search size={16} aria-hidden="true" />
          )}
          {state.busy === "discovery" ? "Searching…" : "Run discovery"}
        </button>
      </div>
      {discoverReason && <p className="coven-inline-hint">{discoverReason}</p>}
      <p className="coven-discovery-note">
        Discovery evaluates open-source repositories (and any reference links
        you supplied during planning) for blueprint v{state.current!.version}.
      </p>

      <OperationStatus
        active={state.busy === "discovery"}
        phase={state.discoveryStatus.phase}
        elapsedLabel={state.discoveryStatus.elapsedLabel}
        isDelayed={state.discoveryStatus.isDelayed}
        isVeryDelayed={state.discoveryStatus.isVeryDelayed}
        onStopWaiting={state.stopWaiting}
        description="Evaluating repositories against your blueprint modules, licenses, and target chassis."
      />

      {selectedCandidates.length > 0 && (
        <div
          className="coven-selected-summary"
          aria-labelledby="selected-repos-heading"
        >
          <div className="coven-selected-summary-head">
            <h3 id="selected-repos-heading">
              <Sparkles size={16} aria-hidden="true" />
              {counts.selected > 0
                ? `Selected repositories (${counts.selected})`
                : `Top recommended matches (${selectedCandidates.length})`}
            </h3>
            <span>Mapped per blueprint module</span>
          </div>
          <div className="coven-selected-grid">
            {selectedCandidates.map((candidate) => {
              const files = usageFilesFor(candidate);
              const usage =
                evidenceText(candidate.evidence, "usage_summary") ||
                evidenceText(candidate.evidence, "planned_usage");
              const strategy = evidenceText(
                candidate.evidence,
                "composition_strategy",
              );
              const isUserRepo = candidate.evidence.user_supplied === true;
              const integration = integrationFor(candidate);
              return (
                <article
                  key={`sel-${candidate.id}`}
                  className="coven-selected-card"
                >
                  <div className="coven-selected-card-top">
                    <span className="coven-module-pill">
                      <Boxes size={13} aria-hidden="true" />
                      {moduleName(candidate.module_id)}
                    </span>
                    <div className="coven-selected-badges">
                      {isUserRepo && (
                        <span className="coven-status accent">Your repo</span>
                      )}
                      {strategy && (
                        <span className="coven-status neutral">
                          {strategy.replaceAll("_", " ")}
                        </span>
                      )}
                      {integration && (
                        <span
                          className="coven-status neutral"
                          title={integration.rationale}
                        >
                          {integrationLabel(integration)}
                        </span>
                      )}
                      <span className="coven-status success">
                        {candidate.decision === "selected"
                          ? "Selected"
                          : "Finalist"}
                      </span>
                    </div>
                  </div>
                  <h4>
                    <a
                      href={candidate.repository.canonical_url}
                      target="_blank"
                      rel="noreferrer"
                    >
                      {candidate.repository.owner}/{candidate.repository.name}
                      <ExternalLink size={13} aria-label="opens in a new tab" />
                    </a>
                  </h4>
                  <dl className="coven-selected-reasons">
                    <div>
                      <dt>Why chosen</dt>
                      <dd>{whyTextFor(candidate)}</dd>
                    </div>
                    <div>
                      <dt>
                        {candidate.decision === "selected"
                          ? "What was used"
                          : "Planned usage"}
                      </dt>
                      <dd>
                        {usage || "Source closure & canonical adapter."}
                        {!!files.length && (
                          <ul className="coven-used-files">
                            {files.slice(0, 6).map((path) => (
                              <li key={path}>
                                <FileCode2 size={12} aria-hidden="true" />
                                <code>{path}</code>
                              </li>
                            ))}
                            {files.length > 6 && (
                              <li>+{files.length - 6} more</li>
                            )}
                          </ul>
                        )}
                      </dd>
                    </div>
                  </dl>
                  {integration &&
                    integration.rationale &&
                    (!strategy || integration.strategy !== strategy) && (
                      <p className="coven-candidate-usage">
                        <span>Reuse upgrade:</span> {integration.rationale}
                      </p>
                    )}
                </article>
              );
            })}
          </div>
        </div>
      )}

      <div
        className="coven-discovery-filters"
        role="group"
        aria-label="Filter candidates by decision"
      >
        {(
          [
            ["all", `All (${counts.all})`],
            ...(counts.selected > 0
              ? ([["selected", `Selected (${counts.selected})`]] as const)
              : []),
            ...(counts.user > 0
              ? ([["user", `Your repos (${counts.user})`]] as const)
              : []),
            ["shortlisted", `Shortlisted (${counts.shortlisted})`],
            ["rejected", `Rejected (${counts.rejected})`],
          ] as const
        ).map(([id, label]) => (
          <button
            key={id}
            type="button"
            className={filter === id ? "is-active" : ""}
            aria-pressed={filter === id}
            onClick={() => setFilter(id)}
          >
            {label}
          </button>
        ))}
      </div>

      <div className="coven-discovery-toolbar">
        <label className="coven-search">
          <Search size={16} aria-hidden="true" />
          <input
            aria-label="Search repository candidates"
            value={search}
            onChange={(event) => setSearch(event.target.value)}
            placeholder="Repository, module, decision, reason…"
          />
        </label>
        <span role="status">
          {candidates.length} of {allCandidates.length} candidates
        </span>
      </div>

      {candidates.length ? (
        <div className="coven-candidate-list">
          {candidates.map((candidate) => {
            const isSelected = candidate.decision === "selected";
            const isRejected = candidate.decision === "rejected";
            const isUserRepo = candidate.evidence.user_supplied === true;
            const files = usageFilesFor(candidate);
            const usage =
              evidenceText(candidate.evidence, "usage_summary") ||
              evidenceText(candidate.evidence, "planned_usage");
            const strategy = evidenceText(
              candidate.evidence,
              "composition_strategy",
            );
            const integration = integrationFor(candidate);
            return (
              <article
                key={candidate.id}
                className={
                  isSelected
                    ? "is-selected"
                    : isRejected
                      ? "is-rejected"
                      : ""
                }
              >
                <div className="coven-candidate-icon">
                  <GitFork size={23} strokeWidth={1.5} aria-hidden="true" />
                </div>
                <div className="coven-candidate-content">
                  <div className="coven-candidate-heading">
                    <h3>
                      <a
                        href={candidate.repository.canonical_url}
                        target="_blank"
                        rel="noreferrer"
                      >
                        {candidate.repository.owner}/{candidate.repository.name}
                        <ExternalLink
                          size={14}
                          aria-label="opens in a new tab"
                        />
                      </a>
                    </h3>
                    <div className="coven-candidate-badges">
                      {isUserRepo && (
                        <span className="coven-status accent">Your repo</span>
                      )}
                      <span
                        className={`coven-status ${isSelected ? "success" : isRejected ? "error" : candidate.decision === "needs_review" ? "warning" : "neutral"}`}
                      >
                        {candidate.decision.replaceAll("_", " ")}
                      </span>
                    </div>
                  </div>
                  <p>
                    {candidate.repository.description ||
                      "No repository description provided."}
                  </p>
                  <div className="coven-candidate-meta">
                    <span className="coven-module-pill">
                      <Boxes size={12} aria-hidden="true" />
                      For {moduleName(candidate.module_id)}
                    </span>
                    {strategy && (
                      <span>Strategy: {strategy.replaceAll("_", " ")}</span>
                    )}
                    {integration && (
                      <span title={integration.rationale}>
                        {integrationLabel(integration)}
                      </span>
                    )}
                    <span>
                      {candidate.repository.license_spdx || "License unknown"}
                    </span>
                    <span>
                      <Star size={13} aria-hidden="true" />
                      {candidate.repository.stars.toLocaleString()}
                    </span>
                    <span>Rank #{candidate.rank}</span>
                  </div>

                  {isRejected ? (
                    <div className="coven-candidate-callout is-rejected">
                      <CircleAlert size={15} aria-hidden="true" />
                      <div>
                        <strong>Why rejected</strong>
                        <p>{rejectionTextFor(candidate)}</p>
                      </div>
                    </div>
                  ) : (
                    <div
                      className={`coven-candidate-callout ${isSelected ? "is-selected" : ""}`}
                    >
                      <Check size={15} aria-hidden="true" />
                      <div>
                        <strong>
                          {isSelected
                            ? "Why selected & what was used"
                            : "Why shortlisted"}
                        </strong>
                        <p>{whyTextFor(candidate)}</p>
                        {usage && (
                          <p className="coven-candidate-usage">
                            <span>
                              {isSelected ? "Used:" : "Planned:"}
                            </span>{" "}
                            {usage}
                          </p>
                        )}
                        {integration &&
                          integration.rationale &&
                          (!strategy || integration.strategy !== strategy) && (
                            <p className="coven-candidate-usage">
                              <span>Reuse upgrade:</span>{" "}
                              {integration.rationale}
                            </p>
                          )}
                        {!!files.length && (
                          <ul className="coven-used-files">
                            {files.slice(0, 6).map((path) => (
                              <li key={path}>
                                <FileCode2 size={12} aria-hidden="true" />
                                <code>{path}</code>
                              </li>
                            ))}
                            {files.length > 6 && (
                              <li>+{files.length - 6} more</li>
                            )}
                          </ul>
                        )}
                      </div>
                    </div>
                  )}

                  <details>
                    <summary>
                      Scores & evidence{" "}
                      <ChevronDown size={14} aria-hidden="true" />
                    </summary>
                    <dl className="coven-technical-facts">
                      <div>
                        <dt>Total score</dt>
                        <dd>
                          {typeof candidate.scores.total === "number"
                            ? candidate.scores.total.toFixed(2)
                            : "Not recorded"}
                        </dd>
                      </div>
                      <div>
                        <dt>Chassis alignment</dt>
                        <dd>
                          {(
                            candidate.chassis_alignment ??
                            candidate.scores.chassis_alignment
                          )?.toFixed(2) ?? "Not recorded"}
                        </dd>
                      </div>
                      <div>
                        <dt>Reuse surface</dt>
                        <dd>
                          {typeof candidate.scores.reuse_surface === "number"
                            ? candidate.scores.reuse_surface.toFixed(2)
                            : "Not recorded"}
                        </dd>
                      </div>
                      <div>
                        <dt>Composition fit</dt>
                        <dd>
                          {typeof candidate.scores.composition_fit === "number"
                            ? candidate.scores.composition_fit.toFixed(2)
                            : "Not recorded"}
                        </dd>
                      </div>
                    </dl>
                    <pre>{JSON.stringify(candidate.evidence, null, 2)}</pre>
                  </details>
                </div>
              </article>
            );
          })}
        </div>
      ) : (
        <div className="coven-empty">
          <Search size={28} aria-hidden="true" />
          <h3>
            {search || filter !== "all"
              ? "No matching candidates."
              : "A place for promising matches."}
          </h3>
          <p>
            {search || filter !== "all"
              ? "Try a different filter or search query."
              : "Run discovery to evaluate repositories and see how they fit your modules."}
          </p>
          {(search || filter !== "all") && (
            <button
              type="button"
              className="coven-text-button"
              onClick={() => {
                setSearch("");
                setFilter("all");
              }}
            >
              Reset filters
            </button>
          )}
        </div>
      )}
    </section>
  );
}
