"use client";

import { useMemo, useState } from "react";
import {
  ChevronDown,
  ExternalLink,
  GitFork,
  LoaderCircle,
  Search,
  Star,
} from "lucide-react";
import type { ProjectPlanning } from "./use-project-planning";

export function CandidateDiscovery({ state }: { state: ProjectPlanning }) {
  const [search, setSearch] = useState("");
  const candidates = useMemo(
    () =>
      state.data!.candidates.filter((candidate) =>
        `${candidate.repository.owner}/${candidate.repository.name} ${candidate.module_id} ${candidate.decision}`
          .toLowerCase()
          .includes(search.trim().toLowerCase()),
      ),
    [state.data, search],
  );
  const modules = state.current!.document.modules ?? [];
  return (
    <section
      className="coven-planning-panel coven-discovery-panel"
      aria-labelledby="discovery-title"
    >
      <div className="coven-panel-heading">
        <div>
          <h2 id="discovery-title">Find the right building blocks.</h2>
          <p>
            Compare repository candidates and inspect the evidence behind each
            match.
          </p>
        </div>
        <button
          className="coven-button"
          type="button"
          onClick={() => void state.discover()}
          disabled={
            state.busy !== null || !!state.loadError || !!state.pendingBuild
          }
        >
          {state.busy === "discovery" ? (
            <LoaderCircle size={16} className="coven-spin" aria-hidden="true" />
          ) : (
            <Search size={16} aria-hidden="true" />
          )}
          {state.busy === "discovery" ? "Searching…" : "Run discovery"}
        </button>
      </div>
      <p className="coven-discovery-note">
        Discovery evaluates candidates for blueprint v{state.current!.version}.
        It does not start a build. The list below contains saved candidates for
        this project.
      </p>
      <div className="coven-discovery-toolbar">
        <label className="coven-search">
          <Search size={16} aria-hidden="true" />
          <input
            aria-label="Search repository candidates"
            value={search}
            onChange={(event) => setSearch(event.target.value)}
            placeholder="Repository, module, decision…"
          />
        </label>
        <span role="status">
          {candidates.length} of {state.data!.candidates.length} candidates
        </span>
      </div>
      {candidates.length ? (
        <div className="coven-candidate-list">
          {candidates.map((candidate) => (
            <article key={candidate.id}>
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
                      <ExternalLink size={14} aria-label="opens in a new tab" />
                    </a>
                  </h3>
                  <span
                    className={`coven-status ${candidate.decision === "selected" ? "success" : candidate.decision === "rejected" ? "error" : "neutral"}`}
                  >
                    {candidate.decision.replaceAll("_", " ")}
                  </span>
                </div>
                <p>
                  {candidate.repository.description ||
                    "No repository description provided."}
                </p>
                <div className="coven-candidate-meta">
                  <span>
                    {modules.find((module) => module.id === candidate.module_id)
                      ?.name || candidate.module_id}
                  </span>
                  <span>
                    {candidate.repository.license_spdx || "License unknown"}
                  </span>
                  <span>
                    <Star size={13} aria-hidden="true" />
                    {candidate.repository.stars.toLocaleString()}
                  </span>
                  <span>Rank #{candidate.rank}</span>
                </div>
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
                  </dl>
                  <p>{candidate.decision_reason}</p>
                  <pre>{JSON.stringify(candidate.evidence, null, 2)}</pre>
                </details>
              </div>
            </article>
          ))}
        </div>
      ) : (
        <div className="coven-empty">
          <Search size={28} aria-hidden="true" />
          <h3>
            {search
              ? "No matching candidates."
              : "A place for promising matches."}
          </h3>
          <p>
            {search
              ? "Try a different repository name, module, or decision."
              : "Run discovery to evaluate repositories and see how they fit your modules."}
          </p>
          {search && (
            <button
              type="button"
              className="coven-text-button"
              onClick={() => setSearch("")}
            >
              Clear search
            </button>
          )}
        </div>
      )}
    </section>
  );
}
